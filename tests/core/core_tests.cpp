#include "common/error.hpp"
#include "common/type.hpp"
#include "core/context.hpp"
#include "core/edge.hpp"
#include "core/itask.hpp"
#include "core/node.hpp"
#include "graph/graphvalidator.hpp"
#include "graph/workflowgraph.hpp"
#include "scheduler/scheduler.hpp"

#include <algorithm>
#include <any>
#include <iostream>
#include <memory>
#include <stdexcept>
#include <string>
#include <type_traits>
#include <utility>
#include <vector>

namespace
{
    using namespace workflow;

    static_assert(std::is_abstract_v<ITask>);
    static_assert(std::has_virtual_destructor_v<ITask>);
    static_assert(!std::is_copy_constructible_v<Node> && !std::is_copy_assignable_v<Node>);
    static_assert(std::is_nothrow_move_constructible_v<Node> && std::is_nothrow_move_assignable_v<Node>);

    // Release 下也要执行每一项检查。
    void check(bool condition, const char* message)
    {
        if (!condition)
        {
            throw std::runtime_error(message);
        }
    }

    template <typename Exception, typename Action>
    void expect_throw(Action action, const char* message)
    {
        try
        {
            action();
        }
        catch (const Exception&)
        {
            return;
        }
        throw std::runtime_error(message);
    }

    void test_context()
    {
        Context context;
        Context other;
        context.set(std::string("score"), 42);
        other.set("score", 10);
        check(context.get<int>("score") == 42, "score was not stored");
        check(!context.contains("Score"), "keys must be case-sensitive");
        expect_throw<std::invalid_argument>([&] { context.set("", 1); }, "set accepted empty key");
        expect_throw<std::invalid_argument>([&] { context.get<int>(""); }, "get accepted empty key");
        expect_throw<std::invalid_argument>([&] { context.contains(""); }, "contains accepted empty key");
        expect_throw<std::invalid_argument>([&] { context.erase(""); }, "erase accepted empty key");
        expect_throw<std::out_of_range>([&] { context.get<int>("missing"); }, "missing key accepted");

        context.set("score", std::string("passed"));
        expect_throw<std::bad_any_cast>([&] { context.get<int>("score"); }, "wrong type accepted");
        check(context.get<std::string>("score") == "passed", "overwrite failed");
        check(context.erase("score") && !context.erase("score"), "incorrect erase result");
        context.set("score", 100);
        context.clear();
        context.clear();
        check(!context.contains("score") && other.get<int>("score") == 10, "contexts not isolated");
    }

    struct ThrowOnCopy
    {
        ThrowOnCopy() = default;
        ThrowOnCopy(const ThrowOnCopy&) { throw std::runtime_error("copy failed"); }
    };

    void test_failed_write()
    {
        Context context;
        context.set("old", 42);
        expect_throw<std::runtime_error>([&] { context.set("old", ThrowOnCopy{}); }, "overwrite did not throw");
        expect_throw<std::runtime_error>([&] { context.set("new", ThrowOnCopy{}); }, "insert did not throw");
        check(context.get<int>("old") == 42, "failed overwrite lost original value");
        check(!context.contains("new"), "failed insert left an empty entry");
    }

    class IncrementTask final : public ITask
    {
    public:
        explicit IncrementTask(int& destroyed) : destroyed_(destroyed) {}
        ~IncrementTask() override { ++destroyed_; }

        TaskResult run(Context& context, const TaskRequest& request) const override
        {
            if (request.stop_token.stop_requested())
            {
                return {TaskState::canceled, "stopped"};
            }
            context.set("value", context.get<int>("value") + 1);
            context.set("last_node", request.node_id);
            return {TaskState::succeeded, {}};
        }

    private:
        int& destroyed_;
    };

