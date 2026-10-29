from __future__ import annotations
import copy
import hashlib
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
import uuid
import shutil
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent
sys.path.insert(0, str(SKILL / 'scripts'))
from validate_archive import validate, REQUIRED
from workflow_config import load_config

def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False), encoding='utf-8')

def make_archive(root):
    root.mkdir(parents=True)
    source = root / 'paper.md'
    source.write_text('Treatment reduced bacterial burden by 2 log units.\n', encoding='utf-8')
    paper = {'title': '合成测试论文', 'paperTitle': 'Synthetic paper', 'authors': ['A'], 'correspondingAuthors': ['A'],
             'year': 2026, 'journal': 'Fixture', 'doi': '10.0000/test', 'paperType': 'research',
             'domains': ['infection'], 'type': 'paper-archive', 'tags': ['test']}
    facts = {'schema_version': '5.1', 'paper': paper,
             'files': [{'path': 'paper.md', 'original_path': 'fixture', 'role': 'main', 'pages': None,
                        'sha256': hashlib.sha256(source.read_bytes()).hexdigest()}],
             'study': {}, 'figures': [], 'limitations': {'author': [], 'workflow': []}, 'external': [],
             'claims': [{'id': 'C001', 'text': 'Treatment reduced bacterial burden.', 'source_kind': 'reported_fact',
                         'evidence_ids': ['E001'], 'strength': 'limited', 'boundary': 'Synthetic fixture'}]}
    evidence = [{'id': 'E001', 'claim_ids': ['C001'], 'paragraph_ids': ['P-R-001'], 'pages': [], 'source_file': 'paper.md',
                 'figures': [], 'tables': [], 'quote': '2 log units', 'numbers': ['2 log units'],
                 'source_kind': 'reported_fact', 'confidence': 'high'}]
    hidden = root / '.paper-workflow'
    write_json(hidden/'facts.json', facts)
    write_json(hidden/'evidence.json', evidence)
    write_json(hidden/'page-map.json', {'P-R-001': {'source_file': 'paper.md', 'pages': [], 'section': 'Results'}})
    write_json(hidden/'sources.json', [])
    (root/REQUIRED[0]).write_text('<!-- id:P-R-001 page:null -->\nTreatment reduced bacterial burden by 2 log units.\n', encoding='utf-8')
    for name in REQUIRED[1:]: (root/name).write_text('Treatment reduced bacterial burden. [E001]\n', encoding='utf-8')
    import yaml
    (root/REQUIRED[-1]).write_text('---\n'+yaml.safe_dump(paper, allow_unicode=True)+'---\nTreatment reduced bacterial burden. [E001]\n', encoding='utf-8')
    return facts, evidence

