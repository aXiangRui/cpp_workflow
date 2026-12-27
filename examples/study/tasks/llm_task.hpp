#pragma once

#include "knowledge_base_task.hpp"

#include <functional>
#include <stdexcept>
#include <string>
#include <type_traits>
#include <utility>

namespace workflow::study
{
    // 由建图方指定输入、输出类型和键，模型适配器负责协议及业务格式校验。
    template <typename Input, typename Output>
    class ModelTask final : public ITask
    {
    public:
        using Generate = std::function<Output(const Input&)>;

        explicit ModelTask(Generate generate, std::string input_key = "knowledge", std::string output_key = "hint")
            : generate_(std::move(generate)), input_key_(std::move(input_key)), output_key_(std::move(output_key))
        {
            if (!generate_ || input_key_.empty() || output_key_.empty())
                throw std::invalid_argument("Missing model callback or context key");
        }

        TaskResult run(Context& ctx, const TaskRequest& request) const override
        {
            if (request.stop_token.stop_requested()) return {TaskState::canceled, {}};
            auto output = generate_(ctx.get<Input>(input_key_));
            if (request.stop_token.stop_requested()) return {TaskState::canceled, {}};
            if constexpr (std::is_same_v<Output, std::string>)
            {
                if (output.find_first_not_of(" \n\r\t") == std::string::npos)
                    return {TaskState::failed, "Model returned an empty hint"};
            }
            ctx.set(output_key_, std::move(output));
            return {TaskState::succeeded, {}};
        }

    private:
        Generate generate_;
        std::string input_key_, output_key_;
    };

    using LLMTask = ModelTask<Knowledge, std::string>;
}