    void test_nodes()
    {
        int destroyed = 0;
        expect_throw<std::invalid_argument>([&] { Node("", std::make_unique<IncrementTask>(destroyed)); },
                                            "empty ID accepted");
        expect_throw<std::invalid_argument>([] { Node("A", nullptr); }, "null task accepted");
        check(destroyed == 1, "invalid node did not release its task");
        {
            Node original("A", std::make_unique<IncrementTask>(destroyed));
            const Node first(std::move(original));
            expect_throw<std::logic_error>([&] { original.task(); }, "moved-from node returned a task");
            const Node second("B", std::make_unique<IncrementTask>(destroyed));
            const Edge edge{first.id(), second.id()};
            check(edge.from == "A" && edge.to == "B", "incorrect edge endpoints");

            Context context;
            context.set("value", 40);
            for (const Node* node : {&first, &second})
            {
                const TaskRequest request{"demo", "run1", node->id()};
                const TaskResult result = node->task().run(context, request);
                check(result.state == TaskState::succeeded, "task did not succeed");
            }
            check(context.get<int>("value") == 42, "nodes did not share the context");
            check(context.get<NodeID>("last_node") == "B", "incorrect request ID");
        }
        check(destroyed == 3, "each task should be destroyed once");
    }

    void test_add_node()
    {
        int destroyed = 0;
        WorkflowGraph graph("demo");
        Node first("A", std::make_unique<IncrementTask>(destroyed));
        const ITask* first_task = &first.task();
        const auto added = graph.AddNode(std::move(first));
        check(added.ok() && added.NodeIDs.empty() && added.message.empty(), "unexpected success result");
        check(graph.GetNode("A") && &graph.GetNode("A")->task() == first_task, "task not transferred");

        // T04：重复 ID 不能替换图内的任务，也不能拿走调用者的任务。
        Node duplicate("A", std::make_unique<IncrementTask>(destroyed));
        const ITask* other_task = &duplicate.task();
        const auto rejected = graph.AddNode(std::move(duplicate));
        check(!rejected.ok() && rejected.error == BuildError::duplicate_node, "duplicate ID accepted");
        check(rejected.NodeIDs.size() == 1 && rejected.NodeIDs[0] == "A" && !rejected.message.empty(),
              "missing duplicate diagnostics");
        check(duplicate.id() == "A" && &duplicate.task() == other_task, "rejected task was moved");

        // T28：即使移走后的字符串仍有值，任务也已经不在原节点中。
        const auto invalid = graph.AddNode(std::move(first));
        check(invalid.error == BuildError::invalid_node, "moved-from node accepted");
        check(graph.NodeCount() == 1 && graph.GetNode("A") && &graph.GetNode("A")->task() == first_task,
              "existing node changed");
        check(graph.GetNode("missing") == nullptr, "unknown ID returned a node");
        expect_throw<std::out_of_range>([&] { graph.GetSuccessors("missing"); }, "unknown ID accepted");

        // 多次扩容后，索引仍应对应添加顺序，每个节点都应有两张空邻接表。
        for (int i = 0; i < 64; ++i)
        {
            Node node(std::to_string(i), std::make_unique<IncrementTask>(destroyed));
            check(graph.AddNode(std::move(node)).ok(), "valid insert failed");
        }
        const auto nodes = graph.GetNodes();
        check(nodes.size() == 65 && nodes.front().id() == "A", "unexpected node order or count");
        for (std::size_t i = 0; i < nodes.size(); ++i)
        {
            const NodeID id = i == 0 ? "A" : std::to_string(i - 1);
            check(graph.GetNode(id) == &nodes[i], "incorrect index after growth");
            check(graph.GetSuccessors(id).empty() && graph.GetPredecessors(id).empty(), "unexpected edge");
        }
    }

