import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import notion_publish as n
import configure_notion as config

A='4302ad0a-b004-810b-9ce5-f315a20d923c'
B='4302ad0a-b004-80eb-bf3c-da5b5934a6cc'
C='4302ad0a-b004-8093-bc66-e53bc7aae8ca'
R='https://app.notion.com/p/Research-Interests-4302ad0ab004810b9ce5f315a20d923c?source=copy_link'
P='https://app.notion.com/p/Paper-Notes-4302ad0ab00480ebbf3cda5b5934a6cc?source=copy_link'
D='https://app.notion.com/p/Daily-Arxiv-4302ad0ab0048093bc66e53bc7aae8ca?source=copy_link'

class ConfigureTest(unittest.TestCase):
 def test_urls_and_ids(self):
  self.assertEqual(n.normalize_id(R),A); self.assertEqual(n.normalize_id(B),B)
  self.assertEqual(n.normalize_id('https://www.notion.so/title-'+C+'?block='+A),C)
  self.assertEqual(n.normalize_id('https://example.notion.site/Title-'+B.replace('-','')),B)
  for value in ['https://fake-notion.com/'+B, 'https://notion.so.evil.com/'+B, 'http://notion.so/'+B, 'https://notion.so/path?block='+B, 'not-a-page']:
   with self.assertRaises(n.NotionError): n.normalize_id(value)
 def test_role_specific_settings_beat_generic_and_env_specific_wins(self):
  with mock.patch.object(n,'settings',return_value={'NOTION_DAILY_PARENT_PAGE_ID':C,'NOTION_PARENT_PAGE_ID':B}),mock.patch.dict(os.environ,{'NOTION_PARENT_PAGE_ID':A},clear=True):
   self.assertEqual(n.parent_id('daily'),C); self.assertEqual(n.parent_id('paper'),A)
   with mock.patch.dict(os.environ,{'NOTION_DAILY_PARENT_PAGE_ID':B}): self.assertEqual(n.parent_id('daily'),B)
 def test_three_roles_and_preserves_existing(self):
  with tempfile.TemporaryDirectory() as d:
   f=Path(d)/'notion_settings.json'; f.write_text(json.dumps({'NOTION_PARENT_PAGE_ID':B,'other':'preserved'}))
   with mock.patch.object(n,'SETTINGS_FILE',f),mock.patch.dict(os.environ,{},clear=True),mock.patch.object(n,'request',return_value={'object':'page','parent':{'type':'workspace'}}),mock.patch.object(n,'page_blocks',return_value=[]),mock.patch.object(config.store,'read_markdown',return_value='```yaml\nlanguage: zh\n```'):
    result=config.configure(R,P,D,'token')
   self.assertEqual(result['status'],'configured'); self.assertEqual(result['write_access'],'not_tested')
   saved=json.loads(f.read_text()); self.assertEqual(saved['other'],'preserved'); self.assertEqual(saved['NOTION_RESEARCH_CONFIG_PAGE_ID'],A); self.assertEqual(saved['NOTION_PAPERS_PARENT_PAGE_ID'],B); self.assertEqual(saved['NOTION_DAILY_PARENT_PAGE_ID'],C)
   self.assertEqual(f.stat().st_mode & 0o777,0o600)
 def test_failed_preflight_never_changes_config(self):
  with tempfile.TemporaryDirectory() as d:
   f=Path(d)/'settings.json'; f.write_text('{"other":"untouched"}')
   with mock.patch.object(n,'SETTINGS_FILE',f),mock.patch.dict(os.environ,{},clear=True),mock.patch.object(n,'request',side_effect=n.NotionError('no access')):
    with self.assertRaises(n.NotionError): config.configure(R,P,D,'token')
   self.assertEqual(json.loads(f.read_text()),{'other':'untouched'})
 def test_config_page_must_contain_one_yaml(self):
  with tempfile.TemporaryDirectory() as d:
   f=Path(d)/'settings.json'
   with mock.patch.object(n,'SETTINGS_FILE',f),mock.patch.dict(os.environ,{},clear=True),mock.patch.object(n,'request',return_value={'object':'page'}),mock.patch.object(n,'page_blocks',return_value=[]),mock.patch.object(config.store,'read_markdown',return_value='No YAML'):
    with self.assertRaises(n.NotionError): config.configure(R,P,D,'token')
   self.assertFalse(f.exists())
 def test_role_env_override_reported(self):
  with tempfile.TemporaryDirectory() as d:
   f=Path(d)/'settings.json'
   with mock.patch.object(n,'SETTINGS_FILE',f),mock.patch.dict(os.environ,{'NOTION_DAILY_PARENT_PAGE_ID':B},clear=True),mock.patch.object(n,'request',return_value={'object':'page'}),mock.patch.object(n,'page_blocks',return_value=[]),mock.patch.object(config.store,'read_markdown',return_value='```yaml\nfoo: bar\n```'):
    result=config.configure(R,P,D,'token')
   self.assertEqual(result['environment_overrides'],['NOTION_DAILY_PARENT_PAGE_ID'])

if __name__=='__main__': unittest.main()
