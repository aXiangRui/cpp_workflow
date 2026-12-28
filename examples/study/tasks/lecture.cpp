#include "lecture.hpp"
#include "classic_plan.hpp"
#include "teaching_plan.hpp"
#include "teaching_edit.hpp"
#include "teaching_review.hpp"
#include "../services.hpp"
#include "review_notes_task.hpp"
#include "review_report.hpp"
#include "section_review_task.hpp"
#include "tasks/iteration_task.hpp"

#include <nlohmann/json.hpp>
#include <algorithm>
#include <chrono>
#include <iostream>
#include <memory>
#include <random>
#include <set>
#include <thread>

namespace workflow::study
{
    void LectureService::Checked(const std::string& mode, const std::string& request,
                                 const std::function<void(const std::string&)>& validate,
                                 const std::string& invalid_json)
    {
        std::string feedback;
        for (unsigned attempt = 0; ; ++attempt)
        {
            try
            {
                // 只有适配层明确分类的异常才允许重试。校验器在临时对象上运行，不含断点写入。
                const auto raw = generate(mode, request, feedback);
                try { validate(raw); }
                catch (const nlohmann::json::exception&) { throw ResponseFault(invalid_json); }
                catch (const std::runtime_error& e) { throw ResponseFault(e.what()); }
                if (attempt) std::cout << "第 " << attempt << " 次恢复后校验通过。\n" << std::flush;
                return;
            }
            catch (const ResponseFault& fault)
            {
                if (!budget) throw;
                if (attempt >= 2 || retries >= budget || fault.retry_after > 60)
                {
                    const auto reason = fault.retry_after > 60 ? "服务要求等待超过 60 秒，请稍后重试" :
                                        retries >= budget ? "本次自动恢复额度已用完" : "本步已重试 2 次";
                    throw ResponseFault(std::string(reason) + " · " + fault.what(), fault.retry_after);
                }
                ++retries;
                const bool correct = fault.retry_after < 0;
                unsigned delay = 0;
                if (correct)
                {
                    ++corrections;
                    feedback = fault.what();
                }
                else
                {
                    // 网络重试保留上一次的校验反馈，两种失败共用同一个上限。
                    delay = std::max(1u << attempt, static_cast<unsigned>(fault.retry_after));
                }
                std::cout << "第 " << attempt + 1 << "/2 次" << (correct ? "模型纠错" : "网络重试")
                          << " · " << fault.what() << " · 已用 " << retries << '/' << budget;
                if (delay) std::cout << " · 等待 " << delay << " 秒";
                std::cout << '\n' << std::flush;
                if (delay) std::this_thread::sleep_for(std::chrono::seconds(delay) +
                    std::chrono::milliseconds(std::random_device{}() % 401));
            }
        }
    }

    namespace
    {
        using namespace lecture;

        void CheckBuild(const BuildResult& result)
        {
            if (!result.ok()) throw std::runtime_error(result.message);
        }

        struct CoverageGaps
        {
            std::vector<std::size_t> pages, points;
        };

        // 编号只能证明模型声明了对应关系。无法确认的项目单独带入讲义，不补造引用。
        CoverageGaps CheckCoverage(const SectionInput& item, const SectionDraft& draft, bool interactive)
        {
            if (draft.id != item.id || draft.title != item.title) throw std::runtime_error("Mismatched section");
            std::set<std::size_t> pages, points;
            bool exercise = false;
            bool explanation = false;
            for (const auto& block : draft.blocks)
            {
                if (block.type == "exercise") exercise = true;
                for (auto page : block.pages)
                {
                    if (!item.pages.contains(page)) throw std::runtime_error("Unassigned slide " + std::to_string(page));
                    if (block.type != "exercise") pages.insert(page);
                }
                const bool explains = interactive ? IsExplanation(block.type) : block.type == "paragraph";
                if (explains) explanation = true;
                for (auto point : block.points)
                {
                    if (point == 0 || point > item.points.size()) throw std::runtime_error("Invalid knowledge point");
                    if (explains) points.insert(point);
                }
            }
            CoverageGaps missing;
            for (const auto& [number, lines] : item.pages)
            {
                if (pages.contains(number)) continue;
                if (!interactive) throw std::runtime_error("Draft omitted slide " + std::to_string(number));
                missing.pages.push_back(number);
            }
            for (std::size_t i = 1; i <= item.points.size(); ++i)
            {
                if (points.contains(i)) continue;
                if (!interactive) throw std::runtime_error("Missing explanation for point " + std::to_string(i));
                missing.points.push_back(i);
            }
            if (!explanation) throw std::runtime_error("本节没有可用的正文讲解，请补充 paragraph 类型的讲解。");
            if (!exercise && item.goal.empty()) throw std::runtime_error("Missing self-test and answer");
            return missing;
        }