    void test_graph_edges()
    {
        int destroyed = 0;
        WorkflowGraph graph("diamond");
        check(graph.GetRootNodes().empty(), "empty graph has roots");
        for (const auto id : {"A", "B", "C", "D"})
        {
            check(graph.AddNode(Node(id, std::make_unique<IncrementTask>(destroyed))).ok(), "node rejected");
        }

        // T05：用只读图验证边的方向、添加顺序和各节点的度数。
        const std::vector<Edge> edges{{"A", "B"}, {"A", "C"}, {"B", "D"}, {"C", "D"}};
        for (const auto& edge : edges)
        {
            check(graph.AddEdge(edge).ok(), "valid edge rejected");
        }
        const auto check_diamond = [&edges](const WorkflowGraph& g)
        {
            check(g.id() == "diamond" && g.NodeCount() == 4 && g.EdgeCount() == 4, "graph changed");
            check(g.GetRootNodes() == std::vector<NodeID>{"A"}, "incorrect root");
            check(std::ranges::equal(g.GetEdges(), edges, [](const Edge& a, const Edge& b) {
                return a.from == b.from && a.to == b.to;
            }), "incorrect edge order");
            const auto check_node = [&g](const NodeID& id, std::vector<NodeID> in, std::vector<NodeID> out)
            {
                check(std::ranges::equal(g.GetPredecessors(id), in) && g.GetInDegree(id) == in.size(),
                      "incorrect predecessors or in-degree");
                check(std::ranges::equal(g.GetSuccessors(id), out) && g.GetOutDegree(id) == out.size(),
                      "incorrect successors or out-degree");
            };
            check_node("A", {}, {"B", "C"});
            check_node("B", {"A"}, {"D"});
            check_node("C", {"A"}, {"D"});
            check_node("D", {"B", "C"}, {});
        };
        check_diamond(graph);

        // T06：每次拒绝后重新检查整张图，确保没有残留的边或邻接记录。
        const auto reject = [&](const Edge& edge, BuildError expected)
        {
            const auto result = graph.AddEdge(edge);
            check(result.error == expected && !result.ok(), "incorrect edge error");
            check(result.NodeIDs == std::vector<NodeID>{edge.from, edge.to} && !result.message.empty(),
                  "missing edge diagnostics");
            check_diamond(graph);
        };
        reject({"X", "A"}, BuildError::missing_source);
        reject({"A", "X"}, BuildError::missing_target);
        reject({"X", "X"}, BuildError::missing_source);
        reject({"", "A"}, BuildError::missing_source);
        reject({"A", ""}, BuildError::missing_target);
        reject({"A", "A"}, BuildError::self_loop);
        reject({"A", "B"}, BuildError::duplicate_edge);
        expect_throw<std::out_of_range>([&] { graph.GetInDegree("X"); }, "unknown in-degree accepted");
        expect_throw<std::out_of_range>([&] { graph.GetOutDegree("X"); }, "unknown out-degree accepted");

        check(graph.AddNode(Node("0", std::make_unique<IncrementTask>(destroyed))).ok(), "isolated node rejected");
        check(graph.GetRootNodes() == std::vector<NodeID>{"A", "0"}, "incorrect isolated root order");
        // 多节点环交给后续校验器处理。反向边与原边是两条不同的边。
        check(graph.AddEdge({"B", "A"}).ok(), "reverse edge rejected");
        check(graph.GetRootNodes() == std::vector<NodeID>{"0"}, "incorrect roots after reverse edge");
    }

    class CountingTask final : public ITask
    {
    public:
        explicit CountingTask(int& calls) : calls_(calls) {}

        TaskResult run(Context&, const TaskRequest&) const override
        {
            ++calls_;
            return {TaskState::succeeded, {}};
        }

    private:
        int& calls_;
    };

    void test_graph_validation()
    {
        const GraphValidator validator;
        int calls = 0;
        const auto add_node = [&](WorkflowGraph& graph, const NodeID& id)
        {
            check(graph.AddNode(Node(id, std::make_unique<CountingTask>(calls))).ok(), "node rejected");
        };
        const auto expect_issue = [&](const WorkflowGraph& graph, ValidationCode code,
                                      const std::vector<NodeID>& ids)
        {
            const auto report = validator.validate(graph);
            check(!report.ok() && report.issues.size() == 1, "expected one validation issue");
            const auto& issue = report.issues.front();
            check(issue.code == code && issue.nodeIDs == ids && !issue.message.empty(),
                  "incorrect validation diagnostics");
        };

        // T07：空图、单节点、带孤立节点的菱形图。重复校验不能改变原始入度。
        WorkflowGraph graph("diamond");
        expect_issue(graph, ValidationCode::empty_graph, {});
        add_node(graph, "isolated");
        check(validator.validate(graph).ok() && validator.validate(graph).ok(), "single node rejected");
        for (const auto id : {"A", "B", "C", "D"})
        {
            add_node(graph, id);
        }
        for (const auto& edge : std::vector<Edge>{{"A", "B"}, {"A", "C"}, {"B", "D"}, {"C", "D"}})
        {
            check(graph.AddEdge(edge).ok(), "diamond edge rejected");
        }
        for (int pass = 0; pass < 2; ++pass)
        {
            check(validator.validate(graph).ok(), "acyclic graph rejected");
            check(graph.GetInDegree("isolated") == 0 && graph.GetInDegree("A") == 0 &&
                  graph.GetInDegree("B") == 1 && graph.GetInDegree("C") == 1 && graph.GetInDegree("D") == 2,
                  "validation changed the graph");
        }

        // T08：纯环没有任何可入队节点。
        WorkflowGraph cycle("cycle");
        add_node(cycle, "A");
        add_node(cycle, "B");
        check(cycle.AddEdge({"A", "B"}).ok() && cycle.AddEdge({"B", "A"}).ok(), "cycle setup failed");
        expect_issue(cycle, ValidationCode::cycle_detected, {"A", "B"});

        // T09：A 可出队，B 和 C 构成环，D 也被阻塞。
        WorkflowGraph partial("partial");
        for (const auto id : {"A", "B", "C", "D"})
        {
            add_node(partial, id);
        }
        check(partial.AddEdge({"B", "C"}).ok() && partial.AddEdge({"C", "B"}).ok() &&
              partial.AddEdge({"C", "D"}).ok(), "partial cycle setup failed");
        expect_issue(partial, ValidationCode::cycle_detected, {"B", "C", "D"});
        check(validator.validate(graph).ok(), "cycle report leaked into the next validation");
        check(calls == 0, "validation ran a task");
    }

