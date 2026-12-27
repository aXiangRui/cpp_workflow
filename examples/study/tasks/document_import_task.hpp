#pragma once

#include "core/itask.hpp"

#include <filesystem>
#include <string>
#include <vector>

namespace workflow::study
{
    struct SlideBlock
    {
        std::string text;
        unsigned level = 0;
        std::vector<std::vector<std::string>> rows;
        bool header = false;
        std::vector<std::string> shared_cells;
    };

    struct Slide
    {
        std::size_t slide_no = 0;
        std::string title;
        std::vector<SlideBlock> blocks;
        bool needs_review = false;
    };

    class DocumentImportTask final : public ITask
    {
    public:
        explicit DocumentImportTask(bool allow_images = false) : allow_images_(allow_images) {}
        TaskResult run(Context& ctx, const TaskRequest& request) const override;

    private:
        bool allow_images_;
    };
}
