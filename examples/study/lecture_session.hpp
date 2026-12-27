#pragma once

#include "services.hpp"
#include "tasks/lecture.hpp"

#include <algorithm>
#include <iostream>
#ifdef _WIN32
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#else
#include <termios.h>
#include <unistd.h>
#endif

namespace workflow::study
{
    inline std::string ReadLectureKey()
    {
        std::cout << "API Key（仅输入一次，留空取消）> " << std::flush;
        std::string key;
#ifdef _WIN32
        DWORD mode{};
        const auto input = GetStdHandle(STD_INPUT_HANDLE);
        if (GetConsoleMode(input, &mode))
        {
            wchar_t buffer[4096]{};
            DWORD count{};
            if (!SetConsoleMode(input, mode & ~ENABLE_ECHO_INPUT)) throw std::runtime_error("Cannot hide console input");
            const bool ok = ReadConsoleW(input, buffer, 4096, &count, nullptr);
            SetConsoleMode(input, mode);
            if (!ok || count == 4096) throw std::runtime_error("Cannot read key");
            for (DWORD i = 0; i < count; ++i) key += buffer[i] < 128 ? static_cast<char>(buffer[i]) : '\0';
            SecureZeroMemory(buffer, sizeof buffer);
        }
        else std::getline(std::cin, key);
#else
        if (isatty(STDIN_FILENO))
        {
            termios original{};
            if (tcgetattr(STDIN_FILENO, &original) != 0) throw std::runtime_error("Cannot read console mode");
            auto hidden = original;
            hidden.c_lflag &= ~ECHO;
            if (tcsetattr(STDIN_FILENO, TCSANOW, &hidden) != 0) throw std::runtime_error("Cannot hide console input");
            std::getline(std::cin, key);
            tcsetattr(STDIN_FILENO, TCSANOW, &original);
        }
        else std::getline(std::cin, key);
#endif
        std::cout << '\n' << std::flush;
        const auto first = key.find_first_not_of(" \t\r\n");
        if (first == std::string::npos) throw std::runtime_error("已取消，未发送文字请求。");
        key = key.substr(first, key.find_last_not_of(" \t\r\n") - first + 1);
        if (key.size() > 4096 || std::any_of(key.begin(), key.end(), [](unsigned char c) { return c < 33 || c > 126; }))
            throw std::runtime_error("密钥含无效字符，请检查后重试。");
        return key;
    }

    // 本次执行独占工作目录和内存中的密钥。规划和逐节编写共用一份会话。
    class LectureSession
    {
    public:
        explicit LectureSession(const fs::path& input) : work_(input.parent_path())
        {
            const auto path = input.u8string();
            source_.assign(path.begin(), path.end());
        }

        std::shared_ptr<LectureService> Service(bool teaching = false)
        {
            auto service = std::make_shared<LectureService>();
            service->prepare = [this, teaching](std::size_t pages, std::size_t plans, std::size_t refinements, bool review)
            {
                work_.run({{}, source_}, "session-prepare");
                std::cout << "将发送 " << pages << (teaching ? " 页的可见文字、表格和图页标题。教学规划 " :
                                                               " 页正文与表格的摘录和分节内容。规划 ") << plans << " 次，";
                if (refinements) std::cout << "规划复核最多 " << refinements << " 次，";
                if (review) std::cout << (teaching ? "审阅每节最多 1 次（发送本节材料及初稿，校验后可局部修订），" :
                                                     "正文审核每节最多 1 次（发送本节材料及初稿），");
                std::cout << "编写每节 1 次，合计最多 " << plans + refinements + pages * (review ? 2 : 1)
                          << " 次文字请求，每次可能计费。\n"
                          << "已校验的规划和小节暂存在本机，导出成功后清除。\n" << std::flush;
            };
            service->generate = [this](const std::string& mode, const std::string& request)
            {
                const auto action = "session-" + mode;
                work_.run({{}, request}, action, key_);
                if (work_.read("status.txt") == "key")
                {
                    if (work_.directory().parent_path().filename().u8string().starts_with(u8"renector-web-"))
                        std::cout << "第 1 个子步骤 [authorize]\n" << std::flush;
                    key_ = ReadLectureKey();
                    work_.write("authorized.flag", "1");
                    work_.run({{}, request}, action, key_);
                }
                if (work_.read("status.txt") != "ready") throw std::runtime_error("No lecture response");
                return work_.read("hint.txt");
            };
            service->accept = [this] { work_.run({}, "session-accept"); };
            return service;
        }

        void Finish()
        {
            try { work_.run({}, "session-finish"); }
            catch (const std::exception&) { std::cerr << "PDF 已导出，未能清除本机讲义进度。\n"; }
        }

    private:
        AdapterCall work_;
        std::string source_;
        std::string key_;
    };
}
