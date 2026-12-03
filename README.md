# PDF to Zemax modeling agent

该项目从机械工程 PDF 生成可在 Ansys Zemax OpticStudio 中打开的非序列模型。LangGraph 编排读图、构建、验收和返修。模型通过 Responses API 生成声明式几何方案，并审核从重开的模型取得的证据。模型可按需调用本地 Python 工具，放大图纸、查询参数约定、生成台阶孔操作或测量模型截面。LangGraph 调用本地函数完成规格校验、构建和取证。通用适配器通过 ZOSAPI 执行实际建模操作。

## 建模成果

下图来自此前建模运行的 `native_views/axonometric.png`，由重开的 Zemax 模型生成。

| V 形槽 | 双台阶 |
| --- | --- |
| ![V 形槽模型等轴图](docs/images/v-groove.png) | ![双台阶模型等轴图](docs/images/double-step.png) |

| 燕尾槽 | 双槽 |
| --- | --- |
| ![燕尾槽模型等轴图](docs/images/dovetail.png) | ![双槽模型等轴图](docs/images/twin-slots.png) |

## 面试准备

[100 道项目面试问答](docs/INTERVIEW_QA.md) 涵盖 LangGraph 编排、ZOS-API 执行、模型验收、返修和评测口径。

## Windows 环境

- 安装 Windows 版 OpticStudio，并确认许可证支持 ZOS-API Standalone。已验证的版本是 OpticStudio 2023 R1。
- 安装 64 位 Python 3.11。请在可以正常启动 OpticStudio 的 Windows 用户下运行。
- 准备一个支持 Responses API、图像输入和函数调用的模型服务及 API 密钥。原评测使用 gpt-6-sol。模型名称取决于服务可用的部署。

在 PowerShell 中执行以下命令。将 OpticStudio 安装路径改成包含 ZOSAPI_NetHelper.dll、ZOSAPI_Interfaces.dll 和 ZOSAPI.dll 的目录。

~~~powershell
git clone https://github.com/YuZhongFanXing/Zemax.git
Set-Location Zemax
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:OPTICSTUDIO_INSTALL = 'C:\Program Files\Ansys Zemax OpticStudio'
$env:ZEMAX_GATEWAY_URL = 'https://api.openai.com/v1'
$env:ZEMAX_GATEWAY_MODEL = Read-Host 'Responses API model or deployment name'
$env:ZEMAX_GATEWAY_KEY = Read-Host 'API key' -MaskInput
.\.venv\Scripts\python.exe -m unittest agent_langgraph.test_agent_langgraph
~~~

模型服务地址填写 API 根路径，程序会追加 /responses。环境变量只对当前 PowerShell 和其子进程生效。

## 生成示例并运行一题

~~~powershell
.\.venv\Scripts\python.exe benchmarks/pdf_modeling/benchmark.py out/demo --generate-only
.\.venv\Scripts\python.exe -m agent_langgraph.runner --responses --pdf out/demo/drawings/step_block.pdf --workspace out/step_block --max-attempts 3 --max-minutes 20
~~~

每次运行使用新的或空的工作区。换成自己的 PDF 时，替换 --pdf 和 --workspace。成功退出码为 0，最终结果位于工作区的 final 目录。

| 文件 | 内容 |
|---|---|
| final/model.zos | OpticStudio 原生模型 |
| final/apertures/ | 拉伸对象依赖的 UDA 轮廓副本 |
| final/geometry_spec.json | 模型生成的建模方案 |
| final/verification.json | 重开、几何和视图验收，含推断与假设 |
| final/native_geometry_evidence.json | 外形尺寸、截面、可用体积和视图哈希 |
| final/native_views/ | 正投影、剖面和等轴视图 |
| attempts/ | 每次构建的日志和中间产物 |
| audit/ | 模型请求、回复和流水线记录 |

在另一台机器打开模型时，请把 final/apertures 中的 UDA 文件复制到该用户的 Zemax Objects/Apertures 目录，再打开 model.zos。构建机已自动安装当次所用的 UDA。

## 示例流程：从台阶块 PDF 到交付

上面的命令生成 `step_block.pdf` 并启动一次 LangGraph 运行。图纸给出总长 12 mm、左段长 7 mm 且高 5 mm、右段长 5 mm 且高 3 mm，以及 6 mm 的拉伸深度。

1. **预检与读图（`preflight` → `prepare_inputs`）**。Agent 检查运行环境，将当前 PDF 放入任务工作区，读取文本和页面图像。GPT 可以调用本地工具查看局部标注，将外形、尺寸和假设写入声明式几何方案。
2. **定方案（`select_strategy` → `prepare_request`）**。GPT 给出建模候选。以台阶块为例，可用六个顶点定义台阶截面，再沿深度方向拉伸 6 mm。LangGraph 将候选方案和本次构建请求传给固定脚本。
3. **构建和取证（`execute_pipeline`）**。通用适配器调用 ZOSAPI 创建非序列对象，保存 `.zos`，关闭后通过新实例重开，从重开的模型读取参数并采集尺寸、截面和视图。几何和视图是必查项，STEP/STL 导出按需执行。
4. **审核和返修（`visual_gate` → `inspect_gates`）**。GPT 审核图纸与模型证据。例如检查外形是否为 12 × 5 × 6 mm，并在侧视或截面中检查两级高度和台阶位置。若右段被误做成 5 mm 高，验收失败后 LangGraph 将反馈交给 `repair`，在预算内尝试下一候选或修订方案并重新构建。
5. **交付（`finalize`）**。通过后在 `final/` 提供可打开的 `model.zos`、依赖轮廓、几何证据、视图和验收报告。尝试用尽后保留日志和失败原因，运行以非零退出码结束。

