#include "tasks/iteration_task.hpp"

#include <iostream>
#include <memory>
#include <stop_token>

namespace
{
    using namespace workflow;

    void Require(bool condition, const char* message)
    {
        if (!condition) throw std::runtime_error(message);
    }

    struct Probe
    {
        int calls = 0;
        std::stop_source stop;
    };

    class InspectItem final : public ITask
    {
    public:
        explicit InspectItem(Probe& probe) : probe_(probe) {}

        TaskResult run(Context& ctx, const TaskRequest& request) const override
        {
            ++probe_.calls;
            Require(!ctx.contains("private") && !ctx.contains("temp"), "Context leaked");
            Require(request.stop_token == probe_.stop.get_token(), "Stop token lost");
            const int item = ctx.get<int>("item");
            if (item == -1) return {TaskState::failed, "Bad item"};
            if (item == -2) probe_.stop.request_stop();
            ctx.set("temp", std::to_string(ctx.get<std::size_t>("index")) + "=" + std::to_string(item));
            return {TaskState::succeeded, {}};
        }

    private:
        Probe& probe_;
    };

    class FinishItem final : public ITask
    {
    public:
        TaskResult run(Context& ctx, const TaskRequest&) const override
        {
            const int value = ctx.get<int>("item");
            if (value == -3) return {TaskState::succeeded, {}};
            if (value == -4) ctx.set("label", value);
            else ctx.set("label", ctx.get<std::string>("temp"));
            return {TaskState::succeeded, {}};
        }
    };
}

int main()
{
    try
    {
        Probe probe;
        WorkflowGraph body("body");
        Require(body.AddNode(Node("inspect", std::make_unique<InspectItem>(probe))).ok(), "inspect");
        Require(body.AddNode(Node("finish", std::make_unique<FinishItem>())).ok(), "finish");
        Require(body.AddEdge({"inspect", "finish"}).ok(), "edge");
        using Map = IterationTask<int, std::string>;
        WorkflowGraph outer("outer");
        auto map = std::make_unique<Map>(std::move(body), "items", "labels", "label");
        Require(outer.AddNode(Node("iterate", std::move(map))).ok(), "iterate");
        Context ctx;
        ctx.set("private", 123);
        auto execute = [&](std::vector<int> items)
        {
            probe.calls = 0;
            ctx.set("items", std::move(items));
            return WorkflowExecutor{}.execute(outer, ctx, {probe.stop.get_token()});
        };
        using Labels = std::vector<std::string>;
        Require(execute({}).state == RunState::Succeeded && probe.calls == 0 &&
                ctx.get<Labels>("labels").empty(), "Empty input");
        const Labels expected{"0=9", "1=2", "2=9"};
        Require(execute({9, 2, 9}).state == RunState::Succeeded && probe.calls == 3 &&
                ctx.get<Labels>("labels") == expected && !ctx.contains("temp"), "Order or isolation");
        for (const int item : {-1, -3, -4})
        {
            const auto result = execute({1, item, 3});
            const auto& message = result.nodes.at(0).message;
            Require(result.state == RunState::Failed && probe.calls == 2 && message.starts_with("Iteration 2/3") &&
                    ctx.get<Labels>("labels") == expected, "Failure published partial results");
            if (item == -1) Require(message.ends_with("inspect: Bad item"), "Lost node failure");
        }
        Require(execute({1, -2, 3}).state == RunState::Canceled && probe.calls == 2 &&
                ctx.get<Labels>("labels") == expected, "Cancellation during iteration");
        Require(execute({1}).state == RunState::Canceled && probe.calls == 0, "Canceled before start");
    }
    catch (const std::exception& error)
    {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
