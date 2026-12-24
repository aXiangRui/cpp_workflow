# 学习系统的第一批内置任务

先跑一条真实的学习流程。输入一个知识点，查到课程笔记，按需要生成一句易错提示，再排成一份带例题、自测和答案的 PDF。两个内置条目是演示笔记，可直接替换为获准使用的课程内容。

## 一次运行

在项目根目录执行。以下命令使用 Visual Studio 多配置生成器。单配置 Ninja 的可执行文件直接位于构建目录下。

```powershell
cmake -S . -B build-study -G "Visual Studio 17 2022" -A x64 -DBUILD_TESTING=ON
cmake --build build-study --config Debug
.\build-study\Debug\workflow_study.exe 递归 .\build-study\recursion.pdf
.\build-study\Debug\workflow_study.exe queue .\build-study\queue.pdf
ctest --test-dir build-study -C Debug -R study_nodes --output-on-failure
```

需要 C++20、CMake 3.20+ 和 Python 3.10+。Python 仅使用标准库。生成 PDF 需要 `xelatex` 在 PATH 中，建议使用完整 TeX Live，含 `ctex`、`tcolorbox`、`microtype`、TeX Gyre Heros 和中文字体。可用 `-DPython3_EXECUTABLE=...` 指定解释器。移动源码目录后请重新配置并构建。核心库不依赖 Python 或 TeX。

输出目录须存在，已有同名 PDF 会保留。中间文件位于输出目录下单独创建的临时文件夹，正常返回或抛出异常时清理。使用私人目录存放课程资料。程序返回 0 表示已导出，1 表示参数、文件路径或建图有误，2 表示工作流执行失败。

## 节点与数据

[建图入口](<main.cpp>)每次创建新的 `Context`。边控制执行顺序，键名约定输入和输出。启用模型后，资料节点同时依赖知识库和模型，模型失败会跳过资料生成。

| C++ 节点 | 从 Context 读取 | 写回 Context | 作用 |
|---|---|---|---|
| [KnowledgeBaseTask](<tasks/knowledge_base_task.hpp>) | `topic` 字符串 | `knowledge`，包含条目 ID 和正文 | 在本地目录中按精确 ID 或唯一关键词查一篇笔记 |
| [LLMTask](<tasks/llm_task.hpp>) | `knowledge` | `hint` 字符串 | 调用建图时传入的模型服务，生成一句易错提示 |
| [MaterialTask](<tasks/material_task.hpp>) | `knowledge`、可选 `hint` | `pdf` 文件路径 | 用 [ReviewNotes](<ReviewNotes/review.sty>) 生成讲义，标题下保留条目 ID，页脚显示作者和参与者 |

各节点遵守 `ITask`。要换成其他模型或排版方式，可以在建图时替换 `GenerateHint` 或 `RenderLesson`。当前由 [C++ 服务代码](<services.hpp>)启动 [Python 适配器](<adapter.py>)管理 HTTP、JSON 和 XeLaTeX。等待外部调用期间不能即时取消，HTTP 套接字超时为 30 秒，排版进程限时 60 秒。

## ReviewNotes 期末复习模板

[工作流入口模板](<lesson.tex>)沿用[空白讲义](<ReviewNotes/starter.tex>)的标题、章节、三线框和署名。单条笔记直接排正文，省略独立目录页。每次生成都会读取 [样式](<ReviewNotes/review.sty>)、署名预设和字体图标，无需重新编译 C++。离线版仅显示配置中的作者。启用模型且成功返回提示时，页脚使用 `STUDY_LLM_CREDIT`，未设置时显示模型 ID。可按实际服务填写 [预设键名](<ReviewNotes/ai-presets.json>) 以显示对应图标。

二级标题支持 `## [例题] 看一次入队` 这种标记。可选类型有 `知识点`、`定义`、`例题`、`考点`、`自测`、`答案`、`易错点`、`记忆`、`步骤`、`定理` 和 `证明`。无标记的段落使用知识点框。更改 [模板选项](<ReviewNotes/README.md>) 可以切换紧凑排版和隐藏答案。只有明确标记为 `[答案]` 的区块支持隐藏。

## 添加知识条目

参照[递归](<knowledge/recursion.md>)和[循环队列](<knowledge/queue.md>)，在同一目录新增 UTF-8 编码的 `.md` 文件，文件名去掉后缀即 ID。可直接修改笔记和模板，下一次运行时读取。主题查询区分大小写，正文检索采用连续子串，多个命中时用 ID 精确指定。每篇笔记最多 64 KiB，顶层目录不放其他说明文件。

```markdown
# 栈为什么后进先出？

## [定义] 规则
压栈和弹栈都只操作栈顶。

## [自测] 自己试一试
先压入 2，再压入 7。弹出的第一个数是多少？

## [答案] 对照答案
先弹出 7。此时 2 回到栈顶。
```

当前识别一个一级标题、若干二级标题及正文，每一行排成一段。`$f(3)=6$` 一类的基本算式可直接排版。复杂公式可由开发者在受信任模板中添加。正文与模型提示中的 TeX 控制字符按文本处理，XeLaTeX 关闭 shell escape。模板本身有执行能力，只应使用自己审阅过的模板。

## 可选的大模型提示

默认离线。只有显式使用 `--llm` 时才会把选中笔记的完整正文（包括答案）发给指定服务，用于生成提示。运行前确认有权分享该条目。示例不上传整个知识库、个人答题记录或其他上下文。

提供 OpenAI 兼容的 Chat Completions 完整端点和模型名。下面假设本机已启动兼容服务，请替换为实际设置。远程服务使用 HTTPS。需要密钥时由本地密钥管理工具注入 `STUDY_LLM_KEY`，无需将密钥写入源码、笔记或命令行。

```powershell
$env:STUDY_LLM_URL = 'http://127.0.0.1:8000/v1/chat/completions'
$env:STUDY_LLM_MODEL = 'your-model-name'
.\build-study\Debug\workflow_study.exe recursion .\build-study\recursion-hint.pdf --llm
```

模型服务应返回 `choices[0].message.content` 中的非空短文本，最多 180 个字符。请求不跟随重定向。调用失败会在节点报告中显示原因，移除 `--llm` 可单独运行离线流程。[集成测试](<../../tests/study/test_study.py>)仅访问本机模拟接口，不消耗模型额度。

## 下一批学习节点

[Task 实现清单](<../../docs/TASKS.md>)集中记录开发顺序和验收场景。下一步先接入 SQLite 和 `QuestionRepository`，验证重启后仍能按知识点查题，再实现 `QuizTask` 抽题和 `GradeTask` 评分。
