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
<python> "$P/notion_store.py" find --arxiv-id "<id>"  # 也可 --title、--document-id、--source-url
<python> "$P/notion_store.py" read --page-id "<page-uuid>"
```

`list` 和 `find` 直接遍历目标父页面及子页面；超过 500 页或任何读取失败时终止，不假装没有匹配项。`find` 根据页标题和折叠元数据中的 ID、标题、来源 URL 查重，不把正文引用的其他论文误识别为该页面的 ID。用户给出完整 Notion 链接时，从链接中提取并验证 UUID。

## 新建与增补

```bash
<python> "$P/notion_publish.py" --work-dir "<work>" --note "<work>/note.md" --kind paper --title "<title>"
# 每日推荐使用 --kind daily
<python> "$P/notion_store.py" append --page-id "<uuid>" --work-dir "<work>" --input "<work>/supplement.md"
```

仅在用户请求更新既有页面时调用 append；只追加，不覆盖或删除手写内容。标题相同的新页面默认跳过，严禁自动覆盖；查重还须结合 `find` 的稳定 ID。元数据折叠保留，正文使用真实 Notion 链接；本地图像仅从临时工作目录读取，上传后插入原位。检查返回状态及 warning：`created`/`appended` 成功，`exists` 未修改，`partial` 表示部分成功。超时先检查远程页面，不盲目重试，避免重复。无权限或图片失败必须报告，不删除原文。
