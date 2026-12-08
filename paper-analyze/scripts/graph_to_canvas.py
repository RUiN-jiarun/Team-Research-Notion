#!/usr/bin/env python3
"""将 PaperGraph/graph_data.json 导出为 Obsidian Canvas 文件。

节点按领域分列、按质量分排序；边按双向去重后连线。
用法:
    python graph_to_canvas.py --vault "/path/to/vault" \
        [--graph "20_Research/PaperGraph/graph_data.json"] \
        [--output "20_Research/PaperGraph/PaperGraph.canvas"]
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s", datefmt="%H:%M:%S")
logger = logging.getLogger(__name__)

NODE_W, NODE_H = 400, 300
COL_GAP, ROW_GAP = 480, 160
# Canvas 颜色代码: 1红 2橙 3黄 4绿 5青 6紫
PALETTE = ["5", "2", "4", "6", "1", "3"]
EDGE_LABELS = {"related": "相关"}


def find_note_file(papers_dir: Path, node_id: str) -> Path | None:
    """按 <id> - *.md 命名约定定位笔记文件，退化为包含 id 的任意 md。"""
    for pattern in (f"{node_id} - *.md", f"*{node_id}*.md"):
        matches = sorted(papers_dir.rglob(pattern))
        matches = [m for m in matches if "images" not in m.parts]
        if matches:
            return matches[0]
    return None


def build_layout(nodes: list[dict]) -> tuple[dict[str, dict], dict[str, str]]:
    """按领域分列布局，返回 {node_id: {"x","y","cx","cy"}} 与 {domain: color}。"""
    domains = sorted({n.get("domain", "--") for n in nodes})
    color_of = {d: PALETTE[i % len(PALETTE)] for i, d in enumerate(domains)}

    by_domain: dict[str, list[dict]] = {}
    for n in nodes:
        by_domain.setdefault(n.get("domain", "--"), []).append(n)
    for members in by_domain.values():
        members.sort(key=lambda n: (-float(n.get("quality_score") or 0), n.get("title", "")))

    step_x, step_y = NODE_W + COL_GAP, NODE_H + ROW_GAP
    max_rows = max(len(m) for m in by_domain.values())
    layout = {}
    for col, domain in enumerate(domains):
        for row, n in enumerate(by_domain[domain]):
            x = col * step_x - (len(domains) - 1) * step_x / 2
            y = row * step_y - (max_rows - 1) * step_y / 2
            layout[n["id"]] = {"x": x, "y": y, "cx": x + NODE_W / 2, "cy": y + NODE_H / 2}
    return layout, color_of


def edge_sides(src: dict, dst: dict) -> tuple[str, str]:
    dx, dy = dst["cx"] - src["cx"], dst["cy"] - src["cy"]
    if abs(dx) >= abs(dy) * 1.5:
        return ("right", "left") if dx > 0 else ("left", "right")
    return ("bottom", "top") if dy > 0 else ("top", "bottom")


def main() -> int:
    parser = argparse.ArgumentParser(description="Export PaperGraph to Obsidian Canvas")
    parser.add_argument("--vault", required=True, help="Obsidian vault 路径")
    parser.add_argument("--graph", default="20_Research/PaperGraph/graph_data.json")
    parser.add_argument("--output", default="20_Research/PaperGraph/PaperGraph.canvas")
    args = parser.parse_args()

    vault = Path(args.vault).expanduser()
    graph_path = vault / args.graph
    papers_dir = vault / "20_Research" / "Papers"
    out_path = vault / args.output

    try:
        graph = json.loads(graph_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        logger.error("读取图谱失败: %s", exc)
        return 1

    nodes = graph.get("nodes", [])
    edges = graph.get("edges", [])
    if not nodes:
        logger.warning("图谱为空，未生成 canvas")
        return 0

    layout, color_of = build_layout(nodes)

    canvas_nodes = []
    file_count = 0
    for n in nodes:
        pos = layout[n["id"]]
        color = color_of.get(n.get("domain", "--"))
        base = {"id": n["id"], "x": pos["x"], "y": pos["y"], "width": NODE_W, "height": NODE_H}
        note_file = find_note_file(papers_dir, n["id"]) if papers_dir.is_dir() else None
        if note_file is not None:
            canvas_nodes.append({
                **base, "type": "file", "file": note_file.relative_to(vault).as_posix(),
                "subpath": "", "vault": False, "color": color,
            })
            file_count += 1
        else:
            text = f"## {n.get('title', '--')}\n- {n.get('source_url', '--')}\n- {n.get('domain', '--')} · 评分 {n.get('quality_score', '--')}"
            canvas_nodes.append({**base, "type": "text", "text": text, "color": color})

    # 双向去重：同一对节点只画一条线
    seen_pairs: set[frozenset] = set()
    canvas_edges = []
    for e in edges:
        src_id, dst_id = e.get("source"), e.get("target")
        if not src_id or not dst_id or src_id not in layout or dst_id not in layout:
            continue
        pair = frozenset((src_id, dst_id))
        if pair in seen_pairs:
            continue
        seen_pairs.add(pair)
        from_side, to_side = edge_sides(layout[src_id], layout[dst_id])
        label = EDGE_LABELS.get(e.get("type", ""), e.get("type", ""))
        edge = {
            "id": f"edge-{len(canvas_edges) + 1}",
            "fromNode": src_id, "fromSide": from_side,
            "toNode": dst_id, "toSide": to_side,
        }
        if label:
            edge["label"] = label
        canvas_edges.append(edge)

    canvas = {"nodes": canvas_nodes, "edges": canvas_edges, "fmt": 1}
    try:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(canvas, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError as exc:
        logger.error("写入 canvas 失败: %s", exc)
        return 1

    logger.info(
        "已生成 %s（文件节点 %d/%d，边 %d）",
        out_path, file_count, len(nodes), len(canvas_edges),
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
