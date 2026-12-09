# Paper Research Notion Skills

一组用于论文发现、阅读和图片提取的 Codex skills。以 Notion 为研究配置和笔记的持久存储：从 arXiv、Semantic Scholar 等来源获取资料，在临时目录处理，再直接写入 Notion；不需要 Obsidian 或本地论文数据库。


## 包含的 Skills

| Skill | 用途 | 输出 |
| --- | --- | --- |
| `start-my-day` | 依据研究兴趣检索 arXiv 和 Semantic Scholar，评分并生成每日推荐 | Notion 每日推荐页面 |
| `paper-analyze` | 分析 arXiv、PDF、研究网页或已有 Notion 笔记 | 包含证据、公式、实验、局限与图片的 Notion 笔记 |
| `extract-paper-images` | 从论文源码或 PDF 提取方法图、架构图与实验图 | 嵌入 Notion 笔记的图片 |

**工作流：**

```text
Notion 研究兴趣配置 + 已有笔记
             ↓
arXiv / Semantic Scholar / 论文 PDF
             ↓
检索评分、精读或提取图片（临时工作目录）
             ↓
        Notion 页面
```

- `start-my-day` 沿用现有检索与评分程序，默认推荐前 10 篇；不会自动精读。
- `paper-analyze` 保留已有的研究评价维度，读取全文并标注证据边界。
- YAML 元数据默认收在折叠区；本地图像上传后插入正文对应位置。
- 在目标页面发现同名页面时跳过，不自动覆盖；明确要求增补时可追加内容。
- 网络、权限或图片上传失败时报告，不以本地缓存冒充成功。

## 目录结构

```text
paper-research-notion-skills/
├── start-my-day/                 # 每日推荐 skill 和检索脚本
├── paper-analyze/                # 深度分析、Notion 读写与测试
├── extract-paper-images/         # 论文图片提取
├── research_interests.example.yaml
├── requirements.txt
└── README.md
```

每个 skill 的具体执行规则见对应目录中的 `SKILL.md`。部分脚本保留了早期 Obsidian 工作流的兼容代码；当前 skill 默认流程使用 Notion，不依赖这些旧脚本。

## 环境要求

- Python 3.9 或更高版本，以及可联网的 Codex 环境。
- Notion 工作区、具有读取/插入/更新权限的内部连接，以及已授权给该连接的目标父页面。
- Python 依赖：PyYAML、requests、PyMuPDF、Pillow。

安装依赖到你实际用于运行 skill 脚本的 Python 环境：

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
```

如果使用虚拟环境，请确保 Codex 执行 skill 时使用同一个环境中的 Python。部分在线数据源可能限流；PDF 或源码不可访问时，输出会说明资料不完整。

## 安装 Skills

从本仓库根目录运行：

```bash
(
set -eu
mkdir -p "$HOME/.codex/skills"
for skill in start-my-day paper-analyze extract-paper-images; do
  if [ -e "$HOME/.codex/skills/$skill" ]; then
    echo "已存在 $skill；为避免覆盖，请先备份或手动合并。"
    exit 1
  fi
done
for skill in start-my-day paper-analyze extract-paper-images; do
  cp -R "$skill" "$HOME/.codex/skills/$skill"
done
)
```

这会检查同名目录，**不会自动覆盖现有 skills**。安装后可在 Codex 中调用 `$start-my-day`、`$paper-analyze` 或 `$extract-paper-images`。技能命令示例假设安装到默认目录 `~/.codex/skills`。

## 配置 Notion

### 1. 创建连接并授权页面

1. 在 [Notion 开发者门户](https://www.notion.so/profile/integrations)创建内部连接，启用读取、插入和更新内容权限。
2. 创建一个普通 Notion 页面，作为论文笔记父页面；在页面的 **连接 / Connections** 中添加该连接。
3. 获取父页面的 UUID。父页面必须是已共享给连接的普通页面，而不是数据库 ID。

### 2. 配置三个页面

先按下一节安全配置密钥，确保连接对研究兴趣、论文和日报三个页面都有读取、插入和更新权限。如果它们是同一团队空间下的并列页面，需要分别授权；授权一个页面不自动授权其兄弟页面。

安装后，在 Codex 中提供三个 Notion 页面链接（或 UUID），即可配置各自用途；也可以在终端运行：

```bash
python3 "$HOME/.codex/skills/paper-analyze/scripts/configure_notion.py" \
  --research "研究兴趣页面链接" \
  --papers "论文笔记父页面链接" \
  --daily "每日推荐父页面链接"
