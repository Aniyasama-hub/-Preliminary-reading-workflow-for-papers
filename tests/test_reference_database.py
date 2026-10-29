from __future__ import annotations

import hashlib
import json
import shutil
import sys
import unittest
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent
sys.path.insert(0, str(SKILL / 'scripts'))
from reference_database import ingest, search, catalog_rows
from validate_archive import validate, REQUIRED
from workflow_config import load_config
from test_workflow import make_archive, write_json


class ReferenceDatabaseTests(unittest.TestCase):
    def setUp(self):
        self.base = HERE / 'test-runs' / uuid.uuid4().hex
        self.base.mkdir(parents=True)
        self.archive = self.base / 'archive'
        make_archive(self.archive)
        write_json(self.archive / '.paper-workflow/status.json', {'state': 'completed', 'checks': {'model_audit': 'pass'}, 'open_items': []})
        self.database = self.base / 'database'
        self.config = {'vault_root': str(self.base)}

    def tearDown(self):
        assert self.base.resolve().is_relative_to((HERE / 'test-runs').resolve())
        shutil.rmtree(self.base)

    def test_empty_search_does_not_write(self):
        self.assertEqual(search(self.database, 'infection')['results'], [])
        self.assertFalse(self.database.exists())

    def test_preview_does_not_write(self):
        result = ingest(self.archive, self.database, self.config)
        self.assertEqual(result['mode'], 'dry-run')
        self.assertFalse(self.database.exists())

    def test_full_markdown_and_evidence_copies(self):
        result = ingest(self.archive, self.database, self.config, True)
        record = result['record']
        self.assertEqual(len(record['files']), 5)
        for name, relative in record['files'].items():
            self.assertEqual((self.database / relative).read_bytes(), (self.archive / name).read_bytes())
        destination = self.database / record['directory']
        self.assertTrue((destination / '.paper-workflow/evidence.json').is_file())
        self.assertEqual(len(catalog_rows(self.database)), 1)

    def test_repeated_capture_is_idempotent(self):
        ingest(self.archive, self.database, self.config, True)
        before = (self.database / 'catalog.jsonl').read_bytes()
        result = ingest(self.archive, self.database, self.config, True)
        self.assertEqual(result['mode'], 'unchanged')
        self.assertEqual(before, (self.database / 'catalog.jsonl').read_bytes())

    def test_revisions_preserve_old_text_and_search_latest(self):
        first = ingest(self.archive, self.database, self.config, True)['record']
        path = self.archive / REQUIRED[-1]
        original = path.read_text(encoding='utf-8')
        path.write_text(original + '\n\nA separate paragraph discusses the scope. [E001]\n', encoding='utf-8')
        second = ingest(self.archive, self.database, self.config, True)['record']
        self.assertEqual(first['paper_id'], second['paper_id'])
        self.assertNotEqual(first['revision_id'], second['revision_id'])
        self.assertEqual((self.database / first['files'][REQUIRED[-1]]).read_text(encoding='utf-8'), original)
        found = search(self.database, 'infection')['results']
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]['revision_id'], second['revision_id'])
        self.assertEqual(second['style'][REQUIRED[-1]]['paragraph_count'], 2)

    def test_unfinished_archive_not_saved(self):
        write_json(self.archive / '.paper-workflow/status.json', {'state': 'needs_review', 'checks': {'model_audit': 'pass'}, 'open_items': ['unresolved']})
        with self.assertRaises(ValueError):
            ingest(self.archive, self.database, self.config, True)
        self.assertFalse(self.database.exists())

    def test_modified_snapshot_is_not_overwritten_or_used(self):
        record = ingest(self.archive, self.database, self.config, True)['record']
        saved = self.database / record['files'][REQUIRED[-1]]
        saved.write_text('human edit', encoding='utf-8')
        with self.assertRaises(ValueError):
            ingest(self.archive, self.database, self.config, True)
        self.assertEqual(saved.read_text(encoding='utf-8'), 'human edit')
        self.assertEqual(search(self.database, 'infection')['results'], [])

    def test_existing_write_lock_prevents_concurrent_changes(self):
        self.database.mkdir()
        (self.database / '.write.lock').write_text('busy', encoding='utf-8')
        with self.assertRaises(ValueError):
            ingest(self.archive, self.database, self.config, True)
        self.assertFalse((self.database / 'catalog.jsonl').exists())

    def test_author_email_is_rejected_only_in_profile(self):
        report = self.archive / REQUIRED[-1]
        with report.open('a', encoding='utf-8') as stream:
            stream.write('\n## 原文补充资料\n\nAn original contact is a@example.org.\n')
        self.assertEqual(validate(self.archive, self.config)['errors'], [])
        with report.open('a', encoding='utf-8') as stream:
            stream.write('\n## 通讯作者简介\n\nProfessor A works at University B. Email: a@example.org\n')
        result = validate(self.archive, self.config)
        self.assertTrue(any('通讯作者介绍' in error for error in result['errors']))

    def test_scholar_ids_hidden_but_auditable(self):
        report = self.archive / REQUIRED[-1]
        with report.open('a', encoding='utf-8') as stream:
            stream.write('\n## 通讯作者简介\n\nProfessor A graduated from University B.\n\nThe laboratory studies infection.\n')
        hidden = self.archive / '.paper-workflow/facts.json'
        facts = json.loads(hidden.read_text(encoding='utf-8'))
        facts['external'] = [{'name': 'Professor A', 'email': 'a@example.org', 'orcid': '0000-0001-0002-0003'}]
        write_json(hidden, facts)
        self.assertEqual(validate(self.archive, self.config)['errors'], [])

    def test_configuration_resolves_skill_relative_database(self):
        config = self.base / 'config.yaml'
        config.write_text('reference_root: references/database\nreference_examples: 2\n', encoding='utf-8')
        loaded = load_config(config)
        self.assertEqual(Path(loaded['reference_root']), (SKILL / 'references/database').resolve())
        self.assertEqual(loaded['reference_examples'], 2)


if __name__ == '__main__':
    unittest.main()
