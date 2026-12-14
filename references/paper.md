# 论文、图表与交付

## 研究记录

沿用项目的记录分工，事实只写一处，其他地方链接过去。没有专门文件时，一条项目笔记就够了。

- 实验日志保留结果文件、代码版本、评测范围和复核方法。事后发现的反例也记在这里，注明事后分析。
- 研究判断只在取舍变化时更新。保留原判断、改变它的证据、现在能说到哪里，以及什么结果值得重开。
- 交接注明当前版本、未完成的核验和已约定的下一步。历史验收和旧计划不能授权新操作。

例如[示例论文](../examples/paper/main.tex)的结果可记为「按[原始计数](../examples/paper/results.json)复算，排除解析失败样本会反转排名。主比较按预先约定的全量分母，解析失败原因尚未核实。」不必再抄整张表。

[运行示例](../examples/demo.sh)展示文献记录、制表、结论核对、盲读预览和错误拦截。可选参数 `--bib` 联网取条目，`--layout` 检查实排。改造时优先复用项目的生成器和校验器。

## 历史实验回查

Agent 先把已确认的问题写成一个能复现错误的最小输入。按实验记录找到当时的版本和配置，查调用方，也按指标、数据字段和边界条件找独立实现。给候选实现跑同一个反例和正常样例。代码有缺陷和某次实验触发了缺陷，分别取证。

例如规定没有有效样本就应报错，旧判断在两个计数都为零时漏报。在 Git 项目根目录用修复前的表达式找改名副本，查旧版本时加 `--rev 提交号`。

```sh
python3 "$DUET/similar.py" 'total > 0 and accepted == 0'
git log -G 'accepted|valid_count' -- '*.py'
```

[结构搜索](../scripts/similar.py)只找 Python 表达式，忽略变量和属性名。改写成嵌套判断就可能漏掉。Agent 还要读实际执行路径，不能凭搜索无命中排除影响。

能批量验证的，由 Agent 写一个小函数，按[示例](../examples/impact/duet-paper.json)在 `duet-paper.json` 登记缺陷。没有论文也可以只留这一项。

```json
{"$impact":{"denominator":{"check":"denominator.py","results":["runs"]}}}
```

- `results` 列出项目内的文件或目录，目录递归查 JSON 和 JSONL。确认脚本可信后运行 `python3 "$DUET/paper_data.py" --verify-impact`。每个文件调用一次 `check(path, text, evidence)`，返回状态和理由。只依赖传入的路径、文本和经 `evidence("项目相对路径")` 读取的原始文本。参见[分母复算](../examples/impact/denominator.py)和[核对实际使用的输入](../examples/impact/provenance.py)。
- `clear` 有证据排除该缺陷的影响。`affected` 先重算，必要时按授权重跑。`unknown` 缺证据，注明缺口。把范围、依据和受影响的图表与结论补回已有实验记录，保留原始数据。
- 回查列出全部命中范围。常规检查、暂存双审和已接入的推送检查只拦仍被登记为图表来源或主张证据、且没有有效 `clear` 记录的结果。读取依据失败不能获得通过凭证。检查代码、结果或读取的依据变化后重新回查。本机凭证存于 `~/.cache/scholar-duet/impact/`，Git 核对凭证，不执行回查脚本。
- 未登记的引用和自定义汇总链由 Agent 追查。论文使用汇总文件时，把汇总文件也列入范围，在检查函数里通过 `evidence` 读取对应原始记录。

## 文献分工

