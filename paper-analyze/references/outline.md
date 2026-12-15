# Outline 直接读写

## 连接和安全

从 `OUTLINE_TOKEN`、`OUTLINE_API_KEY` 或 macOS 钥匙串读取密钥（默认服务 `codex-paper-outline` / 账户 `paper-sync`，也可通过 `outline_settings.json` 中的 `keychain_service` 为不同工作区使用独立条目）；不得把密钥打印、写入仓库、笔记或聊天。目标地址从 `OUTLINE_BASE_URL` 或 `outline_settings.json` 读取。仅允许 HTTPS 或 loopback HTTP；本机测试实例为 `http://localhost:13030`，需要 SSH 隧道。未经用户确认不得对外暴露实例。

首次初始化时，从现有 Notion 研究配置页**仅一次性**读研究兴趣到受限临时 YAML，不迁移密钥，不自动复制或覆盖既有论文。用户授权后配置好 Outline 个人 API 密钥，再执行：

```bash
P="$HOME/.codex/skills/paper-analyze/scripts"
<python> "$P/notion_store.py" config --output "<work>/research.yaml"
<python> "$P/outline_client.py" init --url "<Outline地址>" --research-file "<work>/research.yaml" [--keychain-service "<独立钥匙串服务名>"]
```

初始化创建或复用“论文研究”文档集与三个根文档“Research Interests 配置”“Paper Notes”“Daily Arxiv”。现有 Paper Notes 是历史位置；新论文会按主要课题写入单独的文档集，不自动移动既有笔记。**新建文档集授予工作区成员读写权限**以便共创；已有同名内容不会被覆盖。不得将凭据上传到配置页。成功后保存无密钥的 `outline_settings.json`，从此默认使用 Outline，不自动回退到 Notion。失败时保留远程现有数据；超时先检查，再决定是否重试。

```bash
<python> "$P/outline_client.py" config --output "<work>/research.yaml"
<python> "$P/outline_client.py" list
<python> "$P/outline_client.py" find --arxiv-id "<id>"  # 也可按 --document-id、--source-url、--title 查重
<python> "$P/outline_client.py" read --id "<uuid>"
<python> "$P/outline_client.py" publish --kind paper --topic "<主要课题>" --title "<arXiv ID - 文章名称>" --work-dir "<work>" --note "<work>/note.md"
<python> "$P/outline_client.py" publish --kind daily --title "<日期论文推荐>" --work-dir "<work>" --note "<work>/daily.md"
<python> "$P/outline_client.py" append --id "<uuid>" --work-dir "<work>" --note "<work>/supplement.md"
```

研究配置含 `migration_pending: true` 时代表尚未完成迁移；此时停止基于研究兴趣的论文分析和日报，不得使用示例配置或回退到旧数据库。需要用户恢复配置页或明确授权一次性迁移来源。

配置、查重和笔记直接从 Outline 读取；仅将本次 YAML、PDF、JSON、Markdown 和图片暂存工作目录并清理。不读取本地旧知识库。页面元数据用 Outline 可折叠区域保留，本地图像上传后在原位插入。`partial` 或非零状态须说明具体未完成内容；不得当成功。增补只使用带 revision 检查的 append，不覆盖用户编辑。只有用户明确要求才追加已有文档。

## 文档集式路由

已有工作区可以在 `outline_settings.json` 中设置 `daily_collection_id`，日报将写入该文档集根目录（不需要旧版 `daily_id` 文件夹）；`collection_id` 指含研究兴趣的集合，`research_id` 指配置文档。课题集合的 World Model/WM、World Action Model/WAM 和 Vision Language Model/Multimodal & Vision-Language 视为同义名称，复用已有集合并纳入查重；如果同义集合不止一个则停止并要求处理。Get Started 不用于写论文。不会改变已有集合权限或移动内容。

## Outline 论文分析流程

保持主 skill 的研究、评价和证据规则；使用同一个 `resolve_source.py`、`generate_note.py --output-file` 和图像提取脚本。先用 `find` 按 arXiv ID、document_id、来源 URL 或标题跨课题文档集及旧 Paper Notes 查重，读取匹配内容以免覆盖；用 `config` 获取远程研究偏好。

阅读全文后根据**研究目标和核心方法**选一个最主要课题，并将结果传给 `publish --kind paper --topic "<课题>"`。用户明确指定课题时优先尊重；多主题选择主要贡献而不是简单匹配关键词：

- `WAM`：动作条件、策略/交互或世界动作模型是主要研究内容。
- `WM`：世界状态或环境动态的建模、预测是主要目标；普通动态场景渲染不自动等同于世界模型。
- `GS`：Gaussian Splatting / 3D 或 4D Gaussian 表示是核心方法；普通高斯噪声或仅作辅助监督的 Gaussian 不足以归入 GS。
- `3D Vision`：以三维重建、深度、几何或新视角合成为主要目标且不以上述更具体方向为主。
- 其他方向可选已配置的具体领域名，例如 `Diffusion Models`、`Multimodal & Vision-Language`、`Agents & Autonomous Systems`、`Reinforcement Learning`、`Foundation Models & LLM`；难以判断时使用 `其他`，不要硬猜。

例如 ChronoLatent 主要是动态新视角合成；其 Gaussian 头只是辅助监督，应优先归到 `3D Vision` 而不是 `GS`。分类用于组织，不改变阅读、评分或分析结果。生成带 `![说明](images/文件.png)` 的临时笔记，arXiv 论文题名使用 `arXiv ID - 文章名称`；非 arXiv 资料直接使用标题。脚本在目标课题文档集不存在时创建工作区成员可读写的文档集；已有同名文档集的权限不变。若未传 `--topic`，脚本仅按标题和 frontmatter 的 domain 保守回退，不保证等同完整语义判断。

查重或连接失败时停止；已有笔记仅在明确要求时使用 `append`，**不自动移动旧笔记**。输出实际课题文档集、链接、图片上传状态和证据边界。新文档创建后会等待其在列表可见；如果返回 `partial`，先检查文档是否存在再重试。并发检查并非原子操作，多人同时上传同一论文仍可能产生重复。

## 每日推荐流程

保持 `start-my-day/scripts/search_arxiv.py` 的全部搜索、领域优先级和评分规则不变，不自动精读。使用 `config` 获取远程 YAML，使用原脚本将结果写到临时 JSON；使用原抓图脚本将图写入临时目录。生成日报时以真实 Outline 文档链接引用已有笔记；`publish --kind daily` 直接创建日报，已有同名日报跳过。报告链接和图片缺失，不回退到 Notion 或本地库。