class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.base = HERE.parent.parent / '.paper-workflow-test-runs' / uuid.uuid4().hex
        self.base.mkdir(parents=True)
        self.root = self.base/'archive'
        self.facts,self.evidence = make_archive(self.root)
        self.config = {'vault_root': str(self.base)}
    def tearDown(self):
        assert self.base.resolve().is_relative_to((HERE.parent.parent / '.paper-workflow-test-runs').resolve())
        shutil.rmtree(self.base)
    def check_archive(self): return validate(self.root,self.config)
    def test_valid_markdown_without_pdf_pages(self):
        result=self.check_archive(); self.assertEqual(result['errors'],[]); self.assertTrue(result['warnings'])
    def test_dangling_paragraph(self):
        self.evidence[0]['paragraph_ids']=['P-MISSING'];write_json(self.root/'.paper-workflow/evidence.json',self.evidence)
        self.assertTrue(any('不存在的段落' in s for s in self.check_archive()['errors']))
    def test_duplicate_evidence(self):
        write_json(self.root/'.paper-workflow/evidence.json',self.evidence*2)
        self.assertTrue(any('重复 ID' in s for s in self.check_archive()['errors']))
    def test_hash_change(self):
        (self.root/'paper.md').write_text('changed',encoding='utf-8')
        self.assertTrue(any('哈希不一致' in s for s in self.check_archive()['errors']))
    def test_invalid_mapping_json(self):
        (self.root/'.paper-workflow/page-map.json').write_text('{',encoding='utf-8')
        self.assertEqual(self.check_archive()['status'],'fail')
    def test_malformed_evidence_type_is_rejected(self):
        self.evidence[0]['source_kind']=['reported_fact']
        write_json(self.root/'.paper-workflow/evidence.json',self.evidence)
        self.assertEqual(self.check_archive()['status'],'fail')
    def test_old_schema_requires_preview(self):
        self.facts['schema_version']='6.0'
        write_json(self.root/'.paper-workflow/facts.json',self.facts)
        self.assertTrue(any('schema_version' in s for s in self.check_archive()['errors']))
    def test_invalid_yaml(self):
        (self.root/REQUIRED[-1]).write_text('---\ntitle: [\n---\n[E001]',encoding='utf-8')
        self.assertTrue(any('YAML' in s for s in self.check_archive()['errors']))
    def test_external_only_cannot_support_paper_claim(self):
        self.evidence[0].update(source_kind='external_context',paragraph_ids=[],external_source_id='S1')
        write_json(self.root/'.paper-workflow/evidence.json',self.evidence)
        write_json(self.root/'.paper-workflow/sources.json',[{'id':'S1','url':'https://example.org/paper','title':'Other paper','source_type':'publisher','retrieved':'2026-10-25','full_text_viewed':True,'used_for':'context'}])
        self.assertTrue(any('缺少本文证据' in s for s in self.check_archive()['errors']))
    def test_existing_table_overview_allowed(self):
        overview=self.base/'文献精读总览.md';overview.write_text('| 论文 |\n| --- |\n| [[archive/05.文献轮讲归档]] |',encoding='utf-8')
        self.assertEqual(validate(self.root,self.config,overview)['errors'],[])
    def test_broken_wikilink(self):
        with (self.root/REQUIRED[-1]).open('a',encoding='utf-8') as f:f.write('\n[[missing-note]]')
        self.assertTrue(any('链接' in s for s in self.check_archive()['errors']))
    def test_config_precedence(self):
        (self.base/'vault-config.yaml').write_text('presentation_minutes: 30\nknowledge_root: library\n',encoding='utf-8')
        self.assertEqual(load_config(archive=self.root)['presentation_minutes'],30)
        (self.root/'.paper-workflow/config.yaml').write_text('presentation_minutes: 15\n',encoding='utf-8')
        self.assertEqual(load_config(archive=self.root)['presentation_minutes'],15)
    def test_export_preview_is_read_only_and_apply_is_searchable(self):
        (self.root/'.paper-workflow/config.yaml').write_text('word_export:\n  enabled: false\n', encoding='utf-8')
        library=self.base/'library';script=SKILL/'scripts/export_knowledge_candidates.py'
        command=[sys.executable,'-X','utf8','-B',str(script),str(self.root),'--library',str(library)]
        result=subprocess.run(command,capture_output=True,text=True,encoding='utf-8')
        self.assertEqual(result.returncode,0,result.stderr); self.assertFalse(library.exists())
        refused=subprocess.run(command+['--apply'],capture_output=True,text=True,encoding='utf-8')
        self.assertNotEqual(refused.returncode,0);self.assertFalse(library.exists())
        write_json(self.root/'.paper-workflow/status.json',{'state':'completed','checks':{'model_audit':'pass'},'open_items':[]})
        result=subprocess.run(command+['--apply'],capture_output=True,text=True,encoding='utf-8')
        self.assertEqual(result.returncode,0,result.stderr)
        search=subprocess.run([sys.executable,'-X','utf8','-B',str(SKILL/'scripts/search_knowledge.py'),'--library',str(library),'--query','bacterial burden'],capture_output=True,text=True,encoding='utf-8')
        self.assertEqual(search.returncode,0,search.stderr)
        self.assertTrue(json.loads(search.stdout)['results'])
    def test_prepare_uses_configuration(self):
        config=self.base/'config.yaml';library=self.base/'library'
        config.write_text('knowledge_root: library\nknowledge:\n  raw_mode: reference\n',encoding='utf-8')
        result=subprocess.run([sys.executable,'-X','utf8','-B',str(SKILL/'scripts/prepare_knowledge.py'),'--config',str(config),'--input',str(self.root/'paper.md'),'--apply'],capture_output=True,text=True,encoding='utf-8')
        self.assertEqual(result.returncode,0,result.stderr)
        row=json.loads((library/'catalog.jsonl').read_text(encoding='utf-8').splitlines()[0])
        self.assertEqual(row['storage'],'reference');self.assertFalse((library/'raw').exists())

if __name__=='__main__': unittest.main()
