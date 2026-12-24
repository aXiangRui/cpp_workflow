#pragma once

#include "common/type.hpp"

namespace workflow
{
    struct Edge
    {
        NodeID from;
        NodeID to;
    };
}