        SectionDraft ParseDraft(const SectionInput& item, const std::string& response, bool service)
        {
            const bool teaching = !item.goal.empty();
            const auto data = Json::parse(response);
            SectionDraft draft{Number(data.at("id")), item.title, {}};
            if (draft.id != item.id) throw std::runtime_error("小节编号不符，实际为 " + std::to_string(draft.id) +
                                                             "，需要小节 id=" + std::to_string(item.id));
            for (const auto& entry : Array(data.at("blocks"), 80, "blocks"))
            {
                DocumentBlock block;
                const auto field = "blocks[" + std::to_string(draft.blocks.size()) + "].";
                block.type = Text(entry.at("type"), 32);
                if (block.type == "table")
                {
                    for (const auto& row : Array(entry.at("rows"), 30, field + "rows"))
                    {
                        std::vector<std::string> cells;
                        const auto row_name = field + "rows[" + std::to_string(block.rows.size()) + "]";
                        for (const auto& cell : Array(row, 6, row_name)) cells.push_back(Text(cell, 360));
                        if (cells.size() < 2 || (!block.rows.empty() && cells.size() != block.rows.front().size()))
                            throw std::runtime_error("Invalid table width · " + row_name + " 必须与表头等宽，每行 2–6 列");
                        block.rows.push_back(std::move(cells));
                    }
                    if (block.rows.size() < 2) throw std::runtime_error("Missing table body");
                }
                else
                {
                    static const std::set<std::string> types{"paragraph", "definition", "knowledge_box", "exam_box",
                                                             "mistake_box", "example", "exercise", "item", "formula"};
                    if (!types.contains(block.type) && !(teaching && (block.type == "supplement" || block.type == "caveat")))
                        throw std::runtime_error("Unsupported document block · " + field + "type 不在允许范围");
                    if (!entry.contains("text") || !entry.at("text").is_string())
                        throw std::runtime_error("Invalid lecture draft JSON · " + field + "text 必须为字符串");
                    block.text = Text(entry.at("text"));
                    if (block.type == "exercise" || (teaching && block.type == "example"))
                    {
                        if (!entry.contains("answer") || !entry.at("answer").is_string() ||
                            entry.at("answer").get_ref<const std::string&>().find_first_not_of(" \t\r\n") == std::string::npos)
                            throw std::runtime_error("Invalid lecture draft JSON · " + field + "answer 缺失或为空，请填写解答和关键步骤");
                        block.answer = Text(entry.at("answer"));
                    }
                }
                const auto limit = teaching ? item.pages.size() : (service ? 48u : 12u);
                for (const auto& page : Array(entry.at("pages"), limit, field + "pages"))
                {
                    const auto number = Number(page);
                    if (service && !item.pages.contains(number))
                        throw std::runtime_error("Unassigned slide " + std::to_string(number) + " · " + field + "pages 引用超出本节范围");
                    if (teaching && std::find(block.pages.begin(), block.pages.end(), number) != block.pages.end())
                        throw std::runtime_error("Repeated slide in block " + std::to_string(number));
                    block.pages.push_back(number);
                }
                if (!teaching && (service ? IsExplanation(block.type) && entry.contains("points") : block.type == "paragraph"))
                {
                    for (const auto& point : Array(entry.at("points"), service ? 48 : 24, field + "points"))
                        block.points.push_back(Number(point));
                }
                draft.blocks.push_back(std::move(block));
            }
            const auto missing = CheckCoverage(item, draft, service);
            for (auto number : missing.pages)
                std::cout << "第 " << item.id << " 节正文未引用课件第 " << number
                          << (teaching ? " 页，将列入回查索引。\n" : " 页，排版时将单列原页内容。\n");
            for (auto id : missing.points)
                std::cout << "第 " << item.id << " 节第 " << id << " 点未找到对应讲解编号，已列入待核对清单。\n";
            return draft;
        }

