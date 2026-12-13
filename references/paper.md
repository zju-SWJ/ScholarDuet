# 论文、图表与交付

写作时把最关键的对照和反例留在正文。遮住摘要，从引言顺读，问题、符号、证据仍应接得上。方法讲清自身逻辑，实验解释规律，避免逐格念表。引用与 BibTeX 查原始出处。

## 图表从哪里来

项目已有生成器和校验器时，直接用它们。实测值只能由代码读原始 JSON 或 JSONL，均值、差值和区间由同一批记录重算。脚本保留来源和指标口径，缺数据就报缺失。不要手填、凭记忆补数，或把图表里的数反抄成结果文件。纯示意图要能与实测图区分。

新项目可以用 [paper_data.py](../scripts/paper_data.py)。一个表块对应同一评测口径的结果数组。以下只演示格式，实际的 `results.json` 由实验或汇总脚本输出。

```json
[
  {"method":"Reference", "reference":true, "accuracy":95, "loss":0.10},
  {"method":"Baseline", "accuracy":81.2, "loss":0.32},
  {"method":"Proposed", "ours":true, "accuracy":83.4, "loss":0.37}
]
```

在 Git 根目录用 `duet-paper.json` 登记输出、来源和列方向。路径相对仓库根目录。表内按展示精度比较（默认两位，可设 `digits`），`max` 取大、`min` 取小、`none` 不排名。参考行不参评，至少两项可比才加粗，并列一起加粗。绘图数据保留原精度。

```json
{
  "rows.tex": {"source":"results.json","columns":{"accuracy":"max","loss":"min"}},
  "plot.csv": {"source":"results.json","columns":{"accuracy":"none","loss":"none"}}
}
```

在项目根目录运行，`DUET` 为 Skill 的 `scripts` 目录绝对路径。表格用 `\input{rows.tex}` 引入，绘图脚本读同一份 JSON 或它生成的 CSV。

```sh
python3 "$DUET/paper_data.py" --emit rows.tex > rows.tex
python3 "$DUET/paper_data.py" --emit plot.csv > plot.csv
python3 "$DUET/paper_data.py"
```

将登记文件、可共享的来源和生成文件一起纳入 Git。暂存双审与已接入的推送检查会在对应 Git 版本上重算登记项，内容不一致就中止。没有登记文件时跳过。此检查覆盖表行和绘图数据，不验证源实验是否可信、图像是否实际采用了这份数据，或未登记的数字。

## 逐段盲读

先用 `python3 "$DUET/blind_read.py" main.tex --list` 在本地核对段落和图表首次引用。省略 `--list` 后，脚本通过 Antigravity 的 `agy` 新开一个 Gemini 会话，逐段发送获准共享的正文。每段的初读意见写入本地记录后才交出下一段。图表按首次引用随段提供，表格附 LaTeX 和表题，图片用 PyMuPDF 渲染并核对读取记录。排版位置另看 PDF。

适用于常规单文件 LaTeX，按源文件结构从首节顺读。用空行或 `\par` 分段，行间公式随文。图表用独立的 `figure`、`table` 环境和唯一标签，在正文用 `\ref`、`\cref` 等明确引用。图片放在主文件目录内或其子目录，多页图片只读第一页。表格内可用 `\input{rows.tex}` 引入上面登记且能重算的表行，路径相对主文件。其他分文件正文请先展开为单文件。

脚本跳过常规摘要，在 `\bibliography`、`\printbibliography`、`thebibliography`、`\appendix` 或 `appendices` 等标记处停止。自定义宏、条件编译和特殊模板可能影响切分。先在本地确认稿件可共享，预览只显示段首、标签和图片路径。

首次读完整个正文。此后按段落内容和前一段匹配记录。小改只复读改动段和下一段，删除后检查新衔接。图表内容变化从首次引用段算起。单纯换行、空格变化或移动浮动体不触发复读。局部复读另开会话，补入相邻前文，不给旧意见。方法、主张或整体结构改变时加 `--full` 从头盲读。中断后原命令加 `--resume` 在同一会话续读。

加 `--check` 只核对本地覆盖记录。记录在 `~/.cache/scholar-duet/blind/`，无需提交。项目终稿检查调用 `blind_read.check(tex_path)`，缺记录时阻止验收。脚本只确认阅读覆盖，疑问由主 Agent 回看原段和证据后判断。

## 终稿验收

[paper_style.py](../scripts/paper_style.py) 集中维护作者的段落长度、方法名强调和并列最优规则。不同论文只需指明本表的比较组、指标方向和数据来源。改变个人习惯时改共享规则，重新交付的旧稿也用当前规则。

对已正常编译的可信双栏稿运行 `python3 "$DUET/paper_style.py" main.tex --compare-pdf`。它用 pdfLaTeX 在临时目录中输出测量结果，将提取的版面文本与现有 PDF 对照。使用其他引擎可指定 `--engine xelatex` 或 `--engine lualatex`。正式检查失败时按源文件行号定位，不改模板凑行数。

## 版面看成稿

- 一法一行、一指标一列。各块的方法名、顺序和高亮含义一致。本文方法名加粗（数据行用 `"ours": true` 标识），可统一置底、用浅底区分。成绩只看组内排名。图注表题优先一句说清，省去复读图例的内容。
- 双栏普通正文一段讲一个意思。超过 12 行不通过，少于 6 行只提醒，不为凑行扩写。超长时先查论点是否集中、信息是否重复、结论是否超出证据，再精简或重组，避免机械拆段。行间公式混排段落单独复核，图注、列表和单栏附录不套这个限制。留意孤行、整栏空白、公式或列表被拉开、浮动体漂移。图表尽量放在首次引用页或下一页顶部。单栏附录用单栏浮动体。尊重官方字号、行距与页数要求。
- 图优先矢量输出，按实际栏宽检查字号，避免过密标注和重复标题。终稿检查正文页限、匿名信息、未完成标记、引用和编译日志，逐页看截断、重叠和字形。

[paper_layout.py](../scripts/paper_layout.py) 需要 PyMuPDF（`python3 -m pip install pymupdf`）。运行 `python3 "$DUET/paper_layout.py" main.pdf`，单栏加 `--columns 1`。输出各栏最长文本块、最大内部空白和 Type 3 字体提示，位置从页顶以 pt 计。文本块可能合并或拆分段落，页眉页脚也会影响测量。按页码回看渲染页，不凭行数判稿件合格。
