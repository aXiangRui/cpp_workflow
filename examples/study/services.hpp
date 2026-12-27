#pragma once

#include "tasks/knowledge_base_task.hpp"

#include <cerrno>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <iterator>
#include <random>
#include <stdexcept>
#include <string>
#include <string_view>
#include <vector>

#ifdef _WIN32
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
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

        void run(const Knowledge& note, const std::string& mode, const std::string& lecture_key = {}) const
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
            const std::wstring action(mode.begin(), mode.end());
            const wchar_t* args[] = {exe.c_str(), L"-I", module.c_str(), action.c_str(),
                                     folder.c_str(), nullptr};
            // 交互密钥只传给当前文字模型子进程，不修改父进程环境或命令行。
            const bool success = lecture_key.empty() ? _wspawnv(_P_WAIT, python.c_str(), args) == 0 :
                RunModel(python, exe + L" -I " + module + L" " + action + L" " + folder, lecture_key);
#else
            std::string values[] = {python.string(), "-I", script.string(), mode, dir_.string()};
            char* args[] = {values[0].data(), values[1].data(), values[2].data(), values[3].data(), values[4].data(), nullptr};
            pid_t child{};
            std::vector<char*> env;
            auto key = "RENECTOR_SESSION_KEY=" + lecture_key;
            if (!lecture_key.empty())
            {
                for (auto p = environ; *p; ++p)
                    if (!std::string_view(*p).starts_with("RENECTOR_SESSION_KEY=")) env.push_back(*p);
                env.push_back(key.data());
                env.push_back(nullptr);
            }
            if (posix_spawn(&child, python.c_str(), nullptr, nullptr, args, env.empty() ? environ : env.data()) != 0)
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
        const fs::path& directory() const noexcept { return dir_; }

    private:
#ifdef _WIN32
        static bool RunModel(const fs::path& python, std::wstring command, const std::string& token)
        {
            const std::wstring name = L"RENECTOR_SESSION_KEY=";
            std::wstring env;
            // 使用系统环境快照，避免引用 CRT 内部的环境数组。
            auto snapshot = GetEnvironmentStringsW();
            if (!snapshot) throw std::runtime_error("Cannot prepare model environment");
            bool inserted = false;
            for (auto p = snapshot; *p; p += std::wcslen(p) + 1)
            {
                const int order = _wcsnicmp(p, name.c_str(), name.size());
                if (order == 0) continue;
                if (order > 0 && !inserted)
                {
                    env.append(name).append(token.begin(), token.end()).push_back(0);
                    inserted = true;
                }
                env.append(p).push_back(0);
            }
            FreeEnvironmentStringsW(snapshot);
            if (!inserted) env.append(name).append(token.begin(), token.end()).push_back(0);
            STARTUPINFOW startup{};
            startup.cb = sizeof(startup);
            PROCESS_INFORMATION process{};
            const auto started = CreateProcessW(python.c_str(), command.data(), nullptr, nullptr, FALSE,
                                                CREATE_UNICODE_ENVIRONMENT, env.data(), nullptr, &startup, &process);
            SecureZeroMemory(env.data(), env.size() * sizeof(wchar_t));
            if (!started) return false;
            CloseHandle(process.hThread);
            DWORD code{};
            const bool ok = WaitForSingleObject(process.hProcess, INFINITE) == WAIT_OBJECT_0 &&
                            GetExitCodeProcess(process.hProcess, &code) && code == 0;
            CloseHandle(process.hProcess);
            return ok;
        }
#endif
        fs::path dir_;
    };

    inline std::string GenerateHint(const Knowledge& note, const fs::path& workDir, const std::string& mode)
    {
        AdapterCall call(workDir);
        call.run(note, mode);
        return call.read("hint.txt");
    }

    inline fs::path RenderLesson(const AdapterCall& call, const Knowledge& note, const std::string& hint,
                                 const fs::path& output, bool slides, bool quick, bool book = false,
                                 const fs::path& report = {})
    {
        if (slides) call.write("slides.flag", "1");
        call.write("hint.txt", hint);
        call.run(note, book ? "session-pdf" : quick ? "quick-pdf" : "pdf");
        // 先在临时目录完成排版，再发布文件。只撤销本次新建的报告。
        if (!fs::is_regular_file(call.pdf()) || !fs::file_size(call.pdf()))
            throw std::runtime_error("Missing PDF output");
        const bool web = book && output.parent_path().filename().u8string().starts_with(u8"renector-web-");
        if (!report.empty())
        {
            if (web) std::cout << "第 4 个子步骤 [report]\n" << std::flush;
            fs::copy_file(call.directory() / "review.txt", report);
        }
        try
        {
            if (web) std::cout << "第 " << (report.empty() ? 4 : 5) << " 个子步骤 [publish]\n" << std::flush;
            fs::copy_file(call.pdf(), output);
        }
        catch (...)
        {
            std::error_code ignored;
            if (!report.empty()) fs::remove(report, ignored);
            throw;
        }
        return output;
    }

    inline fs::path RenderLesson(const Knowledge& note, const std::string& hint, const fs::path& output,
                                 bool slides = false, bool quick = false)
    {
        return RenderLesson(AdapterCall(output.parent_path()), note, hint, output, slides, quick);
    }
}
