"""Recognize a locally rebuilt adaptation without claiming the author's signature.

The marker is embedded only in this local build's PyInstaller bundle. It lets
the application say "local build, not author-signed" instead of using the
anti-counterfeit alert intended for resold copies. It does not verify or
replace the author's ECDSA seal and is not a substitute for it.
"""
import json
import os

MARKER_FILENAME = 'crownwatch-local-build.json'
LABEL = '本地修改版 · 原作者：如言陌雨（Moolmool114） · 非原作者发布'
MAINTAINER = 'ofeng486'
FORK_URL = 'https://github.com/ofeng486/KingdomTwoCrowns-Trainer'


def read_marker(root):
    """Return the validated local-build marker from ``root``, or None."""
    if not root:
        return None
    try:
        with open(os.path.join(str(root), MARKER_FILENAME), 'r', encoding='utf-8') as stream:
            marker = json.load(stream)
    except (OSError, ValueError):
        return None
    if not isinstance(marker, dict):
        return None
    if marker.get('schema') != 1 or marker.get('kind') != 'local-adaptation-build':
        return None
    if marker.get('official') is not False or marker.get('author_signed') is not False:
        return None
    return marker
