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
        using RenderWithContext = std::function<std::filesystem::path(const Context&, const Knowledge&, const std::string&)>;

        explicit MaterialTask(Render render, bool lecture = false)
            : MaterialTask([render = std::move(render)](const Context&, const Knowledge& note, const std::string& hint)
              {
                  return render(note, hint);
              }, lecture) {}

        explicit MaterialTask(RenderWithContext render, bool lecture = false)
            : render_(std::move(render)), lecture_(lecture) {}

        TaskResult run(Context& ctx, const TaskRequest& request) const override
        {
            if (request.stop_token.stop_requested()) return {TaskState::canceled, {}};
            const auto& note = ctx.get<Knowledge>("knowledge");
            const std::string empty;
            const auto& supplement = lecture_ ? ctx.get<std::string>("lecture") :
                                     ctx.contains("hint") ? ctx.get<std::string>("hint") : empty;
            auto pdf = render_(ctx, note, supplement);
            if (!std::filesystem::is_regular_file(pdf) || std::filesystem::file_size(pdf) == 0)
                return {TaskState::failed, "Missing PDF output"};
            ctx.set("pdf", std::move(pdf));
            return {TaskState::succeeded, {}};
        }

    private:
        RenderWithContext render_;
        bool lecture_;
    };
}
