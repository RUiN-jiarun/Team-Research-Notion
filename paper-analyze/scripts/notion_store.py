#!/usr/bin/env python3
"""Read research configuration and search existing notes directly in Notion."""
import argparse
import json
import os
import re
import sys
import urllib.parse
from pathlib import Path
import notion_publish as n

CONFIG_TITLE = 'Research Interests 配置'


def token():
    value = n.notion_token()
    if not value:
        raise n.NotionError('Missing Notion token (environment or Keychain).')
    return value


def title_normalized(value):
    return re.sub(r'\s+', ' ', re.sub(r'[^\w\s]', ' ', value or '', flags=re.UNICODE)).strip().casefold()


def arxiv_normalized(value):
    return re.sub(r'v\d+$', '', (value or '').strip(), flags=re.I).casefold()


def metadata(markdown):
    # Only inspect fenced metadata produced by this skill, never arbitrary cited papers.
    matches = list(re.finditer(r'(?ms)^`{3,}ya?ml\s*\n(.*?)\n`{3,}\s*$', markdown))
    if not matches:
        return {}
    body = matches[0].group(1)
    data = {}
    for key in ('document_id', 'arxiv_id', 'source_type', 'source_url', 'title'):
        m = re.search(r'(?m)^' + key + r':\s*(.*?)\s*$', body)
        if m:
            value=m.group(1).strip()
            try: value=json.loads(value)
            except (ValueError, TypeError): value=value.strip("'\"")
            data[key]=str(value)
    return data


def read_markdown(page_id, tok):
    result=n.request('GET', f'/pages/{n.normalize_id(page_id)}/markdown?markdown_version=v2', tok)
    if result.get('truncated') or result.get('unknown_block_ids'):
        raise n.NotionError('Page markdown is incomplete; cannot safely use it for lookup.')
    return result.get('markdown', '')


def children_pages(parent, tok):
    return [b for b in n.page_blocks(parent, tok) if b.get('type')=='child_page' and not b.get('archived') and not b.get('in_trash')]


def walk_pages(parent, tok, max_pages=500):
    queue=[n.normalize_id(parent)]; visited=set(queue); pages=[]
    while queue:
        current=queue.pop(0)
        for block in children_pages(current,tok):
            pid=block['id']
            if pid in visited: continue
            visited.add(pid); pages.append(block); queue.append(pid)
            if len(pages)>max_pages:
                raise n.NotionError('Page count exceeded search limit; narrow the parent before searching.')
    return pages


def get_config(tok, parent):
    config_id=os.environ.get('NOTION_RESEARCH_CONFIG_PAGE_ID') or n.settings().get('NOTION_RESEARCH_CONFIG_PAGE_ID')
    if not config_id:
        found=[b for b in children_pages(parent,tok) if b.get('child_page',{}).get('title')==CONFIG_TITLE]
        if len(found)!=1:
            raise n.NotionError('Research configuration page missing or ambiguous under the configured parent.')
        config_id=found[0]['id']
    md=read_markdown(config_id,tok)
    blocks=re.findall(r'(?ms)^`{3,}ya?ml\s*\n(.*?)\n`{3,}\s*$',md)
    if len(blocks)!=1:
        raise n.NotionError('Research configuration page must contain exactly one YAML code block.')
    return blocks[0]+'\n', config_id


def find_notes(tok,parent,paper_id='',title='',source_url='',document_id=''):
    pages=walk_pages(parent,tok); matches=[]
    target_id=arxiv_normalized(paper_id); title_key=title_normalized(title)
    for block in pages:
        page_title=block.get('child_page',{}).get('title','')
        if page_title==CONFIG_TITLE: continue
        md=read_markdown(block['id'],tok); meta=metadata(md)
        id_match=bool(target_id and (arxiv_normalized(meta.get('arxiv_id',''))==target_id or
                     re.search(r'(?<!\d)'+re.escape(target_id)+r'(?:v\d+)?(?!\d)',page_title,re.I)))
        doc_match=bool(document_id and meta.get('document_id')==document_id)
        url_match=bool(source_url and meta.get('source_url','').rstrip('/')==source_url.rstrip('/'))
        title_match=bool(title_key and (title_normalized(meta.get('title',''))==title_key or title_normalized(page_title)==title_key))
        if id_match or doc_match or url_match or title_match:
            matches.append({'id':block['id'],'title':page_title,'url':'https://www.notion.so/'+block['id'].replace('-',''),'metadata':meta})
    return matches


