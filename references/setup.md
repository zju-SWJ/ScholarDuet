# 启用 ScholarDuet

以下命令适用于 macOS 和 Linux 的常用 shell。在克隆的 ScholarDuet 根目录运行。各项可以单独启用。软链接跟随本地源码更新，移动目录前请先解除链接。

```sh
export DUET="$PWD/scripts"
python3 -m unittest discover -s scripts
```

离线测试需要 Python 3.10+ 和 Git，最终应显示 `OK`。部分测试故意触发失败，未安装 pdfLaTeX 时会跳过实排测试。只需给用到的功能安装依赖。

| 功能 | 额外依赖 |
| --- | --- |
| 从 JSON 制表、预览段落、检查已有盲读记录 | 无 |
| 正式逐段盲读 | 已登录的 Antigravity CLI（`agy`），带图片另需 PyMuPDF |
| 独立双审、推送检查 | 已登录的 Codex CLI（`codex`）和 Antigravity CLI（`agy`） |
| 双栏实排段长、PDF 文本比对 | 支持段落 Hook 的 LaTeX，默认 pdfLaTeX，`--compare-pdf` 还需 Poppler 的 `pdftotext` |
| PDF 留白定位 | PyMuPDF，可在虚拟环境运行 `python3 -m pip install pymupdf` |

## 安装 Skill

下面给两个客户端共享同一份 Skill，只用一个时保留对应的那行即可。函数会保留已有文件和链接。换终端后请重新设置 `DUET` 并定义函数。

```sh
duet_link() {
  mkdir -p "$(dirname "$2")"
  if [ -e "$2" ] || [ -L "$2" ]; then
    echo "已保留 $2"
  else
    ln -s "$1" "$2"
  fi
}
duet_link "$(dirname "$DUET")" "$HOME/.agents/skills/scholar-duet"
duet_link "$(dirname "$DUET")" "$HOME/.gemini/config/skills/scholar-duet"
```

新开对话，检查能否找到 `scholar-duet`。按需查阅 [Codex Skills](https://developers.openai.com/codex/skills/) 和 [Antigravity Skills](https://antigravity.google/docs/skills/)。

## 独立双审

双审把文本交给两个已登录的客户端，可能消耗各自的额度。只提交获准共享的材料。两个新会话分别在临时目录启动，客户端自身的权限和全局规则仍然适用。先用虚构材料试一次。

```sh
echo '评测规定解析失败计错。100 题中解析成功 90 题，答对 68 题。计划按 68/100 报告准确率。请检查分母。' | python3 "$DUET/dual_review.py" --brief -
```

应看到两份带模型名和会话 ID 的独立报告。默认型号见 [dual_review.py](../scripts/dual_review.py)。按账号可用型号设置 `REVIEW_GPT_MODEL`（以 `gpt-` 开头）和 `REVIEW_AGY_MODEL`（以 `gemini-` 开头），客户端回报的型号须与设置完全一致。脚本依赖 Codex 的会话头和 agy 的 stream-json 输出。若无法核实会话，先检查登录、型号和 CLI 版本。

- 方案或实验设计用 `python3 "$DUET/dual_review.py" --brief proposal.md`，只审传入的文本。
- 代码、论文等改动在项目根目录先看 `git diff --cached`，再运行 `python3 "$DUET/dual_review.py"`。默认审相对 HEAD 的暂存差异，大差异会写入各自临时目录。涉及 `.githooks/` 时附上双审模块供核验接口。二进制文件内容另行验收。非空差异通过后，报告存入 Git 目录的 `dual-review/`。

## 全局规则

希望主 Agent 在多个项目中主动发起双审时，再接入[全局规则](../scripts/AGENTS.md)。使用上面的 `duet_link`。若 `_shared` 已指向别处，请保留原目录，手工合入规则并把入口改成当前脚本的绝对路径。

```sh
(
  set -e
  duet_link "$DUET" "$HOME/.agents/skills/_shared"
  test "$HOME/.agents/skills/_shared" -ef "$DUET" || exit 1
  duet_link "$DUET/AGENTS.md" "$HOME/.codex/AGENTS.md"
  duet_link "$DUET/AGENTS.md" "$HOME/.gemini/GEMINI.md"
)
```

已有指令文件时自行合入需要的段落。新开对话，问「正式实验前要请谁复核？」客户端规则见 [Codex 全局指令](https://developers.openai.com/codex/guides/agents-md/) 和 [Antigravity 规则](https://antigravity.google/docs/rules/)。

## 接入推送检查

**开启前先核对历史范围。** 未命中缓存的提交差异会发送给两个客户端，包括已删除的行。首次推向空远端时可能逐个审完整个历史，耗时和额度随提交数增加。只在允许共享这些历史的仓库启用。

在目标仓库根目录查看 `git config --show-origin --get core.hooksPath` 和 `.git/hooks/`。**仅当没有自定义 Hook 时**，运行下面两行。第二行用空输入验证 Git 能调起入口，不推送。

```sh
git config --local core.hooksPath "$DUET"
git hook run pre-push -- origin . < /dev/null
```

**已有 Hook** 就保留原入口。下面以 Python 为例，按上面的默认路径安装 Skill 后，可在原 `pre-push` 中加入双审。已有检查共用同一份 `lines`，测试命令换成项目自己的。

```python
import sys
from pathlib import Path

sys.path.insert(0, str(Path.home() / ".agents/skills/scholar-duet/scripts"))
import dual_review

lines = list(sys.stdin)
updates = dual_review.outgoing(sys.argv[2], lines)
dual_review.check_push(*updates, commands=[["python3", "-m", "unittest", "discover"]])
```

通用 Hook 对推送目标重算 [duet-paper.json 登记的图表数据](paper.md)，再按实际推送范围检查提交。版本和审查策略都匹配时可复用双审记录。项目传入的 `commands` 会在推送版本的临时快照上执行。检查失败就阻止本地推送。

Git 只知道什么时候推送。方案定稿、实验开跑要靠主 Agent 主动发起双审。论文数字和图表仍要用项目数据与最终渲染件核验。

## 停用

- 如果此前没有自定义 Hook，且本仓的 `git config --local --get core.hooksPath` 仍是上面设置的路径，在该仓运行 `git config --local --unset core.hooksPath`。手工合并的 Hook 只移除新增调用。
- 用 `ls -l` 核对安装时创建的链接。只对自己新增且仍指向本仓的链接运行 `unlink`，例如 `unlink "$HOME/.agents/skills/scholar-duet"`。全局规则和 `_shared` 也按此处理，保留其他项目仍在使用的入口。手工合入的规则只删除新增段落。
- 新开会话确认。停用不会清除本地审阅报告或盲读记录。
