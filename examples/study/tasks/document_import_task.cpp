#include "document_import_task.hpp"

#include <Aspose/Slides/Foss/_internal/pptx/slide_part.h>
#include <miniz.h>
#include <pugixml.hpp>

#include <algorithm>
#include <cctype>
#include <fstream>
#include <memory>
#include <stdexcept>
#include <string_view>
#include <unordered_set>

namespace workflow::study
{
    namespace
    {
        namespace opc = Aspose::Slides::Foss::Internal::opc;
        using Aspose::Slides::Foss::Internal::pptx::SlidePart;
        constexpr std::size_t mib = 1024 * 1024;

        // 从同一份内存快照读取必要的 XML，避免解压媒体、宏和嵌入对象。
        opc::InMemoryOpcPackage ReadPackage(const std::filesystem::path& path, std::stop_token token)
        {
            std::ifstream file(path, std::ios::binary | std::ios::ate);
            const std::streamoff size = file.tellg();
            if (size <= 0 || size > static_cast<std::streamoff>(128 * mib))
                throw std::runtime_error("Cannot read PPTX or file exceeds 128 MiB");
            std::vector<char> bytes(static_cast<std::size_t>(size));
            if (!file.seekg(0).read(bytes.data(), static_cast<std::streamsize>(bytes.size())))
                throw std::runtime_error("Cannot read PPTX");

            mz_zip_archive zip{};
            if (!mz_zip_reader_init_mem(&zip, bytes.data(), bytes.size(), 0))
                throw std::runtime_error("Invalid or encrypted PPTX");
            std::unique_ptr<mz_zip_archive, decltype(&mz_zip_reader_end)> guard(&zip, mz_zip_reader_end);
            auto package = opc::InMemoryOpcPackage::create_new();
            const auto count = mz_zip_reader_get_num_files(&zip);
            if (count > 20000) throw std::runtime_error("Too many PPTX entries");
            std::size_t remaining = 64 * mib;
            for (mz_uint i = 0; i < count && !token.stop_requested(); ++i)
            {
                mz_zip_archive_file_stat info{};
                if (!mz_zip_reader_file_stat(&zip, i, &info)) throw std::runtime_error("Bad PPTX directory");
                const std::string_view name(info.m_filename);
                if (name != "ppt/presentation.xml" && name != "ppt/_rels/presentation.xml.rels" &&
                    !(name.starts_with("ppt/slides/") && name.ends_with(".xml"))) continue;
                if (info.m_uncomp_size > 8 * mib || info.m_uncomp_size > remaining || package.has_part(name))
                    throw std::runtime_error("Oversized or duplicate PPTX part");
                std::vector<std::uint8_t> xml(static_cast<std::size_t>(info.m_uncomp_size));
                if (xml.empty() || !mz_zip_reader_extract_to_mem(&zip, i, xml.data(), xml.size(), 0))
                    throw std::runtime_error("Cannot extract PPTX part");
                remaining -= xml.size();
                package.set_part(name, std::move(xml));
            }
            return package;
        }

        std::string Paragraph(pugi::xml_node paragraph)
        {
            std::string text;
            for (const auto run : paragraph.children())
            {
                if (std::string_view(run.name()) == "a:br") text += ' ';
                else text += run.child_value("a:t");
            }
            for (auto& ch : text)
                if (static_cast<unsigned char>(ch) < 32) ch = ' ';
            const auto first = text.find_first_not_of(' ');
            return first == std::string::npos ? "" : text.substr(first, text.find_last_not_of(' ') - first + 1);
        }

        void ReadTable(pugi::xml_node table, Slide& slide)
        {
            SlideBlock block;
            block.header = table.child("a:tblPr").attribute("firstRow").as_bool();
            const auto rows = table.children("a:tr");
            const auto height = std::distance(rows.begin(), rows.end());
            std::unordered_set<std::size_t> shared;
            bool first = true;
            for (const auto row : table.children("a:tr"))
            {
                std::vector<std::string> cells;
                bool has_text = false;
                std::size_t column = 0;
                for (const auto cell : row.children("a:tc"))
                {
                    const auto index = column++;
                    std::string value;
                    for (const auto paragraph : cell.child("a:txBody").children("a:p"))
                    {
                        if (!value.empty()) value += ' ';
                        value += Paragraph(paragraph);
                    }
                    // 纵跨全表的文字是各行的共同说明，提到表后，避免误归给第一行。
                    if (first && height > 1 && cell.attribute("rowSpan").as_int() == height && !value.empty())
                    {
                        shared.insert(index);
                        block.shared_cells.push_back(std::move(value));
                        block.header = false;
                        continue;
                    }
                    if (shared.contains(index) && value.empty()) continue;
                    has_text |= !value.empty();
                    cells.push_back(std::move(value));
                }
                if (has_text) block.rows.push_back(std::move(cells));
                first = false;
            }
            if (!block.rows.empty() || !block.shared_cells.empty()) slide.blocks.push_back(std::move(block));
        }

