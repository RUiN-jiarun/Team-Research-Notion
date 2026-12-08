#!/usr/bin/env python3
"""Fetch one teaser/overview figure per arXiv paper from its HTML version.

Used by the start-my-day skill to attach a single most-relevant figure
(usually Figure 1) to each recommended paper in the daily note.

Usage:
    python scripts/fetch_paper_figures.py \
        --ids "2609.05266,2609.04264:2,2609.04893" \
        --output-dir "/path/to/vault/10_Daily/images/2026-09-08论文推荐" \
        --index figures_index.json

Per-id figure override: append ":N" after an id to grab figure N instead
of the default Figure 1 (e.g. "2609.04264:2").

Output: images saved as {arxiv_id}_fig{N}.{ext}; a JSON index mapping each
id to {file, caption, width, height} or null (paper skipped on failure).
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
import urllib.error
from urllib.parse import urljoin

try:
    from PIL import Image
    HAS_PIL = True
except ImportError:
    HAS_PIL = False

CURL = shutil.which("curl")


def log(msg):
    print(msg, file=sys.stderr, flush=True)


def http_get(url, timeout, retries=3):
    """GET a URL, return (body_bytes_or_None_if_404, final_url).

    Prefers curl: some sandboxed environments reject Python's TLS stack
    while curl works fine. Falls back to urllib when curl is unavailable.
    """
    if CURL:
        with tempfile.NamedTemporaryFile(delete=False) as tmp:
            tmp_path = tmp.name
        try:
            cmd = [
                CURL, "-sL", "--max-time", str(timeout),
                "--retry", str(retries), "--retry-delay", "2",
                "--retry-all-errors",
                "-w", "%{http_code} %{url_effective}",
                "-o", tmp_path, url,
            ]
            proc = subprocess.run(cmd, capture_output=True)
            meta = proc.stdout.decode("utf-8", "ignore").strip()
            if not meta:
                raise OSError(f"curl failed (exit {proc.returncode}) for {url}")
            code, eff_url = (meta.split(" ", 1) + [url])[:2]
            with open(tmp_path, "rb") as f:
                body = f.read()
            if code == "404":
                return None, eff_url  # definitive: no HTML version
            if code.startswith(("2", "3")) and body:
                return body, eff_url
            raise OSError(f"curl HTTP {code} for {url}")
        finally:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
    last_err = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "start-my-day-figure-fetcher"})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read(), resp.geturl()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None, url
            last_err = e
        except (urllib.error.URLError, OSError) as e:
            last_err = e
        if attempt < retries - 1:
            time.sleep(2 * (attempt + 1))
    raise last_err


def parse_figures(html):
    """Return list of (img_src, caption_text, paper_figure_number_or_None).

    Primary source: <figure> blocks containing an <img> (with <figcaption>).
    Fallback: some LaTeXML renderings leave bare <img class="ltx_graphics">
    outside figure blocks; take those when no figure blocks carry images.
    """
    figures = []
    for block in re.findall(r'<figure[^>]*>(.*?)</figure>', html, re.S):
        imgs = re.findall(r'<img[^>]+?src="([^"]+)"[^>]*>', block)
        if not imgs:
            continue
        cap_m = re.search(r'<figcaption[^>]*>(.*?)</figcaption>', block, re.S)
        cap, fig_no = "", None
        if cap_m:
            cap = re.sub(r"<[^>]+>", " ", cap_m.group(1))
            cap = re.sub(r"\s+", " ", cap).strip()
            tag_m = re.match(r"Figure\s*(\d+)\s*:\s*", cap, flags=re.I)
            if tag_m:
                fig_no = int(tag_m.group(1))
                cap = cap[tag_m.end():]
        figures.append((imgs[0], cap, fig_no))
    if not figures:
        for m in re.finditer(r'<img[^>]+class="[^"]*ltx_graphics[^"]*"[^>]*>', html):
            src_m = re.search(r'src="([^"]+)"', m.group(0))
            if not src_m or src_m.group(1).startswith(("/static/", "http")):
                continue
            figures.append((src_m.group(1), "", None))
    return figures


def first_caption_sentence(caption, limit=180):
    if not caption:
        return ""
    # cut at first sentence end or hard limit, whichever comes first
    m = re.match(r"(.+?[.!?])(\s|$)", caption)
    sent = m.group(1) if m else caption[:limit]
    if len(sent) > limit:
        sent = sent[: limit - 1].rstrip() + "…"
    return sent


def img_too_small(src, min_width):
    """Heuristic: some arXiv assets encode size like x1.png.860x360.png."""
    m = re.search(r"\.(\d{2,4})x(\d{2,4})\.(?:png|jpg|jpeg|gif)$", src)
    return bool(m and int(m.group(1)) < min_width)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--ids", required=True,
                    help='Comma-separated arXiv ids; optional ":N" suffix picks figure N')
    ap.add_argument("--output-dir", required=True, help="Directory to save images")
    ap.add_argument("--max-width", type=int, default=1200,
                    help="Downsample images wider than this (default 1200)")
    ap.add_argument("--min-width", type=int, default=300,
                    help="Skip images that look smaller than this (default 300)")
    ap.add_argument("--timeout", type=int, default=40)
    ap.add_argument("--sleep", type=float, default=1.0, help="Pause between papers")
    ap.add_argument("--index", help="Optional path for the JSON result index")
    args = ap.parse_args()

    if not HAS_PIL:
        log("[WARN] Pillow not installed - images saved without downsampling")

    os.makedirs(args.output_dir, exist_ok=True)
    results = {}

    for token in [t.strip() for t in args.ids.split(",") if t.strip()]:
        m = re.match(r"^(\d{4}\.\d{4,5})(?::(\d+))?$", token)
        if not m:
            log(f"[SKIP] unparsable id token: {token}")
            continue
        pid, want = m.group(1), int(m.group(2)) if m.group(2) else 1

        try:
            html, page_url = http_get(f"https://arxiv.org/html/{pid}", args.timeout)
            if html is None:
                log(f"[MISS] {pid}: no HTML version on arXiv")
                results[pid] = None
                continue
            figures = parse_figures(html.decode("utf-8", "ignore"))
            if not figures:
                log(f"[MISS] {pid}: no <figure> with <img> found")
                results[pid] = None
                continue

            # pick the wanted figure; fall through tiny candidates
            candidates = [figures[want - 1]] if want <= len(figures) else []
            if not candidates or img_too_small(candidates[0][0], args.min_width):
                candidates = [f for f in figures if not img_too_small(f[0], args.min_width)] or figures[:1]

            src, caption, fig_no = candidates[0]
            img_url = urljoin(page_url, src)
            data, _ = http_get(img_url, args.timeout)
            if data is None or len(data) < 2000:
                log(f"[MISS] {pid}: image download failed or empty")
                results[pid] = None
                continue

            ext = os.path.splitext(src)[1].lower().lstrip(".") or "png"
            if ext not in ("png", "jpg", "jpeg", "gif"):
                ext = "png"
            if fig_no is None:
                fig_no = want
            fname = f"{pid}_fig{fig_no}.{ext}"
            path = os.path.join(args.output_dir, fname)

            width = height = 0
            if HAS_PIL:
                import io
                img = Image.open(io.BytesIO(data))
                width, height = img.size
                if width < args.min_width and len(candidates) > 1:
                    log(f"[WARN] {pid}: figure {fig_no} only {width}px wide")
                if width > args.max_width:
                    ratio = args.max_width / width
                    img = img.resize((args.max_width, int(height * ratio)), Image.LANCZOS)
                    if ext == "jpg":
                        ext = "jpeg"
                    img.save(path, ext.upper(), quality=90)
                else:
                    with open(path, "wb") as f:
                        f.write(data)
            else:
                with open(path, "wb") as f:
                    f.write(data)

            results[pid] = {
                "file": fname,
                "caption": first_caption_sentence(caption),
                "full_caption": caption[:500],
                "width": width,
                "height": height,
            }
            log(f"[OK] {pid}: {fname} ({width}x{height})")

        except Exception as e:
            log(f"[MISS] {pid}: {type(e).__name__}: {e}")
            results[pid] = None

        time.sleep(args.sleep)

    if args.index:
        with open(args.index, "w", encoding="utf-8") as f:
            json.dump(results, f, ensure_ascii=False, indent=1)
    ok = sum(1 for v in results.values() if v)
    log(f"[DONE] {ok}/{len(results)} figures fetched")
    print(json.dumps(results, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
