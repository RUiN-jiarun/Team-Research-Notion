#!/usr/bin/env python3
"""Publish an existing Obsidian Markdown note to Notion without changing it.

Uses Notion's Markdown API and places local figures at their original positions. No third-party
Python dependencies or configuration files containing credentials are required.
"""
import argparse
import json
import mimetypes
import os
from pathlib import Path
import re
import sys
import subprocess
import urllib.error
import urllib.parse
import urllib.request
import uuid

# Imports from companion scripts must share the same NotionError class when
# this file is executed as a CLI rather than imported as a module.
if __name__ == '__main__':
    sys.modules['notion_publish'] = sys.modules[__name__]

API = 'https://api.notion.com/v1'
VERSION = '2026-12-01'
SETTINGS_FILE = Path(__file__).resolve().parent.parent / 'notion_settings.json'
MAX_UPLOAD = 20 * 1024 * 1024
IMAGE_EXTENSIONS = {'.png', '.jpg', '.jpeg', '.gif', '.webp', '.svg', '.bmp', '.tif', '.tiff', '.avif'}
WIKI_IMAGE = re.compile(r'^\s*!\[\[([^\]]+)\]\]\s*$')
MD_IMAGE = re.compile(r'^\s*!\[([^\]]*)\]\(([^)]+)\)\s*$')
WIKI_LINK = re.compile(r'(?<!!)\[\[([^\]]+)\]\]')


def settings():
    if not SETTINGS_FILE.exists():
        return {}
    try:
        data = json.loads(SETTINGS_FILE.read_text(encoding='utf-8'))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError) as exc:
        raise NotionError('Cannot read Notion settings file.') from exc


KEYCHAIN_SERVICE = 'codex-paper-notion'
KEYCHAIN_ACCOUNT = 'paper-sync'


def notion_token():
    """Prefer process environment; use the macOS Keychain if configured."""
    token = os.environ.get('NOTION_TOKEN') or os.environ.get('NOTION_API_KEY')
    if token:
        return token
    if sys.platform == 'darwin' and Path('/usr/bin/security').is_file():
        try:
            result = subprocess.run(['/usr/bin/security', 'find-generic-password',
                                     '-s', KEYCHAIN_SERVICE, '-a', KEYCHAIN_ACCOUNT, '-w'],
                                    capture_output=True, text=True, timeout=12, check=False)
            if result.returncode == 0 and result.stdout.strip():
                return result.stdout.strip()
        except (OSError, subprocess.TimeoutExpired):
            pass
    return None


def parent_id(kind):
    key = 'NOTION_DAILY_PARENT_PAGE_ID' if kind == 'daily' else 'NOTION_PAPERS_PARENT_PAGE_ID'
    config = settings()
    # A role-specific destination beats a generic fallback, regardless of source.
    return os.environ.get(key) or config.get(key) or os.environ.get('NOTION_PARENT_PAGE_ID') or config.get('NOTION_PARENT_PAGE_ID')


class NotionError(Exception):
    pass


def request(method, path, token, data=None, content_type='application/json'):
    headers = {'Authorization': 'Bearer ' + token, 'Notion-Version': VERSION}
    if data is not None:
        headers['Content-Type'] = content_type
        if content_type == 'application/json':
            data = json.dumps(data, ensure_ascii=False).encode('utf-8')
    req = urllib.request.Request(API + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=60) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        # Do not print server-supplied body, which may contain private content.
        raise NotionError(f'Notion HTTP {exc.code} for {method} {path.split("?")[0]}') from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise NotionError(f'Notion connection failed for {method} {path.split("?")[0]}: {type(exc).__name__}') from exc


def normalize_id(value):
    """Accept a page UUID or an official Notion page link (never a query-string ID)."""
    if not isinstance(value, str):
        raise NotionError('Provide a Notion page URL or page UUID.')
    value = value.strip()
    try:
        return str(uuid.UUID(value))
    except (ValueError, AttributeError):
        pass
    url = urllib.parse.urlparse(value)
    host = (url.hostname or '').lower()
    allowed = {'notion.so', 'www.notion.so', 'notion.com', 'www.notion.com', 'app.notion.com'}
    if url.scheme != 'https' or not (host in allowed or host.endswith('.notion.site')):
        raise NotionError('Page URL must be an official HTTPS Notion link or a UUID.')
    path = urllib.parse.unquote(url.path).rstrip('/')
    # Notion page links end with a 32-character or hyphenated UUID. Ignore query
    # parameters and fragments so a block ID cannot replace the page ID.
    match = re.search(r'(?:^|[-/])([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}|[0-9a-fA-F]{32})$', path)
    if not match:
        raise NotionError('The Notion page link does not contain a page UUID.')
    try:
        return str(uuid.UUID(match.group(1)))
    except ValueError as exc:
        raise NotionError('Invalid Notion page UUID.') from exc


