# ScholarDuet

**如果一篇论文从选题到图表都能靠对话完成，研究者还需要亲自看什么？**

A research skill for Codex and Gemini. Independent reviews, paragraph-by-paragraph reading, and reproducible paper tables.

我试过只给一个大方向，让 AI 读论文、找问题、提方法，自己主要负责追问。最让我不放心的是，有时我问「为什么这里比已有方法差」，AI 说证据不足。再问一句「能做实验验证吗」，它马上就能想出一个很便宜的对照。要是我没问第二句呢？

[ScholarDuet](SKILL.md) 把这句追问交给 Agent。它可以自己提出想法，也要主动找出能推翻想法的证据。在授权和预算内能查的就查。要不要继续投入、一个新技巧是否值得让方法变复杂、证据够不够支撑论文的主张，留给研究者和 Agent 一起判断。

## 一张看起来更好的表

假设基线在 100 道题中答对 70 道。新方法有 90 道能被解析，其中答对 68 道。表里写着 **75.6%**，看起来提高了 5.6 个百分点。可评测约定解析失败计错，按同样的 100 道题算，准确率是 **68%**。提升变成了下降。

这里有三个不同的问题。

- **表里的数和结果文件一致吗？** 用代码重算表格和加粗。哪怕只手改了一个数字，也能在推送前发现。
- **两边的分母一致吗？** 让项目的评测代码核对题目 ID 和失败记录。通用制表脚本看不到这些原始信息。
- **为什么有十道题解析失败？** 先查那十条输出，再决定是否需要补实验。不要为了让新方法赢，悄悄把它们从分母里拿掉。

## 先在本地试一次

需要 Git 和 Python 3.10+。以下示例只用虚构数据，不调用模型、不改 Git 配置。运行后可以在同一个终端继续使用 `DUET`。

```sh
git clone https://github.com/zju-SWJ/ScholarDuet.git
cd ScholarDuet
export DUET="$PWD/scripts"
(
  set -e
  demo=$(mktemp -d)
  cp examples/paper/* "$demo/"
  cd "$demo"
  python3 "$DUET/paper_data.py" --emit rows.tex > rows.tex
  python3 "$DUET/paper_data.py" --emit plot.csv > plot.csv
  python3 "$DUET/paper_data.py"
  cat rows.tex
  python3 "$DUET/blind_read.py" main.tex --list
)
```

你会看到两项 `OK`。表里基线的 **70.0** 加粗，新方法只加粗名称。[示例论文](examples/paper/main.tex) 把表格放在第一段后面，但直到第三段才引用它。预览中 `tab:scores` 也只出现在第三段。真正盲读时，每段收到初读意见才会交出下一段。

## 按需要启用

| 我想做什么 | 从哪里开始 |
| --- | --- |
| 让 Agent 从研究方向出发，主动找问题、查证据 | [安装 Skill](references/setup.md#安装-skill)。Agent 从 [SKILL.md](SKILL.md) 进入，按需读详细说明 |
| 从结果 JSON 生成表行和绘图数据，检查加粗、段长和 PDF 留白 | [论文与图表](references/paper.md)。[个人习惯](scripts/paper_style.py) 集中在一处修改 |
| 找出读者第一次遇到未定义术语或看不懂图表的位置 | [逐段盲读](references/paper.md#逐段盲读)。普通小改只重读受影响的段落和衔接 |
| 独立复核研究方案、实验设计或一批代码改动 | [双审](references/setup.md#独立双审)。新的 Codex 和 Gemini 会话各自审同一份材料 |
| 让各项目的 Agent 主动发起双审，或在推送前自动核验 | 分别选择[全局规则](references/setup.md#全局规则)和[仓库 Hook](references/setup.md#接入推送检查) |

这份 README 写给使用者。只安装 Skill 不会改全局指令或 Git Hook。**双审和正式盲读会把材料发给对应客户端**，启用前请先确认共享范围。Git 可以拦住一次推送，方案定稿和实验开跑的时机仍需要主 Agent 判断。

## 为什么要换一位读者

在一次盲读中，读者第一次看到一张图时就问起图里的缩写。定义其实在下一段。读完全篇再回头看，这种问题很容易被忽略。把定义移到首次引用处就解决了，图留在原位。

另一次，两张表对同一个模型给出了不同的统计值。回查结果发现，一张表用的是探查样本，另一张用的是完整评测集。最后两个数都保留了，补清楚各自的样本范围。

新的会话看不到前面那段说服我们的讨论。两位审阅者都知道材料由另一位 AI 起草，也看不到彼此的意见。这是为了让他们独立判断。即使两人都赞同，仍值得问一句，什么证据会让我们改变看法？

## 许可

[MIT](LICENSE) · Wujie Sun
