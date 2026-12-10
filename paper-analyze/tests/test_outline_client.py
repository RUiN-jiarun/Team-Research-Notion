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
 def test_workspace_specific_keychain_service(self):
  result=mock.Mock(returncode=0,stdout='private-token\n')
  with mock.patch.dict(os.environ,{},clear=True),mock.patch.object(c.sys,'platform','darwin'),mock.patch.object(c.subprocess,'run',return_value=result) as run:
   self.assertEqual(c.get_token('codex-paper-outline-new'),'private-token')
   self.assertIn('codex-paper-outline-new',run.call_args.args[0])
  with mock.patch.dict(os.environ,{},clear=True):
   with self.assertRaises(c.OutlineError):c.get_token('../invalid')
 def test_settings_context_selects_the_workspace_key(self):
  cfg={'base_url':'http://127.0.0.1:13031','collection_id':'c','research_id':'r','papers_id':'p','daily_id':'d','keychain_service':'codex-paper-outline-new'}
  with mock.patch.dict(os.environ,{},clear=True),mock.patch.object(c,'read_settings',return_value=cfg),mock.patch.object(c,'get_token',return_value='token') as get:
   data,base,token=c.settings_context()
  get.assert_called_once_with('codex-paper-outline-new');self.assertEqual(base,'http://127.0.0.1:13031')
 def test_init_records_the_selected_keychain_service(self):
  with tempfile.TemporaryDirectory() as d:
   research=Path(d)/'r.yaml'; research.write_text('language: zh\n'); target=Path(d)/'settings.json'
   docs=[{'id':'cfg','title':'Research Interests 配置'},{'id':'p','title':'Paper Notes'},{'id':'d','title':'Daily Arxiv'}]
   with mock.patch.object(c,'SETTINGS',target),mock.patch.object(c,'api',return_value={'data':{}}),mock.patch.object(c,'pages',side_effect=[[{'id':'c','name':'论文研究'}],docs]):
    c.init('http://127.0.0.1:13031','new-token',research,keychain_service='codex-paper-outline-new')
   self.assertEqual(json.loads(target.read_text())['keychain_service'],'codex-paper-outline-new')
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
   with mock.patch.object(c,'find_papers',return_value=[]),mock.patch.object(c,'ensure_topic_collection',return_value={'id':'topic'}),mock.patch.object(c,'confirm_visible',return_value=True),mock.patch.object(c,'create_doc',side_effect=create),mock.patch.object(c,'upload',return_value='/api/attachments.redirect?id=uuid'),mock.patch.object(c,'info',side_effect=getinfo),mock.patch.object(c,'api',return_value={'data':{}}) as api:
    result=c.publish('http://localhost:13030','token',cfg,'paper','Paper',note,work)
   self.assertEqual(result['status'],'created'); self.assertEqual(result['images_uploaded'],1)
   payload=api.call_args.args[3]; self.assertEqual(payload['editMode'],'patch'); self.assertEqual(payload['lastRevision'],7)
 def test_image_failure_leaves_explicit_partial_result(self):
  with tempfile.TemporaryDirectory() as d:
   work=Path(d).resolve(); (work/'img.png').write_bytes(b'png'); note=work/'note.md'; note.write_text('![x](img.png)\n'); cfg={'papers_id':'p','daily_id':'d','collection_id':'c'}
   with mock.patch.object(c,'find_papers',return_value=[]),mock.patch.object(c,'ensure_topic_collection',return_value={'id':'topic'}),mock.patch.object(c,'confirm_visible',return_value=True),mock.patch.object(c,'create_doc',return_value={'id':'id','url':'/doc/test'}),mock.patch.object(c,'upload',side_effect=c.OutlineError('failure')):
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
  with mock.patch.object(c,'paper_documents',return_value=[({'name':'3D Vision'},d) for d in docs]),mock.patch.object(c,'info',return_value=md):
   self.assertEqual(c.find_papers('http://localhost:13030','t',cfg,source_url='https://example.com/research')[0]['id'],'d')
   self.assertEqual(c.find_papers('http://localhost:13030','t',cfg,document_id='url-123')[0]['id'],'d')
 def test_append_uses_revision_and_does_not_replace(self):
  with tempfile.TemporaryDirectory() as d:
   work=Path(d).resolve(); note=work/'append.md'; note.write_text('## 新内容\n')
   with mock.patch.object(c,'info',return_value={'text':'原文','revision':4}),mock.patch.object(c,'api',return_value={'data':{}}) as req:
    result=c.append('http://localhost:13030','token','doc',note,work)
   self.assertEqual(result['status'],'appended'); body=req.call_args.args[3]; self.assertEqual(body['editMode'],'append'); self.assertEqual(body['lastRevision'],4)
 def test_topic_inference_and_user_override_are_conservative(self):
  self.assertEqual(c.infer_topic('Controllable World Action Model',{}),'WAM')
  self.assertEqual(c.infer_topic('A World Model for Robotics',{}),'WM')
  self.assertEqual(c.infer_topic('Efficient 3D Gaussian Splatting',{'domain':'3D Vision'}),'GS')
  self.assertEqual(c.infer_topic('ChronoLatent: Novel View Synthesis',{'domain':'3D Vision'}),'3D Vision')
  self.assertEqual(c.infer_topic('Gaussian Noise for Efficient Sampling',{}),'其他')
  self.assertEqual(c.normalize_topic('world action model'),'WAM')
  self.assertEqual(c.normalize_topic('World Model'),'WM')
  self.assertEqual(c.normalize_topic('Gaussian Splatting'),'GS')
  with self.assertRaises(c.OutlineError): c.normalize_topic('../unsafe')
 def test_scope_discovers_legacy_standard_and_marked_custom(self):
  cfg={'collection_id':'legacy','papers_id':'paper-root'}
  collections=[{'id':'legacy','name':'论文研究'}, {'id':'w','name':'wm'}, {'id':'other','name':'Private'}, {'id':'x','name':'Robot Research','description':c.TOPIC_MARKER}]
  documents={'legacy':[{'id':'old','parentDocumentId':'paper-root'},{'id':'daily','parentDocumentId':'daily-root'}], 'w':[{'id':'new','parentDocumentId':None}], 'x':[{'id':'custom','parentDocumentId':None}]}
  def fake_pages(base,token,method,extra=None):
   return collections if method=='collections.list' else documents[extra['collectionId']]
  with mock.patch.object(c,'pages',side_effect=fake_pages): pairs=c.paper_documents('b','t',cfg)
  self.assertEqual({doc['id'] for _,doc in pairs},{'old','new','custom'})
 def test_unavailable_legacy_collection_fails_closed(self):
  with mock.patch.object(c,'pages',return_value=[]):
   with self.assertRaises(c.OutlineError):c.paper_collections('b','t',{'collection_id':'legacy'})
 def test_topic_collection_create_and_reuse(self):
  with mock.patch.object(c,'pages',return_value=[{'id':'w','name':'WM','permission':'read'}]),mock.patch.object(c,'api') as api:
   self.assertEqual(c.ensure_topic_collection('b','t','World Model')['id'],'w');api.assert_not_called()
  with mock.patch.object(c,'pages',return_value=[]),mock.patch.object(c,'api',return_value={'data':{'id':'g','name':'GS'}}) as api:
   self.assertEqual(c.ensure_topic_collection('b','t','GS')['id'],'g')
   payload=api.call_args.args[3];self.assertEqual(payload['permission'],'read_write');self.assertIn(c.TOPIC_MARKER,payload['description'])
  with mock.patch.object(c,'pages',return_value=[{'id':'c','name':'Custom Topic','description':''}]):
   with self.assertRaises(c.OutlineError):c.ensure_topic_collection('b','t','Custom Topic')
 def test_duplicate_is_found_across_topic_and_legacy(self):
  cfg={'collection_id':'legacy','papers_id':'paper-root'}
  docs=[({'id':'legacy','name':'论文研究','legacy':True},{'id':'old','title':'Paper (2610.27604)','url':'/doc/old'}),({'id':'wm','name':'WM','legacy':False},{'id':'new','title':'Other','url':'/doc/new'})]
  with mock.patch.object(c,'paper_documents',return_value=docs),mock.patch.object(c,'metadata_from_doc',return_value={}) as info:
   result=c.find_papers('http://localhost:13030','t',cfg,arxiv_id='2610.27604')
  self.assertEqual(result[0]['id'],'old');self.assertEqual(result[0]['collection'],'论文研究')
 def test_publish_auto_routes_and_duplicate_never_creates_collection(self):
  with tempfile.TemporaryDirectory() as d:
   work=Path(d).resolve();note=work/'note.md';note.write_text('---\ndomain: "World Action Model"\n---\n# test\n')
   cfg={'papers_id':'p','daily_id':'d','collection_id':'legacy'}
   with mock.patch.object(c,'find_papers',return_value=[]),mock.patch.object(c,'ensure_topic_collection',return_value={'id':'wam'}) as ensure,mock.patch.object(c,'confirm_visible',return_value=True),mock.patch.object(c,'create_doc',return_value={'id':'doc','url':'/doc/x'}) as create:
    result=c.publish('http://localhost:13030','t',cfg,'paper','Motion Policy',note,work)
   ensure.assert_called_once_with('http://localhost:13030','t','WAM');self.assertEqual(create.call_args.args[-2:],('wam',None));self.assertEqual(result['topic'],'WAM')
   with mock.patch.object(c,'find_papers',return_value=[{'id':'old','title':'Motion Policy','collection':'GS','url':'/doc/old'}]),mock.patch.object(c,'ensure_topic_collection') as ensure,mock.patch.object(c,'create_doc') as create:
    result=c.publish('http://localhost:13030','t',cfg,'paper','Motion Policy',note,work,topic='WAM')
   self.assertEqual(result['status'],'exists');ensure.assert_not_called();create.assert_not_called()
 def test_existing_workspace_topic_aliases_are_reused_and_searched(self):
  cfg={'collection_id':'setup','daily_collection_id':'daily','research_id':'r'}
  cols=[{'id':'setup','name':'Get Started'}, {'id':'wm','name':'World Model'}, {'id':'wam','name':'World Action Model'}, {'id':'vlm','name':'Vision Language Model'}, {'id':'daily','name':'Daily Arxiv'}]
  with mock.patch.object(c,'pages',return_value=cols),mock.patch.object(c,'api') as api:
   self.assertEqual(c.ensure_topic_collection('b','t','WM')['id'],'wm')
   self.assertEqual(c.ensure_topic_collection('b','t','WAM')['id'],'wam')
   self.assertEqual(c.ensure_topic_collection('b','t','Multimodal & Vision-Language')['id'],'vlm')
   self.assertEqual({x['id'] for x in c.paper_collections('b','t',cfg)},{'setup','wm','wam','vlm'})
   api.assert_not_called()
 def test_daily_collection_root_route_and_deduplication(self):
  with tempfile.TemporaryDirectory() as d:
   work=Path(d).resolve(); note=work/'daily.md';note.write_text('# Daily');cfg={'collection_id':'setup','daily_collection_id':'daily'}
   with mock.patch.object(c,'pages',return_value=[]),mock.patch.object(c,'confirm_visible',return_value=True),mock.patch.object(c,'create_doc',return_value={'id':'doc','url':'/doc/a'}) as create:
    result=c.publish('http://localhost:13030','t',cfg,'daily','2026-12-10',note,work)
   self.assertEqual(create.call_args.args[-2:],('daily',None));self.assertEqual(result['status'],'created')
   doc={'id':'existing','title':'2026-12-10','parentDocumentId':None,'url':'/doc/b'}
   with mock.patch.object(c,'pages',return_value=[doc]),mock.patch.object(c,'create_doc') as create:
    self.assertEqual(c.publish('http://localhost:13030','t',cfg,'daily','2026-12-10',note,work)['status'],'exists')
    create.assert_not_called()
 def test_collection_settings_require_no_deleted_parent_document(self):
  cfg={'base_url':'http://127.0.0.1:13031','collection_id':'setup','research_id':'r','daily_collection_id':'daily'}
  with mock.patch.dict(os.environ,{},clear=True),mock.patch.object(c,'read_settings',return_value=cfg),mock.patch.object(c,'get_token',return_value='t'):
   self.assertEqual(c.settings_context()[0],cfg)
 def test_visibility_wait_is_read_only_and_bounded(self):
  responses=[[], [{'id':'topic'}], [], [{'id':'topic'}], [{'id':'doc'}]]
  with mock.patch.object(c,'pages',side_effect=responses),mock.patch.object(c.time,'sleep'):
   self.assertTrue(c.confirm_visible('b','t','topic','doc',attempts=4,delay=0))
  with mock.patch.object(c,'pages',return_value=[]),mock.patch.object(c.time,'sleep'):
   self.assertFalse(c.confirm_visible('b','t','topic','doc',attempts=2,delay=0))
 def test_unconfirmed_visibility_is_partial_not_success(self):
  with tempfile.TemporaryDirectory() as d:
   work=Path(d).resolve(); note=work/'n.md'; note.write_text('test')
   cfg={'papers_id':'p','daily_id':'d','collection_id':'legacy'}
   with mock.patch.object(c,'find_papers',return_value=[]),mock.patch.object(c,'ensure_topic_collection',return_value={'id':'topic'}),mock.patch.object(c,'create_doc',return_value={'id':'doc','url':'/doc/x'}),mock.patch.object(c,'confirm_visible',return_value=False):
    result=c.publish('http://localhost:13030','t',cfg,'paper','test',note,work)
   self.assertEqual(result['status'],'partial');self.assertIn('inspect before retrying',result['warnings'][0])
 def test_daily_route_remains_unchanged(self):
  with tempfile.TemporaryDirectory() as d:
   work=Path(d).resolve();note=work/'daily.md';note.write_text('# Daily');cfg={'papers_id':'p','daily_id':'daily','collection_id':'legacy'}
   with mock.patch.object(c,'pages',return_value=[]),mock.patch.object(c,'confirm_visible',return_value=True),mock.patch.object(c,'create_doc',return_value={'id':'daily-doc','url':'/doc/d'}) as create,mock.patch.object(c,'ensure_topic_collection') as ensure:
    result=c.publish('http://localhost:13030','t',cfg,'daily','2026-12-09论文推荐',note,work)
   self.assertEqual(create.call_args.args[-2:],('legacy','daily'));self.assertEqual(result['status'],'created');ensure.assert_not_called()
 def test_existing_document_is_not_overwritten(self):
  with tempfile.TemporaryDirectory() as d:
   work=Path(d).resolve(); note=work/'n.md'; note.write_text('x'); cfg={'papers_id':'p','daily_id':'d','collection_id':'c'}
   with mock.patch.object(c,'find_papers',return_value=[{'id':'old','title':'Paper','collection':'WM','url':'http://localhost:13030/doc/old'}]),mock.patch.object(c,'create_doc') as create:
    result=c.publish('http://localhost:13030','t',cfg,'paper','Paper',note,work)
   create.assert_not_called(); self.assertEqual(result['status'],'exists')

if __name__=='__main__': unittest.main()
