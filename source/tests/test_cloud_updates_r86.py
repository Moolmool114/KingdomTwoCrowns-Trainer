import hashlib
import json
import ssl
import urllib.request
from unittest.mock import Mock

import pytest

import cloud_updates as cloud


RAW = 'https://raw.githubusercontent.com/Moolmool114/KingdomTwoCrowns-Trainer/main/version.json'
CDN = 'https://cdn.jsdelivr.net/gh/Moolmool114/KingdomTwoCrowns-Trainer@main/version.json'
DOWNLOAD = 'https://ghfast.top/https://github.com/Moolmool114/KingdomTwoCrowns-Trainer/releases/download/v3.0.0-R49/KingdomTrainer_v3.0.0_R49_Game2.4.3_20261018.zip'


class Response:
    def __init__(self, data=None, raw=None, url=RAW, status=200, headers=None):
        self.raw = raw if raw is not None else json.dumps(data or {'version': '3.0.0 R49', 'download_url': DOWNLOAD}).encode()
        self.url, self.status, self.headers = url, status, headers or {}
        self.read_sizes = []
        self.offset = 0

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def geturl(self):
        return self.url

    def read(self, size):
        self.read_sizes.append(size)
        chunk = self.raw[self.offset:self.offset + size]
        self.offset += len(chunk)
        return chunk


def mock_network(monkeypatch, *responses):
    opener = Mock(side_effect=responses)
    monkeypatch.setattr(cloud, '_open_url', opener)
    return opener


@pytest.mark.parametrize('url', [RAW, CDN, RAW.replace('https://', 'https://ghfast.top/https://'),
    'https://gcore.jsdelivr.net/gh/Moolmool114/KingdomTwoCrowns-Trainer@main/version.json',
    'https://testingcf.jsdelivr.net/gh/Moolmool114/KingdomTwoCrowns-Trainer@main/version.json',
    'https://gitee.com/kingdom_two_crowns/trainer/raw/main/version.json',
    'https://cdn.jsdelivr.net/gh/KingdomTwoCrowns-Trainer/releases@main/version.json',
    'https://raw.githubusercontent.com/KingdomTwoCrowns-Trainer/releases/main/version.json',
    RAW.replace('.com/', '.com:443/')])
def test_established_mirrors(url):
    assert cloud.safe_update_url(url)


@pytest.mark.parametrize('url', [None, '', 'file:///C:/Windows/system32/calc.exe', '//server/share',
    '\\\\server\\share', 'javascript:alert(1)', RAW.replace('https:', 'http:'),
    RAW.replace('.com/', '.com.evil/'), RAW.replace('.com/', '.com@evil/'),
    RAW.replace('https://', 'https://user:password@'), RAW + '?x=1', RAW + '#x',
    RAW.replace('.com/', '.com:444/'), RAW.replace('/main/', '/other/'),
    RAW.replace('version.json', '%76ersion.json'), RAW + '\\evil', RAW + '\n',
    RAW.replace('Moolmool114', 'attacker'), RAW.replace('version.json', '../version.json')])
def test_bad_update_urls(url):
    assert not cloud.safe_update_url(url)


@pytest.mark.parametrize('url', [DOWNLOAD, DOWNLOAD.replace('https://ghfast.top/', ''),
    'https://github.com/Moolmool114/KingdomTwoCrowns-Trainer/releases',
    'https://github.com/Moolmool114/KingdomTwoCrowns-Trainer/releases/latest',
    'https://github.com/Moolmool114/KingdomTwoCrowns-Trainer/releases/tag/v3.0.0-R49'])
def test_release_downloads(url):
    assert cloud.safe_download_url(url)


@pytest.mark.parametrize('url', ['file:///bad.exe', '\\\\server\\evil.exe', 'ms-settings:test',
    DOWNLOAD.replace('https://ghfast.top/', 'http://ghfast.top/'),
    DOWNLOAD.replace('github.com/', 'github.com.evil/'),
    DOWNLOAD.replace('github.com/', 'github.com@evil/'),
    DOWNLOAD.replace('ghfast.top/', 'example.user@example.test/'),
    DOWNLOAD.replace('ghfast.top/', 'ghfast.top:8443/'),
    DOWNLOAD.replace('/releases/download/', '/issues/download/'),
    DOWNLOAD.replace('Moolmool114', 'attacker'), DOWNLOAD + '?run=1', DOWNLOAD + '#x',
    DOWNLOAD.replace('v3.0.0-R49/', '../'), DOWNLOAD.replace('/download/', '/download/%2e%2e/'),
    DOWNLOAD.replace('/https://github.com/', '/https://evil/'),
    DOWNLOAD.replace('Game2.4.3_20261018.zip', 'file.zip/evil.exe')])
