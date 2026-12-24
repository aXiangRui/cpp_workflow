#pragma once

#include <string>
#include <utility>

#include "core/itask.hpp"

namespace workflow::arithmetic
{
    class SubtractTask final : public ITask
    {
    public:
        SubtractTask(std::string left, std::string right, std::string output)
            : left_(std::move(left)), right_(std::move(right)), output_(std::move(output)) {}

        TaskResult run(Context& ctx, const TaskRequest&) const override
        {
            const double a = ctx.get<double>(left_);
            const double b = ctx.get<double>(right_);
            ctx.set(output_, a - b);
            return {TaskState::succeeded, {}};
        }

    private:
        std::string left_, right_, output_;
    };
}