def main():
    parser=argparse.ArgumentParser(description=__doc__); sub=parser.add_subparsers(dest='cmd',required=True)
    cfg=sub.add_parser('config'); cfg.add_argument('--output',required=True,help='Temporary YAML output path')
    search=sub.add_parser('find'); search.add_argument('--arxiv-id',default=''); search.add_argument('--title',default=''); search.add_argument('--source-url',default=''); search.add_argument('--document-id',default='')
    listing=sub.add_parser('list'); listing.add_argument('--kind', choices=('paper','daily'), default='paper')
    read=sub.add_parser('read'); read.add_argument('--page-id',required=True)
    append=sub.add_parser('append'); append.add_argument('--page-id',required=True); append.add_argument('--input',required=True); append.add_argument('--work-dir',required=True)
    args=parser.parse_args()
    try:
        tok=token(); parent=n.parent_id(args.kind if args.cmd == 'list' else 'paper')
        if not parent: raise n.NotionError('Missing Notion parent page ID.')
        parent=n.normalize_id(parent)
        if args.cmd=='config':
            config,cid=get_config(tok,parent); output=Path(args.output).expanduser()
            fd=os.open(output,os.O_WRONLY|os.O_CREAT|os.O_TRUNC,0o600)
            with os.fdopen(fd,'w',encoding='utf-8') as f: f.write(config)
            print(json.dumps({'status':'ok','config_page_id':cid,'output':str(output)},ensure_ascii=False))
        elif args.cmd=='list':
            pages=walk_pages(parent,tok)
            print(json.dumps([{'id':b['id'],'title':b.get('child_page',{}).get('title',''),'url':'https://www.notion.so/'+b['id'].replace('-','')} for b in pages if b.get('child_page',{}).get('title')!=CONFIG_TITLE],ensure_ascii=False))
        elif args.cmd=='read':
            print(read_markdown(args.page_id,tok))
        elif args.cmd=='append':
            page_id=n.normalize_id(args.page_id)
            work=Path(args.work_dir).expanduser().resolve(strict=True)
            note=Path(args.input).expanduser().resolve(strict=True)
            if not work.is_dir() or not note.is_relative_to(work) or not note.is_file(): raise n.NotionError('Input must be in the temporary work directory.')
            # Read current content before making any user-authorized incremental edit.
            read_markdown(page_id,tok)
            content,images,warnings=n.prepare_markdown(note.read_text(encoding='utf-8'),note,work)
            response=n.request('PATCH',f'/pages/{page_id}/markdown',tok,{'type':'insert_content','insert_content':{'content':content,'position':{'type':'end'}},'markdown_version':'v2'})
            if response.get('warnings'): warnings.extend('Notion warning: '+str(x.get('code','unknown')) for x in response['warnings'])
            blocks=n.page_blocks(page_id,tok) if images else []
            placed=0
            for ref,path,marker in images:
                try:
                    found=[b for b in blocks if n.paragraph_text(b)==f'[{marker}: {ref}]']
                    if len(found)!=1: raise n.NotionError('Image marker missing or ambiguous.')
                    fid=n.upload_image(path,tok); n.insert_image_at_marker(page_id,found[0]['id'],fid,ref,tok)
                    placed+=1; n.request('DELETE',f'/blocks/{found[0]["id"]}',tok)
                except (n.NotionError,OSError) as exc: warnings.append(f'Image placement failed ({ref}): {exc}')
            print(json.dumps({'status':'partial' if warnings else 'appended','images_uploaded':placed,'warnings':warnings},ensure_ascii=False))
            return 2 if warnings else 0
        else:
            if not any((args.arxiv_id,args.title,args.source_url,args.document_id)): raise n.NotionError('Provide at least one search identifier.')
            print(json.dumps(find_notes(tok,parent,args.arxiv_id,args.title,args.source_url,args.document_id),ensure_ascii=False))
        return 0
    except (n.NotionError,OSError,ValueError) as exc:
        print(json.dumps({'status':'error','message':str(exc)},ensure_ascii=False),file=sys.stderr); return 1

if __name__=='__main__': sys.exit(main())
