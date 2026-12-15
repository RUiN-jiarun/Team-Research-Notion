import sys,unittest,tempfile
from pathlib import Path
from unittest import mock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import paper_naming as naming
import notion_publish as notion
import notion_store as store
import notion_topics as topics
import outline_client as outline

class NamingTest(unittest.TestCase):
 def test_explicit_id_converts_old_and_new_without_double_id(self):
  meta={'arxiv_id':'2610.27604v2'}
  for title in ('ChronoLatent (2610.27604)', '2610.27604 - ChronoLatent','ChronoLatent'):
   self.assertEqual(naming.paper_title(title,meta),'2610.27604 - ChronoLatent')
 def test_non_arxiv_no_invented_id(self):
  self.assertEqual(naming.paper_title('Research project report',{'source_type':'project_page'}),'Research project report')
 def test_mismatched_id_refused(self):
  for title in ('2611.23417 - ChronoLatent', 'ChronoLatent (2611.23417)'):
   with self.assertRaises(ValueError):naming.paper_title(title,{'arxiv_id':'2610.27604'})
 def test_notion_paper_uses_prefix(self):
  with tempfile.TemporaryDirectory() as d:
   path=Path(d)/'note.md';path.write_text('---\narxiv_id: "2610.27604"\ntitle: "Full name"\n---\nbody')
   with mock.patch.object(store,'find_notes',return_value=[]),mock.patch.object(topics,'ensure_topic',return_value={'id':'abc','title':'WM'}),mock.patch.object(notion,'publish',return_value={'status':'created'}) as pub:
    notion.publish_paper(path,Path(d),'root','token','ChronoLatent (2610.27604)','WM')
   self.assertEqual(pub.call_args.args[4],'2610.27604 - ChronoLatent')
 def test_outline_paper_uses_prefix(self):
  with tempfile.TemporaryDirectory() as d:
   work=Path(d);path=work/'n.md';path.write_text('---\narxiv_id: "2610.27604"\n---\nbody')
   with mock.patch.object(outline,'find_papers',return_value=[]),mock.patch.object(outline,'ensure_topic_collection',return_value={'id':'c'}),mock.patch.object(outline,'create_doc',return_value={'id':'id','url':'/doc/x'}) as create,mock.patch.object(outline,'insert_images',return_value=0),mock.patch.object(outline,'confirm_visible',return_value=True):
    outline.publish('http://localhost:13030','t',{'collection_id':'c'},'paper','ChronoLatent (2610.27604)',path,work,'WM')
   self.assertEqual(create.call_args.args[2],'2610.27604 - ChronoLatent')
if __name__=='__main__':unittest.main()
