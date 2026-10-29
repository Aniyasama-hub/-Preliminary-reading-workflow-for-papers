from pathlib import Path
from tempfile import TemporaryDirectory
import sys,unittest,zipfile,copy
from xml.etree import ElementTree as E

SKILL=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(SKILL/'scripts'))
from export_reading_doc import build,inspect_source,SECTION_KEYS,W
from test_workflow import make_archive,write_json
from validate_archive import validate

class WordExportTests(unittest.TestCase):
    def setUp(self):
        local=Path(__file__).resolve().parent/'test-runs';local.mkdir(exist_ok=True)
        self.temp=TemporaryDirectory(dir=local);self.root=Path(self.temp.name)
        self.source=self.root/'05.文献轮讲归档.md'
        self.source.write_text('# 中文题目\n\n'+ '\n\n'.join(f'完整段落{i}，讨论实验问题与证据。[E001]' for i in range(6)),encoding='utf-8')
        snapshot=inspect_source(self.source)
        self.plan={'source_sha256':snapshot['source_sha256'],'sections':{key:[f'P{i+1:04d}'] for i,key in enumerate(SECTION_KEYS)}}
        self.meta={'title':'中文题目','paperTitle':'English title'}
        self.config={'presenter':'测试者','timezone':'Asia/Shanghai'}
    def tearDown(self):self.temp.cleanup()
    def export(self):return build(self.source,self.plan,self.meta,self.config,self.root,date='20261030')
    def test_complete_content_and_reference_styles(self):
        result=self.export()
        with zipfile.ZipFile(result['path']) as z,zipfile.ZipFile(SKILL/'references/fixed/reading-template.docx') as baseline:
            self.assertEqual(z.read('word/styles.xml'),baseline.read('word/styles.xml'))
            self.assertEqual(z.read('word/theme/theme1.xml'),baseline.read('word/theme/theme1.xml'))
            tree=E.fromstring(z.read('word/document.xml'));original=E.fromstring(baseline.read('word/document.xml'))
            self.assertEqual(E.tostring(tree.find('.//'+W+'sectPr')),E.tostring(original.find('.//'+W+'sectPr')))
            content=''.join(t.text or '' for t in tree.iter(W+'t'))
            for i in range(6):self.assertEqual(content.count(f'完整段落{i}'),1)
            self.assertNotIn('[E001]',content);self.assertNotIn('{{',content)
        self.assertEqual(result['checks']['visual_audit'],'pending')
    def test_missing_or_repeated_paragraph_is_rejected(self):
        self.plan['sections']['authors']=['P0001']
        with self.assertRaisesRegex(ValueError,'不遗漏'):self.export()
        self.assertFalse(list(self.root.glob('*.docx')))
    def test_changed_source_requires_new_plan(self):
        with self.source.open('a',encoding='utf-8') as s:s.write('\n\n新增段落。')
        with self.assertRaisesRegex(ValueError,'哈希'):self.export()
    def test_existing_word_is_preserved(self):
        result=self.export();path=Path(result['path']);original=path.read_bytes()
        with self.assertRaisesRegex(ValueError,'已存在'):self.export()
        self.assertEqual(path.read_bytes(),original)
    def test_author_identifiers_block_export(self):
        with self.source.open('a',encoding='utf-8') as s:s.write(' Email a@example.org')
        self.plan['source_sha256']=inspect_source(self.source)['source_sha256']
        with self.assertRaisesRegex(ValueError,'身份编号'):self.export()
    def test_unknown_presenter_is_not_inferred(self):
        self.config['presenter']=''
        with self.assertRaisesRegex(ValueError,'汇报人'):self.export()
    def test_archive_requires_visual_review_and_detects_changed_word(self):
        archive=self.root/'archive';facts,_=make_archive(archive)
        source=archive/'05.文献轮讲归档.md'
        front=source.read_text(encoding='utf-8').split('---\n',2)[:2]
        source.write_text('---\n'+front[1]+'---\n\n'+self.source.read_text(encoding='utf-8'),encoding='utf-8')
        plan=copy.deepcopy(self.plan);plan['source_sha256']=inspect_source(source)['source_sha256']
        receipt=build(source,plan,facts['paper'],self.config,archive,date='20261030')
        cfg={'vault_root':str(self.root),'word_export':{'enabled':True}}
        write_json(archive/'.paper-workflow/word-export.json',receipt)
        self.assertEqual(validate(archive,cfg)['status'],'fail')
        receipt['checks']['visual_audit']='pass';receipt['renderer']='test renderer';receipt['reviewed_pages']=1
        write_json(archive/'.paper-workflow/word-export.json',receipt)
        self.assertEqual(validate(archive,cfg)['errors'],[])
        with Path(receipt['path']).open('ab') as stream:stream.write(b'changed')
        self.assertTrue(any('Word 文件已变化' in err for err in validate(archive,cfg)['errors']))

if __name__=='__main__':unittest.main()