        SectionDraft Write(const SectionInput& item, const fs::path& directory,
                           const std::shared_ptr<LectureService>& service, std::vector<std::string>& covered)
        {
            if (item.id == 1) covered.clear();
            const auto text = WriteInput(item, covered);
            if (!service) return ParseDraft(item, GenerateHint({{}, text}, directory, "write"), false);
            std::cout << "编写第 " << item.id << " 节（课件第 " << item.pages.begin()->first << "–"
                      << item.pages.rbegin()->first << " 页范围内，共 " << item.pages.size() << " 页）…\n" << std::flush;
            SectionDraft draft{};
            service->Checked(item.goal.empty() ? "write" : "teach-write", text, [&](const std::string& raw)
            {
                draft = ParseDraft(item, raw, true);
            }, "Invalid lecture draft JSON · 检查 id、blocks、正文和答案字段");
            service->accept();
            if (!item.goal.empty())
            {
                // 顺序迭代中只带上已校验初稿的短摘录。断点恢复同样重建，审核改稿不改变后文缓存键。
                std::vector<std::string> topics{item.title};
                for (const auto& block : draft.blocks)
                {
                    if (block.type == "definition" || block.type == "knowledge_box" ||
                        (topics.size() == 1 && block.type == "paragraph"))
                        topics.push_back(block.text.substr(0, block.text.find("。")));
                    if (block.type == "table") topics.push_back(Preview(block.rows.front(), 80));
                    if (topics.size() >= 4) break;
                }
                covered.push_back(Preview(topics, 210));
                if (covered.size() > 12) covered.erase(covered.begin());
            }
            return draft;
        }

        std::string ReviewInput(const SectionInput& item, const SectionDraft& draft)
        {
            nlohmann::ordered_json input{{"id", item.id}, {"title", item.title}};
            if (item.goal.empty()) input["points"] = item.points;
            else input["goal"] = item.goal;
            for (const auto& [page, lines] : item.pages) input["pages"][std::to_string(page)] = lines;
            std::size_t index = 0;
            for (const auto& block : draft.blocks)
            {
                nlohmann::ordered_json data{{"block", ++index}, {"type", block.type}, {"pages", block.pages}};
                if (!block.text.empty()) data["text"] = block.text;
                if (!block.points.empty()) data["points"] = block.points;
                if (!block.rows.empty()) data["rows"] = block.rows;
                if (!block.answer.empty()) data["answer"] = block.answer;
                input["blocks"].push_back(std::move(data));
            }
            if (item.target)
            {
                input["target"] = item.target;
                if (Characters(input.dump()) > 24000) input.erase("target");
            }
            return input.dump();
        }

