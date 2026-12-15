#!/usr/bin/env python3
"""Discover and create research topic pages in the configured Notion database."""
import argparse
import json
import sys
import notion_publish as n
import outline_client as outline


def normalized_topic(topic):
    try:
        value=' '.join(topic.split()) if isinstance(topic,str) else topic
        if isinstance(value,str) and value.casefold() in ('agent','agents'):
            return 'Agents & Autonomous Systems'
        return outline.normalize_topic(value)
    except (outline.OutlineError, AttributeError) as exc:
        raise n.NotionError(str(exc)) from exc


def data_source_id():
    value=n.settings().get('NOTION_TOPIC_DATA_SOURCE_ID')
    if not value:
        raise n.NotionError('Notion topic database is not configured.')
    return n.normalize_id(value)


def topic_roots(token):
    """Read all database pages, failing closed on malformed/ambiguous topics."""
    source=data_source_id(); roots=[]; seen={}; cursor=None
    while True:
        body={'page_size':100}
        if cursor: body['start_cursor']=cursor
        response=n.request('POST',f'/data_sources/{source}/query',token,body)
        for page in response.get('results',[]):
            if page.get('object')!='page' or page.get('archived') or page.get('in_trash'):
                continue
            if page.get('parent',{}).get('data_source_id','').replace('-','') != source.replace('-',''):
                raise n.NotionError('Topic database returned an unexpected parent.')
            titles=[x for x in page.get('properties',{}).values() if x.get('type')=='title']
            if len(titles)!=1: raise n.NotionError('Topic page must have exactly one title property.')
            title=''.join(x.get('plain_text','') for x in titles[0].get('title',[])).strip()
            canonical=normalized_topic(title); key=canonical.casefold()
            if key in seen: raise n.NotionError(f'Multiple matching topic pages: {seen[key]} and {title}. Resolve duplicates first.')
            pid=n.normalize_id(page.get('id')); seen[key]=title
            roots.append({'status':'existing','id':pid,'title':title,'topic':canonical})
        if len(roots)>500: raise n.NotionError('Topic database exceeds safe search limit.')
        if not response.get('has_more'): return roots
        cursor=response.get('next_cursor')
        if not cursor: raise n.NotionError('Topic database pagination missing cursor.')


def ensure_topic(parent, token, topic):
    """Resolve unique topic or create a new database page; never retry writes."""
    canonical=normalized_topic(topic); roots=topic_roots(token)
    found=[x for x in roots if x['topic'].casefold()==canonical.casefold()]
    if found: return found[0]
    source=data_source_id()
    schema=n.request('GET',f'/data_sources/{source}',token)
    title_props=[(k,v) for k,v in schema.get('properties',{}).items() if v.get('type')=='title']
    if len(title_props)!=1: raise n.NotionError('Topic database title property is missing or ambiguous.')
    name=title_props[0][0]
    payload={'parent':{'type':'data_source_id','data_source_id':source},
             'properties':{name:{'type':'title','title':[{'type':'text','text':{'content':canonical}}]}}}
    page=n.request('POST','/pages',token,payload)
    if not page.get('id'): raise n.NotionError('Topic creation unconfirmed; inspect database before retrying.')
    confirmed=n.request('GET','/pages/'+page['id'],token)
    if confirmed.get('object')!='page' or confirmed.get('parent',{}).get('data_source_id','').replace('-','') != source.replace('-',''):
        raise n.NotionError('Topic database parent not confirmed; inspect database before retrying.')
    return {'status':'created','id':n.normalize_id(page['id']),'title':canonical,'topic':canonical}


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('topics',nargs='*');args=parser.parse_args()
    try:
        token=n.notion_token()
        if not token: raise n.NotionError('Missing Notion token.')
        roots=topic_roots(token)
        for topic in args.topics:
            if not any(x['topic'].casefold()==normalized_topic(topic).casefold() for x in roots):
                raise n.NotionError(f'Topic {topic} is not configured in the database.')
        for item in roots:
            item['url']='https://www.notion.so/'+item['id'].replace('-','');print(json.dumps(item,ensure_ascii=False),flush=True)
        return 0
    except (n.NotionError,OSError,ValueError) as exc:
        print(json.dumps({'status':'error','message':str(exc)},ensure_ascii=False),file=sys.stderr);return 1

if __name__=='__main__':sys.exit(main())
