#pragma once

#include "knowledge_base_task.hpp"

#include <functional>
#include <string>
#include <utility>

namespace workflow::study
{
    class LLMTask final : public ITask
    {
    public:
        // 具体模型服务在建图时传入。它只收到选中的一篇笔记。
        using Generate = std::function<std::string(const Knowledge&)>;

        explicit LLMTask(Generate generate) : generate_(std::move(generate)) {}

        TaskResult run(Context& ctx, const TaskRequest& request) const override
        {
            if (request.stop_token.stop_requested()) return {TaskState::canceled, {}};
            auto hint = generate_(ctx.get<Knowledge>("knowledge"));
            if (hint.find_first_not_of(" \n\r\t") == std::string::npos)
                return {TaskState::failed, "Model returned an empty hint"};
            ctx.set("hint", std::move(hint));
            return {TaskState::succeeded, {}};
        }

    private:
        Generate generate_;
    };
}
