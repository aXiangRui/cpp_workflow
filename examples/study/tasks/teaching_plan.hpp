#pragma once

#include "lecture_data.hpp"

#include <iostream>
#include <iterator>
#include <set>
#include <span>
#include <utility>

namespace workflow::study::lecture
{
    using Omissions = std::map<std::size_t, std::string>;

    struct Overview
    {
        Pages pages;
        std::set<std::size_t> figures;
        std::vector<std::size_t> order;
    };

    class OverviewTask final : public ITask
    {
    public:
        TaskResult run(Context& ctx, const TaskRequest& request) const override
        {
            const auto& slides = ctx.get<std::vector<Slide>>("documents");
            Overview source;
            source.pages = CollectPages(slides);
            for (const auto& slide : slides)
            {
                if (request.stop_token.stop_requested()) return {TaskState::canceled, {}};
                const auto page = slide.slide_no;
                if (!source.pages.contains(page))
                {
                    if (slide.title.empty() && !slide.needs_review) continue;
                    source.pages[page] = {slide.title};
                    if (slide.needs_review) source.figures.insert(page);
                }
                // 纯图只给规划器看标题，不将画面当作文字证据。
                const auto& lines = source.pages.at(page);
                if (Characters(WriteInput({1, "x", {}, {}, {{page, lines}}, "x"})) > 24000)
                    throw std::runtime_error("Lecture request exceeds 24000 characters on slide " + std::to_string(page));
                source.order.push_back(page);
            }
            ctx.set("overview", std::move(source));
            return {TaskState::succeeded, {}};
        }
    };

    using PageRange = std::span<const std::size_t>;

    // 一般课件只规划一次。长课件给各组同一份全章标题采样和上一组结尾，绝不把它们作为本组来源。
    inline std::string SyllabusInput(const Overview& source, PageRange group, const std::vector<SectionInput>& previous)
    {
        nlohmann::ordered_json input{{"figures", Json::array()}};
        if (source.order.size() > group.size())
        {
            for (std::size_t i = 0; i < source.order.size(); i += (source.order.size() + 23) / 24)
                input["overview"].push_back(Preview(source.pages.at(source.order[i]), 90));
            if (!previous.empty()) input["previous_title"] = previous.back().title;
        }
        for (auto page : group)
            if (source.figures.contains(page)) input["figures"].push_back(page);
        for (std::size_t limit = 720; limit >= 22; limit /= 2)
        {
            for (auto page : group)
                input["pages"][std::to_string(page)] = Preview(source.pages.at(page), limit);
            const auto text = input.dump();
            if (Characters(text) <= 24000) return text;
        }
        throw std::runtime_error("Teaching overview exceeds 24000 characters");
    }

    inline void ReadSyllabus(const Json& plan, const Overview& source, PageRange group,
                             std::vector<SectionInput>& sections, Omissions& omissions)
    {
        std::set<std::size_t> unused(group.begin(), group.end());
        auto take = [&](const Json& ref)
        {
            const auto page = Number(ref);
            if (!unused.erase(page)) throw std::runtime_error("Unknown or repeated slide " + std::to_string(page));
            return page;
        };
        if (plan.contains("omissions"))
        {
            const auto& skipped = plan.at("omissions");
            if (!skipped.is_array() || skipped.size() > group.size()) throw std::runtime_error("Invalid omissions");
            for (const auto& entry : skipped)
            {
                const auto page = take(entry.at("page"));
                omissions.emplace(page, Text(entry.at("reason"), 360));
            }
        }

        const auto& entries = plan.at("sections");
        if (!entries.is_array() || entries.size() > group.size()) throw std::runtime_error("Invalid teaching sections");
        std::map<std::size_t, std::size_t> owners;
        for (const auto& entry : entries)
        {
            SectionInput item{};
            item.title = Text(entry.at("title"), 180);
            item.goal = Text(entry.at("goal"), 720);
            for (const auto& ref : Array(entry.at("pages"), group.size(), "pages"))
            {
                const auto page = take(ref);
                if (source.figures.contains(page)) item.figures.push_back(page);
                else item.pages.emplace(page, source.pages.at(page));
            }
            if (item.pages.empty()) throw std::runtime_error("纯图不能独立成节，请提供文字或启用读图。");
            for (const auto& page : item.pages) owners.emplace(page.first, sections.size());
            sections.push_back(std::move(item));
        }

        // 主动取舍必须有理由。意外漏分只恢复来源，不生成知识点或正文引用。
        if (!unused.empty() && owners.empty()) throw std::runtime_error("No usable teaching section");
        for (auto page : unused)
        {
            auto nearest = owners.lower_bound(page);
            if (nearest == owners.end() || (nearest != owners.begin() && page - std::prev(nearest)->first <= nearest->first - page))
                --nearest;
            auto& item = sections.at(nearest->second);
            if (source.figures.contains(page)) item.figures.push_back(page);
            else item.pages.emplace(page, source.pages.at(page));
            std::cout << "第 " << page << " 页未分节，已按相邻第 " << nearest->first << " 页补入，请核对。\n";
        }
    }

