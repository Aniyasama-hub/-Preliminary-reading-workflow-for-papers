from pathlib import Path
import sys,unittest,tempfile,hashlib
import fitz
HERE=Path(__file__).resolve().parent
SKILL=HERE.parent
sys.path.insert(0,str(SKILL/'scripts'))
from prepare_inputs import prepare

def fake_pdf(source,target):
    doc=fitz.open();page=doc.new_page();page.insert_text((70,70),'Converted supplement content');doc.save(target);doc.close();return 'test converter'

class InputPreparationTests(unittest.TestCase):
    def setUp(self):
        base=HERE/'test-runs';base.mkdir(exist_ok=True)
        self.tmp=tempfile.TemporaryDirectory(dir=base);self.root=Path(self.tmp.name)
        self.main=self.root/'raw.pdf';fake_pdf(None,self.main)
        self.si=self.root/'appendix.docx';self.si.write_bytes(b'original office source')
        self.meta={'journal':'Journal','year':'2026','author':'Xia','keywords':'疫苗','title':'Tumor therapy/prevention'}
        self.out=self.root/'archive'
    def tearDown(self):self.tmp.cleanup()
    def test_preview_does_not_write(self):
        result=prepare(self.main,[self.si],self.out,self.meta)
        self.assertEqual(result['mode'],'preview');self.assertFalse(self.out.exists())
    def test_conversion_naming_and_originals(self):
        original=self.si.read_bytes();result=prepare(self.main,[self.si],self.out,self.meta,apply=True,converter=fake_pdf)
        self.assertEqual(self.si.read_bytes(),original)
        self.assertTrue(result['files'][1]['path'].endswith('-SI.pdf'))
        self.assertNotIn('/',result['files'][0]['path'])
        for row in result['files']:
            self.assertTrue((self.out/row['path']).is_file());self.assertTrue((self.out/row['original_copy']).is_file())
        self.assertEqual(result['files'][1]['conversion_review'],'pending')
    def test_failed_conversion_publishes_no_named_pdf(self):
        def fail(source,target):
            if source.suffix=='.docx':raise ValueError('conversion failed')
            return fake_pdf(source,target)
        with self.assertRaises(ValueError):prepare(self.main,[self.si],self.out,self.meta,apply=True,converter=fail)
        self.assertEqual(list(self.out.glob('*.pdf')),[])
    def test_extension_change_is_not_a_pdf_conversion(self):
        def invalid(source,target):target.write_bytes(b'not a PDF');return 'invalid'
        with self.assertRaises(ValueError):prepare(self.main,[self.si],self.out,self.meta,apply=True,converter=invalid)
        self.assertEqual(list(self.out.glob('*.pdf')),[])
    def test_target_conflict_does_not_overwrite(self):
        prepare(self.main,[self.si],self.out,self.meta,apply=True,converter=fake_pdf)
        with self.assertRaisesRegex(ValueError,'已存在'):prepare(self.main,[self.si],self.out,self.meta,apply=True,converter=fake_pdf)
    def test_multiple_supplements_get_unique_numbers(self):
        extra=self.root/'second.xlsx';extra.write_bytes(b'worksheet')
        result=prepare(self.main,[self.si,extra],self.out,self.meta)
        self.assertTrue(result['files'][1]['path'].endswith('-SI-01.pdf'))
        self.assertTrue(result['files'][2]['path'].endswith('-SI-02.pdf'))
    def test_markdown_main_remains_readable_markdown(self):
        main=self.root/'paper.md';main.write_text('# Original\n\nFull text',encoding='utf-8')
        result=prepare(main,[self.si],self.out,self.meta,apply=True,converter=fake_pdf)
        self.assertTrue(result['files'][0]['path'].endswith('.md'))
        self.assertEqual((self.out/result['files'][0]['path']).read_text(encoding='utf-8'),main.read_text(encoding='utf-8'))
if __name__=='__main__':unittest.main()
