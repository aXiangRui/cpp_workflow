#pragma once

#include "document_import_task.hpp"
#include "llm_task.hpp"
#include "study_nodes.hpp"
#include "graph/workflowgraph.hpp"

#include <functional>
#include <map>
#include <memory>
#include <optional>
#include <stdexcept>

namespace workflow::study
{
    struct SectionInput
    {
        std::size_t id;
        std::string title;
        std::vector<std::string> outline;
        std::vector<std::string> points;
        std::map<std::size_t, std::vector<std::string>> pages;
        // 教学版只规定学习目标，不要求逐个知识点打号。
        std::string goal{};
        std::vector<std::size_t> figures{};
        std::string priority = "standard";
        std::size_t target = 0;
        bool practice = false, example = false;
    };

    struct DocumentBlock
    {
        std::string type, text, answer;
        std::vector<std::vector<std::string>> rows;
        std::vector<std::size_t> pages, points;
    };

    struct ReviewIssue
    {
        std::string category, problem, suggestion, quote;
        std::size_t page, block; // 块号从 1 起，0 表示整段漏讲或原文疑点。
    };

    struct SectionReview
    {
        std::vector<ReviewIssue> issues;
        std::string incomplete_reason;
        std::map<std::size_t, DocumentBlock> replacements{};
        std::size_t rejected = 0;
        std::vector<std::size_t> applied{};
        std::map<std::size_t, std::size_t> duplicates{};
    };

    struct SectionDraft
    {
        std::size_t id;
        std::string title;
        std::vector<DocumentBlock> blocks;
        std::optional<SectionReview> review = std::nullopt;
        std::optional<std::vector<DocumentBlock>> revised = std::nullopt;
    };

    using KnowledgePlan = ModelTask<std::vector<Slide>, std::vector<SectionInput>>;
    using PlanRefinement = ModelTask<std::vector<SectionInput>, std::vector<SectionInput>>;
    using LectureNoteWriter = ModelTask<SectionInput, SectionDraft>;
    using ReviewSection = std::function<SectionReview(const SectionInput&, const SectionDraft&)>;

    // 仅封装可重试的传输或回复错误。权限、断点和本地故障不走此路径。
    struct ResponseFault : std::runtime_error
    {
        explicit ResponseFault(const std::string& reason, int seconds = -1)
            : std::runtime_error(reason), retry_after(seconds) {}
        int retry_after; // -1 表示需要纠正回复，其余为服务端要求等待的最短秒数。
    };

    // 快速模式共用一次授权，只有通过结构与覆盖检查的结果才可保存进度。
    struct LectureService
    {
        std::function<std::string(const std::string& mode, const std::string& request, const std::string& feedback)> generate;
        std::function<void()> accept;
        std::function<void(std::size_t pages, std::size_t plans, std::size_t refinements, bool review)> prepare;
        std::size_t budget = 0, retries = 0, corrections = 0, incomplete = 0;

        void Checked(const std::string& mode, const std::string& request,
                     const std::function<void(const std::string&)>& validate, const std::string& invalid_json);
    };

    // 子图契约固定为 item → result，可独立注入本地编写器。
    WorkflowGraph MakeLectureNoteGraph(LectureNoteWriter::Generate write, ReviewSection review = {}, bool teaching = false,
                                       const StudyNodes& nodes = {});
    void AddLectureTasks(WorkflowGraph& graph, const std::filesystem::path& directory,
                         const std::string& predecessor = "import", std::shared_ptr<LectureService> service = {},
                         bool refine_plan = false, bool review = false, bool teaching = false, const StudyNodes& nodes = {});
}