    // 手动提交预设结果，调度器自身不应执行任务。
    void test_scheduler()
    {
        int calls = 0;
        WorkflowGraph graph("diamond");
        for (const auto id : {"A", "B", "C", "D"})
        {
            check(graph.AddNode(Node(id, std::make_unique<CountingTask>(calls))).ok(), "node rejected");
        }
        for (const auto& edge : std::vector<Edge>{{"A", "B"}, {"A", "C"}, {"B", "D"}, {"C", "D"}})
        {
            check(graph.AddEdge(edge).ok(), "edge rejected");
        }

        // T12–T14：未领取、未知和重复提交都不能改变队列或提前释放 D。
        const TaskResult success{TaskState::succeeded, "ok"};
        Scheduler run(graph);
        check(!run.Complete("unknown", success) && !run.CompleteException("unknown", "error"), "unknown ID accepted");
        check(!run.Complete("A", {TaskState::canceled, "early"}) && !run.CompleteException("D", "early"),
              "unclaimed result accepted");
        check(run.PopReadyTask() == "A" && !run.PopReadyTask() && !run.IsFinished(), "empty queue ended run");
        check(run.state().progress().running == 1 && run.state().Remaining("D") == 2, "wrong initial state");
        check(run.Complete("A", success) && run.PopReadyTask() == "B", "B not ready after A");
        check(run.Complete("B", success) && run.state().Remaining("D") == 1, "wrong remaining after B");
        check(!run.Complete("B", success) && !run.CompleteException("B", "duplicate"), "duplicate accepted");
        check(run.state().Remaining("D") == 1 && run.state().Result("B").message == "ok" &&
              run.state().Status("D") == NodeState::Pending, "duplicate changed state");
        check(run.PopReadyTask() == "C" && run.Complete("C", success), "C not processed");
        check(run.state().Remaining("D") == 0 && run.PopReadyTask() == "D", "join not released");
        check(run.Complete("D", success) && !run.HasReadyTask() && run.IsFinished(), "diamond not finished");
        check(run.state().progress().succeeded == 4 && graph.GetInDegree("D") == 2, "wrong success count or graph");

        // T15–T16：独立分支继续运行，汇合节点只跳过一次，保留最初的失败源。
        for (const bool fail_both : {false, true})
        {
            Scheduler branch(graph);
            check(branch.PopReadyTask() == "A" && branch.Complete("A", success), "A not processed");
            check(branch.PopReadyTask() == "B" && branch.Complete("B", {TaskState::failed, "bad input"}),
                  "reported failure rejected");
            const auto& state = branch.state();
            check(state.Result("B").failure == NodeFailure::reported && state.Result("B").message == "bad input",
                  "reported failure lost");
            check(state.Status("D") == NodeState::Skipped && branch.PopReadyTask() == "C", "wrong branch skipped");
            const auto remaining = state.Remaining("D");
            check(fail_both ? branch.CompleteException("C", "second failure") : branch.Complete("C", success),
                  "independent branch rejected");
            const auto p = state.progress();
            check(state.Result("D").blockedBy == "B" && state.Remaining("D") == remaining, "skip overwritten");
            check(p.failed == (fail_both ? 2u : 1u) && p.skipped == 1 && p.succeeded + p.failed == 3 &&
                  p.finished == 4 && branch.IsFinished() && !branch.HasReadyTask(), "wrong branch statistics");
        }

        // T16、T29：从根传播异常，即使多条路径汇合也只处理一次。
        Scheduler failed(graph);
        check(failed.PopReadyTask() == "A" && failed.CompleteException("A", "first"), "exception rejected");
        check(!failed.CompleteException("A", "second") && !failed.Complete("A", success), "failure replaced");
        const auto& root = failed.state().Result("A");
        check(root.failure == NodeFailure::exception && root.message == "first", "exception details lost");
        for (const auto id : {"B", "C", "D"})
        {
            check(failed.state().Status(id) == NodeState::Skipped && failed.state().Result(id).blockedBy == "A",
                  "incorrect original blocker");
        }
        check(failed.IsFinished() && failed.state().progress().skipped == 3 && !failed.HasReadyTask(),
              "descendants skipped more than once");

        Scheduler canceled(graph);
        check(canceled.PopReadyTask() == "A" && canceled.Complete("A", success), "A not processed");
        check(canceled.PopReadyTask() == "B" && canceled.Complete("B", {TaskState::canceled, "stop"}),
              "task cancellation rejected");
        check(canceled.state().Result("B").message == "stop" && canceled.state().progress().canceled == 3 &&
              canceled.state().Status("A") == NodeState::Succeeded && !canceled.HasReadyTask() && canceled.IsFinished(),
              "task cancellation changed completed work or left pending work");
        check(calls == 0, "scheduler ran a task");
    }

