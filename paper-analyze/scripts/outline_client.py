#!/usr/bin/env python3
"""Outline API client for a private local or HTTPS knowledge base."""
import argparse
import json
import mimetypes
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import uuid

SETTINGS = Path(__file__).resolve().parent.parent / 'outline_settings.json'
KEYCHAIN_SERVICE = 'codex-paper-outline'
KEYCHAIN_ACCOUNT = 'paper-sync'
IMAGE = re.compile(r'^\s*!\[([^\]]*)\]\(([^)]+)\)\s*$')
ID_RE = re.compile(r'(?<!\d)(\d{4}\.\d{4,5})(?:v\d+)?(?!\d)', re.I)

class OutlineError(Exception): pass


def read_settings():
    if not SETTINGS.exists(): return {}
    try:
        config=json.loads(SETTINGS.read_text(encoding='utf-8'))
        if not isinstance(config,dict): raise ValueError('not object')
        return config
    except (OSError, ValueError) as exc: raise OutlineError('Cannot read Outline configuration.') from exc


def get_token():
    token=os.environ.get('OUTLINE_TOKEN') or os.environ.get('OUTLINE_API_KEY')
    if token: return token
    if sys.platform=='darwin':
        try:
            p=subprocess.run(['/usr/bin/security','find-generic-password','-s',KEYCHAIN_SERVICE,'-a',KEYCHAIN_ACCOUNT,'-w'],capture_output=True,text=True,timeout=10,check=False)
            if p.returncode==0 and p.stdout.strip(): return p.stdout.strip()
        except (OSError,subprocess.TimeoutExpired): pass
    raise OutlineError('Outline API key unavailable; configure OUTLINE_TOKEN or the macOS Keychain.')


def base_url(value):
    url=urllib.parse.urlsplit(value.strip())
    if url.username or url.password or url.query or url.fragment or not url.hostname or url.path not in ('','/'):
        raise OutlineError('Outline URL must be a clean origin without credentials or path.')
    if url.scheme!='https' and not (url.scheme=='http' and url.hostname in ('localhost','127.0.0.1','::1')):
        raise OutlineError('Use HTTPS except for a loopback-only test instance.')
    return urllib.parse.urlunsplit((url.scheme,url.netloc,'','',''))


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # Never forward an API credential or signed upload to a redirect target.
        return None


def open_request(req, timeout):
    host=urllib.parse.urlsplit(req.full_url).hostname
    handlers=[_NoRedirect()]
    if host in ('localhost','127.0.0.1','::1'):
        handlers.insert(0,urllib.request.ProxyHandler({}))
    return urllib.request.build_opener(*handlers).open(req,timeout=timeout)


def api(base,token,method,body=None):
    if not re.fullmatch(r'[a-z]+\.[a-z_]+',method): raise OutlineError('Invalid Outline API method.')
    body=json.dumps(body or {},ensure_ascii=False).encode('utf-8')
    req=urllib.request.Request(base+'/api/'+method,data=body,method='POST',headers={'Authorization':'Bearer '+token,'Content-Type':'application/json','Accept':'application/json'})
    try:
        with open_request(req,timeout=60) as r: out=json.load(r)
        if not isinstance(out,dict) or out.get('ok') is False: raise OutlineError('Outline returned an unsuccessful response.')
        return out
    except urllib.error.HTTPError as exc:
        code=exc.code; exc.close()
        raise OutlineError(f'Outline API {method}: HTTP {code}.') from exc
    except (urllib.error.URLError,TimeoutError,OSError,ValueError) as exc: raise OutlineError(f'Outline API {method} failed: {type(exc).__name__}. Check before retrying writes.') from exc


def pages(base,token,method,extra=None):
    out=[]; offset=0
    while True:
        data=api(base,token,method,{**(extra or {}),'limit':100,'offset':offset})
        batch=data.get('data')
        if not isinstance(batch,list): raise OutlineError('Outline pagination returned invalid data.')
        out.extend(batch)
        if len(out)>1000: raise OutlineError('Search exceeded 1000 documents; narrow the collection.')
        p=data.get('pagination',{}); total=p.get('total')
        if len(batch)==0 or (total is not None and len(out)>=total) or (total is None and len(batch)<100): return out
        offset+=len(batch)


