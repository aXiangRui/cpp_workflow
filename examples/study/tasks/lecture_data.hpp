#pragma once

#include "lecture.hpp"

#include <nlohmann/json.hpp>
#include <algorithm>
#include <stdexcept>

namespace workflow::study::lecture
{
    using Json = nlohmann::json;
    using Pages = decltype(SectionInput::pages);

    // 模型数据只作纯文本使用。错误报告不回显响应正文或提示词。
    inline std::string Text(const Json& value, std::size_t limit = 4800)
    {
        const auto& text = value.get_ref<const std::string&>();
        if (text.size() > limit || text.find_first_not_of(" \t\n\r") == std::string::npos ||
            std::any_of(text.begin(), text.end(), [](unsigned char c) { return c < 32 && c != '\n' && c != '\t' && c != '\r'; }))
            throw std::runtime_error("Invalid or oversized lecture text");
        return text;
    }

    inline const Json& Array(const Json& value, std::size_t limit, const std::string& field)
    {
        if (!value.is_array())
            throw std::runtime_error(field + " 应为数组，实际类型为 " + value.type_name());
        if (value.empty() || value.size() > limit)
            throw std::runtime_error(field + " 实际有 " + std::to_string(value.size()) +
                                     " 项，允许 1 至 " + std::to_string(limit) + " 项");
        return value;
    }

    inline std::size_t Number(const Json& value)
    {
        if (!value.is_number_unsigned() || value == 0 || value > 1000000)
            throw std::runtime_error("Expected positive page, point or section number");
        return value.get<std::size_t>();
    }

    inline Pages CollectPages(const std::vector<Slide>& slides)
    {
        Pages pages;
        for (const auto& slide : slides)
        {
            if (slide.blocks.empty()) continue;
            std::vector<std::string> lines{slide.title};
            for (const auto& block : slide.blocks)
            {
                if (!block.text.empty()) lines.push_back(block.text);
                for (const auto& row : block.rows)
                {
                    std::string text;
                    for (const auto& cell : row) text += (text.empty() ? "" : " ｜ ") + cell;
                    lines.push_back(std::move(text));
                }
                for (const auto& cell : block.shared_cells) lines.push_back("各行共有：" + cell);
            }
            if (lines.size() > 1) pages.emplace(slide.slide_no, std::move(lines));
        }
        if (pages.empty()) throw std::runtime_error("No slide text for lecture planning");
        return pages;
    }

    inline std::string Preview(const std::vector<std::string>& lines, std::size_t limit)
    {
        std::string text;
        for (const auto& line : lines)
        {
            if (!text.empty()) text += ' ';
            text += line;
            if (text.size() > limit)
            {
                std::size_t end = limit;
                while ((static_cast<unsigned char>(text[end]) & 0xC0) == 0x80) --end;
                text.resize(end);
                break;
            }
        }
        return text;
    }

    inline std::size_t Characters(const std::string& text)
    {
        // 序列化后的 UTF-8 按码点计数，与 Python 的 len(text) 一致。
        return std::count_if(text.begin(), text.end(), [](unsigned char c) { return (c & 0xC0) != 0x80; });
    }

    inline std::string WriteInput(const SectionInput& item)
    {
        nlohmann::ordered_json input{{"id", item.id}, {"title", item.title}, {"outline", item.outline}};
        if (item.goal.empty()) input["points"] = item.points;
        else input["goal"] = item.goal;
        for (const auto& [number, lines] : item.pages) input["pages"][std::to_string(number)] = lines;
        return input.dump();
    }
}