    void test_scheduler_roots()
    {
        int calls = 0;
        WorkflowGraph graph("roots");
        for (const auto id : {"A", "B", "C"})
        {
            check(graph.AddNode(Node(id, std::make_unique<CountingTask>(calls))).ok(), "node rejected");
        }
        check(graph.AddEdge({"A", "B"}).ok(), "edge rejected");
        const TaskResult success{TaskState::succeeded, {}};
        {
            // T11：新就绪的 B 排在原有根 C 后面。
            Scheduler fifo(graph);
            for (const auto id : {"A", "C", "B"})
            {
                check(fifo.PopReadyTask() == id && fifo.Complete(id, success), "wrong FIFO order");
            }
            check(fifo.IsFinished(), "FIFO run unfinished");

            // T30、T31：重复取消不改写终态，运行中的 A 仍可以提交结果。
            Scheduler stopped(graph);
            stopped.CancelPending();
            stopped.CancelPending();
            check(!stopped.HasReadyTask() && stopped.IsFinished() && stopped.state().progress().canceled == 3,
                  "cancel was not idempotent");
            Scheduler active(graph);
            check(active.PopReadyTask() == "A", "A not ready");
            active.CancelPending();
            check(!active.IsFinished() && active.state().Status("A") == NodeState::Running, "running A canceled");
            check(active.Complete("A", success) && active.IsFinished() && !active.PopReadyTask(), "B reactivated");
            check(active.state().Remaining("B") == 1 && active.state().progress().canceled == 2, "canceled B changed");
        }

        // T10：添加第二个前驱后，B 必须等两个根都完成。
        check(graph.AddEdge({"C", "B"}).ok(), "second edge rejected");
        Scheduler join(graph);
        check(join.PopReadyTask() == "A" && join.Complete("A", success), "A not processed");
        check(join.state().Remaining("B") == 1 && join.PopReadyTask() == "C" && !join.HasReadyTask(), "early join");
        check(join.Complete("C", success) && join.PopReadyTask() == "B" && join.Complete("B", success), "B not released");
        check(join.IsFinished() && calls == 0, "join failed or ran a task");
    }
}

int main()
{
    try
    {
        test_context();
        test_failed_write();
        test_nodes();
        test_add_node();
        test_graph_edges();
        test_graph_validation();
        test_scheduler();
        test_scheduler_roots();
    }
    catch (const std::exception& error)
    {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
