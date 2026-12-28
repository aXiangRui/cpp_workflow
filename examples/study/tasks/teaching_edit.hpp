#pragma once

#include "lecture_data.hpp"

#include <set>
#include <string_view>

namespace workflow::study::lecture
{
    inline bool IsExplanation(const std::string& type)
    {
        return type == "paragraph" || type == "definition" || type == "knowledge_box" ||
               type == "exam_box" || type == "mistake_box" || type == "example";
    }

    inline bool CanShorten(const DocumentBlock& block)
    {
        return block.type == "paragraph" || block.type == "item" || block.type == "knowledge_box" ||
               block.type == "supplement";
    }

    // 删并只接受完整句或同一表格行的复述。保留数字、条件、符号和词序，不凭相似度删除。
    inline std::string ComparisonText(std::string_view value)
    {
        std::string result;
        for (std::size_t i = 0; i < value.size();)
        {
            const auto mark = value.substr(i, 3);
            if (mark == "：" || mark == "、" || mark == "，" || mark == "；" || mark == "。")
            {
                result += '\n';
                i += 3;
            }
            else result += value[i++];
        }
        if (!result.empty() && result.back() == '\n') result.pop_back();
        return result;
    }

    inline bool Repeats(const DocumentBlock& part, const DocumentBlock& keep)
    {
        if (!CanShorten(part) || keep.type == "exercise" || keep.type == "caveat" || keep.type == "formula")
            return false;
        for (auto page : part.pages)
            if (std::find(keep.pages.begin(), keep.pages.end(), page) == keep.pages.end()) return false;
        const auto key = ComparisonText(part.text);
        if (key.empty()) return false;
        if (keep.type != "table")
        {
            if (part.text == keep.text) return true;
            // 只有逐字相同的完整句子可以由较长讲解覆盖，不匹配半句或否定句的后半截。
            if (!part.text.ends_with("。") || Characters(part.text) < 10) return false;
            return keep.text.starts_with(part.text) || keep.text.find("。" + part.text) != std::string::npos;
        }
        for (std::size_t r = 1; r < keep.rows.size(); ++r)
        {
            std::string row;
            for (const auto& cell : keep.rows[r])
            {
                if (!row.empty()) row += '\n';
                row += ComparisonText(cell);
            }
            if (row == key) return true;
        }
        return false;
    }

    struct EditedSection
    {
        SectionDraft output;
        std::map<std::size_t, std::size_t> merged, references;
    };

    class TeachingEditor
    {
    public:
        EditedSection Edit(const SectionDraft& draft)
        {
            const auto& parts = draft.revised ? *draft.revised : draft.blocks;
            EditedSection result{{draft.id, draft.title, {}}, {}, {}};
            auto& output = result.output.blocks;
            auto explanations = std::count_if(parts.begin(), parts.end(), [](const auto& block)
            {
                return IsExplanation(block.type);
            });
            std::map<std::pair<std::string, std::string>, std::size_t> seen;
            std::set<std::size_t> retained;
            if (draft.review)
            {
                for (auto [from, to] : draft.review->duplicates)
                {
                    const auto& part = parts.at(from - 1);
                    if (draft.review->duplicates.contains(to) || retained.contains(from) || result.merged.contains(to) ||
                        (IsExplanation(part.type) && explanations <= 1) || !Repeats(part, parts.at(to - 1))) continue;
                    result.merged.emplace(from, to);
                    retained.insert(to);
                    if (IsExplanation(part.type)) --explanations;
                }
            }

            // 初稿编号贯穿审核和报告。只在准备导出时生成新的内容块序列。
            std::vector<std::size_t> original;
            for (std::size_t i = 0; i < parts.size(); ++i)
            {
                if (result.merged.contains(i + 1)) continue;
                const auto& part = parts[i];
                const bool editable = (CanShorten(part) || part.type == "definition") && Characters(part.text) >= 10;
                const auto key = std::make_pair(part.type, part.text);
                if (editable && !retained.contains(i + 1))
                {
                    if (auto found = seen.find(key); found != seen.end())
                    {
                        auto& pages = output[found->second].pages;
                        for (auto page : part.pages)
                            if (std::find(pages.begin(), pages.end(), page) == pages.end()) pages.push_back(page);
                        result.merged.emplace(i + 1, original[found->second]);
                        if (IsExplanation(part.type)) --explanations;
                        continue;
                    }
                }
                if (editable) seen.emplace(key, output.size());
                original.push_back(i + 1);
                output.push_back(part);
            }

            // 跨节只引用前文中逐字相同的长定义或知识框，原节的来源页和配图锚点留在原位。
            for (std::size_t i = 0; i < output.size(); ++i)
            {
                auto& part = output[i];
                if ((part.type != "definition" && part.type != "knowledge_box") || Characters(part.text) < 40) continue;
                auto [where, first] = explained_.emplace(part.text, draft.id);
                if (first || where->second == draft.id || explanations <= 1 || retained.contains(original[i])) continue;
                part.type = "paragraph";
                part.text = "定义与说明见第 " + std::to_string(where->second) + " 节。";
                result.references.emplace(original[i], where->second);
                --explanations;
            }
            return result;
        }

    private:
        std::map<std::string, std::size_t> explained_;
    };
}
