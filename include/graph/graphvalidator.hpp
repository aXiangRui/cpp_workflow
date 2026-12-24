#pragma once

#include <cstddef>
#include <queue>
#include <set>
#include <unordered_map>
#include <unordered_set>
#include <utility>

#include "common/error.hpp"
#include "common/type.hpp"
#include "graph/workflowgraph.hpp"

namespace workflow
{
    class GraphValidator
    {
    public:
        [[nodiscard]] ValidationReport validate(const WorkflowGraph& graph) const
        {
            ValidationReport report = check_structure(graph);
            if (!report.ok())
            {
                return report;
            }

            // 每次校验独立维护剩余入度，保留原图的依赖关系。
            std::unordered_map<NodeID, std::size_t> in_degree;
            in_degree.reserve(graph.NodeCount());
            std::queue<NodeID> ready;
            for (const auto& node : graph.GetNodes())
            {
                const auto degree = graph.GetInDegree(node.id());
                in_degree.emplace(node.id(), degree);
                if (degree == 0)
                {
                    ready.push(node.id());
                }
            }

            // Kahn 算法只模拟解除依赖，不执行任务。
            std::size_t processed = 0;
            while (!ready.empty())
            {
                const NodeID current = std::move(ready.front());
                ready.pop();
                ++processed;

                for (const auto& next : graph.GetSuccessors(current))
                {
                    auto& remaining = in_degree.at(next);
                    --remaining;
                    if (remaining == 0)
                    {
                        ready.push(next);
                    }
                }
            }

            if (processed != graph.NodeCount())
            {
                // 按节点添加顺序列出未出队节点，其中也可能有被环阻塞的后继。
                ValidationIssue issue{ValidationCode::cycle_detected, {},
                                      "Cycle detected. Listed nodes are in or blocked by a cycle."};
                for (const auto& node : graph.GetNodes())
                {
                    if (in_degree.at(node.id()) > 0)
                    {
                        issue.nodeIDs.push_back(node.id());
                    }
                }
                report.issues.push_back(std::move(issue));
            }
            return report;
        }

    private:
        static ValidationReport check_structure(const WorkflowGraph& graph)
        {
            ValidationReport report;
            if (graph.NodeCount() == 0)
            {
                report.issues.push_back({ValidationCode::empty_graph, {}, "Workflow graph is empty"});
            }

            std::unordered_set<NodeID> seen_nodes;
            seen_nodes.reserve(graph.NodeCount());
            for (const auto& node : graph.GetNodes())
            {
                if (node.id().empty())
                {
                    report.issues.push_back({
                        ValidationCode::invalid_node,
                        {node.id()},
                        "Node ID cannot be empty!"
                    });
                }
                else if (!seen_nodes.insert(node.id()).second)
                {
                    report.issues.push_back({
                        ValidationCode::invalid_node,
                        {node.id()},
                        "Duplicate node ID!"
                    });
                }

                if (!node.HasTask())
                {
                    report.issues.push_back({
                        ValidationCode::invalid_node,
                        {node.id()},
                        "Node task cannot be null!"
                    });
                }
            }

            std::set<std::pair<NodeID, NodeID>> seen_edges;
            for (const auto& edge : graph.GetEdges())
            {
                if (!seen_nodes.contains(edge.from) ||
                    !seen_nodes.contains(edge.to))
                {
                    report.issues.push_back({
                        ValidationCode::invalid_endpoint,
                        {edge.from, edge.to},
                        "Invalid edge endpoint!"
                    });
                }

                if (edge.from == edge.to)
                {
                    report.issues.push_back({
                        ValidationCode::self_loop,
                        {edge.from, edge.to},
                        "Self loop detected!"
                    });
                }

                if (!seen_edges.emplace(edge.from, edge.to).second)
                {
                    report.issues.push_back({
                        ValidationCode::duplicate_edge,
                        {edge.from, edge.to},
                        "Duplicate edge!"
                    });
                }
            }
            return report;
        }
    };
}
