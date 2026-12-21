"""Fetch signed Crownwatch rule data from the two public project mirrors."""

from hashlib import sha256
from http.client import HTTPException
import json
from queue import Empty, SimpleQueue
import re
from threading import Thread
from time import monotonic
from urllib.request import HTTPRedirectHandler, Request, build_opener

from game_build_approval import valid_payload
from game_entry_evidence import CAMP_ENTRY
from release_signature import _ECDSA_PUB_X, _ECDSA_PUB_Y, verify_ecdsa_signature


GITHUB = 'https://raw.githubusercontent.com/Moolmool114/KingdomTwoCrowns-Trainer/main/rules-v1.json'
GITEE = 'https://gitee.com/kingdom_two_crowns/trainer/raw/main/rules-v1.json'
GITEE_RAW = 'https://raw.giteeusercontent.com/kingdom_two_crowns/trainer/raw/main/rules-v1.json'
SOURCES = {'GitHub': GITHUB, 'Gitee': GITEE}
DOMAIN = b'Crownwatch.OfficialRules.v1\0'
FEED_LIMIT = 48 * 1024
DIGEST = re.compile(r'[0-9a-f]{64}')


def canonical(feed):
    return DOMAIN + json.dumps(feed, sort_keys=True, separators=(',', ':'), ensure_ascii=True).encode('ascii')


def _unique(pairs):
    output = {}
    for name, value in pairs:
        if name in output:
            raise ValueError('duplicate rule field')
        output[name] = value
    return output


def _positive(value, limit):
    return type(value) is int and 0 < value <= limit


def _digest(value):
    return isinstance(value, str) and DIGEST.fullmatch(value) is not None


def _valid_camp(rule):
    return (isinstance(rule, dict)
            and rule.keys() == {'entry', 'rva', 'sha256', 'callee_rva', 'callee_sha256'}
            and rule['entry'] == CAMP_ENTRY and _positive(rule['rva'], 0x7fffffff)
            and _positive(rule['callee_rva'], 0x7fffffff)
            and _digest(rule['sha256']) and _digest(rule['callee_sha256']))


def decode(raw):
    if len(raw) > FEED_LIMIT:
        raise ValueError('规则文件太大。')
    try:
        envelope = json.loads(raw, object_pairs_hook=_unique)
        if not isinstance(envelope, dict) or envelope.keys() != {'feed', 'signature'}:
            raise ValueError
        feed, signature = envelope['feed'], envelope['signature']
        if (not isinstance(feed, dict) or feed.keys() != {'schema', 'edition', 'rules'}
                or type(feed['schema']) is not int or feed['schema'] != 1
                or not _positive(feed['edition'], 10**9) or not isinstance(feed['rules'], list)
                or len(feed['rules']) > 24 or not isinstance(signature, str)
                or not re.fullmatch(r'[0-9a-f]{128}', signature)):
            raise ValueError
        targets = set()
        for row in feed['rules']:
            if (not isinstance(row, dict) or row.keys() not in ({'revision', 'build'}, {'revision', 'build', 'camp'})
                    or not _positive(row['revision'], feed['edition'])
                    or not valid_payload(row['build'], require_known=False)
                    or ('camp' in row and not _valid_camp(row['camp']))):
                raise ValueError
            target = tuple(sorted(row['build']['sha256'].items()))
            if target in targets:
                raise ValueError
            targets.add(target)
    except (ValueError, RecursionError) as error:
        raise ValueError('规则文件格式有误。') from error
    digest = sha256(canonical(feed)).digest()
    if not verify_ecdsa_signature(_ECDSA_PUB_X, _ECDSA_PUB_Y, digest,
                                  int(signature[:64], 16), int(signature[64:], 16)):
        raise ValueError('规则签名未通过。')
    return envelope


class MirrorRedirect(HTTPRedirectHandler):
    max_redirections = 1

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if req.full_url != GITEE or not _gitee_raw_url(newurl):
            raise ValueError('规则来源地址不正确。')
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _gitee_raw_url(url):
    # Gitee adds a short-lived signature to this specific file's redirect.
    prefix = GITEE_RAW + '?signature='
    return url == GITEE_RAW or (url.startswith(prefix)
                               and re.fullmatch(r'[A-Za-z0-9_-]{1,1024}', url[len(prefix):]) is not None)


def _download(source, url):
    request = Request(url, headers={'User-Agent': 'Crownwatch Official Rules', 'Accept': 'application/json',
                                    'Cache-Control': 'no-cache'})
    try:
        with build_opener(MirrorRedirect()).open(request, timeout=4) as response:
            final = response.geturl()
            expected = (final == GITEE or _gitee_raw_url(final)) if source == 'Gitee' else final == GITHUB
            if not expected:
                raise ValueError('规则来源地址不正确。')
            return source, decode(response.read(FEED_LIMIT + 1)), None
    except ValueError as error:
        return source, None, str(error)
    except (OSError, HTTPException):
        return source, None, '暂时连不上。'


def fetch_latest(*, download=_download):
    """A fast, stale mirror must give the other mirror a chance to answer."""
    replies = SimpleQueue()

    def probe(source, url):
        replies.put(download(source, url))

    deadline = monotonic() + 9
    for source, url in SOURCES.items():
        Thread(target=probe, args=(source, url), name=f'CrownwatchRules-{source}', daemon=True).start()
    outcomes = {}
    for _ in SOURCES:
        try:
            source, envelope, error = replies.get(timeout=max(0., deadline - monotonic()))
        except Empty:
            break
        outcomes[source] = envelope, error
    errors = {source: outcomes.get(source, (None, '暂时连不上。'))[1] for source in SOURCES}
    errors = {source: error for source, error in errors.items() if error}
    verified = [(source, outcomes[source][0]) for source in SOURCES if source in outcomes and outcomes[source][0] is not None]
    if not verified:
        return None, (), errors
    edition = max(envelope['feed']['edition'] for _, envelope in verified)
    newest = [(source, envelope) for source, envelope in verified if envelope['feed']['edition'] == edition]
    envelope = newest[0][1]
    if any(other['feed'] != envelope['feed'] for _, other in newest[1:]):
        errors['feed'] = '两个来源的同版规则不一致。'
        return None, (), errors
    return envelope, tuple(source for source, _ in newest), errors
