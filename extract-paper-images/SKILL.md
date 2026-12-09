---
name: extract-paper-images
description: 从 arXiv ID、公开 PDF URL 或本地 PDF 提取架构图、方法图和实验图，供 Outline 或 Notion 研究笔记使用。Use when the user asks to extract figures or another research skill needs embeddable images.
---

# 研究文档图片提取

只把本次提取结果保存到私有临时工作目录，不读取或写入 Obsidian Vault，不建立本地图片数据库。可读取用户明确提供的本地 PDF。作为 `paper-analyze` 子流程时，由调用方负责将选中图片嵌入当前配置的目标知识库正文；独立请求时，如用户要求持久保存，创建或更新用户指定的知识库页面，或询问目标，不能声称临时文件是持久输出。Outline 使用 `../paper-analyze/references/outline.md`，Notion 使用 `../paper-analyze/references/notion.md`。

1. 支持合法 arXiv ID/link、返回 PDF 的公开 HTTP(S) URL 和已存在的本地 PDF。普通网页先用 `../paper-analyze/scripts/resolve_source.py` 定位 PDF；无法获取则报告。
2. 在 `<work>/images` 执行：

   ```bash
   <python> "$HOME/.codex/skills/extract-paper-images/scripts/extract_images.py" \
     "<arxiv-id-or-pdf-url-or-local-pdf>" "<work>/images" "<work>/images/index.md"
   ```

   arXiv 源码图片优先，figure PDF 次之，论文 PDF 回退。检查索引与图像可读性，优先架构、方法、主结果和消融图，过滤 logo、小图、重复或裁剪错误；不要伪造。
3. 将 3–5 张最有价值的图片通过当前目标知识库发布器上传到正文相应位置，紧跟图注；文件失败、格式或大小限制须报告。结束后清理临时目录。