def save_settings(data):
    fd,tmp=tempfile.mkstemp(prefix='.outline-settings-',dir=str(SETTINGS.parent))
    try:
        os.fchmod(fd,0o600)
        with os.fdopen(fd,'w',encoding='utf-8') as f: json.dump(data,f,ensure_ascii=False,indent=2); f.write('\n')
        os.replace(tmp,SETTINGS)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)


def settings_context():
    cfg=read_settings(); base=base_url(os.environ.get('OUTLINE_BASE_URL') or cfg.get('base_url') or 'http://localhost:13030')
    token=get_token()
    if not all(cfg.get(x) for x in ('collection_id','research_id','papers_id','daily_id')):
        raise OutlineError('Outline destination is not configured; run init after configuring its API key.')
    return cfg,base,token


def create_doc(base,token,title,text,collection_id,parent_id=None):
    payload={'title':title,'text':text,'collectionId':collection_id,'publish':True}
    if parent_id: payload['parentDocumentId']=parent_id
    data=api(base,token,'documents.create',payload).get('data') or {}
    if not data.get('id'): raise OutlineError('Document creation response has no ID; inspect before retrying.')
    return data


def init(base,token,config_file,collection_name='论文研究'):
    research=Path(config_file).read_text(encoding='utf-8')
    if not research.strip(): raise OutlineError('Research config is empty.')
    if re.search(r'(?im)^\s*(?:semantic_scholar_api_key|api_key|secret|password|token)\s*:',research):
        raise OutlineError('Research configuration contains a credential; remove it before uploading.')
    auth=api(base,token,'auth.info').get('data') or {}
    collections=pages(base,token,'collections.list')
    found=[x for x in collections if x.get('name')==collection_name and not x.get('deletedAt')]
    if len(found)>1: raise OutlineError('Multiple matching collections; choose a unique name.')
    if found: collection=found[0]
    else:
        collection=api(base,token,'collections.create',{'name':collection_name,'permission':'read_write','sharing':False}).get('data') or {}
    cid=collection.get('id')
    if not cid: raise OutlineError('Collection response missing ID; inspect before retrying.')
    existing=pages(base,token,'documents.list',{'collectionId':cid})
    def find_or_create(title,text):
        matches=[x for x in existing if x.get('title')==title and not x.get('parentDocumentId') and not x.get('deletedAt') and not x.get('archivedAt')]
        if len(matches)>1: raise OutlineError('Duplicate root documents: '+title)
        return matches[0] if matches else create_doc(base,token,title,text,cid)
    research_doc=find_or_create('Research Interests 配置','```yaml\n'+research.rstrip()+'\n```\n')
    papers=find_or_create('Paper Notes','论文分析笔记保存在此文档下。')
    daily=find_or_create('Daily Arxiv','每日论文推荐保存在此文档下。')
    cfg={'base_url':base,'collection_id':cid,'research_id':research_doc['id'],'papers_id':papers['id'],'daily_id':daily['id']}
    save_settings(cfg)
    return {'status':'configured','collection_id':cid,'papers_id':papers['id'],'daily_id':daily['id'],'research_id':research_doc['id'],'collection_permission':'read_write'}


def info(base,token,doc_id):
    data=api(base,token,'documents.info',{'id':doc_id}).get('data')
    if not isinstance(data,dict) or not isinstance(data.get('text'),str): raise OutlineError('Outline document could not be read as Markdown.')
    return data


def research_config(base,token,doc_id):
    data=info(base,token,doc_id); blocks=re.findall(r'(?ms)^`{3,}ya?ml\s*\n(.*?)\n`{3,}\s*$',data['text'])
    if len(blocks)!=1: raise OutlineError('Research document must contain exactly one YAML code block.')
    if re.search(r'(?im)^migration_pending:\s*true(?:\s*#.*)?\s*$',blocks[0]):
        raise OutlineError('Research preferences have not been migrated; configure them before running recommendations.')
    return blocks[0]+'\n'


