#pragma once

#include "knowledge_base_task.hpp"

#include <filesystem>
#include <functional>
#include <string>
#include <utility>

namespace workflow::study
{
    class MaterialTask final : public ITask
    {
    public:
        using Render = std::function<std::filesystem::path(const Knowledge&, const std::string&)>;

        explicit MaterialTask(Render render) : render_(std::move(render)) {}

        TaskResult run(Context& ctx, const TaskRequest& request) const override
        {
            if (request.stop_token.stop_requested()) return {TaskState::canceled, {}};
            const auto& note = ctx.get<Knowledge>("knowledge");
            const auto hint = ctx.contains("hint") ? ctx.get<std::string>("hint") : std::string{};
            auto pdf = render_(note, hint);
            if (!std::filesystem::is_regular_file(pdf) || std::filesystem::file_size(pdf) == 0)
                return {TaskState::failed, "Missing PDF output"};
            ctx.set("pdf", std::move(pdf));
            return {TaskState::succeeded, {}};
        }

    private:
        Render render_;
    };
}