def safe_image_path(ref, note, vault):
    """Resolve uniquely within the vault; never follow references outside it."""
    ref = urllib.parse.unquote(ref.strip()).split('|', 1)[0].strip()
    path = Path(ref)
    if not ref or path.suffix.lower() not in IMAGE_EXTENSIONS or path.is_absolute():
        return None, f'Cannot resolve local image: {ref}'
    roots = [note.parent / path, note.parent / 'images' / path,
             note.parent / note.stem / 'images' / path, vault / path]
    candidates = []
    for candidate in roots:
        candidate = candidate.resolve()
        if candidate.is_relative_to(vault) and candidate.is_file() and candidate not in candidates:
            candidates.append(candidate)
    if not candidates and len(path.parts) == 1:
        for candidate in vault.rglob(path.name):
            candidate = candidate.resolve()
            if candidate.is_relative_to(vault) and candidate.is_file() and candidate not in candidates:
                candidates.append(candidate)
                if len(candidates) > 1:
                    break
    if len(candidates) != 1:
        return None, f'Image missing or ambiguous: {ref}'
    return candidates[0], None


def collapse_frontmatter(text):
    """Move a leading YAML frontmatter block into a collapsed Notion toggle.

    Preserve the metadata literally, without parsing or inventing YAML fields.
    Documents with no complete leading frontmatter are returned unchanged.
    """
    lines = text.splitlines(keepends=True)
    if not lines or lines[0].lstrip('\ufeff').strip() != '---':
        return text
    end = next((i for i in range(1, len(lines)) if lines[i].strip() == '---'), None)
    if end is None:
        return text
    metadata = ''.join(lines[1:end]).rstrip('\r\n')
    longest = max((len(x) for x in re.findall(r'`+', metadata)), default=0)
    fence = '`' * max(3, longest + 1)
    toggle = f'<toggle>\n📋 元数据\n\n{fence}yaml\n{metadata}\n{fence}\n</toggle>\n\n'
    return toggle + ''.join(lines[end + 1:]).lstrip('\r\n')


def prepare_markdown(text, note, vault):
    """Keep prose unchanged; adapt Obsidian links and collect local figure embeds."""
    lines = collapse_frontmatter(text).splitlines(keepends=True)
    output, images, warnings = [], [], []
    fence = None
    for line in lines:
        marker = re.match(r'^\s*(`{3,}|~{3,})', line)
        if marker:
            run = marker.group(1)
            if fence is None:
                fence = (run[0], len(run))
            elif run[0] == fence[0] and len(run) >= fence[1]:
                fence = None
            output.append(line)
            continue
        if fence:
            output.append(line)
            continue
        match = WIKI_IMAGE.match(line.rstrip('\r\n'))
        normal = MD_IMAGE.match(line.rstrip('\r\n')) if not match else None
        if match or normal:
            ref = match.group(1).split('|', 1)[0] if match else normal.group(2)
            if re.match(r'^https?://', ref, re.I):
                output.append(line if normal else f'![图片]({ref})\n')
                continue
            image, error = safe_image_path(ref, note, vault)
            if error:
                warnings.append(error)
                output.append(f'[本地图像未能导入: {ref}]\n\n')
            else:
                marker = 'NOTION_IMAGE_' + uuid.uuid4().hex
                images.append((ref, image, marker))
                output.append(f'\n\n[{marker}: {ref}]\n\n')
            continue
        # Obsidian internal links have no stable Notion counterpart. Keep their label,
        # not a misleading URL. Existing ordinary web links remain untouched.
        line = WIKI_LINK.sub(lambda m: m.group(1).split('|', 1)[-1], line)
        output.append(line)
    return ''.join(output), images, warnings