        SectionReview ParseReview(const std::string& raw, const SectionInput& item, const SectionDraft& draft)
        {
            static const std::map<std::string, std::string> labels{
                {"missing", "漏讲"}, {"inaccurate", "表述有误"}, {"unsupported", "依据不足"},
                {"unclear", "解释不清"}, {"redundant", "重复讲解"}, {"exercise", "自测与解析"}};
            const auto data = Json::parse(raw);
            const auto& issues = data.at("issues");
            if (Number(data.at("id")) != item.id || !issues.is_array() || issues.size() > 12 ||
                data.at("passed").get<bool>() != issues.empty())
                throw std::runtime_error("Inconsistent section review · 核对本节 id，仅在 issues 为空时设置 passed=true");

            SectionReview review;
            for (const auto& entry : issues)
            {
                const auto type = Text(entry.at("type"), 24);
                const auto page = Number(entry.at("page"));
                const auto& block = entry.at("block");
                if (!labels.contains(type) || !item.pages.contains(page) || !block.is_number_unsigned() ||
                    block > draft.blocks.size() || (block == 0 && type != "missing"))
                    throw std::runtime_error("Invalid review reference");

                // 只接受本节真实原文中的连续引句。引用可定位并不保证模型判断正确。
                const auto quote = Text(entry.at("quote"), 400);
                const auto& lines = item.pages.at(page);
                if (std::none_of(lines.begin(), lines.end(), [&](const auto& line) { return line.find(quote) != std::string::npos; }))
                    throw std::runtime_error("Unverified review quote");
                review.issues.push_back({labels.at(type), Text(entry.at("problem"), 600), Text(entry.at("suggestion"), 600),
                                         quote, page, block.get<std::size_t>()});
            }
            return review;
        }

        SectionReview Review(const SectionInput& item, const SectionDraft& draft, const fs::path& directory,
                             const std::shared_ptr<LectureService>& service)
        {
            const auto input = ReviewInput(item, draft);
            std::cout << "审核第 " << item.id << " 节…\n" << std::flush;
            if (Characters(input) > 24000)
            {
                if (service) ++service->incomplete;
                std::cout << "材料与初稿超过 24000 字符，未发送该节审核请求。\n";
                return {{}, "原文与初稿合计超过 24000 字符，未发送审核请求"};
            }

            const bool teaching = !item.goal.empty();
            SectionReview review;
            auto validate = [&](const std::string& raw)
            {
                review = teaching ? ParseTeachingReview(raw, item, draft) : ParseReview(raw, item, draft);
            };
            if (service && service->budget)
            {
                try
                {
                    service->Checked(teaching ? "teach-review" : "review", input, validate,
                                     "审核回复的 JSON 或字段格式不正确，请核对 id、passed 和 issues");
                }
                catch (const ResponseFault& fault)
                {
                    review.incomplete_reason = fault.what();
                }
            }
            else
            {
                const auto raw = service ? service->generate(teaching ? "teach-review" : "review", input, {})
                                         : GenerateHint({{}, input}, directory, "review");
                try { validate(raw); }
                catch (const Json::exception&) { review.incomplete_reason = "审核回复的 JSON 或字段格式不正确"; }
                catch (const std::runtime_error&) { review.incomplete_reason = "审核结论、引用位置或原文摘录未通过校验"; }
            }
            if (!review.incomplete_reason.empty() || review.rejected)
            {
                if (service) ++service->incomplete;
                std::cout << "第 " << item.id << " 节" << (review.rejected ? "部分审核意见未通过校验，已剔除。" :
                             "未完成审核，保留初稿。" + review.incomplete_reason) << '\n' << std::flush;
                return review;
            }
            if (service) service->accept();
            std::cout << "建议核对 " << review.issues.size() << " 项。\n";
            return review;
        }

        class CoverageReview final : public ITask
        {
        public:
            CoverageReview(bool interactive, bool review) : interactive_(interactive), review_(review) {}

