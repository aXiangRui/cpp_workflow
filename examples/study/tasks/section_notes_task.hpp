#pragma once

#include "llm_task.hpp"
#include "review_notes_task.hpp"
#include "tasks/iteration_task.hpp"

#include <algorithm>
#include <memory>
#include <regex>

namespace workflow::study
{
    // 分节只借用本次 run 内的原页，子图产出的正文和模型结果独立持有。
    class SectionNotesTask final : public ITask
    {
        struct Section
        {
            std::string title;
            std::span<const Slide> pages;
        };

        struct Draft
        {
            std::string records;
            std::string topics;
        };

        class WriteSection final : public ITask
        {
        public:
            explicit WriteSection(LLMTask::Generate generate) : generate_(std::move(generate)) {}

            TaskResult run(Context& ctx, const TaskRequest& request) const override
            {
                const auto& section = ctx.get<Section>("item");
                Knowledge note{section.title, "S\t" + section.title + "\n"};
                const auto status = ReviewNotesTask::AppendSlides(note, section.pages, request);
                if (status.state != TaskState::succeeded) return status;

                // 图示或标题单独成节时仍保留原页，跳过没有正文的模型请求。
                std::string topics;
                if (generate_ && (note.text.find("\nP\t") != std::string::npos ||
                                  note.text.find("\nR\t") != std::string::npos))
                {
                    if (request.stop_token.stop_requested()) return {TaskState::canceled, {}};
                    topics = generate_(note);
                    if (topics.empty()) return {TaskState::failed, "Missing section analysis"};
                }
                ctx.set("result", Draft{std::move(note.text), std::move(topics)});
                return {TaskState::succeeded, {}};
            }

        private:
            LLMTask::Generate generate_;
        };

    public:
        explicit SectionNotesTask(LLMTask::Generate generate = {}, std::size_t max_pages = 12)
            : max_pages_(max_pages), iterate_(MakeBody(std::move(generate)), "sections", "drafts")
        {
            if (max_pages_ == 0) throw std::invalid_argument("Section page limit must be positive");
        }

        TaskResult run(Context& ctx, const TaskRequest& request) const override
        {
            if (request.stop_token.stop_requested()) return {TaskState::canceled, {}};
            const auto& slides = ctx.get<std::vector<Slide>>("documents");
            const auto filename = ctx.get<std::filesystem::path>("input_path").filename().u8string();
            Context local;
            local.set("sections", SplitSections(slides));
            if (local.get<std::vector<Section>>("sections").empty())
                return {TaskState::failed, "No sections to process"};
            const auto status = iterate_.run(local, request);
            if (status.state != TaskState::succeeded) return status;

            const auto& drafts = local.get<std::vector<Draft>>("drafts");
            Knowledge note{std::string(filename.begin(), filename.end()), "# 分节复习提纲\n"};
            std::string hints = "[";
            bool analyzed = false;
            for (std::size_t i = 0; i < drafts.size(); ++i)
            {
                if (request.stop_token.stop_requested()) return {TaskState::canceled, {}};
                note.text += drafts[i].records;
                if (note.text.size() > 2 * 1024 * 1024) return {TaskState::failed, "Outline exceeds 2 MiB"};
                // 适配器返回已校验的 JSON 数组。保留空节的位置，使提示始终对应原节。
                if (i) hints += ',';
                hints += drafts[i].topics.empty() ? "[]" : drafts[i].topics;
                analyzed = analyzed || !drafts[i].topics.empty();
            }
            hints += ']';
            ctx.set("knowledge", std::move(note));
            ctx.set("hint", analyzed ? std::move(hints) : std::string{});
            return {TaskState::succeeded, {}};
        }

    private:
        static WorkflowGraph MakeBody(LLMTask::Generate generate)
        {
            WorkflowGraph body("write-section");
            const auto added = body.AddNode(Node("write", std::make_unique<WriteSection>(std::move(generate))));
            if (!added.ok()) throw std::logic_error(added.message);
            return body;
        }

        static std::string HeadingKey(const std::string& title)
        {
            // 识别 1.2、1.2.3、第一章、第三节等前缀。同号标题的续页不另起一节。
            static const std::regex heading(R"(^\s*([0-9]+(?:\.\s*[0-9]+)+|第(?:[0-9]|一|二|三|四|五|六|七|八|九|十|百|零)+(?:章|节)))");
            const auto prefix = title.substr(0, 80);
            std::smatch match;
            if (!std::regex_search(prefix, match, heading)) return {};
            std::string key = match[1];
            std::erase(key, ' ');
            return key;
        }

        void AppendBatches(std::vector<Section>& sections, std::span<const Slide> pages, std::string title) const
        {
            // 长节尽量均分，避免 13 页被切成 12 + 1。在允许范围内优先从新标题开始。
            while (!pages.empty())
            {
                const auto batches = 1 + (pages.size() - 1) / max_pages_;
                std::size_t count = pages.size();
                if (batches > 1)
                {
                    const auto ideal = 1 + (pages.size() - 1) / batches;
                    const auto first = std::max(pages.size() - (batches - 1) * max_pages_, ideal - ideal / 3);
                    const auto last = std::min(max_pages_, ideal + ideal / 3);
                    count = ideal;
                    std::size_t best = pages.size();
                    for (std::size_t i = first; i <= last; ++i)
                    {
                        if (pages[i].title.empty() || pages[i].title == pages[i - 1].title) continue;
                        const auto distance = i > ideal ? i - ideal : ideal - i;
                        if (distance < best)
                        {
                            count = i;
                            best = distance;
                        }
                    }
                }
                const auto batch = pages.first(count);
                if (title.empty()) title = "课件第 " + std::to_string(batch.front().slide_no) + " 页起";
                if (std::any_of(batch.begin(), batch.end(), [](const Slide& page) {
                        return !page.title.empty() || !page.blocks.empty() || page.needs_review;
                    }))
                {
                    sections.push_back({std::move(title), batch});
                }
                pages = pages.subspan(count);
                if (!pages.empty()) title = pages.front().title;
            }
        }

        std::vector<Section> SplitSections(std::span<const Slide> slides) const
        {
            std::vector<Section> sections;
            std::size_t begin = 0;
            std::string key, title;
            bool has_body = false;
            for (std::size_t i = 0; i < slides.size(); ++i)
            {
                const auto& slide = slides[i];
                const auto next = HeadingKey(slide.title);
                if (!next.empty() && next != key)
                {
                    if (has_body)
                    {
                        AppendBatches(sections, slides.subspan(begin, i - begin), title);
                        begin = i;
                        has_body = false;
                    }
                    key = next;
                    title = slide.title;
                }
                if (title.empty()) title = slide.title;
                has_body = has_body || !slide.blocks.empty() || slide.needs_review;
            }
            AppendBatches(sections, slides.subspan(begin), title);
            return sections;
        }

        std::size_t max_pages_;
        IterationTask<Section, Draft> iterate_;
    };
}
