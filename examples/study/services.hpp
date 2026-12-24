#pragma once

#include "tasks/knowledge_base_task.hpp"

#include <cerrno>
#include <filesystem>
#include <fstream>
#include <iterator>
#include <random>
#include <stdexcept>
#include <string>

#ifdef _WIN32
#include <process.h>
#else
#include <spawn.h>
#include <sys/wait.h>
extern char** environ;
#endif

namespace workflow::study
{
    namespace fs = std::filesystem;
    inline const fs::path assets = fs::path(u8"" STUDY_DIR);

    // 每次调用使用独立目录，资料和模型返回值不放在命令行中。
    class AdapterCall
    {
    public:
        explicit AdapterCall(const fs::path& root)
        {
            std::random_device random;
            for (int i = 0; i < 10; ++i)
            {
                dir_ = root / ("workflow-study-" + std::to_string(random()) + "-" + std::to_string(random()));
                if (fs::create_directory(dir_))
                {
#ifndef _WIN32
                    fs::permissions(dir_, fs::perms::owner_all);
#endif
                    return;
                }
            }
            throw std::runtime_error("Cannot create a temporary study directory");
        }

        AdapterCall(const AdapterCall&) = delete;
        AdapterCall& operator=(const AdapterCall&) = delete;
        ~AdapterCall()
        {
            std::error_code ignored;
            fs::remove_all(dir_, ignored);
        }

        void write(const char* name, const std::string& text) const
        {
            std::ofstream file(dir_ / name, std::ios::binary);
            file.exceptions(std::ios::badbit | std::ios::failbit);
            file << text;
            file.close();
        }

        std::string read(const char* name) const
        {
            std::ifstream file(dir_ / name, std::ios::binary);
            if (!file) throw std::runtime_error("Study adapter produced no result");
            return {std::istreambuf_iterator<char>{file}, {}};
        }

        void run(const Knowledge& note, bool useModel) const
        {
            write("note.md", note.text);
            write("source.txt", note.id);
            const fs::path python = fs::path(u8"" STUDY_PYTHON);
            const fs::path script = assets / "adapter.py";
            // 直接传递参数，不经过 cmd 或 shell。
#ifdef _WIN32
            const auto exe = L"\"" + python.wstring() + L"\"";
            const auto module = L"\"" + script.wstring() + L"\"";
            const auto folder = L"\"" + dir_.wstring() + L"\"";
            const wchar_t* args[] = {exe.c_str(), L"-I", module.c_str(), useModel ? L"llm" : L"pdf",
                                     folder.c_str(), nullptr};
            const bool success = _wspawnv(_P_WAIT, python.c_str(), args) == 0;
#else
            std::string values[] = {python.string(), "-I", script.string(), useModel ? "llm" : "pdf", dir_.string()};
            char* args[] = {values[0].data(), values[1].data(), values[2].data(), values[3].data(), values[4].data(), nullptr};
            pid_t child{};
            if (posix_spawn(&child, python.c_str(), nullptr, nullptr, args, environ) != 0)
                throw std::runtime_error("Cannot start Python");
            int status{};
            pid_t done;
            do { done = waitpid(child, &status, 0); } while (done < 0 && errno == EINTR);
            const bool success = done == child && WIFEXITED(status) && WEXITSTATUS(status) == 0;
#endif
            if (!success)
                throw std::runtime_error(fs::exists(dir_ / "error.txt") ? read("error.txt") : "Cannot run study adapter");
        }

        fs::path pdf() const { return dir_ / "lesson.pdf"; }

    private:
        fs::path dir_;
    };

    inline std::string GenerateHint(const Knowledge& note, const fs::path& workDir)
    {
        AdapterCall call(workDir);
        call.run(note, true);
        return call.read("hint.txt");
    }

    inline fs::path RenderLesson(const Knowledge& note, const std::string& hint, const fs::path& output)
    {
        AdapterCall call(output.parent_path());
        call.write("hint.txt", hint);
        call.run(note, false);
        fs::copy_file(call.pdf(), output); // 目标已存在时拒绝覆盖。
        return output;
    }
}
