cmake_minimum_required(VERSION 3.20)

project(simple_workflow
    VERSION 0.1.0
    DESCRIPTION "C++20 workflow core"
    LANGUAGES CXX
)

include(GNUInstallDirs)
include(CMakePackageConfigHelpers)

# 当前核心模块全部在头文件中实现。
add_library(simple_workflow INTERFACE)
add_library(simple_workflow::simple_workflow ALIAS simple_workflow)

target_compile_features(simple_workflow INTERFACE cxx_std_20)
target_include_directories(simple_workflow
    INTERFACE
        $<BUILD_INTERFACE:${PROJECT_SOURCE_DIR}/include>
        $<INSTALL_INTERFACE:${CMAKE_INSTALL_INCLUDEDIR}>
)

if (CMAKE_SOURCE_DIR STREQUAL PROJECT_SOURCE_DIR)
    add_executable(workflow_arithmetic examples/arithmetic/main.cpp)
    target_link_libraries(workflow_arithmetic PRIVATE simple_workflow::simple_workflow)
    if (MSVC)
        target_compile_options(workflow_arithmetic PRIVATE /utf-8)
    endif()
    find_package(Python3 3.10 QUIET COMPONENTS Interpreter)
    if (Python3_Interpreter_FOUND)
        add_executable(workflow_study examples/study/main.cpp)
        target_link_libraries(workflow_study PRIVATE simple_workflow::simple_workflow)
        file(TO_CMAKE_PATH "${Python3_EXECUTABLE}" STUDY_PYTHON)
        target_compile_definitions(workflow_study PRIVATE
            STUDY_DIR="${PROJECT_SOURCE_DIR}/examples/study" STUDY_PYTHON="${STUDY_PYTHON}")
        if (MSVC)
            target_compile_options(workflow_study PRIVATE /utf-8 /W4 /permissive-)
        else()
            target_compile_options(workflow_study PRIVATE -Wall -Wextra -Wpedantic)
        endif()
        if (MINGW)
            target_link_options(workflow_study PRIVATE -municode)
        endif()
    else()
        message(STATUS "Python 3.10+ unavailable, skipping workflow_study")
    endif()
endif()

include(CTest)
if (BUILD_TESTING)
    add_executable(workflow_tests tests/core/core_tests.cpp)
    target_link_libraries(workflow_tests PRIVATE simple_workflow::simple_workflow)
    if (MSVC)
        target_compile_options(workflow_tests PRIVATE /W4 /permissive- /utf-8)
    elseif (CMAKE_CXX_COMPILER_ID MATCHES "GNU|Clang")
        target_compile_options(workflow_tests PRIVATE -Wall -Wextra -Wpedantic)
    endif()
    add_test(NAME workflow_core COMMAND workflow_tests)
    if (TARGET workflow_study)
        add_test(NAME study_nodes COMMAND "${Python3_EXECUTABLE}" -I
            "${PROJECT_SOURCE_DIR}/tests/study/test_study.py" $<TARGET_FILE:workflow_study>)
    endif()
    if (TARGET workflow_arithmetic)
        add_test(NAME arithmetic_default COMMAND workflow_arithmetic)
        set_tests_properties(arithmetic_default PROPERTIES PASS_REGULAR_EXPRESSION "answer = 42[\r\n]")
        add_test(NAME arithmetic_fraction COMMAND workflow_arithmetic 5 2 6)
        set_tests_properties(arithmetic_fraction PROPERTIES PASS_REGULAR_EXPRESSION "answer = 3[.]5[\r\n]")
    endif()
endif()

# 将文档作为默认构建目标的输入，确保文档路径和 CMake 工程保持一致。
add_custom_target(simple_workflow_docs ALL
    SOURCES
        "${PROJECT_SOURCE_DIR}/README.md"
        "${PROJECT_SOURCE_DIR}/docs/API.md"
        "${PROJECT_SOURCE_DIR}/docs/ARCHITECTURE.md"
)

# 安装接口目标、CMake package 配置和设计文档。
install(
    TARGETS simple_workflow
    EXPORT simple_workflowTargets
)

# 安装公共头文件。
install(
    DIRECTORY include/
    DESTINATION ${CMAKE_INSTALL_INCLUDEDIR}
    OPTIONAL
)

install(
    FILES
        "${PROJECT_SOURCE_DIR}/README.md"
        "${PROJECT_SOURCE_DIR}/docs/API.md"
        "${PROJECT_SOURCE_DIR}/docs/ARCHITECTURE.md"
    DESTINATION "${CMAKE_INSTALL_DATADIR}/doc/simple_workflow"
)

install(
    EXPORT simple_workflowTargets
    FILE simple_workflowTargets.cmake
    NAMESPACE simple_workflow::
    DESTINATION ${CMAKE_INSTALL_LIBDIR}/cmake/simple_workflow
)

configure_package_config_file(
    "${PROJECT_SOURCE_DIR}/cmake/simple_workflowConfig.cmake.in"
    "${PROJECT_BINARY_DIR}/simple_workflowConfig.cmake"
    INSTALL_DESTINATION ${CMAKE_INSTALL_LIBDIR}/cmake/simple_workflow
)

write_basic_package_version_file(
    "${PROJECT_BINARY_DIR}/simple_workflowConfigVersion.cmake"
    VERSION ${PROJECT_VERSION}
    COMPATIBILITY SameMajorVersion
)

install(
    FILES
        "${PROJECT_BINARY_DIR}/simple_workflowConfig.cmake"
        "${PROJECT_BINARY_DIR}/simple_workflowConfigVersion.cmake"
    DESTINATION ${CMAKE_INSTALL_LIBDIR}/cmake/simple_workflow
)

message(STATUS "simple_workflow ${PROJECT_VERSION}: C++20 workflow core")
