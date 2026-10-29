"""Read paper-workflow configuration."""
from __future__ import annotations
import argparse
import copy
import json
from pathlib import Path
import yaml

DEFAULTS = {'overview_file': '文献精读总览.md', 'language': 'zh-CN', 'presentation_minutes': 20,
            'reference_root': 'references/database', 'reference_examples': 3,
            'word_export': {'enabled': False, 'presenter': '', 'timezone': 'Asia/Shanghai'},
            'pdf_adapter': 'mineru', 'max_repair_rounds': 2,
            'knowledge': {'raw_mode': 'copy', 'chunk_chars': 1600, 'chunk_overlap_chars': 160},
            'tags': {'root': '文献精读', 'domain_vocabulary': []}}

def load_config(path: Path | None = None, archive: Path | None = None) -> dict:
    candidates = []
    if path is not None:
        if not path.is_file():
            raise ValueError(f'配置不存在：{path}')
        candidates = [path]
    else:
        if archive is not None:
            here = archive.resolve()
            candidates.append(here / '.paper-workflow/config.yaml')
            candidates.extend(p / 'vault-config.yaml' for p in (here, *here.parents))
        candidates.append(Path(__file__).resolve().parents[1] / 'vault-config.yaml')
    selected = next((p for p in candidates if p.is_file()), None)
    result = copy.deepcopy(DEFAULTS)
    if selected:
        data = yaml.safe_load(selected.read_text(encoding='utf-8-sig'))
        if not isinstance(data, dict):
            raise ValueError('配置必须是 YAML 对象')
        for key, value in data.items():
            if key in ('knowledge', 'tags', 'word_export'):
                if not isinstance(value, dict):
                    raise ValueError(f'{key} 必须是对象')
                result[key].update(value)
            else:
                result[key] = value
        for key in ('vault_root', 'knowledge_root'):
            if result.get(key):
                value = Path(str(result[key])).expanduser()
                result[key] = str((selected.parent / value).resolve() if not value.is_absolute() else value.resolve())
    reference = result['reference_root']
    if not isinstance(reference, str) or not reference.strip():
        raise ValueError('reference_root 必须为非空路径')
    reference = Path(reference).expanduser()
    result['reference_root'] = str((Path(__file__).resolve().parents[1] / reference).resolve() if not reference.is_absolute() else reference.resolve())
    if type(result['reference_examples']) is not int or not 1 <= result['reference_examples'] <= 8:
        raise ValueError('reference_examples 必须为 1–8 的整数')
    if type(result['presentation_minutes']) is not int or result['presentation_minutes'] < 1:
        raise ValueError('presentation_minutes 必须是正整数')
    if type(result['max_repair_rounds']) is not int or not 1 <= result['max_repair_rounds'] <= 2:
        raise ValueError('max_repair_rounds 必须为 1 或 2')
    k = result['knowledge']
    word = result['word_export']
    if type(word['enabled']) is not bool or any(not isinstance(word[k], str) for k in ('presenter', 'timezone')):
        raise ValueError('word_export 需要布尔 enabled 及文本 presenter、timezone')
    if k['raw_mode'] not in ('copy', 'reference'):
        raise ValueError('knowledge.raw_mode 必须为 copy 或 reference')
    a, b = k['chunk_chars'], k['chunk_overlap_chars']
    if type(a) is not int or type(b) is not int or a < 200 or not 0 <= b < a:
        raise ValueError('knowledge 文本块参数无效')
    if not isinstance(result['overview_file'], str) or not result['overview_file'].strip():
        raise ValueError('overview_file 必须为非空字符串')
    result['_config_file'] = str(selected.resolve()) if selected else None
    return result

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path)
    parser.add_argument('--archive', type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(load_config(args.config, args.archive), ensure_ascii=False, indent=2))
    except (OSError, ValueError, yaml.YAMLError) as exc:
        parser.error(str(exc))
