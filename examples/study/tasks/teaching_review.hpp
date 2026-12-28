#pragma once

#include "lecture.hpp"
#include "teaching_edit.hpp"

#include <nlohmann/json.hpp>
#include <algorithm>
#include <set>
#include <stdexcept>
#include <utility>

namespace workflow::study
{
    namespace teaching_review
    {
        using Json = nlohmann::json;

        inline const std::string& Text(const Json& value, std::size_t limit = 4800)
        {
            const auto& text = value.get_ref<const std::string&>();
            if (text.size() > limit || text.find_first_not_of(' ') == std::string::npos)
                throw std::runtime_error("Invalid teaching review text");
            // JSON 已校验 UTF-8，另排除 C0、C1 控制字符和 Unicode 换行符。
            for (std::size_t i = 0; i < text.size(); ++i)
            {
                const auto c = static_cast<unsigned char>(text[i]);
                if (c < 32 || c == 127 || (c == 0xc2 && static_cast<unsigned char>(text[i + 1]) < 0xa0) ||
                    (c == 0xe2 && (text.compare(i, 3, "\u2028") == 0 || text.compare(i, 3, "\u2029") == 0)))
                    throw std::runtime_error("Invalid teaching review control character");
            }
            return text;
        }

        inline ReviewIssue Issue(const Json& entry, const SectionInput& item, const SectionDraft& draft)
        {
            static const std::map<std::string, std::string> labels{
                {"missing", "漏讲"}, {"inaccurate", "表述有误"}, {"unsupported", "依据不足"}, {"unclear", "解释不清"},
                {"redundant", "重复讲解"}, {"exercise", "自测与解析"}, {"source", "原文疑点"}};
            const auto& type = Text(entry.at("type"), 24);
            const auto& page = entry.at("page");
            const auto& block = entry.at("block");
            if (!labels.contains(type) || !page.is_number_unsigned() || page == 0 || page > 1000000 ||
                !item.pages.contains(page.get<std::size_t>()) || !block.is_number_unsigned() || block > draft.blocks.size() ||
                (block == 0 && type != "missing" && type != "source"))
                throw std::runtime_error("Invalid teaching review reference");

            const auto& quote = Text(entry.at("quote"), 400);
            const auto& lines = item.pages.at(page.get<std::size_t>());
            if (std::none_of(lines.begin(), lines.end(), [&](const auto& line) { return line.find(quote) != std::string::npos; }))
                throw std::runtime_error("Unverified teaching review quote");
            return {labels.at(type), Text(entry.at("problem"), 600), Text(entry.at("suggestion"), 600),
                    quote, page.get<std::size_t>(), block.get<std::size_t>()};
        }

        inline DocumentBlock Replacement(const Json& entry, const ReviewIssue& issue, const SectionDraft& draft)
        {
            if (!issue.block || entry.at("type") == "source") throw std::runtime_error("Advisory only");
            const auto& original = draft.blocks.at(issue.block - 1);
            const auto& change = entry.at("replacement");
            static const std::set<std::string> editable{"paragraph", "definition", "knowledge_box", "exam_box",
                                                        "mistake_box", "example", "exercise", "item", "formula"};
            const bool needs_answer = original.type == "exercise" || original.type == "example";
            if (!editable.contains(original.type) || !change.is_object() || change.size() != (needs_answer ? 2u : 1u) ||
                std::find(original.pages.begin(), original.pages.end(), issue.page) == original.pages.end())
                throw std::runtime_error("Invalid teaching replacement");

            // 块类型、原页和知识点均从初稿继承。题干与答案一起校验、一起替换。
            auto revised = original;
            revised.text = Text(change.at("text"));
            if (needs_answer) revised.answer = Text(change.at("answer"));
            if (revised.text == original.text && revised.answer == original.answer)
                throw std::runtime_error("Unchanged teaching replacement");
            return revised;
        }
    }

    inline SectionReview ParseTeachingReview(const std::string& raw, const SectionInput& item, const SectionDraft& draft)
    {
        const auto data = nlohmann::json::parse(raw);
        const auto& issues = data.at("issues");
        if (!data.at("id").is_number_unsigned() || data.at("id") != item.id || draft.id != item.id ||
            !issues.is_array() || issues.size() > 12 || data.at("passed").get<bool>() != issues.empty())
            throw std::runtime_error("Inconsistent teaching review · 核对本节 id，仅在 issues 为空时设置 passed=true");

        SectionReview review;
        std::set<std::size_t> proposed;
        for (const auto& entry : issues)
        {
            try
            {
                // 先保留有依据的问题。替换不合法时仍可在报告中人工回查。
                review.issues.push_back(teaching_review::Issue(entry, item, draft));
                const auto& issue = review.issues.back();
                if (!entry.contains("replacement") && !entry.contains("duplicate_of")) continue;
                // 同一块收到多份候选时全部撤回，不按返回顺序选用。
                if (!proposed.insert(issue.block).second)
                {
                    review.rejected += 1 + review.replacements.erase(issue.block) + review.duplicates.erase(issue.block);
                    continue;
                }
                if (entry.contains("duplicate_of"))
                {
                    const auto target = lecture::Number(entry.at("duplicate_of"));
                    if (entry.contains("replacement") || entry.at("type") != "redundant" || !issue.block ||
                        target == issue.block || target > draft.blocks.size()) throw std::runtime_error("Invalid duplicate");
                    const auto& part = draft.blocks[issue.block - 1];
                    if (std::find(part.pages.begin(), part.pages.end(), issue.page) == part.pages.end())
                        throw std::runtime_error("Unverified duplicate");
                    // 语义近似但无法本地核实的建议留作回查，不能据此自动删稿。
                    if (lecture::Repeats(part, draft.blocks[target - 1])) review.duplicates.emplace(issue.block, target);
                }
                else
                {
                    auto revised = teaching_review::Replacement(entry, issue, draft);
                    review.replacements.emplace(issue.block, std::move(revised));
                }
            }
            catch (const nlohmann::json::exception&)
            {
                ++review.rejected;
            }
            catch (const std::runtime_error&)
            {
                ++review.rejected;
            }
        }
        return review;
    }

    class TeachingRevisionTask final : public ITask
    {
    public:
        TaskResult run(Context& ctx, const TaskRequest& request) const override
        {
            if (request.stop_token.stop_requested()) return {TaskState::canceled, {}};
            const auto& item = ctx.get<SectionInput>("item");
            auto draft = ctx.get<SectionDraft>("audited");
            if (draft.id != item.id || draft.title != item.title || !draft.review)
                return {TaskState::failed, "Missing or mismatched teaching review"};

            auto& review = *draft.review;
            for (const auto& [number, replacement] : review.replacements)
            {
                if (!draft.revised) draft.revised = draft.blocks;
                auto& block = draft.revised->at(number - 1);
                block.text = replacement.text;
                block.answer = replacement.answer;
                review.applied.push_back(number);
            }
            if (request.stop_token.stop_requested()) return {TaskState::canceled, {}};
            ctx.set("result", std::move(draft));
            return {TaskState::succeeded, {}};
        }
    };
}
