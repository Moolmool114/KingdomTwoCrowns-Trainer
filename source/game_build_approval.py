"""Author-signed evidence for a new build that uses an existing native layout."""

from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
import os

from game_compatibility import (CORE_GAME_FILES, binding_profile, runtime_image_identity,
                                supports_write_approval)
from release_signature import _ECDSA_PUB_X, _ECDSA_PUB_Y, verify_ecdsa_signature


DOMAIN = b'Crownwatch.GameBuildApproval.v1\0'
LIMIT = 4096
FIELDS = {'schema', 'steam_build', 'family', 'version', 'sha256'}


def valid_payload(value, *, require_known=True):
    return (isinstance(value, dict) and value.keys() == FIELDS and type(value['schema']) is int
            and value['schema'] == 1 and _matches(value['steam_build'], r'[1-9][0-9]{0,15}')
            and _matches(value['family'], r'[a-z0-9-]{1,64}')
            and (not require_known or supports_write_approval(value['family']))
            and _matches(value['version'], r'[0-9][0-9A-Za-z.+_-]{0,31}')
            and _file_digests(value['sha256']))


def _matches(value, pattern):
    return isinstance(value, str) and re.fullmatch(pattern, value) is not None


def _file_digests(files):
    return (isinstance(files, dict) and files.keys() == set(CORE_GAME_FILES)
            and all(_matches(value, r'[0-9a-f]{64}') for value in files.values()))


def payload_bytes(payload):
    return DOMAIN + json.dumps(payload, sort_keys=True, separators=(',', ':'), ensure_ascii=True).encode('ascii')


def _file_id(files):
    return sha256(''.join(files[name] for name in CORE_GAME_FILES).encode('ascii')).hexdigest()


def match_approval(payload, assembly, files):
    """Match an authenticated approval to the installed image and a supported layout."""
    profile = binding_profile(payload['family'])
    if (not profile or not supports_write_approval(payload['family']) or files != payload['sha256']
            or files['UnityPlayer.dll'] != profile['unity_sha256']
            or runtime_image_identity(assembly) != profile['runtime_image']):
        return None
    return {**profile, 'sha256': files, 'version': payload['version'],
            'approval': {'steam_build': payload['steam_build'], 'id': _file_id(files)}}


def _read(path):
    with Path(path).open('rb') as handle:
        raw = handle.read(LIMIT + 1)
    if len(raw) > LIMIT:
        raise ValueError('规则文件超过大小上限')
    return raw


@lru_cache(maxsize=8)
def _decode(raw):
    try:
        envelope = json.loads(raw)
    except (ValueError, RecursionError) as error:
        raise ValueError('规则文件格式无效') from error
    if not isinstance(envelope, dict) or envelope.keys() != {'approval', 'signature'}:
        raise ValueError('规则文件格式无效')
    payload, signature = envelope['approval'], envelope['signature']
    if not valid_payload(payload) or not _matches(signature, r'[0-9a-f]{128}'):
        raise ValueError('规则文件不适用于这个 Crownwatch 版本')
    digest = sha256(payload_bytes(payload)).digest()
    if not verify_ecdsa_signature(_ECDSA_PUB_X, _ECDSA_PUB_Y, digest, int(signature[:64], 16), int(signature[64:], 16)):
        raise ValueError('规则签名未通过验证')
    return payload


class BuildApprovals:
    def __init__(self, data_directory):
        self.directory = Path(data_directory) / 'game-adaptation' / 'approvals'

    def install(self, path):
        raw = _read(path)
        payload = _decode(raw)
        self.directory.mkdir(parents=True, exist_ok=True)
        target = self.directory / (_file_id(payload['sha256']) + '.json')
        temp = None
        try:
            with NamedTemporaryFile(dir=self.directory, delete=False) as handle:
                temp = Path(handle.name)
                handle.write(raw)
                handle.flush()
                os.fsync(handle.fileno())
            if target.exists() and _read(target) != raw:
                raise ValueError('这一构建已有不同的签发规则')
            os.replace(temp, target)
        finally:
            if temp is not None:
                temp.unlink(missing_ok=True)
        return payload['steam_build']

    def match(self, assembly, files):
        if not _file_digests(files):
            return None
        key = _file_id(files)
        try:
            payload = _decode(_read(self.directory / (key + '.json')))
        except (OSError, ValueError):
            return None
        return match_approval(payload, assembly, files)
