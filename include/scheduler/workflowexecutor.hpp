#pragma once

#include <atomic>
#include <exception>
#include <string>
#include <utility>

#include "common/error.hpp"
#include "common/type.hpp"
#include "graph/workflowgraph.hpp"
#include "graph/graphvalidator.hpp"
#include "scheduler/scheduler.hpp"

namespace workflow
{
    class WorkflowExecutor
    {
        public:
        RunResults execute(const WorkflowGraph& graph, Context& context, const RunOptions& options)
        {
            //创建运行报告
            RunResults out{};
            out.workflowID = graph.id();
            out.runID = MakeRunID();

            //校验工作流图
            GraphValidator validator;
            out.validation = validator.validate(graph);

            if(!out.validation.ok())
            {
                out.state = RunState::Failed;
                out.error = RunError::invalid_graph;
                out.message = "Invalid workflow graph";
                return out;
            }

            //创建调度器
            Scheduler scheduler(graph);

            //循环执行任务
            while(!scheduler.IsFinished())
            {
                if(options.stopToken.stop_requested())
                {
                    scheduler.CancelPending();
                    break;
                }
                auto id = scheduler.PopReadyTask();

                if(!id)
                {
                    out.error = RunError::scheduler_error;
                    out.message = "No ready task in an unfinished workflow!";
                    break;
                }
                const Node* node = graph.GetNode(*id);

                TaskRequest request{
                    out.workflowID,
                    out.runID,
                    *id,
                    options.stopToken
                };

                if(!node || !InvokeTask(*node, request, context, scheduler))
                {
                    out.error = RunError::scheduler_error;
                    out.message = "Could not process node" + *id;
                    break;
                }
            }
            //汇报运行报告
            const auto& state = scheduler.state();
            out.progress = state.progress();
            out.nodes.reserve(graph.NodeCount());

            for(const auto& node : graph.GetNodes())
            {
                out.nodes.push_back(state.Result(node.id()));
            }

            if (out.error)
            {
                out.state = RunState::Failed;
            }
            else if (out.progress->failed > 0)
            {
                out.state = RunState::Failed;
                out.error = RunError::task_failed;
                out.message = "Task failed";
            }
            else if (out.progress->canceled > 0)
            {
                out.state = RunState::Canceled;
            }
            else
            {
                out.state = RunState::Succeeded;
            }

            return out;
        }

        private:
        RunID MakeRunID()
        {
            static std::atomic<unsigned long long> counter{0};

            return "run-" + std::to_string(++counter);
        }

        bool InvokeTask(const Node& node, const TaskRequest& request, Context& context, Scheduler& scheduler)
        {
            const auto& task = node.task();
            TaskResult result{};

            try
            {
                result = task.run(context, request);
            }
            catch(const std::exception& e)
            {
                return scheduler.CompleteException(node.id(), e.what());
            }
            catch (...)
            {
                return scheduler.CompleteException(node.id(), "Unknown task exception");
            }
            return scheduler.Complete(node.id(), std::move(result));
            
        }
    };
}