### LangGraph 任务编排（纯文本流程图）

```text
PDF + 建模要求
  │
  ▼
START
  │
  ▼
preflight ── 预检失败 ───────────────────────────────► END（失败）
  │ 预检通过
  ▼
prepare_inputs ── 方案校验失败且重试用尽 ────────────► END（失败）
  │  GPT 读图 → 尺寸不足时追问
  │             ├─ 收到答复 → 使用确认的尺寸
  │             └─ 等待超时 → 推断并记录假设
  │  输出并校验 geometry_spec.json
  ▼
select_strategy ◄──────────────────────────────┐
  │  选择建模候选                              │
  ▼                                            │
prepare_request                                │
  │  为本次构建生成请求                        │
  ▼                                            │
execute_pipeline                               │
  │  通用脚本调用 ZOS-API，构建、保存并重开 .zos │
  ├─ 构建成功 → visual_gate ──┐                 │
  └─ 执行失败 ────────────────┤                 │
                              ▼                 │
                         inspect_gates          │
                              ├─ 通过 → finalize → END（交付）
                              ├─ 失败且可返修 → repair
                              │                   ├─ 继续 ─┘
                              │                   └─ 预算用尽或返修失败 → END（失败）
                              └─ 终止条件 → END（失败）
```

图中展示的是 Responses API 的声明式建模路径。追问发生在 `prepare_inputs` 内，启用追问回调时由 GPT 决定是否提出问题。`visual_gate` 标记待审核状态，`inspect_gates` 调用验收逻辑检查几何和视图，并把通过、返修或终止的结果交给 LangGraph 路由。返修会尝试下一候选，或根据验收证据修订方案后重新构建。

[LangGraph 状态图实现](agent_langgraph/graph.py)

## 实验结果

100 道合成光纤对准夹具图纸共完成 300 次端到端评测。完整图纸、有答复、超时三组分别合格交付 89、93、93 件。超时组按原图公差通过 9 件。另有 8 道题的首版 JSON 对照。评测口径、版本来源和逐题结果见 [实验报告](docs/EXPERIMENT_RESULTS.md)。

## 批量评测

~~~powershell
# 基础题库，共 3 题
.\.venv\Scripts\python.exe benchmarks/pdf_modeling/benchmark.py out/basic

# 十类截面和通孔布局，共 50 题
.\.venv\Scripts\python.exe benchmarks/pdf_modeling/benchmark.py out/extended --extended

# 中断后继续未完成的题目
.\.venv\Scripts\python.exe benchmarks/pdf_modeling/benchmark.py out/extended --resume
~~~

生成器把参考值写入 reference.json。每题的建模进程接收当次 PDF，评分器随后核对外形尺寸、体积、孔数和孔径。结果逐题写入 results.json。若想用新设置重跑所有题，使用新的输出目录。历史 50 题复测在一次连接中断补跑后通过 49 题，覆盖的是恒定截面和圆柱通孔组合。

## 工作流与故障定位

1. GPT 读取 PDF 文本和页面图像，并可调用本地工具放大当前页局部。方案支持盒体、圆柱、轮廓拉伸、圆孔和布尔组合。
2. LangGraph 校验方案后调用固定适配器，构建并保存 .zos，随后用新实例重开并回读。
3. 几何和视图从模型取证。如果原生显示网格不能提供有效体积，流程可用同一模型导出的经哈希校验的 STL。STEP/STL 导出可选。
4. GPT 审核图纸与证据。若未通过，LangGraph 按预算尝试下一候选或把失败反馈交给模型修订。含估算的通过结果在验收报告中标记为 approximate。

启动失败时检查 attempts 中的 agent.log。找不到 DLL 时核对 OPTICSTUDIO_INSTALL。无法创建 ZOSAPI 实例时，先用相同 Windows 用户打开 OpticStudio 核对许可证。遇到 API 401、404、429 或超时时，检查密钥、服务路径、模型部署及限流。可以用 ZEMAX_GATEWAY_TIMEOUT_SECONDS 调整单次网络请求时限。报告与审计记录包含当次图纸及模型数据，发布评测产物前请确认可公开。

## Local web interface

After installing the same dependencies, run:

```powershell
python -m agent_langgraph.web
```

Open http://127.0.0.1:8765 to upload a PDF, SVG, PNG, JPEG, or UTF-8 TXT/Markdown file, or submit modeling instructions without an attachment. Configure the provider URL, API key, and model. The interface displays clarification questions and links to the verified model and preview when a job passes. The stepped-bore and section-measurement tools are available on the Responses API route.
