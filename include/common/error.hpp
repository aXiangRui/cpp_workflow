#pragma once

namespace workflow
{
    enum class BuildError
    {
        invalid_node, duplicate_node,
        missing_source, missing_target,
        self_loop, duplicate_edge
    };

    enum class ValidationCode
    {
        empty_graph, invalid_node,
        invalid_endpoint, self_loop,
        duplicate_edge, cycle_detected
    };

    enum class NodeFailure
    {
        reported, exception
    };

    enum class RunError
    {
        invalid_graph, scheduler_error,
        task_failed
    };
}
