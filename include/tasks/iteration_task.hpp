#pragma once

#include "scheduler/workflowexecutor.hpp"

#include <cstddef>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

namespace workflow
{
    // 子图只收到本轮 item 和从零开始的 index。全部成功后一次提交结果集合。
    template <typename Input, typename Output>
    class IterationTask final : public ITask
    {
    public:
        IterationTask(WorkflowGraph body, std::string input_key, std::string output_key,
                      std::string result_key = "result")
            : body_(std::move(body)), input_key_(std::move(input_key)),
              output_key_(std::move(output_key)), result_key_(std::move(result_key))
        {
            if (input_key_.empty() || output_key_.empty() || result_key_.empty())
            {
                throw std::invalid_argument("Iteration keys cannot be empty");
            }
        }

        TaskResult run(Context& parent, const TaskRequest& request) const override
        {
            const auto stop = request.stop_token;
            if (stop.stop_requested()) return {TaskState::canceled, {}};
            const auto& items = parent.get<std::vector<Input>>(input_key_);
            std::vector<Output> results;
            results.reserve(items.size());
            WorkflowExecutor executor;

            for (std::size_t i = 0; i < items.size(); ++i)
            {
                if (stop.stop_requested()) return {TaskState::canceled, {}};
                Context local;
                local.set("item", items[i]);
                local.set("index", i);
                const auto report = executor.execute(body_, local, RunOptions{stop});
                if (stop.stop_requested() || report.state == RunState::Canceled)
                {
                    return {TaskState::canceled, {}};
                }
                const auto prefix = "Iteration " + std::to_string(i + 1) + "/" + std::to_string(items.size()) + ": ";
                if (report.state != RunState::Succeeded)
                {
                    for (const auto& node : report.nodes)
                    {
                        if (node.state == NodeState::Failed)
                        {
                            return {TaskState::failed, prefix + node.nodeID + ": " + node.message};
                        }
                    }
                    return {TaskState::failed, prefix + report.message};
                }
                if (!local.contains(result_key_))
                {
                    return {TaskState::failed, prefix + "Missing output: " + result_key_};
                }
                try
                {
                    results.push_back(local.get<Output>(result_key_));
                }
                catch (const std::bad_any_cast&)
                {
                    return {TaskState::failed, prefix + "Wrong output type: " + result_key_};
                }
            }

            if (stop.stop_requested()) return {TaskState::canceled, {}};
            parent.set(output_key_, std::move(results));
            return {TaskState::succeeded, {}};
        }

    private:
        WorkflowGraph body_;
        std::string input_key_, output_key_, result_key_;
    };
}
