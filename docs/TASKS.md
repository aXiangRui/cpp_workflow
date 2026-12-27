# 个人学习系统 · Task 实现清单

**PPTX → PDF 已支持离线逐页提纲。** 运行方式见[学习示例](<../examples/study/README.md>)，设计见[接口设计 02](<API-02.md>)（[PDF 版](<API-02.pdf>)）。

共规划 16 个学习节点。下方复选框记录代码和本地测试进度。已实现节点列出当前的 `Context` 键，待开发节点的字段名是设计建议，落地时按实际接口更新。四则运算和用户自定义扩展单独列在末尾。

长期规划见[通用与特用节点库](<NODE-LIBRARY.md>)，含 19 个通用节点、52 个特用节点和[课件分节迭代方案](<NODE-LIBRARY.md#课件分节迭代>)。两份清单有重叠，开发进度以本页为准。

本轮优先按[复习资料整合分工](<NODE-LIBRARY.md#复习资料整合分工>)推进。先用三个小节验证正文编写、顺序汇总和 PDF 排版，再扩大到整章。节点库的长期分类不代表本轮都要开发。

## P0 · 从课件生成复习讲义

- [x] **[DocumentImportTask](<../examples/study/tasks/document_import_task.cpp>) · 导入课件**。`input_path` → `documents`。支持文字型 PPTX，保留幻灯片顺序、标题、要点、表格和原页码。标记图片页。旧版 `.ppt` 提示转换。
- [x] **[ReviewNotesTask](<../examples/study/tasks/review_notes_task.hpp>) · 整理复习内容**。`documents` → `knowledge`。按页整理，普通段落同页去重，标出来源，输出 `Knowledge{id, text}`。`ReviewTask` 仍只负责评分后的错因复核。
- [x] **接入现有 `MaterialTask`**。从输入路径建图，以文件名标注来源。[专项测试](<../tests/study/test_slides.py>)覆盖页码、中文、同名文件保护及失败清理。保留原有笔记入口。
- [x] **可选模型分析 `--boost`**。单次请求生成带原页码的重点、易错点、自测题与参考答案，保留逐页提纲。已通过本机模拟服务测试。
- [x] **课件讲义排版**。按相邻同题页整理正文，区分段落、编号、图示和多列表格。LaTeX 与 Typst 共用[讲义结构](<../examples/study/slide_notes.py>)，长讲义支持简明目录。
- [x] **[IterationTask](<../include/tasks/iteration_task.hpp>) · 顺序迭代**。每项执行独立子图并按序收集，支持取消和失败定位。见[核心测试](<../tests/core/iteration_tests.cpp>)。
- [x] **[SectionNotesTask](<../examples/study/tasks/section_notes_task.hpp>) · 分章节整理**。`--sections` 按连续编号与页数限制分节，逐节整理后合并。叠加 `--boost` 时逐节校验引用，仅向有正文的小节发起请求。见[使用说明](<../examples/study/README.md#按章节整理>)。
- [x] **单节接口与联调样例**。已提供 [SectionInput 和 SectionDraft](<../examples/study/tasks/lecture.hpp>) 与[三节模拟测试](<../tests/study/test_slides.py>)，包含不连续页、表格和待核对图示。
- [ ] **项目作者 · 章节迭代接入**。复用 `IterationTask`，将 `SectionNotesTask` 中的单节处理替换为可注入的编写子图。先用本地假数据验证顺序、隔离、取消和失败定位。
- [x] **助手 · 单节编写与排版**。[独立入口 `--lecture`](<../examples/study/README.md#整章讲义>) 直接复用主项目的顺序迭代节点。`LectureNoteWriter` 校验结构化内容，`MaterialTask` 根据 `knowledge` 和 `lecture` 排出正文、表格、重点框、自测和参考答案。
- [x] **助手 · 教学规划与核对**。[OverviewTask 与 SyllabusTask](<../examples/study/tasks/teaching_plan.hpp>) 按学习目标组织全章，记录取舍和图页归属。[审阅与修订](<../examples/study/tasks/teaching_review.hpp>) 保留初稿，按块检查替换条件。[讲义图](<../examples/study/tasks/lecture.cpp>) 汇总引用缺口并导出图文讲义。经典模式仍检查逐点覆盖。实际讲解是否正确充分还需人工核实。
- [ ] **双方 · 整章验收**。验证原有离线入口、分节整合与输出质量。原有例题提取、复杂插图重绘及 OCR 后续按课件需要扩展。

## 图片与教学插图

入口与依赖见[图片命令说明](<../examples/study/README.md#课件插图与重绘>)和[图片任务接口](<../examples/study/tasks/image_tasks.hpp>)。

- [x] `ImageExtractTask` 从可见课件页提取图像，`DocumentRenderTask` 处理复杂页并回退到可用原图。已用课件同源 PDF 验证页码映射。
- [x] `ImageAnalyzeTask` 逐页调用视觉模型，说明进入 `documents`，供讲义编写和排版使用。
- [x] `DiagramRenderTask` 从本机 JSON 或视觉结果生成五类矢量示意图，支持 PDF 与 SVG。
- [x] `ImageGenerationTask` 用独立提示词生成 PNG。视觉与生图均已用本机模拟接口验证。
- [ ] 在有独立 LibreOffice 的机器上实测自动转换。使用允许上传的样例验收真实模型的读图、重绘和生图质量。

## 已接入的学习节点

- [x] **[KnowledgeBaseTask](<../examples/study/tasks/knowledge_base_task.hpp>) · 知识库检索**  
  `topic` → `knowledge`。从本地 Markdown 笔记按条目 ID 或唯一关键词取回原文。用 `recursion` 和“递归”应找到同一篇笔记。无匹配或多个关键词命中时给出原因，下游跳过。
- [x] **[LLMTask](<../examples/study/tasks/llm_task.hpp>) · 大模型提示**  
  `knowledge` → `hint`。`--llm` 使用一篇选中的笔记，课件 `--boost` 使用可见页的文字提纲。已用本地模拟接口验证正常返回、鉴权失败和异常响应。
  - [ ] **真实模型联调**。用获准发送的样例检查提示内容、模型署名和错误报告，确认密钥不会出现在报告中。
- [x] **[MaterialTask](<../examples/study/tasks/material_task.hpp>) · 生成 PDF 讲义**  
  `knowledge`、可选 `hint` → `pdf`。用 [ReviewNotes 模板](<../examples/study/ReviewNotes/README.md>) 和 XeLaTeX 排版。验证中文、公式、知识来源、作者署名，已有同名文件保持原样。

[运行和配置说明](<../examples/study/README.md>) · [建图代码](<../examples/study/main.cpp>) · [集成测试](<../tests/study/test_study.py>)

## LLM 网络通信（待实现）

**产品分支采用 libcurl 和 nlohmann/json，项目自己封装资源管理、模型协议和错误处理。** 现有 [LLMTask](<../examples/study/tasks/llm_task.hpp>) 通过 `Generate` 回调接收模型服务，[Python 适配器](<../examples/study/adapter.py>) 负责 HTTP 请求和 JSON 解析。保留 `knowledge` → `hint` 的调用方式，首版离线讲义无需模型。

### main · 迁移模型请求

- [x] **接入依赖**。通过 [CMake](<../cmake/StudyDependencies.cmake>) 为学习模块配置 libcurl 和 nlohmann/json。[本机联动测试](<../tests/study/test_native.py>)覆盖中文 JSON 收发，实际模型调用仍使用 Python。
- [ ] **封装 HTTP**。由 `CurlHttpClient` 实现 `IHttpClient`，用 RAII 管理连接句柄和请求头。libcurl 负责 HTTP、TLS 和证书校验。沿用远端 HTTPS、本机回环可用 HTTP、禁用重定向和非流式响应上限 1 MiB 的约束。
- [ ] **接入模型服务**。先实现 OpenAI 兼容的 `ILLMProvider`，负责提示词、JSON 及响应校验。在建图时注入 `LLMTask`，只发送选中的笔记。密钥从本地配置读取，日志和错误报告中不记录密钥或笔记正文。
- [ ] **处理取消和失败**。让 `Generate` 把 `TaskRequest::stop_token` 传到网络层，区分取消、超时、网络故障、HTTP 错误和解析失败。模型 POST 请求可能计费，默认不自动重发。后续按服务的幂等保证评估重试策略。
- [ ] **对照验收**。用 `MockHttpClient` 和本机模拟服务检查中文提示、401、429、超时、中途取消、空响应、损坏的 JSON 与超大响应。验收通过后替换 Python 中的模型请求，保留现有排版功能。
- [ ] **后续扩展**。增加 SSE 流式响应，覆盖事件跨数据块、中文字符被拆分和用户中断。按需求复用到 `EmbeddingTask`，再评估通用 `HttpTask` 和并发请求。

### lab · 网络编程练习

先用 Winsock 在本机实现 TCP 收发，再写简单的 HTTP GET 和 POST，观察一次读取只收到部分响应的情况。随后用 libcurl 重写同一请求，练习 RAII 和回调，用相同的本机测试比较结果。SSE 和 Asio 异步编程留到后续。实验代码只连接本地测试服务，产品中的 HTTPS 交给成熟库。

## SQLite 数据层（待实现）

`Context` 负责在一次运行中传递数据。SQLite 保存跨运行使用的题库、作答和学习记录。应用层创建数据库连接和 Repository，通过构造函数把对应的 Repository 传给任务，并确保它们在任务执行期间存活。工作流核心库保持独立，现有 Markdown 知识库和 PDF 示例继续可用。

### 先完成题库查询

- [x] **接入 SQLite 原生 C API**。在 CMake 中为学习应用单独配置数据库依赖。[内存数据库测试](<../tests/study/native_test.cpp>)验证 FTS5 中文写入和查询，不改动个人学习记录。
- [ ] **`Database`**。用 C++ RAII 管理连接，避免重复关闭，每个连接启用并验证外键约束。
- [ ] **`Statement`**。封装 SQL 预编译、参数绑定、逐行读取和资源释放。用含中文与单引号的题干验证读写。
- [ ] **`Transaction`**。显式提交，未提交时析构回滚。模拟一道题写入一半就失败，确认没有残留记录。
- [ ] **首版迁移**。按版本创建下列五张表及查询索引。重复启动不重复建表或插入样例，迁移失败时保留原版本。
- [ ] **`QuestionRepository`**。实现新增题目、按 ID 读取指定版本、按知识点查题。用两道递归题和一道队列题验证查询范围，重启后复查结果。

| 首批表 | 职责与关联 |
|---|---|
| `courses` | 保存课程，例如《数据结构》 |
| `knowledge_points` | 记录所属课程和知识点，例如递归、循环队列 |
| `questions` | 保存稳定的题目 ID，同一道题修订后仍可追溯 |
| `question_versions` | 按题目 ID 和版本保存题干、选项和标准答案，保留旧版供评分 |
| `question_knowledge` | 关联题目与知识点，支持多对多查询，禁止重复关联 |

### 后续按业务需要扩表

| 阶段 | 候选表 | 对应功能 |
|---|---|---|
| 测验与评分 | `quizzes`、`quiz_questions`、`grading_rules`、`attempts`、`answers`、`grading_results` | 领取时固定题目和规则版本，恢复作答并防止重复结算 |
| 知识库和课件 | `chapters`、`knowledge_dependencies`、`documents`、`document_chunks` | 追溯课件原页和前置知识 |
| 学习与计划 | `learning_sessions`、`learning_evidence`、`knowledge_mastery`、`study_plans`、`study_tasks`、`review_schedules` | 保存证据、掌握程度、每日安排和复习日期 |
| 工作流与资源 | `workflow_definitions`、`workflow_runs`、`node_runs`、`generated_materials`、`llm_calls` | 追踪运行、资料路径和模型用量，记录中排除密钥 |

先实现 `QuestionRepository`，再按需要增加 `CourseRepository`、`KnowledgeRepository` 和 `AttemptRepository`。首批五张表只覆盖题库。领取恢复、作答防重与完整事务结算仍属于后续持久化工作。

### 后续检索路线（待实现）

**首版沿用单机 SQLite，暂不部署独立向量数据库。** 向量相似度用于寻找相关资料和相似题目。知识点的前置依赖、分数、通过条件及复测次数由关系表和业务规则确定。

1. **全文检索**。课件切分后，用 SQLite FTS5 建立 `document_fts` 索引。先验证中文分词和专业术语查询，记录关键词检索的命中率和耗时。
2. **本地向量检索**。用 `EmbeddingTask` 编码片段和查询。先用 C++ 逐条计算余弦相似度作为对照，再评估 `sqlite-vec`。优先保存 `document_embeddings`，按需扩展到知识点和题目。用 `IVectorStore` 封装写入、按课程范围检索和删除，隔离不同模型版本及维度。
3. **混合检索与 RAG**。`KnowledgeBaseTask` 提供关键词结果，`VectorSearchTask` 提供语义结果，`RerankTask` 合并去重。将获准使用的原文及出处交给 `LLMTask` 生成讲解，`MaterialTask` 保留引用。证据不足时明确提示，外部模型只接收用户授权的片段。
4. **按实测决定是否升级**。用同一批课程问题比较关键词、向量和混合检索的前几条命中情况、查询延迟与空间占用。若本地检索无法满足规模或并发需求，再评估 FAISS 索引或 Qdrant、Milvus 等独立服务。

## P0 · 完成一次测验与补弱

- [ ] **`QuizTask` · 准备测验**  
  从 `Context` 读取 `knowledge_id`、`used_question_ids` 和题量，通过注入的 `QuestionRepository` 查询候选题。输出 `quiz`，包含题目 ID、题目版本、题干、选项及知识点。供评分使用的答案键单独保存。  
  **验收**　准备两道同知识点的变式题。首次领取一道，复测排除已做题，题库不足时明确提示。学生端看不到标准答案。
- [ ] **`GradeTask` · 客观题评分**  
  输入 `quiz`、`answers` 和领取时固定的 `grading_rule`，通过 `QuestionRepository` 按领取时的题目版本读取标准答案。输出 `grade`，包含总分、逐题得分、错题 ID、判定依据和达标结果。  
  **验收**　门槛为 80 分时，60 分得到 `not_passed`，85 分得到 `passed`。两次节点均执行成功。缺少答案键时报告技术故障，不能把学生记为零分。
- [ ] **`ReviewTask` · 复核错因**  
  输入 `grade`、题目与知识点的对应关系、独立验证题结果和历史证据。输出 `review`，区分已确认薄弱点、待验证项和判断依据。  
  **验收**　树遍历题做错时，先把递归标为待验证。只有独立检查也失败才确认需要补弱，保留其他知识点的有效证据。
- [ ] **`SaveAttemptTask` · 保存一次作答**  
  输入 `instance_id`、`attempt_id`、`submission_id`、答案、评分、证据和规则版本。输出 `receipt`，记录本次结算状态。首版计划使用 SQLite。  
  **验收**　同一提交重发三次只结算一次。相同 ID 携带不同答案时提示冲突。写入中断后可以恢复，技术故障不扣复测次数。
- [ ] **`PlanTask` · 调整学习计划**  
  输入 `review`、可用分钟、任务时长、依赖及锁定项。输出 `plan`，列明新增、保留、延期的任务和理由，或给出时间冲突。  
  **验收**　剩余 32 分钟可以安排 8 分钟补弱、4 分钟复测、15 分钟锁定题和 5 分钟排序。若只剩 10 分钟，提示锁定任务还差 5 分钟，等待用户决定。

## P1 · 扩充资料和复习安排

- [ ] **扩展导入格式和归档**。为已有的课件导入节点增加文字型 PDF 输入、课程 ID 和资料版本。重复导入同一版本不重复建档，扫描页标记待处理。
- [ ] **`ChunkTask` · 文本切分**  
  输入 `documents` 和切分规则，按章节与段落得到 `chunks`。每段保留稳定 ID、文档版本、页码范围及内容摘要值，供全文索引和向量化共用。  
  **验收**　检索到的片段能追溯原页。重复导入不产生重复片段，修改一段后可识别需要更新或删除的索引项。
- [ ] **`ReviewScheduleTask` · 安排后续复习**  
  输入知识点、已保存的作答历史、复习规则和基准日期。输出 `review_schedule`，列出下次复习日期和理由，供 `PlanTask` 安排当天时间。  
  **验收**　固定输入可复现日期。新复测只更新对应知识点，重复提交不会重复安排。

## P2 · 语义检索与阶段报告

- [ ] **`EmbeddingTask` · 文本向量化**  
  输入 `chunks` 或查询文本 `query`，指定模型及版本。分别输出 `embeddings` 或 `query_embedding`，记录模型版本和向量维度，文档向量关联片段 ID。  
  **验收**　相同片段可复用已有结果。更换模型版本时能识别需要重新计算的条目，失败片段可单独重试。
- [ ] **`VectorSearchTask` · 语义检索**  
  输入 `query_embedding`、向量索引、课程范围和返回条数。输出 `vector_matches`，包含片段 ID、原文、相似度、来源和页码。  
  **验收**　用不同措辞查到相同知识点，结果不跨越授权课程范围。无可靠命中时明确返回空结果。
- [ ] **`RerankTask` · 合并与重排序**  
  输入 `query`、`keyword_matches` 和 `vector_matches`。按片段 ID 去重，结合两路排名选出 `matches`，保留原文和页码。  
  **验收**　用“函数调用栈”和“为什么最后调用的函数先结束”分别查询。两路命中同一片段时只展示一次，单路为空时仍可使用另一路，两路均为空时不生成无依据的引用。
- [ ] **`ReportTask` · 生成阶段学习报告**  
  输入统计时间段、已结算的作答、复测记录和计划。输出 `report`，列出掌握变化、待验证项和建议，可交给资料生成环节排版。  
  **验收**　能追溯首次 60 分和复测 85 分的两次记录。技术失败不计入知识错误，证据不足时不推断已掌握。

## 节点怎样串起来

| 触发时机 | 本次执行的任务 | 结束后由应用层处理 |
|---|---|---|
| 查看知识点 | `KnowledgeBaseTask` → 可选 `LLMTask` → `MaterialTask` | 打开讲义或进入练习 |
| 从课件生成讲义 | `DocumentImportTask` → `ReviewNotesTask` → `MaterialTask` | 打开 PDF，提示未识别的原页码 |
| 领取测验 | `QuizTask` | 保存本次题目和规则版本，等待学生作答 |
| 提交答案 | `GradeTask` → `ReviewTask` → `SaveAttemptTask` | 显示结果，决定是否另开验证题或复测 |
| 调整时间 | `ReviewScheduleTask` → `PlanTask` | 让学生接受、修改或拒绝建议 |
| 导入新课件 | `DocumentImportTask` → `ChunkTask` → 建立全文索引，可选 `EmbeddingTask` | 保存课程索引，资料更新后同步清理失效片段 |
| 按问题查资料（规划） | 关键词检索与 `EmbeddingTask` → `VectorSearchTask` 两路汇入 `RerankTask` | 展示原文和页码，按需调用 `LLMTask` 和 `MaterialTask` |

等待作答时结束本轮 DAG。复测时由上层创建新图并传入历史题目 ID。跨运行的数据需要单独保存，`Context` 只服务当前运行。验收可对照[项目计划书中的 L01～L08](<../项目计划书.md#学习流程验收清单>)。

## 其他讨论过的节点

### 四则运算示例

这四个节点都从 `Context` 读取两个 `double`，再写入指定输出键。见[组合示例](<../examples/arithmetic/main.cpp>)。

- [x] [AddTask](<../examples/arithmetic/tasks/add_task.hpp>) 计算 `a + b`，示例输出 `sum`。
- [x] [SubtractTask](<../examples/arithmetic/tasks/subtract_task.hpp>) 计算 `a - b`，示例输出 `difference`。
- [x] [MultiplyTask](<../examples/arithmetic/tasks/multiply_task.hpp>) 计算 `sum × difference`，示例输出 `product`。
- [x] [DivideTask](<../examples/arithmetic/tasks/divide_task.hpp>) 计算 `product ÷ divisor`，示例输出 `answer`。除数为零时报告失败。

### 用户自定义扩展（可选）

- [ ] **`ExpressionTask`**。读取表达式和命名变量，输出数值。用 `(a+b)*(a-b)/c` 验证运算顺序，覆盖缺少变量、非法表达式和除零。
- [ ] **`LuaTask`**。读取授权输入和脚本，返回限定字段。先验证隔离、超时和内存限制，脚本不能直接改写历史成绩。

更早讨论的 `ScoreTask`、`AnalyzeTask`、`GenerateReportTask` 分别归入 `GradeTask`、`ReviewTask`、`ReportTask`。`WeightedScoreTask` 可作为评分规则示例。`LoadAnswerTask` 先由应用层读取作答，需独立复用时再拆分。

## 当前 C++ 写法与协作约定

以下是现有代码中常见的写法。新增代码优先与所在模块保持一致，现有公开接口沿用原拼写。

| 观察点 | 代码中的例子 | 写新模块时可沿用的做法 |
|---|---|---|
| 排版与命名 | [Node](<../include/core/node.hpp>) 使用四空格缩进，多行代码块的左花括号另起一行。类型用 `Node`，私有成员用 `task_` | 类名用大驼峰，私有数据成员以下划线结尾。中文注释解释约束或操作顺序，诊断消息沿用英文 |
| 接口与数据 | [WorkflowGraph](<../include/graph/workflowgraph.hpp>) 有 `AddNode()`、`GetNodes()` 和 `id()`，[Context](<../include/core/context.hpp>) 有 `get()`、`set()` | 延续相邻接口的命名。纯数据用 `struct`，需要保护内部状态的对象用 `class` |
| 所有权 | `Node` 用 `std::unique_ptr<ITask>` 独占任务，禁拷贝、可移动。图通过 `std::span<const Node>` 提供只读访问 | 先说明谁持有资源、谁只借用。封装原生句柄时明确释放、移动和拷贝行为 |
| 状态变化 | [ExecutionState](<../include/scheduler/executionstate.hpp>) 集中检查转换并维护计数，[Scheduler](<../include/scheduler/scheduler.hpp>) 决定后继任务何时就绪 | 先检查前置条件，再更新相关状态。注释解释为何按这个顺序做 |
| 失败场景 | [核心测试](<../tests/core/core_tests.cpp>) 在写入抛异常后检查旧值仍在、新键没有残留 | 每次写入都考虑中途失败的结果。例如网络取消后，确认 `hint` 没有被半条回复覆盖 |

目前 [公共类型](<../include/common/type.hpp>) 中有 `node_id`、`nodeID`、`NodeIDs` 等不同拼写。建议新网络模块内统一使用 `snake_case` 字段名，例如 `status_code`、`stop_token`。这条建议仅适用于新代码，旧接口改名需另行评估兼容性。

## 完成一个节点后

1. 在 [ITask](<../include/core/itask.hpp>) 接口下实现 `run()`，记录实际输入输出键和 C++ 类型。
2. 至少跑通一个正常场景和一个异常场景，检查任务失败时依赖节点的状态。
3. 在对应条目补上实现及测试链接，勾选完成项。真实服务、人工复核等尚未验证的部分单列保留。
