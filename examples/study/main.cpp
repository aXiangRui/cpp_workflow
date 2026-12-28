#include "services.hpp"
#include "tasks/llm_task.hpp"
#include "tasks/image_tasks.hpp"
#include "tasks/material_task.hpp"
#include "tasks/study_nodes.hpp"
#include "scheduler/workflowexecutor.hpp"
#ifdef WORKFLOW_STUDY_SLIDES
#include "tasks/section_notes_task.hpp"
#endif
#ifdef WORKFLOW_STUDY_LECTURE
#include "lecture_session.hpp"
#endif

#include <algorithm>
#include <cstdio>
#include <iostream>
#include <memory>
#include <vector>

#ifdef _WIN32
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#endif

namespace
{
    using namespace workflow;
    using namespace workflow::study;

    bool IsHelp(const fs::path& arg)
    {
        return arg == "--help" || arg == "-h" || arg == "help" || arg == "/?";
    }

#ifdef _WIN32
    class ConsoleOutput
    {
    public:
        ConsoleOutput()
        {
            DWORD mode{};
            if (GetConsoleMode(GetStdHandle(STD_OUTPUT_HANDLE), &mode))
            {
                previous_ = GetConsoleOutputCP();
                if (previous_ != CP_UTF8) SetConsoleOutputCP(CP_UTF8);
            }
        }

        ~ConsoleOutput()
        {
            std::cout.flush();
            if (previous_ && previous_ != CP_UTF8) SetConsoleOutputCP(previous_);
        }

    private:
        UINT previous_ = 0;
    };
#endif

