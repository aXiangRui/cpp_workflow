# Simple Workflow · C++20 DAG 开发手册

**第一个要写的类是 `Context`。** 先让一个值能写入、读回，再让一个具体任务通过 `ITask` 使用它。完成 `Node` 和 `Edge` 后，你就可以在没有图和调度器的情况下验收整个 `core` 模块。

按步骤阅读即可找到文件位置、成员、方法和验收要求。表中标注 `const` 的方法可通过只读对象调用，参数类型按方法名中的顺序排列。公开字段和方法遵循[接口设计](<API.md>)。每个文件的完整成员清单见[文件级实现清单](<API.md#inventory>)，本手册的任务是说明实现顺序和验收方式。带下划线后缀的私有成员、内部辅助方法及具体容器均为当前实现建议，不要擅自新增对外接口。纯数据记录按值保存字段，除表中列出的方法外，无需额外的访问器。

**按类型直达**　[Context](<#m1>) · [TaskRequest / TaskResult](<#core>) · [ITask](<#itask>) · [Node](<#node>) · [Edge](<#edge>) · [BuildResult](<#graph>) · [WorkflowGraph](<#workflow-graph>) · [GraphValidator](<#validation>) · [ExecutionState](<#scheduler>) · [Scheduler](<#dispatch>) · [WorkflowExecutor / RunResult](<#executor>)

<a id="file-checklist"></a>
## 文件施工总表

先按下表创建文件，再按开发阶段逐个实现。除 `type.hpp` 中的公开数据字段和 `Edge` 的公开字段外，类的状态都放在私有成员中。接口签名、成员类型和命名以 [API 的文件级实现清单](<API.md#inventory>) 为准。

| 文件 | 要定义的类型 | 私有成员 | 必须实现的公开接口 | 阶段 |
|---|---|---|---|---|
| `include/common/error.hpp` | `BuildError`、`ValidationCode`、`NodeFailure`、`RunError` | 无 | 枚举值 | M2a 前 |
| `include/common/type.hpp` | ID 别名、`TaskRequest`、`TaskState`、`TaskResult`、`BuildResult`、报告和运行记录 | 无 | 数据字段、`BuildResult::ok`、`ValidationReport::ok` | M2a～M5 |
| `include/core/context.hpp` | `Context` | `values_` | 构造、`set<T>`、`get<T>`、`contains`、`erase`、`clear` | M1 |
| `include/core/itask.hpp` | `ITask` | 无 | 虚析构、`run(...) const` | M2a |
| `include/core/node.hpp` | `Node` | `id_`、`task_` | 构造、`id`、`task`、移动操作 | M2a |
| `include/core/edge.hpp` | `Edge` | 无 | `from`、`to` 字段 | M2a |
| `include/graph/workflow_graph.hpp` | `WorkflowGraph` | `id_`、`nodes_`、`edges_`、`index_`、`successors_`、`predecessors_` | 构造、建图、查询接口、度数和根节点查询 | M2b |
| `include/graph/graph_validator.hpp` | `GraphValidator` | 无 | 构造、`validate` | M3 |
| `include/scheduler/execution_state.hpp` | `ExecutionState` | `results_`、`remaining_`、`progress_` | 构造、状态查询、进度查询 | M4 |
| `include/scheduler/scheduler.hpp` | `Scheduler` | `graph_`、`state_`、`ready_` | 构造、领取、提交、取消、状态和结束查询 | M4 |
| `include/executor/workflow_executor.hpp` | `WorkflowExecutor` | 第一版无持久成员 | 构造、`execute` | M5 |

### 写完一个文件后的最低检查

1. 文件能作为首个包含项独立编译。
2. 公开接口的名字、参数顺序、返回类型和 `const` 与[API 文件清单](<API.md#inventory>)一致。
3. 类外部不能直接改私有状态，数据记录才使用公开字段。
4. 建图、校验、调度和执行器的职责不互相挪用。遇到“想加一个方便方法”的情况，先确认它是否已经属于另一个类。

## 开发顺序速查

| 顺序 | 阶段 | 先后顺序 | 做完能验证什么 |
|---|---|---|---|
| 0 | [M0 准备测试](<#m0>) | 测试目标 → CTest | 测试能被发现，故意写错的检查确实失败 |
| 1 | [M1 数据上下文](<#m1>) | `Context` | 独立读写和隔离数据，T01～T03、T27 |
| 2～5 | [M2a 核心对象](<#core>) | 任务公共类型 → `ITask` → `Node` → `Edge` | 手动调用两个节点完成传值，覆盖 T04 构造和 T28 的移动准备 |
| 6～7 | [M2b 建图](<#graph>) | `BuildError` → `BuildResult` → `WorkflowGraph` | 可查询完整的菱形图，T04～T06、T28 |
| 8 | [M3 全图校验](<#validation>) | 校验报告 → `GraphValidator` | 执行前发现环，T07～T09 |
| 9～10 | [M4 调度](<#scheduler>) | `ExecutionState` → `Scheduler` | 手动提交结果即可驱动依赖变化，T10～T16、T29～T31 |
| 11 | [M5 执行](<#executor>) | 运行选项与报告 → `WorkflowExecutor` | 同步执行整张图并返回逐节点结果，T17～T23、T32～T36 |
| 12 | [M6 回归](<#regression>) | 长链 → 宽图 → 顺序稳定性 | 补齐 T24～T26，汇总 T01～T36 |

M2a 和 M2b 对应[原计划](<ARCHITECTURE.md#milestones>)中的 M2。拆开后可以先验收任务和节点，再处理图的所有权与索引。公共类型统一放在 [type.hpp](<../include/common/type.hpp>)。上层 M7～M10 的任务见[后续开发](<#learning>)。

<a id="m0"></a>
## 0 · 让第一个测试真正跑起来

- [ ] 按[构建与测试计划](<../README.md#build>)准备 `workflow_tests` 测试目标，链接 `simple_workflow::simple_workflow`，注册到 CTest。当前文档目标不会编译业务头文件。
- [ ] 用一个故意失败的检查确认 CTest 能报告失败，再修正它。确认 Debug 和 Release 都发现了测试，且检查在 Release 下仍然生效。

M0 是测试准备工作，可以和第 1 步一起做。下文中的头文件路径相对 `include/`，建议测试按相同模块放在 `tests/` 下。每次增加一个头文件，验证它能作为首个包含项独立编译。

<a id="m1"></a>
## 1 · 先写 Context

**文件**　[core/context.hpp](<../include/core/context.hpp>)　　**接口**　[Context](<API.md#context>)　　**依赖**　C++20 标准库

### Context 的成员与接口

默认构造得到空上下文。建议只设一个私有成员 `values_`，类型为 `std::unordered_map<std::string, std::any>`。键区分大小写，容器拥有键和存入的值。`T` 为可复制的值类型，文本建议用 `std::string`。

| 公开方法 | 参数类型 | 返回类型 | 行为 |
|---|---|---|---|
| `Context()` | 无 | 构造 | 创建空容器 |
| `set<T>(key, value)` | `std::string`、`T` | `void` | 新增或覆盖，允许变更类型。新值构造失败时保留原值 |
| `get<T>(key) const` | `std::string_view` | `const T&` | 类型必须精确匹配。缺失时抛 `std::out_of_range`，错型时抛 `std::bad_any_cast` |
| `contains(key) const` | `std::string_view` | `bool` | 仅判断键是否存在，缺失时返回假 |
| `erase(key)` | `std::string_view` | `bool` | 删除已有键时为真，键缺失时为假 |
| `clear()` | 无 | `void` | 移除全部键值，可重复调用 |

所有带键的方法遇到空键都抛 `std::invalid_argument`。可用私有方法 `validate_key(key)` 统一检查，参数为 `std::string_view`，返回 `void`。默认的字符串哈希表在 C++20 下不能直接用 `std::string_view` 查找，可先转成自有字符串。模板定义应对使用它的编译单元可见。

`get<T>` 返回的引用在对应值被覆盖、删除、上下文清空或销毁后失效。每次运行单独创建上下文，任务不要跨调用保存引用。

`Context` 随一次执行创建。不要在这一层实现整个 `std::any` 容器的持久化。后续由上层明确选择需要保存的业务字段。

### 编写与验收顺序

| 次序 | 本次只做什么 | 如何检查 |
|---|---|---|
| 1.1 | 约定键和值的存储方式，先完成 `set<T>` 和 `get<T>` | 写入整数 42，以相同类型读回 42。写入时使用的临时键销毁后仍能查询 |
| 1.2 | 增加空键、缺失键、错型读取的处理 | 三者分别产生 `invalid_argument`、`out_of_range`、`bad_any_cast`，错误读取后原值不变 |
| 1.3 | 支持覆盖和 `contains` | 同一个键先存整数再存字符串，按旧类型读取失败。覆盖失败时原值仍可读 |
| 1.4 | 完成 `erase` 和 `clear` | 同一键连续删除两次，先返回真再返回假。清空后所有原键都不存在 |
| 1.5 | 验证实例隔离 | 两个上下文存入同名键，清空其中一个不会影响另一个 |

- [ ] T27 先构造独立的 `std::any` 候选值，再用 `insert_or_assign` 移入。避免用下标提前创建空值。用复制会抛异常的对象测试覆盖和新增失败，确认原值仍在、新键不存在。
- [ ] T01～T03 通过。`get<T>` 返回的引用只在相应值仍有效时使用。`Context` 不依赖任务、图或调度器。

<a id="core"></a>
## 2～5 · 完成 core，手动运行两个任务

### 2 · 只补本轮用到的公共类型

这一节先写能被任务接口直接使用的公共数据。这里的 `error.hpp` 保存的是枚举错误码，不是异常类。参数错误、缺失键和类型错误仍使用标准库异常，例如 `std::invalid_argument`、`std::out_of_range` 和 `std::bad_any_cast`。

先将 [common/error.hpp](<../include/common/error.hpp>) 写成只依赖标准库的错误码头文件：

```cpp
#pragma once

namespace workflow
{

enum class BuildError
{
    invalid_node,
    duplicate_node,
    missing_source,
    missing_target,
    self_loop,
    duplicate_edge
};

enum class ValidationCode
{
    empty_graph,
    invalid_node,
    invalid_endpoint,
    self_loop,
    duplicate_edge,
    cycle_detected
};

enum class NodeFailure
{
    reported,
    exception
};

enum class RunError
{
    invalid_graph,
    scheduler_error,
    task_failed
};

} // namespace workflow
```

再在 [common/type.hpp](<../include/common/type.hpp>) 中定义 ID、任务请求和任务结果。`BuildResult` 也放在这个公共类型文件中，因此它包含 `error.hpp`：

```cpp
#pragma once

#include <optional>
#include <stop_token>
#include <string>
#include <vector>

#include "common/error.hpp"

namespace workflow
{

using WorkflowId = std::string;
using RunId = std::string;
using NodeId = std::string;

struct TaskRequest
{
    WorkflowId workflow_id;
    RunId run_id;
    NodeId node_id;
    std::stop_token stop_token{};
};

enum class TaskState
{
    succeeded,
    failed,
    canceled
};

struct TaskResult
{
    TaskState state;
    std::string message;
};

struct BuildResult
{
    std::optional<BuildError> error;
    std::vector<NodeId> node_ids;
    std::string message;

    [[nodiscard]] bool ok() const noexcept
    {
        return !error.has_value();
    }
};

} // namespace workflow
```

这里有四种不同层次的记录，先不要把它们合并成一个“大错误类”。

| 类型 | 负责表达什么 | 示例 |
|---|---|---|
| `TaskState` | 一次任务调用的结果 | `succeeded`、`failed`、`canceled` |
| `BuildError` | 建图操作被拒绝的原因 | 重复节点、自环、缺失端点 |
| `ValidationCode` | 整张图在运行前检查出的原因 | 空图、环、非法边 |
| `RunError` | 整次运行的总体失败原因 | `invalid_graph`、`scheduler_error` |

`NodeFailure` 记录节点失败来自任务主动报告，还是任务抛出异常。学生测验没有通过仍然应该由任务返回 `TaskState::succeeded`，并把 `not_passed` 写入 `Context`。`TaskState::failed` 只表示任务本身无法完成。

ID 现在使用 `using` 别名，所以它们的底层类型都是 `std::string`。别名不会自动阻止空字符串，非空检查由 `WorkflowGraph`、`WorkflowExecutor` 等边界负责。

上面的定义先满足 M2a 的任务接口需要。ID 的非空约束由创建图和运行请求的边界检查负责，类型别名本身不做运行时检查。

| 所属记录 | 公开字段 | 字段类型 | 由谁填写 |
|---|---|---|---|
| `TaskRequest` | `workflow_id` | `WorkflowId` | 执行器取自图 |
| `TaskRequest` | `run_id` | `RunId` | 执行器为本次调用生成，同一次运行的任务共用 |
| `TaskRequest` | `node_id` | `NodeId` | 执行器取自当前领取的节点 |
| `TaskRequest` | `stop_token` | `std::stop_token` | 执行器传入本次运行的停止令牌，默认无请求 |
| `TaskResult` | `state` | `TaskState` | 具体任务显式给出本次调用的结果 |
| `TaskResult` | `message` | `std::string` | 具体任务填写，成功时可空，失败时说明原因 |

业务输出写入 `Context`。例如 60 分未通过，评分节点仍返回 `succeeded`，把 `not_passed` 写入业务结果。只有评分过程本身失败才报告 `failed`。`TaskResult` 只报告此次动作的结果，两种记录均无需自定义成员函数。

- [ ] 先定义 `WorkflowId`、`RunId` 和 `NodeId`，再用这三个 ID 和停止令牌组成 `TaskRequest`。
- [ ] 先定义 `TaskState` 的成功、失败、取消三种结果，再用状态和消息组成 `TaskResult`。验证一份请求能区分工作流、运行和节点，失败结果能保留说明。

M2a 可以先完成 ID、`TaskRequest`、`TaskState`、`TaskResult` 和 `ITask`。进入 M2b 建图前补齐 `BuildError` 和 `BuildResult`。`ValidationCode`、`NodeFailure` 和 `RunError` 可以先定义好，分别在 M3、M4 和 M5 使用。这样后续接口不用反复改名。

<a id="itask"></a>
### 3 · ITask 与测试任务

`core/itask.hpp` 中的 `ITask` 是抽象基类，无需数据成员。每次调用所需的上下文和请求由调用方提供，具体任务可以持有自己的配置。运行次数、答案、用户进度不能缓存在可复用的任务对象中。测试用调用轨迹可由外部记录器采集。

| 公开方法 | 参数类型 | 返回类型 | 约束 |
|---|---|---|---|
| `run(context, request) const` | `Context&`、`const TaskRequest&` | `TaskResult` | 纯虚方法。允许写入业务数据，请求只读。长任务检查停止令牌，主动中止时返回 `canceled` |
| `~ITask()` | 无 | 析构 | 公开虚析构，允许通过基类指针销毁派生任务 |

- [ ] 在测试目录写一个具体任务，重写相同参数和返回类型的 `run`。若需复用它，可用两个 `std::string` 成员 `input_key_` 和 `output_key_` 保存键名。通过 `const ITask&` 引用调用它，验证读入整数、加一、写回的结果及收到的节点 ID。

<a id="node"></a>
### 4 · Node 接管任务

`core/node.hpp` 只需维护节点身份和任务所有权。前驱、后继由图管理，运行进度放在 `ExecutionState`。

| 建议私有成员 | 类型 | 用途 |
|---|---|---|
| `id_` | `NodeId` | 保存非空 ID，加入图后保持稳定 |
| `task_` | `std::unique_ptr<ITask>` | 独占具体任务，节点销毁时自动释放 |

| 公开方法 | 参数类型 | 返回类型 | 约束 |
|---|---|---|---|
| `Node(id, task)` | `NodeId`、`std::unique_ptr<ITask>` | 构造 | 接管任务。空 ID 或空任务抛 `std::invalid_argument` |
| `id() const` | 无 | `const NodeId&` | 借用节点标识 |
| `task() const` | 无 | `const ITask&` | 允许执行任务，不允许替换所有权。只在节点仍持有任务时调用 |
| 移动构造、移动赋值 | `Node&&` | 构造、`Node&` | 转移任务所有权。禁用复制构造和复制赋值 |

- [ ] 通过只读节点取得任务并调用 `run`。验证空 ID、空任务均被拒绝。移动后由新节点持有任务，任务最终只析构一次。图拒绝添加已被移走任务的节点，检查有效性时不能解引用空指针。可让 `WorkflowGraph` 通过受限的内部访问检查 `task_`。

<a id="edge"></a>
### 5 · Edge 与 core 验收

`core/edge.hpp` 只依赖 `NodeId`，可在第 2 步后独立完成。`Edge` 可按值构造和复制，无需持有节点指针或定义调度方法。

| 公开字段 | 类型 | 在 A → B 中的值 |
|---|---|---|
| `from` | `NodeId` | A，前驱 |
| `to` | `NodeId` | B，等待 A 成功的后继 |

- [ ] 确认 A → B 与 B → A 的方向不同。端点存在性、自环和重复边交给图检查。

**第一次模块验收**　准备一个 `Context`，两个持有测试任务的节点 A、B，以及一条 A → B 的边。此时由测试手动按顺序调用任务，边本身不会触发执行。

| 调用 | 任务行为 | 预期结果 |
|---|---|---|
| A | 写入 `input`，值为 41 | 返回成功，请求中的节点 ID 为 A |
| B | 读取 `input`，写入 `output` | 返回成功，`output` 为 42，请求中的节点 ID 为 B |
| 单独调用 B | 换一个没有 `input` 的上下文 | 若测试任务直接读取且未捕获异常，测试能观察到 `out_of_range`。第 11 步才由执行器统一记录异常 |

- [ ] 两个任务使用同一运行 ID 和不同节点 ID。整个测试无需创建 `WorkflowGraph`、`Scheduler` 或 `WorkflowExecutor`。通过后进入建图阶段。

<a id="graph"></a>
## 6～7 · 建立 WorkflowGraph

### 6 · 定义建图失败的表达方式

在 [common/error.hpp](<../include/common/error.hpp>) 中补 `BuildError`，在 [common/type.hpp](<../include/common/type.hpp>) 中补 `BuildResult`。下表列出每种操作的错误检查顺序，遇到第一个问题就返回。

| 操作 | `BuildError` 取值及含义 |
|---|---|
| 添加节点 | `invalid_node` 节点无效或任务已移走 → `duplicate_node` 标识重复 |
| 添加边 | `missing_source` 起点缺失 → `missing_target` 终点缺失 → `self_loop` 自环 → `duplicate_edge` 重复边 |

| `BuildResult` 公开成员 | 类型或返回值 | 含义 |
|---|---|---|
| `error` | `std::optional<BuildError>` | 成功时为空 |
| `node_ids` | `std::vector<NodeId>` | 涉及的节点。涉及一条边时建议按起点、终点记录 |
| `message` | `std::string` | 可读的失败原因 |
| `ok() const` | 无参数，返回 `bool` | 仅当 `error` 为空时为真 |

- [ ] 每次建图操作都能单独判断是否成功。被拒绝的边没有进入图，后续整图校验无法替调用方发现漏加的依赖。

<a id="workflow-graph"></a>
### 7 · WorkflowGraph 的存储和查询

在 `graph/workflow_graph.hpp` 中定义 `WorkflowGraph`。首次引入需要编译的实现文件时，同步调整库目标，保留原有链接名称。

| 建议私有成员 | 类型 | 用途 |
|---|---|---|
| `id_` | `WorkflowId` | 图的标识 |
| `nodes_` | `std::vector<Node>` | 按添加顺序拥有全部节点 |
| `edges_` | `std::vector<Edge>` | 按添加顺序保存边 |
| `index_` | `std::unordered_map<NodeId, std::size_t>` | 将 ID 映射到节点下标，避免用可能因扩容失效的地址做索引 |
| `successors_` | `std::vector<std::vector<NodeId>>` | 每个节点的直接后继，按对应出边添加顺序保存 |
| `predecessors_` | `std::vector<std::vector<NodeId>>` | 每个节点的直接前驱，列表长度即原始入度 |

三个按节点下标访问的容器 `nodes_`、`successors_`、`predecessors_` 长度相同。节点加入时同时建立空邻接列表。图随节点只能移动，运行期间拓扑只读。

| 公开方法 | 参数类型 | 返回类型 | 约束 |
|---|---|---|---|
| `WorkflowGraph(id)` | `WorkflowId` | 构造 | 创建空图，空 ID 抛 `std::invalid_argument` |
| `add_node(node)` | `Node&&` | `BuildResult` | 先校验再移动。拒绝时调用方仍持有原任务 |
| `add_edge(edge)` | `const Edge&` | `BuildResult` | 成功后同时更新边表和双向邻接表，拒绝时均不变。多节点环留给校验器 |
| `id() const` | 无 | `const WorkflowId&` | 借用图标识 |
| `get_node(id) const` | `const NodeId&` | `const Node*` | 未找到返回空指针 |
| `get_nodes() const` | 无 | `std::span<const Node>` | 按节点添加顺序查看全部节点 |
| `get_edges() const` | 无 | `std::span<const Edge>` | 按边添加顺序查看全部边 |
| `get_successors(id) const` | `const NodeId&` | `std::span<const NodeId>` | 直接后继，终点返回空视图 |
| `get_predecessors(id) const` | `const NodeId&` | `std::span<const NodeId>` | 直接前驱，根返回空视图 |
| `get_in_degree(id) const` | `const NodeId&` | `std::size_t` | 原始入度，不随任务完成而减少 |
| `get_out_degree(id) const` | `const NodeId&` | `std::size_t` | 原始出度 |
| `get_root_nodes() const` | 无 | `std::vector<NodeId>` | 按节点添加顺序返回全部零入度节点，包括孤立节点 |
| `node_count() const`、`edge_count() const` | 无 | `std::size_t` | 分别返回节点总数、边总数 |

前驱、后继和度数查询遇到未知 ID 时抛 `std::out_of_range`。建议共用私有查询 `index_of(id) const`，接收 `const NodeId&`，返回 `std::size_t`。所有视图、引用和指针都借用图内存储，修改或移动图后重新获取，图销毁后不得使用。

将 `add_node` 与 `add_edge` 标为 `[[nodiscard]]`。预先准备可能抛异常的复制、分配操作，或为已写入的索引与列表安排回滚。只有在确认输入合法后才转移任务所有权。发生异常后仍需满足节点数、索引与两张邻接表一致，边表与前后继关系对应。不要按每次插入固定扩容一格。

#### 编写与验收顺序

- [ ] `add_node` → `get_node` → `get_nodes` → `node_count`。验证重复 ID 被拒绝时调用方仍持有任务，完成 T04。补做 T28，向图提交已移走任务的节点，确认安全拒绝。
- [ ] `add_edge` → `get_edges` → `edge_count`。每次添加都检查 `BuildResult`。缺失端点、自环、重复边不能改变已有结构。
- [ ] 补齐前驱、后继、入度、出度和根节点查询。建立 A → B、A → C、B → D、C → D。验证节点数 4、边数 4、原始入度依次为 0、1、1、2。完成 T05～T06。

<a id="validation"></a>
## 8 · GraphValidator 与校验报告

`graph/graph_validator.hpp` 中的 `GraphValidator` 可默认构造，无需持久成员。每次调用独立准备临时入度、零入度节点队列和已处理节点数。校验代码只读图，绝不执行任务。

| 类型 | 公开成员或方法 | 字段类型或返回值 | 约定 |
|---|---|---|---|
| `ValidationIssue` | `code` | `ValidationCode` | 建议用此枚举名保存下方问题码 |
| `ValidationIssue` | `node_ids` | `std::vector<NodeId>` | 相关节点 ID，空图时为空 |
| `ValidationIssue` | `message` | `std::string` | 说明具体问题 |
| `ValidationReport` | `issues` | `std::vector<ValidationIssue>` | 本轮全部校验问题 |
| `ValidationReport` | `ok() const` | `bool` | 无参数，问题列表为空时为真 |
| `GraphValidator` | `validate(graph) const` | `ValidationReport` | 输入 `const WorkflowGraph&`，按值返回报告 |

| 问题码 | 判定条件 |
|---|---|
| `empty_graph`、`invalid_node` | 图为空，或节点标识为空、重复、任务无效 |
| `invalid_endpoint`、`self_loop`、`duplicate_edge` | 边的端点缺失、起终点相同或有向边重复 |
| `cycle_detected` | 结构检查通过后，Kahn 排序仍有节点未出队。列出所有未排出的 ID，其中可能包括被环阻塞的后代 |

- [ ] 先定义报告类型，再完成结构检查。复制原始入度，把所有根入队。每取出一个节点就减少其各后继的临时计数，刚降到零的后继入队。最终以已处理数是否等于节点总数判定无环。
- [ ] 对同一张合法图连续校验两次，确认原始入度不变。再检查纯环、含独立合法节点的局部环。校验过程不能调用任何任务。完成 T07～T09。

<a id="scheduler"></a>
## 9～10 · 只测试调度决策

### 9 · ExecutionState、节点结果和进度

先补公共类型。`NodeState` 有三种非终态 `pending`、`ready`、`running` 和四种终态 `succeeded`、`failed`、`skipped`、`canceled`。`NodeFailure` 区分任务主动失败 `reported` 与抛出异常 `exception`。

| 所属记录 | 公开字段 | 字段类型 | 使用规则 |
|---|---|---|---|
| `NodeResult` | `node_id` | `NodeId` | 对应图中的节点 |
| `NodeResult` | `state` | `NodeState` | 当前状态，初始为 `pending`，进入终态后固定 |
| `NodeResult` | `message` | `std::string` | 任务说明、异常说明或跳过与取消原因 |
| `NodeResult` | `failure` | `std::optional<NodeFailure>` | 只在 `failed` 时填写 |
| `NodeResult` | `blocked_by` | `std::optional<NodeId>` | 只在 `skipped` 时填写首次阻塞它的原始失败节点 ID |
| `Progress` | `total` | `std::size_t` | 节点总数 |
| `Progress` | `pending`、`ready`、`running` | 各为 `std::size_t` | 三类非终态节点数 |
| `Progress` | `succeeded`、`failed`、`skipped`、`canceled` | 各为 `std::size_t` | 四类终态节点数 |
| `Progress` | `finished` | `std::size_t` | 四类终态计数之和，包含未执行的跳过节点 |

在 `scheduler/execution_state.hpp` 中定义 `ExecutionState`。由 `Scheduler` 为每次运行创建一个实例，外部只能查询。

| 建议私有成员 | 类型 | 初始值与用途 |
|---|---|---|
| `results_` | `std::unordered_map<NodeId, NodeResult>` | 每个节点一条记录，状态只在这里保存一份 |
| `remaining_` | `std::unordered_map<NodeId, std::size_t>` | 从图的原始入度复制，节点进入终态后冻结 |
| `progress_` | `Progress` | 初始化时 `pending` 等于 `total`，其余计数为零。调度器随后将根转为就绪 |

| 方法 | 参数类型 | 返回类型 | 访问与约束 |
|---|---|---|---|
| `ExecutionState(graph)` | `const WorkflowGraph&` | 构造 | 建议仅向调度器开放，初始化本次运行数据 |
| `status(id) const` | `const NodeId&` | `NodeState` | 公开，查询当前状态 |
| `remaining(id) const` | `const NodeId&` | `std::size_t` | 公开，查询尚未满足的直接依赖数 |
| `result(id) const` | `const NodeId&` | `const NodeResult&` | 公开，借用当前记录，不能作为独立快照保存 |
| `progress() const` | 无 | `Progress` | 公开，按值返回统计快照 |
| `transition(id, next)` | `const NodeId&`、`NodeState` | `bool` | 建议内部使用，拒绝非法转换，成功时同时更新状态和各计数 |

按 ID 的公开查询遇到未知节点均抛 `std::out_of_range`。可让 `Scheduler` 成为友元，将修改权限限制在调度器内部。对外不提供通用状态设置方法。

- [ ] 验证七种状态的计数之和等于 `total`。在同一张图上创建第二次运行，检查初始计数未受到第一次运行的影响。

<a id="dispatch"></a>
### 10 · Scheduler 与就绪队列

`scheduler/scheduler.hpp` 中的 `Scheduler` 借用已通过校验的图。图的生命周期应覆盖调度器的整个使用期。

| 建议私有成员 | 类型 | 用途 |
|---|---|---|
| `graph_` | `const WorkflowGraph&` | 查找根和直接后继，保持拓扑只读 |
| `state_` | `ExecutionState` | 独占一次运行的记录、计数和进度 |
| `ready_` | `std::queue<NodeId>` | 保存已就绪且尚未领取的节点，队首先出 |

| 公开方法 | 参数类型 | 返回类型 | 行为 |
|---|---|---|---|
| `Scheduler(graph)` | `const WorkflowGraph&` | 构造 | 创建状态，按节点添加顺序将全部根置为 `ready` 并入队 |
| `has_ready_task() const` | 无 | `bool` | 是否有任务可以领取 |
| `pop_ready_task()` | 无 | `std::optional<NodeId>` | 取队首并置为 `running`，空队列返回空值 |
| `complete(id, result)` | `const NodeId&`、`TaskResult` | `bool` | 接受一次正常返回的结果，包括主动失败和取消 |
| `complete_exception(id, message)` | `const NodeId&`、`std::string` | `bool` | 记录 `exception` 并传播失败 |
| `cancel_pending()` | 无 | `void` | 将 `pending`、`ready` 置为 `canceled` 并清空队列，不改变运行中节点或已有终态，可重复调用 |
| `state() const` | 无 | `const ExecutionState&` | 借用只读状态，调度器销毁后引用失效 |
| `is_finished() const` | 无 | `bool` | 只在 `finished` 等于 `total` 时为真 |

两个提交方法返回的 `bool` 表示调度器是否接收了结果。**任务报告失败时，合法提交仍返回真。** ID 未知、节点未领取或已经结束时返回假，队列和计数保持不变。

| 结果 | 本节点与后继处理 | 可选私有方法 |
|---|---|---|
| 成功 | 当前节点成功。只对仍为 `pending` 的直接后继减一，按出边添加顺序将刚降到零的节点入队 | `release_successors(id)`，输入 `const NodeId&`，返回 `void` |
| 失败或异常 | 当前节点失败。沿后继传播 `skipped`，记录原始失败源。已处理的节点不重复计数，独立任务继续运行 | `skip_descendants(failed_id)`，输入 `const NodeId&`，返回 `void` |
| 取消 | 当前节点取消，再取消所有尚未开始的任务 | 复用 `cancel_pending()` |

- [ ] 先做根节点入队、领取和成功提交，再补重复事件检查、失败传播、异常提交、取消和结束判断。

用第 7 步的菱形图做两次手动推演，每次都创建新调度器。每次先领取节点，再提交预设结果。

| 场景 | 应观察到的行为 |
|---|---|
| 全部成功 | A 完成后依次领取 B、C。B 完成时 D 仍缺 1 个前驱，C 完成后才能领取 D，且只能领取一次 |
| B 失败 | D 跳过，`blocked_by` 为 B。C 仍可领取。最终 2 成功、1 失败、1 跳过 |

- [ ] 完成 T10～T16、T29～T31。检查重复异常、重复取消及保留运行中节点。额外检查领取唯一根节点后一度没有就绪任务，`is_finished()` 仍为假。此阶段无需调用 `ITask::run`。

<a id="executor"></a>
## 11 · WorkflowExecutor 与一次完整运行

### RunOptions 和 RunResult

`RunState` 取 `succeeded`、`failed`、`canceled`。`RunError` 取 `invalid_graph`、`scheduler_error`、`task_failed`。运行报告按值拥有数据，调度器销毁后仍可读取。

| 所属记录 | 公开字段 | 字段类型 | 含义 |
|---|---|---|---|
| `RunOptions` | `stop_token` | `std::stop_token` | 默认无停止请求，调用方可通过关联的 `std::stop_source` 请求取消 |
| `RunResult` | `workflow_id` | `WorkflowId` | 本次使用的图标识 |
| `RunResult` | `run_id` | `RunId` | 本进程内唯一的调用标识，校验失败也有 ID |
| `RunResult` | `state` | `RunState` | 整次调用的最终状态 |
| `RunResult` | `error` | `std::optional<RunError>` | 只有 `failed` 才填写 |
| `RunResult` | `message` | `std::string` | 运行说明或错误摘要 |
| `RunResult` | `validation` | `ValidationReport` | 执行前整图校验的结果 |
| `RunResult` | `nodes` | `std::vector<NodeResult>` | 按节点添加顺序保存记录，保留跳过和取消的节点。校验失败时为空 |
| `RunResult` | `progress` | `std::optional<Progress>` | 初始化调度器后提供统计快照，校验失败时为空 |

### WorkflowExecutor 的成员和方法

`executor/workflow_executor.hpp` 中的执行器可默认构造。第一版无需保存跨运行的成员变量。可在 `execute` 内创建 `GraphValidator`、本次的 `RunId`、`Scheduler` 和结果对象。每次调用时借用图与上下文，返回后不保留它们的引用。

| 方法 | 参数类型 | 返回类型 | 职责 |
|---|---|---|---|
| `execute(graph, context, options)` | `const WorkflowGraph&`、`Context&`、`const RunOptions&` | `RunResult` | 公开，同步执行。调用方保证图和上下文存活，且同一张图不并发执行或重入 |
| `make_run_id()` | 无 | `RunId` | 建议私有，为每次调用生成标识，不随执行器对象重建而复用 |
| `invoke_task(node, context, request, scheduler)` | `const Node&`、`Context&`、`const TaskRequest&`、`Scheduler&` | `bool` | 建议私有，调用任务并向调度器提交一次结果，返回是否接受提交 |

### 执行顺序与错误归类

1. 分配运行 ID，校验整张图。校验失败直接报告 `failed / invalid_graph`，不调用任务。合法图才创建调度器。
2. 先检查是否已全部结束，再检查停止令牌。已请求停止时调用 `cancel_pending()`。尚未完成且没有就绪或运行中节点时报告 `failed / scheduler_error`，保留当前快照。
3. 领取一个节点，用图 ID、运行 ID、节点 ID 和本次令牌组成 `TaskRequest`。正常返回时调用 `complete`。仅捕获任务调用抛出的异常并交给 `complete_exception`，不要把提交阶段的异常再次当作任务异常提交。
4. 提交被拒绝时报告 `failed / scheduler_error`。提交成功后回到第 2 步。任务运行中发出停止请求时，先保留它的真实结果。协作取消无法强制中断阻塞调用。
5. 全部结束后，只要有失败节点就报告 `failed / task_failed`。其余情况下有取消节点则报告 `canceled`，全部成功则报告 `succeeded`。失败或取消不会回滚已写入的数据。

- [ ] 依次接入校验、调度、任务调用和报告生成。验证报告按节点添加顺序排列，实际执行顺序由测试任务另行记录。
- [ ] 先把第 5 步的手动调用替换为 `execute`，仍应得到 42。再运行菱形图，验证任务执行轨迹、汇合节点读取的两份输出和每个节点的最终状态。
- [ ] 补齐任务返回失败、抛出异常、停止请求和重复运行。每个领取的节点只提交一次结果。异常路径由 `complete_exception` 处理。按[运行报告](<API.md#executor>)核对 T17～T23、T32～T36，特别检查最后一次提交与停止请求同时出现的情形。

<a id="regression"></a>
## 12 · 验收第一版

- [ ] **T24 长链**　验证全部成功和首节点失败两条路径，失败传播不会因链太长而耗尽调用栈。
- [ ] **T25 宽图**　验证多个分支全部成功后终点只运行一次，任一分支失败时终点被跳过。
- [ ] **T26 确定性**　改变出边的添加顺序，区分按就绪队列产生的执行轨迹与按节点添加顺序保存的报告。
- [ ] 从干净的构建目录用 Debug 和 Release 复跑[全部验收场景](<ARCHITECTURE.md#acceptance>)。确认测试确实运行，记录失败用例及原因。验收范围为 T01～T36。底层通过后先接一条真实学习流程，并行优化依据性能数据决定。


<a id="learning"></a>
## 13 · 上层学习流程与底层库的接合处

以下是应用层开发建议，尚未实现。保持 `simple_workflow` 公共头文件不依赖 JSON、SQLite、Lua 或特定课程。上层组装已注册的 C++ 任务，读取本轮结果后结束调用。一次作答的后续步骤可以使用新图，也可以直接执行简单规则。

| 阶段 | 先做什么 | 通过条件 |
|---|---|---|
| M7 外部定义 | 读取 JSON 格式的 `.studyflow`，检查版本、节点类型、入口和分支，按注册表构建本轮 DAG | L01、L02。改门槛不用重新编译，非法定义不替换旧版 |
| M8 学习状态机 | 为一次学习建 `instance_id`，为每次作答建 `attempt_id`。按结果选择补弱、通过或待验证 | L03、L04。复测有上限，技术故障不扣次数 |
| M9 保存及恢复 | 保存固定的规则版本、当前状态和提交记录，按提交标识防重。等待时释放本轮执行资源 | L05、L06。重启能继续，重复提交只记一份证据 |
| M10 版本迁移 | 对比两版目标与证据要求，先预览再切换。对进行中的测验明确处理方式 | L07、L08。保留旧记录，只补验缺少的能力 |

详细样例、提交时序和 L01～L08 见[项目计划书](<../项目计划书.md#runtime>)。优先演示“60 分补弱，退出应用，回来复测 85 分通过”，再扩展 Lua、并行和可视化编辑器。
