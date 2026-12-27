#pragma once

#include "lecture.hpp"

#include <stdexcept>
#include <utility>

namespace workflow::study
{
    // 审核只附加意见，由建图方决定是否接入独立的修订节点。
    class SectionReviewTask final : public ITask
    {
    public:
        explicit SectionReviewTask(ReviewSection review, std::string output_key = "result")
            : review_(std::move(review)), output_key_(std::move(output_key))
        {
            if (!review_) throw std::invalid_argument("Missing section reviewer");
            if (output_key_.empty()) throw std::invalid_argument("Missing review output key");
        }

        TaskResult run(Context& ctx, const TaskRequest& request) const override
        {
            if (request.stop_token.stop_requested()) return {TaskState::canceled, {}};
            const auto& item = ctx.get<SectionInput>("item");
            auto draft = ctx.get<SectionDraft>("draft");
            if (draft.id != item.id || draft.title != item.title)
                return {TaskState::failed, "Section and draft do not match"};

            draft.review = review_(item, draft);
            if (request.stop_token.stop_requested()) return {TaskState::canceled, {}};
            ctx.set(output_key_, std::move(draft));
            return {TaskState::succeeded, {}};
        }

    private:
        ReviewSection review_;
        std::string output_key_;
    };
}