    void PrintHelp()
    {
        std::cout << R"HELP(Renéctor · 复习讲义生成器

用法
  workflow_study                     输入本地 PPTX 路径和 API Key，自动生成图文讲义
  workflow_study INPUT.pptx [--teaching | --classic [--refine-plan]] [--review] [--auto-repair] [--vision [--redraw]] [--illustrate]
  workflow_study --summary [INPUT.pptx]  使用原来的分批摘要和逐页提纲模式
  默认本地提取图片，调用 DeepSeek deepseek-flash 统筹全章、逐节编写并追踪来源。
  输入密钥前显示文字请求上限，每次可能计费。文字进度可恢复，成功导出后清除。
  输出保存在课件旁，文件名为“原文件名-复习资料.pdf”，重名自动编号。
  workflow_study TOPIC OUTPUT.pdf [--llm]
  workflow_study slides INPUT.pptx OUTPUT.pdf [--sections] [--boost]
  workflow_study slides INPUT.pptx OUTPUT.pdf --lecture [--refine-plan] [--review]
  workflow_study slides INPUT.pptx OUTPUT.pdf --images [--vision [--redraw]]
  workflow_study diagram INPUT.json OUTPUT.pdf     离线绘制矢量图，也支持输出 .svg
  workflow_study image "插图描述" OUTPUT.png        将提示词发给独立生图服务，可能计费
  workflow_study --help    也可用 -h、help 或 /?

笔记模式
  TOPIC      本地笔记 ID 或唯一匹配的关键词，如 recursion、递归、queue。
  --llm      将选中笔记的全文（含答案）发给模型，生成一句易错提示。

课件模式
)HELP";
#ifndef WORKFLOW_STUDY_SLIDES
        std::cout << "  此版本未启用课件读取，请用 -DWORKFLOW_STUDY_SLIDES=ON 重新构建。\n";
#endif
        std::cout << R"HELP(  slides     按放映顺序提取标题、正文和表格，保留原页码，跳过隐藏页。
  INPUT.pptx 文字型课件。旧版 .ppt 请先另存为 .pptx。图片需对照原页核实。
  --sections 按编号标题分节，每节最多 12 张可见页，依次整理后合并为一份 PDF。
             与 --boost 同用时，每个有正文的小节单独请求一次模型，可能多次计费。
  --boost    将有正文的可见页提纲发给模型，每次生成 1 至 5 个带页码的重点、
             易错点、自测题和参考答案，保留逐页提纲。单次上限 24,000 字符。
  --lecture  发送可见正文页摘要规划章节，再逐节发送文字与表格编写讲义。多次计费。
             与 --sections、--boost 互斥，需本地 JSON 依赖。
  --teaching  交互默认。按学习目标编写，记录取舍，按需出题。配合 --review 时会采用通过校验的局部改稿。
  --classic   交互兼容模式。逐点覆盖、每节出题，审核仅写报告。旧任务可用此选项续跑。
  --refine-plan  启用经典规划复核，每个规划批次最多增加一次文字请求，可能计费。
  --review   仅用于讲义。每节发送原页文字、表格和初稿审核，输出同名 .review.txt 报告。
  --auto-repair  交互讲义启用限次重试与纠错。每步最多重试两次，整次最多额外计费六次，审核失败时可保留初稿。
  --images   本地提取原图与渲染复杂页，可与分节、增强或整章讲义组合。
  --vision   包含 --images。逐页发送可用插图或整页画面给视觉模型，可能多次计费。
  --redraw   须显式添加 --vision。按视觉模型的结构描述重绘，无法重绘时保留原图。
  --illustrate  仅用于讲义。将前六节标题发给独立生图服务，生成一幅导读插画，可能计费。

输出与配置
  OUTPUT.pdf         选择已有目录下的新文件名，不覆盖已有文件。路径含空格时加引号。
  STUDY_PDF_ENGINE   xelatex、typst 或 tectonic。默认先找 XeLaTeX，找不到时用 Typst。
  STUDY_SOFFICE      可选 LibreOffice 命令路径。也可用 STUDY_SLIDES_PDF 提供本地同源 PDF。
  STUDY_VISION_URL / STUDY_VISION_MODEL / STUDY_VISION_KEY    视觉模型的完整地址、模型名、可选密钥。
  STUDY_IMAGE_URL / STUDY_IMAGE_MODEL / STUDY_IMAGE_KEY       生图服务的完整地址、模型名、可选密钥。
                     Tectonic 首次使用前运行 python tools/setup_study.py tools --warm-tectonic
  指定输出文件时默认离线。--llm、--boost 和 --lecture 使用下列配置。快速模式可自定义地址和模型。
  STUDY_LLM_URL      OpenAI 兼容的 Chat Completions 完整地址。远程用 HTTPS，本机可用 HTTP。
  STUDY_LLM_MODEL    模型名称。
  STUDY_LLM_KEY      服务需要鉴权时设置，勿将密钥放入命令参数。
  STUDY_LLM_CREDIT   可选的页脚署名，默认使用模型名称。

PowerShell 示例（在程序所在目录运行）
  .\workflow_study.exe 递归 递归.pdf
  .\workflow_study.exe slides "第三章 栈.pptx" 提纲.pdf
  .\workflow_study.exe slides "第三章 栈.pptx" 分节讲义.pdf --sections
  $env:STUDY_PDF_ENGINE = "typst"
  $env:STUDY_LLM_URL = "http://127.0.0.1:8000/v1/chat/completions"
  $env:STUDY_LLM_MODEL = "替换为实际模型名"
  .\workflow_study.exe queue 队列提示.pdf --llm
  .\workflow_study.exe slides "第三章 栈.pptx" 精读.pdf --boost

退出码    0 成功或查看帮助    1 参数、路径或建图错误    2 工作流执行失败
)HELP" << std::flush;
    }

    fs::path ReadInputPath()
    {
        std::cout << "Renéctor · AI 复习讲义\n1/2  粘贴本地 PPTX 路径，按回车继续（空行退出）\n> " << std::flush;
        std::string text;
#ifdef _WIN32
        DWORD mode{};
        const HANDLE input = GetStdHandle(STD_INPUT_HANDLE);
        if (GetConsoleMode(input, &mode))
        {
            // 直接读取 Unicode，避免旧版 Windows 终端损坏中文路径。
            std::wstring line(32768, L'\0');
            DWORD count{};
            if (!ReadConsoleW(input, line.data(), static_cast<DWORD>(line.size()), &count, nullptr))
                throw std::runtime_error("无法读取课件路径。");
            line.resize(count);
            const auto utf8 = fs::path(line).u8string();
            text.assign(utf8.begin(), utf8.end());
        }
        else
#endif
        {
            // 只读路径这一行。摘要模式由模型子进程读取下一行。
            if (std::setvbuf(stdin, nullptr, _IONBF, 0) != 0) throw std::runtime_error("Cannot configure stdin");
            for (int ch; (ch = std::fgetc(stdin)) != EOF && ch != '\n';)
            {
                if (text.size() >= 131072) throw std::runtime_error("Path too long");
                text.push_back(static_cast<char>(ch));
            }
        }
        const auto first = text.find_first_not_of(" \t\r\n");
        if (first == std::string::npos) return {};
        text = text.substr(first, text.find_last_not_of(" \t\r\n") - first + 1);
        if (text.size() >= 2 && (text.front() == '"' || text.front() == '\'') && text.front() == text.back())
            text = text.substr(1, text.size() - 2);
        return fs::path(std::u8string(text.begin(), text.end()));
    }

    fs::path ReviewPath(fs::path pdf)
    {
        return pdf.replace_extension(".review.txt");
    }

    fs::path ChooseOutput(const fs::path& input, bool review)
    {
        auto base = input.parent_path() / input.stem();
        base += u8"-复习资料";
        auto candidate = base;
        candidate += ".pdf";
        for (int n = 2; fs::exists(candidate) || (review && fs::exists(ReviewPath(candidate))); ++n)
        {
            candidate = base;
            candidate += " (" + std::to_string(n) + ").pdf";
        }
        return candidate;
    }

    void Check(const BuildResult& result)
    {
        if (!result.ok()) throw std::runtime_error(result.message);
    }

    struct SlideOptions
    {
        bool teaching = false;
        bool classic = false;
        bool refine_plan = false;
        bool review = false;
        bool auto_repair = false;
        bool images = false;
        bool vision = false;
        bool redraw = false;
        bool illustrate = false;
    };

    int RunFigure(const std::vector<fs::path>& args)
    {
        const bool diagram = args[0] == "diagram";
        const auto output = fs::absolute(args[2]);
        const auto ext = output.extension();
        if (fs::exists(output) || !fs::is_directory(output.parent_path()) ||
            (diagram ? ext != ".pdf" && ext != ".svg" : ext != ".png"))
            throw std::invalid_argument("Choose a new diagram .pdf/.svg or image .png in an existing directory");
        WorkflowGraph graph("figure");
        Context ctx;
        if (diagram)
        {
            if (!fs::is_regular_file(args[1]) || fs::file_size(args[1]) > 256 * 1024)
                throw std::invalid_argument("Expected a diagram JSON file up to 256 KiB");
            std::ifstream spec(args[1], std::ios::binary);
            if (!spec) throw std::runtime_error("Cannot read diagram");
            ctx.set("diagram", std::string(std::istreambuf_iterator<char>(spec), {}));
            Check(graph.AddNode(Node("diagram", std::make_unique<DiagramRenderTask>(output))));
        }
        else
        {
            const auto text = args[1].u8string();
            ctx.set("prompt", std::string(text.begin(), text.end()));
            Check(graph.AddNode(Node("generate", std::make_unique<ImageGenerationTask>(output))));
        }
        WorkflowExecutor executor;
        const auto result = executor.execute(graph, ctx, {});
        if (result.state != RunState::Succeeded)
        {
            for (const auto& node : result.nodes) std::cerr << node.nodeID << " failed: " << node.message << '\n';
            return 2;
        }
        const auto path = ctx.get<fs::path>("image").u8string();
        std::cout << std::string(path.begin(), path.end()) << '\n';
        return 0;
    }

    bool WebInput(const fs::path& input)
    {
        return input.filename() == "course.pptx" && input.parent_path().filename().u8string().starts_with(u8"renector-web-");
    }

