#pragma once

#include "common/type.hpp"
#include "core/context.hpp"

namespace workflow
{
    class ITask
    {
    public:
        virtual ~ITask() = default;
        virtual TaskResult run(Context& context, const TaskRequest& request) const = 0;
    };
}
