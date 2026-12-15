---
name: paper-analyze
description: 深度分析 arXiv 论文、公开 PDF、本地 PDF、研究项目页、技术博客或 Notion 笔记，以证据和图片为依据直接写入 Outline 或 Notion。Use when the user supplies a paper, research source, or existing knowledge-base note for analysis or evaluation, or asks to configure destinations.
---

# 存储后端路由

当用户明确要求使用 Outline，或同目录下 `outline_settings.json` 已存在且用户没有指定其他后端时，读取 [references/outline.md](references/outline.md) 并按其中的 **Outline 论文分析流程**执行；不得执行下方仅适用于 Notion 的读写、回退或查重。检索来源、完整阅读、图片筛选和评价标准与原流程完全一致。若尚未配置 Outline，先说明需要 API 授权；不可悄悄写入 Notion 冒充迁移成功。用户明确要求 Notion 时或未配置 Outline 时保留以下 Notion 流程。

# Notion 多来源深度分析

## 研究和安全规则

论文笔记的页面命名在 Notion 和 Outline 均使用 `arXiv ID - 文章名称`，例如 `2610.27604 - ChronoLatent`。优先用论文公认简称；没有明确简称则用完整标题，勿臆造。去除版本号和标题末尾重复的 ID；全文标题保留在正文与元数据。非 arXiv 来源不编造 ID，直接用清晰的资料标题。日报命名不受影响。

保持原有分析、评价体系，不因输出介质变化改变判断标准：区分研究问题、核心方法、公式、实验结果与证据、贡献、优势、局限、适用场景和相关工作；论文评价保留创新性、技术质量、证据充分性、写作质量、实用性等维度。网页和博客按资料结构处理，不伪造论文元数据。论文优先阅读 PDF 原文；不可访问全文时明确证据边界。不得猜测作者、会议、数字或把作者主张当作独立复现结果。

Notion 是笔记和研究配置的唯一持久存储；不得读取或写入 Obsidian Vault、本地数据库、已有本地论文目录或旧 JSON 缓存。用户明确提供本地 PDF 作为输入时仅只读访问该文件。允许在临时目录生成本次的中间文件和图像，结束后清理，不把中间文件当知识库。

读取 [references/notion.md](references/notion.md) 获取连接与直接读写方式；Notion 不可访问时停止并报告，不改写本地副本冒充成功。

## 配置三个页面链接

用户提供研究兴趣、论文笔记和每日推荐三个 Notion 页面链接要求配置时，读取 [references/notion.md](references/notion.md)，用 `configure_notion.py` 的 `--research`、`--papers`、`--daily` 参数分别配置；确认三个链接角色，不需要用户手工提取 UUID。仅进行只读预检和本机配置，不自动创建笔记。若缺少连接权限或密钥，解释需要授权的具体页面；不能把读取成功当成写入成功。

## 流程

1. 创建私有临时工作目录 `<work>`。用户给 Notion 页面链接时，先用 `notion_store.py read --page-id <UUID>` 直接读取远程页面，不将其作为普通网页；用户给其他来源时执行：

   ```bash
   <python> "$HOME/.codex/skills/paper-analyze/scripts/resolve_source.py" \
     --input "<输入>" --work-dir "<work>" --output "<work>/source.json"
   ```

   按解析结果区别 arxiv、pdf_url、local_pdf、project_page、blog、webpage、title。arXiv ID 只用于有效 arXiv 来源；保留原始 URL。必要时用 agent 的网页访问能力读取动态页面。
2. 使用 `notion_store.py find` 查重：有 arXiv ID 时优先传 `--arxiv-id`，按最新页面标题清单匹配，不读取所有论文正文；非标准标题会回退元数据，非 arXiv 来源继续按 document_id、URL、完整标题查元数据。多篇输入使用一次 `find-many --arxiv-ids <id1> <id2> ...`。失败不得假定不存在；已存在时先给链接，仅需查看或用户要求补充时才读该页正文，保留手工内容且不整页覆盖。
3. 读取 Notion 研究配置确定语言与领域；查阅原文、完成证据核对。对论文/PDF 使用相邻 `extract-paper-images` 的脚本在 `<work>/images` 提图；网页只使用有助理解且允许公开访问的图。保留 3–5 张关键图，分别放在方法、问题或实验对应位置，逐图写说明；无法获取则如实说明。
4. 沿用现有模板和评价维度，直接在临时目录创建模板，不依赖 Vault：

   ```bash
   <python> "$HOME/.codex/skills/paper-analyze/scripts/generate_note.py" \
     --title "<title>" --authors "<authors>" --domain "<domain>" --language "<zh|en>" \
     --source-type "<type>" --source-url "<url>" --document-id "<document-id>" \
     --paper-id "<arxiv-id，仅 arxiv 来源>" --published-date "<date>" --venue "<venue>" \
     --output-file "<work>/note.md"
   ```

   非 arXiv 来源省略 `--paper-id`；填完全部占位符。论文用研究文档模板，博客/网页用资料模板。使用普通 Markdown 图片链接 `![图注](images/filename.png)`；正文每张图紧跟图注。元数据由发布器放在折叠区。
5. 使用 [Outline 课题分类规则](references/outline.md) 根据论文主要贡献选择课题（用户指定优先）；通过 `notion_publish.py --work-dir "<work>" --note "<work>/note.md" --kind paper --topic "<课题>" --title "<标题>"` 写入 Notion Paper Reading 数据库中对应的课题页面，不得在 Paper Notes 下创建课题页。同义课题复用同一页面；新课题在该数据库中新建页面；发布脚本会刷新标题清单重新查重，不复用分析开始时的过期结果；包含所有课题及未删除的 Paper Notes 旧笔记。非 arXiv 资料使用元数据查重。权限不足或同义课题不唯一时停止并说明。已有笔记的增补使用 `notion_store.py append`，先读取原页面，保留原内容和图片。不得自动覆盖或移动现有笔记。报告实际课题、真实状态、失败图片和 Notion URL；清理临时目录。