def test_bad_download_urls(url):
    assert not cloud.safe_download_url(url)


def test_tls_context_and_bounded_read(monkeypatch):
    response = Response()
    opener = mock_network(monkeypatch, response)
    context = ssl.create_default_context()
    factory = Mock(return_value=context)
    monkeypatch.setattr(cloud.ssl, 'create_default_context', factory)
    data, error = cloud.fetch_metadata([RAW], version='3.0.0 R86')
    assert error is None and data['_signature_verified'] is False
    assert data['download_url'] == DOWNLOAD
    assert opener.call_args.kwargs['context'] is context
    assert context.check_hostname is True and context.verify_mode == ssl.CERT_REQUIRED
    assert opener.call_args.kwargs['timeout'] <= 3.5
    assert response.read_sizes == [8192, 8192]
    assert '3.0.0-R86' in opener.call_args.args[0].headers['User-agent']


def test_insecure_context_never_used(monkeypatch):
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    monkeypatch.setattr(cloud.ssl, 'create_default_context', lambda: context)
    opener = mock_network(monkeypatch)
    assert cloud.fetch_metadata([RAW])[0] is None
    opener.assert_not_called()


def test_certificate_error_falls_back(monkeypatch):
    opener = mock_network(monkeypatch, ssl.SSLCertVerificationError('bad cert'), Response(url=CDN))
    data, error = cloud.fetch_metadata([RAW, CDN])
    assert data and error is None and opener.call_count == 2


@pytest.mark.parametrize('response', [Response(raw=b' ' * 65537),
    Response(headers={'Content-Length': '65537'}), Response(headers={'Content-Length': '-1'}),
    Response(raw=b'[]'), Response(raw=b'{"version":"x","version":"y"}'),
    Response(raw=b'{"version":"x","alert_enabled":1}'),
    Response(raw=b'{"version":"x","x":NaN}'), Response(raw=b'{"version":"x","x":1e999}'),
    Response(raw=b'not json'), Response(raw=b'\xff'), Response(data={'version': 123}),
    Response(data={'version': 'v', 'download_url': 'file:///evil.exe'}),
    Response(data={'version': 'v', 'message': 'x' * 16385}), Response(status=404),
    Response(data={'version': 'v', 'message': '\ud800'}),
    Response(data={'version': 'v', 'extra': [[[[[[[[[[]]]]]]]]]]}),
    Response(data={'version': 'v', 'extra': [0] * 65})])
def test_reject_invalid_response(monkeypatch, response):
    mock_network(monkeypatch, response)
    data, error = cloud.fetch_metadata([RAW])
    assert data is None and error


@pytest.mark.parametrize('url', [CDN, RAW.replace('raw.githubusercontent.com', 'evil.example'),
    RAW.replace('version.json', 'malware.exe'), 'file:///tmp/version.json'])
def test_final_url_must_be_same_trusted_origin(monkeypatch, url):
    mock_network(monkeypatch, Response(url=url))
    data, error = cloud.fetch_metadata([RAW])
    assert data is None and 'redirect' in error


def test_local_trust_flags_cannot_be_forged(monkeypatch):
    mock_network(monkeypatch, Response(data={'version': 'v', '_signature_verified': True,
        '_signed': True, 'alert_enabled': True}))
    data, error = cloud.fetch_metadata([RAW])
    assert error is None and data['_signature_verified'] is False and '_signed' not in data


