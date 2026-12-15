---
name: start-my-day
description: 依据用户的研究兴趣搜索 arXiv 与 Semantic Scholar，生成每日论文推荐并直接写入 Outline 或 Notion。Use when the user asks to start the day, create a daily paper brief, or generate recommendations for a specific date.
---

# 存储后端路由

当用户明确要求使用 Outline，或 `../paper-analyze/outline_settings.json` 已存在且用户未指定其他后端时，读取 `../paper-analyze/references/outline.md` 的 **每日推荐流程**，原搜索脚本与评分规则不变；不得执行下面的 Notion 读写步骤，也不要失败后回退到 Notion。用户明确要求 Notion 时或尚未配置 Outline 时保留以下 Notion 流程。

# Notion 每日论文推荐

## 不变的研究规则

- 保持现有 `scripts/search_arxiv.py` 检索、关键词过滤、领域优先级与评分实现不变：搜索最近 30 天 arXiv 新论文及过去一年 Semantic Scholar 热门论文，按实际脚本输出的权重评分，默认取前 10 篇。
- 对所有论文统一提供作者、机构、来源链接、已有笔记、一个最相关 teaser/overview 图（可用时）、一句话总结、核心贡献、关键结果。图需准确放在对应论文条目中，附图注；无法获取则跳过、不伪造。
- 开头给总体趋势、研究热点、阅读建议。默认使用 Notion 配置里的 `language`（缺失时中文），支持用户指定日期。
- 不自动调用 `paper-analyze`，不因发布到 Notion 而改变阅读深度或自动精读。

## 存储与配置

Notion 是配置、既有笔记和报告的唯一持久存储；不读取或写入 Obsidian Vault、本地数据库、已有本地论文目录或旧 JSON 缓存。网络/权限失败时停止，不回退到本地旧数据。仅在临时目录保存搜索 JSON、临时 YAML、图像与输出草稿；完成或失败后清理。不要将密钥写入文件或输出。

读取 `../paper-analyze/references/notion.md` 获取 Notion 凭据、页面检索、查重和发布命令。Notion 已有的研究配置页面包含语言、research_domains、excluded_keywords；用 `notion_store.py config` 拉到本次临时目录以供原搜索脚本使用。使用有 PyYAML 的 Python；不要以默认值覆盖无法读取的配置。

## 执行

1. 明确目标日期，创建仅用于本次运行的临时工作目录 `<work>`，权限限制为当前用户。先读取 Notion 配置，并使用 `notion_store.py list --kind daily` 查询每日推荐目标父页面的已有报告；同日期已有报告时不覆盖，向用户报告现有链接（除非用户明确要求针对性更新）。日报列表只读取父页面的直接子页标题，不打开历史日报正文；论文查重留到步骤 4 一次批量执行，不提前逐篇扫描，不扫描本地。
2. 保持原搜索程序和参数；以下 `<python>` 必须能导入 PyYAML：

   ```bash
   <python> "$HOME/.codex/skills/paper-analyze/scripts/notion_store.py" config --output "<work>/research.yaml"
   <python> "$HOME/.codex/skills/start-my-day/scripts/search_arxiv.py" \
     --config "<work>/research.yaml" --output "<work>/arxiv_filtered.json" \
     --max-results 500 --top-n 10 --categories "cs.AI,cs.LG,cs.CL,cs.CV,cs.MM,cs.MA,cs.RO" \
     --target-date "<YYYY-MM-DD>"
   ```

3. 阅读输出，按实际结果与评分撰写推荐；不能从摘要得出事实时写未知。对 top-10 用 `scripts/fetch_paper_figures.py --ids "<id1,id2,...>" --output-dir "<work>/images" --index "<work>/figures_index.json"` 抓图，结合 caption 挑选，不调用深度精读。使用普通 Markdown 指向工作目录内图片（例如 `![图注](images/xxx.png)`），以便发布器在对应位置上传。
4. 收集本次推荐论文的全部 arXiv ID，一次执行 `notion_store.py find-many --arxiv-ids <id1> <id2> ...` 批量查重；不得在 top-10 循环中反复执行单篇 `find`。脚本只读取一次最新标题清单并在进程内匹配，结果只含各 ID 的匹配摘要；不需要查看或补充已有笔记时，不读取它们的正文。引用真实 Notion 页面 URL，不能伪造 Obsidian wikilink。为本次报告写 `<work>/daily.md`（中文标题 `YYYY-MM-DD论文推荐`，英文 `YYYY-MM-DD-paper-recommendations`），注明原始论文链接及评分证据边界。已有报告/笔记不会被静默覆盖。
5. 调用 `notion_publish.py --work-dir "<work>" --note "<work>/daily.md" --kind daily --title "<上述标题>"` 直接创建 Notion 页面。报告实际返回的 `created`、`exists`、`partial` 或错误，核对图片及链接；最终向用户提供 Notion URL。清理临时工作目录。
