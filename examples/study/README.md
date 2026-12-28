# 学习系统的第一批内置任务

先跑一条真实的学习流程。输入一个知识点，查到课程笔记，按需要生成一句易错提示，再排成一份带例题、自测和答案的 PDF。两个内置条目是演示笔记，可直接替换为获准使用的课程内容。

## 浏览器精研工作台

Windows 上双击项目根目录的 [Start-Renector.cmd](<../../Start-Renector.cmd>)，或打开已经运行的 [本机工作台](http://127.0.0.1:8765/)。需要 Python 3.11 以上、`aiohttp` 3.9 以上、启用讲义节点的 Release 构建和可用的 PDF 排版引擎。只监听本机，运行期间保留启动窗口，结束时按 Ctrl+C。前端使用原生 HTML、CSS、JavaScript，不依赖 Node.js。

如果升级前的旧服务仍在 8765 端口运行，启动器会保留旧任务并在 [8766 端口](http://127.0.0.1:8766/) 打开新版。原标签页继续用于下载旧结果。

1. 选择一份可信的 PPTX（最多 100 MB），核对模型和服务域名，输入该服务的 API Key。新版页面默认开启“全章教学规划”和“逐节审核与修订”。关闭前者切换到经典模式，经典模式的审核仅生成报告。原文件名去除路径后仅供本地封面使用。
2. 点击“开始精研”先在本机解析。页面展示文字材料页数、模型地址与请求上限。点击“确认生成”后才向模型发送课件文字和表格。每次请求可能计费。图片仅在本机处理。
3. 等待排版完成，下载 PDF 和可选的审核报告。刷新当前标签页可恢复任务。取消不会撤销已发出的请求。失败或取消后可以重试，已通过校验的进度在任务清空前可复用。

完整执行图从“开始”连接到“结束”。默认教学模式展示 24 个位置，包括工作台操作、生成器任务和图片及排版子步骤。切换经典模式会换成分批规划。深蓝表示当前节点，绿色表示已经执行，黄色表示等待确认，橙色提示正在恢复或已中断，灰色虚框表示跳过。点击节点查看用途。编写、审核和可选修订按节循环，虚线指向下一节。断点续写可能到编写或审核时才需要授权。审核结果以报告为准。

### 自动恢复与费用

工作台默认开启自动恢复。交互命令行可运行 `workflow_study 课程.pptx --review --auto-repair` 主动开启。每个大纲批次、正文小节或审核步骤最多重试两次，整次授权合计最多增加六次请求。小任务还会按基础上限的两倍收紧额外次数。**确认窗口显示的上限已包含全部自动重试**。网络超时的请求可能已经计费。手动重试会重新计算授权额度。

- 本机可转换纯数字编号、移除 JSON 代码围栏、合并同一内容块内重复的页码。跨节重复分配、越界引用和缺失的知识内容仍须校验。
- 超时、连接中断、HTTP 408、429、500、502、503、504 等错误按 1 秒、2 秒退避，加少量随机延迟。服务端指定更久的 `Retry-After` 时以它为准，超过 60 秒则停止当前步骤的自动重试。权限、密钥、HTTP 402、内容过滤和本地读写错误不自动重试。
- 需要重新生成时只发送当前步骤的原始输入和本机校验提示。截断后要求缩短回复。只有校验通过才写断点。大纲或正文仍不合法时停止，保留已通过的进度。审核回复不合法或临时服务故障耗尽重试时可保留初稿，报告明确列为未完成，失效的单条修订仍会剔除。
- 执行图显示重试原因和已用次数。完成后可在进度区查看发生过的修复和未完成审核的节数。审核报告中列出的疑点需要人工核对。

工作台启动的讲义生成器会在进入任务时发出节点 ID 和节号，页面约每 750 毫秒刷新一次。耗时短于刷新间隔的节点可在“查看日志”中回看，日志保留最近 50 条记录。升级前启动的任务只能按已有日志定位。

“生成进度”旁的“报错日志”独立保留最近 50 次失败，每次保存页面收到失败状态的时间、运行轮次、课件文件名、模型、设置、出错节点、可用的节号和页码、错误及最近 50 条运行事件。重试、刷新、清空任务后均可回看。自动恢复成功、主动取消及短暂的进度查询失败不计入。记录保存在当前浏览器、当前工作台地址的本地存储中。页面未收到的失败无法记录。复制单条或下载全部时省略课件文件名。不记录密钥、课件正文、原始模型回复或任务访问标识。共享设备使用完毕后请在日志窗口清空记录。

一次处理一份课件。临时文件存放在 `build-study/renector-web-*`，包括可能含课件原文的明文断点。下载后可清空任务。等待确认超过 10 分钟的闲置任务将取消，已结束的任务闲置两小时后清理，正常停服时清理所有任务。强制终止进程可能残留临时目录。当前标签页的会话存储记录任务标识、文件名、大小以及裁剪和授权是否跳过。密钥仅在确认时经本机服务送入生成器的标准输入。只在可信的个人电脑上使用，勿将服务转发到公网。

```powershell
# 若当前 Python 缺少网页依赖
python -m pip install "aiohttp>=3.9,<4"
# 可选，指定其他端口
python -I -B examples/study/web/server.py --port 8766 --open
# 使用本地模拟模型执行网页接口集成测试
python -I -B tests/study/test_web.py
```

## 快速生成课件复习资料

在 Windows 上双击已启用课件支持的 `build-study\Release\workflow_study.exe`，或从项目根目录运行 `.\build-study\Release\workflow_study.exe`。

1. 粘贴本地 `.pptx` 的路径并回车，支持中文、空格和复制路径时附带的引号。也可以直接把课件拖到程序图标上跳过这一步。旧 `.ppt` 需先另存为 `.pptx`。
2. 本地提取文字与图片后，核对窗口显示的文字服务地址、模型、页数、规划批次数和请求上限，再粘贴该服务的 API Key 并回车。终端不显示密钥。留空回车取消文字请求。

### 教学模式（交互默认）

直接拖入课件或使用 `--teaching` 进入教学模式。命令行只有加 `--review` 才会审阅和修订。未编入讲义节点的版本会提示并使用旧版摘要模式。

```mermaid
flowchart TD
    import[import 导入可见页] --> extract[extract 提取图片] --> render[render 处理复杂图页]
    render --> knowledge[knowledge 本地原页记录]
    render -. 可选 .-> vision[vision 读图] --> knowledge
    vision -. 可选 .-> redraw[redraw 重绘] --> knowledge
    knowledge --> overview[overview 整理正文、表格和图题] --> syllabus[syllabus 教学大纲与来源校验]
    syllabus --> chapters
    subgraph chapters [chapters 逐节执行]
        writer[writer 按目标编写] -->|开启审核| review[review 审阅并提出改稿]
        review --> revision[revision 本地选择性修订] --> result[本节结果]
        writer -->|关闭审核| result
    end
    chapters --> coverage[coverage 核对来源、汇总取舍与报告]
    coverage --> material[material 图文编排与 PDF 导出]
    coverage -. 可选 .-> generate[generate 导读插画] --> material
```

- [本地概览与教学大纲](<tasks/teaching_plan.hpp>) 读取放映顺序、原页编号、文字和表格。纯图页仅提供标题与编号，图片默认留在本机。每 180 个有材料的可见页规划一次，动态缩短摘录以控制在 24,000 个序列化字符内。多组课件共享全章采样，后一组还能看到上一组的末节标题。模型可以合并同组内相隔很远的页面，不能跨组引用。
- 每节包含标题、学习目标、来源页和重要程度。模型可主动略过封面、目录或重复内容，逐页给出理由，汇入讲义原页索引和可选报告。漏分且没有理由的页在同组按最近的已分配文字页归入并提示，等距优先前页。重复分配、越界、空理由、全章无可用小节会停止。过长小节沿原页边界拆分，完整原文不会被截断。单页本身超限时须拆分源文件。
- 100 页材料建议组织为 12–16 节，正文参考 2 万字符，约 8 个位置可自编例题，约 10 个位置可出自测。各节按原文密度和重要程度分配篇幅，保留关键条件、公式与原课件独有例题。目标用于指导写作，不按页数截断。编写时会向同一服务发送最近至多 12 节的初稿短摘录，只作去重提示。输入过长时先省去摘录，原页优先。
- [全章整理](<tasks/teaching_edit.hpp>) 在本机合并同节相同长段并汇合来源，重复长定义可回指前节。审核建议合并同页文字与表格时，本机核对整句或表格行，不确定时只记录建议。整理后复查引用覆盖，保留至少一处实际讲解。审核报告按初稿编号记录合并与回指。这些步骤不追加模型请求。
- [编写与校验](<tasks/lecture.cpp>) 按学习目标组织讲解，允许合并概念、按需出题。每节仍须有正文，习题须有答案，每个块的来源必须属于本节。补充讲解与课件疑点分别标注。未引原页只列回查页码，不把原文再复制到正文里。分配给本节的纯图就近排入正文，未归位的图列入索引。排版会清理重复标签、题号并合并题干和答案都相同的自测题，保留来源。
- [教学版排版](<slide_notes.py>) 把来源用小号灰字放在段尾或表后。连续同源的正文和分条共用一个页码标记，如 `〔课件 38、40–42〕`。题干末尾有明确答案标记且另有独立解答时尝试清除泄题段。超过 6 组自测时，优先覆盖不同小节和有推理价值的题目，每 10 页约一组，目标 6–12 组，每节至多两组。同题异解放在一组，保留各自答案。题量不足时不补造。
- [审阅与修订](<tasks/teaching_review.hpp>) 每节最多再请求一次，模型同时返回审核意见和可选的局部替换。只有引文能定位到原页、原块引用该页、替换字段和长度合法且没有冲突时，才允许更新文字。题干和答案必须一起更新。表格、补充讲解、课件疑点及没有目标块的意见仅供回查。报告同时记录原稿和修订稿。本地校验不能证明专业结论正确，重要疑点仍需查证。

若有 P 组、S 个实际编写小节，基础文字请求最多为 `P + S`，开启审阅后为 `P + 2S`，修订本身不追加请求。授权前以可见材料页数作为 S 的保守上限，再计入已启用的自动恢复额度。缓存命中和超长跳过会减少实际请求数，费用取决于服务和输入输出量。

### 经典模式与旧断点

指定 `--classic` 沿用原有规划和编写协议。`--refine-plan` 会自动选择经典模式，不能与 `--teaching` 同用。升级前未完成的交互任务请用 `--classic` 和原有参数续跑。新旧模式分别匹配断点。工作台旧服务保留原选项与下载，更新前请保存已完成的结果。

```text
import → extract → render → [vision → redraw] → knowledge → plan → [refine_plan]
       → chapters（每节执行 writer → [review]）→ coverage → [generate] → material
```

默认只在本机处理图片，过滤重复的页眉横幅和边角图标，未还原的复杂页会标注回查。文字服务先读取原页摘录编排小节，再根据每节原页材料写正文和自测解析。按章号、每批 48 页及正文长度切分，单次输入上限 24,000 个序列化字符。每个规划批次和每个小节分别请求一次，均可能计费。小节数在规划完成后显示。

加 `--refine-plan` 后，`refine_plan` 会在逐节编写前把批内初稿、原页摘录和相邻批次的边界标题发给同一文字模型。每批最多增加一次请求，默认关闭。模型可保留原方案，或重新组织本批小节、标题和知识点，例如把单独成节的目录页归入相邻主题。相邻标题帮助区分跨批主题的侧重点。不会跨批合并，也不会在此阶段传图或审核正文。

程序核对新版的页码归属、标题重复和编写输入长度。复核输入过长或候选方案未通过校验时，该批保留原规划并在终端提示。连接、鉴权、回复截断或保存断点失败时停止。交互模式只缓存已校验的复核结果，重跑时仍需带上 `--refine-plan`。合并或拆分小节可能改变后续编写请求数。

经典交互讲义会检查正文、定义、知识框、考点、易错点和例题中显式标注的知识点编号。只出现在题目或表格里的编号不算讲解。无法确认对应关系的知识点会在小节末尾列出名称和本节回查页码，终端会报告数量。编号只能表示模型声称讲过，不能证明解释准确。

编写时漏引的原页（含只在自测中引用的页）会在本节末尾以“原页补录”单列，从本地课件取回标题、文字、表格和可用插图。已通过结构检查的小节可以保存和续跑，程序不会为了补页或补编号自动追加请求。引用越界、没有正文讲解或缺少带答案的自测仍会停止。显式 `slides ... --lecture` 继续严格要求正文覆盖每个原页、普通段落标明全部知识点。

### 断点与命令示例

**中断后用同一模式再次打开同一课件即可续跑。** 通过校验的规划和草稿会明文暂存，可能包含课程内容。程序在首次文字请求前测试创建、替换和回读，依次尝试 `%LOCALAPPDATA%\Renector\lecture`、`%USERPROFILE%\.cache\Renector\lecture` 和课件旁的 `.renector-cache\lecture`，并打印验证通过的目录。若课件目录共享或同步到云端，请改用本地私有目录。设置 `$env:STUDY_CACHE_DIR = 'D:\个人缓存\Renector'` 后只在指定目录的 `lecture` 子目录读写。所有候选目录不可写或运行中保存失败时，停止后续文字请求并显示系统错误码。

按原路径、模型地址、模型名称、提示词及各次实际请求匹配，复用时重新校验。成功导出后清理本次用到的记录。全部文字结果命中断点时，重试无需再输入密钥。交互命令行默认不重发失败请求。可选的视觉与生图请求不在文字断点范围内，再次启用可能重新计费。

仅经典交互讲义建议每节 1 至 12 页、1 至 24 个知识点，最多保留 48 页、48 个知识点。初次漏分按同批最近页补回，复核候选若漏页仍保留原规划。报错中的 `sections[0].points` 指本批第一个小节的知识点列表。显式 `slides ... --lecture` 仍使用下文的严格上限。

```powershell
$study = '.\build-study\Release\workflow_study.exe'
& $study '课程.pptx'                            # 默认图文讲义
& $study '课程.pptx' --refine-plan              # 编写前额外复核每批的分节方案
& $study '课程.pptx' --review                   # 教学模式，逐节审阅、选择性修订、导出对照报告
& $study '课程.pptx' --classic --review         # 经典模式，保留原稿并导出核对清单
& $study '课程.pptx' --refine-plan --review     # 同时开启规划复核和正文审核
& $study '课程.pptx' --vision --redraw          # 另发图像给已配置的视觉服务，按需重绘
& $study '课程.pptx' --vision --redraw --illustrate  # 另生成一幅导读插画
& $study --summary '课程.pptx'                  # 原来的快速摘要模式
```

`--vision` 会在文字密钥提示前发送图片，需要先配置独立视觉服务。`--illustrate` 会把前六节的标题发给独立生图服务并在讲义中插入一张标明来源的导读插画。两个选项均可能计费，默认关闭。`--summary` 沿用原来的按页分批摘要、逐页提纲及 `%LOCALAPPDATA%\Renector\progress` 断点，引用不可靠时标注待核对。

使用 DeepSeek 官方地址增强提纲时，程序按 [JSON Output 文档](https://api-docs.deepseek.com/zh-cn/guides/json_mode/) 请求结构化输出。对 `deepseek-flash` 的这类请求关闭[思考模式](https://api-docs.deepseek.com/zh-cn/guides/thinking_mode/)，为 JSON 正文提供 8,192 个输出 token 的上限。其它兼容服务沿用原始请求格式。程序会区分回复截断、空回复、JSON 语法问题、具体字段错误和跨批页码，不打印服务返回的原文。

程序自动执行增强分析和排版，在课件目录生成 `第三章-复习资料.pdf`，重名时依次追加 ` (2)`、` (3)`。窗口最后显示保存路径。无需输入输出文件名或 `--boost`。

交互模式默认使用 [DeepSeek 官方接口](https://api-docs.deepseek.com/zh-cn/) 的 `deepseek-flash`，会发送可见正文和表格。密钥仅在本次运行的内存和文字请求子进程环境中传递，不写入配置、缓存或命令行，也不自动使用已有的 `STUDY_LLM_KEY`。若已同时配置 `STUDY_LLM_URL` 和 `STUDY_LLM_MODEL`，则使用该服务和模型。仅设置其中一项时会提示补全配置。若要完全离线，使用下面指定输出文件名的 `slides` 命令。

### 如何使用正文审核报告

`--review` 仅用于交互讲义和 `slides ... --lecture`，命令行默认关闭。每节编写完成并通过基础校验后，程序向同一文字服务发起审核，发送本节标题、学习目标或规划知识点、可用原页文字与表格，以及完整初稿（含自测题和答案）。每节基础审核最多一次，开启自动恢复时重试计入共享额度。审核不额外发送原图。教学模式可自动修订，经典模式及显式 `slides ... --lecture` 仅生成建议。启用前确认课件与初稿适合发送给该服务。

例如生成 `课程-复习资料.pdf` 时会在旁边写入 UTF-8 文本 `课程-复习资料.review.txt`。两份文件都可能包含课件原文，请妥善保存。交互模式在任一输出重名时自动编号，显式指定输出时拒绝覆盖。建议先看报告前半部分的待核对小节。

- **建议核对**。按原课件页码、原文引句和初稿内容块定位，查看问题及修改建议。内容块按初稿从 1 编号，包含表格和自测题。整段漏讲时可以没有块号。本地检查发现未引页或知识点缺少讲解编号，也会单独列出。
- **未完成审核**。本节原文与初稿合计超过 24,000 个序列化字符时跳过该节审核请求。模型返回无效 JSON 或结论与问题清单矛盾时，保留原稿。教学模式按条剔除无效引用、无效替换或冲突改稿，保留其他有效意见，该次不完整审核不写断点。经典模式遇到无效引用会丢弃该节审核结果。
- **未发现问题**。表示模型未报告问题且本地覆盖检查没有缺口。仍需对照原课件核实图示和重要结论。

授权、余额或断点写入失败会停止后续请求。未开启自动恢复时，网络错误、空回复和回复截断也会停止任务。交互模式单独保存通过校验的审核结果，教学模式各阶段按提示词和实际输入匹配断点。更新编写提示词后可以复用输入和提示词均未改变的规划，旧版正文可能需要重新请求。中断后用同一课件和参数重跑，未通过校验的结果不复用。成功导出后清理本次使用的断点。显式 `slides ... --lecture` 不使用交互断点。

## 命令行与构建

已编译 Release 版时，在项目根目录运行 `.\build-study\Release\workflow_study.exe --help` 查看中文帮助。也可使用 `-h`、`help`、`/?` 或 `slides --help`。查看帮助无需模型或排版引擎，不会生成文件。

在项目根目录执行。以下命令使用 Visual Studio 多配置生成器。单配置 Ninja 的可执行文件直接位于构建目录下。

```powershell
cmake -S . -B build-study -G "Visual Studio 17 2022" -A x64 -DBUILD_TESTING=ON
cmake --build build-study --config Debug
.\build-study\Debug\workflow_study.exe 递归 .\build-study\recursion.pdf
.\build-study\Debug\workflow_study.exe queue .\build-study\queue.pdf
ctest --test-dir build-study -C Debug -R study_nodes --output-on-failure
```

需要 C++20、CMake 3.20+ 和 Python 3.10+。Python 仅使用标准库。可用 `-DPython3_EXECUTABLE=...` 指定解释器。移动源码目录后请重新配置并构建。核心库不依赖 Python、数据库、网络库或排版工具。

输出目录须存在，已有同名 PDF 会保留。中间文件位于输出目录下单独创建的临时文件夹，正常返回或抛出异常时清理。使用私人目录存放课程资料。程序返回 0 表示已导出，1 表示参数、文件路径或建图有误，2 表示工作流执行失败。

## 离线读取 PowerPoint 课件

在项目根目录运行。已配置并编译过的电脑可直接执行最后一条，输入文件名换成自己的课件，输出选择新路径。

```powershell
python tools/setup_study.py slides
cmake -S . -B build-study -G "Visual Studio 17 2022" -A x64 -DWORKFLOW_STUDY_SLIDES=ON -DBUILD_TESTING=ON
cmake --build build-study --config Release --parallel
.\build-study\Release\workflow_study.exe slides "计算机基础 第三章.pptx" "第三章复习.pdf"
```

`slides` 安装组只下载解析源码。新电脑还需配置下方任一排版引擎。首次启用 `WORKFLOW_STUDY_NATIVE` 时课件开关默认随之开启，已有构建可显式指定 `-DWORKFLOW_STUDY_SLIDES=ON`。可用 `ctest --test-dir build-study -C Release -R study_slides --output-on-failure` 验收。

1. [DocumentImportTask](<tasks/document_import_task.cpp>) 读取标准 OOXML `.pptx` 的演示顺序、标题、正文、嵌套组合和表格。跳过隐藏页，保留原页码。C++ 读取不依赖 PowerPoint。输入上限 128 MiB，最多 1000 页，单个读取的 XML 上限 8 MiB，累计上限 64 MiB。
2. [ReviewNotesTask](<tasks/review_notes_task.hpp>) 保留原页码、标题、段落层级、表格行列和图片标记。同页普通段落去重，表格保留重复行。提纲上限 2 MiB。暂不支持 OCR 或复杂公式还原。默认要求有可读文字。纯图片课件可用 `--images`。旧 `.ppt` 请先另存为 `.pptx`。
3. [MaterialTask](<tasks/material_task.hpp>) 用课件文件名标注来源，沿用已有 PDF 引擎。课件默认离线，不依赖 SQLite。

### 按章节整理

在项目根目录执行以下离线示例。省略 `--sections` 时沿用原来的逐页提纲。

```powershell
.\build-study\Release\workflow_study.exe slides "tests\2026-网络工程第1章.pptx" "第一章分节提纲.pdf" --sections
```

[SectionNotesTask](<tasks/section_notes_task.hpp>) 识别标题中的 `第一章`、`第2节`、`1.2`、`1.2.3` 等编号。同号续页和后续无编号页按顺序归入当前节。过长或没有编号的段落分成每批最多 12 张可见页的小节，尽量在新标题处均衡切分。可通过构造函数第二个参数调整页数。课件中的标题必须能被导入器识别。全程保留原始页码，按顺序排成一份 PDF。

配置好下一节的模型后，可同时使用 `--sections --boost`。**每个有正文的小节单独发起一次请求，可能多次计费。** 每次最多 24,000 个序列化字符，生成本节的 1 至 5 个主题及自测题。只有标题或图片的小节保留在 PDF 中，跳过请求。引用其他小节的页码会触发错误。任一节失败时报告轮次，停止后续请求，不输出残缺的 PDF。尚无断点恢复，重新运行会再次处理前面的小节。

### 用 `--boost` 生成重点与自测题

配置一个支持 OpenAI Chat Completions 的服务。把以下示例中的地址和模型名换成实际值。如果服务需要鉴权，由本地凭据管理器为当前进程设置 `STUDY_LLM_KEY`，不要把密钥写入仓库。远程地址必须使用 HTTPS，本机回环服务可用 HTTP。

```powershell
$env:STUDY_LLM_URL = 'http://127.0.0.1:8000/v1/chat/completions'
$env:STUDY_LLM_MODEL = 'your-model-name'
.\build-study\Release\workflow_study.exe slides "计算机基础 第三章.pptx" "第三章精读.pdf" --boost
```

`--summary` 和 `--boost` 会把可见且有正文的幻灯片页码、标题、正文和表格文本发给配置的文字服务。请先确认这些文字可以分享。文字请求不含原文件、文件名、图片、隐藏页和演讲备注。`--summary` 自动分批。单独添加 `--boost` 时只请求一次，提纲超过 24,000 个序列化字符会在请求前停止。可改用 `--summary` 或加上 `--sections` 分节处理。

模型按[提示词和返回约定](<adapter.py>)整理 1 至 5 个重点，每个主题附原页码、易错点和一道自测题。PDF 先介绍本章主线和考点，再按课件顺序展开正文，最后集中列出易错点、自测题和参考答案。程序验证必填字段和引用页码，结论仍需对照课件。格式错误、引用越界或请求失败时不重发，也不写入残缺的 PDF。

### 整章讲义

`--lecture` 适用于需要重组跨页主题和编写连贯正文的课件。与 `--boost`、`--sections` 互斥。使用前按上节配置服务并确认材料可以分享。**执行一次会向配置的服务发送一次章节规划请求和每节一次正文请求，可能多次计费。** 可加 `--refine-plan`，最多再发送一次规划复核请求。

```powershell
.\build-study\Release\workflow_study.exe slides "tests\2026-网络工程第1章.pptx" "第一章讲义.pdf" --lecture
```

编译时需开启 `WORKFLOW_STUDY_SLIDES`，并在配置时有本地 nlohmann/json 3.12.0 头文件。已有 `native` 依赖时可直接重新配置并构建。只装过 `slides` 时运行 `python tools/setup_study.py native`，然后重新执行前文的 CMake 配置与编译命令。旧的离线模式仍可单独构建。

1. `plan` 发送有正文或表格的可见页页码及每页至多 360 个 UTF-8 字节的开头摘录。每个原页必须且只能分配一次，允许不连续页组合。上限为 48 节，每节 12 个正文页、24 个计划知识点。
2. `chapters` 逐节发送全章标题列表、当前节的编号、标题、知识点和本节原页文字及表格。每个请求的用户输入最多 24,000 个字符。文件名、隐藏页、图片、演讲备注不发送。模型输出为纯文本内容块，公式按文字展示。图片和仅有标题的原页在讲义中保留回查提示。
3. `coverage` 核对章节顺序、原页引用和知识点编号。每个计划知识点必须在正文段落中标出，每个原页必须在自测题以外引用。程序无法判断规划是否遗漏概念或正文解释是否准确。每节须附自测及答案，排版时统一放在全章末尾。计划或草稿错误时停止，不导出半成品，不自动重试。重跑将重新请求已完成的小节。

#### 迭代节点接入

[单节子图工厂](<tasks/lecture.cpp>) `MakeLectureNoteGraph(write)` 接受一个从 `const SectionInput&` 返回 `SectionDraft` 的回调。用本地函数替代模型也可以执行。迭代容器只需调用下列接口。

```cpp
using Iterate = IterationTask<SectionInput, SectionDraft>;
auto body = MakeLectureNoteGraph(write);
Iterate iterate(std::move(body), "sections", "drafts");
```

父图输入为 `std::vector<SectionInput>`，子图从 `item` 读取当前节并写入 `result`。`index` 从零开始，模型交互中的小节 ID 和知识点编号从 1 开始。父图收到 `std::vector<SectionDraft>`。类型定义见[讲义接口](<tasks/lecture.hpp>)。本地测试无需密钥，也不会向外部模型发请求。

传入 `MakeLectureNoteGraph(write, review)` 时，`writer` 把初稿写到 `draft`。[逐节审核节点](<tasks/section_review_task.hpp>) 读取 `item` 和 `draft`，再将带有 `SectionDraft::review` 的原稿写到 `result`。`coverage` 汇总各节结果及本地覆盖缺口，交给[报告生成器](<tasks/review_report.hpp>)。省略审核回调时，`writer` 直接写到 `result`，不额外请求或生成报告。

教学模式调用 `MakeLectureNoteGraph(write, review, true)`，审核先写入 `audited`，`revision` 生成 `result`。`SectionDraft::blocks` 保存初稿，`revised` 仅在采用改稿时存在。`coverage` 将最终文字交给排版节点。

```powershell
$env:STUDY_TEST_LECTURE = '1'
python -I tests/study/test_slides.py build-study/Release/workflow_study.exe -v -k lecture
```

### 课件插图与重绘

使用构建时选中的 Python。图片提取和生图需要 Pillow，矢量图需要 PyMuPDF。可在项目的 Python 环境中执行 `python -m pip install Pillow PyMuPDF`。不启用这些功能的原有命令不需要两个库。以下例子在项目根目录执行。

```powershell
$study = '.\build-study\Release\workflow_study.exe'
& $study slides "tests\2026-网络工程第1章.pptx" "图文提纲.pdf" --sections --images
& $study diagram "examples\study\diagrams\campus.json" "园区网.pdf"
& $study diagram "examples\study\diagrams\campus.json" "园区网.svg"
```

**以上三条可以离线运行。** `--images` 可搭配 `--sections`、`--boost`、`--lecture`，后两种文字模型模式仍会发送文字。每张有图的可见页最多在正文中插入一张图。整章模式下跟随首次正文引用，未引用的图片页放在回查区。图文模式在执行结束时清理临时文件。

1. [ImageExtractTask](<tasks/image_tasks.hpp>) 根据实际播放顺序读取嵌入图片，跳过隐藏页与隐藏形状、应用裁剪、去除元数据。受本机解码器限制，WMF、EMF 在部分平台上需要整页渲染。
2. `DocumentRenderTask` 自动还原复杂图页。工作台和命令行优先用 `STUDY_SOFFICE` 或 PATH 中的 `soffice`，也可选装项目独立的本地渲染器。后者需要 Node.js 22.19 以上，在项目根目录运行 `npm install --prefix .deps/renector-renderer --ignore-scripts --save-exact @deepseek-ai/libreoffice-kit@0.2.5`。安装后转换在本机运行，使用 PyMuPDF 或 `pdfinfo` 和 `pdftoppm` 转图。
3. [静态副本](<slide_render.py>) 用嵌入对象的静态预览替换对象本体，移除嵌入二进制和对应关系。遇到外链、宏、缺少预览的对象或 SVG 时跳过自动转换。对可能溢出的组合图标签仅在临时副本里适当调小字号，原件不变。无法恢复时，多图中的孤立组件不作为讲义插图。
4. [组合图处理](<slide_images.py>) 按对象框和像素边界保留主机、标注、连线等。边界不明确时保留整页。仅完整图像精确相同时合并，保留同图所在页号。教学模式优先按正文引用与指定图页配图，其次考虑邻近且标题明确匹配的纯图页。无法确定归属、缺图或只提到局部时保留回查信息。补图不改正文来源或模型审核结论。
5. 命令行可用 `$env:STUDY_SLIDES_PDF = 'D:\课程\原课件导出.pdf'` 提供本地同源整页 PDF。请确保导出包含全部原页、顺序一致，程序只能检查页数。该路径只用于本地插图，不可与 `--vision` 同用。用完可执行 `Remove-Item Env:STUDY_SLIDES_PDF` 清除本终端的变量。工作台只需选择 PPTX，忽略该环境变量。

统计中的“可用插图”和“未能完整还原”可能重叠。一页有多张图片或组合图形而只能提取局部时，会同时计入两项。课件包含嵌入对象、缺少可用的整页转换器时，配置同源 PDF 可帮助还原流程图、连线和并排的执行步骤。视觉节点只能分析实际提取到的画面。

#### 视觉模型与独立生图

以下命令需要自行配置的模型服务。三个服务的密钥相互独立，使用环境变量注入。远程仅接受 HTTPS，本机回环可使用 HTTP。请先确认材料允许发送并了解计费方式。

| 服务 | 完整地址和模型名 | 可选密钥 | 请求范围 |
|---|---|---|---|
| 文字 | `STUDY_LLM_URL`、`STUDY_LLM_MODEL` | `STUDY_LLM_KEY` | 原有 `--boost`、`--lecture` 等模式 |
| 视觉 | `STUDY_VISION_URL`、`STUDY_VISION_MODEL` | `STUDY_VISION_KEY` | 支持图像输入的 Chat Completions。每个可用图页请求一次，可能多次计费 |
| 生图 | `STUDY_IMAGE_URL`、`STUDY_IMAGE_MODEL` | `STUDY_IMAGE_KEY` | 兼容 Images Generations。一次提交一条提示词，要求 `data[0].b64_json`，不跟随图片链接 |

```powershell
& $study slides "课程.pptx" "读图提纲.pdf" --vision
& $study slides "课程.pptx" "图文讲义.pdf" --lecture --vision --redraw
& $study image "白底、蓝绿色的校园机房教学示意图，无文字" "机房.png"
```

`--vision` 自动启用图片处理，会提交原图或整张可见幻灯片的画面，包括画面上的文字。视觉说明带 AI 标识，加入章节材料。与文字模型模式组合时说明也会发送给文字服务。视觉服务错误或说明无效时停止，不自动重试。取消在两次调用之间生效，已发出的同步请求可能仍然计费。

`--redraw` 需显式搭配 `--vision`，复用同一次回复中的图形描述。本地绘图失败时保留原图。重绘能检查结构、引用与部分排版问题，箭头方向和知识准确性仍需对照原页。独立 `image` 命令只发送提示词，生成单独的 PNG，不自动插入教材。

#### 矢量图描述

参考[校园网样例](<diagrams/campus.json>)。`type` 支持 `hierarchy`、`topology`、`flowchart`、`sequence`、`packet`。必须提供 `title` 和 `nodes`，节点用唯一 `id`、`label` 和可选的 `role` 表示。`normal`、`primary`、`focus`、`error` 由[共享图形样式](<diagram.py>)统一设色。`edges` 中用 `from`、`to` 连接节点，可附 `label` 和布尔值 `directed`。拓扑图默认无向，时序图按消息数组顺序绘制，字段图按节点顺序排列且不设边。首版最多 12 个节点、18 条连线，复杂跨层边、流程环路及放不下的长标签会被拒绝。输出文件必须为新路径。

### 课件讲义版式

[排版处理](<slide_notes.py>)按标题合并相邻同名页，在小节旁标出课件页码范围。短术语可同行列举，编号条目保留原序号，默认标注图片原页。12 页起生成独立目录，正文另起一页。目录和各级章节标题统一使用蓝色，目录优先列出两级标题，条目较多时只列一级。XeLaTeX 多次排版以更新目录，排版本身不会增加模型调用。

普通段落和自测题直接排成正文。主线、易错点和参考答案分别用蓝、红、青绿三线框提示。连续同构的术语释义和原有多列数据使用黑色三线表，纵跨全表的单元格移到表下说明。单列提纲、单行记录、超过六列或含超长单元格的表格按行排为可换页的文字。复杂的局部合并和图中标注需回查原页。单条 Markdown 笔记仍沿用原有 ReviewNotes 版式。

[课件构建配置](<../../cmake/StudySlides.cmake>) 使用 [Aspose.Slides FOSS for C++ 26.9.0](https://github.com/aspose-slides-foss/Aspose.Slides-FOSS-for-Cpp/tree/v26.9.0)、[miniz 3.1.2](https://github.com/richgel999/miniz/releases/tag/3.1.2) 与 [pugixml 1.16](https://github.com/zeux/pugixml/releases/tag/v1.16)。导入器只读取必要的 XML，通过 Aspose 的 `InMemoryOpcPackage`、`RelationshipsManager` 和 `SlidePart` 处理包内关系和幻灯片。这些类型属于上游内部接口，升级时须重新验证。

## 本地依赖与原生构建

在 Windows x64 上使用 Python 3.12+ 运行[安装脚本](<../../tools/setup_study.py>)。脚本按固定版本下载并校验官方发行文件，存放在项目根目录的 `.deps`，不修改系统 PATH。重复运行可复用通过校验的压缩包。下面的命令在项目根目录执行。

```powershell
python tools/setup_study.py all --warm-tectonic
cmake -S . -B build-study -G "Visual Studio 17 2022" -A x64 -DWORKFLOW_STUDY_NATIVE=ON -DBUILD_TESTING=ON
cmake --build build-study --config Release --parallel
ctest --test-dir build-study -C Release --output-on-failure
```

只需要 C++ 依赖可运行 `python tools/setup_study.py native`。只需要两个排版工具可运行 `python tools/setup_study.py tools`。`--warm-tectonic` 额外联网获取 TeX 资源，首次可能需要数分钟。它用内置示例和本地模拟提示试排，无需模型密钥。

打开 `WORKFLOW_STUDY_NATIVE` 时，[CMake 配置](<../../cmake/StudyDependencies.cmake>)为学习程序提供 `workflow_study_deps`，包括 SQLite 3.55.0（FTS5、默认开启外键）、静态 libcurl 8.24.0（Windows 使用 Schannel）和 nlohmann/json 3.12.0。开关默认关闭，常规配置不会联网。[原生测试](<../../tests/study/native_test.cpp>)通过内存数据库和本机 HTTP 服务验证中文 JSON 往返。实际题库、持久化和模型请求的 C++ 迁移仍在计划中。

## 选择 PDF 引擎

默认优先使用 PATH 中的 XeLaTeX，缺少时自动尝试 Typst。显式选择的引擎失败时会报错。切换引擎无需重新编译 C++。

```powershell
$env:STUDY_PDF_ENGINE = 'typst'
.\build-study\Release\workflow_study.exe recursion .\build-study\typst.pdf
$env:STUDY_PDF_ENGINE = 'tectonic'
.\build-study\Release\workflow_study.exe recursion .\build-study\tectonic.pdf
Remove-Item Env:STUDY_PDF_ENGINE
```

| `STUDY_PDF_ENGINE` | 运行条件和版式 |
|---|---|
| `typst` | Typst 0.15.1 可直接离线使用，需要系统中文字体，如思源黑体或微软雅黑。[轻量模板](<lesson.typ>)支持三线框、手写署名、模型名称和矢量图标。简单行内算式按文本排版。 |
| `tectonic` | Tectonic 0.17.0 使用 ReviewNotes。首次运行 `python tools/setup_study.py tools --warm-tectonic`，日常导出只读本机缓存。新增宏包需另行预热。临时副本使用[字体与宏包适配](<tectonic-fonts.tex>)，跳过 `microtype`，原模板不变。 |
| `xelatex` | 使用系统 XeLaTeX 和原版 ReviewNotes，需 `ctex`、`tcolorbox`、`microtype`、TeX Gyre Heros 和中文字体。 |

## 节点与数据

[建图入口](<main.cpp>)每次创建新的 `Context`。边控制执行顺序，键名约定输入和输出。启用模型后，资料节点同时依赖知识库和模型，模型失败会跳过资料生成。

| C++ 节点 | 从 Context 读取 | 写回 Context | 作用 |
|---|---|---|---|
| [KnowledgeBaseTask](<tasks/knowledge_base_task.hpp>) | `topic` 字符串 | `knowledge`，包含条目 ID 和正文 | 在本地目录中按精确 ID 或唯一关键词查一篇笔记 |
| [LLMTask](<tasks/llm_task.hpp>) | `knowledge` | `hint` 字符串 | `--llm` 生成一句笔记提示，课件 `--boost` 返回经校验的主题分析 JSON |
| [MaterialTask](<tasks/material_task.hpp>) | `knowledge`、可选 `hint` | `pdf` 文件路径 | 用 [ReviewNotes](<ReviewNotes/review.sty>) 或 Typst 生成讲义，标题下保留条目 ID，页脚显示作者和参与者 |

各节点遵守 `ITask`。要换成其他模型或排版方式，可以在建图时替换 `GenerateHint` 或 `RenderLesson`。当前由 [C++ 服务代码](<services.hpp>)启动 [Python 适配器](<adapter.py>)管理 HTTP、JSON 和 PDF 排版。等待外部调用期间不能即时取消，笔记提示和课件分析的套接字超时分别为 30 秒和 120 秒，日常排版进程限时 60 秒。

## ReviewNotes 期末复习模板

[工作流入口模板](<lesson.tex>)沿用[空白讲义](<ReviewNotes/starter.tex>)的标题、章节、三线框和署名。单条笔记直接排正文，省略独立目录页。每次生成都会读取 [样式](<ReviewNotes/review.sty>)、署名预设和字体图标，无需重新编译 C++。离线版仅显示配置中的作者。

模型成功参与时，三种引擎都从[本地图标预设](<ReviewNotes/ai-presets.json>)匹配署名。`deepseek-flash`、`deepseek-v4-pro` 和 `vendor/DeepSeek-V4-Pro` 会保留原模型名并显示 DeepSeek 鲸鱼。设置 `STUDY_LLM_CREDIT` 可优先指定署名，例如 `deepseek` 显示品牌名 `DeepSeek` 和图标。未匹配或图标文件缺失时只显示文字。

二级标题支持 `## [例题] 看一次入队` 这种标记。可选类型有 `知识点`、`定义`、`例题`、`考点`、`自测`、`答案`、`易错点`、`记忆`、`步骤`、`定理` 和 `证明`。无标记的段落使用知识点框。更改 [模板选项](<ReviewNotes/README.md>) 可以切换紧凑排版和隐藏答案。只有明确标记为 `[答案]` 的区块支持隐藏。

## 添加知识条目

参照[递归](<knowledge/recursion.md>)和[循环队列](<knowledge/queue.md>)，在同一目录新增 UTF-8 编码的 `.md` 文件，文件名去掉后缀即 ID。可直接修改笔记和模板，下一次运行时读取。主题查询区分大小写，正文检索采用连续子串，多个命中时用 ID 精确指定。每篇笔记最多 64 KiB，顶层目录不放其他说明文件。

```markdown
# 栈为什么后进先出？

## [定义] 规则
压栈和弹栈都只操作栈顶。

## [自测] 自己试一试
先压入 2，再压入 7。弹出的第一个数是多少？

## [答案] 对照答案
先弹出 7。此时 2 回到栈顶。
```

当前识别一个一级标题、若干二级标题及正文，每一行排成一段。`$f(3)=6$` 一类的基本算式可直接排版。复杂公式可由开发者在受信任模板中添加。正文与模型提示中的 TeX 控制字符按文本处理，XeLaTeX 关闭 shell escape。模板本身有执行能力，只应使用自己审阅过的模板。

## 可选的大模型提示

默认离线。只有显式使用 `--llm` 时才会把选中笔记的完整正文（包括答案）发给指定服务，用于生成提示。运行前确认有权分享该条目。示例不上传整个知识库、个人答题记录或其他上下文。

提供 OpenAI 兼容的 Chat Completions 完整端点和模型名。下面假设本机已启动兼容服务，请替换为实际设置。远程服务使用 HTTPS。需要密钥时由本地密钥管理工具注入 `STUDY_LLM_KEY`，无需将密钥写入源码、笔记或命令行。

```powershell
$env:STUDY_LLM_URL = 'http://127.0.0.1:8000/v1/chat/completions'
$env:STUDY_LLM_MODEL = 'your-model-name'
.\build-study\Debug\workflow_study.exe recursion .\build-study\recursion-hint.pdf --llm
```

模型服务应返回 `choices[0].message.content` 中的非空短文本，最多 180 个字符。请求不跟随重定向。调用失败会在节点报告中显示原因，移除 `--llm` 可单独运行离线流程。[集成测试](<../../tests/study/test_study.py>)仅访问本机模拟接口，不消耗模型额度。

## 下一批学习节点

[Task 实现清单](<../../docs/TASKS.md>)集中记录开发顺序和验收场景。下一步先接入 SQLite 和 `QuestionRepository`，验证重启后仍能按知识点查题，再实现 `QuizTask` 抽题和 `GradeTask` 评分。
