"""Full release identity for display and update checks; no network or file I/O."""
import re
from urllib.parse import unquote, urlsplit

_VERSION = re.compile(r'^v?(\d+)\.(\d+)(?:\.(\d+))?(?:[\s._-]*r\s*(\d+))?$', re.I)


def version_key(value):
    match = _VERSION.fullmatch(str(value).strip())
    return tuple(int(part or 0) for part in match.groups()) if match else (0, 0, 0, 0)


def display_version(version, build=''):
    match = _VERSION.fullmatch(str(version).strip())
    if not match:
        return ''
    major, minor, patch, revision = version_key(version)
    if match.group(4) is None:
        suffix = re.search(r'(?:^|-)r(\d+)$', str(build), re.I)
        if suffix:
            revision = int(suffix.group(1))
    base = f'{major}.{minor}.{patch}'
    return base + (f' R{revision}' if revision else '')


def remote_version(data):
    """Accept full versions, explicit revision fields and old GitHub-tag feeds."""
    if not isinstance(data, dict):
        return ''
    version = display_version(data.get('version', ''))
    if not version or ' R' in version:
        return version
    revision = data.get('revision')
    if isinstance(revision, (int, str)) and not isinstance(revision, bool):
        match = re.fullmatch(r'r?(\d+)', str(revision).strip(), re.I)
        if match:
            return display_version(version + ' R' + match.group(1))
    build = display_version(version, data.get('build', data.get('build_id', '')))
    if ' R' in build:
        return build
    tag = data.get('tag_name', data.get('tag', ''))
    url = data.get('download_url', '')
    if not tag and isinstance(url, str):
        try:
            match = re.search(r'/releases/download/([^/]+)/', urlsplit(url).path)
            if match:
                tag = unquote(match.group(1))
        except ValueError:
            pass
    label = display_version(tag)
    return label if label and version_key(label)[:3] == version_key(version)[:3] else version
