import importlib.util
import contextlib
import io
import sys
import json
import os
import re
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest import mock

p = Path(__file__).resolve().parents[1] / 'scripts' / 'notion_publish.py'
spec = importlib.util.spec_from_file_location('notion_publish', p)
n = importlib.util.module_from_spec(spec); spec.loader.exec_module(n)
PARENT = '12345678-1234-1234-1234-123456789abc'
PAGE = 'a2345678-1234-1234-1234-123456789abc'

class TestPublish(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.vault = Path(self.temp.name).resolve(); self.note = self.vault/'note.md'
        (self.vault/'images').mkdir(); (self.vault/'images'/'figure.png').write_bytes(b'figure')
        self.original = '# Title\n\nScore: 7.5\n\n![[figure.png|800]]\n\n[[other|Display]]\n\n```\n[[unchanged]]\n```\n'
        self.note.write_text(self.original)
    def test_markdown_converts_links_and_resolves_images(self):
        md, imgs, warnings = n.prepare_markdown(self.original, self.note, self.vault)
        self.assertIn('Score: 7.5', md); self.assertIn('Display', md)
        self.assertIn('[[unchanged]]', md); self.assertEqual(imgs[0][1], self.vault/'images'/'figure.png')
        self.assertFalse(warnings); self.assertEqual(self.note.read_text(), self.original)
    def test_frontmatter_is_collapsed_and_preserved(self):
        source = '---\ntitle: "Example"\ntags:\n  - [[original]]\nscore: 8.5\n---\n\n# Main text\n'
        md, _, warnings = n.prepare_markdown(source, self.note, self.vault)
        self.assertTrue(md.startswith('<toggle>\n📋 元数据\n'))
        self.assertIn('```yaml\ntitle: "Example"\ntags:\n  - [[original]]\nscore: 8.5\n```', md)
        self.assertIn('</toggle>\n\n# Main text', md)
        self.assertFalse(warnings)
    def test_non_frontmatter_and_incomplete_frontmatter_are_unchanged(self):
        for text in ('# Heading\n\n---\nbody\n', '---\ntitle: example\n'):
            self.assertEqual(n.collapse_frontmatter(text), text)
    def test_frontmatter_fence_is_longer_than_metadata_backticks(self):
        md=n.collapse_frontmatter('---\nfield: "```"\n---\n# Body\n')
        self.assertIn('````yaml\nfield: "```"\n````', md)
    def test_missing_and_ambiguous_images_are_reported(self):
        (self.vault/'other').mkdir(); (self.vault/'other'/'figure.png').write_bytes(b'x')
        md, imgs, warnings = n.prepare_markdown('![[figure.png]]\n![[missing.png]]\n', self.note, self.vault)
        # Preferred note-local image wins; missing is reported.
        self.assertEqual(len(imgs), 1); self.assertEqual(len(warnings), 1); self.assertIn('未能导入', md)
        (self.vault/'images'/'figure.png').unlink(); (self.vault/'third').mkdir(); (self.vault/'third'/'figure.png').write_bytes(b'x')
        _, imgs, warnings = n.prepare_markdown('![[figure.png]]\n', self.note, self.vault)
        self.assertFalse(imgs); self.assertIn('ambiguous', warnings[0])
    def test_refuses_outside_vault(self):
        path, warning = n.safe_image_path('../x.png', self.note, self.vault)
        self.assertIsNone(path); self.assertTrue(warning)
    def test_create_with_uploaded_image_and_no_note_mutation(self):
        calls = []
        state = {}
        def request(method, path, token, data=None, content_type='application/json'):
            calls.append((method,path,data))
            if method == 'GET' and PARENT in path:
                return {'results':[], 'has_more':False}
            if path == '/pages':
                marker = re.search(r'\[(NOTION_IMAGE_[0-9a-f]+: figure.png)\]', data['markdown']).group(0)
                state['marker'] = marker
                return {'id':PAGE,'url':'https://notion.test/page'}
            if method == 'GET' and PAGE in path:
                return {'results':[{'type':'paragraph','id':'marker-id','paragraph':{'rich_text':[{'plain_text':state['marker']}]}}] + ([{'id':'image-block','type':'image','image':{'caption':[{'plain_text':'figure.png'}]}}] if state.get('inserted') else []), 'has_more':False}
            if path=='/file_uploads': return {'id':'file-id'}
            if path.endswith('/send'): return {'status':'uploaded'}
            if method=='PATCH':
                state['inserted'] = True
                return {'results':[{'id':'image-block'}]}
            if method=='DELETE': return {'id':'marker-id'}
            raise AssertionError((method,path))
        with mock.patch.object(n,'request',side_effect=request):
            result=n.publish(self.note,self.vault,PARENT,'secret','Title')
        self.assertEqual(result['status'],'created'); self.assertEqual(result['images_uploaded'],1)
        self.assertEqual(self.note.read_text(),self.original)
        body=[v for m,p,v in calls if p=='/pages'][0]
        self.assertEqual(body['markdown_version'],'v2'); self.assertIn('Score: 7.5',body['markdown'])
        insert=[v for m,p,v in calls if m=='PATCH'][0]
        self.assertEqual(insert['position']['after_block']['id'],'marker-id')
        self.assertTrue(any(m=='DELETE' and p.endswith('/marker-id') for m,p,_ in calls))
    def test_pagination_and_existing_skips_mutations(self):
        results=iter([{'results':[], 'has_more':True,'next_cursor':'next'}, {'results':[{'type':'child_page','id':PAGE,'child_page':{'title':'Title'}}], 'has_more':False}])
        with mock.patch.object(n,'request',side_effect=lambda *a,**k: next(results)) as req:
            result=n.publish(self.note,self.vault,PARENT,'secret','Title')
        self.assertEqual(result['status'],'exists'); self.assertEqual(req.call_count,2)
        self.assertTrue(all(c.args[0]=='GET' for c in req.call_args_list))
    def test_image_failure_reports_partial(self):
        state = {}
        def request(method,path,token,data=None,content_type='application/json'):
            if method == 'GET' and PARENT in path: return {'results':[], 'has_more':False}
            if path == '/pages':
                state['marker'] = re.search(r'\[NOTION_IMAGE_[0-9a-f]+: figure.png\]', data['markdown']).group(0)
                return {'id':PAGE, 'url':'https://notion.test/page'}
            if method == 'GET' and PAGE in path:
                return {'results':[{'type':'paragraph','id':'marker-id','paragraph':{'rich_text':[{'plain_text':state['marker']}]}}], 'has_more':False}
            raise n.NotionError('upload failed')
        with mock.patch.object(n,'request',side_effect=request) as req:
            result=n.publish(self.note,self.vault,PARENT,'secret','Title')
        self.assertEqual(result['status'],'partial'); self.assertEqual(result['images_uploaded'],0); self.assertTrue(result['warnings'])
        self.assertFalse(any(c.args[0]=='DELETE' for c in req.call_args_list))
    def test_cli_missing_config_and_no_secret_leak(self):
        stderr=io.StringIO()
        with mock.patch.object(n,'notion_token',return_value=None), \
             mock.patch.object(sys,'argv',['notion_publish','--note',str(self.note),'--work-dir',str(self.vault),'--kind','daily']), \
             contextlib.redirect_stderr(stderr):
            code=n.main()
        self.assertEqual(code,1); self.assertEqual(json.loads(stderr.getvalue())['status'],'error')
    def test_environment_token_takes_priority(self):
        with mock.patch.dict(os.environ,{'NOTION_TOKEN':'test-token'},clear=True), mock.patch.object(n.subprocess,'run') as run:
            self.assertEqual(n.notion_token(),'test-token'); run.assert_not_called()
    def test_keychain_fallback(self):
        result=mock.Mock(returncode=0,stdout='keychain-secret\n')
        with mock.patch.dict(os.environ,{},clear=True), mock.patch.object(n.sys,'platform','darwin'), mock.patch.object(n.Path,'is_file',return_value=True), mock.patch.object(n.subprocess,'run',return_value=result):
            self.assertEqual(n.notion_token(),'keychain-secret')

if __name__ == '__main__': unittest.main()
