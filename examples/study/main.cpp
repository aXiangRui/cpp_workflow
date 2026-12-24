#include "services.hpp"
#include "tasks/llm_task.hpp"
#include "tasks/material_task.hpp"
#include "scheduler/workflowexecutor.hpp"

#include <iostream>
#include <memory>
#include <vector>

namespace
{
    using namespace workflow;
    using namespace workflow::study;

    void Check(const BuildResult& result)
    {
        if (!result.ok()) throw std::runtime_error(result.message);
    }

    WorkflowGraph MakeGraph(const fs::path& output, bool withModel)
    {
        WorkflowGraph graph("study-sheet");
        Check(graph.AddNode(Node("knowledge", std::make_unique<KnowledgeBaseTask>(assets / "knowledge"))));
        if (withModel)
        {
            auto generate = [output](const Knowledge& note) {
                return GenerateHint(note, output.parent_path());
            };
            Check(graph.AddNode(Node("llm", std::make_unique<LLMTask>(generate))));
            Check(graph.AddEdge({"knowledge", "llm"}));
        }
        auto render = [output](const Knowledge& note, const std::string& hint) {
            return RenderLesson(note, hint, output);
        };
        Check(graph.AddNode(Node("material", std::make_unique<MaterialTask>(render))));
        Check(graph.AddEdge({"knowledge", "material"}));
        if (withModel) Check(graph.AddEdge({"llm", "material"}));
        return graph;
    }

    int Run(const std::vector<fs::path>& args)
    {
        const bool withModel = args.size() == 3 && args[2] == "--llm";
        if (args.size() != 2 && !withModel)
        {
            std::cerr << "Usage: workflow_study TOPIC OUTPUT.pdf [--llm]\n"
                         "--llm sends the selected note to STUDY_LLM_URL for a tutoring hint.\n";
            return 1;
        }
        const auto output = fs::absolute(args[1]);
        if (output.extension() != ".pdf" || fs::exists(output) || !fs::is_directory(output.parent_path()))
            throw std::runtime_error("Choose a new .pdf name in an existing directory");

        const auto graph = MakeGraph(output, withModel);
        Context ctx;
        const auto topic = args[0].u8string();
        ctx.set("topic", std::string(topic.begin(), topic.end()));
        WorkflowExecutor executor;
        const auto result = executor.execute(graph, ctx, {});
        for (const auto& node : result.nodes)
        {
            std::cout << node.nodeID << "  ";
            if (node.state == NodeState::Succeeded) std::cout << "OK";
            else if (node.blockedBy) std::cout << "skipped after " << *node.blockedBy;
            else std::cout << "failed: " << node.message;
            std::cout << '\n';
        }
        if (result.state != RunState::Succeeded) return 2;
        const auto path = ctx.get<fs::path>("pdf").u8string();
        std::cout << std::string(path.begin(), path.end()) << '\n';
        return 0;
    }
}

#ifdef _WIN32
int wmain(int argc, wchar_t* argv[])
#else
int main(int argc, char* argv[])
#endif
{
    try
    {
        return Run(std::vector<std::filesystem::path>(argv + 1, argv + argc));
    }
    catch (const std::exception& e)
    {
        std::cerr << e.what() << '\n';
        return 1;
    }
}
