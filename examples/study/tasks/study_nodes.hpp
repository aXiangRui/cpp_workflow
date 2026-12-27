#pragma once

#include "core/node.hpp"

#include <functional>
#include <memory>
#include <utility>

namespace workflow::study
{
    // 仅为需要实时进度的讲义任务包装节点。子图沿用同一个回调，不改调度器。
    class StudyNodes
    {
    public:
        using OnStart = std::function<void(const Context&, const TaskRequest&)>;

        StudyNodes() = default;
        explicit StudyNodes(OnStart start) : start_(std::move(start)) {}

        Node Make(NodeID id, std::unique_ptr<ITask> task) const
        {
            if (start_) task = std::make_unique<ObservedTask>(start_, std::move(task));
            return Node(std::move(id), std::move(task));
        }

    private:
        class ObservedTask final : public ITask
        {
        public:
            ObservedTask(OnStart start, std::unique_ptr<ITask> task)
                : start_(std::move(start)), task_(std::move(task)) {}

            TaskResult run(Context& ctx, const TaskRequest& request) const override
            {
                start_(ctx, request);
                return task_->run(ctx, request);
            }

        private:
            OnStart start_;
            std::unique_ptr<ITask> task_;
        };

        OnStart start_;
    };
}
