import contextlib
import json
import os
import re
from pathlib import Path
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler,HTTPServer
import unittest
from unittest import mock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import outline_client as c

class OutlineTests(unittest.TestCase):
 def test_origin_security(self):
  self.assertEqual(c.base_url('http://localhost:13030/'),'http://localhost:13030')
  self.assertEqual(c.base_url('https://wiki.example.com'),'https://wiki.example.com')
  for v in ('http://192.168.1.1','https://evil@example.com','https://x/a','https://x?token=a'):
   with self.assertRaises(c.OutlineError):c.base_url(v)
 def test_loopback_bypasses_system_proxy_and_rejects_redirects(self):
  class Handler(BaseHTTPRequestHandler):
   def do_POST(self):
    self.rfile.read(int(self.headers.get('Content-Length','0')))
    if self.path=='/api/redirect.test':
     self.send_response(302); self.send_header('Location','https://example.com/'); self.end_headers(); return
    self.send_response(200); self.send_header('Content-Type','application/json'); self.end_headers(); self.wfile.write(b'{"ok":true,"data":{}}')
   def log_message(self,*args): pass
  server=HTTPServer(('127.0.0.1',0),Handler); thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
  self.addCleanup(server.server_close); self.addCleanup(server.shutdown)
  base='http://127.0.0.1:'+str(server.server_port)
  with mock.patch.dict(os.environ,{'http_proxy':'http://127.0.0.1:1','HTTP_PROXY':'http://127.0.0.1:1','no_proxy':'','NO_PROXY':''}):
   self.assertTrue(c.api(base,'secret','auth.info')['ok'])
   with self.assertRaises(c.OutlineError):c.api(base,'secret','redirect.test')
 def test_frontmatter_is_foldable_and_keeps_body(self):
  text='---\narxiv_id: "2610.27604"\ntags: [x, y]\n---\n\n# Head\n'
  out=c.frontmatter(text)
  self.assertTrue(out.startswith('++++\n📋 元数据\n')); self.assertIn('arxiv_id: "2610.27604"',out); self.assertIn('# Head',out)
 def test_fenced_code_and_image_positions(self):
  with tempfile.TemporaryDirectory() as d:
   w=Path(d).resolve(); (w/'pic.png').write_bytes(b'x')
   md='Before\n\n![title](pic.png)\n\nAfter\n\n```\n![not-image](pic.png)\n```\n'
   out,images,warnings=c.local_images(md,w); self.assertEqual(len(images),1); self.assertFalse(warnings)
   self.assertTrue(out.index('Before')<out.index(images[0][0])<out.index('After')); self.assertIn('![not-image](pic.png)',out)
 def test_pending_research_configuration_fails_closed(self):
  with mock.patch.object(c,'info',return_value={'text':'```yaml\nmigration_pending: true\nresearch_domains: {}\n```'}):
   with self.assertRaises(c.OutlineError): c.research_config('b','t','id')
 def test_no_files_outside_work(self):
  with tempfile.TemporaryDirectory() as d:
   _,images,warnings=c.local_images('![x](../secret.png)\n',Path(d).resolve())
   self.assertFalse(images); self.assertTrue(warnings)
 def test_pagination(self):
  with mock.patch.object(c,'api',side_effect=[{'data':[{'id':str(i)} for i in range(100)],'pagination':{'total':101}},{'data':[{'id':'last'}],'pagination':{'total':101}}]) as a:
   self.assertEqual(len(c.pages('b','t','documents.list')),101); self.assertEqual(a.call_count,2)
 def test_initialization_preserves_existing_docs(self):
  with tempfile.TemporaryDirectory() as d:
   research=Path(d)/'r.yaml'; research.write_text('language: zh\n'); target=Path(d)/'settings.json'
   col={'id':'collection','name':'论文研究'}
   docs=[{'id':'cfg','title':'Research Interests 配置'},{'id':'papers','title':'Paper Notes'},{'id':'daily','title':'Daily Arxiv'}]
   with mock.patch.object(c,'SETTINGS',target),mock.patch.object(c,'api',return_value={'data':{}}),mock.patch.object(c,'pages',side_effect=[ [col],docs ]),mock.patch.object(c,'create_doc') as create:
    result=c.init('http://localhost:13030','test',research)
   create.assert_not_called(); self.assertEqual(result['status'],'configured'); self.assertEqual(json.loads(target.read_text())['papers_id'],'papers'); self.assertEqual(target.stat().st_mode&0o777,0o600)
 def test_publish_patches_image_with_revision(self):
  with tempfile.TemporaryDirectory() as d:
   work=Path(d).resolve(); (work/'img.png').write_bytes(b'png'); note=work/'note.md'; note.write_text('Before\n\n![caption](img.png)\n\nAfter\n')
   cfg={'papers_id':'papers','daily_id':'daily','collection_id':'col'}; calls=[]
   def create(base,token,title,text,cid,parent):
    calls.append(text); return {'id':'doc','url':'/doc/test'}
   def getinfo(base,token,did):
    marker=re.search(r'OUTLINE_IMAGE_[0-9a-f]+',calls[0]).group(0)
    return {'text':calls[0],'revision':7}
   with mock.patch.object(c,'pages',return_value=[]),mock.patch.object(c,'create_doc',side_effect=create),mock.patch.object(c,'upload',return_value='/api/attachments.redirect?id=uuid'),mock.patch.object(c,'info',side_effect=getinfo),mock.patch.object(c,'api',return_value={'data':{}}) as api:
    result=c.publish('http://localhost:13030','token',cfg,'paper','Paper',note,work)
   self.assertEqual(result['status'],'created'); self.assertEqual(result['images_uploaded'],1)
   payload=api.call_args.args[3]; self.assertEqual(payload['editMode'],'patch'); self.assertEqual(payload['lastRevision'],7)
 def test_image_failure_leaves_explicit_partial_result(self):
  with tempfile.TemporaryDirectory() as d:
   work=Path(d).resolve(); (work/'img.png').write_bytes(b'png'); note=work/'note.md'; note.write_text('![x](img.png)\n'); cfg={'papers_id':'p','daily_id':'d','collection_id':'c'}
   with mock.patch.object(c,'pages',return_value=[]),mock.patch.object(c,'create_doc',return_value={'id':'id','url':'/doc/test'}),mock.patch.object(c,'upload',side_effect=c.OutlineError('failure')):
    result=c.publish('http://localhost:13030','t',cfg,'paper','paper',note,work)
   self.assertEqual(result['status'],'partial'); self.assertTrue(result['warnings'])
 def test_metadata_dedup_does_not_use_citations(self):
  with mock.patch.object(c,'info',return_value={'text':'++++\n📋 元数据\n\n```yaml\narxiv_id: "2610.27604"\n```\n++++\n本文引用 9999.88888'}):
   self.assertEqual(c.paper_id_from_document({'id':'x','title':'No ID'},'b','t'),'2610.27604')
  with mock.patch.object(c,'info',return_value={'text':'本文引用 9999.88888'}):
   self.assertIsNone(c.paper_id_from_document({'id':'x','title':'No ID'},'b','t'))
 def test_find_supports_non_arxiv_source(self):
  docs=[{'id':'d','title':'A project report','parentDocumentId':'p','url':'/doc/a'}]; cfg={'collection_id':'c','papers_id':'p'}
  md={'text':'+++++\n📋 元数据\n\n```yaml\ndocument_id: "url-123"\nsource_url: "https://example.com/research"\ntitle: "A project report"\n```\n+++++'}
  with mock.patch.object(c,'pages',return_value=docs),mock.patch.object(c,'info',return_value=md):
   self.assertEqual(c.find_papers('http://localhost:13030','t',cfg,source_url='https://example.com/research')[0]['id'],'d')
   self.assertEqual(c.find_papers('http://localhost:13030','t',cfg,document_id='url-123')[0]['id'],'d')
 def test_append_uses_revision_and_does_not_replace(self):
  with tempfile.TemporaryDirectory() as d:
   work=Path(d).resolve(); note=work/'append.md'; note.write_text('## 新内容\n')
   with mock.patch.object(c,'info',return_value={'text':'原文','revision':4}),mock.patch.object(c,'api',return_value={'data':{}}) as req:
    result=c.append('http://localhost:13030','token','doc',note,work)
   self.assertEqual(result['status'],'appended'); body=req.call_args.args[3]; self.assertEqual(body['editMode'],'append'); self.assertEqual(body['lastRevision'],4)
 def test_existing_document_is_not_overwritten(self):
  with tempfile.TemporaryDirectory() as d:
   work=Path(d).resolve(); note=work/'n.md'; note.write_text('x'); cfg={'papers_id':'p','daily_id':'d','collection_id':'c'}
   with mock.patch.object(c,'pages',return_value=[{'id':'old','title':'Paper','parentDocumentId':'p','url':'/doc/old'}]),mock.patch.object(c,'create_doc') as create:
    result=c.publish('http://localhost:13030','t',cfg,'paper','Paper',note,work)
   create.assert_not_called(); self.assertEqual(result['status'],'exists')

if __name__=='__main__': unittest.main()
