#pragma once

#include <string>
#include <utility>

#include "core/itask.hpp"

namespace workflow::arithmetic
{
    class DivideTask final : public ITask
    {
    public:
        DivideTask(std::string left, std::string right, std::string output)
            : left_(std::move(left)), right_(std::move(right)), output_(std::move(output)) {}

        TaskResult run(Context& ctx, const TaskRequest&) const override
        {
            const double dividend = ctx.get<double>(left_);
            const double divisor = ctx.get<double>(right_);
            if (divisor == 0.0)
            {
                return {TaskState::failed, "Division by zero"};
            }
            ctx.set(output_, dividend / divisor);
            return {TaskState::succeeded, {}};
        }

    private:
        std::string left_, right_, output_;
    };
}
