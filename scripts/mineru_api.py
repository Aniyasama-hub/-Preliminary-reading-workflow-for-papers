"""MinerU authentication preflight and guarded API requests; never print credentials."""
from __future__ import annotations
import argparse
import base64
import ctypes
from ctypes import wintypes
from datetime import datetime, timezone
import getpass
import json
import math
import os
from pathlib import Path
import re
import sys
import urllib.error
import urllib.request

BASE = 'https://mineru.net/api/v4'
TOKEN_PAGE = 'https://mineru.net/apiManage/token'

class MinerUError(Exception):
    def __init__(self, state: str):
        self.state = state
        super().__init__(state)

MESSAGES = {
    'missing': '未配置密钥；请登录 MinerU 官网创建短期 Token，再在本机运行 configure。',
    'invalid': '密钥无效或已撤销；请在 MinerU 官网重新生成并配置。',
    'expired': '密钥已过期；请在 MinerU 官网重新生成并配置。',
    'unconfirmed': '网络或服务异常，尚未确认密钥可用；停止远程解析，稍后重试。',
    'limited': '接口限流或额度不足；停止远程解析，按官网额度与限流提示重试。',
    'rejected': '请求被拒绝；鉴权状态未确认，按官网文档检查请求和账户权限。',
    'storage': '本机凭据无法安全读取或保存；重新配置本机凭据或使用环境变量。',
    'expiry': '有效期格式错误；使用官网到期时间的 ISO 8601 格式并附时区。',
}

def credential_path() -> Path:
    base = Path(os.environ.get('LOCALAPPDATA') or Path.home() / '.local/share') if os.name == 'nt' else Path.home() / '.config'
    return base / 'paper-workflow' / ('mineru.dpapi' if os.name == 'nt' else 'mineru.json')

def dpapi(data: bytes, decrypt: bool = False) -> bytes:
    class Blob(ctypes.Structure):
        _fields_ = [('length', wintypes.DWORD), ('data', ctypes.POINTER(ctypes.c_byte))]
    buffer = ctypes.create_string_buffer(data)
    incoming = Blob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_byte)))
    outgoing = Blob()
    crypt32 = ctypes.WinDLL('crypt32', use_last_error=True)
    kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
    function = crypt32.CryptUnprotectData if decrypt else crypt32.CryptProtectData
    function.argtypes = [ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.c_void_p,
                         ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(Blob)]
    function.restype = wintypes.BOOL
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p
    if not function(ctypes.byref(incoming), None, None, None, None, 1, ctypes.byref(outgoing)):
        raise MinerUError('storage')
    try:
        return ctypes.string_at(outgoing.data, outgoing.length)
    finally:
        kernel32.LocalFree(outgoing.data)

def parse_expiry(value: str | None) -> float | None:
    if not value:
        return None
    try:
        date = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if date.tzinfo is None:
            raise ValueError()
        return date.timestamp()
    except (ValueError, TypeError, OverflowError):
        raise MinerUError('expiry') from None

def jwt_expiry(token: str) -> float | None:
    # Unverified payload is only an expiry hint; online authentication is required.
    try:
        part = token.split('.')[1]
        payload = json.loads(base64.urlsafe_b64decode(part + '=' * (-len(part) % 4)))
        value = payload.get('exp')
        return float(value) if type(value) in (int, float) and math.isfinite(value) else None
    except (ValueError, TypeError, IndexError, AttributeError):
        return None

def normalize_token(value: str) -> str:
    if not isinstance(value, str):
        raise MinerUError('invalid')
    token = re.sub(r'^Bearer\s+', '', value.strip(), flags=re.I)
    if not token or re.search(r'\s|[\x00-\x1f\x7f]', token) or not token.isascii():
        raise MinerUError('invalid')
    return token

def read_credentials() -> tuple[str, float | None]:
    token = os.environ.get('MINERU_API_KEY')
    expires = os.environ.get('MINERU_TOKEN_EXPIRES_AT')
    if not token:
        path = credential_path()
        if not path.is_file():
            raise MinerUError('missing')
        try:
            if os.name != 'nt' and path.stat().st_mode & 0o077:
                raise MinerUError('storage')
            raw = path.read_bytes()
            data = json.loads(dpapi(raw, decrypt=True) if os.name == 'nt' else raw)
            token, expires = data['token'], data.get('expires_at')
        except (OSError, ValueError, KeyError, TypeError):
            raise MinerUError('storage') from None
    token = normalize_token(token)
    dates = [v for v in (parse_expiry(expires), jwt_expiry(token)) if v is not None]
    return token, min(dates) if dates else None

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