def find_existing(parent, title, token):
    cursor = None
    while True:
        query = '?page_size=100' + ('&start_cursor=' + urllib.parse.quote(cursor) if cursor else '')
        result = request('GET', f'/blocks/{parent}/children{query}', token)
        for item in result.get('results', []):
            if item.get('type') == 'child_page' and item.get('child_page', {}).get('title') == title and not item.get('archived'):
                return item.get('id')
        if not result.get('has_more'):
            return None
        cursor = result.get('next_cursor')
        if not cursor:
            raise NotionError('Notion returned a paginated result without a cursor.')


def upload_image(path, token):
    if path.stat().st_size > MAX_UPLOAD:
        raise NotionError('Image exceeds the 20 MiB single-upload limit.')
    mime = mimetypes.guess_type(path.name)[0] or 'application/octet-stream'
    created = request('POST', '/file_uploads', token,
                      {'mode': 'single_part', 'filename': path.name, 'content_type': mime})
    file_id = created.get('id')
    if not file_id:
        raise NotionError('Notion did not return a file upload ID.')
    boundary = '----CodexNotion' + uuid.uuid4().hex
    # RFC 7578: strip quotes/newlines from the header; filename is supplied at creation too.
    filename = path.name.replace('"', '_').replace('\r', '_').replace('\n', '_')
    payload = (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{filename}"\r\n'
               f'Content-Type: {mime}\r\n\r\n').encode('utf-8') + path.read_bytes() + f'\r\n--{boundary}--\r\n'.encode('ascii')
    sent = request('POST', f'/file_uploads/{file_id}/send', token, payload,
                   f'multipart/form-data; boundary={boundary}')
    if sent.get('status') != 'uploaded':
        raise NotionError('Notion did not confirm the image upload.')
    return file_id


def page_blocks(page_id, token):
    blocks, cursor = [], None
    while True:
        query = '?page_size=100' + ('&start_cursor=' + urllib.parse.quote(cursor) if cursor else '')
        result = request('GET', f'/blocks/{page_id}/children{query}', token)
        blocks.extend(result.get('results', []))
        if not result.get('has_more'):
            return blocks
        cursor = result.get('next_cursor')
        if not cursor:
            raise NotionError('Notion returned a paginated result without a cursor.')


def paragraph_text(block):
    if block.get('type') != 'paragraph':
        return ''
    return ''.join(item.get('plain_text', '') for item in block.get('paragraph', {}).get('rich_text', []))


def insert_image_at_marker(page_id, marker_id, file_id, ref, token):
    block = {'object': 'block', 'type': 'image', 'image': {'type': 'file_upload',
             'file_upload': {'id': file_id},
             'caption': [{'type': 'text', 'text': {'content': ref[:2000]}}]}}
    request('PATCH', f'/blocks/{page_id}/children', token,
            {'children': [block], 'position': {'type': 'after_block', 'after_block': {'id': marker_id}}})
    # Some API versions return partial blocks without type. Read back the parent
    # and verify the actual block immediately after the marker instead.
    blocks = page_blocks(page_id, token)
    marker_indexes = [i for i, b in enumerate(blocks) if b.get('id') == marker_id]
    if len(marker_indexes) != 1 or marker_indexes[0] + 1 >= len(blocks):
        raise NotionError('Image position could not be verified; inspect the page before retrying.')
    inserted = blocks[marker_indexes[0] + 1]
    caption = ''.join(item.get('plain_text', '') for item in inserted.get('image', {}).get('caption', []))
    if inserted.get('type') != 'image' or caption != ref[:2000] or not inserted.get('id'):
        raise NotionError('Image insertion could not be verified; inspect the page before retrying.')
    return inserted['id']


