# 期末复习资料 LaTeX 模板

这是一个面向多门理工科课程的复习资料模板，采用白底三线表格款式，目标是兼顾 A4 打印和电脑阅读。

## 编译

空白讲义使用 XeLaTeX 编译。自动生成学习资料请参阅[工作流说明](<../README.md>)。

```text
latexmk -xelatex starter.tex
```

也可在本目录反复运行 `xelatex starter.tex`，直到目录页码稳定。首次编译较长的目录时，可能需要三遍。用 `xelatex ai-preview.tex` 可生成署名对照页。

如果考前需要压缩版面，可以把主文件中的

```latex
\usepackage{review}
```

改成：

```latex
\usepackage[compact]{review}
```

紧凑模式会缩小页边距、段落间距和列表间距，但不改变知识点框的内容结构。

## 字体

在当前 Windows 电脑上，如果已安装思源黑体，模板会优先使用思源黑体常规和粗体；生成 PDF 时只嵌入实际用到的字形子集，因此不会把整套字体文件写进 PDF。换到没有该字体的设备重新编译时，会自动回退到 `ctex` 的默认字体。已经生成的 PDF 可以直接在其他设备打开，不要求对方安装思源黑体。

英文和数字使用 TeX Gyre Heros，缩放比例为 0.94。数学公式保留数学字体，代码保留等宽字体。易错点标题和边线使用深红色 `#B71C1C`。旧章节中的 `ReviewMagenta` 仍可使用，显示为同一深红色。

## 工作流与页脚署名

左下角显示参与者和作者，页码靠右。`ai-preview.pdf` 展示 24 个预设和对应键名。空白模板只显示 Renéctor。两份示例讲义选用 ChatGPT。工作流按实际参与情况填入名称，可单独选择模型、助手或工具。

