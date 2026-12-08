#!/usr/bin/env python3
"""Configure three Notion destinations from page links, without storing tokens."""
import argparse
import json
import os
import re
import tempfile
import notion_publish as n
import notion_store as store


def configure(research, papers, daily, token):
    values = {
        'NOTION_RESEARCH_CONFIG_PAGE_ID': n.normalize_id(research),
        'NOTION_PAPERS_PARENT_PAGE_ID': n.normalize_id(papers),
        'NOTION_DAILY_PARENT_PAGE_ID': n.normalize_id(daily),
    }
    if not token:
        raise n.NotionError('Notion token is missing; configure the environment or Keychain first.')
    # Preflight is read-only and all destinations must be readable before writing
    # local settings. Access to the parent doesn't imply access to a sibling page.
    for key, pid in values.items():
        page = n.request('GET', '/pages/' + pid, token)
        if page.get('object') != 'page':
            raise n.NotionError(f'{key} is not a Notion page.')
        if key != 'NOTION_RESEARCH_CONFIG_PAGE_ID' and page.get('parent', {}).get('type') in {'database_id', 'data_source_id'}:
            raise n.NotionError(f'{key} must be a regular page, not a database item.')
        n.page_blocks(pid, token)
    markdown = store.read_markdown(values['NOTION_RESEARCH_CONFIG_PAGE_ID'], token)
    if len(re.findall(r'(?ms)^`{3,}ya?ml\s*\n(.*?)\n`{3,}\s*$', markdown)) != 1:
        raise n.NotionError('Research page must contain exactly one YAML code block.')
    conflicts = [key for key, value in values.items() if os.environ.get(key) and n.normalize_id(os.environ[key]) != value]
    current = n.settings()
    current.update(values)
    # Preserve unrelated fields. Atomic replacement prevents a partial settings file.
    fd, tmp = tempfile.mkstemp(prefix='.notion-settings-', dir=str(n.SETTINGS_FILE.parent))
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, 'w', encoding='utf-8') as handle:
            json.dump(current, handle, ensure_ascii=False, indent=2)
            handle.write('\n')
        os.replace(tmp, n.SETTINGS_FILE)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    return {'status': 'configured', 'pages': values, 'read_access': 'verified',
            'write_access': 'not_tested', 'environment_overrides': conflicts}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--research', required=True, help='Research Interests page URL or UUID')
    parser.add_argument('--papers', required=True, help='Paper Notes parent page URL or UUID')
    parser.add_argument('--daily', required=True, help='Daily Arxiv parent page URL or UUID')
    args = parser.parse_args()
    try:
        print(json.dumps(configure(args.research, args.papers, args.daily, n.notion_token()), ensure_ascii=False))
        return 0
    except (n.NotionError, OSError, ValueError) as exc:
        print(json.dumps({'status': 'error', 'message': str(exc)}, ensure_ascii=False))
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