    // 编写用完整原文。大节只在真实页边界拆分，不截断表格或增造新主题。
    inline std::vector<SectionInput> PrepareSections(const std::vector<SectionInput>& plan)
    {
        std::vector<std::string> outline;
        for (const auto& item : plan) outline.push_back(item.title);
        const bool compact = Characters(Json(outline).dump()) > 4000;
        std::vector<SectionInput> result;
        for (std::size_t i = 0; i < plan.size(); ++i)
        {
            const auto& item = plan[i];
            const auto begin = result.size();
            const auto first = compact && i > 3 ? i - 3 : 0;
            const auto last = compact ? std::min(i + 4, plan.size()) : plan.size();
            std::vector<std::string> titles(outline.begin() + first, outline.begin() + last);
            SectionInput part{result.size() + 1, item.title, titles, {}, {}, item.goal};
            for (const auto& [page, lines] : item.pages)
            {
                part.pages.emplace(page, lines);
                if (Characters(WriteInput(part)) <= 24000) continue;
                if (part.pages.size() > 1)
                {
                    part.pages.erase(page);
                    result.push_back(std::move(part));
                    part = {result.size() + 1, item.title + "（续，第 " + std::to_string(page) + " 页起）",
                            titles, {}, {{page, lines}}, item.goal};
                }
                if (Characters(WriteInput(part)) > 24000) part.outline.clear();
                if (Characters(WriteInput(part)) > 24000)
                    throw std::runtime_error("Lecture request exceeds 24000 characters on slide " + std::to_string(page));
            }
            result.push_back(std::move(part));
            for (auto page : item.figures)
            {
                auto index = result.size() - 1;
                while (index > begin && result[index].pages.begin()->first > page) --index;
                result[index].figures.push_back(page);
            }
        }
        return result;
    }

    class SyllabusTask final : public ITask
    {
    public:
        SyllabusTask(std::shared_ptr<LectureService> service, bool review) : service_(std::move(service)), review_(review) {}

        TaskResult run(Context& ctx, const TaskRequest& request) const override
        {
            const auto& source = ctx.get<Overview>("overview");
            constexpr std::size_t group_size = 180;
            const auto groups = (source.order.size() + group_size - 1) / group_size;
            service_->prepare(source.order.size(), groups, 0, review_);
            std::vector<SectionInput> plan, sections;
            Omissions omissions;
            for (std::size_t i = 0; i < groups; ++i)
            {
                if (request.stop_token.stop_requested()) return {TaskState::canceled, {}};
                const auto rest = PageRange(source.order).subspan(i * group_size);
                const auto group = rest.first(std::min(group_size, rest.size()));
                std::cout << "规划第 " << i + 1 << '/' << groups << " 组教学大纲（第 " << group.front() << "–"
                          << group.back() << " 页）…\n" << std::flush;
                const auto response = service_->generate("teach-plan", SyllabusInput(source, group, plan));
                try
                {
                    ReadSyllabus(Json::parse(response), source, group, plan, omissions);
                    sections = PrepareSections(plan);
                    if (i + 1 == groups && sections.empty()) throw std::runtime_error("教学大纲未保留任何可讲解内容。");
                }
                catch (const Json::exception&)
                {
                    throw std::runtime_error("教学大纲的标题、目标、页码或取舍理由格式错误。");
                }
                if (request.stop_token.stop_requested()) return {TaskState::canceled, {}};
                service_->accept();
            }
            std::cout << "规划完成，共 " << sections.size() << " 节，另记 " << omissions.size() << " 页取舍理由。\n" << std::flush;
            ctx.set("omissions", std::move(omissions));
            ctx.set("sections", std::move(sections));
            return {TaskState::succeeded, {}};
        }

    private:
        std::shared_ptr<LectureService> service_;
        bool review_;
    };
}