def publish(note, vault, parent, token, title):
    parent = normalize_id(parent)
    text = note.read_text(encoding='utf-8')
    markdown, images, warnings = prepare_markdown(text, note, vault)
    existing = find_existing(parent, title, token)
    if existing:
        return {'status': 'exists', 'page_id': existing,
                'url': 'https://www.notion.so/' + existing.replace('-', ''),
                'warnings': ['A same-title child page already exists; no update was made.']}
    payload = {'parent': {'type': 'page_id', 'page_id': parent},
               'properties': {'title': {'type': 'title', 'title': [{'type': 'text', 'text': {'content': title}}]}},
               'markdown': markdown, 'markdown_version': 'v2'}
    # Never automatically retry page creation: timeouts can still mean it was created.
    page = request('POST', '/pages', token, payload)
    page_id = page.get('id')
    if not page_id:
        raise NotionError('Notion returned no page ID. Check the parent before retrying.')
    uploaded = 0
    try:
        blocks = page_blocks(page_id, token) if images else []
    except NotionError as exc:
        warnings.append(f'Could not locate image positions: {exc}')
        blocks = []
    for ref, path, marker in images:
        try:
            expected = f'[{marker}: {ref}]'
            matches = [b for b in blocks if paragraph_text(b) == expected]
            if len(matches) != 1:
                raise NotionError('Image position marker is missing or ambiguous.')
            marker_id = matches[0]['id']
            file_id = upload_image(path, token)
            insert_image_at_marker(page_id, marker_id, file_id, ref, token)
            uploaded += 1
            try:
                request('DELETE', f'/blocks/{marker_id}', token)
            except NotionError as exc:
                warnings.append(f'Image is in position but its marker could not be removed ({ref}): {exc}')
        except (NotionError, OSError) as exc:
            warnings.append(f'Image placement failed ({ref}): {exc}')
    return {'status': 'partial' if warnings else 'created', 'page_id': page_id,
            'url': page.get('url'), 'images_uploaded': uploaded, 'warnings': warnings}


def publish_paper(note, vault, parent, token, title, topic=None):
    """Deduplicate across the full paper tree before routing into a topic page."""
    import notion_store as store
    import notion_topics as topics
    import outline_client as outline
    fields = outline.note_metadata(note.read_text(encoding='utf-8'))
    from paper_naming import paper_title
    try:
        title = paper_title(title, fields)
    except ValueError as exc:
        raise NotionError(str(exc)) from exc
    matches = store.find_notes(token, parent, paper_id=fields.get('arxiv_id', ''),
                               document_id=fields.get('document_id', ''),
                               source_url=fields.get('source_url', ''),
                               title=fields.get('title') or title)
    if matches:
        return {'status': 'exists', 'matches': matches,
                'warnings': ['Existing matching paper(s); no page was created.']}
    try:
        chosen = outline.normalize_topic(topic) if topic else outline.infer_topic(title, fields)
    except outline.OutlineError as exc:
        raise NotionError(str(exc)) from exc
    target = topics.ensure_topic(parent, token, chosen)
    result = publish(note, vault, target['id'], token, title)
    result.update({'topic': chosen, 'topic_page': target['title'],
                   'topic_url': 'https://www.notion.so/' + target['id'].replace('-', '')})
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--note', required=True, help='Existing Obsidian Markdown note')
    parser.add_argument('--work-dir', help='Temporary staging directory containing note and assets')
    parser.add_argument('--vault', default=None, help='Legacy: Obsidian vault root')
    parser.add_argument('--kind', choices=('daily', 'paper'), required=True)
    parser.add_argument('--title', help='Notion title (defaults to note filename)')
    parser.add_argument('--topic', help='Primary research topic (paper only)')
    args = parser.parse_args()
    token = notion_token()
    parent = parent_id(args.kind)
    try:
        staging = args.work_dir or args.vault
        if not token or not parent or not staging:
            raise NotionError('Missing Notion token (environment or Keychain), parent page ID, or --work-dir.')
        vault = Path(staging).expanduser().resolve(strict=True)
        note = Path(args.note).expanduser().resolve(strict=True)
        if not vault.is_dir() or not note.is_file() or not note.is_relative_to(vault) or note.suffix.lower() != '.md':
            raise NotionError('Note must be an existing Markdown file within the staging directory.')
        title = args.title or note.stem
        if not title or len(title) > 2000:
            raise NotionError('Title must contain 1–2000 characters.')
        if args.kind == 'daily' and args.topic:
            raise NotionError('--topic is only supported for paper notes.')
        result = (publish_paper(note, vault, parent, token, title, args.topic)
                  if args.kind == 'paper' else publish(note, vault, parent, token, title))
        print(json.dumps(result, ensure_ascii=False))
        return 0 if result['status'] == 'created' else 2
    except (NotionError, OSError, UnicodeError) as exc:
        print(json.dumps({'status': 'error', 'message': str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
