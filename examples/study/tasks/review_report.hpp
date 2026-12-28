#pragma once

#include "lecture.hpp"

#include <algorithm>
#include <sstream>
#include <stdexcept>

namespace workflow::study
{
    class ReviewReport
    {
    public:
        explicit ReviewReport(bool teaching = false) : teaching_(teaching) {}

        void Omit(std::size_t page, const std::string& reason)
        {
            omissions_ << "课件第 " << page << " 页：" << Line(reason) << '\n';
        }

        void Add(const SectionInput& item, const SectionDraft& draft, const std::vector<std::size_t>& missing_pages,
                 const std::vector<std::size_t>& missing_points,
                 const std::map<std::size_t, std::size_t>& merged, const std::map<std::size_t, std::size_t>& references)
        {
            if (!draft.review) throw std::runtime_error("Missing section review");
            const auto& review = *draft.review;
            const bool incomplete = !review.incomplete_reason.empty() || review.rejected != 0;
            const bool flagged = !review.issues.empty() || !missing_pages.empty() || !missing_points.empty();
            ++total_;
            if (incomplete) ++incomplete_;
            else if (flagged) ++flagged_;

            auto& out = incomplete || flagged ? details_ : passed_;
            out << "第 " << draft.id << " 节  " << Line(draft.title) << '\n';
            if (!review.incomplete_reason.empty()) out << "  未完成审核：" << review.incomplete_reason << '\n';
            if (review.rejected)
                out << "  审核不完整：有 " << review.rejected << " 项反馈或替换未通过校验，未采用。\n";
            for (auto page : missing_pages) out << "  本地检查：正文未引用课件第 " << page << " 页。\n";
            for (auto point : missing_points)
                out << "  本地检查：第 " << point << " 个知识点缺少讲解编号（" << Line(item.points.at(point - 1)) << "）。\n";
            for (const auto& issue : review.issues)
            {
                out << "  【" << issue.category << "】课件第 " << issue.page << " 页";
                if (issue.block)
                {
                    const auto& block = draft.blocks.at(issue.block - 1);
                    const auto& excerpt = block.type == "table" ? block.rows.front().front() : block.text;
                    out << " · 本节第 " << issue.block << " 个内容块\n  初稿：" << Excerpt(excerpt);
                    if (!block.answer.empty()) out << "\n  初稿答案：" << Excerpt(block.answer);
                }
                out << "\n  原文：" << Line(issue.quote) << "\n  问题：" << Line(issue.problem)
                    << "\n  建议：" << Line(issue.suggestion) << '\n';
                if (teaching_ && !merged.contains(issue.block) &&
                    std::find(review.applied.begin(), review.applied.end(), issue.block) == review.applied.end())
                    out << "  仅供回查，未采用自动修订。\n";
            }
            for (auto [from, to] : merged)
                out << "  合并重复内容：初稿第 " << from << " 块并入第 " << to << " 块，保留原页引用。\n";
            for (auto [from, section] : references)
                out << "  初稿第 " << from << " 块与前文相同，改为回看第 " << section << " 节。\n";
            for (auto number : review.applied)
            {
                const auto& original = draft.blocks.at(number - 1);
                const auto& revised = draft.revised.value().at(number - 1);
                out << "  已修订：本节第 " << number << " 个内容块\n  原稿：" << Line(original.text)
                    << "\n  修订后：" << Line(revised.text) << '\n';
                if (!original.answer.empty())
                    out << "  原稿答案：" << Line(original.answer) << "\n  修订后答案：" << Line(revised.answer) << '\n';
                ++applied_;
            }
            if (incomplete || flagged) out << '\n';
        }

        std::string Finish() const
        {
            const auto passed = total_ - flagged_ - incomplete_;
            std::ostringstream out;
            out << "Renéctor  |  讲义审核报告\n\n共 " << total_ << " 节，建议核对 " << flagged_
                << " 节，未完成审核 " << incomplete_ << " 节，未发现问题 " << passed << " 节。\n"
                << "审核针对本节可用文字、表格、初稿和自测解析，未独立核验原图。";
            if (teaching_)
                out << "已修订 " << applied_ << " 个内容块，请对照原稿核查。原文疑点仅提示，不自动改写。\n";
            else
                out << "建议仅供回查，讲义正文保持原稿。\n";
            out << "页码指原课件页。内容块按初稿顺序编号，含表格和自测题。\n\n";
            if (!omissions_.view().empty()) out << "全章取舍\n────────────\n" << omissions_.str() << '\n';
            if (flagged_ || incomplete_) out << "建议优先回查\n────────────\n" << details_.str();
            if (passed) out << "未发现问题\n────────────\n" << passed_.str();
            return out.str();
        }

    private:
        static std::string Excerpt(const std::string& text)
        {
            if (text.size() <= 240) return Line(text);
            std::size_t end = 240;
            while ((static_cast<unsigned char>(text[end]) & 0xc0) == 0x80) --end;
            return Line(text.substr(0, end)) + "…";
        }

        static std::string Line(std::string text)
        {
            std::replace_if(text.begin(), text.end(), [](unsigned char c) { return c < 32 || c == 127; }, ' ');
            return text;
        }

        bool teaching_;
        std::size_t total_ = 0, flagged_ = 0, incomplete_ = 0, applied_ = 0;
        std::ostringstream details_, passed_, omissions_;
    };
}
