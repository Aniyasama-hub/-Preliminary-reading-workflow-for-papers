"""Copy, convert and name a paper and its supplements before analysis."""
from __future__ import annotations
import argparse,hashlib,json,shutil,subprocess,tempfile,sys
from pathlib import Path
from rename_inputs import build_name

OFFICE_WORD={'.doc','.docx','.odt','.rtf','.txt'}
OFFICE_EXCEL={'.xls','.xlsx','.ods'}
OFFICE_POWERPOINT={'.ppt','.pptx','.odp'}
IMAGES={'.png','.jpg','.jpeg','.tif','.tiff','.bmp'}

def digest(path):
    with path.open('rb') as s:return hashlib.file_digest(s,'sha256').hexdigest()

def validate_pdf(path):
    import fitz
    if path.read_bytes()[:5]!=b'%PDF-':raise ValueError('转换结果不是 PDF：'+path.name)
    with fitz.open(path) as doc:
        if doc.needs_pass or not len(doc):raise ValueError('PDF 为空或需要密码')
        return len(doc)

def convert_pdf(source,target):
    suffix=source.suffix.lower()
    if suffix=='.pdf':shutil.copy2(source,target);return 'copy'
    if suffix in IMAGES:
        from PIL import Image,ImageSequence
        with Image.open(source) as image:
            pages=[page.convert('RGB') for page in ImageSequence.Iterator(image)]
            pages[0].save(target,'PDF',save_all=True,append_images=pages[1:],resolution=150)
        return 'Pillow'
    if suffix not in OFFICE_WORD|OFFICE_EXCEL|OFFICE_POWERPOINT:
        raise ValueError('无法完整转换此附录格式：'+suffix+'；保留原件并补充可用 PDF')
    if sys.platform=='win32':
        helper=Path(__file__).with_name('office_to_pdf.ps1')
        cmd=['powershell.exe','-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass','-File',str(helper),'-Source',str(source.resolve()),'-Target',str(target.resolve())]
        result=subprocess.run(cmd,capture_output=True,text=True,timeout=180)
        if result.returncode:raise ValueError('Office 转换失败：'+result.stderr[-1500:])
        return 'Microsoft Office native PDF export'
    office=shutil.which('soffice') or shutil.which('libreoffice')
    if not office:raise ValueError('缺少本地 Office/LibreOffice PDF 转换工具')
    profile=target.parent/'lo-profile'
    result=subprocess.run([office,'-env:UserInstallation='+profile.resolve().as_uri(),'--headless','--convert-to','pdf','--outdir',str(target.parent),str(source)],capture_output=True,text=True,timeout=180)
    produced=target.parent/(source.stem+'.pdf')
    if result.returncode or not produced.is_file():raise ValueError('LibreOffice 转换失败：'+result.stderr)
    if produced!=target:produced.rename(target)
    return 'LibreOffice'

def prepare(main, supplements, output, metadata, *, apply=False, converter=convert_pdf):
    sources=[main,*supplements];output=output.resolve()
    for source in sources:
        if not source.is_file():raise ValueError('源文件不存在：'+str(source))
    if len({p.resolve() for p in sources})!=len(sources):raise ValueError('主文和附录重复')
    plans=[]
    for i,source in enumerate(sources):
        is_markdown_main=i==0 and source.suffix.lower()=='.md'
        name=build_name(metadata['journal'],str(metadata['year']),metadata['author'],metadata['keywords'],metadata['title'],'.md' if is_markdown_main else '.pdf',i>0)
        if i>0 and len(supplements)>1:name=name[:-4]+f'-{i:02d}.pdf'
        target=output/name
        if target.resolve() in {p.resolve() for p in sources}:raise ValueError('输出不能覆盖原件')
        if target.exists():raise ValueError('命名目标已存在，先核对来源：'+name)
        plans.append({'original_path':str(source.resolve()),'original_sha256':digest(source),'path':name,'role':'main' if i==0 else 'supplement','converted':not is_markdown_main and source.suffix.lower()!='.pdf'})
    if not apply:return {'mode':'preview','files':plans}
    output.mkdir(parents=True,exist_ok=True)
    hidden=output/'.paper-workflow';hidden.mkdir(exist_ok=True)
    originals=hidden/'originals';originals.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=hidden,prefix='convert-') as temporary:
        tmp=Path(temporary);completed=[]
        for i,(source,row) in enumerate(zip(sources,plans)):
            copied=tmp/(f'input-{i}'+source.suffix.lower());shutil.copy2(source,copied)
            original=originals/(f'{i:02d}-'+source.name)
            if original.exists() and digest(original)!=row['original_sha256']:raise ValueError('原件备份冲突')
            if not original.exists():shutil.copy2(copied,original)
            pdf=tmp/(f'converted-{i}'+('.md' if i==0 and source.suffix.lower()=='.md' else '.pdf'))
            if pdf.suffix=='.md':
                shutil.copy2(copied,pdf);tool='copy';pages=None
            else:
                tool=converter(copied,pdf);pages=validate_pdf(pdf)
            row.update({'sha256':digest(pdf),'pages':pages,'conversion_tool':tool,'original_copy':str(original.relative_to(output)),'conversion_review':'pending' if row['converted'] else 'not_required'})
            completed.append((pdf,row))
        # All conversions must succeed before either named analysis file appears.
        for pdf,row in completed:shutil.copy2(pdf,output/row['path'])
    result={'mode':'completed','metadata':metadata,'files':plans}
    (hidden/'input-preparation.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    return result

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('main',type=Path);p.add_argument('--si',type=Path,action='append',default=[]);p.add_argument('--output',type=Path,required=True)
    for field in ['journal','year','author','keywords','title']:p.add_argument('--'+field,required=True)
    p.add_argument('--apply',action='store_true');a=p.parse_args()
    try:
        result=prepare(a.main,a.si,a.output,{k:getattr(a,k) for k in ['journal','year','author','keywords','title']},apply=a.apply)
        print(json.dumps(result,ensure_ascii=False,indent=2));return 0
    except (OSError,ValueError,subprocess.SubprocessError) as exc:print(str(exc),file=sys.stderr);return 1
if __name__=='__main__':raise SystemExit(main())
