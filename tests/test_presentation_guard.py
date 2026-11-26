from pathlib import Path
import hashlib
import io
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from presentation_guard import markdown_issues,docx_issues
from export_reading_doc import build,inspect_source
from test_workflow import make_archive,REQUIRED
from validate_archive import validate

W='http://schemas.openxmlformats.org/wordprocessingml/2006/main'

def package(content,part='document.xml'):
    data=io.BytesIO()
    with zipfile.ZipFile(data,'w') as z:
        if part!='document.xml':z.writestr('word/document.xml',f'<w:document xmlns:w="{W}"><w:body/></w:document>')
        z.writestr('word/'+part,f'<w:document xmlns:w="{W}"><w:body>{content}</w:body></w:document>')
    data.seek(0)
    return data

class PresentationTests(unittest.TestCase):
    def test_page_locators_and_navigation_are_rejected(self):
        for text in ['见第七页','第 3–5 页','原文 7 页','PDF p. 7','pp. 3–5','Page 3 of 5','page:7','[结果](paper.pdf#page=3)','<!-- id:P-R-001 page:7 -->','快速导航','## 目录','Table of Contents','[证据](#results)','[[paper#Results]]','P-R2-014','---\npages: null\n---\n正文']:
            with self.subTest(text=text):self.assertTrue(markdown_issues(text))
    def test_science_numbers_and_evidence_remain_allowed(self):
        text='Fig. 3c、图 4 和 Table S2 显示，p = 0.04，p 0.04，p53、p21 与 P7 模型，n = 5，剂量 2.5 mg/kg，14 天后测量，结果增加 21.1%。[E001]'
        self.assertEqual(markdown_issues(text),[])
    def test_docx_checks_body_header_footer_and_fields(self):
        cases=[('<w:p><w:r><w:t>第3页</w:t></w:r></w:p>','document.xml'),('<w:p><w:r><w:t>7</w:t></w:r></w:p>','footer1.xml'),('<w:p><w:fldSimple w:instr="PAGE"/></w:p>','header1.xml'),('<w:p><w:r><w:instrText> PA</w:instrText></w:r><w:r><w:instrText>GEREF target </w:instrText></w:r></w:p>','document.xml'),('<w:p><w:hyperlink w:anchor="results"><w:r><w:t>跳转</w:t></w:r></w:hyperlink></w:p>','document.xml'),('<w:p><w:pPr><w:pStyle w:val="TOC1"/></w:pPr></w:p>','document.xml')]
        for content,part in cases:
            with self.subTest(part=part):self.assertTrue(docx_issues(package(content,part)))
    def test_source_is_rejected_before_paragraph_cleanup_can_hide_navigation(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/REQUIRED[-1];path.write_text('# 题目\n\n快速导航\n\n正文见第 7 页。',encoding='utf-8')
            with self.assertRaisesRegex(ValueError,'页码'):inspect_source(path)
    def test_archive_blocks_page_information_but_keeps_hidden_mapping(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)/'archive';make_archive(root)
            self.assertEqual(validate(root,{})['errors'],[])
            with (root/REQUIRED[-1]).open('a',encoding='utf-8') as stream:stream.write('\n\n结果见第 7 页。')
            self.assertTrue(any('页码' in error for error in validate(root,{})['errors']))

if __name__=='__main__':unittest.main()
