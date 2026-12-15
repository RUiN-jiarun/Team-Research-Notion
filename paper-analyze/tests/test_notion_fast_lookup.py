import contextlib,io,json,sys,unittest
from pathlib import Path
from unittest import mock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import notion_store as store
import notion_topics as topics

ROOT='12345678-1234-1234-1234-123456789abc'
def page(id,title):return {'type':'child_page','id':id,'child_page':{'title':title}}
class FastLookupTests(unittest.TestCase):
 def test_batch_reads_inventory_once_and_never_bodies_for_standard_titles(self):
  pages=[page(str(i),f'2611.{10000+i} - Paper {i}') for i in range(100)]
  with mock.patch.object(store,'paper_pages',return_value=pages) as inventory,mock.patch.object(store,'read_markdown') as md,mock.patch.object(store,'children_pages') as child:
   found=store.find_arxiv_many('t',ROOT,['2611.10001v2','2611.10002','2612.99999','2611.10001'])
  inventory.assert_called_once_with(ROOT,'t');md.assert_not_called();child.assert_not_called()
  self.assertEqual(len(found),3);self.assertEqual(found['2611.10001'][0]['id'],'1');self.assertEqual(found['2612.99999'],[])
 def test_matching_title_never_fetches_even_candidate_body(self):
  with mock.patch.object(store,'paper_pages',return_value=[page('p','2611.23417 - Sample')]),mock.patch.object(store,'read_markdown') as md:
   result=store.find_notes('t',ROOT,paper_id='2611.23417',title='Full long title',source_url='https://arxiv.org/abs/2611.23417')
  self.assertEqual(result[0]['id'],'p');md.assert_not_called()
 def test_legacy_suffix_is_fast(self):
  with mock.patch.object(store,'paper_pages',return_value=[page('p','Sample (2611.23417v2)')]),mock.patch.object(store,'read_markdown') as md:
   found=store.find_arxiv_many('t',ROOT,['2611.23417'])
  self.assertEqual(len(found['2611.23417']),1);md.assert_not_called()
 def test_unstandard_page_metadata_fallback_is_shared_across_batch(self):
  with mock.patch.object(store,'paper_pages',return_value=[page('p','Old note')]),mock.patch.object(store,'read_markdown',return_value='```yaml\narxiv_id: "2611.23417"\n```') as md,mock.patch.object(store,'children_pages',return_value=[]):
   found=store.find_arxiv_many('t',ROOT,['2611.23417','2610.27604'])
  md.assert_called_once_with('p','t');self.assertEqual(len(found['2611.23417']),1);self.assertEqual(found['2610.27604'],[])
 def test_unstandard_container_children_are_discovered(self):
  with mock.patch.object(store,'paper_pages',return_value=[page('folder','Folder')]),mock.patch.object(store,'read_markdown',return_value=''),mock.patch.object(store,'children_pages',return_value=[page('note','2611.23417 - Sample')]):
   found=store.find_arxiv_many('t',ROOT,['2611.23417'])
  self.assertEqual(found['2611.23417'][0]['id'],'note')
 def test_lookup_failure_never_returns_absence(self):
  with mock.patch.object(store,'paper_pages',return_value=[page('p','Old note')]),mock.patch.object(store,'read_markdown',side_effect=store.n.NotionError('offline')):
   with self.assertRaises(store.n.NotionError):store.find_arxiv_many('t',ROOT,['2611.23417'])
 def test_duplicate_candidates_are_not_hidden(self):
  pages=[page('a','2611.23417 - Sample'),page('b','Another (2611.23417)')]
  with mock.patch.object(store,'paper_pages',return_value=pages):
   found=store.find_arxiv_many('t',ROOT,['2611.23417'])
  self.assertEqual(len(found['2611.23417']),2)
 def test_conflicting_title_id_fails_closed(self):
  with mock.patch.object(store,'paper_pages',return_value=[page('p','2611.23417 - Sample (2610.27604)')]):
   with self.assertRaises(store.n.NotionError):store.find_arxiv_many('t',ROOT,['2611.23417'])
 def test_deep_mode_checks_metadata(self):
  with mock.patch.object(store,'paper_pages',return_value=[page('p','2611.23417 - Sample')]) as inventory,mock.patch.object(store,'read_markdown',return_value='```yaml\narxiv_id: "2610.27604"\n```'):
   with self.assertRaises(store.n.NotionError):store.find_arxiv_many('t',ROOT,['2611.23417'],deep=True)
  inventory.assert_called_once_with(ROOT,'t',deep=True)
 def test_direct_inventory_does_not_walk_paper_bodies(self):
  roots=[{'id':'topic-a'},{'id':'topic-b'}]
  with mock.patch.object(topics,'topic_roots',return_value=roots),mock.patch.object(store.n,'request',return_value={'object':'page','in_trash':True}),mock.patch.object(store,'children_pages',side_effect=lambda id,t:[page(id+'-paper','2611.23417 - Sample')]) as child,mock.patch.object(store,'walk_pages') as walk:
   rows=store.paper_pages(ROOT,'t')
  self.assertEqual(len(rows),2);self.assertEqual(child.call_count,2);walk.assert_not_called()
 def test_non_arxiv_url_still_uses_metadata_without_false_negatives(self):
  with mock.patch.object(store,'paper_pages',return_value=[page('p','Short name')]) as inventory,mock.patch.object(store,'read_markdown',return_value='```yaml\nsource_url: "https://example.com/project"\ntitle: "Long full title"\n```'):
   found=store.find_notes('t',ROOT,source_url='https://example.com/project')
  self.assertEqual(found[0]['id'],'p');inventory.assert_called_once_with(ROOT,'t',deep=True)
 def test_invalid_batch_input_precedes_network(self):
  with mock.patch.object(store,'paper_pages') as inventory:
   with self.assertRaises(store.n.NotionError):store.find_arxiv_many('t',ROOT,['not-an-id'])
  inventory.assert_not_called()
 def test_cli_batch_one_lookup(self):
  out=io.StringIO();data={'2611.23417':[]}
  with mock.patch.object(store,'token',return_value='t'),mock.patch.object(store.n,'parent_id',return_value=ROOT),mock.patch.object(store,'find_arxiv_many',return_value=data) as find,mock.patch.object(sys,'argv',['store','find-many','--arxiv-ids','2611.23417']),contextlib.redirect_stdout(out):
   self.assertEqual(store.main(),0)
  find.assert_called_once_with('t',ROOT,['2611.23417'],deep=False);self.assertEqual(json.loads(out.getvalue()),data)
 def test_inventory_checks_all_topic_permissions_even_when_first_matches(self):
  with mock.patch.object(topics,'topic_roots',return_value=[{'id':'first'},{'id':'second'}]),mock.patch.object(store.n,'request',return_value={'object':'page','in_trash':True}),mock.patch.object(store,'children_pages',side_effect=[[page('a','2611.23417 - Sample')],store.n.NotionError('forbidden')]):
   with self.assertRaises(store.n.NotionError):store.find_arxiv_many('t',ROOT,['2611.23417'])
 def test_real_pagination_helpers_read_all_titles_without_markdown(self):
  items=[page(f'{i:032x}','2611.%05d - Sample'%i) for i in range(10000,10101)]
  responses=[{'object':'page','in_trash':True},{'results':items[:100],'has_more':True,'next_cursor':'next'},{'results':items[100:],'has_more':False}]
  with mock.patch.object(topics,'topic_roots',return_value=[{'id':ROOT}]),mock.patch.object(store.n,'request',side_effect=responses) as req,mock.patch.object(store,'read_markdown') as md:
   found=store.find_arxiv_many('t',ROOT,['2611.10100','2611.10000'])
  self.assertEqual(len(found['2611.10100']),1);self.assertEqual(len(found['2611.10000']),1)
  self.assertEqual(req.call_count,3);self.assertIn('start_cursor=next',req.call_args.args[1]);md.assert_not_called()
 def test_batch_ten_ids_has_same_request_count_as_single_in_standard_layout(self):
  roots=[{'id':f'topic-{i}'} for i in range(8)]
  def response(method,path,tok,data=None,content_type='application/json'):
   if path.startswith('/pages/'):return {'object':'page','in_trash':True}
   return {'results':[page(path+'-note','2611.23417 - Sample')],'has_more':False}
  counts=[]
  for ids in [['2611.23417'],['2611.23417']+[f'2612.{10000+i}' for i in range(9)]]:
   with mock.patch.object(topics,'topic_roots',return_value=roots),mock.patch.object(store.n,'request',side_effect=response) as req,mock.patch.object(store,'read_markdown') as md:
    store.find_arxiv_many('t',ROOT,ids)
   counts.append(req.call_count);md.assert_not_called()
  self.assertEqual(counts,[9,9])
if __name__=='__main__':unittest.main()
