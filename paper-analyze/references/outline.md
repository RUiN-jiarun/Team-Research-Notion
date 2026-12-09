# Outline 直接读写

## 连接和安全

从 `OUTLINE_TOKEN`、`OUTLINE_API_KEY` 或 macOS 钥匙串服务 `codex-paper-outline` / 账户 `paper-sync` 读取密钥；不得把密钥打印、写入仓库、笔记或聊天。目标地址从 `OUTLINE_BASE_URL` 或 `outline_settings.json` 读取。仅允许 HTTPS 或 loopback HTTP；本机测试实例为 `http://localhost:13030`，需要 SSH 隧道。未经用户确认不得对外暴露实例。

首次初始化时，从现有 Notion 研究配置页**仅一次性**读研究兴趣到受限临时 YAML，不迁移密钥，不自动复制或覆盖既有论文。用户授权后配置好 Outline 个人 API 密钥，再执行：

```bash
P="$HOME/.codex/skills/paper-analyze/scripts"
<python> "$P/notion_store.py" config --output "<work>/research.yaml"
<python> "$P/outline_client.py" init --url "http://localhost:13030" --research-file "<work>/research.yaml"
```

初始化创建或复用“论文研究”文档集与三个根文档“Research Interests 配置”“Paper Notes”“Daily Arxiv”。**新建文档集授予工作区成员读写权限**以便共创；已有同名内容不会被覆盖。不得将凭据上传到配置页。成功后保存无密钥的 `outline_settings.json`，从此默认使用 Outline，不自动回退到 Notion。失败时保留远程现有数据；超时先检查，再决定是否重试。

```bash
<python> "$P/outline_client.py" config --output "<work>/research.yaml"
<python> "$P/outline_client.py" list
<python> "$P/outline_client.py" find --arxiv-id "<id>"  # 也可按 --document-id、--source-url、--title 查重
<python> "$P/outline_client.py" read --id "<uuid>"
<python> "$P/outline_client.py" publish --kind paper --title "<论文标题 (arxiv-id)>" --work-dir "<work>" --note "<work>/note.md"
<python> "$P/outline_client.py" publish --kind daily --title "<日期论文推荐>" --work-dir "<work>" --note "<work>/daily.md"
<python> "$P/outline_client.py" append --id "<uuid>" --work-dir "<work>" --note "<work>/supplement.md"
```

研究配置含 `migration_pending: true` 时代表尚未完成迁移；此时停止基于研究兴趣的论文分析和日报，不得使用示例配置或回退到旧数据库。需要用户恢复配置页或明确授权一次性迁移来源。

配置、查重和笔记直接从 Outline 读取；仅将本次 YAML、PDF、JSON、Markdown 和图片暂存工作目录并清理。不读取本地旧知识库。页面元数据用 Outline 可折叠区域保留，本地图像上传后在原位插入。`partial` 或非零状态须说明具体未完成内容；不得当成功。增补只使用带 revision 检查的 append，不覆盖用户编辑。只有用户明确要求才追加已有文档。

## Outline 论文分析流程

保持主 skill 的研究、评价和证据规则；使用同一个 `resolve_source.py`、`generate_note.py --output-file` 和图像提取脚本。先用 `find` 按 arXiv ID、document_id、来源 URL 或标题在 Outline 查重，读取匹配内容以免覆盖；用 `config` 获取远程研究偏好。生成带 `![说明](images/文件.png)` 的临时笔记，题名含 arXiv ID，然后用 `publish --kind paper` 上传。查重或连接失败时停止；已有笔记仅在明确要求时使用 `append`。输出 Outline 文档链接、图片上传状态和证据边界。

## 每日推荐流程

保持 `start-my-day/scripts/search_arxiv.py` 的全部搜索、领域优先级和评分规则不变，不自动精读。使用 `config` 获取远程 YAML，使用原脚本将结果写到临时 JSON；使用原抓图脚本将图写入临时目录。生成日报时以真实 Outline 文档链接引用已有笔记；`publish --kind daily` 直接创建日报，已有同名日报跳过。报告链接和图片缺失，不回退到 Notion 或本地库。
