#pragma once

#include "lecture_data.hpp"
#include "../services.hpp"

#include <iostream>
#include <regex>
#include <set>
#include <span>

namespace workflow::study::lecture
{
    inline std::string ChapterKey(const Slide& slide)
    {
        // 常见的章节封面将章号与章名放在两个普通文本框里。
        const auto& heading = slide.title.empty() && !slide.blocks.empty() ? slide.blocks.front().text : slide.title;
        static const std::regex chapter(R"(^第\s*((?:[0-9]|零|〇|一|二|三|四|五|六|七|八|九|十|百)+)\s*章)");
        const auto prefix = heading.substr(0, 64);
        std::smatch match;
        if (std::regex_search(prefix, match, chapter)) return match[1].str();
        return {};
    }

    inline std::vector<Pages> PlanBatches(const std::vector<Slide>& slides)
    {
        auto pages = CollectPages(slides);
        std::vector<Pages> batches;
        std::string chapter;
        bool start = true;
        std::size_t length = 0;
        for (const auto& slide : slides)
        {
            const auto key = ChapterKey(slide);
            if (!key.empty() && key != chapter)
            {
                chapter = key;
                start = true;
            }
            auto page = pages.extract(slide.slide_no);
            if (!page) continue;
            // 提前拦截单页都无法提交的课件。其余各批为简纲和知识点留出空间。
            const auto size = Characters(Json(page.mapped()).dump());
            if (size > 16000 && Characters(WriteInput({1, "x", {"x"}, {"x"}, {{slide.slide_no, page.mapped()}}})) > 24000)
                throw std::runtime_error("Lecture request exceeds 24000 characters on slide " + std::to_string(slide.slide_no));
            if (start || batches.back().size() == 48 || length + size > 16000)
            {
                batches.emplace_back();
                length = 0;
            }
            start = false;
            length += size;
            batches.back().insert(std::move(page));
        }
        return batches;
    }

    inline std::string PlanInput(const Pages& pages, bool quick, std::span<const SectionInput> initial = {},
                          const std::string& previous_title = {}, const std::string& next_title = {})
    {
        nlohmann::ordered_json input;
        for (const auto& item : initial)
        {
            std::vector<std::size_t> refs;
            for (const auto& page : item.pages) refs.push_back(page.first);
            input["sections"].push_back({{"title", item.title}, {"points", item.points}, {"pages", refs}});
        }
        // 分批可能从同一主题中间切开。邻节只提供标题，不把其他批的页码交给模型重排。
        if (!previous_title.empty()) input["previous_title"] = previous_title;
        if (!next_title.empty()) input["next_title"] = next_title;
        // 按数值顺序插入，避免把第 100 页排在第 2 页前面。转义后过长只缩短摘录。
        for (std::size_t limit = 360; limit > 0; limit /= 2)
        {
            auto summary = nlohmann::ordered_json::object();
            for (const auto& [number, lines] : pages) summary[std::to_string(number)] = Preview(lines, limit);
            if (!initial.empty()) input["pages"] = std::move(summary);
            auto text = initial.empty() ? summary.dump() : input.dump();
            if (!quick || Characters(text) <= 24000) return text;
            if (!initial.empty() && limit < 100) return {}; // 摘录再短就没有足够的复核依据。
        }
        throw std::runtime_error("Lecture plan exceeds 24000 characters");
    }

    inline void AppendPlan(Pages& pages, const Json& plan, std::vector<SectionInput>& sections,
                    bool interactive = false)
    {
        const auto begin = sections.size();
        std::vector<std::string> outline;
        for (const auto& entry : Array(plan.at("sections"), 48, "sections"))
        {
            SectionInput item{};
            item.id = sections.size() + 1;
            const auto field = "sections[" + std::to_string(sections.size() - begin) + "].";
            item.title = Text(entry.at("title"), 120);
            outline.push_back(item.title);
            // 交互版按整批字符数预分组。保留模型给出的完整归类，仍逐页查重并核验编写输入长度。
            const auto& points = Array(entry.at("points"), interactive ? 48 : 24, field + "points");
            for (const auto& point : points) item.points.push_back(Text(point, 240));
            const auto& refs = Array(entry.at("pages"), interactive ? 48 : 12, field + "pages");
            if (interactive && (refs.size() > 12 || points.size() > 24))
                std::cout << "本批第 " << sections.size() - begin + 1 << " 节包含 " << refs.size() << " 页、"
                          << points.size() << " 个知识点，超过建议长度，将核验完整内容。\n" << std::flush;
            // 一页只交给一节。用原页码取材，允许把不连续页编到同一个专题。
            for (const auto& page : refs)
            {
                const auto number = Number(page);
                auto node = pages.extract(number);
                if (node.empty()) throw std::runtime_error("Unknown or repeated slide " + std::to_string(number));
                item.pages.insert(std::move(node));
            }
            sections.push_back(std::move(item));
        }
        if (!pages.empty()) throw std::runtime_error("Plan omitted slide " + std::to_string(pages.begin()->first));
        for (auto i = begin; i < sections.size(); ++i) sections[i].outline = outline;
    }

