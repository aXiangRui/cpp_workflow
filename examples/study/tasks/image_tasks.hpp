#pragma once

#include "../services.hpp"
#include "document_import_task.hpp"

#include <algorithm>
#include <memory>
#include <sstream>

namespace workflow::study
{
    // 资源只在本次执行的上下文中存活。子进程和排版器共用同一临时目录。
    struct ImageAsset
    {
        std::size_t page;
        std::string file;
        std::string description;
    };

    struct SlideImages
    {
        std::shared_ptr<AdapterCall> workspace;
        std::vector<ImageAsset> assets;
        std::size_t review_count = 0;
    };

    class ImageExtractTask final : public ITask
    {
    public:
        explicit ImageExtractTask(fs::path directory) : directory_(std::move(directory)) {}

        TaskResult run(Context& ctx, const TaskRequest& request) const override
        {
            if (request.stop_token.stop_requested()) return {TaskState::canceled, {}};
            auto work = std::make_shared<AdapterCall>(directory_);
            const auto source = ctx.get<fs::path>("input_path").u8string();
            std::string pages;
            for (const auto& slide : ctx.get<std::vector<Slide>>("documents"))
                pages += std::to_string(slide.slide_no) + "\n";
            work->run({std::string(source.begin(), source.end()), std::move(pages)}, "extract-images");
            if (request.stop_token.stop_requested()) return {TaskState::canceled, {}};
            ctx.set("extracted_images", std::move(work));
            return {TaskState::succeeded, {}};
        }

    private:
        fs::path directory_;
    };

    class DocumentRenderTask final : public ITask
    {
    public:
        TaskResult run(Context& ctx, const TaskRequest& request) const override
        {
            if (request.stop_token.stop_requested()) return {TaskState::canceled, {}};
            SlideImages images{ctx.get<std::shared_ptr<AdapterCall>>("extracted_images"), {}};
            const auto source = ctx.get<fs::path>("input_path").u8string();
            images.workspace->run({std::string(source.begin(), source.end()), {}}, "render-images");
            auto slides = ctx.get<std::vector<Slide>>("documents");
            // 图片清单已剔除装饰横幅，并纳入需要整页渲染的组合图形。
            for (auto& slide : slides) slide.needs_review = false;
            std::istringstream index(images.workspace->read("images.tsv"));
            std::size_t page;
            std::string file;
            bool review;
            while (index >> page >> file >> review)
            {
                auto slide = std::find_if(slides.begin(), slides.end(), [page](const Slide& s) { return s.slide_no == page; });
                if (slide == slides.end()) return {TaskState::failed, "Unexpected image page"};
                slide->needs_review = true;
                if (review) ++images.review_count;
                if (file != "-") images.assets.push_back({page, std::move(file), {}});
            }
            if (images.assets.empty() && std::none_of(slides.begin(), slides.end(), [](const Slide& s)
                {
                    return !s.blocks.empty() || !s.title.empty();
                })) return {TaskState::failed, "No readable text or usable slide images"};
            if (request.stop_token.stop_requested()) return {TaskState::canceled, {}};
            ctx.set("documents", std::move(slides));
            ctx.set("images", std::move(images));
            return {TaskState::succeeded, {}};
        }
    };

    class ImageAnalyzeTask final : public ITask
    {
    public:
        TaskResult run(Context& ctx, const TaskRequest& request) const override
        {
            auto images = ctx.get<SlideImages>("images");
            auto slides = ctx.get<std::vector<Slide>>("documents");
            // 每次只提交一张图，失败或取消后不再发起下一次计费请求。
            for (auto& asset : images.assets)
            {
                if (request.stop_token.stop_requested()) return {TaskState::canceled, {}};
                auto slide = std::find_if(slides.begin(), slides.end(), [&](const Slide& s) { return s.slide_no == asset.page; });
                if (slide == slides.end()) return {TaskState::failed, "Missing slide for image"};
                try
                {
                    images.workspace->run({{}, std::to_string(asset.page)}, "analyze-image");
                    asset.description = images.workspace->read("description.txt");
                }
                catch (const std::exception& e)
                {
                    return {TaskState::failed, "Slide " + std::to_string(asset.page) + ": " + e.what()};
                }
                auto& block = slide->blocks.emplace_back();
                block.text = "AI 读图（请核对原页）：" + asset.description;
            }
            if (request.stop_token.stop_requested()) return {TaskState::canceled, {}};
            ctx.set("documents", std::move(slides));
            ctx.set("images", std::move(images));
            return {TaskState::succeeded, {}};
        }
    };

    // 离线绘图和独立生图命令只在完整生成后发布一个新文件。
    inline TaskResult ExportImage(Context& ctx, const TaskRequest& request, const fs::path& output,
                                  const Knowledge& input, const std::string& mode)
    {
        if (request.stop_token.stop_requested()) return {TaskState::canceled, {}};
        if (fs::exists(output)) return {TaskState::failed, "Image output already exists"};
        AdapterCall work(output.parent_path());
        work.run(input, mode);
        if (request.stop_token.stop_requested()) return {TaskState::canceled, {}};
        const auto path = work.directory() / ("figure" + output.extension().string());
        if (!fs::is_regular_file(path) || !fs::file_size(path)) return {TaskState::failed, "Missing figure output"};
        fs::copy_file(path, output);
        ctx.set("image", output);
        return {TaskState::succeeded, {}};
    }

    class DiagramRenderTask final : public ITask
    {
    public:
        explicit DiagramRenderTask(fs::path output = {}) : output_(std::move(output)) {}

        TaskResult run(Context& ctx, const TaskRequest& request) const override
        {
            if (request.stop_token.stop_requested()) return {TaskState::canceled, {}};
            if (!output_.empty())
                return ExportImage(ctx, request, output_, {{}, ctx.get<std::string>("diagram")}, "diagram");
            const auto& images = ctx.get<SlideImages>("images");
            images.workspace->run({}, "redraw-images");
            if (request.stop_token.stop_requested()) return {TaskState::canceled, {}};
            ctx.set("redrawn", images.workspace->read("redrawn.txt"));
            return {TaskState::succeeded, {}};
        }

    private:
        fs::path output_;
    };

    class ImageGenerationTask final : public ITask
    {
    public:
        explicit ImageGenerationTask(fs::path output = {}) : output_(std::move(output)) {}

        TaskResult run(Context& ctx, const TaskRequest& request) const override
        {
            if (output_.empty())
            {
                if (request.stop_token.stop_requested()) return {TaskState::canceled, {}};
                const auto& images = ctx.get<SlideImages>("images");
                images.workspace->run({{}, ctx.get<std::string>("lecture")}, "lecture-illustration");
                return {TaskState::succeeded, {}};
            }
            return ExportImage(ctx, request, output_, {{}, ctx.get<std::string>("prompt")}, "generate-image");
        }

    private:
        fs::path output_;
    };
}