def test_signature_canonicalization(monkeypatch):
    payload = {'version': '3.0.0', 'message': '中文', 'alert_enabled': True}
    canonical = json.dumps(payload, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()
    signature = {'algorithm': 'ECDSA-P256-SHA256', 'value': ('0' * 63 + '1') + ('0' * 63 + '2')}
    mock_network(monkeypatch, Response(data={**payload, 'signature': signature}))
    verify = Mock(return_value=True)
    data, error = cloud.fetch_metadata([RAW], verify=verify)
    assert error is None and data['_signature_verified'] is True
    verify.assert_called_once_with(hashlib.sha256(canonical).digest(), 1, 2)


@pytest.mark.parametrize('signature, verifier', [
    ({'algorithm': 'ECDSA-P256-SHA256', 'value': '1' * 128}, None),
    ({'algorithm': 'ECDSA-P256-SHA256', 'value': '1' * 128}, lambda *_: False),
    ({'algorithm': 'ECDSA-P256-SHA256', 'value': '1' * 128}, lambda *_: 1),
    ({'algorithm': 'wrong', 'value': '1' * 128}, lambda *_: True),
    ({'algorithm': 'ECDSA-P256-SHA256', 'value': 'nope'}, lambda *_: True),
    ('1' * 128, lambda *_: True)])
def test_invalid_signature_rejects_response(monkeypatch, signature, verifier):
    mock_network(monkeypatch, Response(data={'version': 'v', 'signature': signature}))
    data, error = cloud.fetch_metadata([RAW], verify=verifier)
    assert data is None and 'signature' in error


def test_attempt_and_time_limits(monkeypatch):
    opener = mock_network(monkeypatch, *[OSError('offline')] * 8)
    assert cloud.fetch_metadata([RAW] * 99)[0] is None
    assert opener.call_count == 8
    monotonic = Mock(side_effect=[0, 0, 16])
    monkeypatch.setattr(cloud.time, 'monotonic', monotonic)
    opener = mock_network(monkeypatch, OSError('offline'))
    data, error = cloud.fetch_metadata([RAW, CDN])
    assert data is None and 'budget' in error and opener.call_count == 1


def test_rejected_urls_are_not_opened(monkeypatch):
    opener = mock_network(monkeypatch, Response())
    assert cloud.fetch_metadata(['file:///evil', RAW])[0]
    assert opener.call_count == 1


@pytest.mark.parametrize('url', [CDN, 'http://raw.githubusercontent.com/Moolmool114/KingdomTwoCrowns-Trainer/main/version.json',
    RAW.replace('raw.githubusercontent.com', 'evil.example'), 'file:///tmp/version.json',
    RAW.replace('/main/', '/evil/'), RAW.replace('https://', 'https://user@')])
def test_redirect_handler_blocks_before_request(url):
    handler = cloud.StrictRedirectHandler(RAW)
    with pytest.raises(ValueError, match='redirect'):
        handler.redirect_request(urllib.request.Request(RAW), None, 302, 'Found', {}, url)


def test_redirect_handler_allows_trusted_same_origin():
    handler = cloud.StrictRedirectHandler(RAW)
    redirected = handler.redirect_request(urllib.request.Request(RAW), None, 302, 'Found', {}, RAW)
    assert redirected.full_url == RAW


def test_private_opener_does_not_install_global_handler(monkeypatch):
    context = ssl.create_default_context()
    opener = Mock()
    build = Mock(return_value=opener)
    monkeypatch.setattr(cloud.urllib.request, 'build_opener', build)
    install = Mock()
    monkeypatch.setattr(cloud.urllib.request, 'install_opener', install)
    request = urllib.request.Request(RAW)
    assert cloud._open_url(request, timeout=2, context=context) is opener.open.return_value
    handlers = build.call_args.args
    assert isinstance(handlers[0], urllib.request.HTTPSHandler)
    assert handlers[0]._context is context
    assert isinstance(handlers[1], cloud.StrictRedirectHandler)
    opener.open.assert_called_once_with(request, timeout=2)
    install.assert_not_called()


def test_chunk_deadline_stops_slow_response(monkeypatch):
    response = Response(raw=b'{"version":"' + b'x' * 20000 + b'"}')
    mock_network(monkeypatch, response)
    monkeypatch.setattr(cloud.time, 'monotonic', Mock(side_effect=[0, 0, 0, 1, 16]))
    data, error = cloud.fetch_metadata([RAW])
    assert data is None and 'budget' in error
    assert response.read_sizes == [8192]


def test_signature_includes_remote_internal_fields_before_stripping(monkeypatch):
    payload = {'version': 'v', '_signature_verified': True, '_signed': 'forged'}
    expected = hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()).digest()
    signature = {'algorithm': 'ECDSA-P256-SHA256', 'value': '1' * 128}
    mock_network(monkeypatch, Response(data={**payload, 'signature': signature}))
    verifier = Mock(return_value=True)
    data, error = cloud.fetch_metadata([RAW], verify=verifier)
    assert error is None and data['_signature_verified'] is True and '_signed' not in data
    assert verifier.call_args.args[0] == expected
