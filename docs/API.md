# C++20 单机 DAG 调度引擎 · 接口设计

本文给出需要编写的类型、方法、输入、返回值与错误约定。建议统一使用 `workflow` 命名空间。只有 `ITask` 需要业务方继承。其余类可以先用具体类型，数据记录按值传递。完整调度过程见[架构与执行规则](<ARCHITECTURE.md>)。

应用层见[接口设计 02 · SQLite、网络通信与课件复习资料生成](<API-02.md>)（[PDF 版](<API-02.pdf>)）。第二册说明如何通过参数绑定防止 SQL 注入、如何限制模型请求和保护凭据，以及如何复用 `MaterialTask` 导出课件复习讲义。

| 开发时要解决的问题 | 对应类型 |
|---|---|
| 如何描述一次任务调用？ | [ITask、Node、Edge](<#task>) |
| 如何让任务传递数据？ | [Context](<#context>) |
| 如何添加依赖、查询入度和根节点？ | [WorkflowGraph](<#graph>) |
| 如何在任务执行前发现环？ | [GraphValidator](<#validator>) |
| 如何查询每次运行的状态？ | [ExecutionState](<#state>) |
| 谁负责领取任务、提交结果和解除依赖？ | [Scheduler](<#scheduler>) |
| 如何执行整张图并取得报告？ | [WorkflowExecutor](<#executor>) |

<a id="task"></a>
## 1. 任务、节点与边

### 标识与执行结果

| 类型 | 字段或取值 | 含义 |
|---|---|---|
| `WorkflowId` | 非空字符串 | 调用方创建图时给定 |
| `NodeId` | 非空字符串，区分大小写 | 同一张图中唯一 |
| `RunId` | 非空字符串 | 执行器每次调用生成，进程内唯一 |
| `TaskRequest` | `workflow_id`、`run_id`、`node_id`、`stop_token` | 三个标识及本次调用的 `std::stop_token` |
| `TaskState` | `succeeded`、`failed`、`canceled` | 任务主动报告的三种结果 |
| `TaskResult` | `state`、`message` | `TaskState` 和可读说明，失败时说明原因 |

**业务结果另存。** 测验得 60 分时，评分动作可返回 `TaskState::succeeded`，由 `Context` 传出 `score = 60` 和 `assessment = not_passed`。评分程序报错才走任务失败路径。证据不足也可以是成功计算出的 `insufficient_evidence`。等待学生由上层保存状态并结束本轮调用。

### ITask 与 Node

| 方法 | 输入 | 返回值与约定 |
|---|---|---|
| `ITask::run(context, request) const` | `Context&`、`const TaskRequest&` | 纯虚方法，返回 `TaskResult`。只执行本节点的业务动作，输出写入上下文 |
| `ITask` 虚析构函数 | 无 | 允许通过基类指针安全销毁任务 |
| `Node(id, task)` | `NodeId`、`std::unique_ptr<ITask>` | 接管任务所有权。空 ID 或空指针引发 `std::invalid_argument` |
| `Node::id()` | 无 | `const NodeId&`，加入图后 ID 固定 |
| `Node::task() const` | 无 | `const ITask&`，执行器可以通过只读节点调用任务，图结构不变 |

节点只能移动。每个节点独占一个任务实例，多个节点可以使用同一种任务类型。长任务应在可安全中断的位置检查停止令牌。任务不持有调度器，也不直接启动后继。

同一节点的任务对象会跨调用复用。成员只保留配置，答案、重试和计数分别由本次上下文或上层学习实例持有。`const` 可限制意外写成员，无法保证外部资源线程安全。移动后的节点可能已无任务，此时不可调用 `task()`，建图时先检查有效性。

### Edge

| 字段 | 类型 | 约定 |
|---|---|---|
| `from` | `NodeId` | 前驱，提供依赖 |
| `to` | `NodeId` | 后继，等待前驱成功 |

一对有序端点定义一条边。同一方向不能重复，不能指向自身。边只保存 ID。所有入边都必须满足，所有出边都会传递依赖变化。

<a id="context"></a>
## 2. Context · 业务数据

调用方为每次运行准备独立的 `Context`。键为区分大小写的非空字符串，值可用 `std::any` 保存，存入的类型需要可复制。运行状态和调度计数由 `ExecutionState` 单独保存。

| 方法 | 输入 | 返回值与约定 |
|---|---|---|
| `set<T>(key, value)` | 键、类型为 `T` 的值 | 无返回值。新增或覆盖该键 |
| `get<T>(key)` | 键、期望的值类型 `T` | `const T&`，按实际存入的类型精确匹配 |
| `contains(key)` | 键 | `bool`，判断键是否存在 |
| `erase(key)` | 键 | `bool`，实际删除了值时为真 |
| `clear()` | 无 | 清除所有键值，无返回值 |

所有带键的方法都拒绝空键，抛出 `std::invalid_argument`。只有 `get<T>` 读取缺失键时抛出 `std::out_of_range`，类型不符时抛出 `std::bad_any_cast`。`contains` 与 `erase` 遇到缺失键都返回假。覆盖、删除对应值、清空或销毁上下文会使借用的引用失效。不要跨任务保存这些引用。

**第一批实现约定**。键由上下文持有，查询可以借用 `std::string_view`。值按实际存入的类型保存，`get<T>` 不做隐式转换。文本数据建议统一用 `std::string`，避免把临时字符缓冲区的地址留到后续任务。写入新值失败时保留原值。模板方法的定义需要对使用它们的编译单元可见。上下文不依赖图或调度器，可先独立验证。

**数据边界**。`std::any` 仅承担一次进程内的数据交换。持久化和脚本只接收显式提取并经过类型检查的字段。不能把 `Context` 内的裸指针、引用或任意对象当作可恢复的学习状态。失败前写入的值不会自动撤回。

在[菱形图](<ARCHITECTURE.md#walkthrough>)中，A 写入 `input`，B 和 C 分别读取它并写入 `result_b` 和 `result_c`。D 等待两者成功后再读取这两个键。调用方负责约定键名和类型。图校验无法从业务代码推断读写依赖。

<a id="graph"></a>
## 3. WorkflowGraph · 静态拓扑

先添加节点，再用 `Edge` 连接已存在的节点。用邻接表保存后继和前驱索引，按添加顺序保留节点与边。两个建图方法均标注 `[[nodiscard]]`，返回 `BuildResult`，调用方应逐次检查结果。若有添加操作被拒绝，先修正依赖再执行，避免无意中运行一张缺边但仍然合法的图。

`BuildResult` 含可选的 `BuildError` 字段 `error`、涉及的 `node_ids` 和可读说明 `message`。`ok()` 仅在 `error` 为空时返回真。失败时节点、边和两个方向的索引均保持原状。错误码按下表列出的顺序检查，报告首次命中的原因。

| 构建方法 | 输入 | 返回值与约定 |
|---|---|---|
| `WorkflowGraph(id)` | `WorkflowId` | 创建空图。空标识引发 `std::invalid_argument` |
| `add_node(node)` | `Node&&` | `BuildResult`。依次检查无效节点 `invalid_node` 和重复 ID `duplicate_node`。检查通过后才移入图，校验拒绝时调用方仍持有原任务 |
| `add_edge(edge)` | `const Edge&` | `BuildResult`。依次检查缺失起点 `missing_source`、缺失终点 `missing_target`、自环 `self_loop`、重复边 `duplicate_edge`。多节点环交给整图校验 |

**异常保证**。可预见的输入错误返回 `BuildResult`，不移动被拒绝的任务。分配或复制失败等系统异常允许向外传播，原有节点、边与索引的逻辑内容须保持一致且可再次使用。多容器写入应在提交前准备好资源，或在异常时撤回已经完成的部分更新。可能扩容的尝试即使失败，也要重新取得借用视图。此保证不要求维持原容量或地址。

| 只读查询 | 返回值 | 约定 |
|---|---|---|
| `id()` | `const WorkflowId&` | 工作流标识 |
| `get_node(id)` | `const Node*` | 按 `NodeId` 查找，缺失时为空指针 |
| `get_nodes()` | `std::span<const Node>` | 全部节点，按添加顺序排列 |
| `get_edges()` | `std::span<const Edge>` | 全部边，按添加顺序排列 |
| `get_successors(id)` | `std::span<const NodeId>` | 直接后继，按出边添加顺序排列 |
| `get_predecessors(id)` | `std::span<const NodeId>` | 直接前驱，按入边添加顺序排列 |
| `get_in_degree(id)` | `std::size_t` | 原始入度，运行期间保持不变 |
| `get_out_degree(id)` | `std::size_t` | 原始出度 |
| `get_root_nodes()` | `std::vector<NodeId>` | 全部零入度节点，按节点添加顺序排列 |
| `node_count()`、`edge_count()` | `std::size_t` | 节点总数和边总数 |

前驱、后继和度数查询收到未知 ID 时引发 `std::out_of_range`，以便区分节点缺失和度数为零。指针、引用和 `span` 借用图中的数据。修改图后应重新查询，运行期间保持图存活且不修改拓扑。

<a id="validator"></a>
## 4. GraphValidator · 运行前检查

| 方法 | 输入 | 返回值与约定 |
|---|---|---|
| `GraphValidator::validate(graph)` | `const WorkflowGraph&` | 返回 `ValidationReport`，不调用任务，不改变图的入度 |
| `ValidationReport::ok()` | 无 | `bool`，问题列表为空时为真 |

`ValidationReport` 持有 `issues`，类型为 `std::vector<ValidationIssue>`。每条问题包括问题码 `code`、相关节点 ID 列表 `node_ids` 和可读说明 `message`。第一版下列问题均阻止执行。

| 问题码 | 判定依据 |
|---|---|
| `empty_graph` | 图中没有节点 |
| `invalid_node` | 节点 ID 为空、重复或任务无效 |
| `invalid_endpoint` | 边的端点不存在 |
| `self_loop` | 边的两个端点相同 |
| `duplicate_edge` | 出现重复的有向边 |
| `cycle_detected` | 结构检查通过后，Kahn 拓扑排序仍未排出全部节点。`node_ids` 列出未排出的节点，其中可能包含环的下游 |

建图时拒绝的操作不会留在图里，校验器只能报告当前结构中的问题。多个根、独立子图、孤立节点都合法。

<a id="state"></a>
## 5. ExecutionState · 一次运行的状态

调度器在初始化时新建 `ExecutionState`，为每个节点复制原始入度，记录当前状态和执行结果。对外只开放查询。状态变化由 `Scheduler` 统一处理。

| 类型 | 内容 |
|---|---|
| `NodeState` | 等待 `pending`、就绪 `ready`、运行 `running`、成功 `succeeded`、失败 `failed`、跳过 `skipped`、取消 `canceled` |
| `NodeResult` | `node_id`、`state`、`message`、可选的 `failure` 和 `blocked_by`。`state` 使用 `NodeState`，可表示尚未调用的节点 |
| `NodeFailure` | `reported` 表示任务主动返回失败，`exception` 表示任务抛出异常。仅失败节点填写 |
| `blocked_by` | `std::optional<NodeId>`，仅跳过节点填写。指向首次导致该节点被跳过的原始失败节点 |
| `Progress` | `total` 及七种节点状态各自的数量，另有 `finished` 表示四种终态数量之和。计数均为 `std::size_t` |

| 查询方法 | 返回值与约定 |
|---|---|
| `status(id)` | `NodeState`，节点当前状态 |
| `remaining(id)` | `std::size_t`，节点等待期间尚未成功的前驱数量。进入终态后冻结，不用于重新判定就绪 |
| `result(id)` | `const NodeResult&`，节点当前记录 |
| `progress()` | `Progress`，返回当前计数快照 |

按 ID 查询未知节点时引发 `std::out_of_range`。七类节点数量之和应始终等于 `total`。`finished` 包括跳过和取消，因而不等于实际调用任务的次数。

<a id="scheduler"></a>
## 6. Scheduler · 依赖计算与就绪队列

一次运行使用一个调度器。它借用已通过校验的图，拥有运行状态和先进先出的就绪队列。可以用预设的 `TaskResult` 独立测试这一层，无需真正调用任务。

| 方法 | 输入 | 返回值与约定 |
|---|---|---|
| `Scheduler(graph)` | `const WorkflowGraph&` | 构造时初始化运行状态，把所有零入度节点转为 `ready` 并依次入队 |
| `has_ready_task()` | 无 | `bool`，队列中是否有可领取的节点 |
| `pop_ready_task()` | 无 | `std::optional<NodeId>`。有任务时同时出队并改为 `running`，空队列返回空值 |
| `complete(id, result)` | `NodeId`、`TaskResult` | `bool`。只接受已领取且仍为 `running` 的节点结果。未知 ID、重复完成或未领取时返回假，状态保持不变 |
| `complete_exception(id, message)` | `NodeId`、异常说明字符串 | `bool`，与 `complete` 使用相同的有效性检查和失败传播规则，失败来源记为 `exception` |
| `cancel_pending()` | 无 | 无返回值。将全部 `pending` 和 `ready` 节点置为 `canceled`，清空就绪队列，保留运行中及已结束的节点。重复调用无额外效果 |
| `state()` | 无 | `const ExecutionState&`，用于查看节点详情，生命周期止于本次调度 |
| `is_finished()` | 无 | `bool`，仅当 `finished` 等于 `total` 时为真 |

### 提交结果后发生什么

| 输入结果 | 当前节点 | 对其他节点的影响 |
|---|---|---|
| `succeeded` | 记为成功 | 每个仍在等待的直接后继剩余数减一。只有从 1 降到 0 时才转为就绪并入队 |
| `failed` 或异常 | 记为失败并保留来源和消息 | 所有仍在等待的后代转为 `skipped`，每个节点只处理一次。独立分支照常执行 |
| `canceled` | 记为取消 | 同时调用 `cancel_pending()`，停止派发新任务 |

`pop_ready_task()` 只表示领取，执行器负责调用具体任务。第一版每次领取一个，提交其结果后再领取下一个。空队列与执行结束的区别见[调度规则](<ARCHITECTURE.md#execution>)。

<a id="executor"></a>
## 7. WorkflowExecutor · 启动与运行报告

| 方法 | 输入 | 返回值与约定 |
|---|---|---|
| `execute(graph, context, options)` | `const WorkflowGraph&`、`Context&`、`const RunOptions&` | 同步返回 `RunResult`。执行器校验图、创建调度器、领取并调用任务、提交结果，最后复制报告 |

`RunId` 仅用于本进程追踪，跨执行器对象不得重复。跨重启恢复依赖上层保存的学习实例 ID、尝试 ID、模板与规则版本，见[执行边界](<ARCHITECTURE.md#layers>)。

第一版的 `RunOptions` 仅包含 `stop_token`，类型为 `std::stop_token`，默认没有停止请求。调用方可通过关联的 `std::stop_source` 请求取消。执行器在每次领取任务之前检查令牌，并将同一令牌传给任务。

| `RunResult` 字段 | 类型 | 约定 |
|---|---|---|
| `workflow_id`、`run_id` | `WorkflowId`、`RunId` | 图和本次调用的标识，即使校验失败也有运行 ID |
| `state` | `RunState` | `succeeded`、`failed` 或 `canceled` |
| `error` | `std::optional<RunError>` | 仅运行失败时填写 `invalid_graph`、`scheduler_error` 或 `task_failed` |
| `message` | `std::string` | 总体说明，具体错误可查节点记录或校验报告 |
| `validation` | `ValidationReport` | 本次运行前的全图校验结果 |
| `nodes` | `std::vector<NodeResult>` | 按节点添加顺序保存每个节点的记录，包括跳过与取消。校验失败时为空 |
| `progress` | `std::optional<Progress>` | 初始化后提供最终统计，校验失败时为空 |

执行器只在调用任务的边界捕获业务异常并调用 `complete_exception`。标准异常保留有助于定位的说明，未知异常使用通用说明。禁止将完整上下文或敏感输入直接写入报告。若调度器拒绝执行器提交的结果，或尚未完成却没有就绪和运行中的节点，则报告 `scheduler_error` 并保留现场快照。运行级失败优先于取消。具体示例见[验收场景](<ARCHITECTURE.md#acceptance>)。

### 调用方怎样区分错误

| 发生阶段 | 从哪里获取原因 | 调用方应如何处理 |
|---|---|---|
| 构造和上下文访问 | 参数、缺失键、类型异常 | 在调用处修正输入。若异常逃出 `ITask::run`，执行器将它记录为任务异常 |
| 添加节点或边 | `BuildResult.error` 与 `node_ids` | 立即检查并修正该次添加。已经成功的操作仍然生效 |
| 整图校验 | `RunResult.validation.issues` | 修复空图或依赖环后重新校验，当前调用没有任务副作用 |
| 任务失败或跳过 | `RunResult.nodes` 中的 `failure`、`blocked_by` 和 `message` | 从被跳过节点追溯首个阻塞源，并检查其他独立失败。再次运行前确认已有副作用可安全重复 |
| 调度异常 | `RunResult.error`、`progress` 与节点状态 | 按运行 ID 记录状态快照，排查重复提交或计数错误，避免自动重跑 |

运行报告用于正常控制流程与已定义的失败情形。引擎自身分配内存失败等系统异常可以传播给调用方，不保证此时仍能构造完整报告。

<a id="inventory"></a>
## 8. 文件级实现清单

本节是编码时的**唯一成员清单**。下面的字段名、类型和公开函数名按此实现，前文的概念说明不能替换这些声明。所有文件都使用 `namespace workflow`。代码统一使用 `Id` 和下划线命名，例如 `WorkflowId`、`workflow_id`、`stop_token`。不要改成 `WorkflowID`、`workflowID` 或 `stopToken`，否则会和测试及其他接口不一致。

### `include/common/error.hpp`

这个文件没有类成员变量，只定义错误码。

| 类型 | 枚举值 |
|---|---|
| `BuildError` | `invalid_node`、`duplicate_node`、`missing_source`、`missing_target`、`self_loop`、`duplicate_edge` |
| `ValidationCode` | `empty_graph`、`invalid_node`、`invalid_endpoint`、`self_loop`、`duplicate_edge`、`cycle_detected` |
| `NodeFailure` | `reported`、`exception` |
| `RunError` | `invalid_graph`、`scheduler_error`、`task_failed` |

该文件不定义异常类。空键、空 ID、缺失数据和错型读取使用标准库异常。

### `include/common/type.hpp`

| 类型 | 成员或取值 | 类型 | 访问 |
|---|---|---|---|
| `WorkflowId`、`RunId`、`NodeId` | 无 | `using ... = std::string` | 类型别名 |
| `TaskRequest` | `workflow_id` | `WorkflowId` | 公开字段 |
|  | `run_id` | `RunId` | 公开字段 |
|  | `node_id` | `NodeId` | 公开字段 |
|  | `stop_token` | `std::stop_token` | 公开字段，默认无请求 |
| `TaskState` | `succeeded`、`failed`、`canceled` | 枚举值 | — |
| `TaskResult` | `state` | `TaskState` | 公开字段 |
|  | `message` | `std::string` | 公开字段 |
| `BuildResult` | `error` | `std::optional<BuildError>` | 公开字段 |
|  | `node_ids` | `std::vector<NodeId>` | 公开字段 |
|  | `message` | `std::string` | 公开字段 |
|  | `ok() const` | `bool` | `[[nodiscard]]`，`error` 为空时为真 |
| `ValidationIssue` | `code` | `ValidationCode` | 公开字段 |
|  | `node_ids` | `std::vector<NodeId>` | 公开字段 |
|  | `message` | `std::string` | 公开字段 |
| `ValidationReport` | `issues` | `std::vector<ValidationIssue>` | 公开字段 |
|  | `ok() const` | `bool` | `issues` 为空时为真 |
| `NodeState` | `pending`、`ready`、`running`、`succeeded`、`failed`、`skipped`、`canceled` | 枚举值 | — |
| `NodeResult` | `node_id` | `NodeId` | 公开字段 |
|  | `state` | `NodeState` | 公开字段 |
|  | `message` | `std::string` | 公开字段 |
|  | `failure` | `std::optional<NodeFailure>` | 公开字段，仅失败时填写 |
|  | `blocked_by` | `std::optional<NodeId>` | 公开字段，仅跳过时填写 |
| `Progress` | `total` | `std::size_t` | 公开字段，节点总数 |
|  | `pending` | `std::size_t` | 公开字段 |
|  | `ready` | `std::size_t` | 公开字段 |
|  | `running` | `std::size_t` | 公开字段 |
|  | `succeeded` | `std::size_t` | 公开字段 |
|  | `failed` | `std::size_t` | 公开字段 |
|  | `skipped` | `std::size_t` | 公开字段 |
|  | `canceled` | `std::size_t` | 公开字段 |
|  | `finished` | `std::size_t` | 公开字段，四种终态计数之和 |
| `RunState` | `succeeded`、`failed`、`canceled` | 枚举值 | — |
| `RunOptions` | `stop_token` | `std::stop_token` | 公开字段，默认无请求 |
| `RunResult` | `workflow_id` | `WorkflowId` | 公开字段 |
|  | `run_id` | `RunId` | 公开字段 |
|  | `state` | `RunState` | 公开字段 |
|  | `error` | `std::optional<RunError>` | 公开字段 |
|  | `message` | `std::string` | 公开字段 |
|  | `validation` | `ValidationReport` | 公开字段 |
|  | `nodes` | `std::vector<NodeResult>` | 公开字段 |
|  | `progress` | `std::optional<Progress>` | 公开字段 |

`type.hpp` 只保存数据记录和简单的 `ok()`。它不包含图、调度器和执行器的实现。

### `include/core/context.hpp`

| 类 | 私有成员 | 类型 | 用途 |
|---|---|---|---|
| `Context` | `values_` | `std::unordered_map<std::string, std::any>` | 保存本次运行的键和值 |

| 类 | 私有辅助函数 | 参数 | 返回值 |
|---|---|---|---|
| `Context` | `validate_key` | `std::string_view` | `void`，空键抛 `std::invalid_argument` |

| 类 | 公开接口 | 参数 | 返回值 |
|---|---|---|---|
| `Context` | `Context()` | 无 | 空上下文 |
| `Context` | `set<T>` | `std::string key, T value` | `void`，新增或覆盖 |
| `Context` | `get<T> const` | `std::string_view key` | `const T&`，缺失抛 `std::out_of_range`，错型抛 `std::bad_any_cast` |
| `Context` | `contains const` | `std::string_view key` | `bool`，缺失返回假 |
| `Context` | `erase` | `std::string_view key` | `bool`，实际删除时为真 |
| `Context` | `clear` | 无 | `void` |

`set<T>` 和 `get<T>` 的定义必须放在头文件中。所有带键接口都先检查空键。

### `include/core/itask.hpp`

`ITask` 没有成员变量。

| 公开接口 | 参数 | 返回值 |
|---|---|---|
| `virtual ~ITask()` | 无 | 虚析构 |
| `virtual run(...) const = 0` | `Context& context, const TaskRequest& request` | `TaskResult` |

### `include/core/node.hpp`

| 类 | 私有成员 | 类型 | 用途 |
|---|---|---|---|
| `Node` | `id_` | `NodeId` | 保存节点 ID |
| `Node` | `task_` | `std::unique_ptr<ITask>` | 独占任务对象 |

| 公开接口 | 参数 | 返回值或约定 |
|---|---|---|
| `Node(NodeId id, std::unique_ptr<ITask> task)` | ID、任务所有权 | 空 ID 或空任务抛 `std::invalid_argument` |
| `id() const` | 无 | `const NodeId&` |
| `task() const` | 无 | `const ITask&` |
| 移动构造、移动赋值 | `Node&&`、`Node&&` | 转移任务所有权 |
| 复制构造、复制赋值 | — | 删除 |

### `include/core/edge.hpp`

`Edge` 是可复制的数据记录，没有私有成员和自定义行为。

| 公开字段 | 类型 | 含义 |
|---|---|---|
| `from` | `NodeId` | 前驱节点 |
| `to` | `NodeId` | 后继节点 |

使用 `Edge{from, to}` 构造。端点存在性、自环和重复边由 `WorkflowGraph` 检查。

### `include/graph/workflow_graph.hpp`

| 私有成员 | 类型 | 用途 |
|---|---|---|
| `id_` | `WorkflowId` | 图标识 |
| `nodes_` | `std::vector<Node>` | 按添加顺序拥有节点 |
| `edges_` | `std::vector<Edge>` | 按添加顺序保存边 |
| `index_` | `std::unordered_map<NodeId, std::size_t>` | ID 到节点下标 |
| `successors_` | `std::vector<std::vector<NodeId>>` | 每个节点的直接后继 |
| `predecessors_` | `std::vector<std::vector<NodeId>>` | 每个节点的直接前驱 |

| 私有辅助函数 | 参数 | 返回值 |
|---|---|---|
| `index_of` | `const NodeId&` | `std::size_t`，未知 ID 抛 `std::out_of_range` |

| 公开接口 | 参数 | 返回值 |
|---|---|---|
| `WorkflowGraph(WorkflowId id)` | 图 ID | 构造，空 ID 抛 `std::invalid_argument` |
| `add_node` | `Node&&` | `[[nodiscard]] BuildResult` |
| `add_edge` | `const Edge&` | `[[nodiscard]] BuildResult` |
| `id() const` | 无 | `const WorkflowId&` |
| `get_node(id) const` | `const NodeId&` | `const Node*` |
| `get_nodes() const` | 无 | `std::span<const Node>` |
| `get_edges() const` | 无 | `std::span<const Edge>` |
| `get_successors(id) const` | `const NodeId&` | `std::span<const NodeId>` |
| `get_predecessors(id) const` | `const NodeId&` | `std::span<const NodeId>` |
| `get_in_degree(id) const` | `const NodeId&` | `std::size_t` |
| `get_out_degree(id) const` | `const NodeId&` | `std::size_t` |
| `get_root_nodes() const` | 无 | `std::vector<NodeId>` |
| `node_count() const`、`edge_count() const` | 无 | `std::size_t` |

### `include/graph/graph_validator.hpp`

`GraphValidator` 没有成员变量，也不保存上一次校验结果。

| 公开接口 | 参数 | 返回值 |
|---|---|---|
| `GraphValidator()` | 无 | 默认构造 |
| `validate` | `const WorkflowGraph& graph` | `ValidationReport` |

校验过程只读图，不调用任务，不修改原始入度。

### `include/scheduler/execution_state.hpp`

| 私有成员 | 类型 | 用途 |
|---|---|---|
| `results_` | `std::unordered_map<NodeId, NodeResult>` | 保存每个节点的状态和结果 |
| `remaining_` | `std::unordered_map<NodeId, std::size_t>` | 保存本次运行剩余依赖数 |
| `progress_` | `Progress` | 保存状态计数 |

| 公开接口 | 参数 | 返回值 |
|---|---|---|
| `ExecutionState(const WorkflowGraph&)` | 已校验的图 | 构造一次运行状态 |
| `status(id) const` | `const NodeId&` | `NodeState` |
| `remaining(id) const` | `const NodeId&` | `std::size_t` |
| `result(id) const` | `const NodeId&` | `const NodeResult&` |
| `progress() const` | 无 | `Progress` |

| 仅内部接口 | 参数 | 返回值 |
|---|---|---|
| `transition` | `const NodeId&`, `NodeState` | `bool`，同时维护状态计数 |

`Scheduler` 可以通过友元或受限内部接口调用 `transition`。外部不提供通用的状态设置函数。

### `include/scheduler/scheduler.hpp`

| 私有成员 | 类型 | 用途 |
|---|---|---|
| `graph_` | `const WorkflowGraph&` | 借用只读图 |
| `state_` | `ExecutionState` | 拥有本次运行状态 |
| `ready_` | `std::queue<NodeId>` | FIFO 就绪队列 |

| 公开接口 | 参数 | 返回值 |
|---|---|---|
| `Scheduler(const WorkflowGraph&)` | 已校验的图 | 初始化状态并放入根节点 |
| `has_ready_task() const` | 无 | `bool` |
| `pop_ready_task()` | 无 | `std::optional<NodeId>` |
| `complete` | `const NodeId&`, `TaskResult` | `bool`，合法提交为真 |
| `complete_exception` | `const NodeId&`, `std::string` | `bool` |
| `cancel_pending` | 无 | `void` |
| `state() const` | 无 | `const ExecutionState&` |
| `is_finished() const` | 无 | `bool` |

### `include/executor/workflow_executor.hpp`

`WorkflowExecutor` 第一版没有持久成员变量。它只在 `execute` 内创建校验器、运行 ID、调度器和报告。

| 公开接口 | 参数 | 返回值 |
|---|---|---|
| `WorkflowExecutor()` | 无 | 默认构造 |
| `execute` | `const WorkflowGraph&`, `Context&`, `const RunOptions&` | `RunResult` |

| 私有辅助函数 | 参数 | 返回值 |
|---|---|---|
| `make_run_id` | 无 | `RunId` |
| `invoke_task` | `const Node&`, `Context&`, `const TaskRequest&`, `Scheduler&` | `bool` |

`WorkflowExecutor` 不保存图、上下文或调度器的引用。调用结束后，返回的 `RunResult` 按值拥有自己的报告数据。

<a id="layout"></a>
## 9. 模块与目录规划

`Context` 是 `ITask::run` 的参数，承载一次运行中任务之间共享的数据，因此和任务接口、节点、边一起放在 `include/core/`。公共类型统一使用 `workflow` 命名空间。每个头文件应能作为首个包含项单独编译。

| 头文件目录 | 文件名 | 职责 |
|---|---|---|
| `include/common/` | `type.hpp`、`error.hpp` | 标识、状态、请求、结果和错误码 |
| `include/core/` | [context.hpp](<../include/core/context.hpp>) | `Context` 的数据存取与类型检查 |
| `include/core/` | `itask.hpp`、`node.hpp`、`edge.hpp` | `ITask`、`Node`、`Edge` |
| `include/graph/` | `workflow_graph.hpp`、`graph_validator.hpp` | `WorkflowGraph`、`GraphValidator` |
| `include/scheduler/` | `execution_state.hpp`、`scheduler.hpp` | `ExecutionState`、`Scheduler` |
| `include/executor/` | `workflow_executor.hpp` | `WorkflowExecutor` |

其余头文件按开发进度创建。非模板实现和测试沿用相同的模块目录，例如核心模块对应 `src/core/` 和 `tests/core/`。

公共数据类型不依赖调度器。图只描述结构，校验器和调度器都可以只读访问图。执行器组合这些模块，具体业务任务仅依赖任务接口、上下文和公共数据类型。