```

脚本先只读检查页面访问权限和研究配置 YAML，再将三个页面 ID 写入已忽略的本机 `notion_settings.json`；不保存密钥、不创建测试页面。**只读检查不能证明有写入权限**，首次写入时仍需验证。页面链接或 UUID 也可以直接写入配置文件，格式见 `paper-analyze/notion_settings.example.json`。

`NOTION_PARENT_PAGE_ID` 仍可作为旧版的共同父页面后备；分页面配置优先于通用后备。同名环境变量优先于配置文件；若同名环境变量覆盖本次设置，配置脚本会提示。

### 3. 安全提供密钥

程序优先读取运行进程中的 `NOTION_TOKEN` 或 `NOTION_API_KEY`。在 macOS 上，如果环境变量未设置，还会尝试读取钥匙串中服务名为 `codex-paper-notion`、账户名为 `paper-sync` 的条目。

不要把密钥写入本仓库、配置文件、聊天记录或命令历史。终端环境变量仅作用于该终端及其子进程；要在 Codex 桌面应用中使用，需确保其执行脚本的进程能读取环境变量，或按系统的安全方式配置钥匙串。

### 4. 创建研究兴趣配置页

使用你配置的研究兴趣页面，并在其中放入恰好一个语言为 YAML 的代码块。若未显式配置研究兴趣页面，程序仍可在论文父页面下查找名为 **`Research Interests 配置`** 的直接子页面。可参考仓库里的 `research_interests.example.yaml`，设置 `language`、`research_domains`、关键词、类别、优先级和 `excluded_keywords`。配置页应恰好包含一个 YAML 代码块；不要把密钥写入该页面。

## 使用示例

在 Codex 中：

```text
$start-my-day
$start-my-day 2026-03-01
$paper-analyze 2610.27604
$extract-paper-images 2610.27604
```

直接运行脚本进行只读检查（需要先配置 Notion）：

```bash
python3 paper-analyze/scripts/notion_store.py list
python3 paper-analyze/scripts/notion_store.py list --kind daily
python3 paper-analyze/scripts/notion_store.py find --arxiv-id 2610.27604
```

完整的直接读写命令与限制见 [`paper-analyze/references/notion.md`](paper-analyze/references/notion.md)。研究结果依赖原文可访问性；摘要、论文主张和模型推断应分别标明，不应把评分当作独立复现结果。

## 测试

```bash
python3 -m unittest discover -s paper-analyze/tests -v
```

仓库内单元测试使用模拟 Notion 响应，不需要真实密钥，也不会向 Notion 写入。实际端到端使用仍需验证自己的 Notion 配置、权限及网络。

## 隐私与 Git

本仓库不包含用户的 Notion 页面 ID、研究笔记、个人研究配置或凭据。发布到远程之前，请再次检查 `git status` 和待提交内容；不要将密钥、`.env`、个人设置文件或生成的论文内容加入版本控制。

此仓库目前未声明开源许可证；如准备公开发布，请先确认依赖、引用内容的使用权限，并选择适当许可证。

## 可选：Outline 后端

本仓库支持将论文笔记和日报写入 Outline。论文按主要课题（如 WM、WAM、GS、3D Vision）自动写入对应文档集，旧笔记不自动移动；日报仍写入原有 Daily Arxiv。首次需要为 Outline 配置 API 密钥并初始化远程研究配置；详见 `paper-analyze/references/outline.md`。原有 Notion 配置保留，用户指定 Notion 时仍可使用。`outline_settings.json` 仅存目标 ID 和服务地址，不提交版本库；API 密钥使用环境变量或 macOS 钥匙串，不存入配置文件。