        void ReadShapes(pugi::xml_node tree, Slide& slide, double height, int depth = 0)
        {
            if (depth > 32) throw std::runtime_error("PPTX group nesting exceeds limit");
            for (const auto shape : tree.children())
            {
                const std::string_view tag(shape.name());
                if (shape.first_child().child("p:cNvPr").attribute("hidden").as_bool()) continue;
                if (tag == "p:grpSp") ReadShapes(shape, slide, height, depth + 1);
                else if (tag == "p:graphicFrame")
                {
                    auto table = shape.child("a:graphic").child("a:graphicData").child("a:tbl");
                    if (table) ReadTable(table, slide);
                    else slide.needs_review = true;
                }
                else if (tag == "p:pic" || tag == "mc:AlternateContent") slide.needs_review = true;
                else if (tag == "p:sp")
                {
                    const auto ph = shape.child("p:nvSpPr").child("p:nvPr").child("p:ph");
                    const std::string_view type(ph.attribute("type").value());
                    if (type == "dt" || type == "sldNum" || type == "ftr" || type == "hdr") continue;
                    const auto body = shape.child("p:txBody");
                    const auto top = shape.child("p:spPr").child("a:xfrm").child("a:off").attribute("y");
                    const auto size = body.child("a:p").child("a:r").child("a:rPr").attribute("sz").as_int();
                    const bool banner = !depth && !ph && top && height > 0 && top.as_double() < height * 0.15 &&
                                        size >= 3000 && !body.child("a:p").next_sibling("a:p");
                    std::vector<SlideBlock> lines;
                    for (const auto paragraph : body.children("a:p"))
                    {
                        auto line = Paragraph(paragraph);
                        if (line.empty()) continue;
                        if (slide.title.empty() && (type == "title" || type == "ctrTitle" || (banner && line.size() <= 180)))
                            slide.title = std::move(line);
                        else
                        {
                            auto& block = lines.emplace_back();
                            block.text = std::move(line);
                            block.level = paragraph.child("a:pPr").attribute("lvl").as_uint();
                        }
                    }
                    // 竖排缩写常被拆成每行一个字母，先在同一文本框内还原，再去重。
                    if (lines.size() >= 3 && std::all_of(lines.begin(), lines.end(), [](const SlideBlock& line) {
                            return line.text.size() == 1 && std::isalpha(static_cast<unsigned char>(line.text[0]));
                        }))
                    {
                        for (std::size_t i = 1; i < lines.size(); ++i) lines.front().text += lines[i].text;
                        lines.resize(1);
                    }
                    for (auto& line : lines) slide.blocks.push_back(std::move(line));
                }
            }
        }
    }

    TaskResult DocumentImportTask::run(Context& ctx, const TaskRequest& request) const
    {
        if (request.stop_token.stop_requested()) return {TaskState::canceled, {}};
        const auto& path = ctx.get<std::filesystem::path>("input_path");
        auto extension = path.extension().u8string();
        for (auto& ch : extension) ch = static_cast<char8_t>(std::tolower(static_cast<unsigned char>(ch)));
        if (extension != u8".pptx") return {TaskState::failed, "Save the presentation as .pptx first"};
        if (!std::filesystem::is_regular_file(path)) return {TaskState::failed, "Missing PPTX file"};
        auto package = ReadPackage(path, request.stop_token);
        if (request.stop_token.stop_requested()) return {TaskState::canceled, {}};
        const auto xml = package.get_part("ppt/presentation.xml");
        pugi::xml_document doc;
        if (!xml || !doc.load_buffer(xml->data(), xml->size())) return {TaskState::failed, "Invalid presentation XML"};
        const opc::RelationshipsManager rels(package, "ppt/presentation.xml");
        const auto height = doc.document_element().child("p:sldSz").attribute("cy").as_double();
        std::vector<Slide> slides;
        std::unordered_set<std::string> seen;
        std::size_t index = 0;
        // 文件名的数字不代表播放顺序，隐藏页仍占用原始页码。
        for (const auto item : doc.document_element().child("p:sldIdLst").children("p:sldId"))
        {
            if (request.stop_token.stop_requested()) return {TaskState::canceled, {}};
            if (++index > 1000) return {TaskState::failed, "Too many slides"};
            const auto rel = rels.get_relationship(item.attribute("r:id").value());
            if (!rel || rel->type != opc::rel_types::kSlide || rel->target_mode == "External")
                return {TaskState::failed, "Invalid slide relationship"};
            const auto name = rel->target.starts_with('/') ? rel->target.substr(1) : "ppt/" + rel->target;
            if (!name.starts_with("ppt/slides/") || !package.has_part(name) || !seen.insert(name).second)
                return {TaskState::failed, "Missing or duplicate slide"};
            const SlidePart part(package, name);
            const auto root = part.root();
            if (!root.attribute("show").as_bool(true)) continue;
            Slide slide;
            slide.slide_no = index;
            ReadShapes(root.child("p:cSld").child("p:spTree"), slide, height);
            slides.push_back(std::move(slide));
        }
        if ((!allow_images_ || slides.empty()) && std::none_of(slides.begin(), slides.end(), [](const Slide& s) {
                return !s.title.empty() || !s.blocks.empty();
            })) return {TaskState::failed, "No readable text on visible slides. Image-only slides require OCR"};
        ctx.set("documents", std::move(slides));
        return {TaskState::succeeded, {}};
    }
}
