# Simple Workflow · C++20 单机 DAG 调度引擎

用有向无环图（DAG）表达任务依赖。`A → B` 表示 B 需要 A 成功完成。**所有直接前驱都成功后，节点才就绪。** 没有前驱的节点一开始就能运行，每个节点在一次运行中最多执行一次。

当前已实现单线程 FIFO 调度、整图校验和同步执行器。可以从[四则运算](<examples/arithmetic/main.cpp>)了解节点如何共享数据，也可以运行[学习资料生成示例](<examples/study/README.md>)，将知识库笔记排成中文 PDF，可选接入大模型生成提示。

## 在个人学习系统中的位置

查看 [Task 实现清单](<docs/TASKS.md>)，按节点查阅开发顺序、输入输出和验收用例。

**一张图负责一次计算，一次学习可以跨越多张图。** 例如学生提交测验后，打分、分析错因和整理证据可以由这套库完成。学生得了 60 分，评分任务仍然执行成功。是否需要补弱、何时复测，由上层学习流程决定。

- **底层库 M0～M6** 按 T01～T36 验收。示例跑通后，仍需单独核对完整验收清单。
- **接着做 M7～M10**。上层加载工作流定义，接收学生事件，跨会话恢复，支持更换学习方法。等待学生期间不保留运行中的线程或 DAG。
- **阅读入口**。[项目计划书](<项目计划书.md>) · [计划书 PDF](<项目计划书.pdf>) · [需求分析 V1.0](<docs/个人学习系统需求分析文档_V1.0.pdf>) · [开发手册](<docs/DEVELOPMENT.md>) · [两层协作示例](<docs/ARCHITECTURE.md#layers>)

## 用四个任务理解调度

```mermaid
flowchart LR
    A[任务 A] --> B[任务 B]
    A --> C[任务 C]
    B --> D[任务 D]
    C --> D
```

- **分发**。A 成功后，B 和 C 都能进入就绪队列。两者之间没有先后依赖。
- **汇合**。D 有两个前驱。B 成功时，D 还需等待 C。两者都成功后，D 只入队一次。
- **失败**。如果 B 失败，C 可以继续执行，D 会被标为 `skipped`。最终报告保留每个节点的结果。

图可以有多个根节点、多个终点和彼此独立的子图。只要存在环，执行器就在调用第一个任务前拒绝整张图。

## 第一版范围与使用方式

目标用户是把若干本地 C++ 任务组合起来的应用开发者。调用方建图，逐次检查添加结果，准备本次运行的输入，然后同步调用 `WorkflowExecutor::execute`。返回后，业务输出从 `Context` 读取，执行状态、失败原因和被跳过的节点从 `RunResult` 查询。

| 第一版交付 | 后续再考虑 |
|---|---|
| 进程内 C++ 库，代码建图，执行期间拓扑固定 | 上层用配置生成新图并保存学习进度，跨进程调度另议 |
| 全部前驱成功才可运行，每个节点至多调用一次 | 上层选择分支、控制复测次数和学习计划优先级 |
| 单线程同步执行、失败隔离、协作取消、逐节点报告 | 上层处理等待与恢复。库内并发按测量结果决定 |

任务由宿主进程信任并直接调用。任务必须自行结束，阻塞调用需要自己设置超时。停止令牌只表达取消请求。已经写入外部系统的内容由业务方自行处理。

## 从哪里开始

| 想解决的问题 | 推荐阅读 |
|---|---|
| 入度如何变化，任务何时进入队列？ | [推演一次调度](<docs/ARCHITECTURE.md#walkthrough>) |
| 每个类负责什么，方法收什么、返回什么？ | [类与接口设计](<docs/API.md>) |
| 打开文件后具体先写哪些成员和公开函数？ | [文件级实现清单](<docs/API.md#inventory>)和[文件施工总表](<docs/DEVELOPMENT.md#file-checklist>) |
| 哪些数据可以复用，哪些数据每次都要重建？ | [对象与生命周期](<docs/ARCHITECTURE.md#ownership>) |
| 如何开发和验证第一版？ | [实现顺序](<docs/ARCHITECTURE.md#milestones>)和[验收场景](<docs/ARCHITECTURE.md#acceptance>) |
| 以后如何允许 B 和 C 同时执行？ | [并行扩展](<docs/ARCHITECTURE.md#extensions>) |

### 验证核心模块

从[核心测试](<tests/core/core_tests.cpp>)的 `test_nodes()` 开始阅读。测试手动调用两个节点，两个任务共用一个 `Context`，将初始值 40 依次加到 41 和 42。`Edge` 只记录两个端点，调用顺序由测试代码指定。

`test_context()` 检查读写、空键、缺失键、类型错误、覆盖、删除、清空和实例隔离。`test_failed_write()` 检查构造新值失败时能否保留旧值，并确保新增失败后没有空项。

后续按[阶段计划](<docs/ARCHITECTURE.md#milestones>)推进。进入调度阶段时，先用预设的成功和失败结果手动驱动 `Scheduler`，核对每一步的就绪队列，再接入 `WorkflowExecutor`。

<a id="build"></a>
## CMake 工程

需要 CMake 3.20 或更高版本和支持 C++20 的编译器。[CMake 配置](<CMakeLists.txt>) 将核心库导出为 `simple_workflow::simple_workflow`，启用 `BUILD_TESTING` 时会构建 `workflow_tests`，并向 CTest 注册 `workflow_core`。`simple_workflow_docs` 只包含文档。

使用 Visual Studio 等多配置生成器时，在项目根目录执行以下命令。将两处 `Debug` 换成 `Release` 可以复测发布配置。单配置生成器应使用不同的构建目录，并在配置时指定 `CMAKE_BUILD_TYPE`。

```sh
cmake -S . -B build -DBUILD_TESTING=ON
cmake --build build --config Debug
ctest --test-dir build -C Debug --no-tests=error --output-on-failure
```

输出中的 `workflow_core` 应显示 `Passed`。测试在 Debug 和 Release 中都会执行检查。
