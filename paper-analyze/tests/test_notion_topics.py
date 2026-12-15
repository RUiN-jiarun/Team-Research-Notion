import sys,tempfile,unittest
from pathlib import Path
from unittest import mock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import notion_topics as t
import notion_publish as n
import notion_store as store
ROOT='12345678-1234-1234-1234-123456789abc'
TOPIC='a2345678-1234-1234-1234-123456789abc'
SRC='c2345678-1234-1234-1234-123456789abc'
def item(id,title):
 return {'object':'page','id':id,'parent':{'data_source_id':SRC},'properties':{'名称':{'type':'title','title':[{'plain_text':title}]}}}
class TopicTest(unittest.TestCase):
 def test_alias_and_pagination(self):
  data=[{'results':[item(TOPIC,'World Model')],'has_more':True,'next_cursor':'a'}, {'results':[item(ROOT,'Agents')],'has_more':False}]
  with mock.patch.object(t,'data_source_id',return_value=SRC),mock.patch.object(n,'request',side_effect=data) as req:
   rows=t.topic_roots('t')
  self.assertEqual([x['topic'] for x in rows],['WM','Agents & Autonomous Systems']);self.assertEqual(req.call_args.args[3]['start_cursor'],'a')
 def test_duplicate_alias_stops(self):
  data={'results':[item(TOPIC,'World Model'),item(ROOT,'WM')],'has_more':False}
  with mock.patch.object(t,'data_source_id',return_value=SRC),mock.patch.object(n,'request',return_value=data):
   with self.assertRaises(n.NotionError):t.topic_roots('t')
 def test_existing_topic_no_write(self):
  with mock.patch.object(t,'topic_roots',return_value=[{'id':TOPIC,'title':'World Model','topic':'WM'}]),mock.patch.object(n,'request') as req:
   self.assertEqual(t.ensure_topic(ROOT,'t','World Model')['id'],TOPIC);req.assert_not_called()
 def test_create_topic_in_database(self):
  schema={'properties':{'名称':{'type':'title'}}}
  with mock.patch.object(t,'topic_roots',return_value=[]),mock.patch.object(t,'data_source_id',return_value=SRC),mock.patch.object(n,'request',side_effect=[schema,{'id':TOPIC},{'object':'page','parent':{'data_source_id':SRC}}]) as req:
   result=t.ensure_topic(ROOT,'t','GS')
  self.assertEqual(result['status'],'created');self.assertEqual(req.call_args_list[1].args[3]['parent']['data_source_id'],SRC)
 def test_duplicate_checked_before_topic_publication(self):
  with tempfile.TemporaryDirectory() as d:
   note=Path(d)/'note.md';note.write_text('---\narxiv_id: "2611.23417"\ntitle: "Sample"\n---\nbody')
   with mock.patch.object(store,'find_notes',return_value=[{'id':'old'}]),mock.patch.object(t,'ensure_topic') as ensure:
    result=n.publish_paper(note,Path(d),ROOT,'token','Sample','WM')
   self.assertEqual(result['status'],'exists');ensure.assert_not_called()
 def test_paper_routes_to_topic(self):
  with tempfile.TemporaryDirectory() as d:
   note=Path(d)/'note.md';note.write_text('---\ntitle: "Sample"\n---\nbody')
   with mock.patch.object(store,'find_notes',return_value=[]),mock.patch.object(t,'ensure_topic',return_value={'id':TOPIC,'title':'World Model','topic':'WM'}),mock.patch.object(n,'publish',return_value={'status':'created'}) as pub:
    result=n.publish_paper(note,Path(d),ROOT,'token','Sample','WM')
   self.assertEqual(pub.call_args.args[2],TOPIC);self.assertEqual(result['topic_page'],'World Model')
 def test_search_includes_legacy_and_topics(self):
  with mock.patch.object(t,'topic_roots',return_value=[{'id':TOPIC}]),mock.patch.object(n,'request',return_value={'object':'page','in_trash':False}),mock.patch.object(store,'walk_pages',side_effect=lambda root,token:[{'id':root+'-note'}]),mock.patch.object(store,'children_pages',side_effect=lambda root,token:[{'id':root+'-note'}]):
   self.assertEqual([x['id'] for x in store.paper_pages(ROOT,'t')],[ROOT+'-note',TOPIC+'-note'])
 def test_search_skips_trashed_legacy(self):
  with mock.patch.object(t,'topic_roots',return_value=[{'id':TOPIC}]),mock.patch.object(n,'request',return_value={'object':'page','in_trash':True}),mock.patch.object(store,'children_pages',side_effect=lambda root,token:[{'id':root+'-note'}]) as walk:
   self.assertEqual([x['id'] for x in store.paper_pages(ROOT,'t')],[TOPIC+'-note']);walk.assert_called_once_with(TOPIC,'t')
if __name__=='__main__':unittest.main()
