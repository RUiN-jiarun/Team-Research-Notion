"""Canonical page titles shared by Notion and Outline paper publishers."""
import re

ARXIV_ID = re.compile(r'^(\d{4}\.\d{4,5})(?:v\d+)?$', re.I)
PREFIX = re.compile(r'^(\d{4}\.\d{4,5})(?:v\d+)?\s*[-–—]\s*(.+)$', re.I)
SUFFIX = re.compile(r'^(.*?)\s*\((\d{4}\.\d{4,5})(?:v\d+)?\)\s*$', re.I)


def paper_title(title, metadata):
    """Prefix explicit arXiv IDs; do not infer or invent IDs for other sources."""
    if not isinstance(title, str) or not title.strip():
        raise ValueError('Paper title must not be empty.')
    name = title.strip()
    raw = (metadata.get('arxiv_id') or '').strip()
    if not raw:
        return name
    match = ARXIV_ID.fullmatch(raw)
    if not match:
        raise ValueError('Invalid arXiv ID in paper metadata.')
    identifier = match.group(1)
    prefix = PREFIX.match(name)
    if prefix:
        if prefix.group(1) != identifier:
            raise ValueError('Paper title and metadata have different arXiv IDs.')
        name = prefix.group(2).strip()
    suffix = SUFFIX.match(name)
    if suffix:
        if suffix.group(2) != identifier:
            raise ValueError('Paper title and metadata have different arXiv IDs.')
        name = suffix.group(1).strip()
    if not name:
        raise ValueError('Paper title must include an article name.')
    result = f'{identifier} - {name}'
    if len(result) > 2000:
        raise ValueError('Paper title exceeds 2000 characters.')
    return result
