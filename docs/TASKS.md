# 个人学习系统 · Task 实现清单

**下一步先接入 SQLite，跑通按知识点查题，再做 `QuizTask` 和 `GradeTask`。** 第一个目标是把两道递归题写入本地题库，关闭并重新打开数据库后，仍能按知识点查到它们。

共规划 15 个学习节点。下方复选框记录代码和本地测试进度。已实现节点列出当前的 `Context` 键，待开发节点的字段名是设计建议，落地时按实际接口更新。四则运算和用户自定义扩展单独列在末尾。

## 已接入的学习节点

- [x] **[KnowledgeBaseTask](<../examples/study/tasks/knowledge_base_task.hpp>) · 知识库检索**  
  `topic` → `knowledge`。从本地 Markdown 笔记按条目 ID 或唯一关键词取回原文。用 `recursion` 和“递归”应找到同一篇笔记。无匹配或多个关键词命中时给出原因，下游跳过。
- [x] **[LLMTask](<../examples/study/tasks/llm_task.hpp>) · 大模型提示**  
  `knowledge` → `hint`。显式启用后，仅把选中的一篇笔记发送给配置的模型服务。已用本地模拟接口验证正常返回、鉴权失败和异常响应。
  - [ ] **真实模型联调**。用获准发送的样例检查提示内容、模型署名和错误报告，确认密钥不会出现在报告中。
- [x] **[MaterialTask](<../examples/study/tasks/material_task.hpp>) · 生成 PDF 讲义**  
  `knowledge`、可选 `hint` → `pdf`。用 [ReviewNotes 模板](<../examples/study/ReviewNotes/README.md>) 和 XeLaTeX 排版。验证中文、公式、知识来源、作者署名，已有同名文件保持原样。

[运行和配置说明](<../examples/study/README.md>) · [建图代码](<../examples/study/main.cpp>) · [集成测试](<../tests/study/test_study.py>)

## SQLite 数据层（待实现）

`Context` 负责在一次运行中传递数据。SQLite 保存跨运行使用的题库、作答和学习记录。应用层创建数据库连接和 Repository，通过构造函数把对应的 Repository 传给任务，并确保它们在任务执行期间存活。工作流核心库保持独立，现有 Markdown 知识库和 PDF 示例继续可用。

### 先完成题库查询

- [ ] **接入 SQLite 原生 C API**。在 CMake 中为学习应用单独配置数据库依赖。用临时数据库做测试，避免改动个人学习记录。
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

- [ ] **`DocumentImportTask` · 导入课程资料**  
  输入获准使用的课件、课程 ID 和资料版本。输出 `documents`，保留文档 ID、逐页原文、页码及来源。  
  **验收**　导入一份带文本的 PDF，能定位原页。重复导入同一版本不重复建档，扫描页无法提取文字时标记待处理。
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

## 完成一个节点后

1. 在 [ITask](<../include/core/itask.hpp>) 接口下实现 `run()`，记录实际输入输出键和 C++ 类型。
2. 至少跑通一个正常场景和一个异常场景，检查任务失败时依赖节点的状态。
3. 在对应条目补上实现及测试链接，勾选完成项。真实服务、人工复核等尚未验证的部分单列保留。
