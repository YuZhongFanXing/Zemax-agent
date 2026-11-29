import numpy as np
from shapely.geometry import MultiPoint, Point, Polygon, box
from shapely.ops import unary_union
from shapely import constrained_delaunay_triangles
from scripts.pipeline.collect_native_views import read_native_mesh
from scripts.pipeline.make_views import render_views


def shape(value):
    kind, params = value
    if kind == "rectangle":
        return box(*params)
    x, y, diameter = params
    return Point(x, y).buffer(diameter / 2, quad_segs=64)


def profile(mesh, z):
    section = mesh.section(plane_origin=[0, 0, z], plane_normal=[0, 0, 1])
    if section is None or not section.is_closed:
        raise ValueError(f"missing closed section at {z}")
    polygons = [Polygon(loop[:, :2]) for loop in section.discrete]
    material = Polygon()
    for poly in polygons:
        material = material.symmetric_difference(poly)
    return material


def grade(mesh, truth, mode, assumed_depth=None, render_dir=None):
    width, height, thickness = truth["envelope_xyz_mm"]
    tolerance = truth["dimensional_tolerance_mm"]
    seat = shape(truth["geometry"]["seat"])
    stock = box(0, 0, width, height)
    through = stock.difference(unary_union([shape(truth["geometry"]["relief"]),
                                            *map(shape, truth["geometry"]["holes"])]))
    upper = through.difference(seat)
    rule = truth["clarifications"][0] if "clarifications" in truth else {}
    depth = assumed_depth if mode == "timeout" else truth.get("seat_depth_mm", rule.get("answer_value_mm"))
    if depth is None or not 0 < depth < thickness:
        raise ValueError("missing or invalid recorded depth")
    floor = thickness - depth
    lower_bound, upper_bound = rule.get("reasonable_timeout_interval_mm", (0, thickness))
    checks = {
        "datum_bounds": {"expected": [[0, 0, 0], [width, height, thickness]],
                         "actual": mesh.bounds.tolist(), "tolerance_mm": tolerance,
                         "pass": bool(np.allclose(mesh.bounds, [[0,0,0],[width,height,thickness]], atol=tolerance, rtol=0))},
        "closed_solid": {"pass": bool(mesh.is_volume and mesh.body_count == 1)},
        "depth_range": {"pass": mode != "timeout" or lower_bound <= depth <= upper_bound},
    }
    horizontal = np.ptp(mesh.triangles[:, :, 2], axis=1) < 1e-5
    inside_seat = np.array([seat.contains(Point(x, y)) for x,y in mesh.triangles_center[:, :2]])
    elevations = mesh.triangles_center[horizontal & inside_seat, 2]
    elevations = elevations[(elevations > tolerance) & (elevations < thickness - tolerance)]
    measured = float(np.median(elevations)) if elevations.size else None
    checks["seat_floor"] = {"expected": floor, "actual": measured, "tolerance_mm": tolerance,
                            "pass": measured is not None and bool(np.all(np.abs(elevations-floor)<=tolerance+1e-7))}
    # Sample every geometric interval, with additional sections close to both ends.
    levels = sorted(set(np.round(np.clip(mesh.vertices[:,2], 0, thickness), 5)) | {0, thickness, floor})
    samples = sorted({(a+b)/2 for a,b in zip(levels,levels[1:]) if b-a > 1e-4}
                     | {tolerance/2, thickness-tolerance/2})
    for z in samples:
        if abs(z-floor) <= tolerance:
            continue
        target = through if z < floor else upper
        actual = profile(mesh, z)
        distance = actual.boundary.hausdorff_distance(target.boundary)
        same_topology = actual.geom_type == "Polygon" and len(actual.interiors)==len(target.interiors)
        checks[f"section_z_{z:.5f}"] = {"maximum_boundary_error_mm": distance,
                                       "tolerance_mm": tolerance, "pass": bool(same_topology and distance<=tolerance+1e-7)}
    if render_dir:
        render_views(mesh, render_dir, face_views=True)
    for name, axes in VIEW_AXES.items():
        actual = union_projection(mesh.triangles, axes)
        target = reference_projection(through, upper, floor, thickness, axes)
        distance = actual.boundary.hausdorff_distance(target.boundary)
        checks[f"view_{name}"] = {"maximum_boundary_error_mm": distance,
                                 "tolerance_mm": tolerance, "pass": bool(distance<=tolerance+1e-7)}
    return checks


VIEW_AXES = {"top": np.array([[1,0,0],[0,1,0]]), "front": np.array([[1,0,0],[0,0,1]]),
             "isometric": np.array([[1,-1,0],[1,1,2]]) / np.array([[np.sqrt(2)],[np.sqrt(6)]])}


def union_projection(triangles, axes):
    polygons = [Polygon(points) for points in triangles @ axes.T]
    return unary_union([p.buffer(0.0001) for p in polygons if p.area > 1e-9]).buffer(-0.0001)


def reference_projection(through, upper, floor, thickness, axes):
    pieces = []
    for section, low, high in ((through, 0, floor), (upper, floor, thickness)):
        for triangle in constrained_delaunay_triangles(section).geoms:
            xy = np.asarray(triangle.exterior.coords)[:3]
            prism = np.vstack([np.column_stack([xy, np.full(3, z)]) for z in (low, high)])
            hull = MultiPoint(prism @ axes.T).convex_hull
            if hull.area > 1e-9:
                pieces.append(hull)
    return unary_union([piece.buffer(0.0001) for piece in pieces]).buffer(-0.0001)


def score(model, truth, mode, assumed_depth, render_dir, *, object_id=None):
    mesh = read_native_mesh(model, object_id)
    checks = grade(mesh, truth, mode, assumed_depth, render_dir)
    return {"pass": all(item["pass"] for item in checks.values()), "checks": checks}


if __name__ == "__main__":
    import argparse
    import json
    from pathlib import Path

    parser = argparse.ArgumentParser(description="Score a delivered fixture against independent reference targets.")
    parser.add_argument("model", type=Path)
    parser.add_argument("reference", type=Path)
    parser.add_argument("--object-id", type=int, required=True)
    parser.add_argument("--assumed-depth", type=float)
    args = parser.parse_args()
    reference = json.loads(args.reference.read_text(encoding="utf-8"))
    mode = "timeout" if args.assumed_depth is not None else "complete"
    result = score(args.model.resolve(), reference, mode, args.assumed_depth, None,
                   object_id=args.object_id)
    print(json.dumps(result, indent=2))
    raise SystemExit(0 if result["pass"] else 1)