#ifdef WORKFLOW_STUDY_LECTURE
    StudyNodes WebNodes()
    {
        // 工作台已有的事件流保留“第 ”开头的行。每节重发总数，刷新后不依赖早期规划日志。
        struct Position
        {
            std::size_t step = 0, total = 0;
        };
        return StudyNodes([pos = std::make_shared<Position>()](const Context& ctx, const TaskRequest& request)
        {
            if (request.workflow_id == "lecture-section")
                std::cout << "第 " << ctx.get<std::size_t>("index") + 1 << '/' << pos->total << " 节";
            else
            {
                if (request.node_id == "chapters") pos->total = ctx.get<std::vector<SectionInput>>("sections").size();
                std::cout << "第 " << ++pos->step << " 步";
                if (pos->total) std::cout << " · 共 " << pos->total << " 节";
            }
            std::cout << " [" << request.node_id << "]\n" << std::flush;
        });
    }
#endif

    WorkflowGraph MakeGraph(const fs::path& output, const std::string& modelMode, bool slides, bool sections,
                            SlideOptions options, const fs::path& input = {})
    {
        WorkflowGraph graph("study-sheet");
        LLMTask::Generate generate;
        const bool book = modelMode == "book";
        const bool lecture = modelMode == "lecture" || book;
        StudyNodes nodes;
#ifdef WORKFLOW_STUDY_LECTURE
        if (book && WebInput(input)) nodes = WebNodes();
        auto session = book ? std::make_shared<LectureSession>(input, options.auto_repair || WebInput(input)) : nullptr;
#else
        (void)input;
#endif
        if (!modelMode.empty() && !lecture)
        {
            generate = [output, modelMode](const Knowledge& note) {
                return GenerateHint(note, output.parent_path(), modelMode);
            };
        }
        const bool single_model_call = !sections && static_cast<bool>(generate);
        const std::string source = lecture ? "coverage" : sections ? "sections" : "knowledge";
        if (slides)
        {
#ifdef WORKFLOW_STUDY_SLIDES
            Check(graph.AddNode(nodes.Make("import", std::make_unique<DocumentImportTask>(options.images))));
            std::string ready = "import";
            if (options.images)
            {
                Check(graph.AddNode(nodes.Make("extract", std::make_unique<ImageExtractTask>(output.parent_path()))));
                Check(graph.AddNode(nodes.Make("render", std::make_unique<DocumentRenderTask>())));
                Check(graph.AddEdge({"import", "extract"}));
                Check(graph.AddEdge({"extract", "render"}));
                ready = "render";
            }
            if (options.vision)
            {
                Check(graph.AddNode(Node("vision", std::make_unique<ImageAnalyzeTask>())));
                Check(graph.AddEdge({ready, "vision"}));
                ready = "vision";
            }
            if (options.redraw)
            {
                Check(graph.AddNode(Node("redraw", std::make_unique<DiagramRenderTask>())));
                Check(graph.AddEdge({ready, "redraw"}));
                ready = "redraw";
            }
            if (lecture)
            {
#ifdef WORKFLOW_STUDY_LECTURE
                AddLectureTasks(graph, output.parent_path(), ready, session ? session->Service(options.teaching) : nullptr,
                                options.refine_plan, options.review, options.teaching, nodes);
                if (options.illustrate)
                {
                    Check(graph.AddNode(Node("generate", std::make_unique<ImageGenerationTask>())));
                    Check(graph.AddEdge({"coverage", "generate"}));
                }
#else
                throw std::runtime_error("Install study JSON with python tools/setup_study.py native and rerun CMake");
#endif
            }
            else
            {
                if (sections) Check(graph.AddNode(Node(source, std::make_unique<SectionNotesTask>(generate))));
                else Check(graph.AddNode(Node(source, std::make_unique<ReviewNotesTask>())));
                Check(graph.AddEdge({ready, source}));
            }
#else
            throw std::runtime_error("Rebuild with -DWORKFLOW_STUDY_SLIDES=ON for PPTX support");
#endif
        }
        else Check(graph.AddNode(Node("knowledge", std::make_unique<KnowledgeBaseTask>(assets / "knowledge"))));
        if (single_model_call)
        {
            Check(graph.AddNode(Node("llm", std::make_unique<LLMTask>(generate))));
            Check(graph.AddEdge({"knowledge", "llm"}));
        }
        const bool quick = modelMode == "quick";
        auto render = [=](const Context& ctx, const Knowledge& note, const std::string& hint)
        {
            if (!options.images && !options.review) return RenderLesson(note, hint, output, slides, quick);
            if (book)
            {
                const auto pending = ctx.get<std::size_t>("pending_points");
                const auto pages = ctx.get<std::size_t>("pending_pages");
                if (pages) std::cout << "有 " << pages << " 页未被正文引用，" << (options.teaching ? "已列出回查页码。\n" : "将在相应小节单列原页内容。\n");
                if (pending) std::cout << "覆盖检查发现 " << pending << " 个知识点待核对，已在对应小节列出。\n";
                if (!pending && !pages) std::cout << (options.teaching ? "来源页码检查通过。\n" : "页码与知识点编号检查通过。\n");
                std::cout << "正在排版…\n" << std::flush;
            }
            auto work = options.images ? ctx.get<SlideImages>("images").workspace : std::make_shared<AdapterCall>(output.parent_path());
            if (options.review) work->write("review.txt", ctx.get<std::string>("review_report"));
            RenderLesson(*work, note, hint, output, slides, quick, book, options.review ? ReviewPath(output) : fs::path{});
#ifdef WORKFLOW_STUDY_LECTURE
            if (session) session->Finish();
            if (book && WebInput(input))
                std::cout << "第 " << (options.review ? 6 : 5) << " 个子步骤 [downloads]\n" << std::flush;
#endif
            return output;
        };
        Check(graph.AddNode(nodes.Make("material", std::make_unique<MaterialTask>(render, lecture))));
        Check(graph.AddEdge({options.illustrate ? "generate" : source, "material"}));
        if (single_model_call) Check(graph.AddEdge({"llm", "material"}));
        return graph;
    }

    int Run(std::vector<fs::path> args)
    {
        if ((args.size() == 1 && IsHelp(args[0])) ||
            (args.size() == 2 && args[0] == "slides" && IsHelp(args[1])))
        {
            PrintHelp();
            return 0;
        }
        if (args.size() == 3 && (args[0] == "diagram" || args[0] == "image") && args[2] != "--llm")
            return RunFigure(args);
        bool summary = !args.empty() && args[0] == "--summary";
        if (summary)
        {
            if (args.size() > 2) throw std::invalid_argument("Use --summary [INPUT.pptx]");
            args.erase(args.begin());
        }
        const bool quick = summary || args.empty() || (args[0].has_extension() &&
                           (args.size() == 1 || args[1].native().starts_with(fs::path("--").native())));
        if (quick)
        {
#ifndef WORKFLOW_STUDY_SLIDES
            PrintHelp();
            return 1;
#else
            auto input = args.empty() ? ReadInputPath() : args.front();
            if (input.empty()) return 1;
            input = fs::absolute(input);
            if (!fs::is_regular_file(input)) throw std::runtime_error("找不到课件，请检查本地文件路径。");
            auto extension = input.extension().u8string();
            for (auto& ch : extension) if (ch >= u8'A' && ch <= u8'Z') ch += u8'a' - u8'A';
            if (extension != u8".pptx") throw std::runtime_error("请选择 .pptx 课件，旧版 .ppt 请先另存为 .pptx。");
            const auto flags = args.empty() ? std::vector<fs::path>{} : std::vector<fs::path>(args.begin() + 1, args.end());
#ifndef WORKFLOW_STUDY_LECTURE
            if (!summary) std::cout << "本构建未启用讲义节点，使用分批摘要模式。\n";
            summary = true;
#endif
            const auto chosen = ChooseOutput(input, std::find(flags.begin(), flags.end(), fs::path("--review")) != flags.end());
            if (summary) args = {"slides", input, chosen, "--boost"};
            else args = {"slides", input, chosen, "--lecture", "--images"};
            for (const auto& flag : flags)
            {
                if (summary || (flag != "--vision" && flag != "--redraw" && flag != "--illustrate" &&
                                flag != "--refine-plan" && flag != "--review" && flag != "--auto-repair" &&
                                flag != "--teaching" && flag != "--classic"))
                    throw std::invalid_argument("Invalid interactive option. See --help");
                args.push_back(flag);
            }
            std::cout << (summary ? "正在提取课件文字…\n" : "正在本地提取文字和图片，准备分章讲义…\n") << std::flush;
#endif
        }
        const bool slides = args.size() >= 3 && args[0] == "slides" && args[2] != "--llm";
        bool boost = false, sections = false, lecture = false;
        SlideOptions options;
        if (slides)
        {
            for (std::size_t i = 3; i < args.size(); ++i)
            {
                if (args[i] == "--boost" && !boost) boost = true;
                else if (args[i] == "--sections" && !sections) sections = true;
                else if (args[i] == "--lecture" && !lecture) lecture = true;
                else if (args[i] == "--teaching" && quick && !options.teaching) options.teaching = true;
                else if (args[i] == "--classic" && quick && !options.classic) options.classic = true;
                else if (args[i] == "--refine-plan" && !options.refine_plan) options.refine_plan = true;
                else if (args[i] == "--review" && !options.review) options.review = true;
                else if (args[i] == "--auto-repair" && quick && !options.auto_repair) options.auto_repair = true;
                else if (args[i] == "--images" && !options.images) options.images = true;
                else if (args[i] == "--vision" && !options.vision) options.vision = true;
                else if (args[i] == "--redraw" && !options.redraw) options.redraw = true;
                else if (args[i] == "--illustrate" && !options.illustrate) options.illustrate = true;
                else throw std::invalid_argument("Unknown or repeated slide option. See slides --help");
            }
            if (lecture && (sections || boost)) throw std::invalid_argument("--lecture conflicts with --sections and --boost");
            if (options.teaching && (options.classic || options.refine_plan))
                throw std::invalid_argument("--teaching conflicts with --classic and --refine-plan");
            // 升级前已在运行的工作台没有模式参数，继续沿用它确认过的审核和断点规则。
            const bool legacy_web = !options.teaching && WebInput(args[1]);
            options.teaching = quick && lecture && !legacy_web && !options.classic && !options.refine_plan;
            if (options.refine_plan && !lecture) throw std::invalid_argument("--refine-plan requires --lecture");
            if (options.review && !lecture) throw std::invalid_argument("--review requires --lecture");
            if (options.review && !quick) std::cout << "将发送本节材料和初稿审核，每节最多增加一次文字请求，可能计费。\n" << std::flush;
            if (options.refine_plan && !quick) std::cout << "规划复核将额外发送一次分节方案和原页摘录，可能计费。\n" << std::flush;
            if (options.redraw && !options.vision) throw std::invalid_argument("--redraw requires --vision");
            if (options.illustrate && !lecture) throw std::invalid_argument("--illustrate requires --lecture");
            if (options.vision || options.illustrate) options.images = true;
            if (options.vision) std::cout << "已启用视觉服务，将逐张发送可用图像，每张可能计费。\n" << std::flush;
            if (options.illustrate) std::cout << "将发送前六节标题，调用一次插画服务，可能计费。\n" << std::flush;
        }
        const bool withModel = boost || (args.size() == 3 && args[2] == "--llm");
        if (args.size() != 2 && !withModel && !slides)
        {
            std::cerr << "Invalid arguments. Run workflow_study --help for usage and examples.\n";
            return 1;
        }
        const auto output = fs::absolute(args[slides ? 2 : 1]);
        if (output.extension() != ".pdf" || fs::exists(output) || !fs::is_directory(output.parent_path()))
            throw std::runtime_error("Choose a new .pdf name in an existing directory");
        if (options.review && fs::exists(ReviewPath(output))) throw std::runtime_error("Review report already exists");
        // 在任何可能计费的节点执行前检查末端插画服务，避免整本写完才发现缺少配置。
        if (options.illustrate) AdapterCall(output.parent_path()).run({}, "check-illustration");

        std::string model_mode;
        if (quick) model_mode = summary ? "quick" : "book";
        else if (lecture) model_mode = "lecture";
        else if (boost) model_mode = "boost";
        else if (withModel) model_mode = "llm";
        const auto graph = MakeGraph(output, model_mode, slides, sections, options, quick ? args[1] : fs::path{});
        Context ctx;
        if (slides) ctx.set("input_path", fs::absolute(args[1]));
        else
        {
            const auto topic = args[0].u8string();
            ctx.set("topic", std::string(topic.begin(), topic.end()));
        }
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
        if (options.review)
        {
            const auto report = ReviewPath(output).u8string();
            std::cout << "审核报告已保存至 " << std::string(report.begin(), report.end()) << '\n';
        }
        if (lecture && ctx.get<std::size_t>("pending_points"))
            std::cout << "请留意讲义中的待核对清单，共 " << ctx.get<std::size_t>("pending_points") << " 个知识点。\n";
        if (lecture && !options.teaching && ctx.get<std::size_t>("pending_pages"))
            std::cout << "已单列 " << ctx.get<std::size_t>("pending_pages") << " 页原页内容，请核对正文未引用的部分。\n";
        if (options.images)
        {
            const auto& images = ctx.get<SlideImages>("images");
            std::cout << "可用插图 " << images.assets.size() << '\n';
            if (images.review_count)
                std::cout << "未能完整还原 " << images.review_count << " 页，请回查原课件或配置同源 PDF。\n";
        }
        if (options.redraw) std::cout << "矢量重绘 " << ctx.get<std::string>("redrawn") << '\n';
        const auto path = ctx.get<fs::path>("pdf").u8string();
        if (quick) std::cout << "复习资料已生成，保存在\n";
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
#ifdef _WIN32
    ConsoleOutput console;
#endif
    int status = 1;
    try
    {
        status = Run(std::vector<std::filesystem::path>(argv + 1, argv + argc));
    }
    catch (const std::exception& e)
    {
        std::cerr << e.what() << '\n';
    }
#ifdef _WIN32
    // 从资源管理器启动时保留结果。已有终端和自动化调用无需多按回车。
    DWORD process{};
    DWORD mode{};
    const auto input = GetStdHandle(STD_INPUT_HANDLE);
    if (argc <= 2 && GetConsoleMode(input, &mode) && GetConsoleProcessList(&process, 1) == 1)
    {
        std::cout << "\n按回车关闭窗口。" << std::flush;
        wchar_t line[128]{};
        DWORD count{};
        ReadConsoleW(input, line, 128, &count, nullptr);
    }
#endif
    return status;
}
