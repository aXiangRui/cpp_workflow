#pragma once

#include <cstddef>
#include <unordered_map>
#include <string>
#include <array>
#include <utility>
#include <algorithm>
#include "common/type.hpp"
#include "graph/workflowgraph.hpp"

namespace workflow
{
    using NodeID = std::string;
    class ExecutionState
    {
        public:
        ExecutionState( const WorkflowGraph& graph)
            : progress_{}
        {
            progress_.total = graph.NodeCount();
            progress_.pending = graph.NodeCount();

            results_.reserve(graph.NodeCount());
            remaining_.reserve(graph.NodeCount());

            for(const auto& node : graph.GetNodes())
            {
                NodeID id = node.id();
                results_.emplace(id, NodeResult{
                    .nodeID = id,
                    .state = NodeState::Pending,
                    .message = "",
                    .failure = std::nullopt,
                    .blockedBy = std::nullopt
                });
                remaining_.emplace(id, graph.GetInDegree(id));
            }
        }

        NodeState Status(const NodeID& id) const
        {
            return results_.at(id).state;
        }

        std::size_t Remaining(const NodeID& id) const
        {
            return remaining_.at(id);
        }

        const NodeResult& Result(const NodeId& id) const
        {
            return results_.at(id);
        }

        Progress progress() const
        {
            return progress_;
        }

        private:
        std::unordered_map<NodeID, NodeResult> results_;
        std::unordered_map<NodeID, std::size_t> remaining_;
        Progress progress_;

        friend class Scheduler;

        bool Transition(const NodeID& id, NodeState next)
        {
            auto it = results_.find(id);
            if (it == results_.end())
                return false;
            auto& result = it->second;
            NodeState old = result.state;
            if (!CanTransition(old, next))
                return false;
            DecrementCount(old);
            IncrementCount(next);
            result.state = next;
            return true;
        }

        // 判断状态转换是否合法
        bool CanTransition(NodeState old, NodeState next) const
        {
            return std::ranges::find(
                    transitions_,
                    std::pair{old, next}
                ) != transitions_.end();
        }

        // 减少对应状态的计数
        void DecrementCount(NodeState state)
        {
            switch (state)
                {
                    case NodeState::Pending:
                        --progress_.pending;
                        break;

                    case NodeState::Ready:
                        --progress_.ready;
                        break;

                    case NodeState::Running:
                        --progress_.running;
                        break;

                    default:
                        break;
                }
        }

        // 增加对应状态的计数
        void IncrementCount(NodeState state)
        {
            switch (state)
                {
                    case NodeState::Ready:
                        ++progress_.ready;
                        break;

                    case NodeState::Running:
                        ++progress_.running;
                        break;

                    case NodeState::Succeeded:
                        ++progress_.succeeded;
                        ++progress_.finished;
                        break;

                    case NodeState::Failed:
                        ++progress_.failed;
                        ++progress_.finished;
                        break;

                    case NodeState::Skipped:
                        ++progress_.skipped;
                        ++progress_.finished;
                        break;

                    case NodeState::Canceled:
                        ++progress_.canceled;
                        ++progress_.finished;
                        break;

                    default:
                        break;
                }
        }

        using S = NodeState;

        inline static constexpr
        std::array<std::pair<S, S>, 8> transitions_ = {{
            {S::Pending, S::Ready},
            {S::Pending, S::Skipped},
            {S::Pending, S::Canceled},

            {S::Ready, S::Running},
            {S::Ready, S::Canceled},

            {S::Running, S::Succeeded},
            {S::Running, S::Failed},
            {S::Running, S::Canceled}
        }};
    };
}