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
        option(WORKFLOW_STUDY_NATIVE "Build study SQLite, libcurl and JSON dependencies" OFF)
        if (WORKFLOW_STUDY_NATIVE)
            enable_language(C)
            include(cmake/StudyDependencies.cmake)
            target_link_libraries(workflow_study PRIVATE workflow_study_deps)
        endif()
        option(WORKFLOW_STUDY_SLIDES "Read PowerPoint presentations in workflow_study" ${WORKFLOW_STUDY_NATIVE})
        if (WORKFLOW_STUDY_SLIDES)
            enable_language(C)
            include(cmake/StudySlides.cmake)
            target_sources(workflow_study PRIVATE examples/study/tasks/document_import_task.cpp)
            target_link_libraries(workflow_study PRIVATE AsposeSlidesFoss::AsposeSlidesFoss miniz::miniz)
            target_compile_definitions(workflow_study PRIVATE WORKFLOW_STUDY_SLIDES=1)
            # 旧的离线课件构建无须额外下载依赖。只在本地有 JSON 头文件时启用整章编写。
            set(_study_json "${PROJECT_SOURCE_DIR}/.deps/json-3.12.0")
            if (EXISTS "${_study_json}/nlohmann/json.hpp")
                target_include_directories(workflow_study SYSTEM PRIVATE "${_study_json}")
                target_compile_definitions(workflow_study PRIVATE WORKFLOW_STUDY_LECTURE=1)
                target_sources(workflow_study PRIVATE examples/study/tasks/lecture.cpp)
            endif()
        endif()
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
    elseif (WORKFLOW_STUDY_NATIVE OR WORKFLOW_STUDY_SLIDES)
        message(FATAL_ERROR "The study application needs Python 3.10+.")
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
    add_executable(iteration_tests tests/core/iteration_tests.cpp)
    target_link_libraries(iteration_tests PRIVATE simple_workflow::simple_workflow)
    if (MSVC)
        target_compile_options(iteration_tests PRIVATE /W4 /permissive- /utf-8)
    else()
        target_compile_options(iteration_tests PRIVATE -Wall -Wextra -Wpedantic)
    endif()
    add_test(NAME workflow_iteration COMMAND iteration_tests)
    if (TARGET workflow_study)
        add_test(NAME study_nodes COMMAND "${Python3_EXECUTABLE}" -I
            "${PROJECT_SOURCE_DIR}/tests/study/test_study.py" $<TARGET_FILE:workflow_study>)
        add_test(NAME study_diagram COMMAND "${Python3_EXECUTABLE}" -I -B
            "${PROJECT_SOURCE_DIR}/tests/study/test_diagram.py")
        if (WORKFLOW_STUDY_SLIDES)
            add_test(NAME study_slide_images COMMAND "${Python3_EXECUTABLE}" -I -B
                "${PROJECT_SOURCE_DIR}/tests/study/test_slide_images.py")
            add_test(NAME study_slide_crops COMMAND "${Python3_EXECUTABLE}" -I -B
                "${PROJECT_SOURCE_DIR}/tests/study/test_slide_crops.py")
            add_test(NAME study_slide_render COMMAND "${Python3_EXECUTABLE}" -I -B
                "${PROJECT_SOURCE_DIR}/tests/study/test_slide_render.py")
            add_test(NAME study_image_pipeline COMMAND "${Python3_EXECUTABLE}" -I -B
                "${PROJECT_SOURCE_DIR}/tests/study/test_image_pipeline.py" $<TARGET_FILE:workflow_study>)
            add_test(NAME study_slides COMMAND "${Python3_EXECUTABLE}" -I
                "${PROJECT_SOURCE_DIR}/tests/study/test_slides.py" $<TARGET_FILE:workflow_study>)
            if (EXISTS "${_study_json}/nlohmann/json.hpp")
                set_tests_properties(study_slides study_image_pipeline PROPERTIES ENVIRONMENT "STUDY_TEST_LECTURE=1")
                add_test(NAME study_teaching_layout COMMAND "${Python3_EXECUTABLE}" -I -B
                    "${PROJECT_SOURCE_DIR}/tests/study/test_teaching_layout.py")
                add_test(NAME study_teaching COMMAND "${Python3_EXECUTABLE}" -I -B
                    "${PROJECT_SOURCE_DIR}/tests/study/test_teaching.py" $<TARGET_FILE:workflow_study>)
                add_test(NAME study_recovery COMMAND "${Python3_EXECUTABLE}" -I -B
                    "${PROJECT_SOURCE_DIR}/tests/study/test_recovery.py" $<TARGET_FILE:workflow_study>)
            endif()
        endif()
        if (TARGET workflow_study_deps)
            add_executable(study_native_test tests/study/native_test.cpp)
            target_link_libraries(study_native_test PRIVATE workflow_study_deps)
            if (MSVC)
                target_compile_options(study_native_test PRIVATE /utf-8 /W4 /permissive-)
            endif()
            add_test(NAME study_native COMMAND "${Python3_EXECUTABLE}" -I
                "${PROJECT_SOURCE_DIR}/tests/study/test_native.py" $<TARGET_FILE:study_native_test>)
        endif()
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