def local_images(markdown,work):
    """Replace standalone local images with unique markers; ignore fenced code."""
    output=[]; images=[]; warnings=[]; fence=None
    for line in markdown.splitlines(keepends=True):
        marker=re.match(r'^\s*(`{3,}|~{3,})',line)
        if marker:
            run=marker.group(1)
            if fence is None: fence=(run[0],len(run))
            elif run[0]==fence[0] and len(run)>=fence[1]: fence=None
            output.append(line); continue
        if fence: output.append(line); continue
        match=IMAGE.match(line.rstrip('\r\n'))
        if not match: output.append(line); continue
        caption,ref=match.groups()
        if re.match(r'^https?://',ref,re.I): output.append(line); continue
        path=(work/urllib.parse.unquote(ref)).resolve()
        if not path.is_relative_to(work) or not path.is_file() or path.suffix.lower() not in {'.png','.jpg','.jpeg','.gif','.webp','.svg'}:
            output.append(f'**图片未找到：** {ref}\n\n'); warnings.append('Image missing or outside work directory: '+ref); continue
        marker='OUTLINE_IMAGE_'+uuid.uuid4().hex
        images.append((marker,path,caption))
        output.append(f'\n\n{marker}\n\n')
    return ''.join(output),images,warnings


def frontmatter(markdown):
    lines=markdown.splitlines(keepends=True)
    if not lines or lines[0].lstrip('\ufeff').strip()!='---': return markdown
    end=next((i for i in range(1,len(lines)) if lines[i].strip()=='---'),None)
    if end is None:return markdown
    text=''.join(lines[1:end]).rstrip('\r\n')
    fence='`'*max(3,max((len(x) for x in re.findall(r'`+',text)),default=0)+1)
    # Outline's Markdown container syntax is used for a collapsible section.
    return '++++\n📋 元数据\n\n'+fence+'yaml\n'+text+'\n'+fence+'\n++++\n\n'+''.join(lines[end+1:]).lstrip('\r\n')


