from pathlib import Path
import base64
from datetime import datetime, timezone
import io
import json
import os
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
from mineru_api import Client, MinerUError, classify, jwt_expiry, normalize_token, read_credentials, main, dpapi
from scan_release import scan
from workflow_config import load_config

def token(exp):
    encode=lambda d:base64.urlsafe_b64encode(json.dumps(d).encode()).rstrip(b'=').decode()
    return encode({'alg':'HS256'})+'.'+encode({'exp':exp})+'.'+('z'*32)

def ready(request):
    return 200, {'code':0,'data':{'batch_id':'fixture','file_urls':['https://example.org/signed-secret']}}

class MinerUTests(unittest.TestCase):
    def test_every_start_checks_online_and_never_returns_signed_urls(self):
        calls=[]
        def send(request):calls.append(request);return ready(request)
        client=Client('synthetic-test-credential',send=send)
        for _ in range(2):
            result=client.check()
            self.assertEqual(result['state'],'ready')
            self.assertNotIn('example.org',json.dumps(result))
            self.assertNotIn(client.token,json.dumps(result))
        self.assertEqual(len(calls),2)
        self.assertTrue(all(r.full_url=='https://mineru.net/api/v4/file-urls/batch' for r in calls))
        self.assertEqual(json.loads(calls[0].data)['files'][0]['name'],'auth-check.pdf')
    def test_expired_jwt_blocks_request_without_network(self):
        calls=[]
        client=Client(token(1),send=lambda request:calls.append(request))
        with self.assertRaisesRegex(MinerUError,'expired'):client.check()
        self.assertEqual(calls,[])
    def test_expiry_is_checked_on_every_request(self):
        client=Client('synthetic-test-credential',send=ready)
        client.check()
        client.expires=1
        with self.assertRaisesRegex(MinerUError,'expired'):client.request('GET','/extract-results/batch/fixture')
    def test_http_200_gateway_error_is_not_success(self):
        for body,state in [({'msgCode':'A0211'},'expired'),({'code':0,'msgCode':'A0202'},'invalid'),({'code':True},'rejected'),({'code':0,'success':False},'rejected')]:
            with self.subTest(body=body),self.assertRaisesRegex(MinerUError,state):classify(200,body)
    def test_quota_and_network_are_not_marked_expired(self):
        for status,body,state in [(429,{},'limited'),(200,{'code':-60018},'limited'),(503,{},'unconfirmed'),(302,{},'rejected'),(200,{'code':-60012},'rejected')]:
            with self.subTest(status=status,body=body),self.assertRaisesRegex(MinerUError,state):classify(status,body)
    def test_http_success_requires_real_upload_data(self):
        client=Client('synthetic-test-credential',send=lambda r:(200,{'code':0}))
        with self.assertRaisesRegex(MinerUError,'unconfirmed'):client.check()
    def test_transport_exception_cannot_leak_secret(self):
        secret='synthetic-test-credential'
        def fail(request):raise RuntimeError(secret+' Authorization')
        with self.assertRaises(MinerUError) as context:Client(secret,send=fail).check()
        self.assertNotIn(secret,str(context.exception))
    def test_bearer_prefix_normalizes_and_newlines_are_rejected(self):
        self.assertEqual(normalize_token(' Bearer synthetic '),'synthetic')
        with self.assertRaises(MinerUError):normalize_token('synthetic\r\nHeader: injected')
    def test_unknown_expiry_is_not_assumed_90_days(self):
        self.assertIsNone(jwt_expiry('opaque-token'))
        self.assertNotIn('expires_at',Client('opaque-token',send=ready).check())
    def test_no_arbitrary_token_destination(self):
        for path in ['https://example.org/collect','//example.org/collect','/extract/task/../../collect']:
            with self.subTest(path=path),self.assertRaises(MinerUError):Client('synthetic',send=ready).request('GET',path)
    def test_missing_credentials_only_print_actionable_state(self):
        with tempfile.TemporaryDirectory() as folder,patch.dict(os.environ,{},clear=True),patch('mineru_api.credential_path',return_value=Path(folder)/'missing'),patch.object(sys,'argv',['mineru_api.py','check']),patch('sys.stdout',new_callable=io.StringIO) as output:
            self.assertEqual(main(),1)
            self.assertEqual(json.loads(output.getvalue())['state'],'missing')
    @unittest.skipUnless(os.name=='nt','Windows DPAPI')
    def test_windows_encryption_round_trip(self):
        plaintext=b'synthetic credential storage fixture'
        encrypted=dpapi(plaintext)
        self.assertNotIn(plaintext,encrypted)
        self.assertEqual(dpapi(encrypted,decrypt=True),plaintext)
    def test_secret_configuration_is_rejected_without_echo(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'config.yaml';secret='synthetic-private-value'
            path.write_text('mineru:\n  api_key: '+secret,encoding='utf-8')
            with self.assertRaises(ValueError) as context:load_config(path)
            self.assertNotIn(secret,str(context.exception))
    def test_release_scan_catches_nested_token_without_echo(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);secret=token(1900000000)
            with zipfile.ZipFile(root/'release.zip','w') as z:z.writestr('skill/private.md',secret)
            result=scan(root)
            self.assertTrue(result)
            self.assertNotIn(secret,json.dumps(result))
            self.assertTrue(any('private.md' in row['path'] for row in result))

if __name__=='__main__':unittest.main()
