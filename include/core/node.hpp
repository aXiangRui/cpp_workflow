#pragma once

#include <memory>
#include <stdexcept>
#include <utility>

#include "common/type.hpp"
#include "core/itask.hpp"

namespace workflow
{
    class Node
    {
    public:
        Node(NodeID id, std::unique_ptr<ITask> task)
            : id_(std::move(id)), task_(std::move(task))
        {
            if (id_.empty())
            {
                throw std::invalid_argument("Node ID cannot be empty");
            }
            if (!task_)
            {
                throw std::invalid_argument("Node task cannot be null");
            }
        }

        Node(const Node&) = delete;
        Node& operator=(const Node&) = delete;
        Node(Node&&) noexcept = default;
        Node& operator=(Node&&) noexcept = default;

        const NodeID& id() const noexcept
        {
            return id_;
        }

        const ITask& task() const
        {
            if (!task_)
            {
                throw std::logic_error("Task has been moved out of this node");
            }
            return *task_;
        }

        [[nodiscard]] bool HasTask() const noexcept
        {
            return task_ != nullptr;
        }

    private:
        // 建图时需要检查任务是否已被移走，不能直接解引用空指针。
        friend class WorkflowGraph;

        NodeID id_;
        std::unique_ptr<ITask> task_;
    };
}