def upload(base,token,doc_id,path):
    size=path.stat().st_size
    if size>25*1024*1024: raise OutlineError('Image exceeds trial upload limit (25 MiB).')
    mime=mimetypes.guess_type(path.name)[0] or 'application/octet-stream'
    result=api(base,token,'attachments.create',{'name':path.name,'size':size,'contentType':mime,'documentId':doc_id}).get('data') or {}
    if result.get('mode')!='post' or not isinstance(result.get('form'),dict): raise OutlineError('Unsupported Outline attachment upload mode.')
    target=urllib.parse.urljoin(base,result.get('uploadUrl',''))
    # Do not forward credentials or the signed form to a different origin.
    a,b=urllib.parse.urlsplit(base),urllib.parse.urlsplit(target)
    if (a.scheme,a.netloc)!=(b.scheme,b.netloc): raise OutlineError('Attachment upload points outside the configured Outline origin.')
    boundary='----Outline'+uuid.uuid4().hex; chunks=[]
    for key,value in result['form'].items():
        if '\r' in key or '\n' in key or '"' in key: raise OutlineError('Invalid upload form key.')
        chunks.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n'.encode())
    filename=path.name.replace('"','_').replace('\r','_').replace('\n','_')
    chunks.append(f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{filename}"\r\nContent-Type: {mime}\r\n\r\n'.encode()+path.read_bytes()+b'\r\n')
    chunks.append(f'--{boundary}--\r\n'.encode())
    req=urllib.request.Request(target,data=b''.join(chunks),method='POST',headers={'Authorization':'Bearer '+token,'Content-Type':'multipart/form-data; boundary='+boundary})
    try:
        with open_request(req,timeout=60) as r:
            if not 200<=r.status<300: raise OutlineError('Image upload failed.')
    except (urllib.error.URLError,TimeoutError,OSError) as exc:
        if isinstance(exc,urllib.error.HTTPError): exc.close()
        raise OutlineError('Image upload request failed.') from exc
    attachment=(result.get('attachment') or {}).get('url')
    if not isinstance(attachment,str) or not attachment.startswith('/api/attachments.redirect?id='):
        raise OutlineError('Unexpected Outline attachment URL.')
    return attachment


def metadata_fields(block):
    values={}
    for key in ('document_id','arxiv_id','source_type','source_url','title'):
        field=re.search(r'(?m)^'+key+r':\s*(.*?)\s*$',block)
        if field:
            value=field.group(1).strip()
            try: value=json.loads(value)
            except (TypeError,ValueError): value=value.strip("'\"")
            values[key]=str(value)
    return values


def metadata_from_doc(doc,base,token):
    text=info(base,token,doc['id'])['text']
    match=re.search(r'(?ms)^[+]{3,}\s*\n📋 元数据\s*\n.*?^`{3,}ya?ml\s*\n(.*?)\n`{3,}',text)
    return metadata_fields(match.group(1)) if match else {}


def paper_id_from_document(doc,base,token):
    title_id=ID_RE.search(doc.get('title',''))
    if title_id: return title_id.group(1)
    m=ID_RE.search(metadata_from_doc(doc,base,token).get('arxiv_id',''))
    return m.group(1) if m else None


def norm_title(value):
    return re.sub(r'\s+',' ',re.sub(r'[^\w\s]',' ',value or '',flags=re.UNICODE)).strip().casefold()


def find_papers(base,token,cfg,arxiv_id='',document_id='',source_url='',title=''):
    target=ID_RE.search(arxiv_id) if arxiv_id else None
    if arxiv_id and not target: raise OutlineError('Invalid arXiv ID.')
    if not any((arxiv_id,document_id,source_url,title)): raise OutlineError('Provide a document identifier or title.')
    documents=pages(base,token,'documents.list',{'collectionId':cfg['collection_id']}); matches=[]
    for doc in documents:
        if doc.get('parentDocumentId')!=cfg['papers_id'] or doc.get('archivedAt') or doc.get('deletedAt'): continue
        meta=metadata_from_doc(doc,base,token)
        candidate=ID_RE.search(meta.get('arxiv_id','')) or ID_RE.search(doc.get('title',''))
        if ((target and candidate and candidate.group(1)==target.group(1)) or
            (document_id and meta.get('document_id')==document_id) or
            (source_url and meta.get('source_url','').rstrip('/')==source_url.rstrip('/')) or
            (title and norm_title(title) in (norm_title(meta.get('title','')),norm_title(doc.get('title',''))))):
            matches.append({'id':doc['id'],'title':doc.get('title',''),'url':urllib.parse.urljoin(base,doc.get('url',''))})
    return matches


def insert_images(base,token,did,images,warnings):
    uploaded=0
    for marker,path,caption in images:
        try:
            url=upload(base,token,did,path)
            current=info(base,token,did); revision=current.get('revision')
            if revision is None or current['text'].count(marker)!=1: raise OutlineError('Image marker or revision cannot be safely verified.')
            replacement='!['+caption.replace(']','\\]')+']('+url+')'
            api(base,token,'documents.update',{'id':did,'text':replacement,'editMode':'patch','findText':marker,'lastRevision':revision})
            uploaded+=1
        except (OutlineError,OSError) as exc: warnings.append(f'Image not inserted ({path.name}): {exc}')
    return uploaded


def append(base,token,did,note,work):
    old=info(base,token,did); revision=old.get('revision')
    if revision is None: raise OutlineError('Document revision unavailable; refusing to modify.')
    content,images,warnings=local_images(frontmatter(note.read_text(encoding='utf-8')),work)
    api(base,token,'documents.update',{'id':did,'text':content,'editMode':'append','lastRevision':revision})
    uploaded=insert_images(base,token,did,images,warnings)
    return {'status':'partial' if warnings else 'appended','id':did,'images_uploaded':uploaded,'warnings':warnings}

def publish(base,token,cfg,kind,title,note,work):
    text=note.read_text(encoding='utf-8'); converted,images,warnings=local_images(frontmatter(text),work)
    parent=cfg['papers_id' if kind=='paper' else 'daily_id']; cid=cfg['collection_id']
    existing=pages(base,token,'documents.list',{'collectionId':cid})
    candidates=[x for x in existing if x.get('parentDocumentId')==parent and not x.get('deletedAt') and not x.get('archivedAt')]
    target=ID_RE.search(title) if kind=='paper' else None
    matching=[x for x in candidates if x.get('title')==title]
    if not matching and target:
        matching=[x for x in candidates if paper_id_from_document(x,base,token)==target.group(1)]
    if matching: return {'status':'exists','id':matching[0]['id'],'url':urllib.parse.urljoin(base,matching[0].get('url','')),'warnings':['Existing document was not modified.']}
    doc=create_doc(base,token,title,converted,cid,parent); did=doc['id']
    uploaded=insert_images(base,token,did,images,warnings)
    return {'status':'partial' if warnings else 'created','id':did,'url':urllib.parse.urljoin(base,doc.get('url','')),'images_uploaded':uploaded,'warnings':warnings}


def main():
    p=argparse.ArgumentParser(description=__doc__); sub=p.add_subparsers(dest='cmd',required=True)
    initp=sub.add_parser('init'); initp.add_argument('--research-file',required=True); initp.add_argument('--url',default='http://localhost:13030'); initp.add_argument('--collection',default='论文研究')
    sub.add_parser('list')
    read=sub.add_parser('read'); read.add_argument('--id',required=True)
    conf=sub.add_parser('config'); conf.add_argument('--output',required=True)
    find=sub.add_parser('find'); find.add_argument('--arxiv-id',default=''); find.add_argument('--document-id',default=''); find.add_argument('--source-url',default=''); find.add_argument('--title',default='')
    pub=sub.add_parser('publish'); pub.add_argument('--kind',choices=['paper','daily'],required=True); pub.add_argument('--title',required=True); pub.add_argument('--work-dir',required=True); pub.add_argument('--note',required=True)
    app=sub.add_parser('append'); app.add_argument('--id',required=True); app.add_argument('--work-dir',required=True); app.add_argument('--note',required=True)
    args=p.parse_args()
    try:
        if args.cmd=='init': result=init(base_url(args.url),get_token(),args.research_file,args.collection)
        else:
            cfg,base,token=settings_context()
            if args.cmd=='list': result=pages(base,token,'documents.list',{'collectionId':cfg['collection_id']})
            elif args.cmd=='read': print(info(base,token,args.id)['text']); return 0
            elif args.cmd=='config':
                content=research_config(base,token,cfg['research_id']); fd=os.open(args.output,os.O_WRONLY|os.O_CREAT|os.O_TRUNC,0o600)
                with os.fdopen(fd,'w',encoding='utf-8') as f:f.write(content)
                result={'status':'ok','output':args.output}
            elif args.cmd=='find':
                result=find_papers(base,token,cfg,args.arxiv_id,args.document_id,args.source_url,args.title)
            else:
                work=Path(args.work_dir).resolve(strict=True); note=Path(args.note).resolve(strict=True)
                if not work.is_dir() or not note.is_file() or not note.is_relative_to(work): raise OutlineError('Note must reside in the work directory.')
                result=append(base,token,args.id,note,work) if args.cmd=='append' else publish(base,token,cfg,args.kind,args.title,note,work)
        print(json.dumps(result,ensure_ascii=False)); return 2 if isinstance(result,dict) and result.get('status') in ('partial','exists') else 0
    except (OutlineError,OSError,ValueError) as exc:
        print(json.dumps({'status':'error','message':str(exc)},ensure_ascii=False),file=sys.stderr); return 1

if __name__=='__main__': raise SystemExit(main())
