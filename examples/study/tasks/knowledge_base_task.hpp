#pragma once

#include "core/itask.hpp"

#include <filesystem>
#include <fstream>
#include <iterator>
#include <optional>
#include <stdexcept>
#include <string>
#include <utility>

namespace workflow::study
{
    struct Knowledge
    {
        std::string id;
        std::string text;
    };

    // 只在指定目录的一级 Markdown 笔记中查找，不把查询词拼成文件路径。
    class KnowledgeBaseTask final : public ITask
    {
    public:
        explicit KnowledgeBaseTask(std::filesystem::path folder) : folder_(std::move(folder)) {}

        TaskResult run(Context& ctx, const TaskRequest& request) const override
        {
            namespace fs = std::filesystem;
            const auto& query = ctx.get<std::string>("topic");
            if (query.find_first_not_of(" \r\n\t") == std::string::npos)
                return {TaskState::failed, "Empty topic"};

            std::optional<Knowledge> match;
            bool ambiguous = false;
            for (const auto& file : fs::directory_iterator(folder_))
            {
                if (request.stop_token.stop_requested()) return {TaskState::canceled, {}};
                if (file.is_symlink() || !file.is_regular_file() || file.path().extension() != ".md") continue;

                const auto stem = file.path().stem().u8string();
                std::string id(stem.begin(), stem.end());
                if (file.file_size() > 64 * 1024) return {TaskState::failed, "Note exceeds 64 KiB"};
                std::ifstream input(file.path(), std::ios::binary);
                if (!input) return {TaskState::failed, "Cannot open knowledge note"};
                std::string text(std::istreambuf_iterator<char>{input}, {});
                if (text.starts_with("\xef\xbb\xbf")) text.erase(0, 3);

                // 精确 ID 优先。多个正文命中时不擅自选取第一篇。
                if (id == query)
                {
                    match = Knowledge{std::move(id), std::move(text)};
                    ambiguous = false;
                    break;
                }
                if (text.find(query) != std::string::npos)
                {
                    if (match) ambiguous = true;
                    else match = Knowledge{std::move(id), std::move(text)};
                }
            }
            if (ambiguous) return {TaskState::failed, "Multiple notes match. Use an exact note ID"};
            if (!match) return {TaskState::failed, "No matching knowledge note"};
            if (!match->text.starts_with("# ")) return {TaskState::failed, "Missing note title"};
            ctx.set("knowledge", std::move(*match));
            return {TaskState::succeeded, {}};
        }

    private:
        std::filesystem::path folder_;
    };
}
