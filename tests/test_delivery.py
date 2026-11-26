from pathlib import Path
import sys, json, tempfile, unittest, hashlib, zipfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/'scripts'))
from collect_deliverables import collect, delivery_files
from rename_inputs import build_name
from validate_archive import REQUIRED

def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def write(p,value):p.write_text(json.dumps(value,ensure_ascii=False),encoding='utf-8')

class DeliveryTests(unittest.TestCase):
    def setUp(self):
        base=HERE/'test-runs';base.mkdir(exist_ok=True)
        self.tmp=tempfile.TemporaryDirectory(dir=base);self.root=Path(self.tmp.name)
        self.archive=self.root/'archive';self.archive.mkdir()
        hidden=self.archive/'.paper-workflow';hidden.mkdir()
        for name in REQUIRED:(self.archive/name).write_text('Analysis',encoding='utf-8')
        metadata={'journal':'Journal','year':'2026','author':'Xia','keywords':'疫苗','title':'Original title'}
        self.pdfs=[];rows=[]
        for si in [False,True]:
            name=build_name('Journal','2026','Xia','疫苗','Original title','.pdf',si)
            p=self.archive/name;p.write_bytes(b'%PDF-1.7\noriginal content'+bytes([si]));self.pdfs.append(p)
            rows.append({'path':name,'role':'supplement' if si else 'main','sha256':sha(p),'original_sha256':sha(p),'converted':si,'conversion_review':'pass' if si else 'not_required'})
        self.prep={'metadata':metadata,'mode':'completed','files':rows}
        write(hidden/'input-preparation.json',self.prep)
        word=self.archive/'20261030-文献导读-测试者.docx'
        with zipfile.ZipFile(word,'w') as z:
            z.writestr('word/document.xml','<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>文献导读正文</w:t></w:r></w:p></w:body></w:document>')
        write(hidden/'word-export.json',{'path':str(word),'output_sha256':sha(word)})
        self.out=self.root/'delivery'
    def tearDown(self):self.tmp.cleanup()
    def test_named_pdfs_are_visible_alongside_reports(self):
        result=collect(self.archive,self.out)
        self.assertEqual(len(result['files']),8)
        for p in self.pdfs:self.assertEqual((self.out/p.name).read_bytes(),p.read_bytes())
        self.assertEqual(len(list(self.out.glob('*.md'))),5)
        self.assertEqual(len(list(self.out.glob('*.docx'))),1)
    def test_missing_supplement_blocks_partial_delivery(self):
        self.pdfs[1].unlink()
        with self.assertRaises(ValueError):collect(self.archive,self.out)
        self.assertFalse(self.out.exists())
    def test_wrong_name_blocks_delivery(self):
        self.pdfs[0].rename(self.archive/'unformatted.pdf')
        self.prep['files'][0]['path']='unformatted.pdf'
        write(self.archive/'.paper-workflow/input-preparation.json',self.prep)
        with self.assertRaisesRegex(ValueError,'命名规范'):delivery_files(self.archive)
    def test_manual_file_is_not_overwritten(self):
        self.out.mkdir();target=self.out/REQUIRED[0];target.write_text('manual notes',encoding='utf-8')
        with self.assertRaises(ValueError):collect(self.archive,self.out)
        self.assertEqual(target.read_text(encoding='utf-8'),'manual notes')
    def test_renamed_main_must_preserve_original_pdf_bytes(self):
        self.pdfs[0].write_bytes(b'%PDF-1.7\nchanged content')
        self.prep['files'][0]['sha256']=sha(self.pdfs[0])
        write(self.archive/'.paper-workflow/input-preparation.json',self.prep)
        with self.assertRaisesRegex(ValueError,'原始 PDF 不一致'):collect(self.archive,self.out)
    def test_page_locator_blocks_delivery_before_any_copy(self):
        (self.archive/REQUIRED[-1]).write_text('结果见第 7 页。',encoding='utf-8')
        with self.assertRaisesRegex(ValueError,'页码'):collect(self.archive,self.out)
        self.assertFalse(self.out.exists())

if __name__=='__main__':unittest.main()
