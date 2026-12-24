#include "tasks/add_task.hpp"
#include "tasks/subtract_task.hpp"
#include "tasks/multiply_task.hpp"
#include "tasks/divide_task.hpp"
#include "graph/workflowgraph.hpp"
#include "scheduler/workflowexecutor.hpp"

#include <cmath>
#include <exception>
#include <iostream>
#include <memory>
#include <stdexcept>
#include <string>

namespace
{
    using namespace workflow;
    using namespace workflow::arithmetic;

    void CheckBuild(const BuildResult& result)
    {
        if (!result.ok())
        {
            throw std::runtime_error(result.message);
        }
    }

    WorkflowGraph MakeGraph()
    {
        WorkflowGraph graph("arithmetic");
        // 三个参数依次是左操作数、右操作数、输出在 Context 中的键名。
        CheckBuild(graph.AddNode(Node("add", std::make_unique<AddTask>("a", "b", "sum"))));
        CheckBuild(graph.AddNode(Node("subtract", std::make_unique<SubtractTask>("a", "b", "difference"))));
        CheckBuild(graph.AddNode(Node("multiply", std::make_unique<MultiplyTask>("sum", "difference", "product"))));
        CheckBuild(graph.AddNode(Node("divide", std::make_unique<DivideTask>("product", "divisor", "answer"))));

        // 加减法独立，乘法等待两者，最后执行除法。
        CheckBuild(graph.AddEdge({"add", "multiply"}));
        CheckBuild(graph.AddEdge({"subtract", "multiply"}));
        CheckBuild(graph.AddEdge({"multiply", "divide"}));
        return graph;
    }

    double ParseNumber(const std::string& text)
    {
        std::size_t end = 0;
        const double value = std::stod(text, &end);
        if (end != text.size() || !std::isfinite(value))
        {
            throw std::invalid_argument("Invalid number: " + text);
        }
        return value;
    }
}

int main(int argc, char* argv[])
{
    if (argc != 1 && argc != 4)
    {
        std::cerr << "Usage: workflow_arithmetic [a b divisor]\n";
        return 1;
    }

    try
    {
        const auto graph = MakeGraph();
        workflow::Context ctx;
        ctx.set("a", argc == 4 ? ParseNumber(argv[1]) : 10.0);
        ctx.set("b", argc == 4 ? ParseNumber(argv[2]) : 4.0);
        ctx.set("divisor", argc == 4 ? ParseNumber(argv[3]) : 2.0);

        workflow::WorkflowExecutor executor;
        const auto report = executor.execute(graph, ctx, {});
        if (report.state != workflow::RunState::Succeeded)
        {
            std::cerr << report.message << '\n';
            for (const auto& node : report.nodes)
            {
                if (node.state == workflow::NodeState::Failed)
                {
                    std::cerr << node.nodeID << ": " << node.message << '\n';
                }
            }
            return 2;
        }

        for (const auto key : {"sum", "difference", "product", "answer"})
        {
            std::cout << key << " = " << ctx.get<double>(key) << '\n';
        }
    }
    catch (const std::exception& error)
    {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
