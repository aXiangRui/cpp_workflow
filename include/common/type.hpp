#pragma once

#include <optional>
#include <stop_token>
#include <string>
#include <vector>

#include "common/error.hpp"

namespace workflow
{
    using WorkflowID = std::string;
    using RunID = std::string;
    using NodeID = std::string;

    // 保留核心模块和已有调用使用的 Id 拼写。
    using WorkflowId = WorkflowID;
    using RunId = RunID;
    using NodeId = NodeID;

    struct TaskRequest
    {
        WorkflowID workflow_id;
        RunID run_id;
        NodeID node_id;
        std::stop_token stop_token{};
    };

    enum class TaskState
    {
        succeeded,
        failed,
        canceled
    };

    struct TaskResult
    {
        TaskState state;
        std::string message;
    };

    struct BuildResult
    {
        std::optional<BuildError> error;
        std::vector<NodeID> NodeIDs;
        std::string message;

        [[nodiscard]] bool ok() const noexcept
        {
            return !error.has_value();
        }
    };

    struct ValidationIssue
    {
        ValidationCode code;
        std::vector<NodeID> nodeIDs;
        std::string message;
    };

    struct ValidationReport
    {
        std::vector<ValidationIssue> issues;
        [[nodiscard]] bool ok() const
        {
            return issues.empty();
        }
    };

    enum class NodeState
    {
        Pending, Ready, Running,
        Succeeded, Failed, Skipped, Canceled
    };

    struct NodeResult
    {
        NodeID nodeID;
        NodeState state;
        std::string message;
        std::optional<NodeFailure> failure;
        std::optional<NodeID> blockedBy;
    };

    struct Progress
    {
        std::size_t total{};
        std::size_t pending{};
        std::size_t ready{};
        std::size_t running{};
        std::size_t succeeded{};
        std::size_t failed{};
        std::size_t skipped{};
        std::size_t canceled{};
        std::size_t finished{};
    };

    struct RunOptions
    {
        std::stop_token stopToken;
    };

    enum class RunState
    {
        Succeeded, Failed, Canceled
    };

    struct RunResults
    {
        WorkflowID workflowID;
        RunID runID;
        RunState state;
        std::optional<RunError> error;
        std::string message;
        ValidationReport validation;
        std::vector<NodeResult> nodes;
        std::optional<Progress> progress;
    };
}
