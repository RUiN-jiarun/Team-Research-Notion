# Notion 直接读写

本工作流以 Notion 为唯一持久存储，研究配置、查重、已有笔记和新报告均直接访问远程 Notion；中间 YAML、JSON、笔记草稿与图片只存入本次私有临时目录。绝不回退到 Obsidian 或本地数据库。读写失败、页面截断或权限不足时停止并说明，不能声称成功。

## 连接

- 用户提供三个页面链接时，运行 `configure_notion.py --research "<研究兴趣页面链接>" --papers "<论文父页面链接>" --daily "<日报父页面链接>"`。脚本会先只读验证三个页面及配置 YAML，再保存本机 `notion_settings.json`；不存储密钥，不创建 Notion 页面。若没有读取权限或找不到 YAML 代码块则停止，不能声称配置成功。
- 研究配置、论文和日报分别使用 `NOTION_RESEARCH_CONFIG_PAGE_ID`、`NOTION_PAPERS_PARENT_PAGE_ID` 和 `NOTION_DAILY_PARENT_PAGE_ID`（支持页面 URL 或 UUID）；旧的 `NOTION_PARENT_PAGE_ID` 是通用后备。分页面值优先于通用后备，同名环境变量优先于配置文件；配置工具会报告同名环境变量冲突。
- 凭据优先读取进程环境 `NOTION_TOKEN` 或 `NOTION_API_KEY`；未设置时从 macOS 钥匙串的 `codex-paper-notion` 服务读取。不要输出、记录或写入文件。缺失时说明需安全配置，不向用户索取明文密钥。
- 连接对父页面及子页面需有读取、插入和更新权限。Notion 配置页包含一个 YAML 代码块；修改研究兴趣时直接修改该远程页面，不改搜索评分代码。
- 使用已安装项目依赖（包括 PyYAML、requests、PyMuPDF 和 Pillow）的 Python 运行脚本。

## 读取

```bash
P="$HOME/.codex/skills/paper-analyze/scripts"
<python> "$P/notion_store.py" config --output "<work>/research.yaml"
<python> "$P/notion_store.py" list
<python> "$P/notion_store.py" list --kind daily
<python> "$P/notion_store.py" find --arxiv-id "<id>"  # 单篇 arXiv 标题查重
<python> "$P/notion_store.py" find-many --arxiv-ids "<id1>" "<id2>"  # 日报/多篇只查一次
<python> "$P/notion_store.py" read --page-id "<page-uuid>"
```

论文 `list` 默认只列出 Paper Reading 各课题的直接子页标题；日报 `list --kind daily` 只列日报父页面的直接子页标题，不打开每篇正文。明确需要完整层级清点时才使用 `list --recursive`。

arXiv 查重必须优先传 `--arxiv-id`；`find-many` 用一次清单在进程内匹配全部 ID，按 `arXiv ID - 文章名称` 或旧式末尾 ID 识别，不下载标准论文页正文。没有可识别 ID 的异常/旧标题页会读取元数据并发现其子页，保证旧笔记不因命名不同而漏查。非 arXiv 的 URL、document_id 和完整标题查重保留递归元数据方式，不能以简称不一致推断不存在。结果只输出匹配摘要，正文仅在需要查看或增补时读取。

正常布局要求每篇论文直接位于课题页下，标准命名的论文页视为叶子。若用户在论文页内另建论文子页、任意重组目录，或怀疑标题与元数据不一致，显式用 `find --deep` / `find-many --deep` 全量审计；不可把快捷模式描述成任意层级的全文检索。旧 Paper Notes 未删除时继续兼容其递归目录。

所有分页必须完成、全部课题可访问后才可返回无匹配；读取失败、分页异常或超过 500 页时停止，不输出假阴性。清单和中间元数据仅在单次命令进程内存在，不维护本地持久索引。发布前始终重新读取最新清单，不能把先前的无匹配结果当成发布授权；检查与创建仍非原子操作，多人并发可能重复。用户给出完整 Notion 链接时，从链接中提取并验证 UUID。

## 新建与增补

```bash
<python> "$P/notion_publish.py" --work-dir "<work>" --note "<work>/note.md" --kind paper --topic "<主要课题>" --title "<arXiv ID - 文章名称>"
# 非 arXiv 资料只用标题；每日推荐使用 --kind daily
<python> "$P/notion_store.py" append --page-id "<uuid>" --work-dir "<work>" --input "<work>/supplement.md"
```

仅在用户请求更新既有页面时调用 append；只追加，不覆盖或删除手写内容。标题相同的新页面默认跳过，严禁自动覆盖；查重还须结合 `find` 的稳定 ID。元数据折叠保留，正文使用真实 Notion 链接；本地图像仅从临时工作目录读取，上传后插入原位。检查返回状态及 warning：`created`/`appended` 成功，`exists` 未修改，`partial` 表示部分成功。超时先检查远程页面，不盲目重试，避免重复。无权限或图片失败必须报告，不删除原文。

## 课题页面组织

课题页面位于 Paper Reading 数据库中；不得在 Paper Notes 下创建课题页面。`notion_settings.json` 的 `NOTION_TOPIC_DATABASE_ID` 和 `NOTION_TOPIC_DATA_SOURCE_ID` 标识目标数据库及数据源。沿用 [Outline 课题判断规则](outline.md) 和课题同义名，Agents 等同 Agents & Autonomous Systems。读取数据库所有页面，同义课题有多个时停止；若缺少课题，直接在数据库中新建课题页面。论文发布前刷新所有课题的标题清单查重，非标准标题/非 arXiv 按上述规则回退；未被删除的旧 Paper Notes 也在查重范围内；Paper Notes 已在回收站时不恢复。权限不足或任意页面读取失败时停止。不得覆盖、移动既有笔记或主动更改分享权限。并发创建仍可能重复；超时或部分成功先检查再重试。日报继续写入独立日报父页面。