    inline std::vector<SectionInput> Plan(const std::vector<Slide>& slides, const fs::path& directory,
                                   const std::shared_ptr<LectureService>& service, bool refine_plan, bool review)
    {
        std::vector<SectionInput> sections;
        if (!service)
        {
            auto pages = CollectPages(slides);
            if (pages.size() > 48 * 12) throw std::runtime_error("Too many slides for 48 sections. Split the deck");
            AppendPlan(pages, Json::parse(GenerateHint({{}, PlanInput(pages, false)}, directory, "plan")), sections);
            return sections;
        }
        auto batches = PlanBatches(slides);
        std::size_t count = 0;
        for (const auto& pages : batches) count += pages.size();
        if (service->prepare) service->prepare(count, batches.size(), refine_plan ? batches.size() : 0, review);
        for (std::size_t i = 0; i < batches.size(); ++i)
        {
            auto& pages = batches[i];
            const auto label = "规划第 " + std::to_string(i + 1) + '/' + std::to_string(batches.size()) +
                               " 批（课件第 " + std::to_string(pages.begin()->first) + "–" +
                               std::to_string(pages.rbegin()->first) + " 页）";
            std::cout << label << "…\n" << std::flush;
            try
            {
                service->Checked("plan", PlanInput(pages, true), [&](const std::string& response)
                {
                    auto remaining = pages;
                    std::vector<SectionInput> candidate;
                    AppendPlan(remaining, Json::parse(response), candidate, true);
                    for (auto& item : candidate)
                    {
                        item.id += sections.size();
                        if (Characters(WriteInput(item)) > 24000)
                            throw std::runtime_error("Lecture request exceeds 24000 characters for section " + std::to_string(item.id));
                    }
                    for (auto& item : candidate) sections.push_back(std::move(item));
                }, "返回的标题、知识点或页码格式错误");
                service->accept();
            }
            catch (const Json::exception&)
            {
                throw std::runtime_error(label + "返回的标题、知识点或页码格式错误");
            }
            catch (const std::runtime_error& e)
            {
                throw std::runtime_error(label + e.what());
            }
        }
        std::cout << "规划完成，共 " << sections.size() << " 节。\n" << std::flush;
        return sections;
    }

    // 只解析候选方案。模型返回的文字不写入错误日志，校验失败不影响原规划。
    inline std::vector<SectionInput> ParseRefinement(const std::string& raw, Pages& pages, std::size_t offset,
                                              bool interactive)
    {
        const auto answer = Json::parse(raw);
        if (answer == Json{{"keep", true}}) return {};
        if (answer.contains("keep")) throw std::runtime_error("Conflicting plan decision");

        std::vector<SectionInput> revised;
        AppendPlan(pages, answer, revised, interactive);
        std::set<std::string> titles;
        for (auto& item : revised)
        {
            item.id += offset;
            if (!titles.insert(item.title).second) throw std::runtime_error("Duplicate section title");
            if (Characters(WriteInput(item)) > 24000) throw std::runtime_error("Revised section too long");
        }
        return revised;
    }

    // 每批只允许重排本批页码。只在全部校验通过后提交本批断点。
    inline std::vector<SectionInput> RefinePlan(std::span<const SectionInput> remaining, const fs::path& directory,
                                         const std::shared_ptr<LectureService>& service)
    {
        std::vector<SectionInput> result;
        std::size_t batch_id = 0;
        while (!remaining.empty())
        {
            // AppendPlan 为每节保存同一份批内目录，目录长度即本批小节数。
            const auto count = remaining.front().outline.size();
            if (!count || count > remaining.size()) throw std::runtime_error("Invalid plan batch");
            const auto batch = remaining.first(count);
            remaining = remaining.subspan(count);
            Pages pages;
            for (const auto& item : batch) pages.insert(item.pages.begin(), item.pages.end());
            const auto input = PlanInput(pages, true, batch, result.empty() ? "" : result.back().title,
                                        remaining.empty() ? "" : remaining.front().title);
            std::cout << "规划复核第 " << ++batch_id << " 批（" << count << " 节）…\n" << std::flush;
            std::vector<SectionInput> revised;
            if (input.empty())
            {
                std::cout << "复核输入过长，保留本批原规划。\n";
            }
            else if (service && service->budget)
            {
                try
                {
                    service->Checked("refine-plan", input, [&](const std::string& raw)
                    {
                        auto remaining_pages = pages;
                        revised = ParseRefinement(raw, remaining_pages, result.size(), true);
                    }, "规划复核方案格式错误，请返回完整分节方案或仅返回 keep 为 true 的对象");
                    service->accept();
                }
                catch (const ResponseFault& fault)
                {
                    std::cout << "复核方案未通过校验，保留本批原规划。" << fault.what() << '\n';
                }
            }
            else
            {
                const auto raw = service ? service->generate("refine-plan", input, {})
                                         : GenerateHint({{}, input}, directory, "refine-plan");
                bool valid = true;
                try
                {
                    revised = ParseRefinement(raw, pages, result.size(), static_cast<bool>(service));
                }
                catch (const Json::exception&)
                {
                    valid = false;
                    std::cout << "复核方案的 JSON 格式错误，保留本批原规划。\n";
                }
                catch (const std::runtime_error& e)
                {
                    valid = false;
                    std::cout << "复核方案未通过校验，保留本批原规划。" << e.what() << '\n';
                }
                if (valid && service) service->accept();
            }
            if (revised.empty())
            {
                for (const auto& item : batch)
                {
                    result.push_back(item);
                    result.back().id = result.size();
                }
            }
            else
            {
                for (auto& item : revised) result.push_back(std::move(item));
            }
        }
        std::cout << "复核结束，准备编写 " << result.size() << " 节。\n" << std::flush;
        return result;
    }
}
