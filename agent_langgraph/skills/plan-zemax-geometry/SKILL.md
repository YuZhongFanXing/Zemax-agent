---
name: plan-zemax-geometry
description: Plan declarative native OpticStudio solids and repair failed model geometry.
---
Prefer directly extruding the complete solid outline where a span has a constant section. Align the main extrusion with global +Z when combining axial profiles. Use the same cross-section axes for adjoining spans and check positive overlap and the final envelope. Count repeated features explicitly. If a Boolean loses verified features, change construction strategy. Preserve a verified section when repairing an end feature.

Use millimeters and degrees. The primitive origin is on the starting face, and an unrotated extrusion runs along +Z.

- For a box, use size=[X,Y,Z]. Its position centers the XY contour on the starting face.
- For a cylinder, use radius (half the drawing diameter) and length. Its position is the center of the starting face.
- For an extrusion, points are local XY vertices, length is axial, and holes are [x,y,radius].
- For subtract, use parents=[prior solid ID, prior cutter ID]. For union, reference two prior solid IDs.
- Put count and step directly on a repeated operation. Repeated IDs have suffixes _0, _1, and so on.
