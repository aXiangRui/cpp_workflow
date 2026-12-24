#pragma once

#include <algorithm>
#include <cstddef>
#include <span>
#include <stdexcept>
#include <unordered_map>
#include <utility>
#include <vector>

#include "common/error.hpp"
#include "common/type.hpp"
#include "core/edge.hpp"
#include "core/node.hpp"

namespace workflow
{
    class WorkflowGraph
    {
    public:
        explicit WorkflowGraph(WorkflowID id) : id_(std::move(id))
        {
            if (id_.empty())
            {
                throw std::invalid_argument("Workflow ID cannot be empty");
            }
        }

        WorkflowGraph(const WorkflowGraph&) = delete;
        WorkflowGraph& operator=(const WorkflowGraph&) = delete;
        WorkflowGraph(WorkflowGraph&&) = default;
        WorkflowGraph& operator=(WorkflowGraph&&) = default;

        [[nodiscard]] BuildResult AddNode(Node&& node)
        {
            if (node.id().empty() || !node.task_)
            {
                return {BuildError::invalid_node, {node.id()}, "Node has no ID or task"};
            }

            // 新节点的下标就是插入前的节点数。重复时不覆盖已有下标。
            const std::size_t position = nodes_.size();
            const auto [entry, inserted] = index_.try_emplace(node.id(), position);
            if (!inserted)
            {
                return {BuildError::duplicate_node, {node.id()}, "Node ID already exists"};
            }

            try
            {
                successors_.emplace_back();
                predecessors_.emplace_back();
                // 最后才接管任务。Node 的移动构造不会抛异常。
                nodes_.push_back(std::move(node));
            }
            catch (...)
            {
                // 扩容失败时，只撤销本次插入成功的部分。
                if (predecessors_.size() > position)
                {
                    predecessors_.pop_back();
                }
                if (successors_.size() > position)
                {
                    successors_.pop_back();
                }
                index_.erase(entry);
                throw;
            }

            return {};
        }

        [[nodiscard]] BuildResult AddEdge(const Edge& edge)
        {
            const auto from = index_.find(edge.from);
            if (from == index_.end())
            {
                return {BuildError::missing_source, {edge.from, edge.to}, "Source node not found"};
            }
            const auto to = index_.find(edge.to);
            if (to == index_.end())
            {
                return {BuildError::missing_target, {edge.from, edge.to}, "Target node not found"};
            }
            if (edge.from == edge.to)
            {
                return {BuildError::self_loop, {edge.from, edge.to}, "Self-loop is not allowed"};
            }

            // A → B 只需在 A 的后继里检查 B 是否已经存在。
            auto& successors = successors_[from->second];
            auto& predecessors = predecessors_[to->second];
            if (std::find(successors.begin(), successors.end(), edge.to) != successors.end())
            {
                return {BuildError::duplicate_edge, {edge.from, edge.to}, "Edge already exists"};
            }

            const auto previous_size = predecessors.size();
            successors.push_back(edge.to);
            try
            {
                predecessors.push_back(edge.from);
                edges_.push_back(edge);
            }
            catch (...)
            {
                // 保持边表和两个方向的邻接表一致。
                if (predecessors.size() > previous_size)
                {
                    predecessors.pop_back();
                }
                successors.pop_back();
                throw;
            }

            return {};
        }

        const WorkflowID& id() const noexcept
        {
            return id_;
        }

        const Node* GetNode(const NodeID& id) const
        {
            const auto it = index_.find(id);
            return it == index_.end() ? nullptr : &nodes_[it->second];
        }

        std::span<const Node> GetNodes() const noexcept
        {
            return nodes_;
        }

        std::span<const Edge> GetEdges() const noexcept
        {
            return edges_;
        }

        std::size_t NodeCount() const noexcept
        {
            return nodes_.size();
        }

        std::size_t EdgeCount() const noexcept
        {
            return edges_.size();
        }

        std::span<const NodeID> GetSuccessors(const NodeID& id) const
        {
            return successors_.at(index_.at(id));
        }

        std::span<const NodeID> GetPredecessors(const NodeID& id) const
        {
            return predecessors_.at(index_.at(id));
        }

        std::size_t GetInDegree(const NodeID& id) const
        {
            return GetPredecessors(id).size();
        }

        std::size_t GetOutDegree(const NodeID& id) const
        {
            return GetSuccessors(id).size();
        }

        std::vector<NodeID> GetRootNodes() const
        {
            std::vector<NodeID> roots;
            for (std::size_t i = 0; i < nodes_.size(); ++i)
            {
                if (predecessors_[i].empty())
                {
                    roots.push_back(nodes_[i].id());
                }
            }
            return roots;
        }

    private:
        WorkflowID id_;
        std::vector<Node> nodes_;
        std::vector<Edge> edges_;
        std::unordered_map<NodeID, std::size_t> index_;
        std::vector<std::vector<NodeID>> successors_;
        std::vector<std::vector<NodeID>> predecessors_;
    };
}