def transport(request: urllib.request.Request) -> tuple[int, dict]:
    try:
        with urllib.request.build_opener(NoRedirect()).open(request, timeout=20) as response:
            return response.status, json.loads(response.read(1024 * 1024))
    except urllib.error.HTTPError as exc:
        try:
            return exc.code, json.loads(exc.read(1024 * 1024))
        except (ValueError, OSError):
            return exc.code, {}
    except (OSError, ValueError, urllib.error.URLError):
        raise MinerUError('unconfirmed') from None

def classify(status: int, body: dict) -> None:
    if not isinstance(body, dict):
        raise MinerUError('unconfirmed')
    codes = {str(body.get('code')), str(body.get('msgCode'))}
    if 'A0211' in codes:
        raise MinerUError('expired')
    if 'A0202' in codes or status == 401:
        raise MinerUError('invalid')
    if status == 429 or codes & {'-60018', '-60019'}:
        raise MinerUError('limited')
    if status >= 500:
        raise MinerUError('unconfirmed')
    if status != 200 or body.get('success') is False or type(body.get('code')) is not int or body.get('code') != 0:
        raise MinerUError('rejected')

class Client:
    def __init__(self, token: str, expires: float | None = None, send=transport):
        self.token = normalize_token(token)
        dates = [v for v in (expires, jwt_expiry(self.token)) if v is not None]
        self.expires = min(dates) if dates else None
        self.send = send

    def request(self, method: str, path: str, payload: dict | None = None) -> dict:
        if self.expires is not None and datetime.now(timezone.utc).timestamp() >= self.expires:
            raise MinerUError('expired')
        if method not in ('GET', 'POST') or not re.fullmatch(r'/(?:file-urls/batch|extract/task(?:/batch|/[A-Za-z0-9_-]+)?|extract-results/batch/[A-Za-z0-9_-]+)', path):
            raise MinerUError('rejected')
        request = urllib.request.Request(BASE + path, method=method,
            data=json.dumps(payload).encode('utf-8') if payload is not None else None,
            headers={'Authorization': 'Bearer ' + self.token, 'Content-Type': 'application/json'})
        try:
            status, body = self.send(request)
        except MinerUError:
            raise
        except Exception:
            # Never expose transport exceptions, request headers or response bodies.
            raise MinerUError('unconfirmed') from None
        classify(status, body)
        return body

    def check(self) -> dict:
        # Reserve a URL only: no document upload, parse submission or polling.
        body = self.request('POST', '/file-urls/batch',
            {'files': [{'name': 'auth-check.pdf', 'data_id': 'paper-workflow-auth-check'}], 'model_version': 'vlm'})
        data = body.get('data')
        if (not isinstance(data, dict) or not isinstance(data.get('batch_id'), str)
            or not data['batch_id'].strip() or not isinstance(data.get('file_urls'), list)
            or not data['file_urls'] or any(not isinstance(url, str) or not url.startswith('https://') for url in data['file_urls'])):
            raise MinerUError('unconfirmed')
        result = {'state': 'ready', 'message': 'MinerU 鉴权与上传入口检查通过；实际解析以任务响应为准。'}
        if self.expires is not None:
            result['expires_at'] = datetime.fromtimestamp(self.expires, timezone.utc).isoformat()
        else:
            result['expiry'] = '官网接口未返回到期日；已在线核验，不推定剩余有效期。'
        return result

def configure() -> None:
    if not sys.stdin.isatty():
        raise MinerUError('storage')
    token = normalize_token(getpass.getpass('MinerU Token（隐藏输入，不含 Bearer）：'))
    expires = input('官网到期时间（ISO 8601 含时区；未显示则留空）：').strip() or None
    client = Client(token, parse_expiry(expires))
    result = client.check()
    path = credential_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps({'token': token, 'expires_at': expires}).encode('utf-8')
    if os.name == 'nt':
        path.write_bytes(dpapi(raw))
    else:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, 'wb') as stream:
            os.fchmod(stream.fileno(), 0o600)
            stream.write(raw)
    print(json.dumps(result, ensure_ascii=False))

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['configure', 'check'])
    args = parser.parse_args()
    try:
        if args.action == 'configure':
            configure()
        else:
            token, expires = read_credentials()
            print(json.dumps(Client(token, expires).check(), ensure_ascii=False))
        return 0
    except MinerUError as exc:
        print(json.dumps({'state': exc.state, 'message': MESSAGES[exc.state], 'token_page': TOKEN_PAGE}, ensure_ascii=False))
        return 1
    except (OSError, ValueError, TypeError, KeyboardInterrupt, EOFError):
        print(json.dumps({'state': 'storage', 'message': MESSAGES['storage']}, ensure_ascii=False))
        return 1

if __name__ == '__main__':
    raise SystemExit(main())