主 Agent 派读前先查[项目阅读记录](#项目阅读记录)，同批候选按论文和版本去重。已有全文记录能回答当前问题就直接引用依据。换问题只补缺口，换论文或代码版本先核对变化。初次遇到的论文读原始摘要，按问题、假设和实际能力筛选。普通咨询按需回答，摘要概览注明范围。

- **独立精读**。对可能相关或难以排除、尚未完整读过的论文，默认每篇各派一名独立子 Agent，在新会话中精读全文和附录，并核查该论文对应的公开代码，包括相关调用路径、配置和版本。按可用并发额度分批执行。主 Agent 提供论文出处和中性的研究问题，避免暗示预期答案。遵守当前权限和共享范围，无法分派时由主 Agent 自读。
- **简短回传**。带回最能改变判断的依据和出处，包括适用条件、实质重叠与差异。分清作者主张、实验证据和代码行为，指出冲突或未核实处。保留可定位的原文依据，避免把全文、整份代码或过程日志塞回主对话。
- **主 Agent 裁决**。最接近的论文由主 Agent 亲自精读。换对话后已有充分的精读记录时，直接复核决定性原文。反馈不充分、互相矛盾或会改变核心判断时，回看原文对应段落、图表和实现。拿不到全文或代码就标明缺口。区分“未检索到”“文中未报告”和“已证明做不到”。声称首创或不存在替代方案时限定检索范围，单篇论文无法证明全领域的空白。

正式写下影响创新性、方法差异或能力边界的结论时，主 Agent 按[主张校验](#主张校验)登记依据。无需为初筛候选或一般背景引用建档。

## 项目阅读记录

主 Agent 在研究项目内使用 [reading.py](../scripts/reading.py)。用固定标识（如不带版本的 arXiv ID 或 DOI）和单独的论文版本。先查再派，精读或补读后合并新旧依据再保存，即使最后没有引用。只读摘要可不存。以下是虚构示例。

```sh
python3 "$DUET/reading.py" get example-study v2 --revision example/eval@abc1234
python3 "$DUET/reading.py" save example-study v2 <<'JSON'
{"read":"full","at":"§4.1, Table 2, Appendix A","finding":"只对有返回值的请求计分。未报告全量结果。","code":{"revision":"example/eval@abc1234","path":"metrics.py#score"}}
JSON
```

- `unseen` 表示没有该标识的笔记。旧项目也查一次已有文献笔记和 `$claims`。不同标识不会自动合并。`other-version` 列出旧版本，按需取回对照。
- `read` 为 `abstract` 或 `partial` 时返回 `incomplete`，不能当作全文依据。`full-text-recorded` 只表示曾登记精读。用 `at` 和 `finding` 说清看过的正文、附录、关键方法、证据和局限。`code` 沿用[主张校验](#主张校验)的格式。传入当前代码版本才比较，`code_matches: false` 时先核查相关实现。脚本不联网追踪新版本。
- 每次保存同版完整笔记，查询返回最后一份。只提取相关依据写入正式主张，笔记不自动送审，也不替代凭证。发现依据变化时同步修正受影响的登记。
- 索引在本机 `~/.local/share/scholar-duet/readings/`，按 Git 工作区根路径隔离。无 Git 仓库时固定从项目根目录运行。换机器、移动目录或换工作区不会自动带走笔记。

## BibTeX

先查出版方或会议记录，优先传正式版 DOI 或官方导出链接。确认尚无正式版时才用 arXiv。按项目授权，在项目根目录运行 [check_bib.py](../scripts/check_bib.py)，正文使用脚本返回的引用键。不同来源与已导入条目撞键时，脚本只给新键加编号，原键保存在注释里，所有文献字段原样保留。

```sh
python3 "$DUET/check_bib.py" add paper/refs.bib 10.1103/PhysRevLett.116.061102
python3 "$DUET/check_bib.py"
```

来源支持 DOI、PMLR 论文页、ACL Anthology 或 NeurIPS 的 `.bib` 链接、OpenReview 论坛链接及 arXiv 编号。arXiv 明示出版 DOI 时自动改取正式版，有期刊引用却无 DOI 时需另找出版来源。arXiv 元数据可能不全。取不到官方条目时保留缺口，不能让模型补写。

导入会附来源注释，自动在 `duet-paper.json` 的 `$bib` 中记录指纹。已有内容原样保留，只记录初始状态，不追认来源。两个文件一起纳入版本控制。日常检查、`paper_data.py`、暂存双审和已接入的推送检查都离线核对，条目或出处改动会被拦下。只比较导入时的版本，文献是否支持论断仍按[文献分工](#文献分工)核实。

## 写作与改稿

正式动笔前，先读目标会议或期刊近期发表的同类好论文。看作者怎样提出问题、组织证据、安排图表和取舍正文与附录。选择适合本研究的写法，格式以当届官方要求为准。

遮住摘要，从引言顺读，读者仍应知道每个问题从何而来、每个符号代表什么。标题偏好简短、聚焦。

方法顺着问题讲清设计逻辑，避免把正文写成预先答辩。如果省去一个对照或反例会改变读者对主张的判断，就在正文讲清楚。次要细节放附录。实验段讲规律、例外和证据能支持的解释，避免逐格念表。未经验证的机制标明是假设。

## 图表从哪里来

项目已有生成器和校验器时，直接用它们。自己的实测值由代码读原始 JSON 或 JSONL，均值、差值和区间由同一批记录重算。引用他人报告的数值时标明出处和评测口径，与本地复现结果分开。脚本保留来源和指标口径，缺数据就报缺失。不要手填、凭记忆补数，或把图表里的数反抄成结果文件。纯示意图要能与实测图区分。

新项目可以用 [paper_data.py](../scripts/paper_data.py)。脚本读 JSON 数组，每个表块内的评测口径应一致。若原始记录是 JSONL，先用项目代码汇总成数组。以下只演示格式，实际的 `results.json` 由实验或汇总脚本输出。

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

## 主张校验

主 Agent 主动登记会影响论文判断的结论，研究者无需手工列清单。把 [示例中的 `$claims`](../examples/paper/duet-paper.json) 加到项目的 `duet-paper.json` 顶层，和表格、CSV 并列。也可以只登记主张。

每个 ID 对应一处原文。`file` 指向稿件，`quote` 是唯一出现的完整判断句，`evidence` 列出决定它的 UTF-8 文件。路径相对仓库根目录。摘要、正文、结论或主页各自登记，可共用证据。按空行分段，忽略段内折行和重复空白。LaTeX 引文保留源文件中的宏，省略注释。只提供必要且获准使用的材料。

- **可以计算**时，`check` 指向项目自己的 Python 文件。参见[分差示例](../examples/paper/check_gap.py)。写一个纯函数 `check(item)`，根据 `item["evidence"]` 中的路径和原始文本核对 `quote`，必要时检查 `paragraph` 和 `name`。段落含支持的名称宏时，按展开后的 `display_paragraph` 核对实际对象。只依赖这些输入。确认成立才返回 `True`。在项目根目录执行 `python3 "$DUET/paper_data.py" --verify-claims`，只运行已信任的本地代码，不调用模型。
- **需要解释**时省略 `check`。确认可共享后运行 `python3 "$DUET/paper_data.py" --review-claims`。每条待审主张的所在段落、文件名、引文和登记证据全文会交给新的 Codex 与 Gemini 会话，双方通过才记录。涉及两种检查时可分别运行，尚有未核条目会提示并返回非零。

文献判断使用同一条 `$claims` 记录，按来源附 `literature`，走 `--review-claims`。可省略 `evidence` 或附加获准共享的短证据文件，不与 `check` 混用。以下是虚构示例。

```json
{
  "file": "main.tex",
  "quote": "The earlier evaluation excludes missing responses.",
  "literature": [{
    "paper": "Example Study, v2",
    "read": "full",
    "at": "§4.1, Table 2",
    "finding": "The denominator counts only returned responses. No result is reported for all requests.",
    "code": {"revision": "example/eval@abc1234", "path": "metrics.py#score"}
  }]
}
```

`paper` 给出可追溯的论文和版本。读完全文才填 `full`。`at` 定位正文或附录，`finding` 写明具体依据和边界。已核查代码写仓库版本和文件位置，无法获取填 `unavailable`，判断与实现无关填 `not-applicable`。双审只看到提交的材料，阅读记录也会发出。脚本只检查已登记的阅读声明和字段，无法证明实际阅读或自动发现所有漏项。

凭证在 `~/.cache/scholar-duet/claims/`，不提交。运行 `python3 "$DUET/paper_data.py"`、暂存双审和已接入的推送检查时，按对应版本核对主张、段落、证据及检查代码。缺证、引用不唯一或内容变了就阻止通过。仅核对凭证时不会运行项目脚本或发送证据。换机器需重新验证。未登记的判断、遗漏的依赖和检查器本身是否充分，仍由独立审阅核对。

## 逐段盲读

先用 `python3 "$DUET/blind_read.py" main.tex --list` 在本地核对段落和图表首次引用。省略 `--list` 后，脚本通过 Antigravity 的 `agy` 新开一个 Gemini 会话，逐段发送获准共享的正文。每段的初读意见写入本地记录后才交出下一段。图表按首次引用随段提供，表格附 LaTeX 和表题，图片用 PyMuPDF 渲染并核对读取记录。排版位置另看 PDF。

适用于常规单文件 LaTeX，按源文件结构从首节顺读。用空行或 `\par` 分段，行间公式随文。图表用独立的 `figure`、`table` 环境和唯一标签，在正文用 `\ref`、`\cref` 等明确引用。图片放在主文件目录内或其子目录，多页图片只读第一页。表格内可用 `\input{rows.tex}` 引入上面登记且能重算的表行，路径相对主文件。其他分文件正文请先展开为单文件。

脚本跳过常规摘要，在 `\bibliography`、`\printbibliography`、`thebibliography`、`\appendix` 或 `appendices` 等标记处停止。自定义宏、条件编译和特殊模板可能影响切分。先在本地确认稿件可共享，预览只显示段首、标签和图片路径。

首次读完整个正文。此后按段落内容和前一段匹配记录。小改复读改动段和下一段，无法区分位置的重复段落也会复读，删除后检查新衔接。图表内容变化时，复读所有明确引用它的段落及各自的下一段。每个阅读会话只在首次引用时收到图表。单纯换行、空格变化或移动浮动体不触发复读。局部复读另开会话，补入相邻前文，不给旧意见。方法、主张或整体结构改变时加 `--full` 从头盲读。中断后原命令加 `--resume` 在同一会话续读。

读者看不到登记清单。每轮初读时同时摘出本段需要证据的关键判断原句，或明确本段没有。读完后脚本才与该稿件的 `$claims` 比对。漏项会列出段落起始行和原句，阻止盲读验收。主 Agent 回看证据，补登记并按上节验证，或修正缺乏依据的正文。登记引文须覆盖读者摘出的原句，可包含相邻的关联判断。读者仍可能漏判，登记覆盖也不能证明结论正确。

`--check` 和项目终稿使用的 `blind_read.check(tex_path)` 在本地核对盲读记录和当前登记，不调用模型。只改登记无需重读。旧版记录缺少判断信息，首次升级需重读。记录在 `~/.cache/scholar-duet/blind/`，无需提交。

## 终稿验收

[paper_style.py](../scripts/paper_style.py) 集中维护作者的段落长度、方法名强调和并列最优规则。各论文自行确定哪些结果可比、指标方向和数据来源。改变个人习惯时改共享规则，重新交付的旧稿也用当前规则。

表格加粗由制表脚本或项目校验器核对。单独检查段长时，对已正常编译的可信双栏稿运行 `python3 "$DUET/paper_style.py" main.tex --compare-pdf`。它用 pdfLaTeX 在临时目录中输出测量结果，将提取的版面文本与现有 PDF 对照。使用其他引擎可指定 `--engine xelatex` 或 `--engine lualatex`。正式检查失败时按源文件行号定位，不改模板凑行数。

## 版面看成稿

- 一法一行、一指标一列。各块的方法名、顺序和高亮含义一致。本文方法名加粗（数据行用 `"ours": true` 标识），可统一置底、用浅底区分。成绩只看组内排名。图注表题优先一句说清，省去复读图例的内容。
- 双栏普通正文一段讲一个意思。超过 12 行不通过，少于 6 行只提醒，不为凑行扩写。超长时先查论点是否集中、信息是否重复、结论是否超出证据，再精简或重组，避免机械拆段。行间公式混排段落单独复核，图注、列表和单栏附录不套这个限制。留意孤行、整栏空白、公式或列表被拉开、浮动体漂移。图表尽量放在首次引用页或下一页顶部。单栏附录用单栏浮动体。尊重官方字号、行距与页数要求。
- 图优先矢量输出，按实际栏宽检查字号，避免过密标注和重复标题。终稿检查正文页限、匿名信息、未完成标记、引用和编译日志，逐页看截断、重叠和字形。

[paper_layout.py](../scripts/paper_layout.py) 需要 PyMuPDF（`python3 -m pip install pymupdf`）。运行 `python3 "$DUET/paper_layout.py" main.pdf`，单栏加 `--columns 1`。输出各栏最长文本块、最大内部空白和 Type 3 字体提示，位置从页顶以 pt 计。文本块可能合并或拆分段落，页眉页脚也会影响测量。按页码回看渲染页，不凭行数判稿件合格。
