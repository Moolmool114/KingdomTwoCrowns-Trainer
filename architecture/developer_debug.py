"""The public source has a locally configured developer PIN."""
from base64 import b64decode, b64encode
from binascii import Error as Base64Error
from hmac import compare_digest
import os
from pathlib import Path
import sys


PROFILE_KEY = 'author_debug_token'
BUILD_MARKER = 'assets/author_debug_private'
DOMAIN = b'Crownwatch author debug v1\0'
LOCAL_PIN = 'CROWNWATCH_LOCAL_DEBUG_PIN'
OPT_IN = b'Crownwatch author test mode enabled v1'


def _valid_pin(value):
    return isinstance(value, str) and len(value) == 4 and value.isascii() and value.isdecimal()


def available(integrity):
    if integrity is not True:
        return False
    if getattr(sys, 'frozen', False):
        bundle = getattr(sys, '_MEIPASS', None)
        return bool(bundle and (Path(bundle) / BUILD_MARKER).is_file())
    return os.environ.get('KINGDOM_DEV_MODE') == '1' and _valid_pin(os.environ.get(LOCAL_PIN))


def accepted_pin(value):
    expected = os.environ.get(LOCAL_PIN)
    return _valid_pin(expected) and _valid_pin(value) and compare_digest(value, expected)


def _entropy(path):
    return DOMAIN+os.path.normcase(str(Path(path).resolve())).encode('utf-8')


def enabled(preferences,path):
    value=preferences.get(PROFILE_KEY)
    if not isinstance(value,str) or not 0<len(value)<4096 or not value.isascii():
        return False
    import pywintypes
    import win32crypt
    try:
        _,plain=win32crypt.CryptUnprotectData(b64decode(value,validate=True),
                                             _entropy(path),None,None,1)
    except (pywintypes.error, OSError, Base64Error):
        return False
    return compare_digest(plain,OPT_IN)


def enable(owner,pin):
    if not getattr(owner.root,'_crownwatch_can_debug',False) or not accepted_pin(pin):
        return False
    import pywintypes
    import win32crypt
    try:
        token=win32crypt.CryptProtectData(OPT_IN,None,
            _entropy(owner._get_user_preferences_path()),None,None,1)
    except (pywintypes.error, OSError) as error:
        raise OSError('调试设置未保存，请重试') from error
    _save(owner,b64encode(token).decode('ascii'))
    return True


def disable(owner):
    _save(owner,None)


def _save(owner,token):
    prefs=owner._load_user_preferences()
    if token is None:
        prefs.pop(PROFILE_KEY,None)
    else:
        prefs[PROFILE_KEY]=token
    if owner._save_user_preferences(prefs) is False:
        raise OSError('调试设置未保存，请重试')
    owner.root._crownwatch_author_debug=token is not None