`\ReviewWordmark` 使用 11 pt [Parisienne](https://fonts.google.com/specimen/Parisienne) 手写体显示作者字标，颜色为 `#007FFF`。AI 名称保留 9 pt。字体和 [SIL OFL 1.1 许可](assets/fonts/Parisienne-OFL.txt) 随模板提供，无需安装。若缺少字体文件，模板将提示并回退到粗斜体。`\ReviewAuthorName` 仅输出纯文本名称，供 PDF 元数据使用。

在 `\usepackage{review}` 后、`\begin{document}` 前设置署名。每次调用 `\ReviewAI` 都会替换上次的名单，并恢复自动选图。

```latex
\ReviewAuthor{Renéctor}
\ReviewAI{deepseek,claude,qwen}
% \ReviewModelID{model-v1,model-v2} % 可选，换成实际调用的版本号
```

- 单个模型用 `\ReviewAI{ChatGPT}`。多个参与者用英文逗号分隔，按首次出现的顺序显示并去重。键名和显示名称不区分英文大小写，支持 `智谱`、`通义千问` 等别名。
- `\ReviewAI{}` 只显示作者。未收录的名称或缺失的图标自动回退为文字。需要隐藏图标时，在选好名单后加 `\ReviewAILogo{}`。单个参与者可用 `\ReviewAILogo{assets/logos/custom.pdf}` 指定图标。
- `\ReviewAuthor` 写入 PDF 作者字段。参与者和可选的 `\ReviewModelID` 写入 PDF 关键词。模型版本不会出现在页脚，生成时间由编译器写入。不要在元数据中填写凭据。
- 保留了旧的书本样式，使用 `\renewcommand{\reviewfooterlogo}{\reviewbooklogo}` 可将整个左侧署名换成书本图标。

### 调用示例

`ai-presets.json` 中的 `presets` 按键名索引，每项包含 `name`、`logo` 和可选的 `aliases`。工作流可以直接从字典选择已知键名。以下 Python 代码生成一行 LaTeX，替换空白模板中的 `\ReviewAI{}`。

```python
import json
from pathlib import Path

config = json.loads(Path('ai-presets.json').read_text(encoding='utf-8'))
participants = ['deepseek', 'claude']  # 使用本次任务的实际参与者
keys = list(dict.fromkeys(key.lower() for key in participants))
unknown = set(keys) - config['presets'].keys()
if unknown:
    raise ValueError(unknown)
line = r'\ReviewAI{' + ','.join(keys) + '}'
```

### 扩展预设

日常编译时保留样式文件、`ai-presets.def` 和完整的 `assets/` 目录，无需联网或运行 Python。新增预设时，把单色矢量 PDF 放入图标目录，编辑 `ai-presets.json` 并运行 `python build-presets.py` 更新 `ai-presets.def`。如需在对照页展示新条目，在 `ai-preview.tex` 增加相应的 `\rowdemo{键名}`。

图标来自 [LobeHub Icons 1.107.0](https://cdn.jsdelivr.net/npm/@lobehub/icons-static-svg@1.107.0/icons/)，随附 [MIT 许可与来源说明](assets/logos/LICENSE.txt)。ChatGPT、GLM 和 Llama 分别采用 OpenAI、智谱和 Meta 的标志。旧版 `\reviewopenailogo` 绘图参考 [Simple Icons](https://cdn.jsdelivr.net/npm/simple-icons@13.21.0/icons/openai.svg)。

## 目前提供的环境

- `knowledgebox`：知识点总结
- `definitionbox`：定义、条件和结论
- `exambox`：考点
- `mistakebox`：易错点
- `memorybox`：一句话记忆
- `examplebox`：例题
- `algorithmbox`：算法步骤
- `comparisonbox`：短对比表，表题与表格保持同页，三条横线由表格自身绘制
- `reviewnote`：紧邻表格的说明或步骤，只显示彩色标题和黑色正文
- `theorembox`：定理、性质或结论
- `proofbox`：证明思路或推导说明
- `answerbox`：自测题参考答案

使用方式：

```latex
\begin{exambox}
这里写考点。
\end{exambox}
```

## 表格与后续说明

含有 `booktabs` 三线的表格放进 `comparisonbox`。紧接着的步骤用 `reviewnote`，两段之间只留表格底线。标题默认用青绿色，也可以指定 `[ReviewBlue]` 或 `[ReviewRed]`。

```latex
\begin{comparisonbox}[策略对比]
  \begin{tabular*}{\linewidth}{@{\extracolsep{\fill}}ll@{}}
    \toprule
    策略 & 信道忙时的动作 \\
    \midrule
    1-坚持 & 持续侦听 \\
    非坚持 & 随机等待后再侦听 \\
    \bottomrule
  \end{tabular*}
\end{comparisonbox}

\begin{reviewnote}{发送流程}
  先侦听信道，再按所选策略决定发送时机。
\end{reviewnote}
```

## 文件结构

```text
ReviewNotes/
├── starter.tex
├── review.sty
├── ai-presets.json
├── ai-presets.def
├── build-presets.py
├── ai-preview.tex
├── assets/fonts/
├── assets/logos/
└── README.md
```

手写讲义可以复制 `starter.tex`，再按章节填写。自动生成时，项目使用上级目录的 `lesson.tex` 填入标题、知识条目和正文。

## 更换课程信息

在空白讲义的导言区修改课程、日期和标题。

```latex
\newcommand{\ReviewCourse}{机器学习}
\newcommand{\ReviewDate}{\today}
\newcommand{\ReviewTitle}{期末复习资料}
```

## 双栏冲刺版

如果内容较多、需要考前压缩版面，可以在目录之后取消这一行注释：

```latex
\reviewtwocolumn
```

恢复单栏可以使用：

```latex
\reviewonecolumn
```

## 隐藏自测题答案

默认情况下，`answerbox` 会显示参考答案。如果要生成只保留题目、不显示答案的版本，把样式引用改成：

```latex
\usepackage[noanswers]{review}
```

这样可以在不修改章节内容的情况下生成“自测版”PDF；恢复为 `\usepackage{review}` 即可重新显示答案。