            TaskResult run(Context& ctx, const TaskRequest& request) const override
            {
                const auto& sections = ctx.get<std::vector<SectionInput>>("sections");
                const auto& drafts = ctx.get<std::vector<SectionDraft>>("drafts");
                if (sections.empty() || sections.size() != drafts.size()) return {TaskState::failed, "Incomplete drafts"};
                Json book = Json::array();
                const bool teaching = !sections.front().goal.empty();
                ReviewReport report(teaching);
                Json omissions = Json::array();
                if (teaching)
                {
                    for (const auto& [page, reason] : ctx.get<Omissions>("omissions"))
                    {
                        omissions.push_back({{"page", page}, {"reason", reason}});
                        if (review_) report.Omit(page, reason);
                    }
                }
                std::size_t pending = 0, pending_pages = 0, condensed = 0, characters = 0;
                TeachingEditor editor;
                for (std::size_t i = 0; i < drafts.size(); ++i)
                {
                    if (request.stop_token.stop_requested()) return {TaskState::canceled, {}};
                    const auto& draft = drafts[i];
                    const auto missing = CheckCoverage(sections[i], draft, interactive_);
                    EditedSection edit{};
                    if (teaching)
                    {
                        edit = editor.Edit(draft);
                        const auto checked = CheckCoverage(sections[i], edit.output, true);
                        if (checked.pages != missing.pages)
                        {
                            edit.output.blocks = draft.revised ? *draft.revised : draft.blocks;
                            edit.merged.clear();
                            edit.references.clear();
                            std::cout << "第 " << draft.id << " 节合并后引用有变化，已恢复合并前的正文。\n";
                        }
                        condensed += edit.merged.size() + edit.references.size();
                    }
                    if (review_) report.Add(sections[i], draft, missing.pages, missing.points, edit.merged, edit.references);
                    if (draft.review && !draft.review->applied.empty())
                        std::cout << "第 " << draft.id << " 节已修订 " << draft.review->applied.size() << " 个内容块，详见审核报告。\n";
                    Json review = Json::array();
                    for (auto id : missing.points)
                        review.push_back({{"id", id}, {"text", sections[i].points.at(id - 1)}});
                    pending += missing.points.size();
                    pending_pages += missing.pages.size();
                    Json blocks = Json::array();
                    for (const auto& block : teaching ? edit.output.blocks : draft.blocks)
                    {
                        if (teaching && block.type != "exercise")
                        {
                            characters += Characters(block.text) + Characters(block.answer);
                            for (const auto& row : block.rows)
                                for (const auto& cell : row) characters += Characters(cell);
                        }
                        blocks.push_back({{"type", block.type}, {"text", block.text}, {"answer", block.answer},
                                          {"rows", block.rows}, {"pages", block.pages}});
                    }
                    book.push_back({{"title", draft.title}, {"blocks", std::move(blocks)},
                                    {"review", std::move(review)}, {"source_pages", missing.pages}});
                    if (teaching)
                    {
                        book.back()["teaching"] = true;
                        book.back()["figures"] = sections[i].figures;
                        book.back()["priority"] = sections[i].priority;
                        book.back()["practice"] = sections[i].practice;
                        if (!i) book.back()["omissions"] = std::move(omissions);
                    }
                }
                if (teaching)
                    std::cout << "覆盖检查发现 " << condensed << " 处可合并的重复内容，整理后正文约 "
                              << characters << " 字符（含表格，不含自测）。\n" << std::flush;
                auto payload = Json{{"lecture", std::move(book)}}.dump();
                if (payload.size() > 2 * 1024 * 1024) return {TaskState::failed, "Lecture exceeds 2 MiB"};
                if (request.stop_token.stop_requested()) return {TaskState::canceled, {}};
                ctx.set("pending_points", pending);
                ctx.set("pending_pages", pending_pages);
                if (review_) ctx.set("review_report", report.Finish());
                ctx.set("lecture", std::move(payload));
                return {TaskState::succeeded, {}};
            }

        private:
            bool interactive_;
            bool review_;
        };
    }

