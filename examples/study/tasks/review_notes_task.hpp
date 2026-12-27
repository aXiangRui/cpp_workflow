#pragma once

#include "document_import_task.hpp"
#include "knowledge_base_task.hpp"

#include <span>
#include <unordered_set>

namespace workflow::study
{
    class ReviewNotesTask final : public ITask
    {
    public:
        TaskResult run(Context& ctx, const TaskRequest& request) const override
        {
            const auto& slides = ctx.get<std::vector<Slide>>("documents");
            const auto filename = ctx.get<std::filesystem::path>("input_path").filename().u8string();
            Knowledge note{std::string(filename.begin(), filename.end()), "# 课件复习提纲\n"};
            const auto result = AppendSlides(note, slides, request);
            if (result.state != TaskState::succeeded) return result;
            ctx.set("knowledge", std::move(note));
            return {TaskState::succeeded, {}};
        }

        // 逐页提纲和分节提纲共用记录格式，保留原始页码、表格和图示标记。
        static TaskResult AppendSlides(Knowledge& note, std::span<const Slide> slides, const TaskRequest& request)
        {
            for (const auto& slide : slides)
            {
                if (request.stop_token.stop_requested()) return {TaskState::canceled, {}};
                if (slide.title.empty() && slide.blocks.empty() && !slide.needs_review) continue;
                // 导入器已将正文中的制表符、换行转换为空格。记录类型与内容独立，
                // 普通文字中的竖线、Markdown 标记等不会改变排版结构。
                note.text += "\n## " + std::to_string(slide.slide_no) + "\t" + slide.title + "\n";
                std::unordered_set<std::string_view> seen;
                for (const auto& block : slide.blocks)
                {
                    if (!block.text.empty() && seen.insert(block.text).second)
                        note.text += "P\t" + std::to_string(block.level) + "\t" + block.text + "\n";
                    if (!block.rows.empty())
                    {
                        note.text += block.header ? "T\t1\n" : "T\t0\n";
                        for (const auto& row : block.rows)
                        {
                            note.text += "R";
                            for (const auto& cell : row) note.text += "\t" + cell;
                            note.text += "\n";
                        }
                    }
                    for (const auto& cell : block.shared_cells) note.text += "C\t" + cell + "\n";
                }
                if (slide.needs_review) note.text += "I\n";
                if (note.text.size() > 2 * 1024 * 1024) return {TaskState::failed, "Outline exceeds 2 MiB"};
            }
            return {TaskState::succeeded, {}};
        }
    };
}
