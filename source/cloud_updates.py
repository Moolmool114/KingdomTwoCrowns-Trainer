"""Bounded, authenticated-transport update metadata; never launches a URL."""
import hashlib
import json
import math
import re
import ssl
import time
import urllib.parse
import urllib.request


REPOSITORY = 'Moolmool114/KingdomTwoCrowns-Trainer'
_RAW_PATH = '/' + REPOSITORY + '/main/version.json'
_LEGACY_RAW = '/KingdomTwoCrowns-Trainer/releases/main/version.json'
FORK_REPOSITORY = 'ofeng486/KingdomTwoCrowns-Trainer'
FORK_UPDATE_REF = 'adapt/new-game-version'
_FORK_RAW_PATH = '/' + FORK_REPOSITORY + '/' + FORK_UPDATE_REF + '/version.json'
MAX_RESPONSE_BYTES = 64 * 1024
MAX_ATTEMPTS = 8
TOTAL_TIMEOUT = 15.0


def _parts(url):
    if (not isinstance(url, str) or not url or len(url) > 2048
            or any(ord(c) < 33 or ord(c) == 127 for c in url)
            or '\\' in url or '%' in url):
        return None
    try:
        parts = urllib.parse.urlsplit(url)
        if (parts.scheme != 'https' or not parts.hostname or parts.username is not None
                or parts.password is not None or parts.port not in (None, 443)
                or parts.query or parts.fragment
                or parts.netloc not in (parts.hostname, parts.hostname + ':443')):
            return None
        return parts
    except (ValueError, TypeError):
        return None


def safe_update_url(url):
    """Allow the original mirrors plus this fork's update branch and mirrors."""
    p = _parts(url)
    if p is None:
        return False
    paths = {
        'raw.githubusercontent.com': {_RAW_PATH, _LEGACY_RAW, _FORK_RAW_PATH},
        'ghfast.top': {'/https://raw.githubusercontent.com' + _RAW_PATH,
                       '/https://raw.githubusercontent.com' + _FORK_RAW_PATH},
        'gitee.com': {'/kingdom_two_crowns/trainer/raw/main/version.json'},
    }
    cdn_paths = {'/gh/' + REPOSITORY + '@main/version.json',
                 '/gh/' + FORK_REPOSITORY + '@' + FORK_UPDATE_REF + '/version.json'}
    for host in ('cdn.jsdelivr.net', 'gcore.jsdelivr.net', 'testingcf.jsdelivr.net'):
        paths[host] = cdn_paths
    paths['cdn.jsdelivr.net'] = cdn_paths | {'/gh/KingdomTwoCrowns-Trainer/releases@main/version.json'}
    return p.path in paths.get(p.hostname, set())


def safe_download_url(url):
    """Allow this fork's and the original project's GitHub release pages/assets."""
    p = _parts(url)
    if p is None:
        return False
    path = p.path
    if p.hostname == 'ghfast.top':
        prefix = '/https://github.com'
        if not path.startswith(prefix + '/'):
            return False
        path = path[len(prefix):]
    elif p.hostname != 'github.com':
        return False
    for repository in (REPOSITORY, FORK_REPOSITORY):
        base = '/' + repository + '/releases'
        if path in (base, base + '/', base + '/latest'):
            return True
        if not path.startswith(base + '/'):
            continue
        tail = path[len(base) + 1:].split('/')
        if any(not segment or segment in ('.', '..') or not re.fullmatch(r'[A-Za-z0-9_.+~@=-]+', segment)
               for segment in tail):
            return False
        return (len(tail) == 2 and tail[0] == 'tag') or (len(tail) == 3 and tail[0] == 'download')
    return False


class StrictRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Validate every hop before urllib can send its next request."""

    def __init__(self, initial_url):
        super().__init__()
        self.origin_host = urllib.parse.urlsplit(initial_url).hostname

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if (not safe_update_url(newurl)
                or urllib.parse.urlsplit(newurl).hostname != self.origin_host):
            raise ValueError('untrusted update redirect')
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _open_url(request, *, timeout, context):
    """Use a private opener; never alter process-wide urllib handlers."""
    opener = urllib.request.build_opener(
        urllib.request.HTTPSHandler(context=context), StrictRedirectHandler(request.full_url))
    return opener.open(request, timeout=timeout)


def _read_response(response, deadline):
    chunks = []
    length = 0
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise ValueError('update time budget exceeded')
        # Tighten the next socket operation where urllib exposes its socket.
        # DNS resolution and a single blocking OS operation are not wall-clock
        # interruptible here; no background thread or global socket settings.
        sock = getattr(getattr(getattr(response, 'fp', None), 'raw', None), '_sock', None)
        if sock is not None:
            sock.settimeout(min(remaining, getattr(response, '_update_timeout', remaining)))
        read = getattr(response, 'read1', None) or response.read
        chunk = read(min(8192, MAX_RESPONSE_BYTES + 1 - length))
        if time.monotonic() >= deadline:
            raise ValueError('update time budget exceeded')
        if not chunk:
            return b''.join(chunks)
        length += len(chunk)
        if length > MAX_RESPONSE_BYTES:
            raise ValueError('update response exceeds size limit')
        chunks.append(chunk)


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('duplicate JSON key')
        result[key] = value
    return result


def _validate_tree(value, depth=0):
    if depth > 8:
        raise ValueError('metadata nesting exceeds limit')
    if isinstance(value, dict):
        if len(value) > 64:
            raise ValueError('metadata object exceeds limit')
        for key, child in value.items():
            if len(key) > 128:
                raise ValueError('metadata key exceeds limit')
            _validate_tree(child, depth + 1)
    elif isinstance(value, list):
        if len(value) > 64:
            raise ValueError('metadata array exceeds limit')
        for child in value:
            _validate_tree(child, depth + 1)
    elif isinstance(value, str):
        if len(value) > 16384:
            raise ValueError('metadata string exceeds limit')
        # Unpaired JSON surrogates cannot be encoded as canonical UTF-8.
        value.encode('utf-8')
    elif isinstance(value, (int, float)) and not isinstance(value, bool):
        if not math.isfinite(value) or abs(value) > 10 ** 20:
            raise ValueError('metadata number exceeds limit')


def _parse(raw, verify):
    data = json.loads(raw.decode('utf-8'), object_pairs_hook=_unique_object,
                      parse_constant=lambda value: (_ for _ in ()).throw(ValueError('nonfinite JSON number')))
    if not isinstance(data, dict):
        raise ValueError('metadata must be an object')
    _validate_tree(data)
    if not isinstance(data.get('version'), str) or not 0 < len(data['version']) <= 128:
        raise ValueError('invalid metadata version')
    for field, limit in (('download_url', 2048), ('title', 512), ('message', 16384), ('changelog', 16384)):
        if field in data and (not isinstance(data[field], str) or len(data[field]) > limit):
            raise ValueError('invalid metadata ' + field)
    if 'alert_enabled' in data and type(data['alert_enabled']) is not bool:
        raise ValueError('invalid metadata alert_enabled')
    if data.get('download_url') and not safe_download_url(data['download_url']):
        raise ValueError('untrusted metadata download_url')
    signature_verified = False
    if 'signature' in data:
        sig = data['signature']
        if (not isinstance(sig, dict) or set(sig) != {'algorithm', 'value'}
                or sig['algorithm'] != 'ECDSA-P256-SHA256'
                or not isinstance(sig['value'], str)
                or not re.fullmatch('[0-9a-fA-F]{128}', sig['value']) or verify is None):
            raise ValueError('invalid metadata signature')
        # Sign the original payload, including any remote _* fields. Strip those
        # fields only after verification so the canonical format is unambiguous.
        material = {key: value for key, value in data.items() if key != 'signature'}
        digest = hashlib.sha256(json.dumps(material, sort_keys=True, separators=(',', ':'),
                                           ensure_ascii=False).encode('utf-8')).digest()
        signature_verified = verify(digest, int(sig['value'][:64], 16), int(sig['value'][64:], 16)) is True
        if not signature_verified:
            raise ValueError('metadata signature verification failed')
    data = {key: value for key, value in data.items() if not key.startswith('_')}
    data['_signature_verified'] = signature_verified
    return data


def fetch_metadata(urls, timeout=3.5, version='unknown', logger=None, verify=None):
    """Return (metadata, error); unsigned legacy feeds remain usable for updates.

    Callers must require _signature_verified before displaying remote alerts.
    Local mirror configuration is supported through the same URL validation.
    Attempts and socket timeouts share a budget; DNS is not a hard wall-clock
    bounded operation in urllib.
    """
    started = time.monotonic()
    last_error = 'no trusted update server available'
    try:
        timeout = float(timeout)
        if not math.isfinite(timeout) or timeout <= 0:
            raise ValueError('invalid update timeout')
        context = ssl.create_default_context()
        if not context.check_hostname or context.verify_mode != ssl.CERT_REQUIRED:
            raise ValueError('TLS certificate verification is required')
    except Exception as exc:
        return None, str(exc)
    if isinstance(urls, (str, bytes)) or not isinstance(urls, (list, tuple)):
        return None, 'update URLs must be a list'
    for url in urls[:MAX_ATTEMPTS]:
        remaining = TOTAL_TIMEOUT - (time.monotonic() - started)
        if remaining <= 0:
            return None, 'update time budget exceeded'
        try:
            if not safe_update_url(url):
                raise ValueError('untrusted update URL')
            agent_version = re.sub(r'[^A-Za-z0-9_.-]', '-', str(version))[:128]
            req = urllib.request.Request(url, headers={'User-Agent': 'KingdomTrainer/' + agent_version + ' VersionCheck'})
            socket_timeout = min(timeout, remaining)
            with _open_url(req, timeout=socket_timeout, context=context) as response:
                final_url = response.geturl()
                if (not safe_update_url(final_url)
                        or urllib.parse.urlsplit(final_url).hostname != urllib.parse.urlsplit(url).hostname):
                    raise ValueError('untrusted update redirect')
                if response.status != 200:
                    raise ValueError('update server returned non-200 status')
                length = response.headers.get('Content-Length')
                if length is not None and (not str(length).isdigit() or int(length) > MAX_RESPONSE_BYTES):
                    raise ValueError('update response exceeds size limit')
                # Keep the per-socket timeout within both configured and total
                # budgets while checking the deadline between bounded chunks.
                response._update_timeout = socket_timeout
                raw = _read_response(response, started + TOTAL_TIMEOUT)
            if time.monotonic() - started > TOTAL_TIMEOUT:
                raise ValueError('update time budget exceeded')
            return _parse(raw, verify), None
        except Exception as exc:
            last_error = str(exc)[:512]
            if logger is not None:
                try:
                    logger.warning('Update metadata rejected: %s', last_error)
                except Exception:
                    pass
    return None, last_error