    WorkflowGraph MakeLectureNoteGraph(LectureNoteWriter::Generate write, ReviewSection review, bool teaching,
                                       const StudyNodes& nodes)
    {
        WorkflowGraph body("lecture-section");
        const auto output = review ? "draft" : "result";
        CheckBuild(body.AddNode(nodes.Make("writer", std::make_unique<LectureNoteWriter>(std::move(write), "item", output))));
        if (review)
        {
            CheckBuild(body.AddNode(nodes.Make("review", std::make_unique<SectionReviewTask>(std::move(review),
                                                                                     teaching ? "audited" : "result"))));
            CheckBuild(body.AddEdge({"writer", "review"}));
            if (teaching)
            {
                CheckBuild(body.AddNode(nodes.Make("revision", std::make_unique<TeachingRevisionTask>())));
                CheckBuild(body.AddEdge({"review", "revision"}));
            }
        }
        return body;
    }

    void AddLectureTasks(WorkflowGraph& graph, const fs::path& directory, const std::string& predecessor,
                         std::shared_ptr<LectureService> service, bool refine_plan, bool review, bool teaching,
                         const StudyNodes& nodes)
    {
        if (service && (!service->generate || !service->accept)) throw std::invalid_argument("Incomplete lecture service");
        if (teaching && (!service || !service->prepare || refine_plan)) throw std::invalid_argument("Invalid teaching service");
        auto write = [directory, service, covered = std::vector<std::string>{}](const SectionInput& item) mutable
        {
            try
            {
                return Write(item, directory, service, covered);
            }
            catch (const Json::exception&)
            {
                throw std::runtime_error("Invalid lecture draft JSON");
            }
        };
        using Iterate = IterationTask<SectionInput, SectionDraft>;
        CheckBuild(graph.AddNode(nodes.Make("knowledge", std::make_unique<ReviewNotesTask>())));
        if (teaching)
        {
            CheckBuild(graph.AddNode(nodes.Make("overview", std::make_unique<OverviewTask>())));
            CheckBuild(graph.AddNode(nodes.Make("syllabus", std::make_unique<SyllabusTask>(service, review))));
            CheckBuild(graph.AddEdge({"knowledge", "overview"}));
            CheckBuild(graph.AddEdge({"overview", "syllabus"}));
        }
        else
        {
            auto plan = [directory, service, refine_plan, review](const std::vector<Slide>& slides)
            {
                try { return Plan(slides, directory, service, refine_plan, review); }
                catch (const Json::exception&) { throw std::runtime_error("Invalid chapter plan JSON"); }
            };
            const auto plan_key = refine_plan ? "initial_sections" : "sections";
            CheckBuild(graph.AddNode(nodes.Make("plan", std::make_unique<KnowledgePlan>(plan, "documents", plan_key))));
            CheckBuild(graph.AddEdge({"knowledge", "plan"}));
        }
        if (refine_plan)
        {
            auto refine = [directory, service](const std::vector<SectionInput>& initial)
            {
                return RefinePlan(initial, directory, service);
            };
            CheckBuild(graph.AddNode(nodes.Make("refine_plan", std::make_unique<PlanRefinement>(refine, "initial_sections", "sections"))));
            CheckBuild(graph.AddEdge({"plan", "refine_plan"}));
        }
        ReviewSection reviewer;
        if (review)
        {
            reviewer = [directory, service](const SectionInput& item, const SectionDraft& draft)
            {
                return Review(item, draft, directory, service);
            };
        }
        auto body = MakeLectureNoteGraph(write, std::move(reviewer), teaching, nodes);
        CheckBuild(graph.AddNode(nodes.Make("chapters", std::make_unique<Iterate>(std::move(body), "sections", "drafts"))));
        CheckBuild(graph.AddNode(nodes.Make("coverage", std::make_unique<CoverageReview>(static_cast<bool>(service), review))));
        CheckBuild(graph.AddEdge({predecessor, "knowledge"}));
        CheckBuild(graph.AddEdge({teaching ? "syllabus" : refine_plan ? "refine_plan" : "plan", "chapters"}));
        CheckBuild(graph.AddEdge({"chapters", "coverage"}));
    }
}
