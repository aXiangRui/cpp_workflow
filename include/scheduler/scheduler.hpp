#pragma once

#include <optional>
#include <queue>
#include <stdexcept>
#include <string>
#include <utility>

#include "graph/workflowgraph.hpp"
#include "scheduler/executionstate.hpp"

namespace workflow
{
    class Scheduler
    {
    public:
        Scheduler(const WorkflowGraph& graph) : graph_(graph), state_(graph)
        {
            for(const auto & id : graph_.GetRootNodes())
            {
                if(state_.Transition(id, NodeState::Ready))
                {
                    ready_.push(id);
                }
            }
        }

        bool HasReadyTask() const
        {
            return !ready_.empty();
        }

        std::optional<NodeID> PopReadyTask()
        {
            if(ready_.empty())
            {
                return std::nullopt;
            }

            NodeID id = ready_.front();

            if(!state_.Transition(id, NodeState::Running))
            {
                throw std::invalid_argument("Invalid task stage!");
            }

            ready_.pop();
            return id;
        }

        bool Complete(const NodeID& id, TaskResult result)
        {
            switch (result.state)
            {
                case TaskState::succeeded:
                    return Finish(id, NodeState::Succeeded, std::move(result.message));
                case TaskState::failed:
                    return Finish(id, NodeState::Failed, std::move(result.message), NodeFailure::reported);
                case TaskState::canceled:
                    return Finish(id, NodeState::Canceled, std::move(result.message));
            }
            return false;
        }

        bool CompleteException(const NodeID& id, std::string message)
        {
            return Finish(id, NodeState::Failed, std::move(message), NodeFailure::exception);
        }

        void CancelPending()
        {
            for(const auto& node : graph_.GetNodes())
            {
                const auto& id = node.id();
                auto status = state_.Status(id);
                if(status == NodeState::Pending || status == NodeState::Ready)
                {
                    state_.Transition(id, NodeState::Canceled);
                }
            }
            while (!ready_.empty())
            {
                ready_.pop();
            }
        }

        const ExecutionState& state() const
        {
            return state_;
        }

        bool IsFinished() const
        {
            const auto progress = state_.progress();
            return progress.finished == progress.total;
        }

    private:
        // 返回值表示是否接收了本次提交。任务失败也可以是有效提交。
        bool Finish(const NodeID& id, NodeState outcome, std::string message,
                    std::optional<NodeFailure> failure = std::nullopt)
        {
            auto it = state_.results_.find(id);
            if (it == state_.results_.end() || it->second.state != NodeState::Running)
            {
                return false;
            }

            if (!state_.Transition(id, outcome))
            {
                return false;
            }
            auto& record = it->second;
            record.message = std::move(message);
            record.failure = failure;

            if (outcome == NodeState::Succeeded)
            {
                ReleaseSuccessors(record.nodeID);
            }
            else if (outcome == NodeState::Failed)
            {
                SkipDescendants(record.nodeID);
            }
            else
            {
                CancelPending();
            }
            return true;
        }

        void ReleaseSuccessors(const NodeID& id)
        {
            for (const auto& next : graph_.GetSuccessors(id))
            {
                // 已跳过或取消的节点保留原来的剩余依赖数。
                if (state_.Status(next) != NodeState::Pending)
                {
                    continue;
                }

                auto& remaining = state_.remaining_.at(next);
                --remaining;
                if (remaining == 0 && state_.Transition(next, NodeState::Ready))
                {
                    ready_.push(next);
                }
            }
        }

        void SkipDescendants(const NodeID& failedID)
        {
            std::queue<NodeID> pending;
            pending.push(failedID);
            while (!pending.empty())
            {
                const NodeID current = std::move(pending.front());
                pending.pop();
                for (const auto& next : graph_.GetSuccessors(current))
                {
                    // 只有 Pending 能转为 Skipped。汇合处只记录第一次阻塞的源头。
                    if (state_.Transition(next, NodeState::Skipped))
                    {
                        state_.results_.at(next).blockedBy = failedID;
                        pending.push(next);
                    }
                }
            }
        }

        const WorkflowGraph& graph_;
        ExecutionState state_;
        std::queue<NodeID> ready_;
    };
}
