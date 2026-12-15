import os,sys,unittest,contextlib,io,tempfile,json
from pathlib import Path
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import notion_store as store

class StoreTest(unittest.TestCase):
 def test_metadata_ignores_mentioned_other_papers(self):
  md='<toggle>\n📋 元数据\n\n```yaml\ndocument_id: "2611.23417"\narxiv_id: "2611.23417"\ntitle: "Example Paper"\nsource_url: "https://arxiv.org/abs/2611.23417"\n```\n</toggle>\n\nMentions arxiv_id: 9999.99999'
  self.assertEqual(store.metadata(md)['arxiv_id'],'2611.23417')
  self.assertEqual(store.metadata(md)['title'],'Example Paper')
 def test_search_by_id_uses_stable_id_and_reads_remote(self):
  blocks=[{'id':'a','child_page':{'title':'Example Paper'}},{'id':'b','child_page':{'title':'Other'}}]
  mds={'a':'```yaml\narxiv_id: "2611.23417"\ntitle: "Example Paper"\n```','b':'No metadata, but references arxiv_id: 2611.23417'}
  with mock.patch.object(store,'paper_pages',return_value=blocks),mock.patch.object(store,'read_markdown',side_effect=lambda id,t:mds[id]),mock.patch.object(store,'children_pages',return_value=[]):
   results=store.find_notes('t','parent',paper_id='2611.23417v2')
  self.assertEqual([r['id'] for r in results],['a'])
 def test_incomplete_read_fails_closed(self):
  with mock.patch.object(store.n,'request',return_value={'markdown':'x','truncated':True}),mock.patch.object(store.n,'normalize_id',return_value='page'):
   with self.assertRaises(store.n.NotionError): store.read_markdown('page','token')
 def test_config_requires_one_code_block(self):
  with mock.patch.dict(os.environ,{'NOTION_RESEARCH_CONFIG_PAGE_ID':'id'}),mock.patch.object(store,'read_markdown',return_value='```yaml\na: 1\n```\n'):
   text,id=store.get_config('t','p'); self.assertEqual(text,'a: 1\n'); self.assertEqual(id,'id')
 def test_append_is_incremental_and_preserves_remote_page(self):
  with tempfile.TemporaryDirectory() as d:
   note=Path(d)/'extra.md'; note.write_text('## Supplement\n\nNew evidence.\n')
   output=io.StringIO()
   response={'markdown':'old content\n\n## Supplement\n\nNew evidence.','warnings':[]}
   with mock.patch.object(store,'token',return_value='t'), mock.patch.object(store.n,'parent_id',return_value='parent'), mock.patch.object(store.n,'normalize_id',side_effect=lambda x:x), mock.patch.object(store,'read_markdown',return_value='old content'), mock.patch.object(store.n,'request',return_value=response) as req, mock.patch.object(sys,'argv',['store','append','--page-id','page','--input',str(note),'--work-dir',d]), contextlib.redirect_stdout(output):
    rc=store.main()
   self.assertEqual(rc,0); self.assertEqual(json.loads(output.getvalue())['status'],'appended')
   payload=req.call_args.args[3]; self.assertEqual(payload['type'],'insert_content'); self.assertEqual(payload['insert_content']['position']['type'],'end')
   self.assertEqual(payload['insert_content']['content'],'## Supplement\n\nNew evidence.\n')
   self.assertNotIn('replace_content',payload)
 def test_daily_list_uses_daily_parent(self):
  output=io.StringIO()
  with mock.patch.object(store,'token',return_value='t'), mock.patch.object(store.n,'parent_id',return_value='daily-parent') as parent, mock.patch.object(store.n,'normalize_id',side_effect=lambda x:x), mock.patch.object(store,'children_pages',return_value=[]) as walk, mock.patch.object(sys,'argv',['store','list','--kind','daily']), contextlib.redirect_stdout(output):
   rc=store.main()
  self.assertEqual(rc,0); parent.assert_called_once_with('daily'); walk.assert_called_once_with('daily-parent','t'); self.assertEqual(json.loads(output.getvalue()),[])
 def test_no_false_success_if_remote_search_fails(self):
  with mock.patch.object(store,'paper_pages',side_effect=store.n.NotionError('offline')):
   with self.assertRaises(store.n.NotionError): store.find_notes('t','p',paper_id='1234.5678')
if __name__=='__main__': unittest.main()
