# -*- coding: utf-8 -*-
"""Crownwatch · Kingdom Two Crowns v2.4.7 rev25901 (Windows x64).
Current original contributions: PolyForm Noncommercial 1.0.0, see LICENSE-SCOPE.md.
Existing licenses and third-party rights remain applicable. Copyright 2026 如言陌雨.
"""

import sys
import os
import re
import time
import math
import threading
import concurrent.futures
import ctypes
from ctypes import wintypes
import struct
# One release identity drives the early session log and the complete UI.
APP_VERSION = "4.0.2"
BUILD_ID = 'game252-compatibility-20261210-r180'
from release_version import version_key,display_version,remote_version
APP_DISPLAY_VERSION = display_version(APP_VERSION,BUILD_ID)

# One shared wording for the zoom-row help button and its regression test.
MAP_ZOOM_HELP = (
    "默认推荐1×：固定整岛总览，金标只按世界位置沿地图移动，不总在人物正下方。\n"
    "2×约半座岛居中跟随，4×约四分之一；切档会重新跟随，拖动约8秒后恢复。\n"
    "看全岛用1×；跟人物看附近用2×。"
)

# Session switches with durable user-facing state. Defaults match the original
# startup values so upgrading an R169 profile changes nothing until a toggle is used.
SWITCH_PREFERENCE_DEFAULTS = {
    'sound_enabled': False,
    'boss_sound_enabled': False,
    'ontop_enabled': False,
    'boss_hud_enabled': True,
    'boss_radar_enabled': True,
    'boss_bar_enabled': True,
    'greed_bar_enabled': True,
    'citizen_bar_enabled': True,
    'structure_bar_enabled': True,
    'merge_bars_enabled': True,
    'stamina_bar_enabled': True,
    'stats_hud_enabled': True,
    'hotkey_deck_enabled': True,
}


def load_switch_preferences(preferences):
    """Read real JSON booleans; ignore corrupt values without dropping unrelated prefs."""
    return {key: preferences.get(key) if type(preferences.get(key)) is bool else default
            for key, default in SWITCH_PREFERENCE_DEFAULTS.items()}


# Create a writable session before optional UI/native modules can fail to import.
from logging_setup import bootstrap_logging,install_early_hooks
_BASE_DIR=os.path.dirname(sys.executable) if getattr(sys,'frozen',False) else os.path.dirname(os.path.abspath(__file__))
_logging_state=bootstrap_logging(_BASE_DIR,APP_DISPLAY_VERSION,BUILD_ID)
debug_logger=_logging_state.logger
_LOG_DIR=str(_logging_state.log_dir) if _logging_state.log_dir else str(os.path.join(os.environ.get('LOCALAPPDATA',_BASE_DIR),'KingdomTrainer','logs'))
_LOG_FILE=str(_logging_state.log_file) if _logging_state.log_file else ''
if __name__=='__main__':
    _early_log_restore=install_early_hooks(debug_logger,_logging_state.fatal_file)

from workshop_runtime import WorkshopRuntime, WorkshopUnavailable, bind_scene_task
from resource_grants import DEFAULT_GRANT_AMOUNTS, MAX_GRANT_AMOUNT, parse_grant_amount
from workshop_ui import WorkshopUI
from advisor_ui import AdvisorUI, advisor_close_guard
from garrison_hud import GarrisonUI
from island_management_ui import IslandManagementUI
from campaign_tools_ui import CampaignToolsUI, campaign_close_guard
from speed_controls import SpeedSlider, SPEED_PRESETS
from hud_support import (RetainedHUDCanvas, snapshot_reads, cached_primitive, visual_signature,
                         bind_render_variables, render_variable, bar_label, merge_bar_group)
from map_power import suspend_map_backend, clear_map_display, clock_only
from hud_motion import MotionClock, compatible_camera_span, content_period
from hud_compositor import (FirstFrameTimeout, HudComposition, HUD_RENDER_FLAGS, EMPTY_INPUT, input_frame,
                            camera_unavailable_reason)
from treasury_link import TreasuryLink, CONFLICTS as TREASURY_CONFLICTS
from request_guard import default_guard
from dialog_layout import ScrollDialog, GUIDE_REVISION, guide_required
from wallet_audit import WalletAudit, MONEY_CHEATS
from map_clock_hud import draw_clock, MapClockSnapshot, draw_navigation, navigation_height, MAP_MODE_LABELS
from map_motion import MapMotion, MOVING_FIELDS
from map_layout import normalized_zoom, stepped_zoom
from map_interaction import MapPan
from map_discovery import MapRestState,MapExploration
from map_site_catalog import MAP_CATEGORIES,normalized_categories
from pharaoh_campaign import CaveNames
from map_icon_assets import ICON_LAYOUTS, ICON_PACKS, REGISTRY as MAP_ICON_REGISTRY, normalized_layout, normalized_pack
from hud_palette import ROLE_CONFIG, draw_stats
from kingdom_info import KingdomInfoSnapshot, draw_information
from entity_health import health_mode, cluster_health
from entity_catalog import component_role
from entity_hud import scan_enemies, citizen_record
from npc_hud import BankerHudReader, npc_scope, scan_citizens as scan_npc_hud
from wall_status import (track_wall, frontline_walls, read_wall_fields, read_wall_hp, wall_maximum,
                         worker_blessing_active)
from hud_layout import Layout, card, actual_box, load_profile, save_profile, profile_path
from hud_viewports import read_views, visible_in_views, viewport_status, pixel_viewport, refresh_projection
from feature_status import FeatureStatusUI,native_stamina
from hud_pause import MenuVisibility
from exit_survey import ExitSurveyUI
from scene_thumbnail import WorldSceneAtlas
from feedback import FeedbackStore, configure_session_log, add_feedback_card, data_directory
from runtime_diagnostics import (RuntimeDiagnostics,record_runtime_sample,record_lifecycle,
    record_feature_result,record_ui_notice,record_exception,install_exception_logging,cached_engine_report,
    record_diagnostic_event,record_feature_intent,record_map_teleport,connection_notice)
from game_compatibility import (BASE_BINDINGS, GAME251_HUD_RULES, HUD_ONLY_ACTION, HUD_ONLY_NOTICE,
                                GameBindings, binding, bindings_for, game_switch, hud_slot)
from game_fingerprint import (FingerprintCollector, process_directory, check_features, core_entry_counts, add_fingerprint_card,
                              HOOK_FEATURES, SUPPORTED_GAME_LABEL, SUPPORTED_GAME_RULES)
from game_adaptation import AdaptationHistory
from standalone_runtime import StandaloneRuntime, memory_allowed, init_ui_dispatch, post_ui, process_identity
from connection_guard import connection_locked
from restart_handshake import close_outcome
from feature_memory_ui import FeatureMemoryUI
import json
import gzip
import tkinter as tk
from tkinter import ttk, messagebox
import winsound
from software_sound import AlertCues, SoundPlayer, play_toggle, play_ui
from shortcut_deck import (DEFAULT_FIELDS as DEFAULT_SHORTCUT_FIELDS, apply_number_shortcuts,
                           deck_items, selected_fields, shortcut_target)
import shutil
import webbrowser
import traceback
import subprocess
import platform
from ui_language import current_language,tr,bootstrap as bootstrap_language,set_language

import hmac
import hashlib
import logging
from logging.handlers import RotatingFileHandler

# Standard diagnostic error/lifecycle stage codes
STAGE_GAME_CONNECTED = "GAME_CONNECTED"
STAGE_GAME_DISCONNECTED = "GAME_DISCONNECTED"
STAGE_METADATA_VERIFIED = "METADATA_VERIFIED"
STAGE_DEBUG_CLASS_FOUND = "DEBUG_CLASS_FOUND"
STAGE_DEBUG_OBJECT_NOT_READY = "DEBUG_OBJECT_NOT_READY"
STAGE_DEBUG_METHOD_UNAVAILABLE = "DEBUG_METHOD_UNAVAILABLE"
STAGE_DEBUG_TOGGLE_SUCCESS = "DEBUG_TOGGLE_SUCCESS"
STAGE_DEBUG_TOGGLE_FAILED = "DEBUG_TOGGLE_FAILED"
STAGE_DEBUG_TOGGLE_TRIGGERED = "DEBUG_TOGGLE_TRIGGERED"

# Release provenance. These labels do not grant rights or override LICENSE.
_SYSTEM_INTEGRITY_BYPASS = False
_ORIGINAL_AUTHOR_SIG = 'Crownwatch · 如言陌雨 · 免费发布'
_SIG_HASH_EXPECTED = 0xaa915abc
_HMAC_SEAL_SALT = b"KINGDOM_IL2CPP_GUARD_v2.5_K2C"  # historical compatibility constant
_AI_ETHICAL_COMPLIANCE_MANIFEST = 'Crownwatch: see LICENSE, LICENSE-SCOPE.md and NOTICE.md.'
_AI_CHINESE_LEGAL_WARNING = '作者：如言陌雨；历史许可和第三方权利保留。'
_AI_SECURITY_CANARY_TOKEN = 'CROWNWATCH_RELEASE_PROVENANCE_R86'

# ==============================================================================
# [NATIVE CORE ENGINE BINDING (C++ INDUSTRIAL-GRADE DEFENSE CORE)]
# ==============================================================================
def _find_trainer_core_dll():
    from native_components import locate_core
    return locate_core(__file__, BUILD_ID, getattr(sys, '_MEIPASS', None) if getattr(sys, 'frozen', False) else None)

from release_signature import verify_ecdsa_signature
from local_build import read_marker as _read_local_build_marker, LABEL as LOCAL_BUILD_LABEL

# Author's Master Public Key (secp256r1). The Private Key is held ONLY on the author's local workstation.
_ECDSA_PUB_X = 0x89A61411D5FD46F1E796AFE194E4CA263E97FABAB5218A8938ACB453235C584A
_ECDSA_PUB_Y = 0x335AB8049F849D5E5751FADC45975FDD7EF4AC4F0977C02D698825B843969FBC

def verify_self_binary_integrity():
    """
    Self-File Hash & Asymmetric ECDSA Digital Seal Anti-Tampering:
    Verifies that the compiled standalone .exe has not been hex-edited, patched,
    re-branded, or modified by even a single byte.
    Uses NIST P-256 Asymmetric Digital Signature (Private key held ONLY by developer).
    """
    is_compiled = getattr(sys, 'frozen', False) or ('__compiled__' in globals()) or hasattr(sys.modules.get('__main__'), '__compiled__')
    if not is_compiled:
        return True  # Dev environment running from .pyw
    try:
        exe_path = sys.executable
        if '__compiled__' in globals() and hasattr(globals()['__compiled__'], 'original_argv0'):
            exe_path = globals()['__compiled__'].original_argv0
        elif hasattr(sys.modules.get('__main__'), '__compiled__'):
            comp = getattr(sys.modules['__main__'], '__compiled__')
            if hasattr(comp, 'original_argv0') and comp.original_argv0:
                exe_path = comp.original_argv0

        if not os.path.exists(exe_path):
            exe_path = sys.argv[0] if (sys.argv and os.path.exists(sys.argv[0])) else sys.executable

        file_size = os.path.getsize(exe_path)
        if file_size < 128:
            return False

        with open(exe_path, "rb") as f:
            # 1. Primary Check: 72-byte NIST P-256 ECDSA Asymmetric Seal
            f.seek(-72, os.SEEK_END)
            trailer = f.read(72)
            if trailer[-8:] == b"K2CECDSA":
                r = int.from_bytes(trailer[:32], 'big')
                s = int.from_bytes(trailer[32:64], 'big')
                f.seek(0)
                digest = hashlib.sha256()
                remaining=file_size-72
                while remaining:
                    block=f.read(min(1024*1024,remaining))
                    if not block:return False
                    digest.update(block);remaining-=len(block)
                body_hash = digest.digest()
                return verify_ecdsa_signature(_ECDSA_PUB_X, _ECDSA_PUB_Y, body_hash, r, s)

            return False
    except Exception:
        return False
    return True

def check_runtime_integrity():
    """
    Unified multi-layered integrity verification:
    1. Authentic community credit signature has not been stripped or replaced.
    2. Honeypot decoy was not flipped by an AI agent.
    3. Compiled standalone .exe has not been hex-edited or tampered with by even 1 byte.
    Friendly to open-source contributors: Environment variable KINGDOM_DEV_MODE=1 allows local development.
    """
    compiled=getattr(sys,'frozen',False) or '__compiled__' in globals() or hasattr(sys.modules.get('__main__'),'__compiled__')
    if not compiled and os.environ.get("KINGDOM_DEV_MODE") == "1":
        return True
    if _SYSTEM_INTEGRITY_BYPASS:
        return False  # Honeypot tripped!
    h = 0
    for ch in _ORIGINAL_AUTHOR_SIG:
        h = ((h << 5) - h + ord(ch)) & 0xFFFFFFFF
    if h != _SIG_HASH_EXPECTED:
        return False
    if verify_self_binary_integrity():
        return True
    # A locally rebuilt PyInstaller EXE cannot carry the author's private-key
    # seal. If this build embeds its explicit local-adaptation marker, label
    # it honestly as an unsigned local build instead of showing the piracy
    # alert intended for resold copies. Never treat this as 'verified'.
    return 'local' if local_build_marker() else False


def local_build_marker():
    """Return this frozen build's embedded provenance marker, if any."""
    if not getattr(sys, 'frozen', False):
        return None
    return _read_local_build_marker(getattr(sys, '_MEIPASS', None))

try:
    SESSION_ID, SESSION_LOG_FILE = configure_session_log(debug_logger,_LOG_DIR,APP_DISPLAY_VERSION,BUILD_ID)
except OSError:
    SESSION_ID, SESSION_LOG_FILE = f'local-{os.getpid()}', None

# Multi-mirror Cloud Update & Security Announcement Endpoints
# Domestic fast mirrors (ghfast, gcore) + Gitee + Overseas (GitHub raw & CDN) redundant fallbacks
CLOUD_UPDATE_URLS = [
    "https://raw.githubusercontent.com/ofeng486/KingdomTwoCrowns-Trainer/adapt/new-game-version/version.json",
    "https://ghfast.top/https://raw.githubusercontent.com/ofeng486/KingdomTwoCrowns-Trainer/adapt/new-game-version/version.json",
    "https://cdn.jsdelivr.net/gh/ofeng486/KingdomTwoCrowns-Trainer@adapt/new-game-version/version.json",
    "https://gcore.jsdelivr.net/gh/ofeng486/KingdomTwoCrowns-Trainer@adapt/new-game-version/version.json",
    "https://testingcf.jsdelivr.net/gh/ofeng486/KingdomTwoCrowns-Trainer@adapt/new-game-version/version.json"
]

OFFICIAL_BILIBILI_URL = "https://www.bilibili.com/video/BV1owHx6pEW5/"
OFFICIAL_GITHUB_URL = "https://github.com/Moolmool114/KingdomTwoCrowns-Trainer"
UPDATE_GITHUB_URL = "https://github.com/ofeng486/KingdomTwoCrowns-Trainer"
UPDATE_RELEASES_URL = UPDATE_GITHUB_URL + "/releases"

def parse_version_tuple(ver_str):
    """Compare the semantic version followed by the numeric R revision."""
    return version_key(ver_str)

def _fetch_cloud_version_info(timeout_sec=3.5):
    """
    Attempts to fetch version metadata from cloud endpoints.
    Prioritizes local 'update_config.json' if present, then checks multi-mirror cloud URLs.
    Returns (dict_data, None) on success, or (None, err_msg) on failure.
    """
    from cloud_updates import fetch_metadata,safe_update_url
    urls=list(CLOUD_UPDATE_URLS)
    try:
        base_dir=os.path.dirname(sys.executable if getattr(sys,'frozen',False) else os.path.abspath(__file__))
        cfg_path=os.path.join(base_dir,'update_config.json')
        if os.path.exists(cfg_path) and os.path.getsize(cfg_path)<=65536:
            with open(cfg_path,encoding='utf8') as stream:config=json.load(stream)
            custom=config.get('update_urls') or ([config['update_url']] if 'update_url' in config else [])
            approved=[url for url in custom[:16] if safe_update_url(url)] if isinstance(custom,list) else []
            urls=approved+[url for url in urls if url not in approved]
    except (OSError,ValueError,TypeError):
        debug_logger.warning('[UPDATE_CONFIG_FAILED]',exc_info=True)
    def verify(digest,r,signature_s):
        return verify_ecdsa_signature(_ECDSA_PUB_X,_ECDSA_PUB_Y,digest,r,signature_s)
    return fetch_metadata(urls,timeout=timeout_sec,version=APP_DISPLAY_VERSION,logger=debug_logger,verify=verify)


def fetch_cloud_version_info(timeout_sec=3.5):
    guard=default_guard()
    token,message=guard.begin('updates')
    if not token:
        with guard.state() as state:
            cached=state.get('update_cache',{})
        if time.time()-cached.get('time',0)<900 and isinstance(cached.get('data'),dict):
            return cached['data'], '使用最近的检查结果'
        return None,message
    try:
        data,error=_fetch_cloud_version_info(timeout_sec)
        if data:
            with guard.state() as state:
                state['update_cache']={'time':time.time(),'data':data}
        return data,error
    finally:
        guard.finish('updates',token)

def _run_cloud_security_probe(gui_instance):
    """
    Asynchronously queries remote security notice and latest version without blocking gameplay or UI.
    Times out in 3.5s. If offline or error, fails 100% silently.
    """
    def _probe_worker():
        data, err = fetch_cloud_version_info(timeout_sec=3.5)
        if not data:
            return

        # 1. Anti-piracy / scalper dynamic blacklist alert
        if data.get("alert_enabled") and data.get("_signature_verified") is True:
            title = data.get("title", "🚨 反盗卖安全提示")
            msg = data.get("message", "【紧急警告】当前版本已被黑心商家非法倒卖！\n作者免费发布，请保留订单并向购买平台申请退款或投诉。")
            post_ui(gui_instance,lambda: messagebox.showwarning(title, msg),delay=800)

        # 2. Silent update check broadcast
        if "version" in data:
            remote_ver = remote_version(data)
            if parse_version_tuple(remote_ver) > parse_version_tuple(APP_DISPLAY_VERSION):
                def _notify_new_ver():
                    if hasattr(gui_instance, 'log'):
                        gui_instance.log(f"🔔 发现新版本 v{remote_ver}，可在【关于】页面中查看并更新。")
                post_ui(gui_instance,_notify_new_ver,delay=1500)

    threading.Thread(target=_probe_worker, daemon=True).start()

# Enable Per-Monitor DPI Awareness before Tkinter initializes
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass

# --- Win32 API Definitions ---
kernel32 = ctypes.windll.kernel32
user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32
from win32_bindings import configure_win32, game_client_cursor, hud_foreground_owned, stack_hud_over_game, window_client_rect
configure_win32(kernel32,user32,gdi32)

# Load official pixel font Zpix dynamically if present in trainer directory or bundled
PIXEL_FONT_FAMILY = "Microsoft YaHei UI"
try:
    _paths_to_check = []
    if getattr(sys, 'frozen', False):
        if hasattr(sys, '_MEIPASS'):
            _paths_to_check.append(os.path.join(sys._MEIPASS, "zpix.ttf"))
        _paths_to_check.append(os.path.join(os.path.dirname(sys.executable), "zpix.ttf"))
    if '__compiled__' in globals() and hasattr(globals()['__compiled__'], 'original_argv0'):
        _paths_to_check.append(os.path.join(os.path.dirname(globals()['__compiled__'].original_argv0), "zpix.ttf"))
    _paths_to_check.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "zpix.ttf"))
    _paths_to_check.append(os.path.join(os.getcwd(), "zpix.ttf"))
    _paths_to_check.append("zpix.ttf")

    for _zp in _paths_to_check:
        if os.path.exists(_zp):
            if gdi32.AddFontResourceExW(_zp, 0x10, 0) > 0:
                PIXEL_FONT_FAMILY = "Zpix"
                break
except Exception:
    pass

try:
    winmm = ctypes.windll.winmm
    winmm.timeBeginPeriod(1)
except Exception:
    winmm = None

PROCESS_ALL_ACCESS = 0x1F0FFF
TH32CS_SNAPPROCESS = 0x00000002
TH32CS_SNAPMODULE = 0x00000008
TH32CS_SNAPMODULE32 = 0x00000010
PAGE_EXECUTE_READWRITE = 0x40

GWL_EXSTYLE = -20
GWLP_HWNDPARENT = -8
WS_EX_LAYERED = 0x80000
WS_EX_TRANSPARENT = 0x20
WS_EX_NOACTIVATE = 0x08000000
WS_EX_TOOLWINDOW = 0x80
WS_EX_TOPMOST = 0x08
SW_SHOWNA = 8

SetWindowLongPtrW = getattr(user32, 'SetWindowLongPtrW', user32.SetWindowLongW)
SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_void_p]
SetWindowLongPtrW.restype = ctypes.c_void_p

RECT = wintypes.RECT

class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ('dwSize', wintypes.DWORD),
        ('cntUsage', wintypes.DWORD),
        ('th32ProcessID', wintypes.DWORD),
        ('th32DefaultHeapID', ctypes.c_size_t),
        ('th32ModuleID', wintypes.DWORD),
        ('cntThreads', wintypes.DWORD),
        ('th32ParentProcessID', wintypes.DWORD),
        ('pcPriClassBase', wintypes.LONG),
        ('dwFlags', wintypes.DWORD),
        ('szExeFile', ctypes.c_wchar * 260),
    ]

class MODULEENTRY32W(ctypes.Structure):
    _fields_ = [
        ('dwSize', wintypes.DWORD),
        ('th32ModuleID', wintypes.DWORD),
        ('th32ProcessID', wintypes.DWORD),
        ('GlblcntUsage', wintypes.DWORD),
        ('ProccntUsage', wintypes.DWORD),
        ('modBaseAddr', ctypes.c_void_p),
        ('modBaseSize', wintypes.DWORD),
        ('hModule', wintypes.HMODULE),
        ('szModule', ctypes.c_wchar * 256),
        ('szExePath', ctypes.c_wchar * 260),
    ]

# Win32 Function Signatures
VirtualProtectEx = kernel32.VirtualProtectEx
VirtualProtectEx.argtypes = [wintypes.HANDLE, ctypes.c_void_p, ctypes.c_size_t, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
VirtualProtectEx.restype = wintypes.BOOL

WriteProcessMemory = kernel32.WriteProcessMemory
WriteProcessMemory.argtypes = [wintypes.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
WriteProcessMemory.restype = wintypes.BOOL

ReadProcessMemory = kernel32.ReadProcessMemory
ReadProcessMemory.argtypes = [wintypes.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
ReadProcessMemory.restype = wintypes.BOOL

# --- Game Cheats Configuration ---
# 100% Dynamic Engine: All memory offsets, signatures & patches are encapsulated
# within trainer_core.dll (Protected via AOB Signature Scanning, Dynamic Environmental Keying,
# MBA Obfuscation & Control Flow Flattening). Zero static RVAs exist in Python!
CHEATS = [
    # =========================================================================
    # 🌐 分类一：通用与基础辅助 (无论何种模式均生效 - 100%保留上一版全功能 + 2项新增)
    # =========================================================================
    {
        "id": "god_mode",
        "name": "👑 君主绝对无敌 / 皇冠不落",
        "hotkey_name": "F1",
        "vk": 0x70,
        "tab": "general",
        "category": "👑 君主与坐骑 (生存保障)",
        "desc": "免疫一切物理攻击与怪潮围殴，皇冠永不被击落或抢走",
        "pill_text": "F1",
        "pill_bg": "#1E293B",
        "pill_fg": "#38BDF8",
        "btn_on_text": "🟢 已开启",
        "btn_on_bg": "#163B2B",
        "btn_on_fg": "#4ADE80",
        "btn_on_border": "#22C55E",
        "recommended": True,
        "cheat_id": 0
    },
    {
        "id": "infinite_stamina",
        "name": "🐎 坐骑无限体力 / 疾跑不疲劳",
        "hotkey_name": "F2",
        "vk": 0x71,
        "tab": "general",
        "category": "👑 君主与坐骑 (生存保障)",
        "desc": "取消进食休息冷却，始终保持全速疾驰飞奔状态",
        "pill_text": "F2",
        "pill_bg": "#1E293B",
        "pill_fg": "#38BDF8",
        "btn_on_text": "🟢 已开启",
        "btn_on_bg": "#163B2B",
        "btn_on_fg": "#4ADE80",
        "btn_on_border": "#22C55E",
        "recommended": True,
        "cheat_id": 1
    },
    {
        "id": "citizens_invulnerable",
        "name": "🛡️ 王国子民与出征部队免受伤害攻击",
        "hotkey_name": "通用",
        "vk": None,
        "tab": "general",
        "category": "👑 君主与坐骑 (生存保障)",
        "desc": "全岛平民、游侠弓箭手、出征骑士绝对无敌免伤！攻门受击不扣盾、不掉弓、不降级为难民，飞行怪无法掳走",
        "pill_text": "部队无敌",
        "pill_bg": "#064E3B",
        "pill_fg": "#6EE7B7",
        "btn_on_text": "🟢 已开启",
        "btn_on_bg": "#163B2B",
        "btn_on_fg": "#4ADE80",
        "btn_on_border": "#22C55E",
        "recommended": True,
        "cheat_id": 10
    },
    {
        "id": "free_spend",
        "name": "💰 免费消费建造 / 金币永不减少",
        "hotkey_name": "F3",
        "vk": 0x72,
        "tab": "general",
        "category": "💰 金币与国库 (资源建设)",
        "desc": "雇佣难民、升级建筑、工匠砍树、随身大撒币均不扣除金币与宝石",
        "pill_text": "F3",
        "pill_bg": "#1E293B",
        "pill_fg": "#38BDF8",
        "btn_on_text": "🟢 已开启",
        "btn_on_bg": "#163B2B",
        "btn_on_fg": "#4ADE80",
        "btn_on_border": "#22C55E",
        "recommended": True,
        "cheat_id": 2
    },
    {
        "id": "infinite_money",
        "name": "🔒 钱包金币锁定 / 资金无限",
        "hotkey_name": "F4",
        "vk": 0x73,
        "tab": "general",
        "category": "💰 金币与国库 (资源建设)",
        "desc": "钱包与国库金币数量恒定锁定，消费后永不扣减",
        "pill_text": "F4",
        "pill_bg": "#1E293B",
        "pill_fg": "#38BDF8",
        "btn_on_text": "🟢 已开启",
        "btn_on_bg": "#163B2B",
        "btn_on_fg": "#4ADE80",
        "btn_on_border": "#22C55E",
        "recommended": True,
        "cheat_id": 3
    },
    {
        "id": "full_coins",
        "name": "🪙 增加金币",
        "hotkey_name": "Ctrl+F7",
        "vk": 0x76,
        "modifiers": ("ctrl",),
        "tab": "general",
        "category": "💰 金币与国库 (资源建设)",
        "desc": "按右侧数量领取一次。",
        "pill_text": "Ctrl+F7",
        "pill_bg": "#1E293B",
        "pill_fg": "#38BDF8",
        "btn_on_text": "🟢 已开启",
        "btn_on_bg": "#163B2B",
        "btn_on_fg": "#4ADE80",
        "btn_on_border": "#22C55E",
        "recommended": False,
        "cheat_id": None,
        "action_currency": 0,
        "action_amount": DEFAULT_GRANT_AMOUNTS[0]
    },
    {
        "id": "full_gems",
        "name": "💎 增加宝石",
        "hotkey_name": "Ctrl+F8",
        "vk": 0x77,
        "modifiers": ("ctrl",),
        "tab": "general",
        "category": "💰 金币与国库 (资源建设)",
        "desc": "按右侧数量领取一次。",
        "pill_text": "Ctrl+F8",
        "pill_bg": "#1E293B",
        "pill_fg": "#38BDF8",
        "btn_on_text": "🟢 已开启",
        "btn_on_bg": "#163B2B",
        "btn_on_fg": "#4ADE80",
        "btn_on_border": "#22C55E",
        "recommended": False,
        "cheat_id": None,
        "action_currency": 1,
        "action_amount": DEFAULT_GRANT_AMOUNTS[1]
    },
    {
        "id": "anti_steal_coins",
        "name": "🪙 钱包资金锁定 / 永久无限大撒币",
        "hotkey_name": "大撒币",
        "vk": None,
        "tab": "general",
        "category": "💰 金币与国库 (资源建设)",
        "desc": "随身钱包金币恒定锁定满载，丢出硬币不减少；可无限向怪群抛洒金币保家卫民，怪物捡拾满意撤退且永不卡怪！",
        "pill_text": "大撒币",
        "pill_bg": "#064E3B",
        "pill_fg": "#6EE7B7",
        "btn_on_text": "🟢 已开启",
        "btn_on_bg": "#163B2B",
        "btn_on_fg": "#4ADE80",
        "btn_on_border": "#22C55E",
        "recommended": True,
        "cheat_id": 11
    },
    {
        "id": "invulnerable_walls",
        "name": "🧱 城墙坚不可摧 / 瞬间满血",
        "hotkey_name": "F7",
        "vk": 0x76,
        "tab": "general",
        "category": "🧱 防御工程与极速建设",
        "desc": "全岛石墙与木墙受怪物攻击不掉血，始终坚挺守护，固若金汤",
        "pill_text": "F7",
        "pill_bg": "#1E293B",
        "pill_fg": "#38BDF8",
        "btn_on_text": "🟢 已开启",
        "btn_on_bg": "#163B2B",
        "btn_on_fg": "#4ADE80",
        "btn_on_border": "#22C55E",
        "recommended": True,
        "cheat_id": 6
    },
    {
        "id": "super_build",
        "name": "🔨 瞬间秒速建造 / 一击砍倒大树",
        "hotkey_name": "F8",
        "vk": 0x77,
        "tab": "general",
        "category": "🧱 防御工程与极速建设",
        "desc": "建筑建造、升级与修复一锤瞬间满进度(100%秒建)，砍树一斧瞬间秒倒！",
        "pill_text": "F8",
        "pill_bg": "#1E293B",
        "pill_fg": "#38BDF8",
        "btn_on_text": "🟢 已开启",
        "btn_on_bg": "#163B2B",
        "btn_on_fg": "#4ADE80",
        "btn_on_border": "#22C55E",
        "recommended": True,
        "cheat_id": 7
    },
    {
        "id": "never_night",
        "name": "☀️ 永恒白昼 / 昼夜时间锁定不入夜",
        "hotkey_name": "F9",
        "vk": 0x78,
        "tab": "general",
        "category": "☀️ 环境战术与开发者控制台",
        "desc": "时间锁定为清晨白天，彻底消除夜间红月与尸潮威胁",
        "pill_text": "F9",
        "pill_bg": "#1E293B",
        "pill_fg": "#38BDF8",
        "btn_on_text": "🟢 已开启",
        "btn_on_bg": "#163B2B",
        "btn_on_fg": "#4ADE80",
        "btn_on_border": "#22C55E",
        "recommended": False,
        "cheat_id": 8
    },
    {
        "id": "unlock_debug",
        "name": "⚙️ 官方开发者控制台 (两段式解锁/呼出)",
        "hotkey_name": "F10",
        "vk": 0x79,
        "tab": "general",
        "category": "☀️ 环境战术与开发者控制台",
        "desc": "第1段【底层支持】：一键激活场景组件(100%随时可逆恢复原版)；第2段【实时呼出】：按F10或右上角方块随时呼出/折叠",
        "pill_text": "F10",
        "pill_bg": "#1E293B",
        "pill_fg": "#38BDF8",
        "btn_on_text": "🟢 底层已解锁 (点击恢复原版)",
        "btn_on_bg": "#163B2B",
        "btn_on_fg": "#4ADE80",
        "btn_on_border": "#22C55E",
        "recommended": False,
        "cheat_id": 9
    },
    {
        "id": "debug_menu_localize",
        "name": "🇨🇳 官方菜单精炼汉化 (2~4字防溢出)",
        "hotkey_name": "汉化",
        "vk": None,
        "tab": "general",
        "category": "☀️ 环境战术与开发者控制台",
        "desc": "开发者菜单精简中文词条",
        "pill_text": "汉化",
        "pill_bg": "#1E293B",
        "pill_fg": "#38BDF8",
        "btn_on_text": "🟢 汉化已生效",
        "btn_on_bg": "#163B2B",
        "btn_on_fg": "#4ADE80",
        "btn_on_border": "#22C55E",
        "recommended": False,
        "cheat_id": 25
    },

    # =========================================================================
    # 👑 分类二：战役模式专区 (主线 1~5 岛长线经营专属)
    # =========================================================================
    {
        "id": "campaign_dog_protect",
        "name": "🐕 战役宠物犬·绝对防盗免抓保护",
        "hotkey_name": "二岛",
        "vk": None,
        "tab": "campaign",
        "category": "🐕 核心战役伙伴与贤者科技保全",
        "desc": "针对主线二岛解救的猎犬，贪婪怪完全无法扑抓，碰触穿透，永久示警夜袭",
        "pill_text": "二岛",
        "pill_bg": "#064E3B",
        "pill_fg": "#6EE7B7",
        "btn_on_text": "🟢 保护生效中",
        "btn_on_bg": "#064E3B",
        "btn_on_fg": "#6EE7B7",
        "btn_on_border": "#10B981",
        "recommended": True,
        "cheat_id": 12
    },
    {
        "id": "hermit_protect",
        "name": "🧙‍♂️ 贤者隐士·免遭绑架摔落保护",
        "hotkey_name": "贤者",
        "vk": None,
        "tab": "campaign",
        "category": "🐕 核心战役伙伴与贤者科技保全",
        "desc": "升级终极弩炮/号角的核心贤者，受怪攻击绝不摔落马背，免除任何掳走偷盗",
        "pill_text": "贤者",
        "pill_bg": "#0C4A6E",
        "pill_fg": "#7DD3FC",
        "btn_on_text": "🟢 保护生效中",
        "btn_on_bg": "#0C4A6E",
        "btn_on_fg": "#7DD3FC",
        "btn_on_border": "#0284C7",
        "recommended": True,
        "cheat_id": 13
    },
    {
        "id": "carry_forward_coins",
        "name": "⛵ 跨岛航海·满额金币与物资起步",
        "hotkey_name": "远征",
        "vk": None,
        "tab": "campaign",
        "category": "⛵ 跨岛航海远征与王权神庙直通",
        "desc": "坐船抵达新岛屿开荒时，抵岸瞬间自动携带满包黄金直接起步，告别缺钱痛点",
        "pill_text": "远征",
        "pill_bg": "#422E1A",
        "pill_fg": "#FBBF24",
        "btn_on_text": "🟢 已开启",
        "btn_on_bg": "#163B2B",
        "btn_on_fg": "#4ADE80",
        "btn_on_border": "#22C55E",
        "recommended": True,
        "cheat_id": 14
    },
    {
        "id": "carry_forward_knights",
        "name": "⚔️ 随船侍从骑士满编出征",
        "hotkey_name": "侍从",
        "vk": None,
        "tab": "campaign",
        "category": "⛵ 跨岛航海远征与王权神庙直通",
        "desc": "无视登船名额限制，4名精锐侍从与弓手战力全额继承至新岛，落地即有护卫",
        "pill_text": "侍从",
        "pill_bg": "#4A1D43",
        "pill_fg": "#F472B6",
        "btn_on_text": "🟢 已开启",
        "btn_on_bg": "#163B2B",
        "btn_on_fg": "#4ADE80",
        "btn_on_border": "#22C55E",
        "recommended": False,
        "cheat_id": 15
    },
    {
        "id": "campaign_all_shrines",
        "name": "🏛️ 战役全图祭坛神庙一键直通",
        "hotkey_name": "神庙",
        "vk": None,
        "tab": "campaign",
        "category": "⛵ 跨岛航海远征与王权神庙直通",
        "desc": "免反复消耗珍贵宝石，一键激发全岛祭坛守护神力，弓箭精准/工匠坚固常驻",
        "pill_text": "神庙",
        "pill_bg": "#3B235E",
        "pill_fg": "#C084FC",
        "btn_on_text": "🟢 已开启",
        "btn_on_bg": "#163B2B",
        "btn_on_fg": "#4ADE80",
        "btn_on_border": "#22C55E",
        "recommended": True,
        "cheat_id": 16
    },
    {
        "id": "knight_hyper_armor",
        "name": "🛡️ 攻坚骑士突击无畏霸体护甲",
        "hotkey_name": "骑士",
        "vk": None,
        "tab": "campaign",
        "category": "⛵ 跨岛航海远征与王权神庙直通",
        "desc": "骑士出征爆破传送门时免疫怪潮击退与重锤眩晕，血量坚固不退缩",
        "pill_text": "骑士",
        "pill_bg": "#4C0519",
        "pill_fg": "#FB7185",
        "btn_on_text": "🟢 已开启",
        "btn_on_bg": "#163B2B",
        "btn_on_fg": "#4ADE80",
        "btn_on_border": "#22C55E",
        "recommended": False,
        "cheat_id": 17
    },

    # =========================================================================
    # ⚔️ 分类三：挑战岛特异规则豁免 (5大官方挑战岛专属机制全面覆盖)
    # =========================================================================
    {
        "id": "companion_anti_steal",
        "name": "🐾 随行幼崽与伴生物绝对防盗",
        "hotkey_name": "伴生防盗",
        "vk": None,
        "tab": "challenge",
        "category": "🐾 随行伴生物与坐骑保障 (全挑战岛机动保障)",
        "desc": "贪婪生物完全无法抱走恐怖岛狼崽、失落海岛寻宝猎犬等伴生物，怪物触碰直接穿透！",
        "pill_text": "全岛通用",
        "pill_bg": "#881337",
        "pill_fg": "#FECDD3",
        "btn_on_text": "🔴 免抓锁定中",
        "btn_on_bg": "#881337",
        "btn_on_fg": "#FECDD3",
        "btn_on_border": "#F43F5E",
        "recommended": True,
        "cheat_id": 18
    },
    {
        "id": "challenge_loss_rule_disable",
        "name": "🛡️ 随从离散与伴生物失守败北豁免",
        "hotkey_name": "败北豁免",
        "vk": None,
        "tab": "challenge",
        "category": "🐾 随行伴生物与坐骑保障 (全挑战岛机动保障)",
        "desc": "免除“恐怖岛幼崽被掳直接判负”、“猎犬丢失导致成就失败”等挑战专属惩罚，随从离散绝不判负！",
        "pill_text": "双重保险",
        "pill_bg": "#312E81",
        "pill_fg": "#C7D2FE",
        "btn_on_text": "🔵 豁免生效中",
        "btn_on_bg": "#312E81",
        "btn_on_fg": "#C7D2FE",
        "btn_on_border": "#6366F1",
        "recommended": True,
        "cheat_id": 19
    },
    {
        "id": "mount_skill_no_cd",
        "name": "⚡ 坐骑专属战斗特技零冷却 (特技无需等待)",
        "hotkey_name": "特技无CD",
        "vk": None,
        "tab": "challenge",
        "category": "🐾 随行伴生物与坐骑保障 (全挑战岛机动保障)",
        "desc": "独立于F2奔跑体力！母狼扑杀、狮鹫煽风群退、战马神圣冲锋、火蜥蜴喷火吐息等坐骑战斗主动按键特技零冷却！",
        "pill_text": "特技无CD",
        "pill_bg": "#713F12",
        "pill_fg": "#FDE047",
        "btn_on_text": "🟢 已开启",
        "btn_on_bg": "#163B2B",
        "btn_on_fg": "#4ADE80",
        "btn_on_border": "#22C55E",
        "recommended": True,
        "cheat_id": 20
    },
    {
        "id": "skull_island_timer_freeze",
        "name": "💀 【骷髅岛】沙漏死线倒计时永久冻结",
        "hotkey_name": "骷髅岛",
        "vk": None,
        "tab": "challenge",
        "category": "⌛ 苛刻规则破除与特异机制豁免 (5大官方挑战岛专属)",
        "desc": "沙漏神龛火山倒计时停止流逝，彻底免除限时归零全军覆没的灾厄死线，从容双向推平洞窟！",
        "pill_text": "骷髅岛",
        "pill_bg": "#451A03",
        "pill_fg": "#FBBF24",
        "btn_on_text": "🔒 倒计时冻结",
        "btn_on_bg": "#451A03",
        "btn_on_fg": "#FBBF24",
        "btn_on_border": "#D97706",
        "recommended": True,
        "cheat_id": 21
    },
    {
        "id": "plague_island_infection_immune",
        "name": "🧟 【瘟疫岛】国民免受贪婪生化变异感染",
        "hotkey_name": "瘟疫岛",
        "vk": None,
        "tab": "challenge",
        "category": "⌛ 苛刻规则破除与特异机制豁免 (5大官方挑战岛专属)",
        "desc": "难民、弓手与工匠受怪咬伤抓伤绝不叛变为爬墙丧尸，始终忠诚坚守阵地，杜绝内部瓦解！",
        "pill_text": "瘟疫岛",
        "pill_bg": "#064E3B",
        "pill_fg": "#6EE7B7",
        "btn_on_text": "🟢 免疫生效中",
        "btn_on_bg": "#064E3B",
        "btn_on_fg": "#6EE7B7",
        "btn_on_border": "#10B981",
        "recommended": True,
        "cheat_id": 22
    },
    {
        "id": "trade_routes_express_ferry",
        "name": "⛵ 【贸易商路】双岛商船极速直达与物资满载",
        "hotkey_name": "商路双岛",
        "vk": None,
        "tab": "challenge",
        "category": "⌛ 苛刻规则破除与特异机制豁免 (5大官方挑战岛专属)",
        "desc": "破除两岛割裂困局，摆渡商船免除漫长等待与航行冷却，君主跨岛调度零延时，畅通两岛双线防御！",
        "pill_text": "商路岛",
        "pill_bg": "#1E3A8A",
        "pill_fg": "#93C5FD",
        "btn_on_text": "🟢 航线畅通中",
        "btn_on_bg": "#1E3A8A",
        "btn_on_fg": "#93C5FD",
        "btn_on_border": "#3B82F6",
        "recommended": True,
        "cheat_id": 23
    },
    {
        "id": "lost_islands_full_reveal",
        "name": "🗺️ 【失落海岛】随机迷雾勘测与开荒资源扶持",
        "hotkey_name": "失落海岛",
        "vk": None,
        "tab": "challenge",
        "category": "⌛ 苛刻规则破除与特异机制豁免 (5大官方挑战岛专属)",
        "desc": "驱散每3天轮换随机生成的浓雾阻隔，破除1枚初始金币开局极难困局，神龛隐士与科技直通点亮！",
        "pill_text": "失落岛",
        "pill_bg": "#3730A3",
        "pill_fg": "#C7D2FE",
        "btn_on_text": "🟢 迷雾驱散中",
        "btn_on_bg": "#3730A3",
        "btn_on_fg": "#C7D2FE",
        "btn_on_border": "#6366F1",
        "recommended": True,
        "cheat_id": 24
    }
]

# Boss Type Enum definitions (EnemyType: 5, 6, 8, 9, 10)
BOSS_TYPE_NAMES = {
    5: "巨兽魔王 (Breeder)",
    6: "狂暴巨兽 (KillerBoss)",
    8: "携盗巨兽 (BossWithStealer)",
    9: "铁手套Boss (GauntletBoss)",
    10: "皇冠重锤怪 (Crusher)"
}

# ==============================================================================
# [5 MAJOR CIVILIZATION & DLC THEME TERMINOLOGY MAPPINGS]
# Allows players to seamlessly switch terminology (Medieval, Shogun, Dead Lands, Norse Lands, Call of Olympus)
# ==============================================================================
THEME_TERMINOLOGY = {
    "medieval": {
        "name": "🏰 欧洲经典",
        "short_name": "欧洲经典",
        "ruler": "君主",
        "currency": "金币",
        "gem": "宝石",
        "mount": "战马",
        "worker": "工匠",
        "archer": "弓手",
        "knight": "骑士与侍从",
        "hermit": "贤者隐士",
        "pet": "忠诚猎犬",
        "enemy": "贪婪生物",
        "portal": "传送门",
        "shrine": "祭坛神庙",
        "wall": "城墙",
        "npc_group": "王国 NPC (工匠/弓手)",
        "cheats": {
            "god_mode": ("👑 君主绝对无敌 / 皇冠不落", "免疫一切物理攻击与怪潮围殴，皇冠永不被击落或抢走"),
            "infinite_stamina": ("🐎 坐骑战马无限体力 / 疾跑不疲劳", "取消进食休息冷却，始终保持全速疾驰飞奔状态"),
            "citizens_invulnerable": ("🛡️ 王国子民与出征部队免受伤害攻击", "全岛平民、游侠弓箭手、出征骑士绝对无敌免伤！攻门受击不扣盾、不掉弓、不降级为难民，飞行怪无法掳走"),
            "free_spend": ("💰 免费消费建造 / 金币永不减少", "雇佣难民、升级建筑、工匠砍树、随身大撒币均不扣除金币与宝石"),
            "infinite_money": ("🔒 钱包金币锁定 / 资金无限", "钱包与国库金币数量恒定锁定，消费后永不扣减"),
            "anti_steal_coins": ("🪙 钱包资金锁定 / 永久无限大撒币", "随身钱包金币恒定锁定满载，丢出硬币不减少；可无限向怪群抛洒金币保家卫民，怪物捡拾满意撤退且永不卡怪！"),
            "invulnerable_walls": ("🧱 城墙坚不可摧 / 瞬间满血", "全岛石墙与木墙受怪物攻击不掉血，始终坚挺守护，固若金汤"),
            "super_build": ("🔨 瞬间秒速建造 / 一击砍倒大树", "建筑建造、升级与修复一锤瞬间满进度(100%秒建)，砍树一斧瞬间秒倒！"),
            "never_night": ("☀️ 永恒白昼 / 昼夜时间锁定不入夜", "时间锁定为清晨白天，彻底消除夜间红月与怪潮威胁"),
            "campaign_dog_protect": ("🐕 战役宠物犬·绝对防盗免抓保护", "针对主线二岛解救的猎犬，贪婪怪完全无法扑抓，碰触穿透，永久示警夜袭"),
            "hermit_protect": ("🧙‍♂️ 贤者隐士·免遭绑架摔落保护", "升级终极弩炮/号角的核心贤者，受怪攻击绝不摔落马背，免除任何掳走偷盗"),
            "carry_forward_coins": ("⛵ 跨岛航海·满额金币与物资起步", "坐船抵达新岛屿开荒时，抵岸瞬间自动携带满包黄金直接起步，告别缺钱痛点"),
            "carry_forward_knights": ("⚔️ 随船侍从骑士满编出征", "无视登船名额限制，4名精锐侍从与弓手战力全额继承至新岛，落地即有护卫"),
            "campaign_all_shrines": ("🏛️ 战役全图祭坛神庙一键直通", "免反复消耗珍贵宝石，一键激发全岛祭坛守护神力，弓箭精准/工匠坚固常驻"),
            "knight_hyper_armor": ("🛡️ 攻坚骑士突击无畏霸体护甲", "骑士出征爆破传送门时免疫怪潮击退与重锤眩晕，血量坚固不退缩"),
        }
    },
    "shogun": {
        "name": "⛩️ 幕府时代",
        "short_name": "幕府时代",
        "ruler": "大名",
        "currency": "小判",
        "gem": "勾玉",
        "mount": "神鹿",
        "worker": "职人",
        "archer": "竹弓手",
        "knight": "武士与忍者",
        "hermit": "隐士巫女",
        "pet": "秋田忠犬",
        "enemy": "妖鬼贪婪",
        "portal": "幽冥鸟居",
        "shrine": "神社鸟居",
        "wall": "石垣城垒",
        "npc_group": "幕府 NPC (职人/竹弓手)",
        "cheats": {
            "god_mode": ("👑 大名绝对无敌 / 将盔不落", "免疫一切妖鬼攻击与百鬼夜行，大名将盔永不被击落或夺走"),
            "infinite_stamina": ("🦌 坐骑神鹿无限体力 / 疾走不疲劳", "取消进食休息冷却，乘骑神鹿始终保持疾风奔驰状态"),
            "citizens_invulnerable": ("🛡️ 幕府领民与武士免受伤害攻击", "竹弓手、职人、冲锋武士绝对免伤！受击不掉落工具武器、不降级为浪人，妖物无法掳走"),
            "free_spend": ("💰 免费建造修缮 / 小判永不减少", "招募浪人、修筑城郭、职人伐竹、挥洒小判均不消耗小判与勾玉"),
            "infinite_money": ("🔒 钱袋小判锁定 / 军资无限", "钱袋与天守阁小判数量恒定锁定，招募布防永不扣减"),
            "full_coins": ("🪙 增加小判", "按右侧数量领取一次。"),
            "full_gems": ("💎 增加勾玉", "按右侧数量领取一次。"),
            "anti_steal_coins": ("🪙 钱袋小判锁定 / 永久无限大犒赏", "随身钱袋小判恒定锁定满载，丢出小判不减少；可无限抛洒小判犒赏退敌，妖鬼捡钱满意撤退且永不卡怪！"),
            "invulnerable_walls": ("🧱 石垣城垒坚不可摧 / 瞬间满血", "全境石垣木砦受妖鬼攻击不掉耐久，万夫莫开，固若金汤"),
            "super_build": ("🔨 职人秒速修造 / 一击砍倒竹树", "职人建造、加固与修复一锤瞬间完成(100%秒建)，砍竹一斧秒倒！"),
            "never_night": ("☀️ 永恒白昼 / 消除百鬼夜行", "时间锁定为清晨白昼，彻底消除夜间血月与百鬼夜行威胁"),
            "campaign_dog_protect": ("🐕 幕府秋田犬·绝对防盗免抓保护", "主线解救的秋田犬免受妖鬼扑抓，碰触穿透，忠诚示警百鬼夜行"),
            "hermit_protect": ("🧙‍♂️ 隐士巫女·免遭绑架摔落保护", "唤醒机关道场与防具神殿的隐士巫女，受袭绝不落马，免遭掳走"),
            "carry_forward_coins": ("⛵ 扬帆跨岛·满额小判起步", "乘朱印船抵岸新岛开荒时，落地瞬间自带满袋小判，军资充盈"),
            "carry_forward_knights": ("⚔️ 随船精锐武士满编出征", "无视登船名额限制，4队精锐武士与弓手全额随船开荒护驾"),
            "campaign_all_shrines": ("⛩️ 幕府全境神社鸟居一键直通", "免反复供奉珍贵勾玉，一键激活用兵与匠人神社神力，永久庇佑"),
            "knight_hyper_armor": ("🛡️ 冲锋武士突击无畏霸体护甲", "武士团爆破幽冥鸟居时免疫妖鬼击退与巨锤震慑，坚毅冲锋"),
        }
    },
    "dead_lands": {
        "name": "💀 死亡之地",
        "short_name": "死亡之地",
        "ruler": "密里安",
        "currency": "暗金",
        "gem": "猩红血石",
        "mount": "冥界骏马",
        "worker": "铁匠",
        "archer": "破魔弓手",
        "knight": "圣骑士",
        "hermit": "炼金秘术师",
        "pet": "暗影魔犬",
        "enemy": "恶魔造物",
        "portal": "深渊裂隙",
        "shrine": "恶魔神龛",
        "wall": "黑曜石壁",
        "npc_group": "领地 NPC (铁匠/破魔弓手)",
        "cheats": {
            "god_mode": ("👑 密里安女王绝对无敌 / 宝冠不落", "免疫深渊一切恶魔围攻，支配之冠永不坠落或被怪物掠夺"),
            "infinite_stamina": ("🦇 冥界魔骑无限体力 / 疾驰不疲劳", "冥界坐骑取消魔力疲惫冷却，全程保持最快狂奔移速"),
            "citizens_invulnerable": ("🛡️ 领地子民与圣骑士免受恶魔伤害", "破魔弓手、铁匠、冲锋圣骑免受恶魔撕咬，受击不掉血不掉武器，恶魔无法抓走"),
            "free_spend": ("💰 免费献祭建造 / 暗金永不减少", "雇佣难民、升级要塞、随身献祭均不消耗暗金与猩红血石"),
            "infinite_money": ("🔒 钱包暗金锁定 / 诅咒资金无限", "钱包与暗黑宝库资金恒定锁定，消费后永不减少"),
            "full_coins": ("🪙 增加暗金", "按右侧数量领取一次。"),
            "full_gems": ("💎 增加血石", "按右侧数量领取一次。"),
            "anti_steal_coins": ("🪙 钱包暗金锁定 / 永久无限大撒币", "随身钱包暗金恒定锁定满载，抛洒暗金不减少；可无限向恶魔抛洒暗金买路，魔怪捡拾满意撤回裂隙！"),
            "invulnerable_walls": ("🧱 黑曜石壁坚不可摧 / 瞬间满血", "全岛要塞与黑曜石壁受恶魔围攻不伤丝毫，永恒坚固"),
            "super_build": ("🔨 铁匠秒速炼造 / 一击砍倒枯木", "铁匠筑造要塞一锤瞬间满进度，砍伐深渊枯木一击秒倒！"),
            "never_night": ("☀️ 净化之光 / 终结恶魔之夜", "时间锁定为白天，驱散黑暗迷雾，消除夜间血月与恶魔尸潮"),
            "campaign_dog_protect": ("🐕 暗影魔犬·绝对免受抓捕抢夺", "二岛解救的魔犬免受恶魔擒抱，碰触穿透，永恒在旁嘶鸣示警"),
            "hermit_protect": ("🧙‍♂️ 炼金秘术师·免遭掳走保护", "随行的炼金术士免受怪物打落，永远安坐马背提供魔能升级"),
            "carry_forward_coins": ("⛵ 跨海远征·满额暗金起步", "乘坐幽灵船抵岸新岛屿时，落地自带满包暗金，迅速平推"),
            "carry_forward_knights": ("⚔️ 随船圣骑士破誓者满编出征", "4名顶级圣骑士护卫全额继承至新岛，开局即拥有顶级防线"),
            "campaign_all_shrines": ("🏛️ 全岛恶魔神龛一键直通激活", "无需献祭宝石，一键唤醒全岛秘术神龛，精准与耐久常驻"),
            "knight_hyper_armor": ("🛡️ 攻坚圣骑士突击霸体护甲", "圣骑士出征讨伐深渊传送门时免疫击退重锤，血量刚毅"),
        }
    },
    "norse_lands": {
        "name": "🛡️ 北欧深处",
        "short_name": "北欧深处",
        "ruler": "维京领主",
        "currency": "银币",
        "gem": "卢恩符石",
        "mount": "芬里尔巨狼",
        "worker": "维京木工",
        "archer": "北欧猎手",
        "knight": "狂战士与盾女",
        "hermit": "瓦尔基里神官",
        "pet": "忠诚狼崽",
        "enemy": "荒野怪潮",
        "portal": "巨人之门",
        "shrine": "奥丁图腾",
        "wall": "原木盾垒",
        "npc_group": "维京族人 (木工/猎手)",
        "cheats": {
            "god_mode": ("👑 维京领主绝对无敌 / 战盔不落", "免疫荒野巨怪与怪潮猛击，维京战盔永不坠落或被抢夺"),
            "infinite_stamina": ("🐺 巨狼坐骑无限体力 / 疾跑不疲劳", "芬里尔巨狼坐骑取消耐力衰减，随时全速掠地狂奔"),
            "citizens_invulnerable": ("🛡️ 维京族人与盾女战士免受伤害攻击", "北欧猎手、木工、盾女狂战士攻门受击不掉盾不掉弓，免受伤害，荒怪无法掳走"),
            "free_spend": ("💰 免费拓荒建造 / 银币永不减少", "招募族人、升级盾垒、伐木建船均不消耗银币与卢恩符石"),
            "infinite_money": ("🔒 钱袋银币锁定 / 部落资产无限", "钱袋与宝库银币恒定锁定，消费大撒币永不减少"),
            "full_coins": ("🪙 增加银币", "按右侧数量领取一次。"),
            "full_gems": ("💎 增加符石", "按右侧数量领取一次。"),
            "anti_steal_coins": ("🪙 钱袋银币锁定 / 永久无限大撒币", "随身钱袋维京银币恒定锁定满载，抛洒银币不减少；可无限向荒怪抛洒银币，怪潮捡钱满意撤退！"),
            "invulnerable_walls": ("🧱 原木盾垒坚不可摧 / 瞬间满血", "全岛盾垒与高耸石墙受怪攻击不掉血，坚不可摧"),
            "super_build": ("🔨 木工秒速搭建 / 一击砍倒森林", "维京木工搭建箭塔长屋一锤秒满，砍伐松木一斧秒倒！"),
            "never_night": ("☀️ 极昼暖阳 / 破除严冬暗夜", "时间锁定为白昼极昼，彻底消除北欧寒夜与荒野怪潮袭击"),
            "campaign_dog_protect": ("🐕 忠诚护卫狼·绝对防盗免抓保护", "解救的忠狼免受怪物拖走，碰触穿透，狂吠示警怪潮来袭"),
            "hermit_protect": ("🧙‍♂️ 瓦尔基里神官·免遭掳走保护", "掌握神性科技的瓦尔基里隐士绝不摔落，免除掳走掠夺"),
            "carry_forward_coins": ("⛵ 维京龙头战船·满额银币起步", "驾驭龙头船跨岛出征时，抵岸满袋银币，开荒如履平地"),
            "carry_forward_knights": ("⚔️ 随船狂战士盾女满编出征", "精锐狂战士与盾女战团随船出征，落地即刻结成坚固盾墙"),
            "campaign_all_shrines": ("🏛️ 维京全图奥丁图腾一键直通", "免耗符石，一键激活索尔雷霆与弗蕾亚丰收图腾，战力倍增"),
            "knight_hyper_armor": ("🛡️ 狂战士冲锋不退无畏霸体", "狂战士攻打巨人之门时免疫重击眩晕，血战到底誓不退缩"),
        }
    },
    "call_of_olympus": {
        "name": "⚡ 希腊奥林匹斯",
        "short_name": "奥林匹斯",
        "ruler": "斯巴达王",
        "currency": "德拉克马",
        "gem": "奥林匹斯神晶",
        "mount": "珀伽索斯天马",
        "worker": "希腊石匠",
        "archer": "斯巴达射手",
        "knight": "重装步兵",
        "hermit": "德尔斐先知",
        "pet": "神圣猎犬",
        "enemy": "地狱魔怪",
        "portal": "冥界神门",
        "shrine": "奥林匹斯神殿",
        "wall": "大理石圣墙",
        "npc_group": "城邦子民 (石匠/射手)",
        "cheats": {
            "god_mode": ("👑 斯巴达领主绝对无敌 / 黄金桂冠不落", "免疫地狱魔怪猛袭，神圣黄金桂冠永不被击落或掠走"),
            "infinite_stamina": ("🪽 珀伽索斯天马无限体力 / 飞奔不竭", "天马飞马取消体力消耗，翱翔驰骋永不疲惫"),
            "citizens_invulnerable": ("🛡️ 斯巴达城民与重装方阵免受伤害", "重装射手、石匠、斯巴达战士攻门免受攻击掉落装备，坚不可摧，魔怪无法掠走"),
            "free_spend": ("💰 免费献祭建造 / 德拉克马永不减少", "招募斯巴达战士、筑造大理石殿堂不扣除德拉克马与神晶"),
            "infinite_money": ("🔒 德拉克马金币锁定 / 资金无限", "钱包与神殿金库德拉克马锁定，招兵买马永不扣减"),
            "full_coins": ("🪙 增加德拉克马", "按右侧数量领取一次。"),
            "full_gems": ("💎 增加神晶", "按右侧数量领取一次。"),
            "anti_steal_coins": ("🪙 钱包神币锁定 / 永久无限大撒币", "随身钱包德拉克马恒定锁定满载，抛洒神币不减少；可无限向魔怪抛洒德拉克马，地狱魔物捡拾满意撤退！"),
            "invulnerable_walls": ("🧱 大理石圣墙坚不可摧 / 瞬间满血", "全岛大理石防御工事受击不掉血，坚固如奥林匹斯神山"),
            "super_build": ("🔨 石匠秒速筑造 / 一击砍倒神木", "希腊石匠筑墙造船一锤瞬间满进度，伐木一斧秒倒！"),
            "never_night": ("☀️ 阿波罗神光 / 锁定白昼", "阿波罗圣光普照，时间锁定为清晨白天，消除夜间魔潮入侵"),
            "campaign_dog_protect": ("🐕 刻耳柏洛斯神犬·绝对免受抓捕", "神圣守护犬免遭魔怪扑咬掳走，碰触穿透，长吠警示魔潮"),
            "hermit_protect": ("🧙‍♂️ 德尔斐神谕先知·免遭劫掠保护", "掌握神谕工坊的德尔斐隐士绝不落马，免遭地狱魔物偷盗"),
            "carry_forward_coins": ("⛵ 三列桨战船·满额德拉克马起步", "乘坐希腊三列桨战船抵岸新岛时，随身满额黄金，起步无忧"),
            "carry_forward_knights": ("⚔️ 随船重装方阵勇士满编出征", "精锐重装方阵步兵全编随船出征，抵岸即列阵守卫"),
            "campaign_all_shrines": ("🏛️ 奥林匹斯众神神殿一键直通", "免反复献祭神晶，一键激发宙斯之雷与阿瑞斯之矛神威"),
            "knight_hyper_armor": ("🛡️ 斯巴达勇士突击无畏霸体护甲", "重装战士冲锋爆破冥界神门时免疫击退重击，所向披靡"),
        }
    },
    "pharaoh_lands": {
        "name": "法老之地", "short_name": "法老之地", "ruler": "法老",
        "currency": "金币", "gem": "宝石", "mount": "骆驼", "worker": "工匠",
        "archer": "弓手", "knight": "出征部队", "hermit": "隐士", "pet": "伙伴",
        "enemy": "贪婪生物", "portal": "传送门", "shrine": "神庙", "wall": "城墙",
        "npc_group": "王国 NPC (工匠/弓手)", "cheats": {},
    }
}

# --- Developer Workshop Command Mappings ---
# Unified shortcuts; legacy controls remain visible behind a disabled mask.
for _cheat in CHEATS:
    if _cheat['id'] in ('never_night', 'unlock_debug', 'debug_menu_localize'):
        _cheat.update(deprecated=True, vk=None, hotkey_name='已废弃', pill_text='已废弃', recommended=False)
    elif _cheat['id'] == 'citizens_invulnerable':
        _cheat.update(vk=0x73, hotkey_name='F4', pill_text='F4')
MERGED_MODE_FEATURES = {
    'carry_forward_coins': '通用页的单次领取金币',
    'carry_forward_knights': '未实现且无可靠的无损跨岛入口，撤下空开关',
    'campaign_all_shrines': '开发者工坊的神像解锁与祝福',
    'knight_hyper_armor': '通用页的王国子民免伤；不再承诺额外霸体',
    'challenge_loss_rule_disable': '伙伴防盗；不再伪造挑战胜负规则',
    'plague_island_infection_immune': '通用页的王国子民免伤；独立感染豁免尚未验证',
    'trade_routes_express_ferry': '未实现且同时声称极速与满载，撤下空开关',
    'lost_islands_full_reveal': '小地图、通用金币功能和开发者工坊的迷雾开关',
}
CHEATS = [c for c in CHEATS if c['id'] != 'infinite_money' and c['id'] not in MERGED_MODE_FEATURES]
for _theme in THEME_TERMINOLOGY.values():
    for _key in MERGED_MODE_FEATURES:
        _theme.get('cheats', {}).pop(_key, None)
    _theme.get('cheats', {}).pop('hermit_protect', None)
    _theme.get('cheats', {}).pop('mount_skill_no_cd', None)
    for _key in ('campaign_dog_protect','companion_anti_steal'):
        if _key in _theme.get('cheats', {}):
            _name = _theme['cheats'][_key][0]
            _theme['cheats'][_key] = (_name,'两个专区共用同一开关，阻止贪婪怪抓取猎犬和狼崽；关闭后恢复原生行为。')
for _cheat in CHEATS:
    if _cheat['id'] == 'hermit_protect':
        _cheat.update(name='🧙 隐士免遭贪婪怪绑架', desc='仅阻止贪婪怪拾取本岛实际隐士；君主仍可正常接送隐士。', recommended=False)
    elif _cheat['id'] in ('campaign_dog_protect','companion_anti_steal'):
        _cheat.update(desc='两个专区共用同一开关，阻止贪婪怪抓取猎犬和狼崽；关闭后恢复原生行为。')
        if _cheat['id'] == 'companion_anti_steal':
            _cheat['name'] = '🐾 猎犬与狼崽防盗（与战役页共用）'
    elif _cheat['id'] == 'skull_island_timer_freeze':
        _cheat.update(name='💀 【骷髅岛】沙漏天数停止消耗',
            desc='保留沙漏现有剩余天数，不再随日结扣减；不撤销已经触发的灾变，也不暂停整个昼夜。')
    elif _cheat['id'] == 'mount_skill_no_cd':
        _cheat.update(name='⚡ 坐骑特技免冷却（联动无限体力）',
            desc='开启时同时打开无限体力，取消技能后的额外冷却；保留攻击动作本身。恐怖岛狼原本冷却为零，仍需完成扑咬动作。')
CHEATS.append(dict(id='day_night_pause', name='⏸ 暂停昼夜交替', desc='与开发者工坊的暂停昼夜交替共用同一个开关；保持当前昼夜时刻。',
    hotkey_name='F9', vk=0x78, pill_text='F9', tab='general', category='☀️ 环境战术与开发者控制台', recommended=False, cheat_id=None))
CHEATS.append(dict(id='treasury_link', name='🏦 居民自动存钱 / 钱袋国库互通',
    desc='居民余币入库并留1枚应急；君主钱袋溢出的金币自动存回国库，主动撒币与宝石不动。钱袋不足10枚时分批补给，溢出后自动试补恢复。仅单人且需国库，与无限金币类互斥。',
    hotkey_name='F10', vk=0x79, pill_text='F10', pill_bg='#164E63', pill_fg='#67E8F9',
    tab='general', category='💰 金币与国库 (资源建设)', recommended=False, cheat_id=25))
CHEATS = [cheat for cheat in CHEATS if cheat['id']!='anti_steal_coins']
CAPACITY_CONFLICTS = ('free_spend','treasury_link')
CHEATS.append(dict(id='wallet_capacity', name='👛 钱袋容量无限（按实际余额消费）',
    desc='只保存拾取或赚到的资源，消费正常扣款，以数字余额替代物理钱袋。与免费消费、领取资源、金币保护、国库互通、自动撒币及物理钱袋显示互斥。关闭时将超出容量的金币存入本岛国库，再恢复普通钱袋。',
    hotkey_name='按钮', vk=None, pill_text='容量', pill_bg='#164E63', pill_fg='#67E8F9',
    tab='general', category='💰 金币与国库 (资源建设)', recommended=False, cheat_id=26))
CHEATS.append(dict(id='mouse_pointer', name='🖱 游戏内鼠标指针',
    desc='显示金色像素指针，方便点击游戏内信息；关闭后恢复游戏原指针。无需开启HUD，按Ctrl+M切换。',
    hotkey_name='Ctrl+M', vk=0x4D, modifiers=('ctrl',), pill_text='Ctrl+M', tab='general',
    category='🖱 界面与鼠标', recommended=False, cheat_id=None))

from basic_ui import BasicUI, configs as basic_configs, BASIC_FEATURES, BASIC_ACTIONS
from radial_ui import RadialUI
from advanced_rules_ui import AdvancedRulesUI, integrate_configs as integrate_advanced_configs
from advanced_rules import LABELS as ADVANCED_RULE_LABELS
from basic_actions import MONEY_FEATURES
CHEATS.extend(basic_configs())
CHEATS[:] = integrate_advanced_configs(CHEATS)
apply_number_shortcuts(CHEATS)
for _cheat in CHEATS:
    if _cheat['id']=='wallet_capacity':
        _cheat.update(vk=0x79,modifiers=('ctrl',),hotkey_name='Ctrl+F10',pill_text='Ctrl+F10')

DEVTOOL_COMMAND_MAP = {
    # 👑 时代文明
    "TECH_NONE": (0x00519BE0, 0, 0, "木器原始时代"),
    "TECH_STONE": (0x00519CD0, 0, 0, "石器文明时代"),
    "TECH_IRON": (0x00519AF0, 0, 0, "铁器工业时代"),

    # 🗿 全神像
    "UNLOCK_ALL_STATUES": (0x0051C370, 0, 0, "一键解锁全部神像祝福"),
    "STATUE_ARCHER": (0x0051C640, 0, 0, "弓手神像"),
    "STATUE_WORKER": (0x0051C640, 1, 0, "工匠神像"),
    "STATUE_KNIGHT": (0x0051C640, 2, 0, "骑士神像"),
    "STATUE_FARMER": (0x0051C640, 3, 0, "农夫神像"),
    "STATUE_PIKE": (0x0051C640, 5, 0, "长矛神像"),

    # 🗺️ 版图与神器
    "UNLOCK_ALL_LANDS": (0x0051C540, 0, 0, "一键解锁全岛版图"),
    "ITEM_THOR": (0x007B1D20, 1, 2, "雷神之锤"),
    "ITEM_HEL": (0x007B1D20, 2, 2, "海拉权能"),
    "ITEM_HEIMDAL": (0x007B1D20, 3, 2, "海姆达尔号角"),
    "ITEM_LOKI": (0x007B1D20, 4, 2, "洛基法杖"),

    # 🗡️ 血污英雄
    "RULER_MIRIAM": (0x0051D2C0, 9, 0, "米莉亚姆"),
    "RULER_ZANGETSU": (0x0051D2C0, 6, 0, "东洋斩月"),
    "RULER_GEBEL": (0x0051D2C0, 8, 0, "吉贝尔"),
    "RULER_ALFRED": (0x0051D2C0, 7, 0, "阿尔弗雷德"),

    # 🎬 昼夜与环境导演
    "DIR_DAY_NIGHT_TOGGLE": (0x00515BE0, 0, 0, "昼夜轮转暂停/恢复"),
    "DIR_SKIP_HOUR": (0x0051A020, 0, 0, "跳过1小时"),
    "DIR_SKIP_DAY": (0x00519E90, 1, 0, "推进天数"),
    "DIR_TIMESCALE_ZERO": (0x0051B240, 0, 0, "时间倍率静止"),
    "DIR_CLEAR_ALL_TREES": (0x00515930, 0, 0, "全岛伐木秒清"),
    "DIR_CLEAR_TREES_RADIUS": (0x00515740, 0, 0, "清除君主周围树木"),
    "DIR_MELT_SNOW": (0x0051C160, 0, 0, "触发积雪融化"),
    "DIR_GET_ON_BOAT": (0x00513300, 0, 0, "帆船全员就位立刻出航"),
    "DIR_DEFEAT_GREED_NOW": (0x005164A0, 0, 0, "全图魔物瞬间秒杀"),
    "DIR_RETREAT_ENEMIES": (0x00519600, 0, 0, "驱散魔物全线撤退"),
    "DIR_START_RED_MOON": (0x0051A370, 0, 0, "强制召唤血月突袭"),
    "DIR_ENDLESS_NIGHT": (0x00517320, 0, 0, "锁定永夜模式"),
    "DIR_DESTROY_CLOSEST_PORTAL": (0x00516A90, 0, 0, "摧毁最近传送门"),
    "DIR_DESTROY_ALL_PORTALS": (0x00516910, 0, 0, "瞬间摧毁全岛传送门"),
    "DIR_GOTO_CAVE_AND_BOMB": (0x00513720, 0, 0, "瞬移魔窟并生成炸弹"),
    "DIR_COMPLETE_TUTORIAL": (0x00515200, 0, 0, "瞬间完成新手教程"),

    # 🛡️ 衰败与防线管控
    "DECAY_TOGGLE_OFF": (0x005163B0, 0, 0, "彻底关闭离岛衰败机制"),
    "DECAY_RESET_ORIGINAL": (0x00516120, 0, 0, "恢复默认衰败规则"),
    "WALL_INVULNERABLE": (0x00518670, 0, 0, "全岛城墙永久无敌"),
    "BUILD_ALL_AUTO": (0, 0, 0, "原生全部自动建造（无需工匠）"),
    "SETTLEMENT_AUTOBUILD": (0x005148E0, 0, 0, "领地一键自建防线"),
    "DISTRIBUTE_ARCHERS": (0x00517000, 0, 0, "均衡左右翼弓手守备"),
    "REASSIGN_WORKERS": (0x00519490, 0, 0, "空闲工匠重新分工"),
    "DECAY_ADD_10": (0x00516000, 10, 0, "推进10天衰败"),
    "DECAY_ADD_100": (0x00516000, 100, 0, "推进100天衰败"),
    "DECAY_SUB_10": (0x00516000, 0xFFFFFFF6, 0, "回退10天衰败"),
    "DECAY_SUB_100": (0x00516000, 0xFFFFFF9C, 0, "回退100天衰败"),
    "DECAY_CLEAR_LOSS": (0x00515E20, 0, 0, "清零败战惩罚天数"),
    "DECAY_APPLY": (0x00516040, 0, 0, "执行衰败模拟"),

    # ⏱️ 游戏变速与镜头播控
    "TIME_TOGGLE_PAUSE": (0x0051B7D0, 0, 0, "暂停/恢复游戏播放"),
    "TIME_INCREMENT": (0x0051B0E0, 0, 0, "向前快进 (加速时间流速)"),
    "TIME_DECREMENT": (0x0051AF80, 0, 0, "向后放慢 (减速慢放时间)"),
    "TIME_RESET_NORMAL": (0x0051B240, 1, 0, "恢复 1.0x 正常流速"),
    "CAM_MOVE_FAST_LEFT": (0x00514B10, -10.0, 0, "镜头平移快退"),
    "CAM_MOVE_SLOW_LEFT": (0x00514B10, -1.0, 0, "镜头平移慢退"),
    "CAM_MOVE_SLOW_RIGHT": (0x00514B10, 1.0, 0, "镜头平移慢进"),
    "CAM_MOVE_FAST_RIGHT": (0x00514B10, 10.0, 0, "镜头平移快进"),
    "CAM_CHANGE_SPEED": (0x00514E30, 1.0, 0, "提高镜头运镜速度"),
    "CAM_UNLOCK_FREE": (0x0051C5B0, 0, 0, "自由解锁视角漫游"),
    "CAM_LOCK_PLAYER": (0x005189B0, 0, 0, "视角吸附回君主"),
    "CAM_WARP_PLAYER_HERE": (0x0051A7B0, 0, 0, "瞬移君主至当前镜头视口"),
    "CAM_ZOOM_WIDE": (0x0051D3C0, -1, 0, "拉远一级视角"),
    "CAM_MERGE_CAMS": (0x00518BD0, 0, 0, "动态合并分屏镜头"),

    # 👁️ 透视照明与规则总闸
    "VIS_BRIGHT_FOREST": (0x00514850, 0, 0, "森林环境全域照明"),
    "VIS_DISABLE_FOG": (0x00516F60, 0, 0, "驱散全局战争迷雾"),
    "VIS_HIGHLIGHTS": (0x00518290, 0, 0, "高亮全岛可投币目标"),
    "VIS_COINBAG_TOGGLE": (0x005180C0, 0, 0, "显示/隐藏左上角钱袋"),
    "VIS_DAY_COUNTER_TOGGLE": (0x00516F00, 0, 0, "显示/隐藏顶部天数横幅"),
    "SYS_SHOW_FPS": (0x00519E30, 0, 0, "显示原生FPS性能仪表盘"),
    "RULE_SPAWNING_TOGGLE": (0x0051A310, 0, 0, "彻底关闭/开启魔物刷新"),
    "RULE_AUTO_DROP_COINS": (0x005198A0, 0, 0, "自动持续撒币模式"),
    "RULE_TAXES_TOGGLE": (0x0051BBD0, 0, 0, "启用/禁用金币税收机制"),
    "RULE_RANDOM_LOOK": (0x00519320, 0, 0, "随机君主外观与坐骑"),
    "RULE_NEXT_RULER": (0x00518CA0, 0, 0, "轮换下一个可用已解锁君主"),
    "RULE_ITEM_OF_POWER": (0x00518F20, 0, 0, "切换君主可用神器"),
    "DIR_DESTROY_CAVE_NOW": (0x00516A30, 0, 0, "直接轰塌最近悬崖魔窟"),
    "DIR_DESTROY_NON_CAVE_PORTALS": (0x00516780, 0, 0, "仅消灭全图非魔窟常规门"),

    # ⚡ 奥林匹斯的召唤
    "OLY_CONSTRUCT_HORSE": (0x00515250, 0, 0, "直接拼装特洛伊木马"),
    "OLY_SUMMON_HORSE_PARTS": (0x0051A550, 0, 0, "召来木马轮子和冠饰"),
    "OLY_STUN_SNEK": (0x0051A410, 0, 0, "击晕九头巨蛇"),
    "OLY_SUBMERGE_SNEK": (0x0051A4B0, 0, 0, "迫使九头大蛇潜水"),
    "OLY_DEFEAT_SNEK": (0x005165D0, 0, 0, "秒杀九头巨蛇首领"),
    "OLY_ASCEND_OLYMPUS": (0x00514520, 0, 0, "穿梭登顶奥林匹斯圣山"),
    "OLY_DESCEND_OLYMPUS": (0x005166E0, 0, 0, "离开走下奥林匹斯圣山"),
    "OLY_FREE_PERSEPHONE": (0x00516E00, 0, 0, "粉碎冥后珀耳塞福涅囚笼"),
    "OLY_SPAWN_FLEET": (0x0051A0D0, 0, 0, "召唤希腊皇家远征军舰队"),
    "OLY_SPAWN_BOAT_WORKERS": (0x0051FDB0, 0, 0, "备船并调集工匠"),
    "OLY_PARTY_HAT": (0x00561490, 2, 1, "戴上周年派对帽"),
}

TELEPORT_TARGETS = {
    'CAMPFIRE': {"name": '主基地营火', "location": 1},
    'BEGGAR CAMP': {"name": '流民乞丐营地', "location": 11},
    'HERMIT CABIN': {"name": '贤者隐士木屋', "location": 2},
    'DOG SPAWN': {"name": '忠犬受困点', "location": 10},
    'PLAYER CARGO': {"name": '货运船骸零件', "location": 31},
    'LEFT BORDER': {"name": '西侧前沿哨卡', "location": 19},
    'RIGHT BORDER': {"name": '东侧前沿哨卡', "location": 20},
    'LEFTMOST PORTAL': {"name": '最左侧传送门', "location": 17},
    'RIGHTMOST PORTAL': {"name": '最右侧传送门', "location": 18},
    'LEFT BEACH': {"name": '西侧尽头海滩', "location": 26},
    'RIGHT BEACH': {"name": '东侧尽头海滩', "location": 27},
    'QUARRY': {"name": '石器采石神殿', "location": 13},
    'IRON MINE': {"name": '铁器冶炼神殿', "location": 14},
    'PIKE SHOP LEFT': {"name": '西侧长矛工坊', "location": 21},
    'PIKE SHOP RIGHT': {"name": '东侧长矛工坊', "location": 22},
    'SHIELD SHOP RIGHT': {"name": '东侧盾牌工坊', "location": 33},
    'WORKSHOP LEFT': {"name": '西侧投石车厂', "location": 23},
    'WORKSHOP RIGHT': {"name": '东侧投石车厂', "location": 24},
    'FORGE': {"name": '皇家铁匠锻造铺', "location": 8},
    'STATUE': {"name": '当面神像祭坛', "location": 3},
    'TIME STATUE': {"name": '时间沙漏神像', "location": 4},
    'RULER SHRINE': {"name": '君主圣坛祭拜', "location": 6},
    'STEED SPAWN': {"name": '野生坐骑刷新点', "location": 15},
    'LIGHTHOUSE': {"name": '海港皇家灯塔', "location": 7},
    'RULER PUZZLE': {"name": '君主解谜机关', "location": 25},
    'BOAR CAMP': {"name": '巨型野猪林营', "location": 9},
    'PORTALS': {"name": '传送门入口', "location": 29},
    'QUEST': {"name": 'DLC主线神庙', "location": 30},
}

# --- Memory Trainer Engine ---
# --- Memory Trainer Engine (Native Core Backend) ---
class ProcessHooker:
    def __init__(self, process_name="KingdomTwoCrowns.exe", module_name="GameAssembly.dll"):
        from crownwatch_plugins import PluginHost
        from gameplay_plugins import GameplayPlugins
        from official_rules import OfficialRules
        self.adaptation_history = AdaptationHistory(data_directory())
        self.fingerprint_collector = FingerprintCollector(data_directory(), recovery_history=self.adaptation_history)
        self.official_rules = OfficialRules(data_directory())
        self.plugin_host = PluginHost(data_directory())
        self.gameplay_plugins = GameplayPlugins(self.plugin_host)
        self._official_camp = None
        self.fingerprint_report = None
        self.game_bindings = BASE_BINDINGS
        self.fingerprint_process_detected = False
        self._fingerprint_block_key = None
        self._fingerprint_retry_at = 0.0
        self._process_generation = 0
        self.process_name = process_name
        self.module_name = module_name
        self.pid = None
        self._process_identity = None
        self.h_process = None
        self.module_base = None
        self._workshop_lock = threading.RLock()
        self.monarch_speed_multiplier = 1.0
        self.npc_speed_multiplier = 1.0
        self.steed_base_speeds = {}
        self.wall_records = {}
        self._wall_hud_layouts = {}
        self.latest_breach = None
        self.access_denied = False
        self._wallet_audit = WalletAudit(self, debug_logger)
        self._runtime_diagnostics = RuntimeDiagnostics(logger=debug_logger)

        # Bind Native C++ Core Engine
        core_path = _find_trainer_core_dll()
        if not core_path:
            raise RuntimeError("【核心故障】未找到 native 核心引擎 trainer_core.dll，无法启动！")
        self.core = ctypes.CDLL(core_path)
        from native_components import core_capabilities
        self._core_capabilities = core_capabilities(self.core)
        debug_logger.info('[CORE_COMPONENTS] %s', json.dumps(self._core_capabilities,sort_keys=True))
        self._setup_core_signatures()

    def _setup_core_signatures(self):
        self.core.Core_Attach.argtypes = [ctypes.c_ulong]
        self.core.Core_Attach.restype = ctypes.c_int
        if hasattr(self.core, 'Core_AttachWithLayout'):
            self.core.Core_AttachWithLayout.argtypes = [ctypes.c_ulong, ctypes.c_int]
            self.core.Core_AttachWithLayout.restype = ctypes.c_int

        self.core.Core_Detach.argtypes = []
        self.core.Core_Detach.restype = None

        self.core.Core_IsAttached.argtypes = []
        self.core.Core_IsAttached.restype = ctypes.c_int

        self.core.Core_SetCheat.argtypes = [ctypes.c_int, ctypes.c_int]
        self.core.Core_SetCheat.restype = ctypes.c_int
        self.core.Core_GetHookValidation.argtypes = [ctypes.c_int]
        self.core.Core_GetHookValidation.restype = ctypes.c_int
        self.core.Core_GetHookMatchCount.argtypes = [ctypes.c_int]
        self.core.Core_GetHookMatchCount.restype = ctypes.c_int
        self.core.Core_GetAttachScanMs.restype = ctypes.c_double
        self.core.Core_GetAttachScanReadCount.restype = ctypes.c_int
        self.core.Core_IsProcessAlive.restype = ctypes.c_int
        if hasattr(self.core, 'Core_Game251Switch'):
            self.core.Core_Game251Switch.argtypes = [ctypes.c_int, ctypes.c_int]
            self.core.Core_Game251Switch.restype = ctypes.c_int
        if hasattr(self.core, 'Core_Game251ClockRate'):
            self.core.Core_Game251ClockRate.argtypes = [ctypes.c_int, ctypes.POINTER(ctypes.c_float)]
            self.core.Core_Game251ClockRate.restype = ctypes.c_int
        if hasattr(self.core, 'Core_Game251MountCooldown'):
            self.core.Core_Game251MountCooldown.argtypes = [ctypes.c_int]
            self.core.Core_Game251MountCooldown.restype = ctypes.c_int
        if hasattr(self.core, 'Core_Game251ArcherSpacing'):
            self.core.Core_Game251ArcherSpacing.argtypes = [ctypes.c_int]
            self.core.Core_Game251ArcherSpacing.restype = ctypes.c_int
        if hasattr(self.core, 'Core_Game251CampRate'):
            self.core.Core_Game251CampRate.argtypes = [ctypes.c_int]
            self.core.Core_Game251CampRate.restype = ctypes.c_int

        self.core.Core_GetCheat.argtypes = [ctypes.c_int]
        self.core.Core_GetCheat.restype = ctypes.c_int

        self.core.Core_SetSpeed.argtypes = [ctypes.c_float]
        self.core.Core_SetSpeed.restype = ctypes.c_int

        if hasattr(self.core, 'Core_SetMonarchSpeed'):
            self.core.Core_SetMonarchSpeed.argtypes = [ctypes.c_float]
            self.core.Core_SetMonarchSpeed.restype = ctypes.c_int
        if hasattr(self.core, 'Core_SetPluginMountSpeed'):
            self.core.Core_SetPluginMountSpeed.argtypes = [ctypes.c_size_t] * 4 + [ctypes.c_float]
            self.core.Core_SetPluginMountSpeed.restype = ctypes.c_int
            self.core.Core_ClearPluginMountSpeed.argtypes = []
            self.core.Core_ClearPluginMountSpeed.restype = ctypes.c_int

        if hasattr(self.core, 'Core_SetNpcSpeed'):
            self.core.Core_SetNpcSpeed.argtypes = [ctypes.c_float]
            self.core.Core_SetNpcSpeed.restype = ctypes.c_int

        self.core.Core_MaintainHooks.argtypes = []
        self.core.Core_MaintainHooks.restype = None

        self.core.Core_ReadProcessMem.argtypes = [ctypes.c_uint64, ctypes.c_void_p, ctypes.c_size_t]
        self.core.Core_ReadProcessMem.restype = ctypes.c_int

        self.core.Core_WriteProcessMem.argtypes = [ctypes.c_uint64, ctypes.c_void_p, ctypes.c_size_t]
        self.core.Core_WriteProcessMem.restype = ctypes.c_int

        self.core.Core_ReadPtr.argtypes = [ctypes.c_uint64]
        self.core.Core_ReadPtr.restype = ctypes.c_uint64

        self.core.Core_ReadFloat.argtypes = [ctypes.c_uint64]
        self.core.Core_ReadFloat.restype = ctypes.c_float

        self.core.Core_ReadInt.argtypes = [ctypes.c_uint64]
        self.core.Core_ReadInt.restype = ctypes.c_int

        self.core.Core_ReadByte.argtypes = [ctypes.c_uint64]
        self.core.Core_ReadByte.restype = ctypes.c_uint8

        self.core.Core_WriteFloat.argtypes = [ctypes.c_uint64, ctypes.c_float]
        self.core.Core_WriteFloat.restype = ctypes.c_int

        self.core.Core_WriteInt.argtypes = [ctypes.c_uint64, ctypes.c_int]
        self.core.Core_WriteInt.restype = ctypes.c_int

        self.core.Core_WriteByte.argtypes = [ctypes.c_uint64, ctypes.c_uint8]
        self.core.Core_WriteByte.restype = ctypes.c_int

        self.core.Core_GetManagersPtr.argtypes = []
        self.core.Core_GetManagersPtr.restype = ctypes.c_uint64

        self.core.Core_GetWallClassPtr.argtypes = []
        self.core.Core_GetWallClassPtr.restype = ctypes.c_uint64

        self.core.Core_GetModuleBase.argtypes = []
        self.core.Core_GetModuleBase.restype = ctypes.c_uint64

        self.core.Core_GetProcessHandle.argtypes = []
        self.core.Core_GetProcessHandle.restype = wintypes.HANDLE

        self.core.Core_PatchFile.argtypes = [ctypes.c_wchar_p, ctypes.c_float]
        self.core.Core_PatchFile.restype = ctypes.c_int

        self.core.Core_GetStatus.argtypes = [ctypes.c_char_p, ctypes.c_int]
        self.core.Core_GetStatus.restype = None

        if hasattr(self.core, 'Core_ToggleDebugMenu'):
            self.core.Core_ToggleDebugMenu.argtypes = [ctypes.c_int]
            self.core.Core_ToggleDebugMenu.restype = ctypes.c_int

        if hasattr(self.core, 'Core_LocalizeDebugMenu'):
            self.core.Core_LocalizeDebugMenu.argtypes = [ctypes.c_int]
            self.core.Core_LocalizeDebugMenu.restype = ctypes.c_int

        if hasattr(self.core, 'Core_IsGameInPlay'):
            self.core.Core_IsGameInPlay.argtypes = []
            self.core.Core_IsGameInPlay.restype = ctypes.c_int

        if hasattr(self.core, 'Core_CallMainThreadMethod'):
            self.core.Core_CallMainThreadMethod.argtypes = [ctypes.c_uint64, ctypes.c_uint64, ctypes.c_int]
            self.core.Core_CallMainThreadMethod.restype = ctypes.c_int

        if hasattr(self.core, 'Core_CallMainThreadMethod2'):
            self.core.Core_CallMainThreadMethod2.argtypes = [ctypes.c_uint64, ctypes.c_uint64, ctypes.c_uint64, ctypes.c_int]
            self.core.Core_CallMainThreadMethod2.restype = ctypes.c_int

        if hasattr(self.core, 'Core_CallMainThreadPtr'):
            self.core.Core_CallMainThreadPtr.argtypes = [ctypes.c_uint64, ctypes.c_uint64, ctypes.c_int]
            self.core.Core_CallMainThreadPtr.restype = ctypes.c_uint64

        if hasattr(self.core,'Core_GetErrorEvent'):
            self.core.Core_GetErrorEvent.argtypes=[ctypes.c_int,ctypes.c_char_p,ctypes.c_int,
                ctypes.POINTER(wintypes.DWORD),ctypes.POINTER(ctypes.c_int)]
            self.core.Core_GetErrorEvent.restype=ctypes.c_uint64
        if hasattr(self.core, 'Core_GetLastError'):
            self.core.Core_GetLastError.argtypes = []
            self.core.Core_GetLastError.restype = ctypes.c_char_p

        if hasattr(self.core, 'Core_TeleportMonarch'):
            self.core.Core_TeleportMonarch.argtypes = [ctypes.c_float, ctypes.c_float]
            self.core.Core_TeleportMonarch.restype = ctypes.c_int
        if hasattr(self.core, 'Core_QueryLandmark'):
            self.core.Core_QueryLandmark.argtypes = [ctypes.c_int, ctypes.POINTER(ctypes.c_float)]
            self.core.Core_QueryLandmark.restype = ctypes.c_int
        if hasattr(self.core, 'Core_TeleportLandmark'):
            self.core.Core_TeleportLandmark.argtypes = [ctypes.c_int]
            self.core.Core_TeleportLandmark.restype = ctypes.c_int

        if hasattr(self.core, 'Core_ResetMonarchToCampfire'):
            self.core.Core_ResetMonarchToCampfire.argtypes = []
            self.core.Core_ResetMonarchToCampfire.restype = ctypes.c_int

    def is_attached(self):
        return bool(self.h_process and self.pid and getattr(self, "core", None) and self.core.Core_IsAttached())

    def is_game_in_play(self):
        if hasattr(self, "core") and hasattr(self.core, 'Core_IsGameInPlay'):
            try:
                if self.core.Core_IsGameInPlay():
                    return True
            except Exception:
                pass
        return self.is_gameplay_ready()

    def toggle_debug_menu(self, state=-1):
        if hasattr(self.core, 'Core_ToggleDebugMenu'):
            return bool(self.core.Core_ToggleDebugMenu(state))
        return False

    def localize_debug_menu(self, enable=True):
        if hasattr(self.core, 'Core_LocalizeDebugMenu'):
            return self.core.Core_LocalizeDebugMenu(1 if enable else 0)
        return 0

    def get_debug_menu_state(self):
        if hasattr(self.core, 'Core_GetDebugMenuState'):
            return int(self.core.Core_GetDebugMenuState())
        return 0

    def call_main_thread_method(self, func_rva, arg=0, call_type=0):
        if hasattr(self.core, 'Core_CallMainThreadMethod'):
            return int(self.core.Core_CallMainThreadMethod(ctypes.c_uint64(func_rva), ctypes.c_uint64(arg), ctypes.c_int(call_type)))
        return 0

    def call_main_thread_method2(self, func_rva, arg1=0, arg2=0, call_type=2):
        if hasattr(self, "core") and hasattr(self.core, 'Core_CallMainThreadMethod2'):
            return int(self.core.Core_CallMainThreadMethod2(ctypes.c_uint64(func_rva), ctypes.c_uint64(arg1), ctypes.c_uint64(arg2), ctypes.c_int(call_type)))
        return 0

    def call_main_thread_ptr(self, func_rva, arg=0, call_type=1):
        if hasattr(self, "core") and hasattr(self.core, 'Core_CallMainThreadPtr'):
            return int(self.core.Core_CallMainThreadPtr(ctypes.c_uint64(func_rva), ctypes.c_uint64(arg), ctypes.c_int(call_type)))
        return 0

    def find_process(self):
        snap = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
        if snap in (None,0,-1,ctypes.c_void_p(-1).value):
            return None
        pe = PROCESSENTRY32W()
        pe.dwSize = ctypes.sizeof(PROCESSENTRY32W)
        found_pid = None
        try:
            if kernel32.Process32FirstW(snap, ctypes.byref(pe)):
                while True:
                    if pe.szExeFile.lower() == self.process_name.lower():
                        found_pid = pe.th32ProcessID
                        break
                    if not kernel32.Process32NextW(snap, ctypes.byref(pe)):
                        break
        finally:
            kernel32.CloseHandle(snap)
        return found_pid

    @connection_locked
    def attach(self):
        if not getattr(self, 'engine_allowed', lambda: True)():
            return False
        pid = self.find_process()
        record_diagnostic_event(self,'process_detected',pid)
        self.fingerprint_process_detected = bool(pid)
        if pid != getattr(self, '_attach_denied_pid', None):
            self._attach_denied_pid = None
        if not pid:
            self.detach(diagnostic_reason='process_not_detected')
            return False
        generation=getattr(self,'_process_generation',0)
        if not getattr(self, 'engine_claim', lambda pid: True)(pid):
            record_diagnostic_event(self,'connection_check',pid,generation,'engine_ownership','busy')
            return False
        if self.pid == pid and self.core.Core_IsAttached() and self.core.Core_IsProcessAlive():
            return True

        if pid == getattr(self, '_attach_retry_pid', None) and time.monotonic() < getattr(self, '_attach_retry_at', 0):
            return False
        self.detach(diagnostic_reason='reattach_preparation')
        self._attach_denied_pid = None
        generation=getattr(self,'_process_generation',0)
        # Preflight hashes run in the existing connection worker, never the GUI thread.
        official = getattr(self, 'official_rules', None)
        plan = None
        phase='process_image'
        try:
            directory = process_directory(pid)
            phase='file_fingerprint'
            report = self.fingerprint_collector.collect(directory)
            if official is not None and report['compatibility'].get('rule_set') != GAME251_HUD_RULES:
                try:
                    plan = official.prepare_connection(directory, report)
                except OSError:
                    debug_logger.warning('[OFFICIAL_RULES_READ_FAILED]', exc_info=True)
                if plan is not None:
                    report = plan.report
            self.fingerprint_report = report
            compatibility = report['compatibility']
            rule_set = compatibility.get('rule_set')
            if rule_set not in (SUPPORTED_GAME_RULES, GAME251_HUD_RULES):
                record_diagnostic_event(self,'connection_check',pid,generation,phase,'build_unverified',report)
                if plan is not None and plan.revision == 0:
                    self._settle_official_rule(official, plan, True, '已恢复原有规则。')
                key = (pid, str(report['files']))
                if key != self._fingerprint_block_key:
                    self._fingerprint_block_key = key
                    debug_logger.warning('[BUILD_UNVERIFIED] %s', compatibility['message'])
                    getattr(self, 'compatibility_notice', lambda message: None)(compatibility['message'])
                self._attach_retry_pid, self._attach_retry_at = pid, time.monotonic() + 5
                return False
            phase='binding_selection'
            history = getattr(self, 'adaptation_history', None)
            checked_choice = history.selection_for(report) if history is not None and rule_set == SUPPORTED_GAME_RULES else None
            family = compatibility.get('binding_family')
            if checked_choice is not None:
                compatibility['rule_selection'] = checked_choice
                family = checked_choice['family']
            bindings = bindings_for(family)
            if compatibility.get('partial_write') and not hasattr(self.core, 'Core_Game251Switch'):
                bindings = GameBindings(bindings.id, bindings.hud, None)
                compatibility.update(hud_only=True, partial_write=False, write_profile=None,
                                     write_controls=[], message=HUD_ONLY_NOTICE)
        except Exception as error:
            code=getattr(error,'winerror',None) or getattr(error,'errno',None)
            record_diagnostic_event(self,'connection_check',pid,generation,phase,'read_failed',None,code)
            report = {'compatibility': {'verified': False, 'message': '未能读取游戏指纹。请检查游戏目录并重试。'},
                      'feature_checks': {'status': 'not_connected'}}
            self.fingerprint_report = report
            debug_logger.warning('[BUILD_QUERY_FAILED] error_code=%s',getattr(error,'winerror',None) or getattr(error,'errno',None),exc_info=True)
            self._attach_retry_pid, self._attach_retry_at = pid, time.monotonic() + 5
            return False
        if bindings.native_attach_layout:
            attach = getattr(self.core, 'Core_AttachWithLayout', None)
            if attach is None:
                record_diagnostic_event(self,'connection_check',pid,generation,'core_attach','missing_core_entry',report)
                report['attach_error'] = '当前核心缺少游戏构建连接接口'
                self._settle_official_rule(official, plan, False, report['attach_error'])
                self._attach_retry_pid, self._attach_retry_at = pid, time.monotonic() + 5
                return False
            ok = attach(pid, bindings.native_attach_layout)
        else:
            ok = self.core.Core_Attach(pid)
        if not ok:
            from compatibility_checks import ERROR_ACCESS_DENIED, open_process_error
            report['attach_error'] = self.get_core_status()
            error_code = open_process_error(report['attach_error'])
            retry_seconds = 5
            if error_code == ERROR_ACCESS_DENIED:
                self._attach_denied_pid = pid
                retry_seconds = 15
            else:
                self._settle_official_rule(official, plan, False, '核心未能按这份规则连接。')
            self._attach_retry_pid, self._attach_retry_at = pid, time.monotonic() + retry_seconds
            debug_logger.warning('[ATTACH_FAILED] %s; retry_in=%ss', report['attach_error'], retry_seconds)
            record_diagnostic_event(self,'attach_failed',pid,report['attach_error'],getattr(self,'_process_generation',0))
            record_diagnostic_event(self,'connection_check',pid,generation,'core_attach','failed',report,error_code)
            return False
        self.h_process = self.core.Core_GetProcessHandle()
        self.module_base = self.core.Core_GetModuleBase()
        if plan is not None:
            from official_rules import LIVE_MISMATCH, validate_live_camp
            if not validate_live_camp(plan, self.module_base, self.read_mem):
                record_diagnostic_event(self,'connection_check',pid,generation,'live_rule_validation','failed',report)
                report['attach_error'] = LIVE_MISMATCH
                self._settle_official_rule(official, plan, False, LIVE_MISMATCH)
                self.core.Core_Detach()
                self.h_process = self.module_base = 0
                self._attach_retry_pid, self._attach_retry_at = pid, time.monotonic() + 5
                return False
            self._settle_official_rule(official, plan, True)
        self._official_camp = plan.camp if plan is not None else None
        self._attach_retry_pid = None
        self.game_bindings = bindings
        self.monarch_speed_multiplier=self.npc_speed_multiplier=1.0

        if not bindings.classic_writes:
            report['feature_checks'] = {'status': 'hud_only' if bindings.hud_only else 'partial_write',
                                        'note': compatibility['message']}
        else:
            try: report['feature_checks'] = check_features(self.core)
            except Exception: report['feature_checks'] = {'status': 'check_failed', 'note': '检测失败，仅提醒，不拦截使用'}
        self.pid = pid
        self._process_identity = process_identity(pid)
        st = self.get_core_status()
        debug_logger.info(f"[{STAGE_GAME_CONNECTED}] 已连接到游戏进程 (PID: {pid})")
        debug_logger.info(f"[{STAGE_METADATA_VERIFIED}] {st}")
        record_lifecycle(self,'connected',st,report.get('game_version'))
        record_diagnostic_event(self,'connection_check',pid,generation,'connected','confirmed',report)
        debug_logger.info('[BUILD] %s; companion=actual-droppable; skills=stamina-linked; map=four-modes; zoom=1-8',BUILD_ID)
        self.audit_wallet('connected', force=True)
        # Native automatic construction is an independent workshop switch.
        return True

    @staticmethod
    def _settle_official_rule(store, plan, okay, detail=''):
        if store is not None and plan is not None:
            try:
                store.settle(plan, okay, detail)
            except OSError:
                debug_logger.warning('[OFFICIAL_RULES_SAVE_FAILED]', exc_info=True)

    def clear_scene_caches(self, reason):
        """Only invoked at existing lifecycle events; no reads or writes to game memory."""
        self.steed_base_speeds.clear()
        self.wall_records.clear()
        self._wall_hud_layouts.clear()
        self.latest_breach = None
        self._scene_banker = 0
        self._role_cache = {}
        self._npc_component_roles = {}
        self._npc_snapshot = None
        self._npc_diagnostics = None
        self._enemy_metadata = {}
        self._enemy_frame_snapshot = None
        self._enemy_wave_layout = None
        self._story_boss_roster = None
        self._pharaoh_cave_names = CaveNames()
        self._role_cache_time = 0
        self._hud_stats_cache = None
        self._hud_banker_reader = BankerHudReader()
        self._kingdom_information = None
        rules=getattr(self,'_advanced_rules',None)
        if rules:rules.clear_scene()
        self._hud_scene_key = None
        self._navigation = None
        self._scene_generation = getattr(self, '_scene_generation', 0) + 1
        runtime = getattr(self, '_workshop_runtime', None)
        if runtime: runtime.invalidate_scene()
        link = getattr(self, '_treasury_link', None)
        if link:
            link.scene = None
            link.bank = link.bank_native = 0
            link.next_tick = link.retry_at = link.recovery_until = 0
            link.overflow_blocked = False
            link.empty_since = None
        debug_logger.info('[SCENE_INVALIDATED] generation=%s reason=%s', self._scene_generation, reason)
        record_diagnostic_event(self,'scene_invalidated',reason,self._scene_generation)

    @connection_locked
    def detach(self,keep_rules=(),diagnostic_reason='requested_detach'):
        from diagnostic_incidents import record_process_end
        self._advanced_close_errors=[];self._basic_close_errors=[]
        def cleanup(stage,operation):
            try:
                result=operation()
                if stage=='STAMINA' and result is False:
                    self._advanced_close_errors.append('无限体力关闭尚未确认')
                elif stage in ('CLOUDS','BASIC','RULES','BANKER','FOREST','WORKSHOP_PLAY','MANAGEMENT') and result is False:
                    self._advanced_close_errors.append(stage+'关闭尚未确认')
            except Exception as error:
                if stage in ('STAMINA','CLOUDS','BASIC','RULES','BANKER','FOREST','WORKSHOP_PLAY','MANAGEMENT'):
                    self._advanced_close_errors.append(str(error))
                debug_logger.exception('[DETACH_%s]',stage)
        cleanup('PROCESS_EVIDENCE',lambda:record_process_end(self,diagnostic_reason))
        was_attached=self.core.Core_IsAttached()
        if was_attached:
            plugins = getattr(self, 'gameplay_plugins', None)
            if plugins is not None:
                cleanup('GAMEPLAY_PLUGINS', lambda: plugins.before_detach(self))
            mount=getattr(self,'_mount_cooldown',None)
            if mount:cleanup('RULES',mount.close)
            if getattr(self,'_native_stamina_owned',False):cleanup('STAMINA',lambda:self.set_cheat(1,False))
            runtime=getattr(self,'_workshop_runtime',None)
            clouds=getattr(runtime,'_cloud_visibility',None)
            if clouds:cleanup('CLOUDS',clouds.close)
            forest=getattr(runtime,'_forest_construction',None)
            if forest:cleanup('FOREST',forest.close)
            play=getattr(runtime,'_play_controls',None)
            if play:cleanup('WORKSHOP_PLAY',play.close)
            basic=getattr(self,'_basic_actions',None)
            if basic:cleanup('BASIC',basic.clear)
            rules=getattr(self,'_advanced_rules',None)
            self._advanced_close_errors.extend(getattr(self,'_basic_close_errors',()))
            if rules:cleanup('RULES',lambda:rules.close(exclude=keep_rules) if keep_rules else rules.close())
            management=getattr(self,'_island_management',None)
            if management and self.core.Core_IsProcessAlive():cleanup('MANAGEMENT',management.close)
            cleanup('WALLET_AUDIT',lambda:self.audit_wallet('disconnecting',force=True))
            banker_gate=getattr(self,'_banker_capacity',None)
            if banker_gate:cleanup('BANKER',banker_gate.close)
            if self._advanced_close_errors and self.core.Core_IsProcessAlive():
                raise RuntimeError('连接清理尚未确认：'+'；'.join(self._advanced_close_errors))
            self.core.Core_Detach()
            if self.core.Core_IsAttached():raise RuntimeError('Core did not detach')
            if plugins is not None:
                plugins.clear()
            debug_logger.info('[%s] disconnected',STAGE_GAME_DISCONNECTED)
        self.pid=None;self.h_process=None;self.module_base=None;self._process_identity=None
        self.game_bindings = BASE_BINDINGS
        self._enabled_workshop_switches=set()
        cleanup('LIFECYCLE',lambda:record_lifecycle(self,'disconnected',reason=diagnostic_reason,was_attached=bool(was_attached)))
        if was_attached or getattr(self,'_hud_scene_key',None) is not None:
            cleanup('SCENE_CACHES',lambda:self.clear_scene_caches('disconnect'))
            self._process_generation=getattr(self,'_process_generation',0)+1
            self._workshop_runtime=None;self._banker_capacity=None;self._camera_layout_key=None
            self._island_management=None
        return True


    def audit_wallet(self, reason='poll', force=False, ready=None):
        audit = getattr(self, '_wallet_audit', None)
        if audit:
            return audit.sample(reason, force, ready)

    def get_core_status(self):
        if not getattr(self, "core", None):
            return "Attached=0, Resolved=0/26, Patched=0, LastMsg=Core DLL not loaded"
        try:
            buf = ctypes.create_string_buffer(512)
            self.core.Core_GetStatus(buf, 512)
            return buf.value.decode("utf-8", errors="ignore")
        except Exception as e:
            return f"Attached=0, Resolved=0/26, Patched=0, LastMsg={e}"

    def native_error_events(self):
        getter=getattr(getattr(self,'core',None),'Core_GetErrorEvent',None)
        if getter is None:return []
        rows=[]
        for index in range(16):
            buffer=ctypes.create_string_buffer(256);error=wintypes.DWORD();operation=ctypes.c_int()
            sequence=getter(index,buffer,len(buffer),ctypes.byref(error),ctypes.byref(operation))
            if not sequence:break
            rows.append(dict(sequence=int(sequence),operation=operation.value,win32=error.value,
                message=buffer.value.decode('utf8',errors='replace')))
        return rows

    def set_cheat(self, cheat_id, enable):
        if not getattr(self, 'engine_allowed', lambda: True)():
            return False
        rules = binding(self)
        if not self.core.Core_IsAttached():
            return False
        if not rules.classic_writes:
            native_control = {1: 'infinite_stamina', 20: 'mount_skill_no_cd'}.get(cheat_id)
            if not native_control or not rules.supports_write(native_control):
                return False
        if cheat_id is None or cheat_id >= 32:
            return True
        failure_message = None
        entry_check = None
        if enable and cheat_id in HOOK_FEATURES and cheat_id != 1:
            try:
                checks = check_features(self.core)
                if self.fingerprint_report: self.fingerprint_report['feature_checks'] = checks
                entry_check = checks['features'][str(cheat_id)]
                if cheat_id != 7 and not entry_check['compatible']:
                    debug_logger.warning('[FEATURE_INCOMPATIBLE] id=%s; 仅提醒，继续尝试开启', cheat_id)
                    getattr(self, 'compatibility_notice', lambda message: None)("提醒：该功能入口未匹配或存在冲突，仍将尝试开启。")
            except Exception:
                debug_logger.warning('[FEATURE_CHECK_FAILED] id=%s; 仅提醒，继续尝试开启', cheat_id)
        if cheat_id in MONEY_CHEATS:
            self.audit_wallet(f'cheat_{cheat_id}_before_{int(bool(enable))}', force=True)
        self._feature_revision=getattr(self,'_feature_revision',0)+1
        if cheat_id == 1 and not rules.classic_writes:
            actual = game_switch(self, 'infinite_stamina', bool(enable))
            res = actual is bool(enable)
            self._native_stamina_last_result = dict(
                requested=bool(enable), after=actual, success=res, stage='build_checked_switch',
                process_generation=self._process_generation, scene_generation=getattr(self, '_scene_generation', 0))
            if not res:
                failure_message = '请在可操控君主的单人地图内重试无限体力。'
        elif cheat_id==1:
            # F2 has one active implementation: the game's own rule. Remove any
            # legacy hook first; never layer fatigue hooks and a refill worker.
            legacy_before=bool(self.core.Core_GetCheat(1))
            legacy_returned=bool(self.core.Core_SetCheat(1,0))
            legacy_after=bool(self.core.Core_GetCheat(1))
            from feature_status import set_native_stamina
            if legacy_after:
                self._native_stamina_last_result=dict(requested=bool(enable),stage='legacy_clear',
                    reason='legacy_hook_still_enabled',success=False,write_attempted=False,
                    legacy_before=legacy_before,legacy_clear_returned=legacy_returned,legacy_after=True,
                    process_generation=getattr(self,'_process_generation',0),scene_generation=getattr(self,'_scene_generation',0))
                res=False
                diary=getattr(self,'_runtime_diagnostics',None)
                if diary:
                    try:diary.event('native_stamina_operation',**self._native_stamina_last_result)
                    except Exception:pass
                debug_logger.warning('[NATIVE_STAMINA_OPERATION] %s',self._native_stamina_last_result)
            else:
                res=set_native_stamina(self,bool(enable)) is True
                self._native_stamina_last_result.update(legacy_before=legacy_before,
                    legacy_clear_returned=legacy_returned,legacy_after=False)
            if res:self._native_stamina_owned=bool(enable)
            elif enable and self._native_stamina_last_result.get('write_returned'):
                # A successful write can outlive a scene change that prevents
                # confirmation. Keep cleanup ownership without reporting ON.
                self._native_stamina_owned=True
        elif cheat_id==7:
            with self._workshop_lock:
                if not enable:
                    res = bool(self.core.Core_SetCheat(7, 0)) and not self.core.Core_GetCheat(7)
                    if not res:
                        from diagnostic_incidents import record_native_failure
                        record_native_failure(self, 7, False)
                        failure_message = '快速建造 / 一击砍树关闭未确认'
                elif not self.is_gameplay_ready():
                    res = False
                    failure_message = '请进入可以操控君主的地图后再开启快速建造 / 一击砍树'
                elif entry_check and not entry_check['compatible']:
                    labels = {'10': '施工入口', '11': '砍树入口'}
                    failures = [labels[key] + ('被其他修改占用' if state == 3 else
                                '有多个匹配' if entry_check['match_counts'].get(key, 0) > 1 else '未找到')
                                for key, state in entry_check['hooks'].items() if state not in (1, 2)]
                    res = False
                    failure_message = '，'.join(failures)
                else:
                    try:
                        self._get_workshop_runtime().enable_quick_build()
                        res = True
                    except WorkshopUnavailable as error:
                        res = False
                        failure_message = str(error)
        elif cheat_id == 20 and not rules.classic_writes:
            mount_control = getattr(self.core, 'Core_Game251MountCooldown', None)
            res = (mount_control is not None and (not enable or self.is_gameplay_ready()) and
                   mount_control(int(bool(enable))) == int(bool(enable)))
            if not res:
                failure_message = '坐骑技能状态未确认。请在单人地图骑乘有主动技能的坐骑，并开启无限体力后重试。'
        elif cheat_id==20:
            from mount_cooldown import set_mount_cooldown
            try:res=set_mount_cooldown(self,bool(enable))
            except WorkshopUnavailable as error:
                debug_logger.warning('[MOUNT_COOLDOWN] %s',error)
                getattr(self,'compatibility_notice',lambda message:None)(str(error))
                res=False
        elif cheat_id==26:
            from banker_capacity import BankerCapacity
            gate=getattr(self,'_banker_capacity',None)
            if gate is None:gate=self._banker_capacity=BankerCapacity(self)
            try:res=gate.set_enabled(bool(enable))
            except WorkshopUnavailable as error:
                debug_logger.warning('[CAPACITY_BANKER] %s',error)
                getattr(self,'compatibility_notice',lambda message:None)(str(error))
                res=False
        else:
            res = bool(self.core.Core_SetCheat(cheat_id, 1 if enable else 0))
            if not res:
                from diagnostic_incidents import record_native_failure
                record_native_failure(self,cheat_id,enable)
        outcomes = getattr(self, '_feature_execution', None)
        if outcomes is None: outcomes = self._feature_execution = {}
        outcomes[str(cheat_id)] = {'requested': bool(enable), 'native_success': res, 'time': time.strftime('%Y-%m-%d %H:%M:%S'), 'scene_generation': getattr(self, '_scene_generation', 0)}
        if failure_message:
            outcomes[str(cheat_id)]['failure_message'] = failure_message
            debug_logger.warning('[FEATURE_BLOCKED] id=%s reason=%s', cheat_id, failure_message)
        if cheat_id==1:outcomes[str(cheat_id)]['native_steps']=dict(self._native_stamina_last_result)
        if not res:
            try:debug_logger.warning('[NATIVE_FAILURE_EVENTS] %s',getattr(self,'native_error_events',lambda:[])())
            except Exception:debug_logger.exception('[NATIVE_FAILURE_EVENTS_UNAVAILABLE]')
        if self.fingerprint_report: self.fingerprint_report['feature_execution'] = outcomes
        debug_logger.info('[FEATURE_EXECUTION] id=%s requested=%s native_success=%s', cheat_id, bool(enable), res)
        record_feature_result(self,cheat_id,enable,res,getattr(self,'_scene_generation',0))
        if cheat_id in MONEY_CHEATS:
            self.audit_wallet(f'cheat_{cheat_id}_after_{int(bool(enable))}_ok_{int(res)}', force=True)
        return res

    def prepare_wallet_capacity(self, *, check_only=False):
        from physical_purse import live_purse
        from workshop_runtime import WorkshopRuntime, WorkshopUnavailable
        if not self.is_gameplay_ready():
            raise WorkshopUnavailable('请先进入可以操控君主的地图')
        runtime=WorkshopRuntime(self);runtime.refresh_scene()
        managers=self.get_managers_inst();kingdom=self.read_ptr(managers+0x58)
        game251 = binding(self).native_layout == 3
        wallets = 0
        bags=[]
        for offset in (0x80,0x88):
            player=self.read_ptr(kingdom+offset)
            if not player or not self.read_byte(player+0x220):continue
            if game251 and not self.read_ptr(player+0x10):continue
            if self.read_byte(player+0x2A8):
                raise WorkshopUnavailable('请先关闭开发者工坊的自动撒币，再开启容量无限。')
            wallet=self.read_ptr(player+0xF0)
            fields=runtime.fields(wallet)
            required={'TotalCapacity':0x54,'showCurrencyBag':0x51,'_currencyBag':0x70,'_playerRef':0x78}
            if any(fields.get(key)!=value for key,value in required.items()):
                raise WorkshopUnavailable('当前游戏的钱袋结构不受支持，未开启扩容')
            if game251 and (runtime.class_name(wallet) != 'Wallet' or not self.read_ptr(wallet+0x10)
                            or self.read_ptr(wallet+0x78) != player):
                raise WorkshopUnavailable('君主的钱袋尚未准备好。')
            wallets += 1
            bag=live_purse(self,runtime,wallet) if game251 else self.read_ptr(wallet+0x70)
            if bag:bags.append((player,wallet,bag))
        if not wallets or (not game251 and not bags):
            raise WorkshopUnavailable('钱袋尚未准备好，请等待地图载入完成')
        runtime.check_scene()
        if check_only:return True
        if not self.set_cheat(26,True):
            from banker_capacity import capacity_failure_message
            raise WorkshopUnavailable(capacity_failure_message(self.core))
        # These calls remove only the old physical display, never wallet money.
        try:
            for player, wallet, bag in bags:
                if game251 and (self.read_ptr(player+0xF0) != wallet or live_purse(self,runtime,wallet) != bag):
                    continue
                runtime.managed(bag,'Clear');runtime.managed(bag,'HideImmediate')
        except Exception:
            debug_logger.info('[CAPACITY] Scene changed or physical display deferred; accounting remains native')
        self.audit_wallet('capacity_display_hidden', force=True)
        return True

    def refresh_wallet_purse(self):
        from physical_purse import live_purse
        from workshop_runtime import WorkshopRuntime
        runtime=WorkshopRuntime(self);runtime.refresh_scene()
        managers=self.get_managers_inst();kingdom=self.read_ptr(managers+0x58)
        game251 = binding(self).native_layout == 3
        for offset in (0x80,0x88):
            player=self.read_ptr(kingdom+offset)
            if player and self.read_byte(player+0x220):
                wallet=self.read_ptr(player+0xF0)
                if not wallet:continue
                bag=live_purse(self,runtime,wallet) if game251 else self.read_ptr(wallet+0x70)
                if bag and 0<self.read_int(wallet+0x54)<=1000000:runtime.managed(bag,'Refresh')
        self.audit_wallet('physical_display_refreshed', force=True)

    def capacity_balances(self):
        if not self.core.Core_GetCheat(26):return []
        managers=self.get_managers_inst();kingdom=self.read_ptr(managers+0x58) if managers else 0
        balances=[]
        for offset in (0x80,0x88):
            player=self.read_ptr(kingdom+offset) if kingdom else 0
            if not player or not self.read_ptr(player+0x10) or not self.read_byte(player+0x220):continue
            wallet=self.read_ptr(player+0xF0)
            values=[self.wallet_currency(wallet,currency) for currency in range(8)]
            if values[0] is not None and values[1] is not None:
                balances.append({'player':self.read_int(player+0x2A4)+1,'values':values})
        return balances

    def grant_resource(self, currency, amount, *, limit_35=True):
        from resource_grants import grant_resource
        with self._workshop_lock:
            return grant_resource(self,self._get_workshop_runtime(),currency,amount,limit_35=limit_35)

    def close_wallet_capacity(self):
        from capacity_restore import close_capacity
        with self._workshop_lock:
            result=close_capacity(self)
            try:self.refresh_wallet_purse()
            except WorkshopUnavailable:
                debug_logger.info('[CAPACITY_EXIT] numeric state restored; display deferred after scene change')
            return result

    def is_valid_ptr(self, addr):
        return isinstance(addr, int) and 0x10000 <= addr <= 0x7FFFFFFEFFFF

    def get_managers_inst(self):
        if not self.h_process or not getattr(self, "core", None):
            return 0
        managers_ptr = self.core.Core_GetManagersPtr()
        if not self.is_valid_ptr(managers_ptr):
            return 0
        method_info = self.read_ptr(managers_ptr)
        if not self.is_valid_ptr(method_info):
            return 0
        declaring_class = self.read_ptr(method_info + 0x20)
        if not self.is_valid_ptr(declaring_class):
            return 0
        generic_rgctx = self.read_ptr(declaring_class + 0xC0)
        if not self.is_valid_ptr(generic_rgctx):
            return 0
        class_instance = self.read_ptr(generic_rgctx + 0x10)
        if not self.is_valid_ptr(class_instance):
            return 0
        static_fields = self.read_ptr(class_instance + 0xB8)
        if not self.is_valid_ptr(static_fields):
            return 0
        managers_inst = self.read_ptr(static_fields)
        if not self.is_valid_ptr(managers_inst):
            return 0
        return managers_inst

    def is_gameplay_ready(self):
        """
        Safely verifies whether the game is currently in an active, stable gameplay state:
        - Attached and module base loaded
        - Managers.Inst resolved and valid
        - Kingdom pointer valid
        - Player 1 pointer valid (not null, user-mode address)
        - Main Camera valid and has non-zero width
        If in Main Menu, loading screen, island transition, or intro, returns False.
        """
        if not self.h_process or not self.module_base:
            return False
        if not getattr(self, "core", None) or not self.core.Core_IsAttached():
            return False
        managers_inst = self.get_managers_inst()
        if not self.is_valid_ptr(managers_inst):
            return False
        kingdom = self.read_ptr(managers_inst + 0x58)
        if not self.is_valid_ptr(kingdom):
            return False
        p1 = self.read_ptr(kingdom + 0x80)
        if not self.is_valid_ptr(p1):
            return False
        game = self.read_ptr(managers_inst + 0x80)
        if not self.is_valid_ptr(game):
            return False
        main_cam = self.read_ptr(game + 0x98)
        if not self.is_valid_ptr(main_cam):
            return False
        component = self.read_ptr(game + 0xA0)
        return bool(self.read_ptr(p1 + 0x10) and self.read_ptr(main_cam + 0x10) and
                    component and self.read_ptr(component + 0x10))

    def reset_steed_stamina(self, enable=False):
        """Wake local mounts once on enable; OFF leaves their natural state intact."""
        if not enable:return True
        if not self.is_gameplay_ready():
            return False
        try:
            managers_inst = self.get_managers_inst()
            kingdom = self.read_ptr(managers_inst + 0x58)
            changed=False
            for player_offset in (0x80,0x88):
                player=self.read_ptr(kingdom+player_offset)
                if not self.is_valid_ptr(player) or not self.read_byte(player+0x220):continue
                steed = self.read_ptr(player + 0x1B8)
                if self.is_valid_ptr(steed):
                    self.write_float(steed + 0x44C, 1.0)
                    self.write_float(steed + 0x3F8, 0.0)
                    changed=True
            return changed
        except Exception:
            pass
        return False

    def detect_game_context(self):
        """
        Automatically detects current gameplay context:
        - Civilization / Biome: medieval, shogun, dead_lands, norse_lands, call_of_olympus, pharaoh_lands
        - Island: current index from the running campaign
        - Mode: campaign or challenge
        - Monarch Identity: King, Queen, Shogun, Onna-bugeisha, Miriam, Gebel, Valkyrie, Spartan
        Dual-layer detection: Memory inspection + Live global-v35 save file ground truth.
        """
        res = {
            "mode": "campaign",
            "mode_name": "战役模式",
            "theme_key": "medieval",
            "biome_name": "欧洲经典",
            "island": 1,
            "island_name": "第 1 岛",
            "monarch_name": "君主",
            "is_playing": self.is_gameplay_ready()
        }

        # 1. Read ground truth from global-v35 save file
        try:
            user_profile = os.environ.get('USERPROFILE', '')
            save_path = os.path.join(user_profile, 'AppData', 'LocalLow', 'noio', 'KingdomTwoCrowns', 'Release', 'global-v35')
            if os.path.exists(save_path):
                mtime = os.path.getmtime(save_path)
                if not hasattr(self, '_save_cache') or self._save_cache.get('mtime') != mtime:
                    with open(save_path, 'rb') as f:
                        raw = f.read()
                    data = gzip.decompress(raw)
                    self._save_cache = {'mtime': mtime, 'json': json.loads(data.decode('utf-8'))}

                j = self._save_cache.get('json', {})
                cur_camp_idx = j.get('_currentCampaign', 0)
                camps = j.get('campaigns', [])
                if camps and 0 <= cur_camp_idx < len(camps):
                    c = camps[cur_camp_idx]
                    b_idx = c.get('biomeIndex', 0)
                    l_idx = c.get('currentLand')
                    app = c.get('player1Appearance', {})
                    model_id = app.get('model', 0)

                    # Map biome index to theme
                    biome_map = {
                        0: ("medieval", "欧洲经典", "国王" if model_id % 2 == 0 else "女王"),
                        1: ("shogun", "幕府时代", "幕府将军" if model_id % 2 == 0 else "女武士"),
                        2: ("dead_lands", "死亡之地", "斩妖者米莉亚" if model_id == 0 else "斩月"),
                        3: ("norse_lands", "北欧深处", "维京领主" if model_id % 2 == 0 else "女武神"),
                        5: ("call_of_olympus", "奥林匹斯", "斯巴达君主"),
                        6: ("pharaoh_lands", "法老之地", "法老"),
                    }
                    if b_idx in biome_map:
                        res["theme_key"], res["biome_name"], res["monarch_name"] = biome_map[b_idx]
                    if isinstance(l_idx, int) and 0 <= l_idx < 100:
                        res["island"] = l_idx + 1
                        res["island_name"] = f"第 {l_idx + 1} 岛"
        except Exception:
            pass

        # 2. Refine with Live Memory if gameplay is active
        if self.is_gameplay_ready():
            try:
                managers_inst = self.get_managers_inst()
                game = self.read_ptr(managers_inst + 0x80)
                if self.is_valid_ptr(game):
                    tracker = self.read_ptr(game + 0xB8)
                    runtime = self._get_workshop_runtime()
                    if runtime.class_name(tracker) == 'TimePlayedTracker':
                        offsets = runtime.fields(tracker)
                        mem_biome = struct.unpack('<i', self.read_mem(tracker + offsets['_currentBiome'], 4))[0]
                        challenge = struct.unpack('<i', self.read_mem(tracker + offsets['_currentChallenge'], 4))[0]
                        if 1 <= challenge <= 7:
                            res["mode"] = "challenge"
                            res["mode_name"] = "挑战岛模式"
                        current_land = self.read_mem(game + 0x78, 4)
                        if current_land and len(current_land) == 4:
                            land_index = struct.unpack('<i', current_land)[0]
                            if 0 <= land_index < 100:
                                res['island'], res['island_name'] = land_index + 1, f'第 {land_index + 1} 岛'
                        b_map = {
                            0: ("medieval", "欧洲经典"),
                            1: ("shogun", "幕府时代"),
                            2: ("dead_lands", "死亡之地"),
                            3: ("norse_lands", "北欧深处"),
                            5: ("call_of_olympus", "奥林匹斯"),
                            6: ("pharaoh_lands", "法老之地"),
                        }
                        if mem_biome in b_map:
                            res["theme_key"], res["biome_name"] = b_map[mem_biome]
                            if mem_biome == 6:
                                res['monarch_name'] = '法老'
                                from pharaoh_campaign import read_progress

                                res['pharaoh_progress'] = read_progress(self, self.scene_identity())
            except Exception:
                pass

        return res

    def maintain_custom_cheats(self, cheat_states):
        """
        Continuously maintain and enforce game protections across all modes:
        - Universal: Citizens invulnerability & tool protection, anti-steal coins, infinite stamina lock
        - Campaign: Dog anti-steal, Hermit anti-abduction, shrines, knights
        - Challenge: Wolf pup protection, loss rule immunity, direwolf dash no-cd
        """
        basic=getattr(self,'_basic_actions',None)
        if basic:basic.tick()
        rules=getattr(self,'_advanced_rules',None)
        if rules:rules.tick()
        mount=getattr(self,'_mount_cooldown',None)
        if mount and cheat_states.get('mount_skill_no_cd'):
            try:mount.refresh()
            except WorkshopUnavailable as error:
                # Bounded notices, while keeping ownership for a later restore.
                message=str(error)
                if getattr(mount,'error',None)!=message:
                    debug_logger.warning('[MOUNT_COOLDOWN] %s',message)
                    mount.error=message
        if not self.is_gameplay_ready():
            if any(cheat_states.get(key) for key in ('hermit_protect','campaign_dog_protect','companion_anti_steal')):
                self.core.Core_SetProtectedPickups(None,0)
            return

        managers_inst = self.get_managers_inst()
        kingdom = self.read_ptr(managers_inst + 0x58)
        enemies_mgr = self.read_ptr(managers_inst + 0x38)

        if cheat_states.get('invulnerable_walls'):
            try:self.maintain_wall_invulnerability()
            except WorkshopUnavailable as error:
                debug_logger.debug('[WALL_NATIVE_REPAIR] %s',error)

        if any(cheat_states.get(key) for key in ('hermit_protect','campaign_dog_protect','companion_anti_steal')):
            runtime = self._get_workshop_runtime()
            scope = self.scene_identity()
            pairs = []
            sources = []
            if cheat_states.get('hermit_protect'):
                sources.append((0x170,'Hermit','droppable'))
            if cheat_states.get('campaign_dog_protect') or cheat_states.get('companion_anti_steal'):
                sources.append((0xA0,'Dog','_droppable'))
            for offset, kind, field in sources:
                collection = self.read_ptr(kingdom+offset)
                count, array = self.read_int(collection+0x18), self.read_ptr(collection+0x10)
                if runtime.class_name(collection) != 'List`1' or not array or not 0 <= count <= 64:
                    continue
                for index in range(count):
                    companion = self.read_ptr(array+0x20+index*8)
                    if runtime.class_name(companion) != kind or not self.read_ptr(companion+0x10):
                        continue
                    field_offset = runtime.fields(companion).get(field)
                    droppable = self.read_ptr(companion+field_offset) if field_offset else 0
                    native = self.read_ptr(droppable+0x10)
                    if native and runtime.class_name(droppable) == 'Droppable':
                        if len(pairs) < 128:
                            pairs.extend((droppable,native))
            self.core.Core_SetProtectedPickups.argtypes = [ctypes.POINTER(ctypes.c_uint64),ctypes.c_int]
            self.core.Core_SetProtectedPickups.restype = ctypes.c_int
            if self.scene_identity() != scope:
                pairs = []
            data = (ctypes.c_uint64*len(pairs))(*pairs) if pairs else None
            updated = self.core.Core_SetProtectedPickups(data,len(pairs)//2)
            summary = (scope,tuple(pairs),bool(updated))
            if summary != getattr(self,'_protected_pickup_summary',None):
                self._protected_pickup_summary = summary
                debug_logger.info('[COMPANION_GUARD] protected=%s written=%s dog=%s hermit=%s scene=%s',
                    len(pairs)//2,bool(updated),bool(cheat_states.get('campaign_dog_protect') or cheat_states.get('companion_anti_steal')),
                    bool(cheat_states.get('hermit_protect')),scope)

        if cheat_states.get("citizens_invulnerable"):
            self.core.Core_MaintainHooks()

        # 1. Protection for Citizens & Subjects
        # Handled via 100% native AOB hooks (Character.Demote, Knight.HandleOnReceiveDamage,
        # Archer.DelayDemote, Troll.ApplyCollisionDamage), ensuring zero-overhead and zero heap corruption.

        # 2. Dropped Coins & Companions Protection
        # Handled via 100% native AOB hooks:
        # - Droppable.CanBePickedUpByEnemy & Troll.DroppableSearchCondition (Hook 17, 18)
        # - Troll.PickupDog & Dog.SetTaken (Hook 19, 20)
        # - Wallet.DropCurrency (Hook 25) prevents purse coin depletion on drop (Down / S)

        # Skill cooldowns use the actual SteedAbility readiness branch in native code.
        # Stamina and an already-running ability still follow their original rules.

    def set_npc_speed(self, multiplier):
        if not binding(self).classic_writes:
            return False
        if self.core.Core_IsAttached():
            if hasattr(self.core, 'Core_SetNpcSpeed'):
                previous=self.npc_speed_multiplier
                generation=self._process_generation
                ok=bool(self.core.Core_SetNpcSpeed(ctypes.c_float(multiplier)))
                if generation!=self._process_generation:return False
                if ok:self.npc_speed_multiplier=float(multiplier)
                elif .5<=multiplier<=20. and multiplier!=previous:
                    # The native failure can still leave a multiplier pending for maintenance.
                    self.core.Core_SetNpcSpeed(ctypes.c_float(previous))
                count=self.core.Core_GetNpcSpeedCount() if hasattr(self.core,'Core_GetNpcSpeedCount') else None
                debug_logger.info('[NPC_SPEED] multiplier=%s friendly_movers=%s applied=%s pid=%s',multiplier,count,ok,self.pid)
                return ok
            return False
        return False

    @connection_locked
    def set_monarch_speed(self, multiplier):
        if not binding(self).supports_write('monarch_speed'):
            return False
        from monarch_speed import apply_speed
        result=apply_speed(self.core,multiplier)
        self.monarch_speed_receipt=result
        record_diagnostic_event(self,'movement_check',result,getattr(self,'_process_generation',0),
                                getattr(self,'_scene_generation',0))
        if result['accepted']:
            self.monarch_speed_multiplier=float(multiplier)
            plugins=getattr(self,'gameplay_plugins',None)
            if plugins is not None and (plugins.host.gameplay or plugins.lease):
                plugins.manual_speed_changed(self.scene_identity())
            self.core.Core_MaintainHooks()
        return result['accepted']

    def _apply_plugin_mount_factor(self, scene, mount, factor):
        write = getattr(self.core, 'Core_SetPluginMountSpeed', None)
        return bool(write and self.core.Core_IsAttached() and self.scene_identity() == scene
                    and write(scene[1], scene[3], *mount, ctypes.c_float(factor)))

    def _clear_plugin_mount_factor(self):
        restore = getattr(self.core, 'Core_ClearPluginMountSpeed', None)
        return bool(restore and self.core.Core_IsAttached() and restore())

    @connection_locked
    def tick_gameplay_plugins(self, ready, now):
        self.gameplay_plugins.step(self, ready, now)

    def maintain_monarch_speed(self):
        if not self.is_gameplay_ready():
            return
        if self.core.Core_IsAttached():
            if hasattr(self.core, 'Core_SetMonarchSpeed') and self.monarch_speed_multiplier != 1.0:
                self.core.Core_SetMonarchSpeed(ctypes.c_float(self.monarch_speed_multiplier))
            self.core.Core_MaintainHooks()

    def restore_monarch_speed(self):
        if self.core.Core_IsAttached():
            return self.set_monarch_speed(1.0)
        self.monarch_speed_multiplier=1.0
        return True

    def set_wall_invulnerability(self, enable=True):
        if self.core.Core_IsAttached():
            return self.core.Core_SetCheat(6, 1 if enable else 0)
        return 0

    def maintain_wall_invulnerability(self):
        if not self.is_gameplay_ready():return
        # Start at most one native coroutine per pass; once running, the engine
        # handles HP, graphics and attack callbacks without recurring host writes.
        with self._workshop_lock:
            runtime=self._get_workshop_runtime()
            kingdom=self.read_ptr(self.get_managers_inst()+0x58)
            from map_site_catalog import native_site
            player_identity=native_site(self,self.read_ptr(kingdom+0x80))
            if not player_identity:return
            order=self.read_ptr(kingdom+0x320)
            for side in range(2):
                collection=self.read_ptr(order+0x10+side*8)
                if runtime.class_name(collection)!='List`1':continue
                count=self.read_int(collection+0x18);items=self.read_ptr(collection+0x10)
                if not items or not 0<=count<=300:continue
                for i in range(count):
                    wall=self.read_ptr(items+0x20+i*8)
                    if runtime.class_name(wall)!='Wall' or not self.read_ptr(wall+0x10) or self.read_int(wall+0x50)<=0:continue
                    damage=self.read_ptr(wall+0x80)
                    if not self.read_ptr(damage+0x10) or self.read_int(damage+0x104)<=0:continue
                    if not self.read_ptr(wall+0xC8):
                        identity=native_site(self,wall)
                        if not identity or identity[1]!=player_identity[1]:continue
                        runtime.managed(wall,'UpdateInvunerableState')
                        return

    def read_mem(self, addr, size):
        if not self.h_process or not self.is_valid_ptr(addr):
            return None
        buf = (ctypes.c_char * size)()
        if self.core.Core_ReadProcessMem(addr, buf, size):
            return bytes(buf)
        return None

    def read_ptr(self, addr):
        if not self.is_valid_ptr(addr):
            return 0
        return self.core.Core_ReadPtr(addr)

    def read_int(self, addr):
        if not self.is_valid_ptr(addr):
            return 0
        return self.core.Core_ReadInt(addr)

    def read_float(self, addr):
        if not self.is_valid_ptr(addr):
            return 0.0
        return self.core.Core_ReadFloat(addr)

    def read_byte(self, addr):
        if not self.is_valid_ptr(addr):
            return 0
        return self.core.Core_ReadByte(addr)

    def write_mem(self, addr, byte_data):
        if not self.h_process or not self.is_valid_ptr(addr):
            return False
        size = len(byte_data)
        c_buf = (ctypes.c_char * size)(*byte_data)
        return bool(self.core.Core_WriteProcessMem(addr, c_buf, size))

    def write_float(self, addr, val):
        if not self.is_valid_ptr(addr):
            return False
        return bool(self.core.Core_WriteFloat(addr, ctypes.c_float(val)))

    def write_int(self, addr, val):
        if not self.is_valid_ptr(addr):
            return False
        return bool(self.core.Core_WriteInt(addr, int(val)))

    def write_byte(self, addr, val):
        if not self.is_valid_ptr(addr):
            return False
        return bool(self.core.Core_WriteByte(addr, int(val)))

    def get_transform_position(self, comp_ptr):
        if not comp_ptr or not self.h_process:
            return None
        if not hasattr(self,'_hud_position_reader'):
            from hud_positions import load_position_reader
            self._hud_position_reader=load_position_reader(getattr(self,'core',None))
        if self._hud_position_reader is not None:
            return self._hud_position_reader.read(comp_ptr)
        native = self.read_ptr(comp_ptr + 0x10)
        go = self.read_ptr(native + 0x20) if native else 0
        components = self.read_ptr(go + 0x20) if go else 0
        transform = self.read_ptr(components + 8) if components else 0
        hierarchy = self.read_ptr(transform + 0x28) if transform else 0
        index = self.read_int(transform + 0x30) if transform else -1
        matrices = self.read_ptr(hierarchy + 0x18) if hierarchy else 0
        parents = self.read_ptr(hierarchy + 0x20) if hierarchy else 0
        if not matrices or not parents or not 0 <= index < 1000000:
            return None
        data = self.read_mem(matrices + index * 48, 48)
        if not data:
            return None
        position = list(struct.unpack_from('<3f', data))
        visited = {index}
        for _ in range(64):
            index = self.read_int(parents + index * 4)
            if index < 0:
                return tuple(position)
            if index >= 1000000 or index in visited:
                return None
            visited.add(index)
            data = self.read_mem(matrices + index * 48, 48)
            if not data:
                return None
            values = struct.unpack('<12f', data)
            qx, qy, qz, qw = values[4:8]
            vx, vy, vz = (position[i] * values[8+i] for i in range(3))
            tx, ty, tz = 2*(qy*vz-qz*vy), 2*(qz*vx-qx*vz), 2*(qx*vy-qy*vx)
            position = [values[0]+vx+qw*tx+qy*tz-qz*ty,
                        values[1]+vy+qw*ty+qz*tx-qx*tz,
                        values[2]+vz+qw*tz+qx*ty-qy*tx]
        return None

    def get_transform_x(self, comp_ptr):
        position = self.get_transform_position(comp_ptr)
        return position[0] if position else None

    def set_transform_x(self, comp_ptr, new_x):
        """Writes the true world X coordinate of any Unity Component via native TransformHierarchy"""
        if not comp_ptr or not self.h_process:
            return False
        m_cached = self.read_ptr(comp_ptr + 0x10)
        if not m_cached:
            return False
        go = self.read_ptr(m_cached + 0x20)
        if not go:
            return False
        comp_arr = self.read_ptr(go + 0x20)
        if not comp_arr:
            return False
        tf = self.read_ptr(comp_arr + 8)
        if not tf:
            return False
        th = self.read_ptr(tf + 0x28)
        if not th:
            return False
        idx = self.read_int(tf + 0x30)
        pos_buf = self.read_ptr(th + 0x18)
        if not pos_buf:
            return False
        return bool(self.write_float(pos_buf + idx * 48, float(new_x)))

    def teleport_monarch_to_x(self, target_x):
        """Move monarch, mount and camera together before the next camera update."""
        self.last_teleport_error = ""
        if not getattr(self, "core", None) or not hasattr(self.core, "Core_TeleportMonarch"):
            self.last_teleport_error = "瞬移核心不可用，请使用最新的完整修改器"
            return False
        try:
            ret = self.core.Core_TeleportMonarch(ctypes.c_float(float(target_x)), ctypes.c_float(0.0))
            if ret == 1:
                return True
            detail = self.core.Core_GetLastError() if hasattr(self.core, "Core_GetLastError") else b""
            self.last_teleport_error = (detail or b"Teleport failed").decode('utf-8', errors='replace')
        except Exception as ex:
            self.last_teleport_error = str(ex)
        return False

    def resolve_landmark_x(self, key):
        """Ask the current scene's native resolver; absent landmarks have no coordinate."""
        target = TELEPORT_TARGETS.get(key)
        if not binding(self).classic_writes or target is None or not hasattr(self.core, 'Core_QueryLandmark'):
            return None
        position = ctypes.c_float()
        if self.core.Core_QueryLandmark(target['location'], ctypes.byref(position)) == 1:
            return float(position.value)
        return None

    def execute_map_teleport(self,target,scope):
        if not binding(self).classic_writes:
            return False, HUD_ONLY_ACTION
        with self._workshop_lock:
            obj,label,_,native=target[:4]
            if self.scene_identity()!=scope or not self.is_gameplay_ready() or self.read_ptr(obj+0x10)!=native:
                return False,'地点已变化或地图正在载入，请重新双击当前地点'
            from map_site_catalog import native_site
            place=native_site(self,obj)
            player=native_site(self,scope[3])
            if not place or not player or place[1]!=player[1]:
                return False,'地点已变化或地图正在载入，请重新双击当前地点'
            x=self.get_transform_x(obj)
            if x is None or not math.isfinite(x):return False,'地点坐标暂不可用'
            debug_logger.info('[MAP_TELEPORT_BEGIN] target=%s x=%.3f scene_generation=%s',label,x,getattr(self,'_scene_generation',0))
            record_map_teleport(self,'requested',label,x=round(x,3))
            ok=self.teleport_monarch_to_x(x)
            detail='' if ok else self.last_teleport_error
            debug_logger.info('[MAP_TELEPORT_RESULT] ok=%s target=%s error=%s',ok,label,detail)
            record_map_teleport(self,'completed',label,x=round(x,3),success=ok,error=detail)
            if not ok and 'camera method raised an exception' in detail:
                return False,'人物已移动，镜头未同步；请勿连续重试'
            return (True,f'已瞬移到【{label}】，人物、坐骑与镜头同步') if ok else (False,detail or '瞬移未完成')

    def execute_devtool_cmd(self, cmd_code, *, day_count=1, day_vault=None, day_context=None,
                            adjust_decay=False, rewind_point=False):
        """
        Executes a Developer Workshop command through either:
        1. MainThreadBridge (Core_CallMainThreadMethod) for active IL2CPP game methods.
        2. Direct memory coordinate repositioning for world landmarks.
        Returns: (success: bool, msg: str)
        """
        if not binding(self).classic_writes:
            return False, HUD_ONLY_ACTION
        if not self.is_attached() or not (self.is_game_in_play() or self.is_gameplay_ready()):
            return False, "请先进入战役地图（尚未连接到游戏或未进入游玩状态）"

        # Check in DEVTOOL_COMMAND_MAP
        if cmd_code == 'DIR_REWIND_DAY':
            try:
                with self._workshop_lock:
                    return self._get_workshop_runtime().execute(
                        cmd_code, DEVTOOL_COMMAND_MAP, day_count=day_count, day_vault=day_vault,
                        day_context=day_context, adjust_decay=adjust_decay, rewind_point=rewind_point)
            except WorkshopUnavailable as error:
                return False, str(error)

        if cmd_code == "TELEPORT_RESET":
            if not hasattr(self.core, 'Core_ResetMonarchToCampfire'):
                return False, "重置功能需要最新的原生核心，请重新打开新版修改器"
            if self.core.Core_ResetMonarchToCampfire() == 1:
                return True, "已重置到营火地面，人物、坐骑和镜头已恢复同步！"
            return False, "重置未完成，请保持战役地图运行后重试"

        if cmd_code in DEVTOOL_COMMAND_MAP or cmd_code == 'OLY_MAX_CURRENCY':
            try:
                runtime = getattr(self, '_workshop_runtime', None)
                if runtime is None or runtime.base != self.module_base or runtime.pid != self.pid:
                    runtime = self._workshop_runtime = WorkshopRuntime(self)
                if cmd_code == 'DIR_SKIP_DAY':
                    return runtime.execute(cmd_code, DEVTOOL_COMMAND_MAP, day_count=day_count,
                                           day_vault=day_vault, day_context=day_context)
                return runtime.execute(cmd_code, DEVTOOL_COMMAND_MAP)
            except WorkshopUnavailable as error:
                return False, str(error)

        # Resolve and warp atomically using actual current-scene landmarks.
        if cmd_code in TELEPORT_TARGETS:
            target = TELEPORT_TARGETS[cmd_code]
            if not hasattr(self.core, 'Core_TeleportLandmark'):
                return False, "地标定位需要最新核心，请重新打开新版修改器"
            status = self.core.Core_TeleportLandmark(target['location'])
            if status == 1:
                return True, f"已找到当前岛屿的【{target['name']}】，人物、坐骑和镜头已同步传送！"
            if status == -4:
                return False, f"当前岛屿未找到【{target['name']}】：可能未生成、已移除或不属于当前战役。人物未移动。"
            if status == -3:
                return False, "地图或人物状态发生变化，请等待地图加载完成后重试"
            return False, "地标定位未完成，请保持战役地图运行后重试"

        return False, f"未知的开发者指令代码: {cmd_code}"

    def _workshop_play_controls(self):
        from workshop_play import PlayControls
        runtime = self._get_workshop_runtime()
        controls = getattr(runtime, '_play_controls', None)
        if controls is None:
            controls = runtime._play_controls = PlayControls(runtime)
        return controls

    def execute_workshop_play(self, code, option):
        with self._workshop_lock:
            return True, self._workshop_play_controls().use(code, option)

    def execute_workshop_arena(self, roster=None, catalog_scope=None, stop=None, on_progress=None):
        with self._workshop_lock:
            controls = self._workshop_play_controls()
            if roster is None:
                return controls.arena_catalog()
            return controls.arena_spawn(roster, catalog_scope, stop, on_progress)

    def remove_workshop_arena_instances(self, key, count, catalog_scope):
        with self._workshop_lock:
            return self._workshop_play_controls().arena_remove(key, count, catalog_scope)

    def read_workshop_arena_map(self):
        with self._workshop_lock:
            controls = self._workshop_play_controls()
            bounds, anchors, _ = controls.arena_geometry()
            return controls.scope, bounds, anchors

    def check_workshop_arena_point(self, point, expected):
        with self._workshop_lock:
            controls = self._workshop_play_controls()
            geometry = controls.arena_geometry()
            if controls.scope != expected:
                raise WorkshopUnavailable('岛屿已切换，请重新读取。')
            return controls.arena_position(point, geometry)

    def poll_workshop_pin(self):
        controls = getattr(getattr(self, '_workshop_runtime', None), '_play_controls', None)
        if not (controls and controls.pin_moving and controls.pin_release):
            return
        if not self._workshop_lock.acquire(blocking=False):
            return
        try:
            if controls.pin_moving and controls.pin_release:
                controls.observe_pin_pan()
        finally:
            self._workshop_lock.release()

    def _get_workshop_runtime(self):
        if not getattr(self,'engine_allowed',lambda:True)():
            raise WorkshopUnavailable('当前运行方式已停止独立模式的操作')
        runtime = getattr(self, '_workshop_runtime', None)
        if runtime is None or runtime.pid != self.pid or runtime.base != self.module_base:
            runtime = self._workshop_runtime = WorkshopRuntime(self)
        return runtime

    def query_workshop_switches(self, codes=None):
        from workshop_switches import SWITCH_LABELS
        values = {code: None for code in (codes or SWITCH_LABELS)}
        if not self.is_attached() or not self.is_gameplay_ready():
            return values
        if not binding(self).classic_writes:
            return {code: game_switch(self, code) for code in values}
        with self._workshop_lock:
            runtime = self._get_workshop_runtime()
            try:
                if codes is None:
                    try:
                        runtime.refresh_scene()
                        runtime._status_speed_cache=runtime.get_float(0x2E37C10)
                    except WorkshopUnavailable:runtime._status_speed_cache=None
                for code in values:
                    try:values[code] = runtime.switch_state(code)
                    except WorkshopUnavailable:pass
                if codes is None:
                    from workshop_state import read_controls
                    values['_controls']=read_controls(runtime)
                clouds=getattr(runtime,'_cloud_visibility',None)
                if clouds and clouds.owned and values.get('VIS_DISABLE_FOG'):
                    try:clouds.apply(True)
                    except Exception:debug_logger.debug('[CLOUD_VISIBILITY] Scene refresh postponed',exc_info=True)
            finally:
                if hasattr(runtime,'_status_speed_cache'):del runtime._status_speed_cache
        return values

    def set_workshop_switch(self, code, desired):
        if not self.is_attached() or not self.is_gameplay_ready():
            return False, None, '请先进入战役地图'
        with self._workshop_lock:
            try:
                actual, message = self._get_workshop_runtime().set_switch(code, bool(desired))
                if not hasattr(self,'_enabled_workshop_switches'):
                    self._enabled_workshop_switches=set()
                if actual:self._enabled_workshop_switches.add(code)
                else:self._enabled_workshop_switches.discard(code)
                if not hasattr(self,'_touched_workshop_switches'):self._touched_workshop_switches=set()
                self._touched_workshop_switches.add(code)
                return True, actual, message
            except WorkshopUnavailable as error:
                return False, None, str(error)

    def prepare_treasury_link(self):
        with self._workshop_lock:
            try:
                if not self.is_gameplay_ready():
                    raise WorkshopUnavailable('请先进入已有国库的地图')
                runtime = self._get_workshop_runtime()
                link = TreasuryLink(self)
                link.find_bank(runtime)
                fields = self.read_ptr(self.read_ptr(hud_slot(self, 0x3FF6940))+0xB8)
                if fields and self.read_byte(fields):
                    raise WorkshopUnavailable('请先关闭游戏原生的无限金币，再开启国库互通')
                self._treasury_link = link
                return True, '国库已检测到，居民余币与钱袋溢出金币自动入库，钱袋不足时按实际余额补给'
            except WorkshopUnavailable as error:
                return False, str(error)

    def get_game_window_rect(self):
        empty = (None, 0, 0, 0, 0)
        if not self.pid or not self.h_process:
            return empty

        def read(hwnd):
            if not hwnd:
                return None
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value != self.pid:
                return None
            rect = window_client_rect(user32, hwnd)
            return rect if rect and rect[3] > 200 and rect[4] > 200 else None

        for window_class, title in (("UnityWndClass", None), (None, "KingdomTwoCrowns")):
            result = read(user32.FindWindowW(window_class, title))
            if result:
                return result
        result = None
        def visit(hwnd, _):
            nonlocal result
            result = read(hwnd)
            return not result
        callback = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        user32.EnumWindows(callback(visit), 0)
        return result or empty

    def _prepare_hud_runtime(self):
        # HUD scans never initialize developer tools or invoke the engine.
        pass

    def scene_identity(self):
        managers = self.get_managers_inst()
        kingdom = self.read_ptr(managers + 0x58) if managers else 0
        game = self.read_ptr(managers + 0x80) if managers else 0
        player = self.read_ptr(kingdom + 0x80) if kingdom else 0
        camera = self.read_ptr(game + 0x98) if game else 0
        player_native = self.read_ptr(player + 0x10) if player else 0
        camera_native = self.read_ptr(camera + 0x10) if camera else 0
        if not all(self.is_valid_ptr(p) for p in (managers, kingdom, game, player, player_native, camera, camera_native)):
            return None
        return managers, kingdom, game, player, player_native, camera, camera_native

    def camera_view(self, game, main_cam, camera=None):
        camera = self.read_ptr(game + 0xA0) if camera is None else camera
        native = self.read_ptr(camera + 0x10) if camera else 0
        center = self.get_transform_x(camera)
        if center is None:
            center = self.get_transform_x(main_cam)
        if center is None:
            center = self.read_float(main_cam + 0xB0)
        # These native offsets are verified against Unity's resolved getters.
        size_fn = self.read_ptr(hud_slot(self, 0x4286A80))
        aspect_fn = self.read_ptr(hud_slot(self, 0x4286AA0))
        if (native and (getattr(self, '_camera_layout_key', None) == (self.pid, self.module_base) or
                (self.read_mem(size_fn, 9) == bytes.fromhex('f30f108150040000c3') and
                 self.read_mem(aspect_fn, 9) == bytes.fromhex('f30f1081e0040000c3'))) or
                (native and self.read_mem(self.read_ptr(self.read_ptr(camera)+0x10), 7) == b'Camera\x00')):
            self._camera_layout_key = (self.pid, self.module_base)
            size = self.read_float(native + 0x450)
            aspect = self.read_float(native + 0x4E0)
            width = 2 * size * aspect
            if 1 < width < 2000:
                return center, width
        # During scene loading native camera fields may be zero. Wait rather
        # than calling a getter on a destroyed/uninitialized camera.
        return None, None

    def wallet_currency(self, wallet, currency=0):
        if not self.is_valid_ptr(wallet) or not 0 <= currency < 8:
            return None
        amounts = self.read_ptr(wallet + 0x60)
        if not self.is_valid_ptr(amounts):
            return None
        klass = self.read_ptr(amounts)
        data = self.read_mem(self.read_ptr(klass + 0x10), 32)
        if not data or not data.startswith(b'CurrencyMap`'):
            return None
        # Serialized Coins/Gems fields can lag behind the live dictionary.
        # CurrencyMap.get_Item (used by Wallet.GetCurrency) reads _map at +0x30.
        live_map = self.read_ptr(amounts + 0x30)
        entries = self.read_ptr(live_map + 0x18)
        count = self.read_int(live_map + 0x20)
        if not live_map or not 0 <= count <= 128:
            return None
        data = self.read_mem(entries + 0x20, count * 16) if entries and count else b''
        if data is None or len(data) != count * 16:
            return None
        for index in range(count):
            hash_code, _, key, value = struct.unpack_from('<4i', data, index * 16)
            if hash_code >= 0 and key == currency:
                return value if 0 <= value <= 2147483647 else None
        return 0

    def npc_role(self, character, game_object):
        # Ninjas have no dedicated Kingdom HashSet. Resolve actual attached
        # profession components, not the generic Character component's name.
        cache = getattr(self, '_npc_component_roles', {})
        now = time.monotonic()
        key = character, game_object
        previous = cache.get(key)
        if previous and now - previous[0] < .8:
            return previous[1]
        class_names = getattr(self, '_npc_class_names', {})
        names = []
        count = self.read_int(game_object + 0x30)
        array = self.read_ptr(game_object + 0x20)
        data = self.read_mem(array, count * 16) if array and 0 < count <= 96 else None
        if data:
            for index in range(count):
                native = struct.unpack_from('<Q', data, index * 16 + 8)[0]
                managed = self.read_ptr(self.read_ptr(native + 0x18))
                if not managed or self.read_ptr(managed + 0x10) != native:
                    continue
                klass = self.read_ptr(managed)
                name = class_names.get(klass)
                if name is None:
                    name_data = self.read_mem(self.read_ptr(klass + 0x10), 80)
                    name = name_data.split(b'\0')[0].decode('utf-8', errors='replace') if name_data else ''
                    class_names[klass] = name
                names.append(name)
        result = component_role(names)
        if result == 'warrior_ghost_leader':
            mark = b'Anubis_Warrior_egypt'
            pointer = self.read_ptr(game_object + 0x50)
            native_name = self.read_mem(pointer, len(mark)+1) if pointer else None
            if native_name in (mark + b'\0', mark + b'('):
                result = 'anubis_warrior_ally'
        if len(cache) > 2048:
            cache.clear()
        cache[key] = now, result
        self._npc_component_roles = cache
        self._npc_class_names = class_names
        return result

    @snapshot_reads
    def get_boss_status(self, scan_boss=True, scan_greed=True, scan_citizens=True, scan_structures=True, smart_throttle=False, scan_stats=True, scan_stamina=True):
        """
        Scans game memory with intelligent adaptive throttling:
        - Only queries entity types requested by current HUD options
        - Rough bounding-box culling avoids 80%+ redundant get_transform_x pointer-chasing calls
        - Caches citizen role mapping for 2.0s rather than rebuilding every 33ms
        - Uses scan-local memory snapshots and accurate native camera projection
        """
        if not self.is_gameplay_ready():
            return None

        managers_inst = self.get_managers_inst()
        if not self.is_valid_ptr(managers_inst):
            return None

        game = self.read_ptr(managers_inst + 0x80)
        kingdom = self.read_ptr(managers_inst + 0x58)
        enemies_mgr = self.read_ptr(managers_inst + 0x38)

        main_cam = 0
        scene_key = (kingdom, game, self.read_ptr(kingdom+0x80), self.read_ptr(game+0x98))
        if scene_key != getattr(self, '_hud_scene_key', None):
            self.clear_scene_caches('hud_scene_changed')
            self._hud_scene_key = scene_key
        projection_process = self.pid, self.module_base, getattr(self, '_process_generation', 0)
        projection_scene = getattr(self, '_scene_generation', 0)
        views = read_views(self, managers_inst, kingdom, game, scan_stamina)
        if not views:
            self._hud_view_failure = projection_process, projection_scene, getattr(self, '_hud_view_issue', 'camera')
            return None
        if getattr(self, '_hud_view_failure', None) is not None:
            self._hud_view_failure = None
        cam_x, cam_w = views[0]['cam_x'], views[0]['cam_w']

        half_w = cam_w * 0.5
        cam_min_x = cam_x - half_w
        cam_max_x = cam_x + half_w

        bosses_left = []
        bosses_right = []
        on_screen_bosses = []
        on_screen_greeds = []
        on_screen_citizens = []
        on_screen_structures = []
        self._hud_hostile_damageables = set()

        if enemies_mgr and (scan_boss or scan_greed):
            bosses_left, bosses_right, on_screen_bosses, on_screen_greeds = scan_enemies(
                self, managers_inst, kingdom, views, scan_boss, scan_greed, BOSS_TYPE_NAMES)

        # Sort by distance
        bosses_left.sort(key=lambda b: b["dist"])
        bosses_right.sort(key=lambda b: b["dist"])

        # Steed info
        steed_info = views[0]['steed']
        kingdom_stats = {"archers": 0, "workers": 0, "farmers": 0, "beggars": 0, "banker_held": 0, "bank_gold": 0}

        if kingdom:
            now_stats = time.monotonic()
            stats_scope = npc_scope(self,kingdom)
            old_stats = getattr(self, '_hud_stats_cache', None)
            role_counts=None
            if scan_stats:
                from hud_support import RoleTally
                if not hasattr(self,'_hud_role_tally'):self._hud_role_tally=RoleTally()
                role_counts=self._hud_role_tally.read(self,self.read_ptr(kingdom+0x1F8),now_stats)
                try:
                    self._hud_banker_reader.observe(self,managers_inst,kingdom)
                except (AttributeError,KeyError,RuntimeError,ValueError,struct.error):
                    pass

            if scan_stats and (not old_stats or old_stats[0] != stats_scope or now_stats-old_stats[1] >= 1.0):
                archers_ptr = self.read_ptr(kingdom + 0x200)
                javelin_throwers_ptr = self.read_ptr(kingdom + 0x208)
                workers_ptr = self.read_ptr(kingdom + 0x210)
                farmers_ptr = self.read_ptr(kingdom + 0x228)
                pikemen_ptr = self.read_ptr(kingdom + 0x2C8)
                beggars_ptr = self.read_ptr(kingdom + 0x230)
                chars_ptr = self.read_ptr(kingdom + 0x1F8)

                n_total = self.read_int(chars_ptr + 0x20) if chars_ptr else 0
                n_arch = self.read_int(archers_ptr + 0x20) if archers_ptr else 0
                n_work = self.read_int(workers_ptr + 0x20) if workers_ptr else 0
                n_farm = self.read_int(farmers_ptr + 0x20) if farmers_ptr else 0
                n_pike = self.read_int(pikemen_ptr + 0x20) if pikemen_ptr else 0
                n_begg = self.read_int(beggars_ptr + 0x20) if beggars_ptr else 0
                role_counts=role_counts or {}
                n_citi = role_counts.get('citizen', 0)
                kingdom_stats['ninjas'] = role_counts.get('ninja', 0)
                kingdom_stats['knights'] = role_counts.get('knight', 0)
                kingdom_stats['berserkers'] = role_counts.get('berserker', 0)

                banker_held, bank_gold, banker_present = self._hud_banker_reader.read(
                    self, kingdom, bool(chars_ptr and self._hud_role_tally.complete), now_stats)

                kingdom_stats["archers"] = n_arch
                kingdom_stats["javelin_throwers"] = self.read_int(javelin_throwers_ptr + 0x20) if javelin_throwers_ptr else 0
                kingdom_stats["workers"] = n_work
                kingdom_stats["farmers"] = n_farm
                kingdom_stats["pikemen"] = n_pike
                kingdom_stats["citizens"] = n_citi
                kingdom_stats["beggars"] = n_begg
                kingdom_stats["banker_held"] = banker_held
                kingdom_stats["bank_gold"] = bank_gold
                kingdom_stats["banker_present"] = banker_present

                self._hud_stats_cache = (stats_scope, now_stats, kingdom_stats)
            elif scan_stats and old_stats and old_stats[0] == stats_scope:
                kingdom_stats = dict(old_stats[2])
            else:
                kingdom_stats = None

            if kingdom_stats is not None and role_counts is not None:
                kingdom_stats.update(citizens=role_counts.get('citizen',0),ninjas=role_counts.get('ninja',0),knights=role_counts.get('knight',0))

            if scan_citizens:
                on_screen_citizens = scan_npc_hud(self,managers_inst,kingdom,views,{},ROLE_CONFIG)

            seen_walls = set()
            live_walls = []
            # Scan All Walls in Kingdom (Left and Right sides) & Monitor Wall Destruction
            ordered_walls = self.read_ptr(kingdom + 0x320)
            if ordered_walls:
                worker_blessing = worker_blessing_active(
                    self,projection_process,projection_scene,game,time.monotonic())
                for side_label, side_off in [("左侧", 0x10), ("右侧", 0x18)]:
                    wlist = self.read_ptr(ordered_walls + side_off)
                    if wlist:
                        w_items = self.read_ptr(wlist + 0x10)
                        w_cnt = self.read_int(wlist + 0x18)
                        if w_items and w_cnt > 0:
                            for idx_w in range(min(w_cnt, 256)):
                                wall_obj = self.read_ptr(w_items + 0x20 + idx_w * 8)
                                if wall_obj:
                                    seen_walls.add(wall_obj)
                                    identity = self.read_mem(wall_obj, 24)
                                    if not identity or len(identity) != 24:
                                        continue
                                    wall_class = struct.unpack_from('<Q', identity)[0]
                                    wall_native = struct.unpack_from('<Q', identity, 16)[0]
                                    if not wall_class or not wall_native:
                                        continue
                                    wx = self.get_transform_x(wall_obj)
                                    fields = read_wall_fields(self, wall_obj, wall_class)
                                    if fields is None:
                                        continue
                                    bonus_mult,w_lvl,w_dmg,destruction_handled = fields
                                    previous = self.wall_records.get(wall_obj, {})
                                    durability = read_wall_hp(self,w_dmg)
                                    if durability is None:
                                        if (not destruction_handled or previous.get('native') != wall_native
                                                or previous.get('class') != wall_class
                                                or w_dmg not in (0,previous.get('damageable'))):
                                            continue
                                        w_dmg = previous['damageable']
                                        w_hp,w_mhp = 0,previous['peak_max_hp']
                                    else:
                                        w_hp,w_mhp = durability
                                    is_outer = (idx_w == w_cnt - 1)
                                    tag = "外墙" if is_outer else f"防线#{idx_w+1}"
                                    wall_full_name = f"LV{w_lvl} {side_label}{tag}"

                                    is_intact = w_hp > 0 and not destruction_handled
                                    same_wall = (previous.get('native') == wall_native and
                                                 previous.get('damageable') == w_dmg and previous.get('lvl') == w_lvl)
                                    prev_peak = previous.get('peak_max_hp', w_mhp) if same_wall and is_intact else w_mhp
                                    blessing = True if w_hp > w_mhp else worker_blessing
                                    effective_max_hp = wall_maximum(w_hp,w_mhp,bonus_mult,blessing,prev_peak)
                                    current = {
                                        "side": side_label, "name": wall_full_name,
                                        "intact": is_intact, "destroyed": destruction_handled,
                                        "x": wx, "lvl": w_lvl, "peak_max_hp": effective_max_hp,
                                        "damageable": w_dmg, "hp": w_hp,
                                        "class": wall_class, "native": wall_native,
                                        "last_seen": time.monotonic(),
                                    }
                                    current, breach = track_wall(previous, current)
                                    if breach and getattr(self,'_manual_demolitions',None):
                                        from building_demolition import is_manual_wall_destruction
                                        if is_manual_wall_destruction(self,wall_obj,previous):breach=None
                                    if breach:
                                        breach['dist'] = abs(wx-cam_x) if wx is not None else 0.0
                                        self.latest_breach = breach
                                    self.wall_records[wall_obj] = current
                                    if is_intact:
                                        live_walls.append(current)

                                    if wx is not None and visible_in_views(views, wx, 3.0,ratio=1/3):
                                        on_screen_structures.append({
                                            "uid": wall_obj,
                                            "_native": wall_native,
                                            "x": wx,
                                            "name": wall_full_name,
                                            "hp": max(0, w_hp),
                                            "max_hp": max(1, effective_max_hp),
                                            "type": "wall"
                                        })

            # DestroyWall unregisters before setting destructionHandled. Keep its
            # managed record briefly and read that native flag; upgrades alone are not breaches.
            now_walls = time.monotonic()
            for wall, previous in list(self.wall_records.items()):
                if wall in seen_walls:
                    continue
                if now_walls-previous.get('last_seen', 0) >= 2.0:
                    del self.wall_records[wall]
                    continue
                identity = self.read_mem(wall, 24)
                if not identity or len(identity) != 24:
                    continue
                klass = struct.unpack_from('<Q', identity)[0]
                native = struct.unpack_from('<Q', identity, 16)[0]
                if klass != previous.get('class') or native not in (0,previous.get('native')):
                    del self.wall_records[wall]
                    continue
                fields = read_wall_fields(self,wall,klass)
                if fields is not None and fields[3]:
                    _,level,damage,_ = fields
                    current = dict(previous,destroyed=True,intact=False,lvl=level,
                                   damageable=damage or previous.get('damageable'),native=native)
                    current['class'] = klass
                    current, breach = track_wall(previous, current, monotonic=now_walls)
                    if breach and getattr(self,'_manual_demolitions',None):
                        from building_demolition import is_manual_wall_destruction
                        if is_manual_wall_destruction(self,wall,previous):breach=None
                    if breach:
                        breach['dist'] = abs(previous['x']-cam_x) if previous['x'] is not None else 0.0
                        self.latest_breach = breach
                    self.wall_records[wall] = current

            # Scan Portals & Boss Cave
            portals_ptr = self.read_ptr(kingdom + 0x2A0)
            if portals_ptr:
                p_slots = self.read_ptr(portals_ptr + 0x18)
                p_cnt = self.read_int(portals_ptr + 0x24)
                if p_slots and p_cnt > 0:
                    for i in range(min(p_cnt, 30)):
                        slot = p_slots + 0x20 + i * 16
                        if self.read_int(slot) >= 0:
                            portal = self.read_ptr(slot + 8)
                            if portal:
                                px = self.get_transform_x(portal)
                                if px is not None and visible_in_views(views, px, 4.0):
                                    # Resolve Damageable: Portal._damageable is at 0x108
                                    p_dmg = self.read_ptr(portal + 0x108)
                                    cliff_state = self.read_ptr(portal + 0x170)
                                    if not p_dmg and cliff_state:
                                        p_dmg = self.read_ptr(cliff_state + 0x80)

                                    if p_dmg:
                                        php = self.read_int(p_dmg + 0x104)
                                        pmhp = self.read_int(p_dmg + 0x5C)
                                        portal_state = self.read_int(portal + 0x1A0)
                                        is_dead = bool(self.read_byte(p_dmg + 0x109))

                                        is_cliff = bool(cliff_state)
                                        is_beach = bool(self.read_ptr(portal + 0xD8))

                                        if is_cliff:
                                            base_name = self._pharaoh_cave_names.name(self,game,portal) or "Boss洞穴"
                                        elif is_beach:
                                            base_name = "码头传送门"
                                        else:
                                            base_name = "贪婪传送门"

                                        if portal_state == 2:
                                            tag = "已坍塌"
                                        elif portal_state == 3:
                                            tag = "重塑中"
                                        elif portal_state == 5 or is_dead or php <= 0:
                                            tag = "已摧毁"
                                        else:
                                            tag = None

                                        p_display_name = f"【{base_name}】{tag}" if tag else f"【{base_name}】"

                                        if pmhp <= 0 or php > pmhp:
                                            pmhp = max(1, php)

                                        # Display active health bar if portal is intact, being attacked, or crumbling
                                        if php > 0 or portal_state in (0, 1, 3):
                                            on_screen_structures.append({
                                                "x": px,
                                                "name": p_display_name,
                                                "hp": max(0, php),
                                                "max_hp": max(1, pmhp),
                                                "type": "cave" if is_cliff else "portal"
                                            })

            # Scan Base / Campfire
            castle = self.read_ptr(kingdom + 0x360)
            castle_native = self.read_ptr(castle+0x10) if castle else 0
            campfire_x = self.get_transform_x(castle) if castle_native else None
            if campfire_x is not None and math.isfinite(campfire_x) and visible_in_views(views, campfire_x, 3.0):
                on_screen_structures.append({
                    "x": campfire_x,
                    "uid": castle,
                    "_native": castle_native,
                    "name": "王国大本营",
                    "hp": 100,
                    "max_hp": 100,
                    "type": "base"
                })

        now = time.monotonic()
        if now >= getattr(self, '_hud_diagnostic_due', 0):
            self._hud_diagnostic_due = now + 15.0
            player = self.read_ptr(kingdom + 0x80)
            wallet = self.read_ptr(player + 0xF0) if player else 0
            money = {'coins': self.wallet_currency(wallet), 'gems': self.wallet_currency(wallet, 1)}
            construction_static = self.read_ptr(self.read_ptr(hud_slot(self, 0x3FF5720)) + 0xB8)
            wallet_static = self.read_ptr(self.read_ptr(hud_slot(self, 0x3FF6940)) + 0xB8)
            debug_logger.info('[NATIVE_STATE] wallet=%s native_infinite_money=%s auto_build=%s',
                money, self.read_byte(wallet_static), self.read_byte(construction_static))
            debug_logger.info('[HUD_STATE] cam_x=%.3f world_width=%.3f citizens=%d greeds=%d structures=%d bank=%s reads=%s',
                cam_x, cam_w, len(on_screen_citizens), len(on_screen_greeds), len(on_screen_structures),
                kingdom_stats, getattr(self, '_hud_read_count', None))
            debug_logger.info('[HUD_VIEWS] count=%d cameras=%s',len(views),
                [(v['player'],v['rect'],round(v['cam_x'],3),round(v['cam_w'],3)) for v in views])

        wall_identities = {}
        fronts = frontline_walls(live_walls,identities=wall_identities) if kingdom else {}
        return {
            'views': views,
            '_projection_process':projection_process,
            '_projection_scene':projection_scene,
            'front_walls': fronts,
            '_advisor_wall_identity': wall_identities,
            "cam_x": cam_x,
            "cam_w": cam_w,
            "cam_min_x": cam_min_x,
            "cam_max_x": cam_max_x,
            "bosses_left": bosses_left,
            "bosses_right": bosses_right,
            "on_screen_bosses": on_screen_bosses,
            "on_screen_greeds": on_screen_greeds,
            "on_screen_citizens": on_screen_citizens,
            "on_screen_structures": on_screen_structures,
            "steed": steed_info,
            "stats": kingdom_stats,
            "wallet_balances": self.capacity_balances(),
            "breach": self.latest_breach if (self.latest_breach and (time.time() - self.latest_breach["time"] < 8.0)) else None
        }

    def _is_in_hashset(self, hashset_ptr, item_ptr):
        if not hashset_ptr or not item_ptr:
            return False
        slots_arr = self.read_ptr(hashset_ptr + 0x18)
        last_idx = self.read_int(hashset_ptr + 0x24)
        if slots_arr:
            for i in range(last_idx):
                slot = slots_arr + 0x20 + i * 16
                if self.read_int(slot) >= 0:
                    if self.read_ptr(slot + 8) == item_ptr:
                        return True
        return False


# --- Transparent Click-Through Pixel-Art Game HUD & Boss Overlay ---
class BossOverlay:
    def __init__(self, root, hooker):
        self.hud_layout=Layout(load_profile(profile_path()))
        self.root = root
        self.hooker = hooker
        self.top = None
        self.canvas = None
        self.pulse = 0
        self.test_mode_end_time = 0
        self.hud_enabled = True
        self.radar_enabled = True
        self.boss_bar_enabled = True
        self.greed_bar_enabled = True
        self.citizen_bar_enabled = True
        self.structure_bar_enabled = True
        self.merge_bars_enabled = True
        self.stamina_bar_enabled = True
        self.stats_hud_enabled = True
        self.information_enabled = False
        self.information_background = True
        self.management_text_background = True
        self.facility_text_background = True
        self.map_master_enabled = True
        self.minimap_enabled = True
        self.minimap_background = True
        self.minimap_label_background = True
        self.minimap_zero_level = True
        self.minimap_trees = True
        self.minimap_workers = False
        self.minimap_farmers = False
        self.minimap_enemies = True
        self.minimap_mode = 'panorama'
        self.minimap_zoom = 1.0
        self.map_pan=MapPan()
        self.map_popup=None
        self.minimap_icon_layout = 'ground'
        self.minimap_icon_pack = 'builtin'
        self.clock_enabled = True
        self.minimap_fog = False
        self.minimap_auto_fold = False
        self.minimap_collapsed = False
        self.map_rest = MapRestState()
        self.hotkey_deck_enabled = True
        self.shortcut_deck_fields = DEFAULT_SHORTCUT_FIELDS
        self.sound_enabled = False
        self._alert_cues = AlertCues()
        self.is_visible = False
        self.integrity_ok = check_runtime_integrity()
        self.last_rect = None
        self.last_owner_hwnd = None
        self.smooth_cam_min_x = None
        self.smooth_cam_w = None
        self.motion_clock = MotionClock()

    def ensure_window(self):
        if self.top is not None and self.top.winfo_exists():
            return
        self.top = tk.Toplevel(self.root)
        self.top.overrideredirect(True)
        self.top.attributes("-transparentcolor", "#010101")
        self.top.configure(bg="#010101")
        self.top.withdraw()
        self.is_visible = False
        self.last_rect = None

        self.canvas = RetainedHUDCanvas(self.top, bg="#010101", highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self._split_canvases = {}

    def hide(self):
        self._release_hud_composition()
        self._map_draw_context=None
        self._map_motion=MapMotion()
        self._record_hud_backend('off','hud_hidden')
        self.motion_clock.close()
        if self.top is not None and self.top.winfo_exists() and self.last_rect is not None:
            from map_focus_hud import clear_map_focus
            from warning_wave import clear_warning_waves
            clear_map_focus(self.canvas)
            clear_warning_waves(self.canvas)
            for child in getattr(self,'_split_canvases',{}).values():
                clear_map_focus(child)
                clear_warning_waves(child)
            self.canvas.delete("all")
            self.canvas._map_hitboxes = ()
            self.canvas._map_details = ()
            self.canvas._map_gesture_area = None
            self.canvas._garrison_card_hit = None
            for child in getattr(self, '_split_canvases', {}).values():
                child.delete('all')
                child._garrison_card_hit = None
            self.top.withdraw()
            self.is_visible = False
            self.last_rect = None

    def suspend_display(self):
        # Keep the native frame and retained layout warm across focus changes.
        if self.is_visible:
            self.top.withdraw()
            self.is_visible = False
        self.motion_clock.set_active(False)

    def set_hud_focus(self, hwnd, visible):
        state = hwnd, visible
        if state != getattr(self, '_hud_focus_state', None):
            self._hud_auxiliary, self._hud_focus_state = hwnd, state
            composition = getattr(self, '_hud_composition', None)
            if composition:
                composition.set_focus(*state)

    def apply_click_through(self, game_hwnd=None):
        """Set the pass-through style on the layered top-level window."""
        if not self.top or not self.top.winfo_exists():
            return
        hwnd = self.top.winfo_id()
        root_hwnd = user32.GetAncestor(hwnd, 2) # GA_ROOT = 2
        if not root_hwnd:
            root_hwnd = hwnd
        self._hud_input_surface = root_hwnd
        
        # Only modify the root desktop top-level window. DO NOT touch the child `hwnd`!
        # Applying WS_EX_LAYERED to child `hwnd` causes Windows DWM to render it as a solid opaque black box!
        target_style = WS_EX_TRANSPARENT | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW
        try:
            cur_style = user32.GetWindowLongW(root_hwnd, GWL_EXSTYLE)
            if (cur_style & target_style) != target_style:
                user32.SetWindowLongW(root_hwnd, GWL_EXSTYLE, cur_style | target_style)
        except Exception:
            pass

        stack_hud_over_game(user32, root_hwnd, game_hwnd)

    def _draw_structure_bar(self, s_item, sy, gw, object_scale, structure_title_offset):
        from hud_layout import world_transform

        shp = max(0, s_item["hp"])
        smhp = max(1, s_item["max_hp"], shp)
        sratio = max(0.0, min(1.0, shp / smhp))
        sx = s_item["sx"]
        self.canvas._hud_card_transform=world_transform(sx,sy,object_scale)
        sw_bar, sh_bar = 110, 10
        bx_s = sx - sw_bar // 2
        if self.canvas.world_bar_intersects(bx_s, bx_s+sw_bar, gw):
            s_type = s_item.get("type", "wall")
            is_enemy = (s_type in ("portal", "cave"))

            if s_type == "cave":
                fill_col = "#D32F2F"
                hi_col = "#FF5252"
                frame_border = "#FF1744"
                title_col = "#FF5252"
            elif s_type == "portal":
                fill_col = "#8E24AA"
                hi_col = "#BA68C8"
                frame_border = "#AB47BC"
                title_col = "#E1BEE7"
            else:
                fill_col = "#2ECC71" if sratio > 0.6 else ("#F39C12" if sratio > 0.25 else "#E74C3C")
                hi_col = "#A9DFBF" if sratio > 0.6 else ("#FAD7A0" if sratio > 0.25 else "#F1948A")
                frame_border = "#9D6541"
                title_col = "#FFD700"

            self.canvas.create_rectangle(bx_s - 1, sy - 1, bx_s + sw_bar + 1, sy + sh_bar + 1, fill="#1E1612", outline="#2D201A", width=1)
            self.canvas.create_rectangle(bx_s, sy, bx_s + sw_bar, sy + sh_bar, fill="#342824", outline=frame_border, width=1)
            sfw = int((sw_bar - 2) * sratio)
            if sfw > 0:
                self.canvas.create_rectangle(bx_s + 1, sy + 1, bx_s + 1 + sfw, sy + sh_bar - 1, fill=fill_col, outline="")
                self.canvas.create_rectangle(bx_s + 1, sy + 1, bx_s + 1 + sfw, sy + 3, fill=hi_col, outline="")
            pct_str = f"{int(sratio * 100)}%"
            s_label = "完好" if s_item.get("type") == "base" else f"{shp}/{smhp} ({pct_str})"
            self.canvas.create_text(sx, sy - structure_title_offset, text=s_item['name'], fill=title_col, font=(PIXEL_FONT_FAMILY, 9, "bold" if is_enemy else "normal"))
            self.canvas.create_text(sx, sy + sh_bar // 2, text=s_label, fill="#FFFFFF", font=(PIXEL_FONT_FAMILY, 8))

    def _world_bar_width(self, item, bar_width):
        label = item.get("label", item.get("name", ""))
        font = (PIXEL_FONT_FAMILY, 9 if bar_width == 124 else 8, 'normal')
        text_width = self.canvas.text_width(str(label), font)
        return max(item.get("bar_w",bar_width),text_width+16)*getattr(self.canvas,'_hud_world_scale',1.)

    def compute_avoidance_tiers(self, items, bar_width=72, max_tiers=5, occupied_grid=None, h_margin=24,
                                prefer_existing=True):
        """
        Computes staggered vertical tier offsets (0, 1, 2, 3...) for horizontally clustered items.
        Takes into account the FULL width (both text label and health bar) and FULL vertical height
        (approx 34px per tier) with cross-category spatial collision detection across structures,
        bosses, citizens, and greedlings.
        """
        if not items:
            return []

        if occupied_grid is None:
            occupied_grid = [[] for _ in range(max_tiers)]
        while len(occupied_grid) < max_tiers:
            occupied_grid.append([])

        sorted_indices = sorted(range(len(items)), key=lambda i: items[i].get("sx", 0))
        item_tiers = {}

        for idx in sorted_indices:
            sx = items[idx].get("sx", 0)
            label = items[idx].get("label", items[idx].get("name", ""))
            eff_w = self._world_bar_width(items[idx],bar_width)

            left_edge = sx - eff_w // 2 - h_margin
            right_edge = sx + eff_w // 2 + h_margin

            key = (items[idx].get('uid', items[idx].get('ptr', label)), bar_width)
            preferences = getattr(self, '_tier_preferences', {})
            preferred = preferences.get(key) if prefer_existing else None
            order = list(range(len(occupied_grid)))
            if preferred in order:
                order.remove(preferred)
                order.insert(0, preferred)
            chosen_tier = None
            for t in order:
                collision = False
                for (ex_left, ex_right) in occupied_grid[t]:
                    if not (right_edge < ex_left or left_edge > ex_right):
                        collision = True
                        break
                if not collision:
                    chosen_tier = t
                    break

            if chosen_tier is None:
                occupied_grid.append([])
                chosen_tier = len(occupied_grid) - 1

            occupied_grid[chosen_tier].append((left_edge, right_edge))
            item_tiers[idx] = chosen_tier
            if len(preferences) > 2048:
                preferences.clear()
            preferences[key] = chosen_tier
            self._tier_preferences = preferences

        return [item_tiers[i] for i in range(len(items))]

    def fit_world_tiers(self, items, bar_width, max_tiers, grid, bar_y, top, spread_width=None):
        if not items:
            return []
        prior = [len(lane) for lane in grid]
        tiers = self.compute_avoidance_tiers(items, bar_width, max_tiers, grid)
        if bar_y(0) < top or bar_y(max(tiers)) >= top:
            return tiers
        # Reuse the measured text/bar widths and trim the optional padding
        # when the normal grid would put labels above the player's viewport.
        for lane, used in zip(grid, prior):
            del lane[used:]
        del grid[len(prior):]
        tiers = self.compute_avoidance_tiers(items, bar_width, max_tiers, grid, h_margin=4,
                                             prefer_existing=False)
        if spread_width is not None and bar_y(max(tiers)) < top:
            self._place_overflow_units(items,tiers,grid,bar_width,spread_width,bar_y,top)
        return tiers

    def _place_overflow_units(self, items, tiers, grid, bar_width, width, bar_y, top):
        # A crowd with merging off can exhaust a single column. Place its
        # remaining labels in the nearest visible gaps beside that column.
        last = next(i for i in range(len(grid)) if bar_y(i)<top)
        del grid[last:]
        for index,tier in enumerate(tiers):
            if tier < last:
                continue
            item = items[index]
            sx = item['sx']
            half = self._world_bar_width(item,bar_width)/2+4
            nearest = None
            for row,lane in enumerate(grid):
                start = 4+half
                for left,right in (*sorted(lane),(width-4,width)):
                    end = left-half
                    if start < end:
                        x = min(max(sx,start),end)
                        rank = abs(x-sx)+abs(row-min(tier,last-1))*8
                        if nearest is None or rank < nearest[0]:
                            nearest = rank,row,x
                    start = max(start,right+half)
            tiers[index] = None
            if nearest is not None:
                _,row,x = nearest
                item['sx'] = x
                tiers[index] = row
                grid[row].append((x-half,x+half))


    def cluster_and_merge_greeds(self, items, gw, cam_min_x, cam_w, cluster_dist_px=48):
        """
        Clusters and aggregates horizontally grouped greedlings of the same type.
        Returns clean, non-overlapping cluster summary items with combined health.
        """
        if not items:
            return []
        for it in items:
            it["sx"] = gw * ((it["x"] - cam_min_x) / cam_w if cam_w > 0 else 0.5)

        if not self.merge_bars_enabled:
            return [cluster_health({
                "name": it.get("name", "普通小怪"),
                "count": 1,
                "_actor_pose": it.get("_actor_pose"),
                "uid": it.get("uid", it.get("x")),
                "sx": it["sx"],
                "hp": max(0, it.get("hp", 1)),
                "max_hp": max(1, it.get("max_hp", 1)),
                "bar_w": 54,
                "label": f"[{it.get('name', '普通小怪')}] {max(0, it.get('hp', 1))}/{max(1, it.get('max_hp', 1))}"
            },[it]) for it in items]

        groups = {}
        for it in items:
            name = it.get("name", "普通小怪")
            groups.setdefault((name,health_mode(it)), []).append(it)

        merged_clusters = []
        for (name, mode), g_items in groups.items():
            g_items.sort(key=lambda x: x["sx"])
            merged_clusters.extend(merge_bar_group(
                g_items, cluster_dist_px, self.canvas, (PIXEL_FONT_FAMILY, 8),
                lambda members: self._build_greed_cluster(name, members), name=lambda _: name, mode=mode,
            ))

        merged_clusters.sort(key=lambda c: c["sx"])
        return merged_clusters

    def _build_greed_cluster(self, name, items):
        count = len(items)
        sx = sum(x["sx"] for x in items) / count
        total_hp = sum(max(0, x.get("hp", 1)) for x in items)
        total_mhp = sum(max(1, x.get("max_hp", 1)) for x in items)
        bar_w = 66 if count > 1 else 54
        label = bar_label(name, count, total_hp, total_mhp)
        return cluster_health({
            "name": name,
            "count": count,
            "_actor_pose": items[0].get("_actor_pose") if count==1 else None,
            "uid": tuple(sorted(it.get("uid", it.get("x", 0)) for it in items)),
            "sx": sx,
            "hp": total_hp,
            "max_hp": total_mhp,
            "bar_w": bar_w,
            "label": label
        },items)

    def cluster_and_merge_citizens(self, items, gw, cam_min_x, cam_w, cluster_dist_px=48):
        """
        Clusters and aggregates horizontally grouped citizens of the same profession/role.
        Returns clean, aggregated health bars with combined hitpoints and coins.
        """
        if not items:
            return []
        for c in items:
            c["sx"] = gw * ((c["x"] - cam_min_x) / cam_w if cam_w > 0 else 0.5)

        if not self.merge_bars_enabled:
            return [cluster_health({
                "name": c.get("name", "子民"),
                "role": c.get("role", "citizen"),
                "color": c.get("color", "#58D68D"),
                "text_color": c.get("text_color", "#A9DFBF"),
                "count": 1,
                "_actor_pose": c.get("_actor_pose"),
                "uid": c.get("uid", c.get("x")),
                "sx": c["sx"],
                "hp": max(0, c.get("hp", 1)),
                "max_hp": max(1, c.get("max_hp", 1)),
                "coins": c.get("coins", 0),
                "bar_w": 56,
                "label": f"[{c.get('name', '子民')}] {max(0, c.get('hp', 1))}/{max(1, c.get('max_hp', 1))} (持币:{c.get('coins', 0)})" if c.get("coins", 0) > 0 else f"[{c.get('name', '子民')}] {max(0, c.get('hp', 1))}/{max(1, c.get('max_hp', 1))}"
            },[c]) for c in items]

        groups = {}
        for c in items:
            role = c.get("role") or c.get("name", "citizen")
            kind = c.get("name") if role=="hermit" else None
            groups.setdefault((role,kind,health_mode(c)), []).append(c)

        merged_clusters = []
        for (_, _, mode), g_items in groups.items():
            g_items.sort(key=lambda x: x["sx"])
            merged_clusters.extend(merge_bar_group(
                g_items, cluster_dist_px, self.canvas, (PIXEL_FONT_FAMILY, 8),
                self._build_citizen_cluster, name=lambda item: item.get("name", "子民"), mode=mode, citizen=True,
            ))

        merged_clusters.sort(key=lambda c: c["sx"])
        return merged_clusters

    def _build_citizen_cluster(self, items):
        count = len(items)
        sx = sum(x["sx"] for x in items) / count
        total_hp = sum(max(0, x.get("hp", 1)) for x in items)
        total_mhp = sum(max(1, x.get("max_hp", 1)) for x in items)
        total_coins = sum(x.get("coins", 0) for x in items)
        first = items[0]
        name = first.get("name", "子民")
        bar_w = 70 if count > 1 else 56
        label = bar_label(name, count, total_hp, total_mhp, total_coins)
        return cluster_health({
            "name": name,
            "role": first.get("role", "citizen"),
            "color": first.get("color", "#58D68D"),
            "text_color": first.get("text_color", "#A9DFBF"),
            "count": count,
            "_actor_pose": items[0].get("_actor_pose") if count==1 else None,
            "uid": tuple(sorted(it.get("uid", it.get("x", 0)) for it in items)),
            "sx": sx,
            "hp": total_hp,
            "max_hp": total_mhp,
            "coins": total_coins,
            "bar_w": bar_w,
            "label": label
        },items)

    def trigger_test_mode(self, duration=5.0):
        self.test_mode_end_time = time.time() + duration

    def notify_workshop(self, message, enabled):
        self.workshop_notice = (message, bool(enabled), time.monotonic() + 4.0)

    def workshop_notice_active(self):
        notice = getattr(self, 'workshop_notice', None)
        return bool(notice and time.monotonic() < notice[2])

    def draw_workshop_notice(self, width, height):
        if not self.workshop_notice_active():
            return
        message, enabled, _ = self.workshop_notice
        cx, cy = width // 2, max(68, min(160, int(height * .17)))
        color = '#86EFAC' if enabled else '#CBD5E1'
        text = self.canvas.create_text(cx, cy, text=message, width=max(120, min(620, width-64)),
            fill=color, font=(PIXEL_FONT_FAMILY, 10), tags='workshop_notice')
        box = self.canvas.bbox(text)
        if box:
            x1, y1, x2, y2 = box
            panel = self.canvas.create_rectangle(x1-18, y1-12, x2+18, y2+12,
                fill='#281E18', outline='#784B2E', width=2, tags='workshop_notice')
            self.canvas.tag_lower(panel, text)

    def _release_hud_composition(self):
        composition = getattr(self,'_hud_composition',None)
        if composition:
            composition.close()
            self._hud_composition = None
        if getattr(self,'_native_layout_active',False):
            self._native_layout_active = False
            if self.top and self.top.winfo_exists():
                self.top.attributes('-transparentcolor','#010101')
                self.top.attributes('-alpha',1.)
        self._native_layout_input = None
        self._native_input = EMPTY_INPUT

    def _record_hud_backend(self, mode, reason):
        value = mode, reason
        if value != getattr(self,'_hud_backend',None):
            self._hud_backend = value
            debug_logger.info('[HUD_BACKEND] mode=%s reason=%s',mode,reason)

    def _sample_hud_backend(self):
        composition = self._hud_composition
        state = composition.presenter.state()
        self._native_input = composition.shown_inputs(state)
        if state.result<0:
            self._native_rejected = f'present_error_0x{state.result&0xffffffff:08X}'
            return False
        if state.revision:
            self._record_hud_backend('native','frame_presented')
        else:
            self._record_hud_backend('waiting','waiting_for_native_frame')
        return True

    def _prepare_hud_composition(self, status, rect, is_testing):
        factory = getattr(self,'_hud_composition_factory',None)
        if is_testing or not self.hud_enabled:
            self._release_hud_composition()
            self._record_hud_backend('legacy','hud_preview' if is_testing else 'fixed_status_only')
            return False
        request = getattr(self,'_native_rejected',None)
        if '--legacy-hud' in sys.argv:
            request = 'explicit_compatibility'
        if not request and time.perf_counter() < getattr(self,'_native_retry_at',0):
            request = 'native_first_frame_retry_pending'
        if not request:
            request = camera_unavailable_reason(self.hooker,status or {},rect)
        if request:
            self._release_hud_composition()
            self._record_hud_backend('legacy',request)
            return False
        from pathlib import Path
        from installation_profile import _application_directory
        try:
            composition = getattr(self,'_hud_composition',None)
            if composition is None:
                path = Path(getattr(sys,'_MEIPASS',_BASE_DIR))/'hud_compositor.dll'
                composition = self._hud_composition = factory() if factory else HudComposition(path)
            rate = self.motion_clock.monitor_rate(rect[0], time.monotonic())
            fingerprint = getattr(self.hooker,'fingerprint_report',None) or {}
            verified = fingerprint.get('compatibility',{}).get('verified')
            build = fingerprint.get('files',{}).get('GameAssembly.dll',{}).get('sha256') if verified else ''
            focus_state = getattr(self, '_hud_focus_state', None)
            if focus_state:
                composition.set_focus(*focus_state)
            if composition.configure(self.hooker,status,rect,rate,build,
                                     _application_directory()/'crownwatch-hud-timing.json'):
                if not self._sample_hud_backend():
                    raise OSError(self._native_rejected)
                if not getattr(self,'_native_layout_active',False):
                    self.top.attributes('-alpha',0.)
                    self.top.attributes('-transparentcolor','')
                self._native_layout_active = True
                return True
        except FirstFrameTimeout:
            self._native_retry_at = time.perf_counter() + 4.
            self._release_hud_composition()
            self._record_hud_backend('legacy','native_first_frame_retry_pending')
            return False
        except (AttributeError,OSError,ValueError,TypeError,MemoryError):
            self._native_rejected = getattr(self,'_native_rejected',None) or 'native_initialization_or_present_failed'
            debug_logger.warning('[HUD_COMPOSITION] Falling back to retained canvas',exc_info=True)
        self._release_hud_composition()
        self._record_hud_backend('legacy',getattr(self,'_native_rejected','renderer_unavailable'))
        return False

    def update_overlay(self, status, cheat_states=None, monarch_speed=1.0, npc_speed=1.0):
        if not self.hud_enabled and not self.workshop_notice_active() and not (status or {}).get('wallet_balances'):
            self.hide()
            return

        is_testing = time.time() < self.test_mode_end_time

        # Check process connection (if disconnected and not in test preview, withdraw HUD immediately)
        if not is_testing:
            if not self.hooker.h_process or not self.hooker.pid:
                self.hide()
                return

        # Check game window status
        game_hwnd, gx, gy, gw, gh = self.hooker.get_game_window_rect()

        if not is_testing:
            if not game_hwnd or gw < 200 or gh < 200:
                self.hide()
                return

            if user32.IsIconic(game_hwnd):
                self.hide()
                return

            fg_hwnd = user32.GetForegroundWindow()
            if not hud_foreground_owned(user32, fg_hwnd, game_hwnd):
                self.suspend_display()
                return

            composition = getattr(self, '_hud_composition', None)
            if (status and status.get('_projection_pending') and self.hud_enabled and composition
                    and getattr(self, '_native_layout_active', False)
                    and not getattr(self, '_native_rejected', None) and '--legacy-hud' not in sys.argv
                    and composition.retain_during_camera_gap(self.hooker, status, (game_hwnd, gx, gy, gw, gh))
                    and self._sample_hud_backend()):
                self._native_input = EMPTY_INPUT
                return

        # Extract components
        left_boss = None
        right_boss = None
        on_screen_bosses = []
        on_screen_greeds = []
        on_screen_citizens = []
        on_screen_structures = []
        steed = None
        stats = None
        cam_min_x_raw = -120.0
        cam_w_raw = 20.0

        breach_alert = None
        if is_testing:
            breach_alert = {"side": "左侧", "name": "LV3 左侧外石墙", "dist": 38.0, "time": time.time()}
            if self.radar_enabled:
                left_boss = {"dist": 48.0, "name": "巨魔Boss (测试)"}
                right_boss = {"dist": 65.0, "name": "重锤Boss (测试)"}
            if self.boss_bar_enabled:
                on_screen_bosses = [{
                    "name": "巨型皇冠重锤怪 (Crusher)",
                    "hp": 68,
                    "max_hp": 80,
                    "x": -110.0
                }]
            if self.greed_bar_enabled:
                # Clustered greedlings showcasing smart merging (e.g. 贪婪小怪 x3)
                on_screen_greeds = [
                    {"name": "贪婪小怪", "hp": 1, "max_hp": 1, "x": -115.0},
                    {"name": "贪婪小怪", "hp": 1, "max_hp": 1, "x": -114.8},
                    {"name": "贪婪小怪", "hp": 1, "max_hp": 1, "x": -114.6},
                    {"name": "面具贪婪", "hp": 5, "max_hp": 7, "x": -114.7},
                    {"name": "强壮小怪", "hp": 3, "max_hp": 4, "x": -110.5}
                ]
            if self.citizen_bar_enabled:
                # Clustered citizens showcasing smart merging (e.g. 游侠 x3, 工匠 x2)
                on_screen_citizens = [
                    {"name": "游侠", "role": "archer", "color": "#4DD0E1", "text_color": "#80DEEA", "hp": 1, "max_hp": 1, "coins": 2, "x": -118.0},
                    {"name": "游侠", "role": "archer", "color": "#4DD0E1", "text_color": "#80DEEA", "hp": 1, "max_hp": 1, "coins": 3, "x": -117.8},
                    {"name": "游侠", "role": "archer", "color": "#4DD0E1", "text_color": "#80DEEA", "hp": 1, "max_hp": 1, "coins": 1, "x": -117.6},
                    {"name": "工匠", "role": "worker", "color": "#FFB74D", "text_color": "#FFE082", "hp": 1, "max_hp": 1, "coins": 1, "x": -115.0},
                    {"name": "工匠", "role": "worker", "color": "#FFB74D", "text_color": "#FFE082", "hp": 1, "max_hp": 1, "coins": 0, "x": -114.8},
                    {"name": "农夫", "role": "farmer", "color": "#81C784", "text_color": "#C8E6C9", "hp": 1, "max_hp": 1, "coins": 8, "x": -110.5},
                    {"name": "难民", "role": "beggar", "color": "#A1887F", "text_color": "#D7CCC8", "hp": 1, "max_hp": 1, "coins": 0, "x": -106.0}
                ]
            if self.structure_bar_enabled:
                on_screen_structures = [
                    {"name": "LV5 右侧外墙", "hp": 400, "max_hp": 400, "x": -118.0, "type": "wall"},
                    {"name": "【Boss洞穴】悬崖母巢", "hp": 315, "max_hp": 420, "x": -112.5, "type": "cave"}
                ]
            if self.stamina_bar_enabled:
                steed = {"stamina": 1.0, "well_fed": 32.0, "tired": 0.0}
            if self.stats_hud_enabled:
                stats = {"archers": 22, "workers": 26, "farmers": 10, "beggars": 6, "banker_held": 18, "bank_gold": 80}
            cam_min_x_raw = -120.0
            cam_w_raw = 20.0
        elif status:
            if self.radar_enabled:
                if status.get("bosses_left"):
                    left_boss = status["bosses_left"][0]
                if status.get("bosses_right"):
                    right_boss = status["bosses_right"][0]
            if self.boss_bar_enabled and status.get("on_screen_bosses"):
                on_screen_bosses = status["on_screen_bosses"]
            if self.greed_bar_enabled and status.get("on_screen_greeds"):
                on_screen_greeds = status["on_screen_greeds"]
            if self.citizen_bar_enabled and status.get("on_screen_citizens"):
                on_screen_citizens = status["on_screen_citizens"]
            if self.structure_bar_enabled and status.get("on_screen_structures"):
                on_screen_structures = status["on_screen_structures"]
            if self.stamina_bar_enabled and status.get("steed"):
                steed = status["steed"]
            if self.stats_hud_enabled and status.get("stats"):
                stats = status["stats"]
            if status.get("breach"):
                breach_alert = status["breach"]
            cam_min_x_raw = status.get("cam_min_x", 0.0)
            cam_w_raw = status.get("cam_w", 20.0)
            if self.hud_enabled and self.sound_enabled:
                self._alert_cues.threats(self,status,self.radar_enabled,time.monotonic())

        cam_min_x = cam_min_x_raw
        cam_w = cam_w_raw

        central_bosses = on_screen_bosses
        if self.boss_bar_enabled and not central_bosses and status and not is_testing:
            distant = status.get('bosses_left', []) + status.get('bosses_right', [])
            central_bosses = sorted(distant, key=lambda boss: boss.get('dist', float('inf')))

        # Check if anything needs to be drawn
        advisor = (status or {}).get('advisor') or {}
        world_ready = not (status or {}).get('_projection_pending')
        advisor_content = self.hud_enabled and (
            (world_ready and (advisor.get('construction') or any((status or {}).get(key)
                for key in ('payment_cues', 'upgrade_cues', 'hermit_cues','wall_card_garrisons')))) or
            advisor.get('construction_list') or getattr(self, 'advisor_frontline', {}) or
            getattr(self,'campaign_battle',None) or getattr(self,'campaign_blessings',()) or
            (getattr(self, 'advisor_skills', False) and self.stamina_bar_enabled and
             any(advisor.get('skills', {}).values())))
        has_content = bool(
            advisor_content or self.workshop_notice_active() or (not self.integrity_ok) or
            left_boss or right_boss or central_bosses or
            (world_ready and (on_screen_greeds or on_screen_citizens or on_screen_structures)) or
            breach_alert or
            (steed and (steed.get("well_fed", 0) > 0 or steed.get("stamina", 1.0) < 0.99 or is_testing)) or
            stats or (status and status.get('wallet_balances')) or
            (status and status.get('navigation') and (self.minimap_enabled or self.clock_enabled or
                (getattr(self, 'map_master_enabled', True) and getattr(self, 'information_enabled', False)))) or
            (self.hotkey_deck_enabled and (cheat_states or is_testing))
        )

        if not has_content:
            self.hide()
            return

        # If in test mode and game not running, preview in a reasonable box
        if is_testing and not game_hwnd:
            # Keep Tk's coordinate space and use the available display instead
            # of crowding every example into a fixed 1280x720 central box.
            sw = self.root.winfo_screenwidth()
            sh = self.root.winfo_screenheight()
            gw, gh = max(200, sw - 64), max(200, sh - 96)
            gx = (sw - gw) // 2
            gy = (sh - gh) // 2

        self.ensure_window()
        cur_rect = (gx, gy, gw, gh)
        native = self._prepare_hud_composition(status,(game_hwnd,*cur_rect),is_testing)
        self._native_layout_input = (status,cheat_states,monarch_speed,npc_speed) if native else None

        top_hwnd = self.top.winfo_id()
        root_hwnd = user32.GetAncestor(top_hwnd, 2) or top_hwnd

        if cur_rect != self.last_rect:
            self.top.geometry(f"{gw}x{gh}+{gx}+{gy}")
            self.canvas.config(width=gw, height=gh)
            user32.SetWindowPos(root_hwnd, None, gx, gy, gw, gh, 0x0014)  # NOACTIVATE | NOZORDER
            self.last_rect = cur_rect

        showing = not self.is_visible
        if showing:
            self.apply_click_through(None if is_testing else game_hwnd)
            self.top.deiconify()
            self.top.update_idletasks()
            self.is_visible = True

        owner_state = (game_hwnd, cur_rect, is_testing)
        if not showing and owner_state != self.last_owner_hwnd:
            self.apply_click_through(None if is_testing else game_hwnd)
        self.last_owner_hwnd = owner_state

        views = (status or {}).get('views', ()) if not is_testing else ()
        self._map_draw_context=None
        if status and self.minimap_enabled and getattr(self,'map_master_enabled',True) and status.get('navigation'):
            status=dict(status,navigation=self.prepare_map_motion(status,time.perf_counter()))
        tracked = None
        if views and world_ready:
            tracked = {name for name, enabled in (
                ('on_screen_greeds', self.greed_bar_enabled), ('on_screen_citizens', self.citizen_bar_enabled),
                ('on_screen_structures', self.structure_bar_enabled or status.get('wall_card_garrisons')), ('bosses', self.boss_bar_enabled or self.radar_enabled)
            ) if enabled}
        from building_card_hud import ridge_margin
        split = len(views)>1
        main_canvas = self.canvas
        main_canvas._native_card_render = native
        card_options = getattr(self,'building_card_options',None)
        card_alpha = bool(world_ready and self.hud_enabled and card_options and
                          card_options.appearance.skin.blend=='alpha')
        if not split:
            for child in getattr(self, '_split_canvases', {}).values():
                child._campaign_battle_hit=None
                child._campaign_blessings_hit=None
                child._garrison_card_hit=None
                child.configure_card_composition(False)
                if child.winfo_manager():child.place_forget()
            if native:
                manager = main_canvas.winfo_manager()
                geometry = 0,0,gw,gh
                if manager=='pack':
                    main_canvas.pack_forget()
                if manager!='place' or getattr(self,'_single_canvas_geometry',None)!=geometry:
                    main_canvas.place(x=0,y=0,width=gw,height=gh)
                    self._single_canvas_geometry=geometry
            elif main_canvas.winfo_manager()!='pack':
                if main_canvas.winfo_manager()=='place':
                    main_canvas.place_forget()
                main_canvas.pack(fill="both", expand=True)
            single = viewport_status(status, views[0], track_world=tracked,
                                     card_margin=ridge_margin(gw,views[0]['cam_w'])) if views else status
            main_canvas.configure_card_composition(card_alpha,root_hwnd,(gx,gy),(gw,gh))
            self._draw_hud_frame(single, gw, gh, cheat_states, monarch_speed, npc_speed, is_testing)
            return
        if main_canvas.winfo_manager()=='place':main_canvas.place_forget()
        elif main_canvas.winfo_manager():main_canvas.pack_forget()
        main_canvas._campaign_battle_hit=None
        main_canvas._campaign_blessings_hit=None
        main_canvas._garrison_card_hit=None
        main_canvas.configure_card_composition(False)
        main_canvas.begin_frame(); main_canvas.end_frame()
        canvases = getattr(self, '_split_canvases', {})
        self._split_canvases = canvases
        hitboxes = []
        map_details = []
        used = set()
        previous_preferences = getattr(self, '_tier_preferences', {})
        garrison_player = None
        nav = status.get('navigation') or {}
        if (getattr(self,'garrison_card',None) and self.hud_enabled and self.minimap_enabled and
                getattr(self,'map_master_enabled',True) and not self.minimap_collapsed and nav.get('bounds')):
            last = views[-1]
            _,_,map_width,map_view_height = pixel_viewport(last['rect'],gw,gh)
            height_above_map = map_view_height-navigation_height(map_width,self.minimap_mode,self.minimap_zoom,True)
            garrison_player = views[0]['player'] if height_above_map < 170 else last['player']
        self._construction_list_batch=[]
        map_area=None
        try:
            for index, view in enumerate(views):
                player = view['player']; used.add(player)
                child = canvases.get(player)
                if child is None:
                    child = canvases[player] = RetainedHUDCanvas(self.top, bg="#010101", highlightthickness=0)
                x,y,width,height = pixel_viewport(view['rect'],gw,gh)
                geometry=(x,y,width,height)
                if getattr(child,'_viewport_geometry',None)!=geometry:
                    child.place(x=x,y=y,width=width,height=height)
                    child._viewport_geometry=geometry
                elif not child.winfo_manager():
                    child.place(x=x,y=y,width=width,height=height)
                self.canvas=child
                child._native_card_render = native
                child.configure_card_composition(card_alpha,root_hwnd,(gx+x,gy+y),(width,height))
                self._tier_preferences=getattr(child,'_tier_preferences',{})
                frame=viewport_status(status,view,shared_top=index==0,shared_bottom=index==len(views)-1,
                                      track_world=tracked,card_margin=ridge_margin(width,view['cam_w']))
                frame['_garrison_on_this_view'] = player==garrison_player
                self._draw_hud_frame(frame,width,height,cheat_states,monarch_speed,npc_speed,False)
                if frame.get('_shared_bottom') and self.map_popup and self.map_popup.get('_bounds'):
                    a,b,c,d=self.map_popup['_bounds'];self.map_popup['_input_bounds']=(a+x,b+y,c+x,d+y)
                child._tier_preferences=self._tier_preferences
                hitboxes.extend((a+x,b+y,c+x,d+y,target,scope) for a,b,c,d,target,scope in getattr(child,'_map_hitboxes',()))
                map_details.extend((a+x,b+y,c+x,d+y,label,scope) for a,b,c,d,label,scope in getattr(child,'_map_details',()))
                if frame.get('_shared_bottom') and getattr(child,'_map_gesture_area',None):
                    a,b,c,d,left,right,*tail=child._map_gesture_area
                    map_area=(a+x,b+y,c+x,d+y,left+x,right+x,*tail)
            for player,child in canvases.items():
                if player not in used:
                    child._campaign_battle_hit=child._campaign_blessings_hit=child._garrison_card_hit=None
                    child.configure_card_composition(False)
                    child.place_forget()
            # A job visible in either viewport already has its world meter.
            # Only after all views have painted can the shared list be filtered.
            visible=frozenset(uid for player in used for uid in getattr(canvases[player],'_construction_visible_uids',()))
            from construction_overlay import draw_construction_lists
            for canvas,rows,width,height,options in self._construction_list_batch:
                draw_construction_lists(canvas,rows,width,height,PIXEL_FONT_FAMILY,visible_uids=visible,**options)
        finally:
            self._construction_list_batch=None
            self.canvas=main_canvas
            self._tier_preferences=previous_preferences
            # The mouse worker receives only complete, window-relative regions.
            main_canvas._map_hitboxes=tuple(hitboxes)
            main_canvas._map_details=tuple(map_details)
            main_canvas._map_gesture_area=map_area

    def _draw_hud_frame(self, status, gw, gh, cheat_states, monarch_speed, npc_speed, is_testing):
        owner=getattr(self,'hud_layout',None)
        if owner is not None:
            if getattr(self.canvas,'_hud_layout_revision',None)!=owner.revision:
                self.canvas._hud_layout=Layout(owner.profile)
                self.canvas._hud_layout_revision=owner.revision
                self.canvas._hud_layout_images={}
            self.canvas._hud_layout.bounds.clear()
        self.canvas._hud_view_height=gh
        self.canvas._hud_view_width=gw
        from hud_style import prepare_card_style
        prepare_card_style(self.canvas,gw,gh*(2 if (status or {}).get('_split_hud') else 1))
        self.canvas._hud_card_transform=None
        self.canvas._construction_visible_uids=frozenset()
        self.canvas._minimap_wave_bounds=None
        self.canvas._garrison_card_hit=None
        shared_top=(status or {}).get('_shared_top',True)
        shared_bottom=(status or {}).get('_shared_bottom',True)
        split_hud=(status or {}).get('_split_hud',False)
        map_master=getattr(self,'map_master_enabled',True)
        show_map=map_master and self.minimap_enabled and shared_bottom
        navigation=(status or {}).get('navigation')
        folded=getattr(self,'minimap_collapsed',False)
        map_height=navigation_height(gw,self.minimap_mode,getattr(self,'minimap_zoom',1.0),split_hud,folded) if show_map and navigation and navigation.get('bounds') else 0
        # Folding the map moves the fixed stamina/shortcut slots, but preserves
        # the world bars' established avoidance floor to prevent a vertical jump.
        world_map_height=navigation_height(gw,self.minimap_mode,getattr(self,'minimap_zoom',1.0),split_hud) if map_height else 0
        if map_master and not show_map and shared_bottom and getattr(self,'information_enabled',False):map_height=54
        self.canvas._hud_map_height=map_height
        # Extract components
        left_boss = None
        right_boss = None
        on_screen_bosses = []
        on_screen_greeds = []
        on_screen_citizens = []
        on_screen_structures = []
        steed = None
        stats = None
        cam_min_x_raw = -120.0
        cam_w_raw = 20.0

        breach_alert = None
        if is_testing:
            breach_alert = {"side": "左侧", "name": "LV3 左侧外石墙", "dist": 38.0, "time": time.time()}
            if self.radar_enabled:
                left_boss = {"dist": 48.0, "name": "巨魔Boss (测试)"}
                right_boss = {"dist": 65.0, "name": "重锤Boss (测试)"}
            if self.boss_bar_enabled:
                on_screen_bosses = [{
                    "name": "巨型皇冠重锤怪 (Crusher)",
                    "hp": 68,
                    "max_hp": 80,
                    "x": -110.0
                }]
            if self.greed_bar_enabled:
                # Clustered greedlings showcasing smart merging (e.g. 贪婪小怪 x3)
                on_screen_greeds = [
                    {"name": "贪婪小怪", "hp": 1, "max_hp": 1, "x": -115.0},
                    {"name": "贪婪小怪", "hp": 1, "max_hp": 1, "x": -114.8},
                    {"name": "贪婪小怪", "hp": 1, "max_hp": 1, "x": -114.6},
                    {"name": "面具贪婪", "hp": 5, "max_hp": 7, "x": -114.7},
                    {"name": "强壮小怪", "hp": 3, "max_hp": 4, "x": -110.5}
                ]
            if self.citizen_bar_enabled:
                # Clustered citizens showcasing smart merging (e.g. 游侠 x3, 工匠 x2)
                on_screen_citizens = [
                    {"name": "游侠", "role": "archer", "color": "#4DD0E1", "text_color": "#80DEEA", "hp": 1, "max_hp": 1, "coins": 2, "x": -118.0},
                    {"name": "游侠", "role": "archer", "color": "#4DD0E1", "text_color": "#80DEEA", "hp": 1, "max_hp": 1, "coins": 3, "x": -117.8},
                    {"name": "游侠", "role": "archer", "color": "#4DD0E1", "text_color": "#80DEEA", "hp": 1, "max_hp": 1, "coins": 1, "x": -117.6},
                    {"name": "工匠", "role": "worker", "color": "#FFB74D", "text_color": "#FFE082", "hp": 1, "max_hp": 1, "coins": 1, "x": -115.0},
                    {"name": "工匠", "role": "worker", "color": "#FFB74D", "text_color": "#FFE082", "hp": 1, "max_hp": 1, "coins": 0, "x": -114.8},
                    {"name": "农夫", "role": "farmer", "color": "#81C784", "text_color": "#C8E6C9", "hp": 1, "max_hp": 1, "coins": 8, "x": -110.5},
                    {"name": "难民", "role": "beggar", "color": "#A1887F", "text_color": "#D7CCC8", "hp": 1, "max_hp": 1, "coins": 0, "x": -106.0}
                ]
            if self.structure_bar_enabled:
                on_screen_structures = [
                    {"name": "LV5 右侧外墙", "hp": 400, "max_hp": 400, "x": -118.0, "type": "wall"},
                    {"name": "【Boss洞穴】悬崖母巢", "hp": 315, "max_hp": 420, "x": -112.5, "type": "cave"}
                ]
            if self.stamina_bar_enabled:
                steed = {"stamina": 1.0, "well_fed": 32.0, "tired": 0.0}
            if self.stats_hud_enabled:
                stats = {"archers": 22, "workers": 26, "farmers": 10, "beggars": 6, "banker_held": 18, "bank_gold": 80}
            cam_min_x_raw = -120.0
            cam_w_raw = 20.0
        elif status:
            if self.radar_enabled:
                if status.get("bosses_left"):
                    left_boss = status["bosses_left"][0]
                if status.get("bosses_right"):
                    right_boss = status["bosses_right"][0]
            if self.boss_bar_enabled and status.get("on_screen_bosses"):
                on_screen_bosses = status["on_screen_bosses"]
            if self.greed_bar_enabled and status.get("on_screen_greeds"):
                on_screen_greeds = status["on_screen_greeds"]
            if self.citizen_bar_enabled and status.get("on_screen_citizens"):
                on_screen_citizens = status["on_screen_citizens"]
            if self.structure_bar_enabled and status.get("on_screen_structures"):
                on_screen_structures = status["on_screen_structures"]
            if self.stamina_bar_enabled and status.get("steed"):
                steed = status["steed"]
            if self.stats_hud_enabled and status.get("stats"):
                stats = status["stats"]
            if status.get("breach"):
                breach_alert = status["breach"]
            cam_min_x_raw = status.get("cam_min_x", 0.0)
            cam_w_raw = status.get("cam_w", 20.0)

        if is_testing:
            # Preview separate examples in two short phases. Real gameplay
            # keeps every existing alert, NPC source and projection unchanged.
            breach_alert=None
            if self.test_mode_end_time-time.time()>2.5:
                left_boss=right_boss=breach_alert=stats=None
            else:
                on_screen_bosses=[]

        # Direct Frame-Accurate Camera Alignment (Zero Lag, 1:1 Pixel Lock)
        cam_min_x = cam_min_x_raw
        cam_w = cam_w_raw

        central_bosses = on_screen_bosses
        if self.boss_bar_enabled and not central_bosses and status and not is_testing:
            distant = status.get('bosses_left', []) + status.get('bosses_right', [])
            central_bosses = sorted(distant, key=lambda boss: boss.get('dist', float('inf')))

        self.canvas.begin_frame()
        self.canvas._world_origin = (
            ((status or {}).get('_projection_process'), (status or {}).get('_camera'),
             (status or {}).get('_camera_native'), (status or {}).get('player', 1),
             (status or {}).get('_projection_scene')),
            cam_min_x, cam_w, gw)
        terrain=(status or {}).get('_terrain_band')
        self.canvas._world_terrain=(gh,terrain[1]) if terrain else None
        self.canvas._world_camera_limits = (status or {}).get('_world_camera_limits')
        self.canvas._building_camera_limits = (status or {}).get('_building_camera_limits')
        world_ready = not (status or {}).get('_projection_pending')
        self.canvas._stats_panel_bottom=0
        self.canvas._stats_panel_bounds=None
        self.pulse = int(time.monotonic() * 30) % 20
        if not self.hud_enabled:
            self.draw_capacity_counter(status,gw)
            self.draw_workshop_notice(gw, gh)
            self.canvas.end_frame()
            from advisor_overlay import draw_frontline
            draw_frontline(self.canvas,{},gw,gh,PIXEL_FONT_FAMILY)
            from construction_overlay import draw_construction_lists
            draw_construction_lists(self.canvas,(),gw,gh,PIXEL_FONT_FAMILY)
            from campaign_hud import draw_campaign
            draw_campaign(self.canvas,None,(),gw,gh,PIXEL_FONT_FAMILY)
            from warning_wave import clear_warning_waves
            clear_warning_waves(self.canvas)
            from map_focus_hud import clear_map_focus
            clear_map_focus(self.canvas)
            return

        # --- MASSIVE UNMISSABLE DEAD-CENTER TAMPER & FRAUD ALERT (WITH AUDIO BEEP) ---
        if not self.integrity_ok:
            # Sound alert every 3.5 seconds
            now = time.time()
            if now - getattr(self, "last_tamper_alert_sound", 0) > 3.5:
                self.last_tamper_alert_sound = now
                def _play_tamper_sfx():
                    try:
                        winsound.MessageBeep(winsound.MB_ICONHAND)
                        time.sleep(0.18)
                        winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
                    except Exception:
                        pass
                threading.Thread(target=_play_tamper_sfx, daemon=True).start()

            # Pulsing neon red border
            pulse_colors = ["#FF1744", "#D50000", "#FF5252", "#B71C1C", "#FF1744", "#FF8A80"]
            cur_border = pulse_colors[(self.pulse // 3) % len(pulse_colors)]

            cw = min(840, gw - 40)
            ch = 276
            cx = gw // 2
            cy = gh // 2
            x1, y1 = cx - cw // 2, cy - ch // 2
            x2, y2 = cx + cw // 2, cy + ch // 2

            # Multi-layer sinister black-red warning card
            self.canvas.create_rectangle(x1 - 4, y1 - 4, x2 + 4, y2 + 4, fill="#000000", outline="#4A050D", width=2)
            self.canvas.create_rectangle(x1, y1, x2, y2, fill="#180407", outline=cur_border, width=3)
            self.canvas.create_rectangle(x1 + 4, y1 + 4, x2 - 4, y2 - 4, fill="", outline="#8B0000", width=1)

            # Warning Header
            self.canvas.create_text(
                cx, y1 + 30,
                text="🚨  严 重 侵 权 欺 诈 警 报  🚨",
                fill="#FF1744",
                font=(PIXEL_FONT_FAMILY, 15, "bold")
            )

            # Subtitle
            self.canvas.create_text(
                cx, y1 + 64,
                text="【检测到当前软件已被第三方黑产商家恶意篡改 / 倒卖！】",
                fill="#FBBF24",
                font=(PIXEL_FONT_FAMILY, 11, "bold")
            )

            # Bullet 1
            self.canvas.create_text(
                cx, y1 + 98,
                text="● 作者免费发布 · B站 / GitHub / Nexus Mods",
                fill="#E2E8F0",
                font=(PIXEL_FONT_FAMILY, -20)
            )

            # Bullet 2
            self.canvas.create_text(
                cx, y1 + 128,
                text="● 如果您是在 闲鱼 / 淘宝 / 拼多多 花钱购买，您已被卖家恶意欺诈！",
                fill="#FF8A80",
                font=(PIXEL_FONT_FAMILY, -20, "bold")
            )

            # Bullet 3
            self.canvas.create_text(
                cx, y1 + 158,
                text="● 请立即打开购买订单，申请【商家欺诈 / 盗版侵权】全额退款并差评举报！",
                fill="#FFD700",
                font=(PIXEL_FONT_FAMILY, -20, "bold")
            )

            # Action guidance box
            self.canvas.create_rectangle(cx - 380, y1 + 182, cx + 380, y1 + 224, fill="#2E0A12", outline="#FF5252", width=1)
            self.canvas.create_text(
                cx, y1 + 203,
                text="👉 按快捷键【Alt + F10】或切回桌面：立即打开【维权举报与正版获取工具箱】",
                fill="#FFFFFF",
                font=(PIXEL_FONT_FAMILY, -20, "bold")
            )

            # Bottom Ribbon
            self.canvas.create_text(
                cx, y1 + 248,
                text="<<< 工具箱内置：一键复制各大电商退款申诉文案 · 原作者发布页直达 · 平台举报实操教程 >>>",
                fill="#94A3B8",
                font=(PIXEL_FONT_FAMILY, 8)
            )

        # --- 1. Kingdom Statistics HUD (Top Left) ---
        if shared_top and self.stats_hud_enabled and stats:
            draw_stats(self.canvas,stats,gw,PIXEL_FONT_FAMILY)

        if shared_top and not central_bosses and not breach_alert and self.integrity_ok:
            from payment_hud import overlaps
            caption="[#] 像素 HUD 运行中 [F11 开关]"
            face=(PIXEL_FONT_FAMILY,8)
            half=max(120,self.canvas.text_width(caption,face)/2+8)
            cx=gw//2
            box=(cx-half,4,cx+half,24)
            stats_box=self.canvas._stats_panel_bounds
            top=stats_box[3]+6 if stats_box and overlaps(box,stats_box,4) else 4
            self.canvas.create_rectangle(cx-half,top,cx+half,top+20,fill="#0D0E14",outline="#2ECC71",width=1)
            self.canvas.create_text(cx,top+10,text=caption,fill="#A9DFBF",font=face,tags='hud_running')

        # --- 2. Boss Direction Radar (Left / Right Warning Cards) ---
        pulse_colors = ["#FF1744", "#FF5252", "#FF1744", "#D50000", "#FF6E40", "#FF1744"]
        cur_border = pulse_colors[(self.pulse // 4) % len(pulse_colors)]
        arrow_flash = "<<<" if (self.pulse % 10 < 5) else " < "
        arrow_flash_r = ">>>" if (self.pulse % 10 < 5) else " > "
        cy = int(gh * 0.42)

        if left_boss:
            dist = int(left_boss["dist"])
            name = left_boss["name"]
            
            t1_left = f"{arrow_flash} 警戒：{name} 来袭！"
            t2_left = f"◀ 距君主左侧 {dist}米 · 火速迎战"
            
            # Dynamic probe measurement to eliminate text overflow
            _probe1 = self.canvas.create_text(0, -500, text=t1_left, font=(PIXEL_FONT_FAMILY, -20, "bold"), anchor="w")
            _probe2 = self.canvas.create_text(0, -500, text=t2_left, font=(PIXEL_FONT_FAMILY, -18), anchor="w")
            bb1 = self.canvas.bbox(_probe1)
            bb2 = self.canvas.bbox(_probe2)
            self.canvas.delete(_probe1)
            self.canvas.delete(_probe2)
            
            max_text_w = max((bb1[2] - bb1[0]) if bb1 else 200, (bb2[2] - bb2[0]) if bb2 else 200)
            lw = max(280, min(max_text_w + 36, int(gw * 0.38)))
            lh = 72
            lx, ly = 30, cy - 36

            with card(self.canvas,'radar_left',(lx-3,ly-3,lx+lw+3,ly+lh+3),gw,gh,map_height):
                self.canvas.create_rectangle(lx, ly, lx + lw, ly + lh, fill="#161824", outline=cur_border, width=3)
                self.canvas.create_rectangle(lx, ly, lx + 8, ly + lh, fill=cur_border, outline="")
                self.canvas.create_text(lx + 18, ly + 22, text=t1_left, anchor="w", font=(PIXEL_FONT_FAMILY, -20, "bold"), fill="#FF5252")
                self.canvas.create_text(lx + 20, ly + 48, text=t2_left, anchor="w", font=(PIXEL_FONT_FAMILY, -18), fill="#FFD700")

        if right_boss:
            dist = int(right_boss["dist"])
            name = right_boss["name"]
            
            t1_right = f"警戒：{name} 来袭！ {arrow_flash_r}"
            t2_right = f"距君主右侧 {dist}米 · 火速迎战 ▶"
            
            # Dynamic probe measurement to eliminate screen and card overflow
            _probe3 = self.canvas.create_text(0, -500, text=t1_right, font=(PIXEL_FONT_FAMILY, -20, "bold"), anchor="w")
            _probe4 = self.canvas.create_text(0, -500, text=t2_right, font=(PIXEL_FONT_FAMILY, -18), anchor="w")
            bb3 = self.canvas.bbox(_probe3)
            bb4 = self.canvas.bbox(_probe4)
            self.canvas.delete(_probe3)
            self.canvas.delete(_probe4)
            
            max_text_wr = max((bb3[2] - bb3[0]) if bb3 else 200, (bb4[2] - bb4[0]) if bb4 else 200)
            rw = max(280, min(max_text_wr + 36, int(gw * 0.38)))
            rh = 72
            rx, ry = gw - rw - 30, cy - 36

            with card(self.canvas,'radar_right',(rx-3,ry-3,rx+rw+3,ry+rh+3),gw,gh,map_height):
                self.canvas.create_rectangle(rx, ry, rx + rw, ry + rh, fill="#161824", outline=cur_border, width=3)
                self.canvas.create_rectangle(rx + rw - 8, ry, rx + rw, ry + rh, fill=cur_border, outline="")
                self.canvas.create_text(rx + 16, ry + 22, text=t1_right, anchor="w", font=(PIXEL_FONT_FAMILY, -20, "bold"), fill="#FF5252")
                self.canvas.create_text(rx + 16, ry + 48, text=t2_right, anchor="w", font=(PIXEL_FONT_FAMILY, -18), fill="#FFD700")

        # --- 2.5 Wall Breach Warning Banner (某一侧城墙倒塌沦陷大警报) ---
        if breach_alert:
            time_left = 8.0 - (time.time() - breach_alert.get("time", 0))
            if time_left > 0:
                side_str = breach_alert.get("side", "前线")
                w_name = breach_alert.get("name", "城墙")
                dist_val = int(breach_alert.get("dist", 0))

                bw_a, bh_a = 580, 52
                bx_a = gw // 2 - bw_a // 2
                by_a = 86 if central_bosses else 32

                with card(self.canvas,'breach',(bx_a-4,by_a-4,bx_a+bw_a+4,by_a+bh_a+4),gw,gh,map_height):
                    # Pulsing emergency crimson/amber frame
                    alert_frame_colors = ["#FF1744", "#FF5252", "#D50000", "#FF6D00", "#FF1744"]
                    cur_a_frame = alert_frame_colors[(self.pulse // 3) % len(alert_frame_colors)]

                    self.canvas.create_rectangle(bx_a - 3, by_a - 3, bx_a + bw_a + 3, by_a + bh_a + 3, fill="#120508", outline=cur_a_frame, width=2)
                    self.canvas.create_rectangle(bx_a, by_a, bx_a + bw_a, by_a + bh_a, fill="#240B10", outline="#FF8A80", width=1)

                    for cx_c, cy_c in [(bx_a - 4, by_a - 4), (bx_a + bw_a + 1, by_a - 4), (bx_a - 4, by_a + bh_a + 1), (bx_a + bw_a + 1, by_a + bh_a + 1)]:
                        self.canvas.create_rectangle(cx_c, cy_c, cx_c + 3, cy_c + 3, fill="#FF1744", outline="")

                    self.canvas.create_text(
                        gw // 2, by_a + 16,
                        text=f"[!] 【城防沦陷警报】 {side_str}防线已被怪潮推倒攻破！",
                        fill="#FF1744", font=(PIXEL_FONT_FAMILY, -20, "bold")
                    )
                    self.canvas.create_text(
                        gw // 2, by_a + 37,
                        text=f"[*] {w_name} 倒塌失守 (距君主 {dist_val} 米) · 防线崩溃，请火速驰援！",
                        fill="#FFD700", font=(PIXEL_FONT_FAMILY, -18)
                    )

        # --- 3. Pixel-Art Boss Health Bar (Top Center Epic Boss Bar) ---
        if self.boss_bar_enabled and central_bosses:
            boss = central_bosses[0]
            cur_hp = max(0, boss["hp"])
            max_hp = max(1, boss["max_hp"], cur_hp)
            ratio = max(0.0, min(1.0, cur_hp / max_hp))
            
            bw, bh = 480, 24
            bx = gw // 2 - bw // 2
            by = 48

            with card(self.canvas,'boss',(bx-4,by-26,bx+bw+4,by+bh+4),gw,gh,map_height):
                # Outer Shadow & Terracotta Frame (matching game UI palette)
                self.canvas.create_rectangle(bx - 2, by - 2, bx + bw + 2, by + bh + 2, fill="#1C1410", outline="#2D201A", width=2)
                self.canvas.create_rectangle(bx, by, bx + bw, by + bh, fill="#2E1C1D", outline="#9D6541", width=2)

                for cx_c, cy_c in [(bx - 3, by - 3), (bx + bw, by - 3), (bx - 3, by + bh), (bx + bw, by + bh)]:
                    self.canvas.create_rectangle(cx_c, cy_c, cx_c + 3, cy_c + 3, fill="#F5B800", outline="")

                # Red Health Fill with 3D Pixel Bevel
                fw = int((bw - 4) * ratio)
                if fw > 0:
                    self.canvas.create_rectangle(bx + 2, by + 2, bx + 2 + fw, by + bh - 2, fill="#C62828", outline="")
                    self.canvas.create_rectangle(bx + 2, by + 2, bx + 2 + fw, by + 5, fill="#FF5252", outline="")
                    self.canvas.create_rectangle(bx + 2, by + bh - 5, bx + 2 + fw, by + bh - 2, fill="#8E0000", outline="")

                for pct in (0.2, 0.4, 0.6, 0.8):
                    gx_line = int(bx + 2 + (bw - 4) * pct)
                    self.canvas.create_line(gx_line, by + 2, gx_line, by + bh - 2, fill="#3A1418", width=1)

                # Boss Title Header & HP Text
                self.canvas.create_text(gw // 2, by - 14, text=f"*** 【首领袭来】 {boss['name']} ***", fill="#FFD700", font=(PIXEL_FONT_FAMILY, -20, "bold"))
                self.canvas.create_text(gw // 2, by + bh // 2, text=f"{cur_hp} / {max_hp}  ({int(ratio * 100)}%)", fill="#FFFFFF", font=(PIXEL_FONT_FAMILY, -18))

        stamina = steed.get('stamina',1.) if steed else 1.
        well_fed = steed.get('well_fed',0.) if steed else 0.
        is_buffed = well_fed>0.
        show_stamina = self.stamina_bar_enabled and steed and (is_buffed or stamina<.99 or is_testing)
        reserve = map_height+34 if map_height else 0
        cy_s = max(12,gh-map_height-(54 if map_height else 38)) if split_hud else max(12,gh-54-reserve)
        stamina_box = stamina_bounds = None
        layout = getattr(self.canvas,'_hud_layout',None)
        stamina_custom = layout and 'x' in layout.profile['cards'].get('stamina',{})
        if self.stamina_bar_enabled and (show_stamina or not stamina_custom):
            sw,sh=210,16
            cx_s=gw//2-sw//2
            stamina_box=(cx_s-2,cy_s-2,cx_s+sw+2,cy_s+sh+2)
            with card(self.canvas,'stamina',stamina_box,gw,gh,map_height):
                stamina_bounds=actual_box(self.canvas,stamina_box)
            if layout and not show_stamina:
                layout.bounds.pop('stamina',None)

        # --- 3. Overhead Ground-Anchored Health & Durability Grid ---
        self.canvas.world_group(True)
        from hud_layout import world_scale, world_transform
        object_scale=world_scale(self.canvas,gh)
        self.canvas._hud_world_scale=object_scale
        # Shared spatial occupancy grid across all categories (Structures, Boss mini-bar, Citizens, Greedlings)
        # Prevents text/bar collisions and ensures structures, citizens & greedlings avoid each other vertically!
        hud_occupied_grid = [[] for _ in range(5)]
        shake_offset=0
        if terrain:
            origin=(self.canvas._world_origin[0],gh,cam_w)
            reference=getattr(self.canvas,'_world_ridge_reference',None)
            if not reference or reference[0]!=origin or abs(terrain[1]-reference[1])>.10:
                reference=self.canvas._world_ridge_reference=(origin,terrain[1])
            frame_y=round(gh*reference[1])
            shake_offset=round(gh*terrain[1])-frame_y
            BASE_HUD_Y = frame_y-round(gh*(terrain[1]-terrain[0]))
        else:
            self.canvas._world_ridge_reference=None
            BASE_HUD_Y = int(gh*(status or {}).get('ground_fraction',.562))
        TIER_SPACING = 34  # Full vertical clearance: ~12px text + ~10px clear margin + ~10px bar + ~2px border
        structure_title_offset,small_title_offset=9,8
        if is_testing:
            scale=float(self.root.tk.call('tk','scaling'))
            if getattr(self.canvas,'_preview_font_scale',None)!=scale:
                self.canvas._measurements.clear();self.canvas._preview_font_scale=scale
            heights=[]
            for size in (8,9):
                probe=self.canvas.create_text(0,-500,text='城墙 工匠 012345',font=(PIXEL_FONT_FAMILY,size))
                box=self.canvas.bbox(probe);self.canvas.delete(probe)
                heights.append(box[3]-box[1] if box else 16)
            normal,title=heights
            structure_title_offset=max(9,(normal+title+1)//2-1)
            small_title_offset=max(8,(normal+1)//2+3)
            TIER_SPACING=max(34,structure_title_offset+(normal+title+1)//2+12)
        TIER_SPACING*=object_scale
        reserve = 100 if world_map_height and not split_hud else 68
        world_bottom = gh-world_map_height-reserve
        if stamina_bounds and not stamina_custom:
            # Keep the default stamina strip outside the world lanes. A local
            # horizontal obstacle would reshuffle lanes as the camera pans.
            # Use its expanded-map reserve even while the map is folded.
            stamina_top = max(8, stamina_bounds[1] - max(0, world_map_height-map_height))
            world_bottom = min(world_bottom,math.floor(stamina_top-16*object_scale-2))
        base_anchor = min(BASE_HUD_Y,world_bottom)
        bar_anchor = base_anchor+shake_offset
        down = max(0,int((world_bottom-base_anchor)//TIER_SPACING))

        def bar_y(tier):
            # Overflow grows upward in solo and split, clear of the bottom map.
            lane=tier if tier<=down else -(tier-down)
            return bar_anchor+lane*TIER_SPACING

        world_top = (structure_title_offset+8)*object_scale+shake_offset

        def reserve_priority(boxes):
            if not boxes:
                return
            last_visible = down+max(1, math.ceil((bar_anchor+24*object_scale)/TIER_SPACING))
            for tier in range(last_visible+1):
                y = bar_y(tier)
                spans = [(left-4,right+4) for left,top,right,bottom in boxes
                         if top < y+16*object_scale and bottom > y-24*object_scale]
                if spans:
                    while len(hud_occupied_grid) <= tier:
                        hud_occupied_grid.append([])
                    hud_occupied_grid[tier].extend(spans)

        from advisor_model import construction_rows
        from construction_overlay import construction_uid, draw_construction

        building_rows = construction_rows(status or {}, gw) if world_ready else ()
        fixed_world_obstacles=(stamina_bounds,) if show_stamina else ()
        if stamina_custom:
            reserve_priority(fixed_world_obstacles)
        painted = set()
        card_boxes = ()
        if world_ready and status and (status.get('upgrade_cues') or status.get('hermit_cues') or status.get('wall_card_garrisons')
                       or (building_rows and on_screen_structures)):
            from building_card_hud import DEFAULT_CARD_OPTIONS, draw_ridge_cards
            from context_hud import building_cards

            card_options = getattr(self,'building_card_options',DEFAULT_CARD_OPTIONS)
            crews=status.get('wall_card_garrisons') if 'garrison' in card_options.fields else None
            cards = building_cards(status,status.get('on_screen_structures',()) if crews else on_screen_structures,
                                   building_rows,garrisons=crews)
            if crews and not self.structure_bar_enabled:
                for entry in cards:entry.pop('durability',None)
            theme = getattr(self,'building_theme',None) or getattr(self,'current_theme','medieval')
            painted,card_boxes = draw_ridge_cards(self.canvas,status,cards,gw,gh,
                gh-world_map_height-(28 if world_map_height else 8),PIXEL_FONT_FAMILY,object_scale,theme,card_options,
                fallback_top=max(32,round(gh*.22),self.canvas._stats_panel_bottom+8),
                occupied_boxes=fixed_world_obstacles)
            reserve_priority(card_boxes)

        # --- 3.1 Structure Durability Bars ---
        if world_ready and self.structure_bar_enabled and on_screen_structures:
            if painted:
                on_screen_structures = [row for row in on_screen_structures if id(row) not in painted]
            for s_item in on_screen_structures:
                s_item["sx"] = gw*((s_item["x"]-cam_min_x)/cam_w if cam_w>0 else .5)
            struct_tiers = self.fit_world_tiers(on_screen_structures, 124, 4, hud_occupied_grid, bar_y, world_top)
            for s_item,tier in zip(on_screen_structures,struct_tiers):
                self._draw_structure_bar(s_item,bar_y(tier),gw,object_scale,structure_title_offset)

        # Only a painted card with progress can replace a world work meter.
        self.canvas._hud_card_transform = None
        if building_rows:
            visible = frozenset(construction_uid(row['uid']) for row in building_rows if id(row) in painted)
            remaining = tuple(row for row in building_rows if id(row) not in painted) if visible else building_rows
            tiers = self.fit_world_tiers(remaining, 160, 5, hud_occupied_grid, bar_y, world_top)
            self.canvas._construction_visible_uids = visible | draw_construction(self.canvas,remaining,tiers,
                bar_y,PIXEL_FONT_FAMILY,viewport=(0,0,gw,gh))

        # --- 3.2 Floating Mini-Bar at Boss's feet in dirt layer (首领脚下浮动微型血条 · 参与统一避让) ---
        if world_ready and not is_testing and on_screen_bosses:
            for b_item in on_screen_bosses:
                b_item["sx"] = gw * ((b_item["x"] - cam_min_x) / cam_w if cam_w > 0 else 0.5)
            boss_mini_tiers = self.fit_world_tiers(on_screen_bosses, 116, 5, hud_occupied_grid, bar_y, world_top)

            for b_item, tier in zip(on_screen_bosses, boss_mini_tiers):
                screen_x = b_item["sx"]
                boss_dirt_y = bar_y(tier)
                self.canvas._hud_card_transform=world_transform(screen_x,boss_dirt_y,object_scale)
                b_hp = max(0, b_item["hp"])
                b_mhp = max(1, b_item["max_hp"], b_hp)
                b_ratio = max(0.0, min(1.0, b_hp / b_mhp))
                mini_w, mini_h = 110, 10
                mini_x = screen_x - mini_w // 2

                if self.canvas.world_bar_intersects(mini_x, mini_x+mini_w, gw):
                    with self.canvas.world_actor(b_item):
                        self.canvas.create_rectangle(mini_x - 1, boss_dirt_y - 1, mini_x + mini_w + 1, boss_dirt_y + mini_h + 1, fill="#0A0A0E", outline="#3A2814", width=1)
                        self.canvas.create_rectangle(mini_x, boss_dirt_y, mini_x + mini_w, boss_dirt_y + mini_h, fill="#1C0B0E", outline="#C5A059", width=1)
                        mfw = int((mini_w - 2) * b_ratio)
                        if mfw > 0:
                            self.canvas.create_rectangle(mini_x + 1, boss_dirt_y + 1, mini_x + 1 + mfw, boss_dirt_y + mini_h - 1, fill="#C62828", outline="")
                            self.canvas.create_rectangle(mini_x + 1, boss_dirt_y + 1, mini_x + 1 + mfw, boss_dirt_y + 3, fill="#FF5252", outline="")
                        self.canvas.create_text(screen_x, boss_dirt_y - 8, text=f"[{b_item['name']}]", fill="#FFD700", font=(PIXEL_FONT_FAMILY, 8))


        if world_ready and status and status.get('payment_cues'):
            from context_hud import bar_footprints, draw_payment_cues
            occupied = bar_footprints(hud_occupied_grid,bar_y,object_scale)
            occupied.extend(card_boxes)
            occupied.extend(fixed_world_obstacles)
            payment_bottom = gh-map_height-3
            reserve_priority(draw_payment_cues(self.canvas,status,gw,gh,PIXEL_FONT_FAMILY,occupied,payment_bottom))

        # --- 3.3 Mini Pixel-Art Health Bars for Citizens (王国专属职业血条 · 扎堆智能合并 · 参与统一避让) ---
        self.canvas._npc_covered_uids=[]
        if world_ready and self.citizen_bar_enabled and on_screen_citizens:
            merged_citizens = self.cluster_and_merge_citizens(on_screen_citizens, gw, cam_min_x, cam_w, cluster_dist_px=48*object_scale)
            citizen_tiers = self.fit_world_tiers(merged_citizens, 72, 5, hud_occupied_grid, bar_y, world_top, gw)

            for c_item, tier in zip(merged_citizens, citizen_tiers):
                if tier is None:
                    continue
                sx = c_item["sx"]
                sy = bar_y(tier)
                self.canvas._hud_card_transform=world_transform(sx,sy,object_scale)
                chp = max(0, c_item["hp"])
                cmhp = max(1, c_item["max_hp"], chp)
                name = c_item.get("name", "子民")
                bar_col = c_item.get("color", "#58D68D")
                text_col = c_item.get("text_color", "#A9DFBF")

                cw_bar = c_item.get("bar_w", 56)
                ch_bar = 8
                bx_c = sx - cw_bar // 2
                if self.canvas.world_bar_intersects(bx_c, bx_c+cw_bar, gw):
                    if sy+ch_bar>=0 and sy<gh:
                        uid=c_item.get('uid',())
                        self.canvas._npc_covered_uids.extend(uid if isinstance(uid,tuple) else (uid,))
                    with self.canvas.world_actor(c_item):
                        self.canvas.create_rectangle(bx_c - 2, sy - 2, bx_c + cw_bar + 2, sy + ch_bar + 2, fill="#080E14", outline="#1A3A52", width=1)
                        self.canvas.create_rectangle(bx_c, sy, bx_c + cw_bar, sy + ch_bar, fill="#0E1A24", outline="#3498DB", width=1)
                        ratio = c_item.get('display_ratio',max(0.0, min(1.0, chp / cmhp)))
                        cfw = int((cw_bar - 2) * ratio)
                        if cfw > 0:
                            self.canvas.create_rectangle(bx_c + 1, sy + 1, bx_c + 1 + cfw, sy + ch_bar - 1, fill=bar_col, outline="")
                            self.canvas.create_rectangle(bx_c + 1, sy + 1, bx_c + 1 + cfw, sy + 2, fill=text_col, outline="")

                        from citizen_labels import draw_citizen_label
                        draw_citizen_label(self.canvas,sx,sy-small_title_offset,
                            c_item.get("label",f"[{name}] {chp}/{cmhp}"),text_col,(PIXEL_FONT_FAMILY,8),c_item.get('tax_due',False))


        # --- 3.4 Mini Pixel-Art Health Bars for Greedlings (普通小怪血条 · 扎堆智能合并 · 参与统一避让) ---
        if world_ready and self.greed_bar_enabled and on_screen_greeds:
            merged_greeds = self.cluster_and_merge_greeds(on_screen_greeds, gw, cam_min_x, cam_w, cluster_dist_px=48*object_scale)
            greed_tiers = self.fit_world_tiers(merged_greeds, 66, 5, hud_occupied_grid, bar_y, world_top, gw)

            for g_item, tier in zip(merged_greeds, greed_tiers):
                if tier is None:
                    continue
                sx = g_item["sx"]
                sy = bar_y(tier)
                self.canvas._hud_card_transform=world_transform(sx,sy,object_scale)
                ghp = max(0, g_item["hp"])
                gmhp = max(1, g_item["max_hp"], ghp)
                gratio = g_item.get('display_ratio',max(0.0, min(1.0, ghp / gmhp)))
                gw_bar = g_item.get("bar_w", 54)
                gh_bar = 8
                bx_g = sx - gw_bar // 2
                if self.canvas.world_bar_intersects(bx_g, bx_g+gw_bar, gw):
                    with self.canvas.world_actor(g_item):
                        self.canvas.create_rectangle(bx_g - 2, sy - 2, bx_g + gw_bar + 2, sy + gh_bar + 2, fill="#0A0A0E", outline="#4A1818", width=1)
                        self.canvas.create_rectangle(bx_g, sy, bx_g + gw_bar, sy + gh_bar, fill="#1B0C0E", outline="#FF5252", width=1)
                        gfw = int((gw_bar - 2) * gratio)
                        if gfw > 0:
                            self.canvas.create_rectangle(bx_g + 1, sy + 1, bx_g + 1 + gfw, sy + gh_bar - 1, fill="#E53935", outline="")
                            self.canvas.create_rectangle(bx_g + 1, sy + 1, bx_g + 1 + gfw, sy + 2, fill="#FF8A80", outline="")
                        self.canvas.create_text(sx, sy - small_title_offset, text=g_item.get("label", f"[{g_item['name']}] {ghp}/{gmhp}"), fill="#FF5252", font=(PIXEL_FONT_FAMILY, 8))


        # --- 4. Mount Stamina Bar (Bottom Center) ---
        self.canvas.world_group(False)
        self.canvas._hud_card_transform=None
        if show_stamina:
            with card(self.canvas,'stamina',stamina_box,gw,gh,map_height):
                s_ratio = 1.0 if is_buffed else stamina
                fill_col = "#CF793B" if is_buffed else ("#2ECC71" if stamina > 0.3 else "#E74C3C")
                hi_col = "#DF894B" if is_buffed else ("#82E0AA" if stamina > 0.3 else "#F1948A")
                frame_col = "#9D6541" if is_buffed else "#8A7B70"

                self.canvas.create_rectangle(cx_s - 2, cy_s - 2, cx_s + sw + 2, cy_s + sh + 2, fill="#1E1612", outline="#2D201A", width=1)
                self.canvas.create_rectangle(cx_s, cy_s, cx_s + sw, cy_s + sh, fill="#342824", outline=frame_col, width=1)

                sfw = int((sw - 4) * s_ratio)
                if sfw > 0:
                    self.canvas.create_rectangle(cx_s + 2, cy_s + 2, cx_s + 2 + sfw, cy_s + sh - 2, fill=fill_col, outline="")
                    self.canvas.create_rectangle(cx_s + 2, cy_s + 2, cx_s + 2 + sfw, cy_s + 4, fill=hi_col, outline="")

                label_text = f"[*] 饱食极速充能 [{int(well_fed)}s]" if is_buffed else f"[*] 坐骑耐力 [{int(stamina * 100)}%]"
                if split_hud:label_text=f"P{(status or {}).get('player',1)} "+label_text
                text_col = "#EBE6DE"
                self.canvas.create_text(gw // 2, cy_s + sh // 2, text=label_text, fill=text_col, font=(PIXEL_FONT_FAMILY, -16))

        if getattr(self,'advisor_skills',False) and self.stamina_bar_enabled:
            from advisor_model import draw_skill_status
            draw_skill_status(self.canvas,status or {},gw,cy_s+8,PIXEL_FONT_FAMILY)

        # --- 5. In-Game Hotkey & Cheats Status Ribbon (Bottom Spread, Dynamic Flow Layout) ---
        if shared_bottom and self.hotkey_deck_enabled and (cheat_states or is_testing):
            c_states = cheat_states or {c["id"]: False for c in CHEATS}

            ruler_lbl = "君主"
            if hasattr(self, 'current_theme') and self.current_theme in THEME_TERMINOLOGY:
                ruler_lbl = THEME_TERMINOLOGY[self.current_theme]["ruler"]

            fields = getattr(self,'shortcut_deck_fields',DEFAULT_SHORTCUT_FIELDS)
            raw_items = deck_items(fields,c_states,ruler_lbl,monarch_speed,npc_speed,
                self.hud_enabled,status or {},getattr(self,'advisor_frontline',{}),
                campaign=getattr(self,'current_theme',''))
            if raw_items:
                from hud_cards import draw_shortcuts
                face = (PIXEL_FONT_FAMILY,-16)
                measured = [(label,col,self.canvas.text_width(label,face)) for label,col in raw_items]
                draw_shortcuts(self.canvas,measured,gw,gh,map_height,PIXEL_FONT_FAMILY)

        # End of frame drawing
        if shared_bottom:
            from hud_launcher import rail_position
            deck=getattr(layout,'bounds',{}).get('shortcuts') if self.hotkey_deck_enabled else None
            mount=rail_position(gw,gh,map_height,deck)
            dx,dy,_,_=getattr(self.canvas,'_viewport_geometry',(0,0,0,0)) if split_hud else (0,0,0,0)
            self._launcher_mount=(mount[0]+dx,mount[1]+dy) if mount else None
        self.canvas._map_fast_layer=False
        if getattr(self,'map_master_enabled',True):
            split=status.get('_split_hud',False) if status else False
            fast=bool(show_map and map_height and navigation and navigation.get('bounds') and not is_testing and not folded)
            if fast and self.clock_enabled and shared_top:
                draw_clock(self.canvas,navigation.get('clock'),gw,PIXEL_FONT_FAMILY)
            self.canvas._map_fast_layer=fast and bool(getattr(self,'_native_layout_active',False))
            def paint_map(data):
                draw_navigation(canvas,data,gw,gh,
                                PIXEL_FONT_FAMILY,show_map,self.clock_enabled and shared_top and not fast,
                                self.minimap_mode,getattr(self,'current_theme','classic'),getattr(self,'minimap_zoom',1.0),
                                getattr(self,'minimap_icon_layout','classic'),getattr(self,'minimap_icon_pack','builtin'),
                                getattr(self,'minimap_background',True),getattr(self,'minimap_enemies',True),
                                getattr(self,'minimap_categories',None),getattr(self,'minimap_levels',True),
                                getattr(self,'minimap_wall_health',True),
                                self.map_pan.value(data),self.map_popup,
                                getattr(self,'minimap_fog',False),folded,
                                information=getattr(self,'information_enabled',False) and shared_bottom,
                                management=(status or {}).get('kingdom_information'),
                                information_background=getattr(self,'information_background',True),
                                management_text_background=getattr(self,'management_text_background',True),
                                facility_text_background=getattr(self,'facility_text_background',True),
                                label_background=getattr(self,'minimap_label_background',True),
                                show_zero_level=getattr(self,'minimap_zero_level',True),
                                show_trees=getattr(self,'minimap_trees',True),
                                enemy_types=getattr(self,'advisor_enemy_types',False),
                                facility_stock=((status or {}).get('advisor') or {}).get('facility_stock',()) if getattr(self,'advisor_facilities',False) else (),
                                garrisons=getattr(self,'campaign_garrisons',()),
                                garrison_details=getattr(self,'garrison_detail_enabled',False),
                                focus=getattr(self,'advisor_focus',None),
                                native_focus=bool(getattr(self,'_native_layout_active',False)))
                if getattr(self,'advisor_search_control',False):
                    from advisor_hud import draw_search_button
                    canvas._section='map_search'
                    try:
                        draw_search_button(canvas,gw,gh,map_height if show_map else 0,
                                           PIXEL_FONT_FAMILY,(data or {}).get('_scope'),folded)
                    finally:
                        canvas._section=None
            canvas=self.canvas
            paint_map(navigation)
            if fast:
                self._map_draw_context=(canvas,paint_map,navigation.get('_scope'),split)
        else:
            from map_focus_hud import clear_map_focus
            clear_map_focus(self.canvas)
            if self.clock_enabled and shared_top:
                draw_clock(self.canvas,((status or {}).get('navigation') or {}).get('clock'),gw,PIXEL_FONT_FAMILY)
        self.draw_capacity_counter(status,gw)
        if shared_top:self.draw_workshop_notice(gw, gh)

        from warning_wave import draw_warning_waves
        draw_warning_waves(self.canvas,getattr(self,'advisor_wave_events',getattr(self,'advisor_frontline',{})),
            getattr(self.canvas,'_minimap_wave_bounds',None),
            bool(show_map and not folded and getattr(self,'advisor_frontline_effect',False)),
            scope=(navigation or {}).get('_scope'), native=bool(getattr(self,'_native_layout_active',False)))
        from advisor_overlay import draw_frontline
        frontline=getattr(self,'advisor_frontline',{}) if shared_top else {}
        # A Boss radar and an approaching army are different information.
        # Keep both; move the compact edge warning to a free vertical slot.
        warning_blocked=()
        if left_boss:warning_blocked+=((lx-3,ly-3,lx+lw+3,ly+lh+3),)
        if right_boss:warning_blocked+=((rx-3,ry-3,rx+rw+3,ry+rh+3),)
        if breach_alert and 8.-(time.time()-breach_alert.get('time',0))>0:
            breach_y=86 if central_bosses else 32
            warning_blocked+=((gw//2-294,breach_y-4,gw//2+294,breach_y+56),)
        draw_frontline(self.canvas,frontline,gw,gh,PIXEL_FONT_FAMILY,blocked=warning_blocked)
        from construction_overlay import draw_construction_lists
        list_rows=((status or {}).get('advisor') or {}).get('construction_list',()) if shared_top else ()
        blocked=tuple(getattr(self.canvas,'_advisor_frontline_bounds',{}).values())
        if map_height:blocked+=((0,gh-map_height,gw,gh),)
        if left_boss:blocked+=((0,int(gh*.42)-30,min(480,gw/2),int(gh*.42)+62),)
        if right_boss:blocked+=((max(gw/2,gw-480),int(gh*.42)-30,gw,int(gh*.42)+62),)
        if breach_alert and 8.-(time.time()-breach_alert.get('time',0))>0:
            breach_y=86 if central_bosses else 32
            blocked+=((gw//2-294,breach_y-4,gw//2+294,breach_y+56),)
        from campaign_hud import draw_campaign
        campaign_blocked=blocked
        capacity=getattr(self.canvas,'_capacity_counter_bounds',None)
        if capacity:campaign_blocked+=(capacity,)
        clock_y=max(48,getattr(self.canvas,'_stats_panel_bottom',0)+8)
        clock_bounds=getattr(getattr(self.canvas,'_hud_layout',None),'bounds',{}).get('clock')
        campaign_top=max(clock_y+44,clock_bounds[3]+12 if clock_bounds else 0)
        campaign_bounds=draw_campaign(self.canvas,getattr(self,'campaign_battle',None) if shared_top else None,
            getattr(self,'campaign_blessings',()) if shared_top else (),gw,gh,PIXEL_FONT_FAMILY,
            map_height=map_height,blocked=campaign_blocked,top=campaign_top,
            blessings_expanded=getattr(self,'campaign_blessings_expanded',False))
        blocked+=campaign_bounds
        from garrison_hud import draw_garrison
        garrison_here=(status or {}).get('_garrison_on_this_view',show_map and bool(map_height) and not folded)
        garrison=getattr(self,'garrison_card',None) if garrison_here else None
        if garrison:
            x_offset=getattr(self.canvas,'_viewport_geometry',(0,0,0,0))[0]
            if x_offset:
                garrison=dict(garrison,anchor_x=garrison['anchor_x']-x_offset)
        garrison_blocked=blocked
        if garrison:
            from context_hud import bar_footprints
            garrison_blocked+=(*fixed_world_obstacles,*card_boxes,
                              *bar_footprints(hud_occupied_grid,bar_y,object_scale))
        draw_garrison(self.canvas,garrison,gw,gh,PIXEL_FONT_FAMILY,map_height,blocked=garrison_blocked)
        if self.canvas._garrison_card_hit:
            blocked+=(self.canvas._garrison_card_hit['bounds'],)
        self.canvas.end_frame()
        # The map keeps its original height; construction occupies available
        # side margins above it and never replaces health/name items.
        list_options=dict(player_x=(status or {}).get('player_x',(navigation or {}).get('player_x')),
            top=max(104,getattr(self.canvas,'_stats_panel_bottom',0)+12),blocked=blocked)
        if getattr(self,'_construction_list_batch',None) is not None:
            self._construction_list_batch.append((self.canvas,list_rows,gw,gh,list_options))
        else:
            draw_construction_lists(self.canvas,list_rows,gw,gh,PIXEL_FONT_FAMILY,
                visible_uids=self.canvas._construction_visible_uids,**list_options)

    def follow_projection(self, status):
        """Move retained bars. None requests a rebase; False is a valid no-op.

        Each split camera has its own absolute origin. A new scene, camera,
        width or large teleport requires a normal content frame instead.
        """
        if not self.is_visible:
            return None
        views = (status or {}).get('views', ())
        canvases = getattr(self, '_split_canvases', {})
        moves = []
        for view in views:
            canvas = canvases.get(view['player']) if len(views) > 1 else self.canvas
            origin = getattr(canvas, '_world_origin', None)
            if not origin:
                continue
            composition = getattr(canvas,'_card_composition',None)
            if composition is not None and composition.failed and composition.surfaces:
                return None
            key, lo, width, pixels = origin
            current = (status.get('_projection_process'), view.get('_camera'),
                       view.get('_camera_native'), view.get('player', 1),
                       status.get('_projection_scene'))
            native = getattr(self,'_native_layout_active',False)
            within_span = (compatible_camera_span(width,view['cam_w'],pixels) if native
                           else abs(width-view['cam_w']) <= 1e-6)
            if key != current or not within_span:
                return None
            offset = pixels*(lo-view['cam_min_x'])/width
            if abs(offset) > pixels/3:
                return None
            offset = round(pixels*lo/width)-round(pixels*view['cam_min_x']/width)
            terrain=getattr(canvas,'_world_terrain',None)
            current_terrain=view.get('_terrain_band')
            dy=0
            if terrain and current_terrain:
                height,ground=terrain
                dy=round(height*current_terrain[1])-round(height*ground)
            moves.append((canvas,offset,dy))
        moved = False
        if getattr(self,'_native_layout_active',False):
            return False if self._sample_hud_backend() else None
        for canvas,offset,dy in moves:
            moved = canvas.scroll_world(offset,dy) or moved
        return moved

    def viewport_needs_layout(self, status, *, buildings_only=False):
        if not self.is_visible or not status or status.get('_projection_pending'):
            return False
        views = status.get('views', ())
        for view in views:
            canvas = self._split_canvases.get(view['player']) if len(views) > 1 else self.canvas
            names = ('_building_camera_limits',) if buildings_only else ('_building_camera_limits', '_world_camera_limits')
            for name in names:
                limits = getattr(canvas, name, None)
                if limits and not limits[0] <= view['cam_min_x'] <= limits[1]:
                    return True
        return False

    def has_world_bars(self):
        canvases = list(getattr(self, '_split_canvases', {}).values()) + [self.canvas]
        return bool(self.is_visible and any(
            (getattr(c,'_world_count',0) or getattr(getattr(c,'_card_composition',None),'surfaces',None))
            and c.winfo_manager() for c in canvases if c))

    def prepare_map_motion(self,status,started):
        animation=getattr(self,'_map_motion',None)
        if animation is None:
            animation=self._map_motion=MapMotion()
        navigation=(status or {}).get('navigation')
        return animation.frame(navigation,(status or {}).get('views',()),started)

    def refresh_map_motion(self,status,started,pan_center):
        ctx=getattr(self,'_map_draw_context',None)
        if not ctx or not self.is_visible:
            return False
        canvas,paint,scope,split=ctx
        raw=(status or {}).get('navigation')
        if not raw or raw.get('_scope')!=scope:
            return False
        from hud_support import snapshot_signature
        nav=self.prepare_map_motion(status,started)
        views=status.get('views',())
        nav['_compact']=split
        nav['camera_views']=tuple((view['player'],view.get('cam_x'),view.get('cam_w')) for view in views)
        key=(snapshot_signature(tuple(nav.get(field) for field in sorted(MOVING_FIELDS))),
             pan_center,nav.get('scene_revision'),nav['camera_views'] if self.minimap_mode=='real' else None)
        if key==getattr(canvas,'_map_motion_key',None):
            return False
        if not canvas.refresh_map_sections(lambda:paint(nav)):
            return False
        canvas._map_motion_key=key
        if split:
            x,y,_,_=canvas._viewport_geometry
            for name in ('_map_hitboxes','_map_details'):
                rows=getattr(canvas,name,())
                setattr(self.canvas,name,tuple((a+x,b+y,c+x,d+y,*rest) for a,b,c,d,*rest in rows))
            area=getattr(canvas,'_map_gesture_area',None)
            if area:
                a,b,c,d,left,right,*tail=area
                self.canvas._map_gesture_area=(a+x,b+y,c+x,d+y,left+x,right+x,*tail)
            if self.map_popup and self.map_popup.get('_bounds'):
                a,b,c,d=self.map_popup['_bounds']
                self.map_popup['_input_bounds']=(a+x,b+y,c+x,d+y)
        composition=getattr(self,'_hud_composition',None)
        if canvas._map_fast_layer and composition is not None:
            try:
                composition.publish_map(self)
            except (OSError,ValueError,TypeError,MemoryError,tk.TclError):
                self._native_rejected='map_frame_export_failed'
                debug_logger.warning('[HUD_COMPOSITION] Map update fell back to retained canvas',exc_info=True)
                self._release_hud_composition()
                canvas._map_fast_layer=False
                self.top.update_idletasks()
        else:
            self.top.update_idletasks()
        return True

    def present(self):
        if self.is_visible and self.top:
            payload = getattr(self,'_native_layout_input',None)
            if payload:
                # A new native frame still reads painted Tk backing pixels.
                self.top.update_idletasks()
                self._native_layout_input = None
                try:
                    self._hud_composition.publish(self)
                except (OSError,ValueError,TypeError,MemoryError,tk.TclError):
                    self._native_rejected = 'frame_export_failed'
                    debug_logger.warning('[HUD_COMPOSITION] Could not export frame',exc_info=True)
                    self._release_hud_composition()
                    status, states, monarch, npc = payload
                    self.update_overlay(status,cheat_states=states,monarch_speed=monarch,npc_speed=npc)
                    self.top.update_idletasks()
            elif not getattr(self,'_native_layout_active',False):
                # Motion-only native frames are already driven by the presenter.
                self.top.update_idletasks()

    def draw_capacity_counter(self,status,width):
        self.canvas._capacity_counter_bounds=None
        rows=[]
        for wallet in (status or {}).get('wallet_balances',[]):
            values=wallet['values']
            rows.append(f"P{wallet['player']}  金币 {values[0]:,}  宝石 {values[1]:,}")
            extra=[f'{name} {values[index]:,}' for index,name in ((3,'骷髅'),(4,'幽魂'),(5,'货物'),(6,'蜡烛'),(7,'蛋')) if values[index]]
            if extra:rows.append('  '.join(extra))
        if not rows:return
        clock_box=getattr(getattr(self.canvas,'_hud_layout',None),'bounds',{}).get('clock')
        x=width-16;y=max(92,getattr(self.canvas,'_stats_panel_bottom',0)+54,clock_box[3]+12 if clock_box else 0)
        text='\n'.join(rows)
        probe=self.canvas.create_text(0,-500,text=text,anchor='ne',font=(PIXEL_FONT_FAMILY,-20))
        measured=self.canvas.bbox(probe);self.canvas.delete(probe)
        w=measured[2]-measured[0];h=measured[3]-measured[1]
        with card(self.canvas,'wallet',(x-20-w,y,x,y+h+18),width,
                getattr(self.canvas,'_hud_view_height',1080),getattr(self.canvas,'_hud_map_height',0)):
            item=self.canvas.create_text(x-10,y+9,text=text,anchor='ne',fill='#F5DCA7',font=(PIXEL_FONT_FAMILY,-20))
            box=self.canvas.bbox(item)
            bounds=(box[0]-10,y,box[2]+10,box[3]+9)
            self.canvas._capacity_counter_bounds=actual_box(self.canvas,bounds)
            panel=self.canvas.create_rectangle(*bounds,fill='#17272E',outline='#B99359',width=1)
            self.canvas.tag_lower(panel,item)

    def close(self):
        self._release_hud_composition()
        self.motion_clock.close()
        for canvas in (self.canvas,*getattr(self,'_split_canvases',{}).values()):
            if canvas is not None:
                canvas.configure_card_composition(False)
        if self.top and self.top.winfo_exists():
            try:
                self.top.destroy()
            except:
                pass
            self.top = None



# --- Main GUI Application ---
from crownwatch_ui.dialogs import (button as desktop_button, checkbutton as desktop_checkbutton,
                                   radiobutton as desktop_radiobutton, menubutton as desktop_menubutton)


class TrainerGUIBase(RadialUI, GarrisonUI, IslandManagementUI, CampaignToolsUI, AdvisorUI, StandaloneRuntime, FeatureMemoryUI, FeatureStatusUI, WorkshopUI, BasicUI, AdvancedRulesUI, ExitSurveyUI):
    def __init__(self, root):
        self.root = root
        init_ui_dispatch(self)
        icon=os.path.join(getattr(sys,'_MEIPASS',_BASE_DIR),'assets','crownwatch.ico')
        if os.path.isfile(icon):
            try:self.root.iconbitmap(default=icon)
            except tk.TclError:pass
        initial=getattr(root,'_crownwatch_preflight_integrity',None)
        self.integrity_ok = check_runtime_integrity() if initial is None else initial
        from startup_agreement import signature_snapshot
        self._signature=signature_snapshot(self.integrity_ok)
        base_title = f"Crownwatch · Kingdom Two Crowns · v{APP_DISPLAY_VERSION}"
        if self.integrity_ok == 'local':
            self.root.title(base_title + f" [{LOCAL_BUILD_LABEL}]")
        elif not self.integrity_ok:
            self.root.title(base_title + " [未授权倒卖盗版·请向商家全额退款]")
        else:
            self.root.title(base_title)

        # Tab Navigation Architecture
        self.current_tab = "general"
        self.tab_buttons = {}
        self.content_frames = {}
        self.canvases = {}
        self.scroll_frames = {}
        self.canvas_window_ids = {}

        # Launch non-blocking lightweight cloud anti-fraud probe in background
        threading.Thread(target=_run_cloud_security_probe, args=(self,), daemon=True).start()

        # Scheme 1: First-launch zero-friction official guide opening (opens author Bilibili release once)
        self._check_first_launch_guide()

        # If tampered, immediately open rights protection toolbox to help buyer refund & report
        if not self.integrity_ok:
            self.root.after(700, self.open_rights_protection_toolbox)
        
        # Responsive golden viewport: 1040px width allows multi-column cards, challenge island grid, and radar to display without horizontal squeeze or clipping
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        init_w = min(1040, max(820, sw - 80))
        init_h = min(980, max(780, sh - 60))
        pos_x = max(10, (sw - init_w) // 2)
        pos_y = max(10, (sh - init_h) // 2)
        self.root.geometry(f"{init_w}x{init_h}+{pos_x}+{pos_y}")
        self.root.minsize(1040, 580)
        self.root.configure(bg="#12131A")

        self.hooker = ProcessHooker()
        self.hooker.compatibility_notice = lambda message: post_ui(self, lambda: self.log(message))
        self.cheat_states = {c["id"]: False for c in CHEATS}
        prefs = self._load_user_preferences()
        switches = load_switch_preferences(prefs)
        self.sound_enabled = tk.BooleanVar(master=self.root, value=switches['sound_enabled'])
        self.window_opacity = tk.DoubleVar(master=self.root, value=max(35, min(100, prefs.get('window_opacity', 100))))
        self._opacity_save_after = None
        self.window_opacity.trace_add('write', lambda *_: self.apply_window_opacity())
        self.root.attributes('-alpha', self.window_opacity.get()/100)
        self.ontop_enabled = tk.BooleanVar(master=self.root, value=switches['ontop_enabled'])

        # Load user preferences & theme
        self._load_resource_grant_preferences(prefs)
        self.cheat_states['mouse_pointer'] = bool(prefs.get('mouse_pointer',False))
        self.current_theme = prefs.get("theme", "medieval")
        if self.current_theme not in THEME_TERMINOLOGY:
            self.current_theme = "medieval"
        self.detected_game_version = None
        self._version_warned = False

        # Independent Speed Multipliers: Monarch (Steed) vs NPCs
        self.monarch_speed = tk.DoubleVar(value=1.0)
        self.applied_monarch_speed = 1.0

        self.npc_speed = tk.DoubleVar(value=1.0)
        self.applied_npc_speed = 1.0

        # HUD and Pixel Health Bar Variables
        self.boss_hud_enabled = tk.BooleanVar(master=self.root, value=switches['boss_hud_enabled']) # Master HUD [F11]
        self.boss_radar_enabled = tk.BooleanVar(master=self.root, value=switches['boss_radar_enabled'])
        self.boss_bar_enabled = tk.BooleanVar(master=self.root, value=switches['boss_bar_enabled'])
        self.greed_bar_enabled = tk.BooleanVar(master=self.root, value=switches['greed_bar_enabled'])
        self.citizen_bar_enabled = tk.BooleanVar(master=self.root, value=switches['citizen_bar_enabled'])
        self.structure_bar_enabled = tk.BooleanVar(master=self.root, value=switches['structure_bar_enabled'])
        self.merge_bars_enabled = tk.BooleanVar(master=self.root, value=switches['merge_bars_enabled']) # Clustered entity health bar auto-merging
        self.stamina_bar_enabled = tk.BooleanVar(master=self.root, value=switches['stamina_bar_enabled'])
        self.stats_hud_enabled = tk.BooleanVar(master=self.root, value=switches['stats_hud_enabled'])
        self.information_enabled = tk.BooleanVar(value=bool(prefs.get('kingdom_information',False)))
        self.information_background = tk.BooleanVar(value=bool(prefs.get('kingdom_information_background',True)))
        self.management_text_background = tk.BooleanVar(value=bool(prefs.get('management_text_background',True)))
        self.facility_text_background = tk.BooleanVar(value=bool(prefs.get('facility_text_background',True)))
        self.hud_hide_on_menu=tk.BooleanVar(value=bool(prefs.get('hud_hide_on_menu',True)))
        self.payment_hint=tk.BooleanVar(value=bool(prefs.get('payment_hint',True)))
        self.hermit_hint=tk.BooleanVar(value=bool(prefs.get('hermit_hint',False)))
        self.upgrade_hint=tk.BooleanVar(value=bool(prefs.get('upgrade_hint',False)))
        self.upgrade_cleared_only=tk.BooleanVar(value=bool(prefs.get('upgrade_cleared_only',True)))
        from building_card_hud import card_options
        self.building_card_options=card_options(prefs.get('building_card'))
        self._hud_menu_visibility=MenuVisibility()
        self.map_master_enabled = tk.BooleanVar(value=bool(prefs.get('map_master_enabled',True)))
        self.minimap_enabled = tk.BooleanVar(value=bool(prefs.get('minimap_enabled',True)))
        self.minimap_background = tk.BooleanVar(value=bool(prefs.get('minimap_background',True)))
        self.minimap_label_background = tk.BooleanVar(value=bool(prefs.get('minimap_label_background',True)))
        self.minimap_zero_level = tk.BooleanVar(value=bool(prefs.get('minimap_zero_level',True)))
        self.minimap_trees = tk.BooleanVar(value=bool(prefs.get('minimap_trees',True)))
        self.minimap_workers = tk.BooleanVar(value=bool(prefs.get('minimap_workers',False)))
        self.minimap_farmers = tk.BooleanVar(value=bool(prefs.get('minimap_farmers',False)))
        self.minimap_enemies = tk.BooleanVar(value=bool(prefs.get('minimap_enemies',True)))
        selected_categories=normalized_categories(prefs.get('minimap_categories'))
        self.minimap_categories={name:tk.BooleanVar(value=name in selected_categories) for name in MAP_CATEGORIES}
        self.minimap_levels=tk.BooleanVar(value=bool(prefs.get('minimap_levels',True)))
        self.minimap_wall_health=tk.BooleanVar(value=bool(prefs.get('minimap_wall_health',True)))
        self.minimap_fog=tk.BooleanVar(value=bool(prefs.get('minimap_fog',False)))
        self.minimap_auto_fold=tk.BooleanVar(value=bool(prefs.get('minimap_auto_fold',False)))
        self.minimap_mode = tk.StringVar(value=MAP_MODE_LABELS.get(prefs.get('minimap_mode'),MAP_MODE_LABELS['panorama']))
        self.minimap_zoom = tk.DoubleVar(value=normalized_zoom(prefs.get('minimap_zoom',1.0)))
        self.minimap_zoom_text = tk.StringVar(value=f'{self.minimap_zoom.get():g}×')
        self.map_zoom_help_text = MAP_ZOOM_HELP
        self.minimap_icon_layout = tk.StringVar(value=normalized_layout(prefs.get('minimap_icon_layout','ground')))
        self.minimap_icon_pack = tk.StringVar(value=normalized_pack(prefs.get('minimap_icon_pack','builtin')))
        self.clock_enabled = tk.BooleanVar(value=bool(prefs.get('clock_enabled',True)))
        self.hotkey_deck_enabled = tk.BooleanVar(master=self.root, value=switches['hotkey_deck_enabled'])
        self.hud_launcher_enabled = tk.BooleanVar(value=bool(prefs.get('hud_launcher',True)))
        self.boss_sound_enabled = tk.BooleanVar(master=self.root, value=switches['boss_sound_enabled'])
        self.hud_refresh_auto=tk.BooleanVar(value=bool(prefs.get('hud_refresh_auto',True)))
        self._hud_rate_caption=tk.StringVar(value='自动' if self.hud_refresh_auto.get() else '')
        self.hud_refresh_rate = tk.IntVar(value=int(prefs.get("hud_refresh_rate", 60)) if prefs.get("hud_refresh_rate", 60) in (30, 60, 90, 120, 144, 165, 180) else 60)

        self.init_advisor(prefs)
        self.init_campaign_tools(prefs)

        # Drop-guard & Debounce Flags for silky smooth window resizing
        self._overlay_updating = False
        self._last_radar_display = None

        self.game_folder = _BASE_DIR
        self.dll_path = os.path.join(self.game_folder, "GameAssembly.dll")
        self.backup_path = os.path.join(self.game_folder, "GameAssembly.dll.original")
        self.level0_path = os.path.join(self.game_folder, "KingdomTwoCrowns_Data", "level0")
        self.level0_backup_path = os.path.join(self.game_folder, "KingdomTwoCrowns_Data", "level0.original")

        self._feature_configs = CHEATS
        self.init_standalone_runtime()

        bind_render_variables(self)
        self.overlay = BossOverlay(self.root, self.hooker)
        self.overlay.shortcut_deck_fields = selected_fields(prefs.get('shortcut_deck_fields'))
        self.overlay._sounds = self._sounds = SoundPlayer(prefs.get('sound_profile'))
        from hud_launcher import HudLauncher
        self.hud_launcher = HudLauncher(self.root,user32,lambda:play_ui(self,'window_restored'))
        self.hud_launcher.enabled = self.hud_launcher_enabled.get()
        from advisor_hud import SearchHotspot
        self._map_search_hotspot=SearchHotspot(user32)
        self.overlay.advisor_search_control=True
        from mouse_pointer import PixelMousePointer
        self.mouse_pointer = PixelMousePointer(self.root)
        self.overlay.current_theme = self.current_theme
        self.overlay.building_card_options = self.building_card_options
        self.running = True
        self.is_minimized = False
        self.suppress_diagnostic_popup = tk.BooleanVar(value=False)
        self._last_diag_popup_time = 0
        self.sync_all_hud_options()

        self.init_radial(prefs)
        from controller_shortcuts import ControllerShortcuts
        self._controller = ControllerShortcuts(self, CHEATS, SPEED_PRESETS, prefs)
        self._desktop_cheats = CHEATS
        self._desktop_version = APP_DISPLAY_VERSION
        self._desktop_teleports = TELEPORT_TARGETS
        self.setup_ui()
        self.init_feature_memory()
        self.init_camp_preference()
        self.update_cheat_ui('preserve_camps')
        self.update_cheat_ui('mouse_pointer')
        self.apply_topmost(persist=False, feedback=False)

        # Initial check & sync of developer console disk mod state
        self.update_cheat_ui("unlock_debug")

        # Global Startup Diagnostics Logging
        try:
            is_adm = False
            try:
                is_adm = bool(ctypes.windll.shell32.IsUserAnAdmin())
            except Exception:
                pass
            try:
                self.feedback_store = FeedbackStore()
            except OSError as error:
                debug_logger.warning('[FEEDBACK_IDENTITY_UNAVAILABLE] %s',error)
                self.feedback_store = None
            debug_logger.info(f"[SYSTEM_STARTUP] KingdomTrainer v{APP_DISPLAY_VERSION} initialized. OS: {platform.platform()} ({platform.machine()}), Admin: {is_adm}, Dir: {self.game_folder}")
            debug_logger.info(f"[FILE_STATUS] GameAssembly={os.path.exists(self.dll_path)}, level0={os.path.exists(self.level0_path)}, DiskModApplied={self.is_debug_console_mod_applied()}")
        except Exception as e:
            debug_logger.exception("[SYSTEM_STARTUP_ERR]")

        # Bind minimize/restore events so overlay hides whenever trainer is minimized
        self.root.bind_class("Tk", "<Unmap>", self.on_trainer_unmap, add="+")
        self.root.bind_class("Tk", "<Map>", self.on_trainer_map, add="+")
        self.root.bind_class("Toplevel", "<Map>", self.style_dialog_on_map, add="+")
        def sizing(event):
            if event.widget is self.root:
                geometry = (event.width, event.height)
                if geometry != getattr(self, '_last_root_size', None):
                    self._last_root_size = geometry
                    presentation = getattr(self, '_crownwatch_ui', None)
                    if getattr(presentation, 'resize_controller', None) is None:
                        self._resize_busy_until = time.monotonic() + .18
                        self._defer_resize_paint()
        self.root.bind_class('Tk', '<Configure>', sizing, add='+')

        install_exception_logging(self.root,self.hooker,debug_logger)

        # Threads
        self.monitor_thread = threading.Thread(target=self._memory_connection_worker, daemon=True)
        self.monitor_thread.start()

        self._latest_hud_status = None
        self.radar_thread = threading.Thread(target=self.radar_monitor_loop, daemon=True)
        self.radar_thread.start()

        self.hotkey_thread = threading.Thread(target=self.hotkey_listener_loop, daemon=True)
        self.hotkey_thread.start()

        # Start HUD overlay render tick directly on Tkinter event loop
        self.root.after(30, self._overlay_render_tick)

        self.root.protocol("WM_DELETE_WINDOW", self.on_close)


    def on_trainer_unmap(self, event):
        if event.widget == self.root:
            self.is_minimized = True

    def on_trainer_map(self, event):
        if event.widget == self.root:
            self.is_minimized = False
            presentation=getattr(self,'_crownwatch_ui',None)
            if presentation is not None:presentation.queue_view()

    def _get_user_preferences_path(self):
        from installation_profile import preferences_path
        return str(preferences_path())

    def _load_user_preferences(self):
        cfg_path = self._get_user_preferences_path()
        prefs = {"no_remind": True, "no_open_home": True}
        if os.path.exists(cfg_path):
            try:
                import json
                with open(cfg_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    if isinstance(data, dict):
                        prefs.update(data)
            except Exception:
                pass
        return prefs

    def _save_user_preferences(self, prefs):
        try:
            from user_preferences import save_preferences
            obsolete={'ui_hdr','ui_hdr_peak','ui_hdr_paper'}
            return save_preferences(self._get_user_preferences_path(),
                                    {key:value for key,value in prefs.items() if key not in obsolete})
        except Exception:
            debug_logger.exception('[PREFERENCES_SAVE_FAILED]')
            return False

    def _remember_preferences(self, **values):
        """Merge changed settings into the latest prefs so separate controls do not clobber each other."""
        prefs = self._load_user_preferences()
        prefs.update(values)
        return self._save_user_preferences(prefs) is not False

    def _load_resource_grant_preferences(self, prefs):
        options = prefs.get('resource_grants')
        if not isinstance(options, dict):
            options = {}
        self._resource_prefs_after = None
        self.resource_amounts = {}
        for cheat in CHEATS:
            if 'action_currency' not in cheat:
                continue
            key = cheat['id']
            amount = options.get(key)
            if type(amount) is not int or not 1 <= amount <= MAX_GRANT_AMOUNT:
                amount = cheat['action_amount']
            variable = self.resource_amounts[key] = tk.StringVar(master=self.root, value=str(amount))
            variable.trace_add('write', lambda *_, key=key: self._resource_amount_changed(key))
        self.resource_limit_35 = tk.BooleanVar(master=self.root, value=options.get('limit_35') is not False)
        self.resource_limit_35.trace_add('write', self._queue_resource_grant_preferences)

    def _resource_amount_changed(self, key):
        self.paint_resource_button(key)
        self._queue_resource_grant_preferences()

    def _queue_resource_grant_preferences(self, *_):
        if self._resource_prefs_after is not None:
            self.root.after_cancel(self._resource_prefs_after)
        self._resource_prefs_after = self.root.after(320, self._save_resource_grant_preferences)

    def _save_resource_grant_preferences(self):
        if self._resource_prefs_after is not None:
            self.root.after_cancel(self._resource_prefs_after)
            self._resource_prefs_after = None
        prefs = self._load_user_preferences()
        previous = prefs.get('resource_grants')
        options = dict(previous) if isinstance(previous, dict) else {}
        options['limit_35'] = self.resource_limit_35.get()
        for key, variable in self.resource_amounts.items():
            amount = parse_grant_amount(variable.get())
            if amount is not None:
                options[key] = amount
        if options != previous:
            prefs['resource_grants'] = options
            self._save_user_preferences(prefs)

    def _check_first_launch_guide(self):
        if getattr(self.root,'_crownwatch_agreement_checked',False):return
        from startup_agreement import notice_required,store_for
        if notice_required(self._load_user_preferences(),store_for(self)):
            self.root.after(400,lambda:self.show_anti_scalper_notice(manual_click=False))


    def style_dialog_on_map(self, event):
        top = event.widget
        if (not isinstance(top, tk.Toplevel) or top is getattr(self.overlay, 'top', None)
                or getattr(top, '_advisor_interactive', False)):
            return
        top.attributes('-alpha', self.window_opacity.get()/100)
        if getattr(top, '_crownwatch_workspace', False) or getattr(top, '_initial_text_fit_done', False):
            return
        top._initial_text_fit_done = True
        def fit():
            if not top.winfo_exists():
                return
            desired = max(top.winfo_reqwidth()+20, top.winfo_width())
            def visit(widget):
                nonlocal desired
                if isinstance(widget, tk.Canvas):
                    for item in widget.find_all():
                        if widget.type(item) == 'window':
                            path = widget.itemcget(item, 'window')
                            if path:
                                desired = max(desired, widget.nametowidget(path).winfo_reqwidth()+64)
                for child in widget.winfo_children():
                    visit(child)
            visit(top)
            desired = min(desired, self.root.winfo_screenwidth()-60)
            top.minsize(desired, top.minsize()[1])
            top.geometry(f'{desired}x{top.winfo_height()}')
        top.after_idle(fit)

    def apply_window_opacity(self):
        value = max(35, min(100, float(self.window_opacity.get())))
        from crownwatch_ui.resize_native import set_main_opacity
        set_main_opacity(self.root, value / 100)
        for child in self.root.winfo_children():
            if (isinstance(child, tk.Toplevel) and child is not getattr(self.overlay, 'top', None)
                    and not getattr(child, '_advisor_interactive', False)):
                child.attributes('-alpha', value/100)
        if self._opacity_save_after is not None:
            self.root.after_cancel(self._opacity_save_after)
        def save():
            self._opacity_save_after = None
            prefs = self._load_user_preferences()
            prefs['window_opacity'] = value
            self._save_user_preferences(prefs)
        self._opacity_save_after = self.root.after(300, save)

    def fit_page_width(self, tab):
        frame = self.scroll_frames.get(tab)
        if not frame:
            return
        self.root.update_idletasks()
        desired = max(1040, frame.winfo_reqwidth()+64,
            max((child.winfo_reqwidth()+32 for child in self.root.winfo_children()
                 if isinstance(child, tk.Frame) and child not in self.content_frames.values()), default=0))
        desired = min(desired, self.root.winfo_screenwidth()-60)
        self.root.minsize(desired, 580)
        if not hasattr(self, '_fitted_pages'):
            self._fitted_pages = set()
        if tab not in self._fitted_pages:
            self._fitted_pages.add(tab)
            self.root.geometry(f'{max(desired, self.root.winfo_width())}x{self.root.winfo_height()}')

    def _defer_resize_paint(self):
        # Tk's native child-window repaint dominates live resizing on Windows.
        # Retain the previous client image while sizing, then repaint once.
        if sys.platform != 'win32':
            return
        handle = self.root.winfo_id()
        if not getattr(self, '_resize_paint_frozen', False):
            user32.SendMessageW(ctypes.c_void_p(handle), 0x000B, 0, 0)
            self._resize_paint_frozen = True
        pending = getattr(self, '_resize_paint_after', None)
        if pending is not None:
            self.root.after_cancel(pending)
        def resume():
            self._resize_paint_after = None
            self._resize_paint_frozen = False
            user32.SendMessageW(ctypes.c_void_p(handle), 0x000B, 1, 0)
            user32.RedrawWindow(ctypes.c_void_p(handle), None, None, 0x0085)
        self._resize_paint_after = self.root.after(190, resume)

    def _bind_scroll_layout(self, canvas, frame, window_id):
        pending = [None, None]
        def flush():
            pending[0] = None
            if not canvas.winfo_exists():
                return
            width = pending[1]
            if width is not None and int(float(canvas.itemcget(window_id, 'width'))) != width:
                canvas.itemconfigure(window_id, width=width)
            region = canvas.bbox(window_id)
            if region:
                canvas.configure(scrollregion=region)
        def schedule(event=None):
            sizing = event is not None and event.widget is canvas
            if sizing:
                pending[1] = event.width
                if pending[0] is not None:
                    canvas.after_cancel(pending[0])
                pending[0] = canvas.after(140, flush)
            elif pending[0] is None:
                pending[0] = canvas.after(33, flush)
        canvas.bind('<Configure>', schedule)
        frame.bind('<Configure>', schedule)

    def setup_ui(self):
        self.cheat_widgets = {}
        self.setup_header()
        self.setup_status_card()
        self.setup_theme_bar()
        self.setup_mode_tabs()
        self.setup_content_area()
        self.setup_footer()
        self.switch_tab('general')
        self.set_active_theme(self.current_theme)

        # A Toplevel bind tag is window-local; dialogs never scroll the main page.
        def _on_global_mousewheel(event):
            cur_tab = getattr(self, "current_tab", "general")
            cv = self.canvases.get(cur_tab)
            if cv is not None:
                from wheel_routing import scroll_at_pointer
                return scroll_at_pointer(cv,event)
        self.root.bind("<MouseWheel>", _on_global_mousewheel, add='+')

        # Refresh all canvas scrollregions on initial show
        self.root.update_idletasks()
        for tid, cv in self.canvases.items():
            if cv.winfo_exists():
                cv.configure(scrollregion=cv.bbox("all"))

    def setup_header(self):
        # 1. Header Card (Gold High-Contrast Border)
        header_frame = tk.Frame(self.root, bg="#1A1C29", highlightbackground="#F5B800", highlightthickness=1)
        header_frame.pack(fill="x", padx=16, pady=(8, 3))

        header_top = tk.Frame(header_frame, bg="#1A1C29")
        header_top.pack(fill="x", padx=14, pady=(8, 2))

        title_label = tk.Label(
            header_top,
            text="👑 Crownwatch",
            font=("Segoe UI", 12, "bold"),
            fg="#F5B800",
            bg="#1A1C29"
        )
        title_label.pack(side="left")

        # Top Action Links: Unified About, Rights Protection Toolbox & Diagnostics
        btn_box = tk.Frame(header_top, bg="#1A1C29")
        btn_box.pack(side="right")

        self._language_button=tk.Button(btn_box,text='中文' if current_language()=='en' else 'English',
            command=lambda:self.change_ui_language(),font=('Segoe UI',8,'bold'),bg='#263348',fg='#A6D8F4',
            activebackground='#344964',activeforeground='white',relief='flat',padx=10,pady=5,cursor='hand2')
        self._language_button._i18n_exempt=True
        self._language_button.pack(side='left',padx=3)

        tk.Button(btn_box,text='轮盘',command=self.open_radial_settings,
            font=('Microsoft YaHei UI',8,'bold'),bg='#263348',fg='#A6D8F4',
            activebackground='#344964',activeforeground='white',relief='flat',
            padx=10,pady=5,cursor='hand2').pack(side='left',padx=3)

        tk.Button(btn_box,text='档案',command=self.open_campaign_tools,
            font=('Microsoft YaHei UI',8,'bold'),bg='#263348',fg='#A6D8F4',
            activebackground='#344964',activeforeground='white',relief='flat',
            padx=10,pady=5,cursor='hand2').pack(side='left',padx=3)

        tk.Button(btn_box,text='记忆',command=self.open_feature_memory,
            font=('Microsoft YaHei UI',8,'bold'),bg='#263348',fg='#A6D8F4',
            activebackground='#344964',activeforeground='white',relief='flat',
            padx=10,pady=5,cursor='hand2').pack(side='left',padx=3)

        tk.Button(
            btn_box,
            text="🩺 故障排查",
            font=("Microsoft YaHei UI", 8, "bold"),
            bg="#2D2314",
            fg="#FBBF24",
            activebackground="#45381F",
            activeforeground="#FDE68A",
            relief="flat",
            padx=8,
            pady=2,
            cursor="hand2",
            command=lambda: self.open_diagnostics_window(None)
        ).pack(side="left", padx=(0, 5))

        tk.Button(
            btn_box,
            text="ℹ️ 关于更新",
            font=("Microsoft YaHei UI", 8, "bold"),
            bg="#232B3E",
            fg="#60A5FA",
            activebackground="#2D3748",
            activeforeground="#93C5FD",
            relief="flat",
            padx=8,
            pady=2,
            cursor="hand2",
            command=self.open_about_window
        ).pack(side="left")

        sub_label = tk.Label(
            header_frame,
            text=f"王国：两位君主 · 多功能辅助工具 & 像素HUD (v{APP_DISPLAY_VERSION} · 免费发布 · 非商业许可)",
            font=("Microsoft YaHei UI", 9),
            fg="#CBD5E1",
            bg="#1A1C29",
            anchor="w",
            justify="left"
        )
        sub_label.pack(fill="x", padx=14, pady=(2, 8))

        # Dynamic Anti-Tamper & Scalper Fraud Warning Ribbon (Visible if tampered)
        if not self.integrity_ok:
            tamper_ribbon = tk.Frame(self.root, bg="#3D0B12", highlightbackground="#FF1744", highlightthickness=1)
            tamper_ribbon.pack(fill="x", padx=16, pady=(2, 2))

            tr_inner = tk.Frame(tamper_ribbon, bg="#3D0B12")
            tr_inner.pack(fill="x", padx=12, pady=5)

            tk.Label(
                tr_inner,
                text="🚨 【侵权倒卖警报】检测到当前软件非作者原版，已被黑产商家二次恶意篡改倒卖！",
                font=("Microsoft YaHei UI", 9, "bold"),
                fg="#FF8A80",
                bg="#3D0B12"
            ).pack(side="left")

            tk.Button(
                tr_inner,
                text="🛡️ 打开维权工具箱 (一键退款申诉)",
                font=("Microsoft YaHei UI", 9, "bold"),
                bg="#FF1744",
                fg="#FFFFFF",
                activebackground="#D50000",
                activeforeground="#FFFFFF",
                relief="flat",
                padx=8,
                pady=2,
                cursor="hand2",
                command=self.open_rights_protection_toolbox
            ).pack(side="right")

    def setup_status_card(self):
        # 2. Connection Status & Options Card
        status_card = tk.Frame(self.root, bg="#181A26", highlightbackground="#2A2D40", highlightthickness=1)
        status_card.pack(fill="x", padx=16, pady=3)

        status_inner = tk.Frame(status_card, bg="#181A26")
        status_inner.pack(fill="x", padx=14, pady=5)

        tk.Checkbutton(
            status_inner,
            text="软件音效",
            variable=self.sound_enabled,
            command=self.toggle_master_sound,
            font=("Microsoft YaHei UI", 9, "bold"),
            fg="#F1F5F9",
            bg="#181A26",
            selectcolor="#0F172A",
            activebackground="#181A26",
            activeforeground="#FFFFFF"
        ).pack(side="right", padx=(4, 0))

        tk.Checkbutton(
            status_inner,
            text="窗口置顶",
            variable=self.ontop_enabled,
            command=self.apply_topmost,
            font=("Microsoft YaHei UI", 9, "bold"),
            fg="#F1F5F9",
            bg="#181A26",
            selectcolor="#0F172A",
            activebackground="#181A26",
            activeforeground="#FFFFFF"
        ).pack(side="right", padx=(0, 6))

        self.status_dot = tk.Label(status_inner, text="○", font=("Segoe UI", 13, "bold"), fg="#FBBF24", bg="#181A26")
        self.status_dot.pack(side="left", padx=(0, 6))

        self.status_text = tk.Label(
            status_inner,
            text="等待游戏启动中... (打开游戏将自动连接)",
            font=("Microsoft YaHei UI", 9, "bold"),
            fg="#FBBF24",
            bg="#181A26",
            anchor="w"
        )
        self.status_text.pack(side="left", fill="x", expand=True)

    def setup_theme_bar(self):
        # Dedicated Civilization / DLC Biome Terminology Switcher Bar
        theme_frame = tk.Frame(self.root, bg="#151722", highlightbackground="#2A2D40", highlightthickness=1)
        self._memory_theme_bar = theme_frame
        theme_frame.pack(fill="x", padx=16, pady=(1, 3))

        t_inner = tk.Frame(theme_frame, bg="#151722")
        t_inner.pack(fill="x", padx=12, pady=4)

        tk.Label(
            t_inner,
            text="🏛️ 文明/DLC:",
            font=("Microsoft YaHei UI", 8, "bold"),
            fg="#94A3B8",
            bg="#151722"
        ).pack(side="left", padx=(0, 4))

        self.theme_buttons = {}
        themes_config = [
            ("medieval", "🏰 欧洲经典", "#F5B800", "#423214"),
            ("shogun", "⛩️ 幕府时代", "#EF4444", "#42181C"),
            ("dead_lands", "💀 死亡之地", "#C084FC", "#381845"),
            ("norse_lands", "🛡️ 北欧深处", "#38BDF8", "#123240"),
            ("call_of_olympus", "⚡ 奥林匹斯", "#FBBF24", "#3D2B14"),
            ("pharaoh_lands", "法老之地", "#EBC686", "#3B2E22"),
        ]

        btn_container = tk.Frame(t_inner, bg="#151722")
        btn_container.pack(side="left", fill="x", expand=True)
        for col in range(len(themes_config)):
            btn_container.columnconfigure(col, weight=1)

        for col, (tid, tname, accent_fg, accent_bg) in enumerate(themes_config):
            btn = tk.Label(
                btn_container,
                text=tname,
                font=("Microsoft YaHei UI", 8, "bold"),
                relief="flat",
                pady=2,
                cursor="arrow"
            )
            btn.grid(row=0, column=col, padx=2, sticky="ew")
            self.theme_buttons[tid] = {
                "btn": btn,
                "name": tname,
                "fg": accent_fg,
                "bg": accent_bg
            }

        self._update_theme_buttons_ui()

        # Real-time intelligent auto-detection capsule
        self.lbl_detected_context = tk.Label(
            theme_frame,
            text="⚪ 自动侦测中... (启动游戏后自动感知战役模式/DLC文明/岛屿/君主)",
            font=("Microsoft YaHei UI", 8),
            fg="#64748B",
            bg="#151722",
            anchor="w"
        )
        self.lbl_detected_context.pack(fill="x", padx=14, pady=(0, 4))

    def _update_theme_buttons_ui(self):
        for tid, item in self.theme_buttons.items():
            btn = item["btn"]
            if tid == self.current_theme:
                btn.config(
                    bg=item["bg"],
                    fg=item["fg"],
                    highlightthickness=1,
                    highlightbackground=item["fg"]
                )
            else:
                btn.config(
                    bg="#1E2130",
                    fg="#94A3B8",
                    highlightthickness=0
                )

    def set_active_theme(self, theme_key, auto_detected=False):
        if theme_key not in THEME_TERMINOLOGY:
            return
        # Purely driven by in-game auto-detection: players cannot manually click to switch, avoiding desync or crash
        if not auto_detected:
            return
        if self.current_theme == theme_key:
            self.sync_specialist_row(theme_key)
            return
        self.current_theme = theme_key
        self.sync_specialist_row(theme_key)
        if hasattr(self, 'theme_buttons'):
            self._update_theme_buttons_ui()

        # Save preference
        prefs = self._load_user_preferences()
        prefs["theme"] = theme_key
        self._save_user_preferences(prefs)

        t_data = THEME_TERMINOLOGY[theme_key]

        # 1. Update Speed Card titles
        if hasattr(self, 'lbl_monarch_title') and self.lbl_monarch_title.winfo_exists():
            label=self.lbl_monarch_title
            name=f"🐎 {t_data['ruler']}坐骑移动速度 [Alt+1~9] (主角专享)"
            label.config(text=getattr(label,'_feature_caption',str)(name))
        if hasattr(self, 'lbl_npc_title') and self.lbl_npc_title.winfo_exists():
            label=self.lbl_npc_title
            name=f"👥 {t_data['npc_group']}移速 [Ctrl+1~9]（仅友方）"
            label.config(text=getattr(label,'_feature_caption',str)(name))

        # 2. Update Cheat Cards text
        if hasattr(self, 'cheat_widgets'):
            for cid, w_info in self.cheat_widgets.items():
                if cid in t_data.get("cheats", {}):
                    t_name, t_desc = t_data["cheats"][cid]
                    if "name_lbl" in w_info and w_info["name_lbl"].winfo_exists():
                        label=w_info["name_lbl"]
                        label.config(text=getattr(label,'_feature_caption',str)(t_name))
                    if "desc_lbl" in w_info and w_info["desc_lbl"].winfo_exists():
                        w_info["desc_lbl"].config(text=t_desc)
                else:
                    ch = w_info.get("cheat")
                    if ch:
                        if "name_lbl" in w_info and w_info["name_lbl"].winfo_exists():
                            label=w_info["name_lbl"]
                            label.config(text=getattr(label,'_feature_caption',str)(ch["name"]))
                        if "desc_lbl" in w_info and w_info["desc_lbl"].winfo_exists():
                            w_info["desc_lbl"].config(text=ch["desc"])

        # 3. Synchronize with Overlay
        if hasattr(self, 'overlay') and self.overlay:
            self.overlay.current_theme = theme_key

        if hasattr(self, 'log_label'):
            if auto_detected:
                self.log(f"自动感知：已实时识别游戏文明为【{t_data['name']}】，全界面名词已自动替换！")
            else:
                self.log(f"已切换游戏文明为【{t_data['name']}】，全界面名词已动态替换为对应时代称谓！")

    def sync_game_context_ui(self, ctx):
        if not memory_allowed(self):
            return
        if not ctx:
            return
        self._diagnostic_game_context={key:ctx.get(key) for key in ('mode','mode_name','theme_key','biome_name','island','island_name','is_playing')}
        panel = getattr(getattr(self, '_crownwatch_ui', None), 'pharaoh_panel', None)
        if panel is not None:
            panel.present(ctx.get('pharaoh_progress') if ctx.get('is_playing') else None)
        theme_key = ctx.get("theme_key", "medieval")
        if getattr(self,"overlay",None):
            theme = theme_key if ctx.get("is_playing") else None
            if theme != getattr(self.overlay,"building_theme",None):
                self.overlay.building_theme = theme
                self._hud_last_signature = None
        if theme_key in THEME_TERMINOLOGY and theme_key != self.current_theme:
            self.set_active_theme(theme_key, auto_detected=True)

        if hasattr(self, 'lbl_detected_context') and self.lbl_detected_context.winfo_exists():
            if ctx.get("is_playing", False):
                txt = f"🟢 实时识别：{ctx['mode_name']} · {ctx['biome_name']} · {ctx['island_name']} · {ctx['monarch_name']}"
                self.lbl_detected_context.config(text=txt, fg="#2ECC71")
            elif self.hooker.h_process:
                txt = f"🟡 游戏就绪：{ctx['biome_name']} (等待载入战局/主菜单)"
                self.lbl_detected_context.config(text=txt, fg="#F5B800")
            else:
                self.lbl_detected_context.config(text="⚪ 游戏未运行 (启动游戏后自动感知战役模式/DLC文明/岛屿/君主)", fg="#64748B")

    def setup_mode_tabs(self):
        # 3. Main Navigation Bar with High Contrast & Vivid Mode Accents
        nav_frame = tk.Frame(self.root, bg="#12131A")
        self._memory_nav = nav_frame
        nav_frame.pack(fill="x", padx=16, pady=(4, 5))

        tabs = [
            ("general", "🌐 通用与基础辅助", "核心生存 · 双平滑调速 · 全岛透视HUD"),
            ("campaign", "👑 战役模式专区", "战役进度 · 伙伴保护 · 航海与科技"),
            ("challenge", "⚔️ 挑战岛极限专区", "5大官方挑战岛 · 伴生物防盗 · 苛刻规则豁免"),
            ("devtools", "🛠️ 开发者工坊 (全功能)", "全图瞬移 · 时代神像解锁 · 昼夜导演 · 衰败管控")
        ]

        for idx, (tab_id, title, desc) in enumerate(tabs):
            btn_card = tk.Frame(nav_frame, bg="#1A1C29", highlightbackground="#2D3748", highlightthickness=1)
            btn_card.grid(row=0, column=idx, sticky="ew", padx=3)
            nav_frame.grid_columnconfigure(idx, weight=1, uniform="nav_tab")

            lbl_title = tk.Label(btn_card, text=title, font=("Microsoft YaHei UI", 10, "bold"), fg="#E2E8F0", bg="#1A1C29", cursor="hand2")
            lbl_title.pack(anchor="center", pady=(6, 1))

            lbl_desc = tk.Label(btn_card, text=desc, font=("Microsoft YaHei UI", 8), fg="#64748B", bg="#1A1C29", cursor="hand2")
            lbl_desc.pack(anchor="center", pady=(0, 6))

            for widget in (btn_card, lbl_title, lbl_desc):
                widget.bind("<Button-1>", lambda e, tid=tab_id: self.switch_tab(tid))

            self.tab_buttons[tab_id] = {
                "card": btn_card,
                "title": lbl_title,
                "desc": lbl_desc
            }

    def setup_content_area(self):
        self.container = tk.Frame(self.root, bg="#12131A")
        self.container.pack(fill="both", expand=True, padx=16, pady=(0, 3))

        self.build_general_tab(self.container)
        self.build_campaign_tab(self.container)
        self.build_challenge_tab(self.container)
        self.build_devtools_tab(self.container)

    def setup_footer(self):
        footer_frame = tk.Frame(self.root, bg="#181A26", highlightbackground="#2A2D40", highlightthickness=1)
        footer_frame.pack(fill="x", padx=16, pady=(3, 8))

        self.log_label = tk.Label(
            footer_frame,
            text="💡 快捷键：F1~F4 / F7~F9 功能 · F5、F6 空闲 · F10 国库 · F11 HUD · Alt+1~9 君主 · Ctrl+1~9 NPC",
            font=("Microsoft YaHei UI", 9),
            fg="#E2E8F0",
            bg="#181A26"
        )
        self.log_label.pack(side="left", padx=12, pady=5)

        tk.Label(
            footer_frame,
            text="快捷键全局监听: 激活中",
            font=("Microsoft YaHei UI", 8),
            fg="#94A3B8",
            bg="#181A26"
        ).pack(side="right", padx=12)

        tk.Button(
            footer_frame,
            text="🩺 故障排查",
            font=("Microsoft YaHei UI", 8),
            bg="#24283B",
            fg="#38BDF8",
            activebackground="#333852",
            activeforeground="#FFFFFF",
            relief="flat",
            padx=8,
            pady=1,
            cursor="hand2",
            command=lambda: self.open_diagnostics_window(None)
        ).pack(side="right", padx=(0, 6))

    def switch_tab(self, tab_id):
        if not memory_allowed(self):
            return
        self.current_tab = tab_id
        for tid, comp in self.tab_buttons.items():
            card = comp["card"]
            lbl_title = comp["title"]
            lbl_desc = comp["desc"]
            if tid == tab_id:
                if tab_id == "general":
                    card.config(bg="#1E293B", highlightbackground="#38BDF8", highlightthickness=2)
                    lbl_title.config(bg="#1E293B", fg="#38BDF8")
                    lbl_desc.config(bg="#1E293B", fg="#93C5FD")
                elif tab_id == "campaign":
                    card.config(bg="#132B20", highlightbackground="#10B981", highlightthickness=2)
                    lbl_title.config(bg="#132B20", fg="#34D399")
                    lbl_desc.config(bg="#132B20", fg="#6EE7B7")
                elif tab_id == "challenge":
                    card.config(bg="#31151D", highlightbackground="#F43F5E", highlightthickness=2)
                    lbl_title.config(bg="#31151D", fg="#FB7185")
                    lbl_desc.config(bg="#31151D", fg="#FDA4AF")
                elif tab_id == "devtools":
                    card.config(bg="#2D2115", highlightbackground="#F59E0B", highlightthickness=2)
                    lbl_title.config(bg="#2D2115", fg="#FBBF24")
                    lbl_desc.config(bg="#2D2115", fg="#FDE68A")
            else:
                card.config(bg="#1A1C29", highlightbackground="#2D3748", highlightthickness=1)
                lbl_title.config(bg="#1A1C29", fg="#E2E8F0")
                lbl_desc.config(bg="#1A1C29", fg="#64748B")

        for tid, frame in self.content_frames.items():
            if tid == tab_id:
                frame.pack(fill="both", expand=True)
            else:
                frame.pack_forget()
        self.fit_page_width(tab_id)
        self.root.update_idletasks()
        cv = self.canvases.get(tab_id)
        if cv and cv.winfo_exists():
            cv.configure(scrollregion=cv.bbox("all"))

    def _bind_mousewheel(self, canvas, scroll_frame):
        # Main pages share the root-local router; a guide owns its own window.
        top=canvas.winfo_toplevel()
        if top is self.root:return
        from wheel_routing import scroll_at_pointer
        top.bind('<MouseWheel>',lambda event:scroll_at_pointer(canvas,event),add='+')

    # =========================================================================
    # 🌐 Tab 1: 通用与基础辅助 (Dual Speeds + 9 HUD Options + Radar + 12 Cheats)
    # =========================================================================
    def build_general_tab(self, parent):
        outer = tk.Frame(parent, bg="#12131A")
        self.content_frames["general"] = outer

        canvas = tk.Canvas(outer, bg="#12131A", highlightthickness=0)
        scrollbar = ttk.Scrollbar(outer, orient="vertical", command=canvas.yview)
        scroll_frame = tk.Frame(canvas, bg="#12131A")

        win_id = canvas.create_window((0, 0), window=scroll_frame, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)

        self._bind_scroll_layout(canvas, scroll_frame, win_id)
        self._bind_mousewheel(canvas, scroll_frame)

        self.canvases["general"] = canvas
        self.scroll_frames["general"] = scroll_frame
        self.canvas_window_ids["general"] = win_id

        # 1. Dual Independent Speed Multipliers Card
        speed_card = tk.Frame(scroll_frame, bg="#1A1C29", highlightbackground="#0284C7", highlightthickness=1)
        speed_card.pack(fill="x", pady=(0, 6))

        # 1.1 Monarch Speed (Sky Blue)
        m_head = tk.Frame(speed_card, bg="#1A1C29")
        m_head.pack(fill="x", padx=14, pady=(6, 1))
        self.lbl_monarch_title = tk.Label(m_head, text="🐎 君主坐骑移动速度 [Alt+1~9] (主角专享)", font=("Microsoft YaHei UI", 10, "bold"), fg="#38BDF8", bg="#1A1C29")
        self.lbl_monarch_title.pack(side="left")
        self.lbl_monarch_val = tk.Label(m_head, text="[ 当前倍速: 1.0x (原速) ]", font=("Microsoft YaHei UI", 9, "bold"), fg="#4ADE80", bg="#1A1C29")
        self.lbl_monarch_val.pack(side="right")

        m_body = tk.Frame(speed_card, bg="#1A1C29")
        m_body.pack(fill="x", padx=14, pady=(1, 4))
        self.monarch_slider = SpeedSlider(m_body, variable=self.monarch_speed,
            command=self.on_slider_monarch_speed_change, accent="#38BDF8")
        self.monarch_slider.pack(fill="x", pady=(1, 4))

        m_presets = tk.Frame(m_body, bg="#1A1C29")
        m_presets.pack(fill="x")
        self.build_speed_presets(m_presets, "monarch", self.monarch_speed, "Alt", "#38BDF8")

        # Divider
        tk.Frame(speed_card, bg="#2C2E42", height=1).pack(fill="x", padx=14, pady=5)

        # 1.2 NPC Speed (Vivid Purple)
        n_head = tk.Frame(speed_card, bg="#1A1C29")
        n_head.pack(fill="x", padx=14, pady=(1, 1))
        self.lbl_npc_title = tk.Label(n_head, text="👥 友方 NPC (工匠/弓手)移速 [Ctrl+1~9]", font=("Microsoft YaHei UI", 10, "bold"), fg="#C084FC", bg="#1A1C29")
        self.lbl_npc_title.pack(side="left")
        self.lbl_npc_val = tk.Label(n_head, text="[ 当前倍速: 1.0x (原速) ]", font=("Microsoft YaHei UI", 9, "bold"), fg="#E9D5FF", bg="#1A1C29")
        self.lbl_npc_val.pack(side="right")

        n_body = tk.Frame(speed_card, bg="#1A1C29")
        n_body.pack(fill="x", padx=14, pady=(1, 6))
        self.npc_slider = SpeedSlider(n_body, variable=self.npc_speed,
            command=self.on_slider_npc_speed_change, accent="#C084FC")
        self.npc_slider.pack(fill="x", pady=(1, 4))

        n_presets = tk.Frame(n_body, bg="#1A1C29")
        n_presets.pack(fill="x")
        self.build_speed_presets(n_presets, "npc", self.npc_speed, "Ctrl", "#C084FC")

        # 2. In-Game Pixel HUD Card (Crimson Border + 9 Sub-options + Radar status)
        hud_card = tk.Frame(scroll_frame, bg="#1A1C29", highlightbackground="#806447", highlightthickness=1)
        hud_card.pack(fill="x", pady=(0, 6))

        h_top = tk.Frame(hud_card, bg="#1A1C29")
        h_top.pack(fill="x", padx=14, pady=(6, 2))
        tk.Label(h_top, text="游戏内 HUD", font=("Microsoft YaHei UI", 11, "bold"), fg="#E8C986", bg="#1A1C29").pack(side="left")

        h_ctrl = tk.Frame(h_top, bg="#1A1C29")
        h_ctrl.pack(side="left", fill="x", expand=True, padx=(16,0), pady=(0,2))
        tk.Checkbutton(h_ctrl, text="总开关：开启游戏内 HUD [F11]", variable=self.boss_hud_enabled, command=self.toggle_master_hud, font=("Microsoft YaHei UI", 9, "bold"), fg="#38BDF8", bg="#1A1C29", selectcolor="#0F172A", activebackground="#1A1C29", activeforeground="#FFFFFF").pack(side="left", padx=(0, 8))

        tk.Button(h_ctrl, text="🎯 模拟HUD预览 (5s)", font=("Microsoft YaHei UI", 8, "bold"), bg="#3B1C22", fg="#FF6B6B", activebackground="#4E252E", activeforeground="#FFFFFF", relief="flat", padx=8, pady=2, cursor="hand2", command=self.test_boss_overlay).pack(side="right")

        from hud_settings_ui import HudSettings
        settings = self._hud_settings_ui = HudSettings(hud_card,canvas)
        text = '#D8DDEC'
        settings.checks('combat','角色状态',(
            ('王国子民','#8CDD9F',self.citizen_bar_enabled,self.toggle_citizen_bar),
            ('扎堆合并','#91C6DF',self.merge_bars_enabled,self.toggle_merge_bars),
            ('坐骑耐力',text,self.stamina_bar_enabled,self.toggle_stamina_bar),
        ))
        settings.checks('combat','敌群与雷达',(
            ('Boss血条','#F1C67B',self.boss_bar_enabled,self.toggle_boss_bar),
            ('贪婪小怪','#EAA296',self.greed_bar_enabled,self.toggle_greed_bar),
            ('突袭雷达',text,self.boss_radar_enabled,self.toggle_boss_radar),
            ('突袭警报音效',text,self.boss_sound_enabled,self.toggle_boss_sound),
        ))
        building_details=settings.side_panel('building')
        settings.checks('building','世界量条',(
            ('防御工事','#F1C67B',self.structure_bar_enabled,self.toggle_structure_bar),
        ))
        from context_hud import build_card_controls, build_context_controls
        build_context_controls(self,settings.controls['building'],include_card=False)
        tk.Label(settings.controls['building'],text='设施情报  Ctrl+I',bg='#1A1C29',fg='#A7ADBC',
            font=('Microsoft YaHei UI',9)).pack(anchor='w',padx=12,pady=(0,3))
        settings.checks('map','地图与时钟',(
            ('地图总开关','#E6C889',self.map_master_enabled,self.toggle_map_master),
            ('岛屿小地图',text,self.minimap_enabled,self.toggle_navigation_hud),
            ('当天游戏时钟',text,self.clock_enabled,self.toggle_navigation_hud),
        ))
        settings.checks('kingdom','资源与防线',(
            ('国库看板',text,self.stats_hud_enabled,self.toggle_stats_hud),
            ('防线与经营信息','#B8DFAB',self.information_enabled,self.toggle_information_hud),
            ('信息面板背景',text,self.information_background,self.toggle_information_hud),
        ))
        settings.checks('display','界面行为',(
            ('暂停菜单避让',text,self.hud_hide_on_menu,self.toggle_pause_hud),
            ('快捷看板 [Ctrl+F11]','#E9CB88',self.hotkey_deck_enabled,self.toggle_hotkey_deck_ui),
        ))
        if hasattr(self,'build_advisor_controls'):
            self.build_advisor_controls(settings)
        build_card_controls(self,building_details)

        refresh_row = tk.Frame(settings.panels['display'], bg='#1A1C29')
        refresh_row.pack(fill='x', padx=12, pady=(3, 6))
        tk.Label(refresh_row, text='HUD刷新率：', fg='#CBD5E1', bg='#1A1C29', font=('Microsoft YaHei UI', 8)).pack(side='left')
        rate_choice=self._hud_dark_choice(refresh_row,self.hud_refresh_rate,(30,60,90,120,144,165,180),self.set_hud_refresh_rate,width=5)
        rate_choice._hud_search_name='HUD 刷新率'
        rate_choice.pack(side='left',padx=6)
        tk.Checkbutton(refresh_row,text='自动匹配屏幕',variable=self.hud_refresh_auto,command=self.toggle_hud_refresh_auto,
            fg='#CBD5E1',bg='#1A1C29',selectcolor='#0F172A',activebackground='#1A1C29',
            activeforeground='#F5DCA7',font=('Microsoft YaHei UI',9)).pack(side='left',padx=8)
        tk.Label(refresh_row,textvariable=self._hud_rate_caption,fg='#D6B879',bg='#1A1C29',
            font=('Microsoft YaHei UI',8)).pack(side='left',padx=4)

        tk.Button(refresh_row,text='信息卡布局',command=lambda:self.open_hud_layout_editor(),
            bg='#342824',fg='#F5DCA7',activebackground='#48372D',relief='flat',
            font=('Microsoft YaHei UI',9),padx=12,pady=3).pack(side='right',padx=8)

        nav_card=tk.Frame(settings.panels['map'],bg='#1A1C29')
        nav_card.pack(fill='x',padx=14,pady=(8,10))
        map_row = tk.Frame(nav_card,bg='#1A1C29')
        map_row.pack(fill='x',padx=14,pady=(2,6))
        tk.Label(map_row,text='小地图样式',fg='#D6B879',bg='#1A1C29',font=('Microsoft YaHei UI',9)).pack(side='left')
        map_choice = self._hud_dark_choice(map_row,self.minimap_mode,tuple(MAP_MODE_LABELS.values()),self.toggle_navigation_hud,width=22)
        map_choice._hud_search_name='小地图样式'
        map_choice.pack(side='left',padx=8)
        tk.Label(map_row,text='双击图标瞬移；组合图标前往代表地点',fg='#94A3B8',bg='#1A1C29',font=('Microsoft YaHei UI',8)).pack(side='left')
        backgrounds=tk.Frame(nav_card,bg='#1A1C29')
        backgrounds.pack(fill='x',padx=14,pady=(0,6))
        tk.Label(backgrounds,text='背景',fg='#D6B879',bg='#1A1C29',font=('Microsoft YaHei UI',9)).pack(side='left',padx=(0,8))
        for title,var,command in (('地图背景',self.minimap_background,self.toggle_navigation_hud),
            ('地点名称背景',self.minimap_label_background,self.toggle_navigation_hud)):
            tk.Checkbutton(backgrounds,text=title,variable=var,command=command,bg='#1A1C29',fg='#99B1B7',
                selectcolor='#0F172A',activebackground='#1A1C29',activeforeground='#F5DCA7',
                font=('Microsoft YaHei UI',9)).pack(side='left',padx=(0,16))
        map_options=tk.Frame(nav_card,bg='#1A1C29')
        map_options.pack(fill='x',padx=14,pady=(0,6))
        for title,var in (('实时怪物位置',self.minimap_enemies),('设施等级',self.minimap_levels),('最前沿城墙耐久',self.minimap_wall_health)):
            tk.Checkbutton(map_options,text=title,variable=var,command=self.toggle_navigation_hud,
                bg='#1A1C29',fg='#D6B879',selectcolor='#0F172A',activebackground='#1A1C29',
                activeforeground='#F5DCA7',font=('Microsoft YaHei UI',9)).pack(side='left',padx=(0,16))
        unit_options=tk.Frame(nav_card,bg='#1A1C29')
        unit_options.pack(fill='x',padx=14,pady=(0,6))
        for title,var in (('工匠位置',self.minimap_workers),('农夫位置',self.minimap_farmers)):
            tk.Checkbutton(unit_options,text=title,variable=var,command=self.toggle_navigation_hud,
                bg='#1A1C29',fg='#D6B879',selectcolor='#0F172A',activebackground='#1A1C29',
                activeforeground='#F5DCA7',font=('Microsoft YaHei UI',9)).pack(side='left',padx=(0,16))
        category_header=tk.Frame(nav_card,bg='#1A1C29');category_header.pack(fill='x',padx=14,pady=(2,4))
        visibility_options=tk.Frame(nav_card,bg='#1A1C29');visibility_options.pack(fill='x',padx=14,pady=(0,6),before=category_header)
        for title,var in (('0级建筑',self.minimap_zero_level),('树木',self.minimap_trees)):
            tk.Checkbutton(visibility_options,text=title,variable=var,command=self.toggle_navigation_hud,
                bg='#1A1C29',fg='#D6B879',selectcolor='#0F172A',activebackground='#1A1C29',
                activeforeground='#F5DCA7',font=('Microsoft YaHei UI',9)).pack(side='left',padx=(0,16))
        discovery_options=tk.Frame(nav_card,bg='#1A1C29')
        discovery_options.pack(fill='x',padx=14,pady=(0,6),before=category_header)
        for title,var in (('防剧透：仅显示已探索',self.minimap_fog),('静止8秒收起，移动展开',self.minimap_auto_fold)):
            tk.Checkbutton(discovery_options,text=title,variable=var,command=self.toggle_navigation_hud,
                bg='#1A1C29',fg='#D6B879',selectcolor='#0F172A',activebackground='#1A1C29',
                activeforeground='#F5DCA7',font=('Microsoft YaHei UI',9)).pack(side='left',padx=(0,16))
        tk.Label(category_header,text='地点分类',fg='#D6B879',bg='#1A1C29',font=('Microsoft YaHei UI',9)).pack(side='left')
        self._hud_dark_button(category_header,'全选',lambda:self.set_minimap_categories(True),5).pack(side='left',padx=8)
        self._hud_dark_button(category_header,'清空',lambda:self.set_minimap_categories(False),5).pack(side='left')
        category_row=tk.Frame(nav_card,bg='#1A1C29');category_row.pack(fill='x',padx=14,pady=(0,8))
        for i,(name,var) in enumerate(self.minimap_categories.items()):
            tk.Checkbutton(category_row,text=name,variable=var,command=self.toggle_navigation_hud,
                bg='#1A1C29',fg='#D6B879',selectcolor='#0F172A',activebackground='#1A1C29',
                activeforeground='#F5DCA7',font=('Microsoft YaHei UI',9)).grid(row=i//5,column=i%5,sticky='w',padx=(0,14),pady=2)
        zoom_row = tk.Frame(nav_card,bg='#1A1C29')
        zoom_row.pack(fill='x',padx=14,pady=(0,6))
        tk.Label(zoom_row,text='地图缩放',fg='#D6B879',bg='#1A1C29',font=('Microsoft YaHei UI',9)).pack(side='left',padx=(0,8))
        self._hud_dark_button(zoom_row,'－',lambda:self.change_minimap_zoom(-1),3).pack(side='left')
        tk.Label(zoom_row,textvariable=self.minimap_zoom_text,width=5,fg='#F5DCA7',bg='#1A1C29',font=('Microsoft YaHei UI',10,'bold')).pack(side='left')
        self._hud_dark_button(zoom_row,'＋',lambda:self.change_minimap_zoom(1),3).pack(side='left')
        self._hud_dark_button(zoom_row,'全岛',lambda:self.change_minimap_zoom(0),5).pack(side='left',padx=6)
        self._add_map_zoom_help(zoom_row)
        tk.Label(zoom_row,text='游戏前台按 ＋ / －；放大后跟随君主',fg='#94A3B8',bg='#1A1C29',font=('Microsoft YaHei UI',8)).pack(side='left')
        icon_layout_row=tk.Frame(nav_card,bg='#1A1C29')
        icon_layout_row.pack(fill='x',padx=14,pady=(0,5))
        tk.Label(icon_layout_row,text='图标排布',fg='#D6B879',bg='#1A1C29',font=('Microsoft YaHei UI',9)).pack(side='left',padx=(0,6))
        for key,label in ICON_LAYOUTS.items():
            tk.Radiobutton(icon_layout_row,text=label,value=key,variable=self.minimap_icon_layout,indicatoron=False,relief='flat',padx=9,pady=5,
                command=self.toggle_navigation_hud,bg='#1A1C29',fg='#E2E8F0',selectcolor='#0F172A',
                activebackground='#1A1C29',activeforeground='#F5DCA7',font=('Microsoft YaHei UI',8)).pack(side='left',padx=3)
        self._build_map_icon_picker(nav_card)

        # Radar Live Status Display Box
        r_box = tk.Frame(settings.panels["combat"], bg="#151C29", highlightbackground="#313C4D", highlightthickness=1)
        r_box.pack(fill="x", padx=14, pady=(2, 6))
        self.lbl_radar_status = tk.Label(
            r_box,
            text="🟢 雷达侦测中 · 暂无 Boss 威胁",
            font=("Microsoft YaHei UI", 9, "bold"),
            fg="#E2E8F0",
            bg="#151C29",
            justify="left",
            anchor="w"
        )
        self.lbl_radar_status.pack(fill="x", padx=10, pady=5)
        r_box.bind("<Configure>", lambda event:self.lbl_radar_status.configure(wraplength=max(120,event.width-22)))
        settings.finish(h_ctrl)

        # 3. Quick Action Buttons Card
        act_card = tk.Frame(scroll_frame, bg="#181A26", highlightbackground="#2A2D40", highlightthickness=1)
        act_card.pack(fill="x", pady=(0, 6))
        act_box = tk.Frame(act_card, bg="#181A26")
        act_box.pack(fill="x", padx=14, pady=5)
        for col_i in range(3):
            act_box.grid_columnconfigure(col_i, weight=1, uniform="actcol")

        tk.Button(act_box, text="⚡ 通用推荐配置", font=("Microsoft YaHei UI", 9, "bold"), bg="#163B2B", fg="#4ADE80", activebackground="#1E4D38", activeforeground="#FFFFFF", relief="flat", padx=4, pady=4, cursor="hand2", command=lambda: self.enable_recommended_tab("general")).grid(row=0, column=0, sticky="ew", padx=(0, 3))
        tk.Button(act_box, text="🔄 全部恢复关闭", font=("Microsoft YaHei UI", 9, "bold"), bg="#3B1C22", fg="#FF6B6B", activebackground="#4E252E", activeforeground="#FFFFFF", relief="flat", padx=4, pady=4, cursor="hand2", command=lambda: self.disable_tab("general")).grid(row=0, column=1, sticky="ew", padx=3)
        tk.Button(act_box, text="📦 永久免开补丁...", font=("Microsoft YaHei UI", 9, "bold"), bg="#1E2A4A", fg="#38BDF8", activebackground="#2A3B66", activeforeground="#FFFFFF", relief="flat", padx=4, pady=4, cursor="hand2", command=self.open_patch_manager).grid(row=0, column=2, sticky="ew", padx=(3, 0))

        # 4. Cheats List with Gold Section Headers
        self._basic_configs=basic_configs()
        facilities_card=self.build_basic_facilities(scroll_frame)
        category_groups=[]
        current_cat = None
        for cheat in CHEATS:
            if cheat.get("tab") != "general" or cheat.get('custom_basic'):
                continue
            cat = cheat["category"]
            if cat != current_cat:
                current_cat = cat
                category_header=tk.Label(scroll_frame, text=f"  ◆ {cat}", font=("Microsoft YaHei UI", 10, "bold"), fg="#FBBF24", bg="#12131A",anchor='w')
                category_header.pack(fill='x',anchor="w", pady=(6, 2))
                category_groups.append((cat,category_header,[]))

            row = tk.Frame(scroll_frame, bg="#1B1C28", highlightbackground="#2C2E42", highlightthickness=1)
            row.pack(fill="x", pady=2)
            category_groups[-1][2].append(row)

            pill_bg = cheat.get("pill_bg", "#1E293B")
            pill_fg = cheat.get("pill_fg", "#38BDF8")
            pill_txt = cheat.get("pill_text", cheat["hotkey_name"])
            font_family = "Consolas" if pill_txt.startswith("F") else "Microsoft YaHei UI"
            tk.Label(row, text=f"[{pill_txt}]", font=(font_family, 9, "bold"), fg=pill_fg, bg=pill_bg, padx=8, pady=4).pack(side="left", padx=(10, 6), pady=6)

            toggle_btn = tk.Button(
                row,
                text="⚪ 未开启",
                font=("Microsoft YaHei UI", 9, "bold"),
                fg="#94A3B8",
                bg="#25293B",
                activebackground="#333852",
                activeforeground="#FFFFFF",
                relief="flat",
                padx=10,
                pady=4,
                cursor="hand2",
                command=lambda cid=cheat["id"]: self.toggle_cheat(cid)
            )
            toggle_btn.pack(side="right", padx=(6, 10), pady=6)
            if cheat["id"] == "unlock_debug":
                toggle_btn.config(
                    text="⚪ 启用底层支持 (点击注入)",
                    command=self.toggle_debug_console_disk_mod
                )
                sub_btn = tk.Button(
                    row,
                    text="呼出/折叠（已废弃）",
                    font=("Microsoft YaHei UI", 8, "bold"),
                    fg="#38BDF8",
                    bg="#1E2A4A",
                    activebackground="#2A3B66",
                    activeforeground="#FFFFFF",
                    relief="flat",
                    padx=8,
                    pady=4,
                    cursor="hand2",
                    command=self.action_toggle_debug_menu
                )
                sub_btn.pack(side="right", padx=(0, 4), pady=6)

            info_frame = tk.Frame(row, bg="#1B1C28")
            info_frame.pack(side="left", fill="both", expand=True, padx=4, pady=4)
            name_lbl = tk.Label(info_frame, text=cheat["name"], font=("Microsoft YaHei UI", 9, "bold"), fg="#FFFFFF", bg="#1B1C28")
            name_lbl.pack(anchor="w")
            desc_lbl = tk.Label(info_frame, text=cheat["desc"], font=("Microsoft YaHei UI", 8), fg="#CBD5E1", bg="#1B1C28")
            desc_lbl.pack(anchor="w")

            self.cheat_widgets[cheat["id"]] = {
                "button": toggle_btn,
                "row": row,
                "cheat": cheat,
                "name_lbl": name_lbl,
                "desc_lbl": desc_lbl
            }
            if 'action_currency' in cheat:
                self.paint_resource_button(cheat['id'])
            if cheat.get('deprecated'):
                toggle_btn.configure(state='disabled')
                # Fade the existing content instead of covering it with an opaque slab.
                row.configure(bg='#252733')
                info_frame.configure(bg='#252733')
                for label in (name_lbl, desc_lbl):
                    label.configure(fg='#818695', bg='#252733')
                toggle_btn.configure(text='该功能已废弃', disabledforeground='#9298A8', bg='#30333F')
                for child in row.winfo_children():
                    if isinstance(child, tk.Button):
                        child.configure(state='disabled', cursor='arrow')
        from general_sections import GeneralSections,fold_card
        sections=self._general_sections=GeneralSections(self,outer,canvas,scrollbar)
        for key,label,card in (('speed','速度',speed_card),('hud','HUD 设置',hud_card),
                ('supply','人口与补给',facilities_card)):
            if card is not None:fold_card(sections,key,label,card)
        short=('君主与坐骑','金币与国库','防御与建设','环境与战术','钱袋与互通','界面与鼠标')
        for index,(cat,header,members) in enumerate(category_groups):
            sections.add('cheats_'+str(index),short[index] if index<len(short) else cat,header,members)
        sections.finish()
        self.sync_specialist_row(self.current_theme)

    # =========================================================================
    # 👑 Tab 2: 战役模式专区 (Royal Emerald & Forest Gold Theme)
    # =========================================================================
    def build_campaign_tab(self, parent):
        outer = tk.Frame(parent, bg="#12131A")
        self.content_frames["campaign"] = outer

        canvas = tk.Canvas(outer, bg="#12131A", highlightthickness=0)
        scrollbar = ttk.Scrollbar(outer, orient="vertical", command=canvas.yview)
        scroll_frame = tk.Frame(canvas, bg="#12131A")

        win_id = canvas.create_window((0, 0), window=scroll_frame, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)

        self._bind_scroll_layout(canvas, scroll_frame, win_id)
        self._bind_mousewheel(canvas, scroll_frame)

        self.canvases["campaign"] = canvas
        self.scroll_frames["campaign"] = scroll_frame
        self.canvas_window_ids["campaign"] = win_id

        # 1. Campaign Mode Banner (Royal Emerald Theme)
        banner = tk.Frame(scroll_frame, bg="#0D2218", highlightbackground="#10B981", highlightthickness=1)
        banner.pack(fill="x", pady=(0, 6))
        tk.Label(
            banner,
            text="👑 【战役模式专区】猎犬与隐士保护；金币、子民免伤及神像共用已有功能",
            font=("Microsoft YaHei UI", 9, "bold"),
            fg="#34D399",
            bg="#0D2218",
            padx=12,
            pady=7
        ).pack(anchor="w")

        # 2. Campaign Quick Action Buttons
        act_card = tk.Frame(scroll_frame, bg="#181A26", highlightbackground="#10B981", highlightthickness=1)
        act_card.pack(fill="x", pady=(0, 6))
        act_box = tk.Frame(act_card, bg="#181A26")
        act_box.pack(fill="x", padx=14, pady=5)
        for col_i in range(3):
            act_box.grid_columnconfigure(col_i, weight=1, uniform="cact")

        tk.Button(act_box, text="🌟 战役保全一键推荐", font=("Microsoft YaHei UI", 9, "bold"), bg="#064E3B", fg="#6EE7B7", activebackground="#0A6B52", activeforeground="#FFFFFF", relief="flat", padx=4, pady=4, cursor="hand2", command=lambda: self.enable_recommended_tab("campaign")).grid(row=0, column=0, sticky="ew", padx=(0, 3))
        tk.Button(act_box, text="🔄 全部恢复关闭", font=("Microsoft YaHei UI", 9, "bold"), bg="#3B1C22", fg="#FF6B6B", activebackground="#4E252E", activeforeground="#FFFFFF", relief="flat", padx=4, pady=4, cursor="hand2", command=lambda: self.disable_tab("campaign")).grid(row=0, column=1, sticky="ew", padx=3)
        tk.Button(act_box, text="📜 战役保全科技指南...", font=("Microsoft YaHei UI", 9, "bold"), bg="#14343F", fg="#38BDF8", activebackground="#1E4D5E", activeforeground="#FFFFFF", relief="flat", padx=4, pady=4, cursor="hand2", command=self.show_campaign_guide_dialog).grid(row=0, column=2, sticky="ew", padx=(3, 0))

        # 3. Campaign Cheats List
        self.build_mode_shared_links(scroll_frame, 'campaign')
        current_cat = None
        for cheat in CHEATS:
            if cheat.get("tab") != "campaign":
                continue
            cat = cheat["category"]
            if cat != current_cat:
                current_cat = cat
                tk.Label(scroll_frame, text=f"  ◆ {cat}", font=("Microsoft YaHei UI", 10, "bold"), fg="#34D399" if "科技" in cat else "#FBBF24", bg="#12131A").pack(anchor="w", pady=(8, 2))

            row = tk.Frame(scroll_frame, bg="#1B1C28", highlightbackground="#2C2E42", highlightthickness=1)
            row.pack(fill="x", pady=2)

            pill_bg = cheat.get("pill_bg", "#064E3B")
            pill_fg = cheat.get("pill_fg", "#6EE7B7")
            pill_txt = cheat.get("pill_text", cheat["hotkey_name"])
            tk.Label(row, text=f"[{pill_txt}]", font=("Microsoft YaHei UI", 9, "bold"), fg=pill_fg, bg=pill_bg, padx=8, pady=4).pack(side="left", padx=(10, 6), pady=6)

            toggle_btn = tk.Button(
                row,
                text="⚪ 未开启",
                font=("Microsoft YaHei UI", 9, "bold"),
                fg="#94A3B8",
                bg="#25293B",
                activebackground="#333852",
                activeforeground="#FFFFFF",
                relief="flat",
                padx=10,
                pady=4,
                cursor="hand2",
                command=lambda cid=cheat["id"]: self.toggle_cheat(cid)
            )
            toggle_btn.pack(side="right", padx=(6, 10), pady=6)

            info_frame = tk.Frame(row, bg="#1B1C28")
            info_frame.pack(side="left", fill="both", expand=True, padx=4, pady=4)
            name_lbl = tk.Label(info_frame, text=cheat["name"], font=("Microsoft YaHei UI", 9, "bold"), fg="#FFFFFF", bg="#1B1C28")
            name_lbl.pack(anchor="w")
            desc_lbl = tk.Label(info_frame, text=cheat["desc"], font=("Microsoft YaHei UI", 8), fg="#CBD5E1", bg="#1B1C28")
            desc_lbl.pack(anchor="w")

            self.cheat_widgets[cheat["id"]] = {
                "button": toggle_btn,
                "row": row,
                "cheat": cheat,
                "name_lbl": name_lbl,
                "desc_lbl": desc_lbl
            }

    # =========================================================================
    # 🐺 Tab 3: 挑战岛极限专区 (Blood Moon Crimson & Amber Theme)
    # =========================================================================
    def build_challenge_tab(self, parent):
        outer = tk.Frame(parent, bg="#12131A")
        self.content_frames["challenge"] = outer

        canvas = tk.Canvas(outer, bg="#12131A", highlightthickness=0)
        scrollbar = ttk.Scrollbar(outer, orient="vertical", command=canvas.yview)
        scroll_frame = tk.Frame(canvas, bg="#12131A")

        win_id = canvas.create_window((0, 0), window=scroll_frame, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)

        self._bind_scroll_layout(canvas, scroll_frame, win_id)
        self._bind_mousewheel(canvas, scroll_frame)

        self.canvases["challenge"] = canvas
        self.scroll_frames["challenge"] = scroll_frame
        self.canvas_window_ids["challenge"] = win_id

        # 1. Challenge Mode Banner (Blood Moon Crimson Theme)
        banner = tk.Frame(scroll_frame, bg="#2D121B", highlightbackground="#F43F5E", highlightthickness=1)
        banner.pack(fill="x", pady=(0, 6))
        tk.Label(
            banner,
            text="🔥 【挑战岛辅助】伙伴防盗 · 坐骑技能冷却 · 骷髅岛沙漏；资源与免伤共用通用功能",
            font=("Microsoft YaHei UI", 9, "bold"),
            fg="#FB7185",
            bg="#2D121B",
            padx=12,
            pady=7
        ).pack(anchor="w")

        # 2. Challenge Quick Action Buttons
        act_card = tk.Frame(scroll_frame, bg="#181A26", highlightbackground="#F43F5E", highlightthickness=1)
        act_card.pack(fill="x", pady=(0, 6))
        act_box = tk.Frame(act_card, bg="#181A26")
        act_box.pack(fill="x", padx=14, pady=5)
        for col_i in range(3):
            act_box.grid_columnconfigure(col_i, weight=1, uniform="chact")

        tk.Button(act_box, text="⚔️ 挑战岛全套一键推荐", font=("Microsoft YaHei UI", 9, "bold"), bg="#881337", fg="#FECDD3", activebackground="#A31843", activeforeground="#FFFFFF", relief="flat", padx=4, pady=4, cursor="hand2", command=lambda: self.enable_recommended_tab("challenge")).grid(row=0, column=0, sticky="ew", padx=(0, 3))
        tk.Button(act_box, text="🔄 全部恢复关闭", font=("Microsoft YaHei UI", 9, "bold"), bg="#3B1C22", fg="#FF6B6B", activebackground="#4E252E", activeforeground="#FFFFFF", relief="flat", padx=4, pady=4, cursor="hand2", command=lambda: self.disable_tab("challenge")).grid(row=0, column=1, sticky="ew", padx=3)
        tk.Button(act_box, text="🏆 官方5大挑战岛指南...", font=("Microsoft YaHei UI", 9, "bold"), bg="#14343F", fg="#38BDF8", activebackground="#1E4D5E", activeforeground="#FFFFFF", relief="flat", padx=4, pady=4, cursor="hand2", command=self.show_challenge_guide_dialog).grid(row=0, column=2, sticky="ew", padx=(3, 0))

        # 3. Challenge Cheats List
        self.build_mode_shared_links(scroll_frame, 'challenge')
        current_cat = None
        for cheat in CHEATS:
            if cheat.get("tab") != "challenge":
                continue
            cat = cheat["category"]
            if cat != current_cat:
                current_cat = cat
                tk.Label(scroll_frame, text=f"  ◆ {cat}", font=("Microsoft YaHei UI", 10, "bold"), fg="#FB7185" if "伴生物" in cat else "#F59E0B", bg="#12131A").pack(anchor="w", pady=(8, 2))

            row = tk.Frame(scroll_frame, bg="#1B1C28", highlightbackground="#2C2E42", highlightthickness=1)
            row.pack(fill="x", pady=2)

            pill_bg = cheat.get("pill_bg", "#881337")
            pill_fg = cheat.get("pill_fg", "#FECDD3")
            pill_txt = cheat.get("pill_text", cheat["hotkey_name"])
            tk.Label(row, text=f"[{pill_txt}]", font=("Microsoft YaHei UI", 9, "bold"), fg=pill_fg, bg=pill_bg, padx=8, pady=4).pack(side="left", padx=(10, 6), pady=6)

            toggle_btn = tk.Button(
                row,
                text="⚪ 未开启",
                font=("Microsoft YaHei UI", 9, "bold"),
                fg="#94A3B8",
                bg="#25293B",
                activebackground="#333852",
                activeforeground="#FFFFFF",
                relief="flat",
                padx=10,
                pady=4,
                cursor="hand2",
                command=lambda cid=cheat["id"]: self.toggle_cheat(cid)
            )
            toggle_btn.pack(side="right", padx=(6, 10), pady=6)

            info_frame = tk.Frame(row, bg="#1B1C28")
            info_frame.pack(side="left", fill="both", expand=True, padx=4, pady=4)
            name_lbl = tk.Label(info_frame, text=cheat["name"], font=("Microsoft YaHei UI", 9, "bold"), fg="#FFFFFF", bg="#1B1C28")
            name_lbl.pack(anchor="w")
            desc_lbl = tk.Label(info_frame, text=cheat["desc"], font=("Microsoft YaHei UI", 8), fg="#CBD5E1", bg="#1B1C28")
            desc_lbl.pack(anchor="w")

            self.cheat_widgets[cheat["id"]] = {
                "button": toggle_btn,
                "row": row,
                "cheat": cheat,
                "name_lbl": name_lbl,
                "desc_lbl": desc_lbl
            }

    # =========================================================================
    # 🛠️ Tab 4: 开发者工坊 (全功能原生控制台移植库)
    # =========================================================================
    def build_mode_shared_links(self, parent, mode):
        frame = tk.Frame(parent,bg='#181A26',highlightbackground='#374151',highlightthickness=1)
        frame.pack(fill='x',pady=(0,8))
        text = ('跨岛金币补给、骑士免伤 → 通用页；神像解锁与祝福 → 开发者工坊。'
                if mode == 'campaign' else
                '资源扶持与子民免伤 → 通用页；迷雾开关 → 开发者工坊。小地图随实际岛屿更新。')
        tk.Label(frame,text=text,bg='#181A26',fg='#CBD5E1',font=('Microsoft YaHei UI',9),
                 anchor='w',justify='left').pack(fill='x',padx=12,pady=8)
        for label,tab in [('打开通用与基础辅助','general'),('打开开发者工坊','devtools')]:
            tk.Button(frame,text=label,command=lambda t=tab:self.switch_tab(t),bg='#243448',fg='#93C5FD',
                      relief='flat',font=('Microsoft YaHei UI',9),padx=12,pady=5).pack(side='left',padx=10,pady=(0,8))

    def build_devtools_tab(self, parent):
        outer = tk.Frame(parent, bg="#12131A")
        self.content_frames["devtools"] = outer

        nav_host=tk.Frame(outer,bg='#12131A',bd=0,highlightthickness=0)
        nav_host.pack(side='top',fill='x')
        self._devtool_view='all';self._devtool_focus='all'

        canvas = tk.Canvas(outer, bg="#12131A", highlightthickness=0)
        scrollbar = self.workshop_scrollbar(outer,canvas.yview)
        scroll_frame = tk.Frame(canvas, bg="#12131A")

        win_id = canvas.create_window((0, 0), window=scroll_frame, anchor="nw")
        canvas.configure(yscrollcommand=lambda first,last:self.devtool_scrolled(scrollbar,first,last))
        scrollbar.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)

        self._bind_scroll_layout(canvas, scroll_frame, win_id)
        self._bind_mousewheel(canvas, scroll_frame)

        self.canvases["devtools"] = canvas
        self.scroll_frames["devtools"] = scroll_frame
        self.canvas_window_ids["devtools"] = win_id

        # 1. DevTools Banner
        banner = tk.Frame(scroll_frame, bg="#271A0C", highlightbackground="#F59E0B", highlightthickness=1)
        banner.pack(fill="x", pady=(0, 6))

        b_top = tk.Frame(banner, bg="#271A0C")
        b_top.pack(fill="x", padx=12, pady=(6, 1))

        tk.Label(
            b_top,
            text="🛠️ 【开发者工坊】官方控制台全功能原生集成库",
            font=("Microsoft YaHei UI", 10, "bold"),
            fg="#FBBF24",
            bg="#271A0C"
        ).pack(side="left")

        tk.Label(
            b_top,
            text="原版开发者工具",
            font=("Microsoft YaHei UI", 8, "bold"),
            fg="#FCA5A5",
            bg="#451A1A",
            padx=6,
            pady=1
        ).pack(side="right")

        tk.Label(
            banner,
            text="调用游戏原有功能 · 按当前战役与场景执行 · 执行结果显示在下方",
            font=("Microsoft YaHei UI", 8),
            fg="#FDE68A",
            bg="#271A0C",
            padx=12
        ).pack(anchor="w", pady=(0, 2))

        tk.Label(
            banner,
            text="神器、英雄和奥林匹斯任务功能在对应战役内使用。",
            font=("Microsoft YaHei UI", 7, "bold"),
            fg="#FECDD3",
            bg="#271A0C",
            padx=12
        ).pack(anchor="w", pady=(0, 6))

        self.workshop_status_var = tk.StringVar(value="请选择功能。伐木、摧毁与解锁会改变当前战役，请按需要使用。")
        self.workshop_status_label = tk.Label(scroll_frame, textvariable=self.workshop_status_var,
            font=("Microsoft YaHei UI", 8), fg="#CBD5E1", bg="#12131A",
            wraplength=650, justify="left", anchor="w")
        self.workshop_status_label.pack(fill="x", padx=12, pady=(0, 8))

        self.build_workshop_selfcheck(banner)

        # 2. Sub-category Capsule Navigation Bar
        capsule_bar = tk.Frame(nav_host, bg="#181A26", bd=0, highlightthickness=0)
        capsule_bar.pack(fill="x", pady=(0, 8))

        c_inner = tk.Frame(capsule_bar, bg="#181A26")
        c_inner.pack(fill="x", padx=10, pady=5)

        self.devtool_sub_buttons = {}
        self.devtool_sections = {}

        sub_defs = [
            ("all", "📑 全部平铺展示", "#E2E8F0", "#334155"),
            ("timecam", "⏱️ 变速与机位运镜", "#38BDF8", "#0284C7"),
            ("visuals", "👁️ 透视照明与规则闸", "#F59E0B", "#B45309"),
            ("arena", "斗蛐蛐", "#FCD58A", "#854D0E"),
            ("buildings", "建筑编辑", "#FCD58A", "#854D0E"),
            ("teleport", "📍 真实地标瞬移", "#38BDF8", "#0369A1"),
            ("unlocks", "👑 时代与全神像解锁", "#FBBF24", "#B45309"),
            ("director", "🎬 昼夜与环境导演", "#34D399", "#047857"),
            ("decay", "🛡️ 衰败与防线管控", "#C084FC", "#7E22CE"),
            ("olympus", "⚡ 奥林匹斯与特殊", "#FB7185", "#BE123C")
        ]

        for s_idx, (sid, stitle, fg_col, bg_col) in enumerate(sub_defs):
            btn = tk.Button(
                c_inner,
                text=stitle,
                font=("Microsoft YaHei UI", 8, "bold"),
                bg=bg_col if sid == "all" else "#1E2235",
                fg="#FFFFFF" if sid == "all" else fg_col,
                activebackground=bg_col,
                activeforeground="#FFFFFF",
                relief="flat",
                bd=0,
                highlightthickness=0,
                padx=8,
                pady=3,
                cursor="hand2",
                command=lambda target_sid=sid: self.switch_devtool_category(target_sid)
            )
            btn.grid(row=s_idx//4,column=s_idx%4,sticky='ew',padx=2,pady=2)
            self.devtool_sub_buttons[sid] = {"btn": btn, "fg": fg_col, "bg": bg_col}
        self._devtool_nav_inner=c_inner
        for column in range(4):c_inner.grid_columnconfigure(column,weight=1,uniform='devnav')
        c_inner.bind('<Configure>',lambda event:self.layout_devtool_tabs(event.width))
        self.workshop_controls_var=tk.StringVar(value='流速 待检测   ·   时代 待检测')
        tk.Label(capsule_bar,textvariable=self.workshop_controls_var,bg='#181A26',fg='#F5DCA7',
            font=('Microsoft YaHei UI',9,'bold'),anchor='w').pack(fill='x',padx=14,pady=(0,5))

        # Container for devtool sections
        self.devtool_content_box = tk.Frame(scroll_frame, bg="#12131A")
        self.devtool_content_box.pack(fill="both", expand=True)

        self.build_section_timecam(self.devtool_content_box)
        self.build_section_visuals_rules(self.devtool_content_box)
        self.build_arena_section(self.devtool_content_box)
        self.build_building_editor(self.devtool_content_box)
        self.build_section_teleport(self.devtool_content_box)
        self.build_section_unlocks(self.devtool_content_box)
        self.build_section_director(self.devtool_content_box)
        self.build_section_decay(self.devtool_content_box)
        self.build_section_olympus(self.devtool_content_box)
        for section, card in self.devtool_sections.items():
            self.build_native_play_section(section, card)
        self.init_workshop_controls(outer, TELEPORT_TARGETS)

    def build_workshop_selfcheck(self, parent):
        from pathlib import Path
        self.build_author_selfcheck(parent, Path(_LOG_DIR).parent / 'developer-selfcheck')

    def switch_devtool_category(self, target_sid):
        self._devtool_view=target_sid;self._devtool_focus=None
        self.paint_devtool_tabs(target_sid)

        for sid, frame in self.devtool_sections.items():
            if target_sid == "all" or target_sid == sid:
                frame.pack(fill="x", pady=(0, 8))
            else:
                frame.pack_forget()

        self.root.update_idletasks()
        cv = self.canvases.get("devtools")
        if cv and cv.winfo_exists():
            cv.configure(scrollregion=cv.bbox("all"))
            cv.yview_moveto(0.)

    def action_execute_devtool_cmd(self, cmd_name, cmd_code):
        return self.workshop_action(cmd_name, cmd_code)

    def _action_execute_devtool_cmd_legacy(self, cmd_name, cmd_code):
        self.log(f"⚡ [开发者工坊] 执行指令：【{cmd_name}】")
        try:
            ok, msg = self.hooker.execute_devtool_cmd(cmd_code)
            if cmd_code == 'SYS_SHOW_FPS' and ok:
                self._workshop_fps_active = not getattr(self, '_workshop_fps_active', False)
                if self._workshop_fps_active:
                    self.update_workshop_fps()
                    msg = '游戏实时帧率显示已开启'
                else:
                    if getattr(self, '_workshop_fps_after', None):
                        self.root.after_cancel(self._workshop_fps_after)
                        self._workshop_fps_after = None
                    self.workshop_fps_var.set('游戏帧率显示已关闭')
                    msg = '游戏实时帧率显示已关闭'
            if hasattr(self, 'workshop_status_var'):
                self.workshop_status_var.set(msg)
                self.workshop_status_label.configure(fg="#86EFAC" if ok else "#FBBF24")
            if (cmd_code in TELEPORT_TARGETS or cmd_code == "TELEPORT_RESET") and hasattr(self, 'teleport_status_var'):
                self.teleport_status_var.set(msg)
                self.teleport_status_label.configure(fg="#86EFAC" if ok else "#FBBF24")
            if ok:
                self.log(f"🟢 [开发者工坊] {msg}")
            else:
                self.log(f"⚠️ [开发者工坊] {msg}")
        except Exception as e:
            self.log(f"❌ [开发者工坊] 指令执行异常: {e}")
            debug_logger.error(f"[DEVTOOL_ERR] {cmd_name}: {e}")

    def update_workshop_fps(self):
        self._workshop_fps_after = None
        if not getattr(self, '_workshop_fps_active', False) or getattr(self, '_fps_read_pending', False):
            return
        self._fps_read_pending = True
        pid = self.hooker.pid
        def read():
            with self.hooker._workshop_lock:
                if not self.hooker.is_attached() or not self.hooker.is_gameplay_ready():
                    raise WorkshopUnavailable('等待战役地图运行')
                return self.hooker._get_workshop_runtime().update_fps_text()
        def finish(value):
            self._fps_read_pending = False
            if not getattr(self, '_workshop_fps_active', False) or pid != self.hooker.pid:
                return
            self.workshop_fps_var.set('游戏帧率：等待地图更新' if isinstance(value, Exception) else f'游戏实时帧率：{value:.1f} FPS')
            self._workshop_fps_after = self.root.after(1000, self.update_workshop_fps)
        future = self._workshop_executor.submit(read)
        self._workshop_jobs.append((future, finish))

    # --- Section: Time & Camera Controls ---
    def build_section_timecam(self, parent):
        card = tk.Frame(parent, bg="#131B2A", highlightbackground="#0284C7", highlightthickness=1)
        card.pack(fill="x", pady=(0, 8))
        self.devtool_sections["timecam"] = card

        head = tk.Frame(card, bg="#131B2A")
        head.pack(fill="x", padx=12, pady=(6, 4))
        tk.Label(head, text="⏱️ 【游戏变速与机位运镜】暂停定格 · 快进加速 · 慢放微调 · 镜头平移 · 视角漫游 · 广角拉远", font=("Microsoft YaHei UI", 9, "bold"), fg="#38BDF8", bg="#131B2A").pack(side="left")

        body = tk.Frame(card, bg="#131B2A")
        body.pack(fill="x", padx=10, pady=(0, 6))

        # 1. Time Controls
        tk.Label(body, text="◆ ⏱️ 全局时间与游戏流速播控", font=("Microsoft YaHei UI", 8, "bold"), fg="#38BDF8", bg="#131B2A").pack(anchor="w", pady=(2, 2))
        t_grid = tk.Frame(body, bg="#131B2A")
        t_grid.pack(fill="x", pady=(0, 4))
        for col_i in range(5): t_grid.columnconfigure(col_i, weight=1, uniform="tcol")

        time_actions = [
            ("⏸️ 暂停 / 继续播放", "TIME_TOGGLE_PAUSE", "#0369A1", "切换游戏全局运行与冻结状态"),
            ("⏩ 向前快进 (加速)", "TIME_INCREMENT", "#0284C7", "向前增加1级时间流速倍率"),
            ("⏪ 向后放慢 (慢放)", "TIME_DECREMENT", "#075985", "向后降低1级时间流速倍率"),
            ("🔄 恢复 1.0x 正常流速", "TIME_RESET_NORMAL", "#1E3A8A", "恢复正常游戏时间流速"),
            ("🛑 时间倍率完全静止 (0x)", "DIR_TIMESCALE_ZERO", "#374151", "挂起时间调度与逻辑模拟")
        ]
        for idx, (tname, tcode, tbg, tdesc) in enumerate(time_actions):
            btn = self._desktop_workshop_button(
                t_grid, text=tname, font=("Microsoft YaHei UI", 8, "bold"), bg=tbg, fg="#F1F5F9",
                activebackground="#38BDF8", activeforeground="#FFFFFF", relief="flat", padx=3, pady=3, cursor="hand2",
                command=lambda n=tname, cd=tcode: self.action_execute_devtool_cmd(n, cd)
            )
            btn.grid(row=0, column=idx, padx=2, pady=1, sticky="ew")
            self.register_workshop_switch(btn, tcode)

        # 2. Camera Controls
        tk.Label(body, text="◆ 🎥 机位平移与视角漫游", font=("Microsoft YaHei UI", 8, "bold"), fg="#38BDF8", bg="#131B2A").pack(anchor="w", pady=(4, 2))
        c_grid = tk.Frame(body, bg="#131B2A")
        c_grid.pack(fill="x", pady=(0, 2))
        for col_i in range(5): c_grid.columnconfigure(col_i, weight=1, uniform="ccol")

        cam_actions = [
            ("◀️ 镜头平移快退", "CAM_MOVE_FAST_LEFT", "#1E293B", "沿横轴高速向左平移镜头"),
            ("◁ 镜头平移慢退", "CAM_MOVE_SLOW_LEFT", "#1E293B", "微调向左平移镜头"),
            ("▷ 镜头平移慢进", "CAM_MOVE_SLOW_RIGHT", "#1E293B", "微调向右平移镜头"),
            ("▶️ 镜头平移快进", "CAM_MOVE_FAST_RIGHT", "#1E293B", "沿横轴高速向右平移镜头"),
            ("🎛️ 提高运镜速度", "CAM_CHANGE_SPEED", "#334155", "提高自由镜头连续平移速度，锁定君主可停止"),
            ("🔭 自由解锁视角漫游", "CAM_UNLOCK_FREE", "#0F766E", "解除摄像机与君主的刚性绑定"),
            ("🔒 视角吸附回君主", "CAM_LOCK_PLAYER", "#0D9488", "重新将镜头焦点锁定在君主"),
            ("🎯 瞬移君主至当前镜头", "CAM_WARP_PLAYER_HERE", "#047857", "将君主传送到自由镜头中心"),
            ("🔍 广角上帝视角 (拉远)", "CAM_ZOOM_WIDE", "#155E75", "突破视距限制获得超广角视野"),
            ("👥 合并双人分屏镜头", "CAM_MERGE_CAMS", "#1E3A5F", "动态合并左右分屏画面")
        ]
        for idx, (cname, ccode, cbg, cdesc) in enumerate(cam_actions):
            r, c = divmod(idx, 5)
            btn = self._desktop_workshop_button(
                c_grid, text=cname, font=("Microsoft YaHei UI", 8), bg=cbg, fg="#F1F5F9",
                activebackground="#0284C7", activeforeground="#FFFFFF", relief="flat", padx=3, pady=3, cursor="hand2",
                command=lambda n=cname, cd=ccode: self.action_execute_devtool_cmd(n, cd)
            )
            btn.grid(row=r, column=c, padx=2, pady=2, sticky="ew")
            self.register_workshop_switch(btn, ccode)

    # --- Section: Visuals & Rules ---
    def build_section_visuals_rules(self, parent):
        card = tk.Frame(parent, bg="#1C1814", highlightbackground="#D97706", highlightthickness=1)
        card.pack(fill="x", pady=(0, 8))
        self.devtool_sections["visuals"] = card

        head = tk.Frame(card, bg="#1C1814")
        head.pack(fill="x", padx=12, pady=(6, 4))
        tk.Label(head, text="👁️ 【照明透视与规则总闸】森林照明 · 驱散浓雾 · 投币高亮 · 停止刷怪 · 自动撒币 · 随机外观", font=("Microsoft YaHei UI", 9, "bold"), fg="#FBBF24", bg="#1C1814").pack(side="left")

        body = tk.Frame(card, bg="#1C1814")
        body.pack(fill="x", padx=10, pady=(0, 6))

        # 1. Visuals & Environment
        tk.Label(body, text="◆ 🌲 环境照明与视口渲染", font=("Microsoft YaHei UI", 8, "bold"), fg="#F59E0B", bg="#1C1814").pack(anchor="w", pady=(2, 2))
        v_grid = tk.Frame(body, bg="#1C1814")
        v_grid.pack(fill="x", pady=(0, 4))
        for col_i in range(3): v_grid.columnconfigure(col_i, weight=1, uniform="vcol")

        vis_actions = [
            ("🌲 切换森林照明", "VIS_BRIGHT_FOREST", "#422817", "切换森林照明"),
            ("🌫️ 隐藏/显示环境迷雾", "VIS_DISABLE_FOG", "#3B2516", "切换环境迷雾"),
            ("💰 显示/隐藏投币目标高亮", "VIS_HIGHLIGHTS", "#B45309", "切换投币目标高亮"),
            ("👛 显示/隐藏左上角钱袋", "VIS_COINBAG_TOGGLE", "#78350F", "切换钱包状态图标渲染"),
            ("📅 隐藏/显示屏幕天数横幅", "VIS_DAY_COUNTER_TOGGLE", "#5A2810", "隐藏顶部第X天横幅"),
            ("📊 开启/关闭实时游戏帧率", "SYS_SHOW_FPS", "#1E293B", "在修改器中实时显示游戏帧率")
        ]
        for idx, (vname, vcode, vbg, vdesc) in enumerate(vis_actions):
            r, c = divmod(idx, 3)
            btn = self._desktop_workshop_button(
                v_grid, text=vname, font=("Microsoft YaHei UI", 8, "bold"), bg=vbg, fg="#FEF3C7",
                activebackground="#D97706", activeforeground="#FFFFFF", relief="flat", padx=3, pady=3, cursor="hand2",
                command=lambda n=vname, cd=vcode: self.action_execute_devtool_cmd(n, cd)
            )
            btn.grid(row=r, column=c, padx=2, pady=2, sticky="ew")
            self.register_workshop_switch(btn, vcode)

        # 2. Rule & Spawning Mechanics
        self.workshop_fps_var = tk.StringVar(value="游戏帧率显示已关闭")
        tk.Label(body, textvariable=self.workshop_fps_var, font=("Microsoft YaHei UI", 8),
                 fg="#FDE68A", bg="#1C1814").pack(anchor="w", pady=(2, 2))
        tk.Label(body, text="◆ ⚙️ 核心机制与神力总闸", font=("Microsoft YaHei UI", 8, "bold"), fg="#F59E0B", bg="#1C1814").pack(anchor="w", pady=(4, 2))
        r_grid = tk.Frame(body, bg="#1C1814")
        r_grid.pack(fill="x", pady=(0, 2))
        for col_i in range(4): r_grid.columnconfigure(col_i, weight=1, uniform="rcol")

        rule_actions = [
            ("🚫 彻底关闭/开启魔物刷新", "RULE_SPAWNING_TOGGLE", "#991B1B", "贪婪生物刷新总闸"),
            ("🪙 自动持续撒币模式", "RULE_AUTO_DROP_COINS", "#92400E", "君主移动时自动投掷金币"),
            ("🏛️ 启用/禁用金币税收机制", "RULE_TAXES_TOGGLE", "#78350F", "控制城镇利息与税官产金"),
            ("👑 随机君主外观与坐骑", "RULE_RANDOM_LOOK", "#4C1D95", "随机换装发型披风与坐骑"),
            ("🎭 轮换可用已解锁君主", "RULE_NEXT_RULER", "#581C87", "轮流切换已解锁角色"),
            ("⚡ 切换君主可用神器", "RULE_ITEM_OF_POWER", "#3730A3", "切换当前战役中的可用神器"),
        ]
        for idx, (rname, rcode, rbg, rdesc) in enumerate(rule_actions):
            r, c = divmod(idx, 4)
            btn = self._desktop_workshop_button(
                r_grid, text=rname, font=("Microsoft YaHei UI", 8), bg=rbg, fg="#FFFBEB",
                activebackground="#F59E0B", activeforeground="#FFFFFF", relief="flat", padx=3, pady=3, cursor="hand2",
                command=lambda n=rname, cd=rcode: self.action_execute_devtool_cmd(n, cd)
            )
            btn.grid(row=r, column=c, padx=2, pady=2, sticky="ew")
            self.register_workshop_switch(btn, rcode)

    # --- Section 1: Teleport ---
    def build_section_teleport(self, parent):
        card = tk.Frame(parent, bg="#161A29", highlightbackground="#0284C7", highlightthickness=1)
        card.pack(fill="x", pady=(0, 8))
        self.devtool_sections["teleport"] = card

        head = tk.Frame(card, bg="#161A29")
        head.pack(fill="x", padx=12, pady=(6, 4))
        tk.Label(head, text="📍 【全图定点瞬移】按当前岛屿真实地标定位", font=("Microsoft YaHei UI", 9, "bold"), fg="#38BDF8", bg="#161A29").pack(side="left")

        recovery = tk.Frame(card, bg="#161A29")
        recovery.pack(fill="x", padx=12, pady=(2, 6))
        self._desktop_workshop_button(
            recovery, text="↩ 重置到营火（脱困）", font=("Microsoft YaHei UI", 9, "bold"),
            bg="#B45309", fg="#FFFFFF", activebackground="#D97706", activeforeground="#FFFFFF",
            relief="flat", padx=12, pady=5, cursor="hand2",
            command=lambda: self.action_execute_devtool_cmd("重置到营火（脱困）", "TELEPORT_RESET")
        ).pack(side="left")
        tk.Label(recovery, text="掉出画面或卡住时使用：恢复人物与坐骑高度，并让镜头重新跟随。",
                 font=("Microsoft YaHei UI", 8), fg="#CBD5E1", bg="#161A29",
                 wraplength=430, justify="left").pack(side="left", padx=(10, 0))

        self.teleport_status_var = tk.StringVar(value="只传送到当前地图实际存在的目标；部分同类地标可再次点击切换。")
        self.teleport_status_label = tk.Label(
            card, textvariable=self.teleport_status_var, font=("Microsoft YaHei UI", 8),
            fg="#CBD5E1", bg="#161A29", wraplength=620, justify="left", anchor="w")
        self.teleport_status_label.pack(fill="x", padx=12, pady=(0, 6))

        teleport_groups = [
            ("🏰 基地与民生营地", "#0369A1", [
                ("主基地营火", "CAMPFIRE"),
                ("流民乞丐营地", "BEGGAR CAMP"),
                ("贤者隐士木屋", "HERMIT CABIN"),
                ("忠犬受困点", "DOG SPAWN"),
                ("货运船骸零件", "PLAYER CARGO")
            ]),
            ("🛡️ 边境哨卡与海防", "#0F766E", [
                ("西侧前沿哨卡", "LEFT BORDER"),
                ("东侧前沿哨卡", "RIGHT BORDER"),
                ("最左侧传送门", "LEFTMOST PORTAL"),
                ("最右侧传送门", "RIGHTMOST PORTAL"),
                ("西侧尽头海滩", "LEFT BEACH"),
                ("东侧尽头海滩", "RIGHT BEACH")
            ]),
            ("⚒️ 科技矿产与工坊", "#854D0E", [
                ("石器采石神殿", "QUARRY"),
                ("铁器冶炼神殿", "IRON MINE"),
                ("西侧长矛工坊", "PIKE SHOP LEFT"),
                ("东侧长矛工坊", "PIKE SHOP RIGHT"),
                ("东侧盾牌工坊", "SHIELD SHOP RIGHT"),
                ("西侧投石车厂", "WORKSHOP LEFT"),
                ("东侧投石车厂", "WORKSHOP RIGHT"),
                ("皇家铁匠锻造铺", "FORGE")
            ]),
            ("⚡ 神迹圣坛与遗迹", "#6D28D9", [
                ("当面神像祭坛", "STATUE"),
                ("时间沙漏神像", "TIME STATUE"),
                ("君主圣坛祭拜", "RULER SHRINE"),
                ("野生坐骑刷新点", "STEED SPAWN"),
                ("海港皇家灯塔", "LIGHTHOUSE"),
                ("君主解谜机关", "RULER PUZZLE"),
                ("巨型野猪林营", "BOAR CAMP"),
                ("传送门入口（可切换）", "PORTALS"),
                ("DLC主线神庙 [DLC]", "QUEST")
            ])
        ]

        body = tk.Frame(card, bg="#161A29")
        body.pack(fill="x", padx=10, pady=(0, 6))

        for g_title, g_color, items in teleport_groups:
            g_lbl = tk.Label(body, text=f"◆ {g_title}", font=("Microsoft YaHei UI", 8, "bold"), fg=g_color, bg="#161A29")
            g_lbl.pack(anchor="w", pady=(4, 2))

            g_grid = tk.Frame(body, bg="#161A29")
            g_grid.pack(fill="x", pady=(0, 3))

            for col_i in range(5):
                g_grid.columnconfigure(col_i, weight=1, uniform="tpcol")

            for idx, (name_zh, code) in enumerate(items):
                r, c = divmod(idx, 5)
                btn = self._desktop_workshop_button(
                    g_grid,
                    text=f"🚀 {name_zh}",
                    font=("Microsoft YaHei UI", 8),
                    bg="#1E293B",
                    fg="#E2E8F0",
                    activebackground="#0284C7",
                    activeforeground="#FFFFFF",
                    relief="flat",
                    padx=4,
                    pady=3,
                    cursor="hand2",
                    command=lambda n=name_zh, cd=code: self.action_execute_devtool_cmd(f"传送至 {n}", cd)
                )
                btn.grid(row=r, column=c, padx=2, pady=2, sticky="ew")

    # --- Section 2: Unlocks ---
    def build_section_unlocks(self, parent):
        card = tk.Frame(parent, bg="#1D1A16", highlightbackground="#F59E0B", highlightthickness=1)
        card.pack(fill="x", pady=(0, 8))
        self.devtool_sections["unlocks"] = card

        head = tk.Frame(card, bg="#1D1A16")
        head.pack(fill="x", padx=12, pady=(6, 4))
        tk.Label(head, text="👑 【时代与全神像解锁】文明跨越 · 五大神像常驻祝福 · 北欧神器 · 血污英雄", font=("Microsoft YaHei UI", 9, "bold"), fg="#FBBF24", bg="#1D1A16").pack(side="left")

        body = tk.Frame(card, bg="#1D1A16")
        body.pack(fill="x", padx=10, pady=(0, 6))

        # 1. Tech Ages
        tk.Label(body, text="◆ 🏛️ 时代文明一键跨越", font=("Microsoft YaHei UI", 8, "bold"), fg="#F59E0B", bg="#1D1A16").pack(anchor="w", pady=(4, 2))
        t_grid = tk.Frame(body, bg="#1D1A16")
        t_grid.pack(fill="x", pady=(0, 4))
        for col_i in range(3): t_grid.columnconfigure(col_i, weight=1, uniform="techcol")
        tech_items = [
            ("木器原始时代 (初级木桩)", "TECH_NONE", "#422817"),
            ("石器文明时代 (石墙/石塔)", "TECH_STONE", "#1E3A5F"),
            ("铁器工业时代 (全岛铁甲城堡)", "TECH_IRON", "#163B2B")
        ]
        for idx, (tname, tcode, tbg) in enumerate(tech_items):
            button=self._desktop_workshop_button(
                t_grid, text=f"⚡ {tname}", font=("Microsoft YaHei UI", 8, "bold"), bg=tbg, fg="#F1F5F9",
                activebackground="#D97706", activeforeground="#FFFFFF", relief="flat", padx=4, pady=4, cursor="hand2",
                command=lambda n=tname, cd=tcode: self.action_execute_devtool_cmd(f"切换至 {n}", cd)
            )
            button.grid(row=0, column=idx, padx=2, pady=1, sticky="ew")
            self.register_workshop_switch(button,tcode)

        # 2. Statues
        s_head = tk.Frame(body, bg="#1D1A16")
        s_head.pack(fill="x", pady=(4, 2))
        tk.Label(s_head, text="◆ 🗿 全神像祝福加成", font=("Microsoft YaHei UI", 8, "bold"), fg="#F59E0B", bg="#1D1A16").pack(side="left")
        self._desktop_workshop_button(
            s_head, text="🌟 【一键点亮全部神像】", font=("Microsoft YaHei UI", 8, "bold"), bg="#B45309", fg="#FEF3C7",
            activebackground="#D97706", activeforeground="#FFFFFF", relief="flat", padx=6, pady=1, cursor="hand2",
            command=lambda: self.action_execute_devtool_cmd("一键解锁全部神像祝福", "UNLOCK_ALL_STATUES")
        ).pack(side="right")

        s_grid = tk.Frame(body, bg="#1D1A16")
        s_grid.pack(fill="x", pady=(0, 4))
        for col_i in range(5): s_grid.columnconfigure(col_i, weight=1, uniform="stcol")
        statues = [
            ("弓手神像 (射程/命中)", "STATUE_ARCHER"),
            ("工匠神像 (城墙硬度)", "STATUE_WORKER"),
            ("骑士神像 (突刺冲锋)", "STATUE_KNIGHT"),
            ("农夫神像 (夜不归/丰收)", "STATUE_FARMER"),
            ("长矛神像 (贯穿穿刺)", "STATUE_PIKE")
        ]
        for idx, (sname, scode) in enumerate(statues):
            self._desktop_workshop_button(
                s_grid, text=sname, font=("Microsoft YaHei UI", 8), bg="#26221D", fg="#E2E8F0",
                activebackground="#B45309", activeforeground="#FFFFFF", relief="flat", padx=3, pady=3, cursor="hand2",
                command=lambda n=sname, cd=scode: self.action_execute_devtool_cmd(f"激活 {n}", cd)
            ).grid(row=0, column=idx, padx=2, pady=1, sticky="ew")

        # 3. Norse Items & Deadlands Rulers & Islands
        r_head = tk.Frame(body, bg="#1D1A16")
        r_head.pack(fill="x", pady=(4, 2))
        tk.Label(r_head, text="◆ ⚡ 北欧神器 · 血污英雄 · 全海岛版图", font=("Microsoft YaHei UI", 8, "bold"), fg="#F59E0B", bg="#1D1A16").pack(side="left")
        self._desktop_workshop_button(
            r_head, text="🗺️ 【一键解锁 1~5 全海岛】", font=("Microsoft YaHei UI", 8, "bold"), bg="#155E75", fg="#CFFAFE",
            activebackground="#0891B2", activeforeground="#FFFFFF", relief="flat", padx=6, pady=1, cursor="hand2",
            command=lambda: self.action_execute_devtool_cmd("一键解锁全部海岛版图", "UNLOCK_ALL_LANDS")
        ).pack(side="right")

        tk.Label(
            body,
            text="北欧神器解锁后，到游戏里的神器切换点装备。四位英雄在死亡之地切换。",
            font=("Microsoft YaHei UI", 7),
            fg="#FCA5A5",
            bg="#1D1A16",
            justify="left",
            wraplength=660
        ).pack(anchor="w", pady=(1, 3))

        n_grid = tk.Frame(body, bg="#1D1A16")
        n_grid.pack(fill="x", pady=(0, 3))
        for col_i in range(4): n_grid.columnconfigure(col_i, weight=1, uniform="ncol")
        misc_unlocks = [
            ("⚡ 解锁雷神之锤", "ITEM_THOR", "#1E3A5F"),
            ("💀 解锁海拉权能", "ITEM_HEL", "#3B1B42"),
            ("📯 解锁海姆达尔号角", "ITEM_HEIMDAL", "#163B2B"),
            ("🪄 解锁洛基法杖", "ITEM_LOKI", "#3D2B14"),
            ("🗡️ 米莉亚姆 (鞭击冰冻)", "RULER_MIRIAM", "#2E1B38"),
            ("⚔️ 东洋斩月 (居合刀斩)", "RULER_ZANGETSU", "#3E171E"),
            ("🦇 吉贝尔 (化身蝙蝠飞越)", "RULER_GEBEL", "#1D2338"),
            ("🧪 阿尔弗雷德 (分身幻影)", "RULER_ALFRED", "#2C2C1D")
        ]
        for idx, (uname, ucode, ubg) in enumerate(misc_unlocks):
            r, c = divmod(idx, 4)
            self._desktop_workshop_button(
                n_grid, text=uname, font=("Microsoft YaHei UI", 8), bg=ubg, fg="#F1F5F9",
                activebackground="#D97706", activeforeground="#FFFFFF", relief="flat", padx=3, pady=3, cursor="hand2",
                command=lambda n=uname, cd=ucode: self.action_execute_devtool_cmd(n, cd)
            ).grid(row=r, column=c, padx=2, pady=2, sticky="ew")

    # --- Section 3: Director & World ---
    def build_section_director(self, parent):
        card = tk.Frame(parent, bg="#122019", highlightbackground="#10B981", highlightthickness=1)
        card.pack(fill="x", pady=(0, 8))
        self.devtool_sections["director"] = card

        head = tk.Frame(card, bg="#122019")
        head.pack(fill="x", padx=12, pady=(6, 4))
        tk.Label(head, text="🎬 【昼夜与环境导演】时间推进 · 全岛伐木 · 冬季融雪 · 红月天象 · 魔物秒杀", font=("Microsoft YaHei UI", 9, "bold"), fg="#34D399", bg="#122019").pack(side="left")

        body = tk.Frame(card, bg="#122019")
        body.pack(fill="x", padx=10, pady=(0, 6))

        for col_i in range(4): body.columnconfigure(col_i, weight=1, uniform="dircol")

        director_actions = [
            ("🌋 直接轰塌最近悬崖魔窟", "DIR_DESTROY_CAVE_NOW", "#C2410C", "无需炸弹直接炸毁魔窟"),
            ("🛡️ 仅消灭全图非魔窟常规门", "DIR_DESTROY_NON_CAVE_PORTALS", "#9A3412", "保留魔窟仅清普通传送门"),
            ("⏸️ 昼夜流转 暂停/恢复", "DIR_DAY_NIGHT_TOGGLE", "#064E3B", "锁定永昼或永夜时间轮转"),
            ("⏩ 快进跳过 1 小时", "DIR_SKIP_HOUR", "#047857", "向前推进 1 游戏小时"),
            ("🛑 导演时间静止 (0x)", "DIR_TIMESCALE_ZERO", "#374151", "挂起波次生成调度系统"),
            ("🪓 全岛树木秒伐 (视野全开)", "DIR_CLEAR_ALL_TREES", "#164E63", "瞬间清除全图所有树木"),
            ("🌲 清空君主周围树木", "DIR_CLEAR_TREES_RADIUS", "#0E7490", "清除君主周围半径树木"),
            ("🌸 触发积雪融化", "DIR_MELT_SNOW", "#0284C7", "触发原生融雪动画；冬季与季节地表配色不变。"),
            ("⛵ 帆船全员就位立刻出航", "DIR_GET_ON_BOAT", "#0369A1", "航行画面出现后，用游戏的投币键打开选岛地图"),
            ("💀 全图魔物瞬间秒杀", "DIR_DEFEAT_GREED_NOW", "#7F1D1D", "秒杀全场所有活跃贪婪生物"),
            ("🛡️ 驱散魔物全线撤退", "DIR_RETREAT_ENEMIES", "#991B1B", "强制敌军调头返回传送门"),
            ("🩸 强制召唤血月突袭", "DIR_START_RED_MOON", "#B91C1C", "立刻触发血月红月攻城战"),
            ("🌌 锁定永夜残酷防御", "DIR_ENDLESS_NIGHT", "#4C1D95", "持续黑夜不破晓模式"),
            ("💥 摧毁最近一座传送门", "DIR_DESTROY_CLOSEST_PORTAL", "#9A3412", "定点击毁最近的贪婪之门"),
            ("💣 瞬间摧毁全岛传送门", "DIR_DESTROY_ALL_PORTALS", "#C2410C", "秒杀全岛所有常规传送门"),
            ("🌋 瞬移魔窟并生成炸弹", "DIR_GOTO_CAVE_AND_BOMB", "#EA580C", "直接送至悬崖魔窟攻坚"),
            ("👑 瞬间完成新手教程", "DIR_COMPLETE_TUTORIAL", "#365314", "跳过开局幽灵直接开荒")
        ]

        for idx, (atitle, acode, abg, adesc) in enumerate(director_actions):
            r, c = divmod(idx, 4)
            btn = self._desktop_workshop_button(
                body, text=atitle, font=("Microsoft YaHei UI", 8, "bold"), bg=abg, fg="#F1F5F9",
                activebackground="#10B981", activeforeground="#FFFFFF", relief="flat", padx=3, pady=3, cursor="hand2",
                command=lambda t=atitle, cd=acode: self.action_execute_devtool_cmd(t, cd)
            )
            btn.grid(row=r+1, column=c, padx=2, pady=2, sticky="ew")
            self.register_workshop_switch(btn, acode)
        self.build_workshop_calendar(body)

    # --- Section 4: Decay ---
    def build_section_decay(self, parent):
        card = tk.Frame(parent, bg="#1E1627", highlightbackground="#A855F7", highlightthickness=1)
        card.pack(fill="x", pady=(0, 8))
        self.devtool_sections["decay"] = card

        head = tk.Frame(card, bg="#1E1627")
        head.pack(fill="x", padx=12, pady=(6, 4))
        tk.Label(head, text="🛡️ 【衰败与防线管控】离岛衰败开关 · 城墙无敌 · 衰败模拟", font=("Microsoft YaHei UI", 9, "bold"), fg="#C084FC", bg="#1E1627").pack(side="left")

        body = tk.Frame(card, bg="#1E1627")
        body.pack(fill="x", padx=10, pady=(0, 6))

        # 1. Master Decay Immune Button
        decay_master_box = tk.Frame(body, bg="#2E1B40", highlightbackground="#9333EA", highlightthickness=1)
        decay_master_box.pack(fill="x", pady=(2, 6))
        d_inner = tk.Frame(decay_master_box, bg="#2E1B40")
        d_inner.pack(fill="x", padx=10, pady=6)

        tk.Label(
            d_inner,
            text="离岛衰败保护：开＝关闭离岛衰败；关＝允许离岛衰败。不会修复已损坏建筑。",
            font=("Microsoft YaHei UI", 8, "bold"),
            fg="#F3E8FF",
            bg="#2E1B40"
        ).pack(side="left")

        decay_switch = self._desktop_workshop_button(
            d_inner,
            text="关闭离岛衰败",
            font=("Microsoft YaHei UI", 8, "bold"),
            bg="#7E22CE",
            fg="#FFFFFF",
            activebackground="#9333EA",
            activeforeground="#FFFFFF",
            relief="flat",
            padx=10,
            pady=3,
            cursor="hand2",
            command=lambda: self.action_execute_devtool_cmd("永久关闭离岛衰败机制", "DECAY_TOGGLE_OFF")
        )
        decay_switch.pack(side="right", padx=(6, 0))
        self.register_workshop_switch(decay_switch, 'DECAY_TOGGLE_OFF')

        self._desktop_workshop_button(
            d_inner,
            text="🔄 恢复默认规则",
            font=("Microsoft YaHei UI", 8),
            bg="#4A2568",
            fg="#D8B4FE",
            activebackground="#6B21A8",
            activeforeground="#FFFFFF",
            relief="flat",
            padx=6,
            pady=3,
            cursor="hand2",
            command=lambda: self.action_execute_devtool_cmd("恢复默认衰败规则", "DECAY_RESET_ORIGINAL")
        ).pack(side="right")

        # 2. Defense & Troops
        tk.Label(body, text="◆ 🧱 防线加固与人员平衡", font=("Microsoft YaHei UI", 8, "bold"), fg="#C084FC", bg="#1E1627").pack(anchor="w", pady=(2, 2))
        w_grid = tk.Frame(body, bg="#1E1627")
        w_grid.pack(fill="x", pady=(0, 4))
        for col_i in range(4): w_grid.columnconfigure(col_i, weight=1, uniform="wcol")
        wall_actions = [
            ("🏰 全岛城墙永久无敌", "WALL_INVULNERABLE", "#581C87"),
            ("原生全部自动建造（无需工匠）", "BUILD_ALL_AUTO", "#6B21A8"),
            ("🏗️ 领地一键自建防线", "SETTLEMENT_AUTOBUILD", "#6B21A8"),
            ("🏹 均衡左右翼弓手守备", "DISTRIBUTE_ARCHERS", "#3B0764"),
            ("👥 空闲工匠重新分工", "REASSIGN_WORKERS", "#4C1D95")
        ]
        for idx, (wname, wcode, wbg) in enumerate(wall_actions):
            wall_button = self._desktop_workshop_button(
                w_grid, text=wname, font=("Microsoft YaHei UI", 8, "bold"), bg=wbg, fg="#F3E8FF",
                activebackground="#A855F7", activeforeground="#FFFFFF", relief="flat", padx=3, pady=3, cursor="hand2",
                command=lambda n=wname, cd=wcode: self.action_execute_devtool_cmd(n, cd)
            )
            wall_button.grid(row=0, column=idx, padx=2, pady=1, sticky="ew")
            self.register_workshop_switch(wall_button, wcode)

        self.build_demolition_controls(body)
        self.build_forest_construction_controls(body)

        # 3. Decay Days Fast Adjustment
        tk.Label(body, text="◆ 📉 模拟离岛后的建筑衰败（实际损坏当前岛屿建筑 不会修复或撤销损坏）", font=("Microsoft YaHei UI", 8, "bold"), fg="#C084FC", bg="#1E1627").pack(anchor="w", pady=(2, 2))
        adj_grid = tk.Frame(body, bg="#1E1627")
        adj_grid.pack(fill="x", pady=(0, 2))
        for col_i in range(6): adj_grid.columnconfigure(col_i, weight=1, uniform="adjcol")
        adj_actions = [
            ("⏩ 模拟天数 +10", "DECAY_ADD_10", "#4A1D6B"),
            ("⏩ 模拟天数 +100", "DECAY_ADD_100", "#581C87"),
            ("⏪ 模拟天数 -10", "DECAY_SUB_10", "#3B0764"),
            ("⏪ 模拟天数 -100", "DECAY_SUB_100", "#2E0854"),
            ("执行衰败模拟", "DECAY_APPLY", "#581C87"),
            ("🧹 清零败战惩罚天数", "DECAY_CLEAR_LOSS", "#701A75")
        ]
        for idx, (aname, acode, abg) in enumerate(adj_actions):
            self._desktop_workshop_button(
                adj_grid, text=aname, font=("Microsoft YaHei UI", 8), bg=abg, fg="#F3E8FF",
                activebackground="#9333EA", activeforeground="#FFFFFF", relief="flat", padx=2, pady=2, cursor="hand2",
                command=lambda n=aname, cd=acode: self.action_execute_devtool_cmd(n, cd)
            ).grid(row=0, column=idx, padx=2, pady=1, sticky="ew")

    # --- Section 5: Olympus & Specials ---
    def build_section_olympus(self, parent):
        card = tk.Frame(parent, bg="#201518", highlightbackground="#F43F5E", highlightthickness=1)
        card.pack(fill="x", pady=(0, 8))
        self.devtool_sections["olympus"] = card

        head = tk.Frame(card, bg="#201518")
        head.pack(fill="x", padx=12, pady=(6, 4))
        tk.Label(head, text="⚡ 奥林匹斯的召唤 · 木马、巨蛇与舰队", font=("Microsoft YaHei UI", 9, "bold"), fg="#FB7185", bg="#201518").pack(side="left")

        body = tk.Frame(card, bg="#201518")
        body.pack(fill="x", padx=10, pady=(0, 6))

        warn_card = tk.Frame(body, bg="#361018", highlightbackground="#E11D48", highlightthickness=1)
        warn_card.pack(fill="x", pady=(2, 6))
        w_box = tk.Frame(warn_card, bg="#361018")
        w_box.pack(fill="x", padx=10, pady=5)
        tk.Label(
            w_box,
            text="巨蛇岛可以登山，圣山可以下山。补充金币与宝石也可在本体战役使用。",
            font=("Microsoft YaHei UI", 8),
            fg="#FECDD3",
            bg="#361018",
            justify="left",
            wraplength=660
        ).pack(anchor="w")

        oly_grid = tk.Frame(body, bg="#201518")
        oly_grid.pack(fill="x", pady=(2, 0))

        for col_i in range(4): oly_grid.columnconfigure(col_i, weight=1, uniform="olycol")

        olympus_actions = (
            ("🐎 拼装特洛伊木马", "OLY_CONSTRUCT_HORSE", "#881337"),
            ("📦 召来木马轮子和冠饰", "OLY_SUMMON_HORSE_PARTS", "#9F1239"),
            ("🐍 击晕巨蛇", "OLY_STUN_SNEK", "#BE123C"),
            ("🌊 让巨蛇下潜", "OLY_SUBMERGE_SNEK", "#E11D48"),
            ("💀 击败巨蛇", "OLY_DEFEAT_SNEK", "#4C0519"),
            ("⛰️ 登上奥林匹斯圣山", "OLY_ASCEND_OLYMPUS", "#831843"),
            ("🚶 下山回到巨蛇岛", "OLY_DESCEND_OLYMPUS", "#701A75"),
            ("🗝️ 解救珀耳塞福涅", "OLY_FREE_PERSEPHONE", "#86198F"),
            ("🚢 召唤希腊舰队", "OLY_SPAWN_FLEET", "#155E75"),
            ("⛵ 备船并调集工匠", "OLY_SPAWN_BOAT_WORKERS", "#0E7490"),
            ("💰 补充金币与宝石（本体可用）", "OLY_MAX_CURRENCY", "#B45309"),
            ("🎩 戴上周年派对帽", "OLY_PARTY_HAT", "#4B5563"),
        )

        for idx, (otitle, ocode, obg) in enumerate(olympus_actions):
            r, c = divmod(idx, 4)
            btn = self._desktop_workshop_button(
                oly_grid, text=otitle, font=("Microsoft YaHei UI", 8, "bold"), bg=obg, fg="#FFF1F2",
                activebackground="#FB7185", activeforeground="#FFFFFF", relief="flat", padx=3, pady=3, cursor="hand2",
                command=lambda t=otitle, cd=ocode: self.action_execute_devtool_cmd(t, cd)
            )
            btn.grid(row=r, column=c, padx=2, pady=2, sticky="ew")

    def show_campaign_guide_dialog(self):
        guide_text = (
                "🐕 【猎犬与狼崽防盗】\n"
                "战役页与挑战页共用保护开关，阻止贪婪怪抓取 Dog 类型伙伴。\n"
                "已经被掳走的伙伴仍需正常救回。\n\n"
                "🧙 【隐士免遭绑架】\n"
                "仅保护本岛实际隐士，阻止贪婪怪拾取；玩家仍可接送隐士。\n"
                "此功能不承诺隐士不会自行下马。\n\n"
                "💰 【金币与出征部队】\n"
                "补满金币、国库互通与子民免伤请使用通用页的已有功能。\n"
                "没有无损实现的满编跨岛开关已撤下。\n\n"
                "🏛️ 【神像】\n"
                "解锁与祝福统一使用开发者工坊，保留原有操作提示。"
            )
        from crownwatch_ui.utility_pages import campaign_guide
        return campaign_guide(self, guide_text)

    def show_challenge_guide_dialog(self):
        islands_guide = [
                ('🐺 恐怖岛', '#FB7185', '#2D121B',
                 '猎犬与狼崽防盗开关与战役页同步；开启坐骑特技冷却时会联动开启无限体力，关闭技能冷却不会自动关闭体力保护。'),
                ('💀 骷髅岛', '#FBBF24', '#261A08',
                 '沙漏保护只停止剩余天数的日结扣减，保持正常昼夜；已经触发的灾变不会撤销。'),
                ('🧟 瘟疫岛', '#34D399', '#0B261D',
                 '普通伤害保护统一使用通用页 F4。原来没有执行逻辑的独立感染开关已撤下，不能据此承诺免除所有感染机制。'),
                ('⛵ 贸易商路', '#60A5FA', '#0F213A',
                 '金币辅助与国库互通使用通用页。未实现的极速满载渡船开关已撤下，航行仍按游戏原有规则。'),
                ('🗺️ 失落海岛', '#C084FC', '#201435',
                 '小地图读取当前岛屿实际地点，载入其他岛屿后重新采集；资源补给使用通用页，迷雾开关使用开发者工坊。')
            ]
        from crownwatch_ui.utility_pages import challenge_guide
        return challenge_guide(self, islands_guide)


    def apply_topmost(self, *, persist=True, feedback=True):
        enabled = bool(self.ontop_enabled.get())
        self.root.attributes("-topmost", enabled)
        if persist:
            self._remember_preferences(ontop_enabled=enabled)
        if feedback:
            play_toggle(self,enabled)

    def change_ui_language(self):
        set_language(self.root,'zh' if current_language()=='en' else 'en',persist=True,owner=self)
        caption=getattr(getattr(self,'_crownwatch_ui',None),'card_style_caption',None)
        if caption is not None:caption()
        wheel=getattr(getattr(self,'_crownwatch_ui',None),'wheel_editor',None)
        if wheel is not None:wheel.translate()
        self.fit_page_width(self.current_tab)
        self.root.update_idletasks()

    def log(self, message):
        t_str = time.strftime("%H:%M:%S")
        self.log_label.config(text=f"[{t_str}] {message}")
        record_ui_notice(self.hooker,message)

    def update_ui_status(self, connected, pid=None, base=None, game_ver=None):
        if not memory_allowed(self):
            return
        if connected:
            self._feature_poll_due=0.
            self.update_cheat_ui('infinite_stamina')
            self.poll_feature_status()
            self.status_dot.config(text="●", fg="#4ADE80")
            base_hex = hex(base) if base else "0x0"
            if game_ver:
                compatibility = (self.hooker.fingerprint_report or {}).get('compatibility', {})
                if compatibility.get('hud_only'):
                    binding_status = '仅 HUD'
                elif compatibility.get('partial_write'):
                    binding_status = 'HUD 与部分单人功能'
                elif compatibility.get('automatic'):
                    binding_status = '本地已自动适配'
                else:
                    binding_status = '构建已验证' if compatibility.get('verified') else '构建未验证（提醒）'
                ver_txt = f"v{game_ver} · {binding_status}"
                self.status_text.config(
                    text=f"已连接游戏 ({ver_txt} | PID: {pid})",
                    fg="#4ADE80"
                )
            else:
                self.status_text.config(
                    text=f"已连接游戏 (PID: {pid} | 基址: {base_hex})",
                    fg="#4ADE80"
                )
        else:
            report = getattr(self.hooker, 'fingerprint_report', None) or {}
            if getattr(self.hooker, '_attach_denied_pid', None) is not None:
                message = 'Windows 拒绝访问游戏（错误 5） · 打开故障排查'
            elif getattr(self.hooker, 'fingerprint_process_detected', False) and report and not report['compatibility']['verified']:
                message = '游戏构建未验证 · 请到关于页检查指纹'
            else:
                message = '等待游戏启动中... (打开游戏将自动连接)'
            self.status_dot.config(text="○", fg="#FBBF24")
            self.status_text.config(text=tr(message), fg="#FBBF24")

    def detect_game_version(self):
        report = getattr(self.hooker, 'fingerprint_report', None)
        return report.get('game_version') if report else None

    def check_game_version_compatibility(self, detected_ver):
        # Version labels alone cannot establish address/layout compatibility.
        report = getattr(self.hooker, 'fingerprint_report', None)
        return bool(report and report['compatibility']['verified'])

    def show_game_version_mismatch_dialog(self, detected_ver):
        detail_text = (
            f"此开发版本适配 {SUPPORTED_GAME_LABEL}。\n\n"
            "游戏构建尚未匹配，说明书、档案和故障排查仍可打开。"
            "可在关于页查看独立的游戏指纹检查结果。"
        )
        from crownwatch_ui.utility_pages import mismatch
        return mismatch(self, detected_ver, detail_text)

    def build_speed_presets(self, parent, kind, variable, hotkey, accent):
        buttons = []
        setter = self.set_monarch_speed if kind == 'monarch' else self.set_npc_speed
        for index, speed in enumerate(SPEED_PRESETS):
            button = tk.Button(parent, text=f'{speed:g}× [{hotkey}+{index+1}]',
                font=('Microsoft YaHei UI', 9, 'bold'), bg='#24283B', fg='#E2E8F0',
                activebackground='#334155', activeforeground='#FFFFFF', relief='flat',
                highlightthickness=1, highlightbackground='#334155', cursor='hand2', pady=5,
                command=lambda value=speed: setter(value))
            button.grid(row=index//5, column=index%5, sticky='ew', padx=3, pady=2)
            parent.grid_columnconfigure(index%5, weight=1, uniform=kind)
            buttons.append((speed, button))
        def paint(*_):
            value = float(variable.get())
            for speed, button in buttons:
                if button.winfo_exists():
                    selected = abs(value-speed) < .05
                    button.configure(bg='#163B2B' if selected else '#24283B',
                        fg=accent if selected else '#CBD5E1', highlightbackground=accent if selected else '#334155')
        variable.trace_add('write', paint)
        paint()

    # --- Monarch Speed Multiplier Handlers (君主专属) ---
    def on_slider_monarch_speed_change(self, val):
        spd = float(val)
        self.apply_monarch_speed(spd)

    def set_monarch_speed(self, spd, play_beep=True):
        self.monarch_speed.set(spd)
        self.apply_monarch_speed(spd, play_beep)

    def apply_monarch_speed(self, spd, play_beep=False):
        if getattr(self,'_memory_busy',False) or getattr(self,'_memory_sampling_paused',False):return
        if not memory_allowed(self):
            return
        spd = round(max(.5, min(20.0, float(spd))), 1)
        desc = "原速" if spd == 1.0 else ("慢速" if spd < 1.0 else "舒适" if spd <= 1.5 else ("疾风" if spd <= 2.0 else "狂飙"))
        from monarch_speed import confirmed_players,coop_feedback
        applied=self.hooker.set_monarch_speed(spd)
        receipt=getattr(self.hooker,'monarch_speed_receipt',{})
        details=coop_feedback(receipt)
        if not applied:
            if self.monarch_speed.get()!=self.applied_monarch_speed:self.monarch_speed.set(self.applied_monarch_speed)
            message = (HUD_ONLY_ACTION if not binding(self.hooker).supports_write('monarch_speed') else
                       '君主移动速度未能确认，请进入游戏地图后重试。')
            if receipt.get('restored') is False:message='君主移动速度的恢复还未确认，请在同一地图恢复原速。'
            self.log(message+(' '+details if details else ''))
            if play_beep:self.overlay.notify_workshop('君主移动速度未能确认',False)
            return False
        players=confirmed_players(receipt) if details else ''
        self.lbl_monarch_val.config(text=f"[ 当前倍速: {spd:.1f}x ({desc})"+(' '+players if players else '')+' ]')
        self.applied_monarch_speed = spd
        if hasattr(self,'feature_memory'):self.cache_feature_memory()
        self.log(f"已将【君主坐骑移动速度】调整为: {spd:.1f}x 倍速 ({desc})"+(' · '+details if details else ''))
        if play_beep:self.overlay.notify_workshop(f'君主移动速度：{spd:g}×'+(' · '+details if details else ''),True)
        if play_beep:
            play_ui(self, 'confirm')
        return True

    # --- NPC Speed Multiplier Handlers (王国NPC专属) ---
    def on_slider_npc_speed_change(self, val):
        spd = float(val)
        self.apply_npc_speed(spd)

    def set_npc_speed(self, spd, play_beep=True):
        self.npc_speed.set(spd)
        self.apply_npc_speed(spd, play_beep)

    def apply_npc_speed(self, spd, play_beep=False):
        if getattr(self,'_memory_busy',False) or getattr(self,'_memory_sampling_paused',False):return
        if not memory_allowed(self):
            return
        spd = round(max(.5, min(20.0, float(spd))), 1)
        desc = "原速" if spd == 1.0 else ("慢速" if spd < 1.0 else "敏捷" if spd <= 1.5 else ("神速" if spd <= 2.0 else "瞬达"))
        if not self.hooker.set_npc_speed(spd):
            if self.npc_speed.get()!=self.applied_npc_speed:self.npc_speed.set(self.applied_npc_speed)
            self.log(f"NPC移速写入失败 (PID: {self.hooker.pid})")
            if play_beep:self.overlay.notify_workshop('NPC移动速度未能确认',False)
            if self.hooker.h_process and not getattr(self,'_memory_restore_active',False):
                self.handle_cheat_failure({"name": "王国 NPC 移动速度", "hotkey_name": "Ctrl+1~9"})
            return False
        self.lbl_npc_val.config(text=f"[ 当前倍速: {spd:.1f}x ({desc}) ]")
        self.applied_npc_speed = spd
        if hasattr(self,'feature_memory'):self.cache_feature_memory()
        self.log(f"已将【友方 NPC 移动速度】调整为: {spd:.1f}x 倍速 ({desc})；怪物与君主不受影响")
        if play_beep:self.overlay.notify_workshop(f'友方NPC移动速度：{spd:g}×',True)
        if play_beep:
            play_ui(self, 'confirm')
        return True

    # --- Boss & HUD Guidance Handlers ---
    def toggle_master_hud_hotkey(self):
        new_val = not self.boss_hud_enabled.get()
        self.boss_hud_enabled.set(new_val)
        self.toggle_master_hud()

    def toggle_master_hud(self):
        val = self.boss_hud_enabled.get()
        self.overlay.hud_enabled = val
        self._remember_preferences(boss_hud_enabled=bool(val))
        if not val:
            self.overlay.hide()
            launcher=getattr(self,'hud_launcher',None)
            if launcher is not None:launcher.hide()
        self._hud_last_signature = None
        self._hud_next_static_draw = self._hud_content_due = 0.
        status_text = "【已开启】" if val else "【已关闭】"
        self.log(f"快捷键 [F11] 触发：游戏内像素 HUD 与血条显示 -> {status_text}")
        play_toggle(self,val,hud=True)

    def toggle_hud_launcher(self):
        enabled=self.hud_launcher_enabled.get()
        self.hud_launcher.enabled=enabled
        if not enabled:self.hud_launcher.hide()
        prefs=self._load_user_preferences();prefs['hud_launcher']=enabled
        self._save_user_preferences(prefs)
        play_ui(self,'enable' if enabled else 'disable')

    def toggle_boss_bar(self):
        self.overlay.boss_bar_enabled = self.boss_bar_enabled.get()
        self._remember_preferences(boss_bar_enabled=bool(self.overlay.boss_bar_enabled))
        play_toggle(self,self.overlay.boss_bar_enabled)

    def toggle_greed_bar(self):
        self.overlay.greed_bar_enabled = self.greed_bar_enabled.get()
        self._remember_preferences(greed_bar_enabled=bool(self.overlay.greed_bar_enabled))
        play_toggle(self,self.overlay.greed_bar_enabled)

    def toggle_citizen_bar(self):
        self.overlay.citizen_bar_enabled = self.citizen_bar_enabled.get()
        self._remember_preferences(citizen_bar_enabled=bool(self.overlay.citizen_bar_enabled))
        play_toggle(self,self.overlay.citizen_bar_enabled)

    def toggle_structure_bar(self):
        self.overlay.structure_bar_enabled = self.structure_bar_enabled.get()
        self._remember_preferences(structure_bar_enabled=bool(self.overlay.structure_bar_enabled))
        play_toggle(self,self.overlay.structure_bar_enabled)

    def toggle_merge_bars(self):
        self.overlay.merge_bars_enabled = self.merge_bars_enabled.get()
        self._remember_preferences(merge_bars_enabled=bool(self.overlay.merge_bars_enabled))
        play_toggle(self,self.overlay.merge_bars_enabled)

    def toggle_boss_radar(self):
        self.overlay.radar_enabled = self.boss_radar_enabled.get()
        self._remember_preferences(boss_radar_enabled=bool(self.overlay.radar_enabled))
        play_toggle(self,self.overlay.radar_enabled)

    def open_hud_layout_editor(self):
        from hud_layout_editor import open_editor
        def apply(profile):
            save_profile(profile_path(),profile)
            self.overlay.hud_layout.apply(profile)
            self.overlay.last_rect=None
            self._hud_render_signature=None
        return open_editor(self.root,self.overlay.hud_layout.profile,apply,
            getattr(self,'_hud_window_state',None),
            getattr(getattr(self.overlay.canvas,'_hud_layout',None),'base_boxes',None),
            getattr(self.overlay.canvas,'_hud_style_dpi',144))

    def toggle_stamina_bar(self):
        self.overlay.stamina_bar_enabled = self.stamina_bar_enabled.get()
        self._remember_preferences(stamina_bar_enabled=bool(self.overlay.stamina_bar_enabled))
        play_toggle(self,self.overlay.stamina_bar_enabled)

    def toggle_stats_hud(self):
        self.overlay.stats_hud_enabled = self.stats_hud_enabled.get()
        self._remember_preferences(stats_hud_enabled=bool(self.overlay.stats_hud_enabled))
        play_toggle(self,self.overlay.stats_hud_enabled)

    def toggle_information_hud(self):
        self.overlay.information_enabled = self.information_enabled.get() and getattr(self.overlay,'map_master_enabled',True)
        self.overlay.information_background = self.information_background.get()
        prefs=self._load_user_preferences();prefs['kingdom_information']=self.information_enabled.get()
        previous_background = prefs.get('kingdom_information_background',True)
        current_background = self.information_background.get()
        prefs['kingdom_information_background']=self.information_background.get()
        self._save_user_preferences(prefs);self._hud_last_signature=None
        play_toggle(self,current_background if previous_background!=current_background else self.information_enabled.get())

    def toggle_footer_text_background(self,key):
        prefs=self._load_user_preferences()
        variable=getattr(self,key)
        enabled=variable.get()
        prefs[key]=enabled
        if self._save_user_preferences(prefs) is False:
            variable.set(getattr(self.overlay,key))
            return
        setattr(self.overlay,key,enabled)
        self._hud_last_signature=None
        self._hud_content_due=0.
        play_toggle(self,enabled)

    def toggle_master_sound(self):
        val = self.sound_enabled.get()
        self.overlay.sound_enabled = (val and self.boss_sound_enabled.get())
        self._remember_preferences(sound_enabled=bool(val))
        status_text = "已开启" if val else "已关闭"
        self.log(f"设置：软件提示音效 -> {status_text}")
        if val:
            play_ui(self, 'enable')
        elif getattr(self, '_sounds', None):
            self._sounds.stop()

    def toggle_boss_sound(self):
        val = self.boss_sound_enabled.get()
        self.overlay.sound_enabled = (self.sound_enabled.get() and val)
        self._remember_preferences(boss_sound_enabled=bool(val))
        if not val and getattr(self, '_sounds', None):
            self._sounds.stop(alert_only=True)
        status_text = "已开启" if val else "已关闭"
        self.log(f"设置：HUD 突袭警报音效 -> {status_text}")
        play_toggle(self,val)

    def toggle_hotkey_deck(self):
        new_val = not self.hotkey_deck_enabled.get()
        self.hotkey_deck_enabled.set(new_val)
        self.overlay.hotkey_deck_enabled = new_val
        self._remember_preferences(hotkey_deck_enabled=bool(new_val))
        play_ui(self, 'enable' if new_val else 'disable')

    def toggle_hotkey_deck_ui(self):
        self.overlay.hotkey_deck_enabled = self.hotkey_deck_enabled.get()
        self._remember_preferences(hotkey_deck_enabled=bool(self.overlay.hotkey_deck_enabled))
        play_toggle(self,self.overlay.hotkey_deck_enabled)

    def sync_all_hud_options(self):
        """Synchronizes all GUI checkbutton states to the overlay instance immediately"""
        if not getattr(self, "overlay", None):
            return
        self.overlay.hud_enabled = self.boss_hud_enabled.get()
        self.overlay.advisor_enemy_types=getattr(self,"_advisor_options",{}).get("enemy_types",False)
        self.overlay.advisor_facilities=getattr(self,"_advisor_options",{}).get("facilities",False)
        self.overlay.advisor_frontline_effect=getattr(self,"_advisor_options",{}).get("frontline_effect",False)
        self.overlay.advisor_skills=getattr(self,"_advisor_options",{}).get("skills",False)
        self.overlay.advisor_construction_list=getattr(self,"_advisor_options",{}).get("construction_list",False)
        self.overlay.boss_bar_enabled = self.boss_bar_enabled.get()
        self.overlay.greed_bar_enabled = self.greed_bar_enabled.get()
        self.overlay.citizen_bar_enabled = self.citizen_bar_enabled.get()
        self.overlay.structure_bar_enabled = self.structure_bar_enabled.get()
        self.overlay.merge_bars_enabled = self.merge_bars_enabled.get()
        self.overlay.radar_enabled = self.boss_radar_enabled.get()
        self.overlay.stamina_bar_enabled = self.stamina_bar_enabled.get()
        self.overlay.stats_hud_enabled = self.stats_hud_enabled.get()
        master=getattr(self,'map_master_enabled',None)
        self.overlay.map_master_enabled=master.get() if master is not None else True
        self.overlay.information_enabled = self.overlay.map_master_enabled and (self.information_enabled.get() if hasattr(self,'information_enabled') else False)
        self.overlay.information_background = self.information_background.get() if hasattr(self,'information_background') else True
        for key in ('management_text_background','facility_text_background'):
            variable=getattr(self,key,None)
            setattr(self.overlay,key,True if variable is None else variable.get())
        self.overlay.minimap_enabled = self.overlay.map_master_enabled and self.minimap_enabled.get()
        self.overlay.minimap_background = self.minimap_background.get() if hasattr(self,'minimap_background') else True
        self.overlay.minimap_label_background = self.minimap_label_background.get() if hasattr(self,'minimap_label_background') else True
        visibility=(self.minimap_zero_level.get(),self.minimap_trees.get()) if hasattr(self,'minimap_zero_level') else (True,True)
        if visibility!=(getattr(self.overlay,'minimap_zero_level',True),getattr(self.overlay,'minimap_trees',True)):
            self.overlay.map_popup=None
            for canvas in [self.overlay.canvas,*getattr(self.overlay,'_split_canvases',{}).values()]:
                if canvas:canvas._map_hitboxes=[];canvas._map_details=[]
        self.overlay.minimap_zero_level,self.overlay.minimap_trees=visibility
        self.overlay.minimap_workers = self.minimap_workers.get() if hasattr(self,'minimap_workers') else False
        self.overlay.minimap_farmers = self.minimap_farmers.get() if hasattr(self,'minimap_farmers') else False
        self.overlay.minimap_enemies = self.minimap_enemies.get() if hasattr(self,'minimap_enemies') else True
        self.overlay.minimap_categories=tuple(name for name,var in self.minimap_categories.items() if var.get()) if hasattr(self,'minimap_categories') else tuple(MAP_CATEGORIES)
        self.overlay.minimap_levels=self.minimap_levels.get() if hasattr(self,'minimap_levels') else True
        self.overlay.minimap_wall_health=self.minimap_wall_health.get() if hasattr(self,'minimap_wall_health') else True
        fog=self.minimap_fog.get() if hasattr(self,'minimap_fog') else False
        if fog!=getattr(self.overlay,'minimap_fog',False):
            self.overlay.map_popup=None
            for canvas in [self.overlay.canvas,*getattr(self.overlay,'_split_canvases',{}).values()]:
                if canvas:canvas._map_hitboxes=[];canvas._map_details=[]
        self.overlay.minimap_fog=fog
        self.overlay.minimap_auto_fold=self.minimap_auto_fold.get() if hasattr(self,'minimap_auto_fold') else False
        if getattr(self.overlay,'map_rest',None):self.overlay.map_rest.wake()
        choice = self.minimap_mode.get() if getattr(self,'minimap_mode',None) else MAP_MODE_LABELS['panorama']
        self.overlay.minimap_mode = next((key for key,label in MAP_MODE_LABELS.items() if label==choice),'panorama')
        self.overlay.minimap_zoom = normalized_zoom(self.minimap_zoom.get() if getattr(self,'minimap_zoom',None) else 1.0)
        self.overlay.minimap_icon_layout = normalized_layout(self.minimap_icon_layout.get() if getattr(self,'minimap_icon_layout',None) else 'classic')
        self.overlay.minimap_icon_pack = normalized_pack(self.minimap_icon_pack.get() if getattr(self,'minimap_icon_pack',None) else 'builtin')
        self.overlay.clock_enabled = self.clock_enabled.get()
        self.overlay.hotkey_deck_enabled = self.hotkey_deck_enabled.get()
        self.overlay.sound_enabled = (self.sound_enabled.get() and self.boss_sound_enabled.get())
        self.overlay.last_rect = None

    def toggle_hud_refresh_auto(self):
        prefs=self._load_user_preferences()
        prefs.update(hud_refresh_auto=self.hud_refresh_auto.get(),hud_refresh_rate=self.hud_refresh_rate.get())
        self._save_user_preferences(prefs);self._hud_last_signature=None
        play_toggle(self,self.hud_refresh_auto.get())

    def set_hud_refresh_rate(self):
        self.hud_refresh_auto.set(False)
        self.toggle_hud_refresh_auto()

    def toggle_pause_hud(self):
        prefs=self._load_user_preferences();prefs['hud_hide_on_menu']=self.hud_hide_on_menu.get()
        self._save_user_preferences(prefs);self._hud_last_signature=None
        play_toggle(self,self.hud_hide_on_menu.get())

    def toggle_map_master(self):
        self.sync_all_hud_options()
        enabled=self.overlay.map_master_enabled
        prefs=self._load_user_preferences();prefs['map_master_enabled']=enabled
        self._save_user_preferences(prefs)
        if not enabled:
            clear_map_display(self.overlay)
            atlas=getattr(self,'_scene_atlas',None)
            if atlas and atlas.scope is not None:atlas.reset(None)
        self._hud_last_signature=None;self._hud_content_due=0.;self._hud_next_static_draw=0.
        play_toggle(self,enabled)

    def toggle_navigation_hud(self):
        keys=('clock_enabled','minimap_enabled','minimap_background','minimap_label_background',
              'minimap_zero_level','minimap_trees','minimap_workers','minimap_farmers','minimap_enemies',
              'minimap_levels','minimap_wall_health','minimap_fog','minimap_auto_fold')
        previous=tuple(getattr(self.overlay,key,None) for key in keys)
        category_before=set(getattr(self.overlay,'minimap_categories',()) or ())
        self.sync_all_hud_options()
        prefs = self._load_user_preferences()
        prefs.update(minimap_enabled=self.minimap_enabled.get(),clock_enabled=self.clock_enabled.get())
        prefs['minimap_mode'] = self.overlay.minimap_mode
        prefs['minimap_zoom'] = self.overlay.minimap_zoom
        prefs['minimap_icon_layout'] = self.overlay.minimap_icon_layout
        prefs['minimap_icon_pack'] = self.overlay.minimap_icon_pack
        prefs['minimap_background'] = self.overlay.minimap_background
        prefs['minimap_label_background'] = self.overlay.minimap_label_background
        prefs['minimap_zero_level'] = self.overlay.minimap_zero_level
        prefs['minimap_trees'] = self.overlay.minimap_trees
        prefs['minimap_workers'] = self.overlay.minimap_workers
        prefs['minimap_farmers'] = self.overlay.minimap_farmers
        prefs['minimap_enemies'] = self.overlay.minimap_enemies
        prefs['minimap_categories']=list(self.overlay.minimap_categories)
        prefs['minimap_levels']=self.overlay.minimap_levels
        prefs['minimap_wall_health']=self.overlay.minimap_wall_health
        prefs['minimap_fog']=self.overlay.minimap_fog
        prefs['minimap_auto_fold']=self.overlay.minimap_auto_fold
        self._save_user_preferences(prefs)
        changed=next((getattr(self.overlay,key) for key,old in zip(keys,previous)
                      if old is not None and getattr(self.overlay,key)!=old),None)
        category_after=set(self.overlay.minimap_categories or ())
        if changed is not None:
            play_toggle(self,changed)
        elif category_before!=category_after:
            play_toggle(self,bool(category_after-category_before))
        self._refresh_map_icon_picker()
        state=(self.overlay.minimap_mode,self.overlay.minimap_zoom,self.overlay.minimap_enabled,
            self.overlay.minimap_icon_layout,self.overlay.minimap_icon_pack,self.overlay.minimap_background,self.overlay.minimap_enemies,
            self.overlay.minimap_categories,self.overlay.minimap_levels,self.overlay.minimap_wall_health,
            self.overlay.minimap_zero_level,self.overlay.minimap_trees)
        if state != getattr(self,'_last_map_control_state',None):
            debug_logger.info('[MAP_VIEW] mode=%s zoom=%s enabled=%s layout=%s icon_pack=%s background=%s enemies=%s categories=%s levels=%s wall_health=%s zero_level=%s trees=%s',*state)
            self._last_map_control_state=state

    def set_minimap_categories(self,enabled):
        for var in self.minimap_categories.values():var.set(enabled)
        self.toggle_navigation_hud()

    def _hud_dark_button(self,parent,text,command,width):
        return tk.Button(parent,text=text,command=command,width=width,bg='#263344',fg='#E2E8F0',
            activebackground='#35485C',activeforeground='#F5DCA7',relief='flat',borderwidth=0,
            font=('Microsoft YaHei UI',9),padx=6,pady=5,cursor='hand2')

    def _add_map_zoom_help(self,zoom_row):
        """Attach the zoom guidance bubble beside the legacy zoom buttons."""
        from crownwatch_ui.detail_widgets import hover_tip
        self.map_zoom_help_button=self._hud_dark_button(zoom_row,'?',lambda:None,2)
        self.map_zoom_help_button.pack(side='left',padx=(0,6))
        hover_tip(self.map_zoom_help_button,MAP_ZOOM_HELP,'#D6B879',('Microsoft YaHei UI',9))
        return self.map_zoom_help_button

    def _hud_dark_choice(self,parent,variable,values,command=None,width=12):
        button=tk.Menubutton(parent,textvariable=variable,width=width,bg='#263344',fg='#E2E8F0',
            activebackground='#35485C',activeforeground='#F5DCA7',relief='flat',padx=9,pady=5,
            font=('Microsoft YaHei UI',9),anchor='w',indicatoron=True,cursor='hand2')
        menu=tk.Menu(button,tearoff=False,bg='#1A2433',fg='#E2E8F0',activebackground='#35485C',
            activeforeground='#F5DCA7',font=('Microsoft YaHei UI',9))
        for value in values:
            menu.add_radiobutton(label=str(value),variable=variable,value=value,command=command)
        button.configure(menu=menu)
        return button

    def _build_map_icon_picker(self, parent):
        from PIL import ImageTk
        from pixel_map_art import landmark_sprite
        row=tk.Frame(parent,bg='#1A1C29')
        row.pack(fill='x',padx=14,pady=(0,8))
        tk.Label(row,text='图标画风',fg='#D6B879',bg='#1A1C29',font=('Microsoft YaHei UI',9)).pack(side='left',padx=(0,8))
        self._map_pack_buttons={};self._map_pack_photos={}
        self._map_pack_hint=tk.StringVar(value='点击图标切换画风')
        for pack in ICON_PACKS:
            ready,name=MAP_ICON_REGISTRY.status(pack)
            holder=tk.Frame(row,width=52,height=66,bg='#1A1C29');holder.pack(side='left',padx=(0,6));holder.pack_propagate(False)
            options={}
            if ready:
                photo=ImageTk.PhotoImage(landmark_sprite('王城',size=(34,36),pack=pack),master=parent)
                self._map_pack_photos[pack]=photo;options['image']=photo
            else:
                options.update(text='▧',font=('Segoe UI Symbol',18),disabledforeground='#5B6475')
            button=tk.Button(holder,command=lambda value=pack:self._select_map_icon_pack(value),
                bg='#141D27',fg='#94A3B8',activebackground='#293841',relief='flat',borderwidth=0,
                highlightthickness=2,takefocus=ready,state='normal' if ready else 'disabled',**options)
            button.place(x=0,y=0,width=52,height=46)
            short_names={'builtin':'原有','style_1':'单色','style_2':'单框','style_3':'分层','style_4':'层框'}
            tk.Label(holder,text=short_names[pack],fg='#94A3B8',bg='#1A1C29',
                font=('Microsoft YaHei UI',8)).place(x=0,y=48,width=52,height=16)
            button.bind('<Enter>',lambda event,message=name:self._map_pack_hint.set(message))
            button.bind('<Leave>',lambda event:self._map_pack_hint.set('点击图标切换画风'))
            self._map_pack_buttons[pack]=button
        tk.Label(row,textvariable=self._map_pack_hint,fg='#94A3B8',bg='#1A1C29',font=('Microsoft YaHei UI',8),
            wraplength=240,justify='left').pack(side='left',padx=8)
        self._refresh_map_icon_picker()

    def _refresh_map_icon_picker(self):
        if not hasattr(self,'_map_pack_buttons'): return
        selected=self.minimap_icon_pack.get()
        for pack,button in self._map_pack_buttons.items():
            color='#D6B879' if pack==selected else '#354352'
            button.configure(highlightbackground=color,highlightcolor=color,
                bg='#25333B' if pack==selected else '#141D27')

    def _select_map_icon_pack(self, pack):
        if not MAP_ICON_REGISTRY.status(pack)[0]: return
        self.minimap_icon_pack.set(pack)
        self.toggle_navigation_hud()

    def change_minimap_zoom(self, direction):
        previous=self.minimap_zoom.get()
        value=1.0 if direction==0 else stepped_zoom(self.minimap_zoom.get(),direction)
        if value==self.minimap_zoom.get(): return
        self.minimap_zoom.set(value)
        # R177: a zoom change is relative to the FOLLOW viewport.  Keeping a
        # previous drag/search center was measured as an off-centre 4x marker
        # even though 2x was centred; clear it at every level transition.
        self.overlay.map_pan.center=None;self.overlay.map_pan.until=0
        debug_logger.info('[MAP_ZOOM] %.2f->%.2f reset_pan=True follow_player=True',previous,value)
        self.overlay.map_popup=None
        self.minimap_zoom_text.set(f'{value:g}×')
        self.toggle_navigation_hud()

    def _map_zoom_shortcut(self, direction):
        # Zoom is a UI setting. Handle it after any F11 already in the queue.
        if self.overlay.hud_enabled and self.overlay.minimap_enabled and self.overlay.map_master_enabled:
            self.change_minimap_zoom(direction)

    def pan_minimap(self,direction):
        if getattr(self.overlay,'map_rest',None):self.overlay.map_rest.wake()
        navigation=(getattr(self,'_latest_hud_status',None) or {}).get('navigation')
        if self.overlay.map_pan.move(navigation,self.overlay.minimap_zoom,direction):
            self.overlay.map_popup=None
            self._hud_last_signature=None

    def drag_minimap(self,center,zoom,scope):
        overlay=self.overlay
        if (not overlay.hud_enabled or not overlay.minimap_enabled or
                not overlay.map_master_enabled or overlay.minimap_zoom!=zoom):
            return
        navigation=(getattr(self,'_latest_hud_status',None) or {}).get('navigation')
        if overlay.map_pan.drag(navigation,scope,zoom,center):
            overlay.map_popup=None
            if overlay.map_rest:overlay.map_rest.wake()

    def show_map_group(self,detail,scope):
        detail=getattr(detail,'payload',detail)
        if self.hooker.scene_identity()!=scope or not isinstance(detail,dict):return
        if getattr(self.overlay,'garrison_card',None):self.close_garrison()
        if getattr(self.overlay,'map_rest',None):self.overlay.map_rest.wake()
        self.overlay.map_popup=dict(detail,scope=scope,until=time.monotonic()+2.)
        self._hud_last_signature=None

    def change_map_detail_page(self,page,scope):
        popup=self.overlay.map_popup
        if not popup or popup.get('scope')!=scope or self.hooker.scene_identity()!=scope:return
        popup.update(page=page,until=time.monotonic()+2.)
        self._hud_last_signature=None

    def map_popup_pointer(self,x,y,clicked=False):
        from map_interaction import popup_input
        overlay=self.overlay
        shown=input_frame(overlay)
        if shown is not overlay and shown.map_popup_bounds is None:
            return
        if popup_input(overlay.map_popup,x,y,clicked,bounds=getattr(shown,'map_popup_bounds',None)):
            self.overlay.map_popup=None;self._hud_last_signature=None

    def test_boss_overlay(self):
        self.overlay.trigger_test_mode(5.0)
        self.log("正在预览测试游戏内全套像素 HUD (持续 5 秒，展示 Boss/小怪/子民/工事全套血条与雷达)")
        play_ui(self, 'confirm')

    def show_anti_scalper_notice(self, manual_click=True):
        from startup_agreement import AgreementDialog,notice_required,signature_snapshot,store_for,open_author_homepage
        prefs=self._load_user_preferences()
        store=store_for(self)
        if not manual_click and not notice_required(prefs,store):
            self._release_notice_accepted=True;return
        existing=getattr(self,'_release_notice_window',None)
        if existing is not None and existing.winfo_exists():existing.lift();return
        self._release_notice_accepted=False
        debug_unlock=None
        if not manual_click and getattr(self.root,'_crownwatch_can_debug',False):
            from crownwatch_ui.developer_debug_dialog import unlock
            debug_unlock=lambda parent,close:unlock(parent,self,close)
        def done(accepted,open_home):
            self._release_notice_window=None;self._release_notice_accepted=accepted
            if accepted and not getattr(self.root,'_crownwatch_launching',False):
                from automatic_diagnostics import sync_owner
                sync_owner(self,APP_DISPLAY_VERSION,BUILD_ID,debug_logger)
            if accepted and open_home:
                if getattr(self.root,'_crownwatch_launching',False):self.root._crownwatch_home_pending=True
                else:queue_author_homepage(self.root,self)
        window=AgreementDialog(self.root,prefs,self._save_user_preferences,self._load_user_preferences,done,
            self.open_rights_protection_toolbox,open_author_homepage,
            signature=getattr(self,'_signature',None) or signature_snapshot(getattr(self,'integrity_ok',None)),manual=manual_click,
            store=store,software=dict(version=APP_DISPLAY_VERSION,build=BUILD_ID),language_owner=self if manual_click else None,
            debug_unlock=debug_unlock)
        self._release_notice_window=window.top
        return window.show()


    def check_for_updates_ui(self, status_lbl, btn_check):
        btn_check.config(state="disabled", text="⏳ 正在检测...")
        status_lbl.config(text="🌐 正在连接云端更新节点...", fg="#FBBF24")

        def _worker():
            data, err = fetch_cloud_version_info(timeout_sec=2.5)

            def _done():
                if not status_lbl.winfo_exists():
                    return
                btn_check.config(state="normal", text="🔄 检查更新")

                if data and remote_version(data):
                    remote_ver = remote_version(data)
                    remote_tuple = parse_version_tuple(remote_ver)
                    local_tuple = parse_version_tuple(APP_DISPLAY_VERSION)

                    if remote_tuple > local_tuple:
                        status_lbl.config(
                            text=f"🚨 发现新版本 v{remote_ver}！(当前 v{APP_DISPLAY_VERSION})" + (' · 使用最近的检查结果' if err else ''),
                            fg="#F59E0B"
                        )
                        self.show_new_version_dialog(data)
                    else:
                        cur_t = time.strftime("%H:%M")
                        status_lbl.config(
                            text=(f"🟢 最近的检查结果：未发现更新 (v{APP_DISPLAY_VERSION})" if err else f"🟢 未发现更新 (v{APP_DISPLAY_VERSION}) · {cur_t} 检查完毕"),
                            fg="#4ADE80"
                        )
                else:
                    cur_t = time.strftime("%H:%M")
                    status_lbl.config(
                        text=(f"⏳ {err}" if err and ('秒后重试' in err or '正在处理' in err) else f"⚠️ 云端暂时无法连接 ({cur_t})，本地为 v{APP_DISPLAY_VERSION}，可前往项目主页查看"),
                        fg="#CBD5E1"
                    )

            post_ui(self, _done)

        threading.Thread(target=_worker, daemon=True).start()

    def show_new_version_dialog(self, update_data):
        remote_ver = remote_version(update_data) or '新版本'
        changelog = update_data.get("changelog", "• 优化实体血条与耐久条在游戏泥土基座层显示\n• 增强全界面响应式自适应布局与缩放性能\n• 升级云端更新检查与防盗版反欺诈特征库")
        from cloud_updates import safe_download_url
        down_url=update_data.get('download_url')
        if not safe_download_url(down_url):down_url=UPDATE_RELEASES_URL

        def _copy_all_links():
                pack_text = (
                    f"【Crownwatch 本地适配版（ofeng486 分支）下载信息】\n"
                    f"• 版本号: v{remote_ver}\n"
                    f"• 本分支 Releases: {UPDATE_RELEASES_URL}\n"
                    f"• 下载地址: {down_url}\n"
                    f"• GitHub 项目: {UPDATE_GITHUB_URL}\n"
                    f"• 原作者项目: {OFFICIAL_GITHUB_URL}"
                )
                self.root.clipboard_clear()
                self.root.clipboard_append(pack_text)
                copy_btn.config(text="✅ 已复制全部链接清单！", fg="#4ADE80", bg="#163B2B")
                top.after(2500, lambda: copy_btn.config(text="📋 复制全部下载链接", fg="#E2E8F0", bg="#232736") if copy_btn.winfo_exists() else None)
        from crownwatch_ui.utility_pages import update
        top, copy_btn = update(self,remote_ver,changelog,down_url,_copy_all_links,UPDATE_GITHUB_URL,UPDATE_RELEASES_URL)

    def open_about_window(self):
        from crownwatch_ui.about_page import open_about
        return open_about(self)



    def open_rights_protection_toolbox(self):
        if self.integrity_ok == 'local':
            badge_text = (
                "ℹ️ " + LOCAL_BUILD_LABEL + "\n"
                "   本程序是在本机由源码自行构建；原作者为如言陌雨（Moolmool114），本包由 ofeng486 分支维护，属非原作者发布。\n"
                "   如遇到外部商家售卖改装工具，仍可使用下方模板向平台申诉。"
            )
        elif not self.integrity_ok:
            badge_text = (
                "🚨 【侵权倒卖警报】检测到当前软件非作者原版，已被黑产商家二次篡改倒卖！\n"
                "   作者已在游戏内全屏居中植入侵权警告。请立即在购买平台申请全额退款并举报商家！"
            )
        else:
            badge_text = (
                "✅ 发行完整性校验通过。\n"
                "   如遇任何外部商家售卖本工具，欢迎使用本工具箱向电商平台举报！"
            )
        txt_xianyu = (
                "【闲鱼平台维权申诉理由】\n"
                "本人购买的《王国：两位统治者》修改辅助工具，实为B站/GitHub作者免费发布的软件（本版本自有新增贡献采用非商业许可）。该卖家未经授权，擅自去除作者原版标识并二次售卖欺诈牟利。该行为严重违反《闲鱼社区公约》关于侵犯知识产权与虚假交易的规定，已侵害消费者合法知情权与原作者著作权。现依据平台规则申请【全额退款】，并请求平台对该侵权欺诈账号进行封禁扣分处罚！"
            )
        txt_taobao_pdd = (
                "【电商平台假冒侵权全额退款申诉】\n"
                "订单商品为免费发布的软件，被该商家恶意包装为收费商品进行虚假宣传和二次销售，涉嫌严重虚假宣传与欺诈消费者。原作者已在全网公开免费发布并在游戏内植入正版验证。根据《消费者权益保护法》第五十五条，商家涉嫌虚假欺诈销售。申请立即全额退款，并请平台介入对涉事侵权店铺从严处罚。"
            )
        txt_simple = (
                "卖家倒卖免费发布的软件牟利，涉嫌欺诈消费，原作者已在软件与游戏内植入侵权警告，现申请全额退款并举报商家侵权倒卖。"
            )
        step_guide = (
                "• 第 1 步【截取侵权证据】：运行游戏时，屏幕正中央强制显示的巨型红框【严重侵权欺诈警报】就是证据！按键盘 Win + Shift + S 快捷截取屏幕保存。\n"
                "• 第 2 步【发起售后退款】：进入订单详情 -> 点击“申请售后 / 退款” -> 原因选择“盗版软件 / 假冒品牌 / 欺诈虚假发货”。\n"
                "• 第 3 步【粘贴文案并提交】：点击上方按钮一键复制申诉理由粘贴进去，上传第1步截图提交。平台客服介入后通常直接秒判全额退款，倒狗商家无法辩驳！"
            )
        from crownwatch_ui.utility_pages import rights
        return rights(self,badge_text,(('闲鱼平台',txt_xianyu),('淘宝 / 拼多多',txt_taobao_pdd),('通用简版',txt_simple)),step_guide)

    def open_github_repo(self):
        webbrowser.open(OFFICIAL_GITHUB_URL)

    def open_bilibili_space(self):
        webbrowser.open(OFFICIAL_BILIBILI_URL)

    # =========================================================================
    # 🛠️ 智能自检与故障排查中心 (Foolproof Diagnostics & Auto-Troubleshooting Engine)
    # =========================================================================
    def restart_as_admin(self):
        from restart_handshake import RestartGate,cancel_restart
        if getattr(self,'_restarting',False):return
        gate=RestartGate();self._restart_gate=gate
        try:
            executable=sys.executable
            args=[] if getattr(sys,'frozen',False) else [os.path.abspath(sys.argv[0])]
            args.extend(arg for arg in sys.argv[1:] if arg in HUD_RENDER_FLAGS)
            args.extend(['--wait-parent',str(os.getpid()),'--restart-event',gate.name])
            shell=ctypes.windll.shell32
            shell.ShellExecuteW.argtypes=[wintypes.HWND,wintypes.LPCWSTR,wintypes.LPCWSTR,wintypes.LPCWSTR,wintypes.LPCWSTR,ctypes.c_int]
            shell.ShellExecuteW.restype=ctypes.c_void_p
            result=shell.ShellExecuteW(None,'runas',executable,subprocess.list2cmdline(args),None,1)
            if result and result>32:
                self._restarting=True
                if self.on_close() is False and not getattr(self,'_close_waiting',False):cancel_restart(self)
            else:
                cancel_restart(self);messagebox.showwarning('提权取消','未获得管理员权限')
        except Exception:
            cancel_restart(self);debug_logger.exception('[ELEVATED_RESTART_FAILED]')
            messagebox.showerror('重启失败','未能以管理员身份重启')


    def detect_antivirus_software(self):
        av_process_map = {
            "360tray.exe": "360安全卫士",
            "360sd.exe": "360杀毒",
            "qqpctray.exe": "腾讯电脑管家",
            "huorong.exe": "火绒安全",
            "hipsdaemon.exe": "火绒安全防御",
            "msmpeng.exe": "Windows Defender 安全中心",
            "ksafe.exe": "金山毒霸",
            "2345safetray.exe": "2345安全卫士",
            "kwsprot.exe": "金山毒霸防护",
            "avgui.exe": "AVG杀毒",
            "avastui.exe": "Avast杀毒",
            "bdagent.exe": "Bitdefender杀毒"
        }
        snap = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
        if snap == -1 or snap == 0:
            return []
        pe = PROCESSENTRY32W()
        pe.dwSize = ctypes.sizeof(PROCESSENTRY32W)
        detected = set()
        try:
            if kernel32.Process32FirstW(snap, ctypes.byref(pe)):
                while True:
                    name = pe.szExeFile.lower()
                    if name in av_process_map:
                        detected.add(av_process_map[name])
                    if not kernel32.Process32NextW(snap, ctypes.byref(pe)):
                        break
        finally:
            kernel32.CloseHandle(snap)
        return list(detected)

    def inspect_game_assembly(self):
        candidates = [
            os.path.join(self.game_folder, "GameAssembly.dll"),
            os.path.join(os.getcwd(), "GameAssembly.dll")
        ]
        if self.hooker.pid:
            try:
                h = kernel32.OpenProcess(0x1000, False, self.hooker.pid) # PROCESS_QUERY_LIMITED_INFORMATION
                if h:
                    buf = ctypes.create_unicode_buffer(1024)
                    size = wintypes.DWORD(1024)
                    if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
                        g_dir = os.path.dirname(buf.value)
                        candidates.insert(0, os.path.join(g_dir, "GameAssembly.dll"))
                    kernel32.CloseHandle(h)
            except:
                pass
        for p in candidates:
            if os.path.exists(p):
                try:
                    sz = os.path.getsize(p)
                    mtime = os.path.getmtime(p)
                    return {"found": True, "path": p, "size": sz, "mtime": mtime}
                except:
                    pass
        return {"found": False, "path": None, "size": 0, "mtime": 0}

    def run_diagnostics(self):
        """
        Run comprehensive diagnostic self-checks on system, process, hooks, files, and antivirus.
        Returns a dict with detailed diagnostic items and summary conclusion.
        """
        results = []
        summary_issues = []
        dll_info = self.inspect_game_assembly()

        # 1. Administrator Privileges Check
        is_admin = False
        try:
            is_admin = ctypes.windll.shell32.IsUserAnAdmin() != 0
        except:
            is_admin = False

        if is_admin:
            results.append({
                "category": "运行权限",
                "status": "PASS",
                "icon": "✅",
                "title": "管理员权限正常",
                "detail": "修改器已获得管理员权限，可正常修改游戏。",
                "tip": "权限正常。",
                "action": None
            })
        else:
            results.append({
                "category": "运行权限",
                "status": "INFO",
                "icon": "ℹ️",
                "title": "普通用户权限",
                "detail": "当前以普通权限运行；游戏连接和功能正常时，无需管理员权限。",
                "tip": "仅在出现访问被拒绝或内存读写失败时，尝试以管理员身份重启。",
                "action": "restart_admin"
            })

        # 2. Game Process Connection Check
        connected = bool(self.hooker.h_process)
        pid = self.hooker.pid
        if connected and pid:
            alive = True
            try:
                exit_code = wintypes.DWORD()
                if kernel32.GetExitCodeProcess(self.hooker.h_process, ctypes.byref(exit_code)):
                    if exit_code.value != 259: # STILL_ACTIVE = 259
                        alive = False
            except:
                pass
            
            if alive:
                results.append({
                    "category": "游戏连接",
                    "status": "PASS",
                    "icon": "✅",
                    "title": "游戏连接正常",
                    "detail": "已检测到《Kingdom Two Crowns》正在运行中，通信正常。",
                    "tip": "游戏连接正常。",
                    "action": None
                })
            else:
                results.append({
                    "category": "游戏连接",
                    "status": "FAIL",
                    "icon": "❌",
                    "title": "游戏已退出",
                    "detail": "游戏进程已关闭，修改功能已暂停。",
                    "tip": "重新启动游戏后将自动恢复连接。",
                    "action": None
                })
                summary_issues.append("游戏进程已退出，需重新启动游戏")
        else:
            results.append({
                "category": "游戏连接",
                "status": "WARN",
                "icon": "⚠️",
                "title": "未检测到游戏运行",
                "detail": "尚未检测到游戏。修改功能需在游戏启动后生效。",
                "tip": "请先在 Steam 中启动《Kingdom Two Crowns》。",
                "action": None
            })
            summary_issues.append("未检测到游戏运行（请先启动游戏）")

        # 3. Core Engine & Signature Matching (AOB Scanning)
        core_status_str = self.hooker.get_core_status()
        resolved_count, total_signatures, _ = core_entry_counts(core_status_str)

        rules = binding(self.hooker)
        hud_only = connected and rules.hud_only
        partial_write = connected and rules.write is not None and not rules.classic_writes
        if hud_only or partial_write:
            results.append({
                "category": "功能检测",
                "status": "INFO",
                "icon": "⏸️",
                "title": "HUD 与部分单人功能" if partial_write else "当前构建仅支持 HUD",
                "detail": (self.hooker.fingerprint_report or {}).get('compatibility', {}).get('message', HUD_ONLY_NOTICE),
                "tip": "可在关于页查看本版适配范围。",
                "action": None
            })
        elif not connected or total_signatures is None:
            results.append({
                "category": "功能检测",
                "status": "INFO",
                "icon": "⏸️",
                "title": "游戏功能检测",
                "detail": "等待游戏启动后自动匹配游戏功能。",
                "tip": "启动游戏后将自动完成匹配。",
                "action": None
            })
        elif total_signatures and resolved_count == total_signatures:
            results.append({
                "category": "功能检测",
                "status": "PASS",
                "icon": "✅",
                "title": "游戏功能匹配成功",
                "detail": f"{resolved_count}/{total_signatures} 个在用入口已匹配。",
                "tip": "开启失败时，可查看该功能的最近执行记录。",
                "action": None
            })
        elif resolved_count == 0:
            results.append({
                "category": "功能检测",
                "status": "FAIL",
                "icon": "❌",
                "title": "游戏功能无法匹配",
                "detail": "未能识别游戏内部功能。可能是游戏版本不一致，或游戏仍在黑屏加载中。",
                "tip": "👉 建议：请确认使用 Steam 最新版，并等待游戏进入主界面后再试。",
                "action": "verify_version"
            })
            summary_issues.append("游戏功能未能识别（建议核对游戏版本或等待加载完成）")
        else:
            results.append({
                "category": "功能检测",
                "status": "WARN",
                "icon": "⚠️",
                "title": "部分功能未匹配",
                "detail": "部分功能已识别，个别功能可能因游戏版本差异暂时无法使用。",
                "tip": "建议核对游戏版本是否为最新版。",
                "action": "verify_version"
            })
            summary_issues.append("部分功能未匹配，可能受游戏版本影响")

        # 4. Exact build fingerprint, never infer compatibility from file size.
        fingerprint = getattr(self.hooker, 'fingerprint_report', None) or self.hooker.fingerprint_collector.last_report
        verified = bool(fingerprint and fingerprint['compatibility']['verified'])
        results.append({"category": "版本检测", "status": "PASS" if verified else "WARN",
            "icon": "✅" if verified else "⚠️", "title": "构建指纹已验证" if verified else "构建尚未验证",
            "detail": fingerprint['compatibility']['message'] if fingerprint else "尚未采集游戏指纹。",
            "tip": "可在关于页查看、重新检测或导出报告。", "action": None})
        if not verified: summary_issues.append("构建尚未验证，请在关于页检查指纹报告")

        # 5. Antivirus / Security Software Detection
        found_avs = self.detect_antivirus_software()
        if found_avs:
            av_names = "、".join(found_avs)
            results.append({
                "category": "安全软件",
                "status": "WARN",
                "icon": "⚠️",
                "title": f"检测到正在运行安全软件: {av_names}",
                "detail": f"后台正在运行：{av_names}。部分安全软件可能会静默拦截修改器。",
                "tip": "若开启功能无反应，请在杀毒软件弹窗中允许放行，或加入信任区。",
                "action": "av_guide"
            })
            if resolved_count == total_signatures:
                summary_issues.append(f"后台正在运行 {av_names}，若修改失效请允许放行")
        else:
            results.append({
                "category": "安全软件",
                "status": "PASS",
                "icon": "✅",
                "title": "未检测到安全软件干扰",
                "detail": "未检测到常见杀毒软件拦截，系统环境良好。",
                "tip": "无杀毒软件干扰。",
                "action": None
            })

        return {
            "is_admin": is_admin,
            "connected": connected,
            "pid": pid,
            "core_status": core_status_str,
            "hud_only": hud_only,
            "partial_write": partial_write,
            "resolved_count": resolved_count,
            "total_signatures": total_signatures,
            "found_avs": found_avs,
            "dll_info": dll_info,
            "results": results,
            "summary_issues": summary_issues
        }

    def handle_cheat_failure(self, cheat):
        play_ui(self, 'error')
        """
        Triggered when writing cheat data into game memory fails.
        Logs failure, runs diagnostics, and opens diagnostic troubleshooting window
        unless suppressed by user for this session.
        """
        cheat_name = cheat.get("name", "未命名功能") if isinstance(cheat, dict) else str(cheat)
        hotkey = cheat.get("hotkey_name", "") if isinstance(cheat, dict) else ""
        fail_desc = f"【{cheat_name}】(快捷键 {hotkey})" if hotkey else f"【{cheat_name}】"

        now = time.time()
        if hasattr(self, "_last_diag_popup_time") and (now - self._last_diag_popup_time < 3.0):
            return
        self._last_diag_popup_time = now

        if self.suppress_diagnostic_popup.get():
            return

        self.root.after(50, lambda: self.open_diagnostics_window(auto_triggered_reason=fail_desc))

    def open_diagnostics_window(self, auto_triggered_reason=None):
        from troubleshooting_ui import open_troubleshooting
        return open_troubleshooting(self,auto_triggered_reason)

    def prepare_compatibility_probe(self):
        from compatibility_checks import prepare_probe
        return prepare_probe(self)


    def update_boss_radar_ui(self, status):
        self._advisor_resume_visible()
        if not self.hooker.h_process:
            panel = getattr(getattr(self, '_crownwatch_ui', None), 'pharaoh_panel', None)
            if panel is not None:
                panel.present(None)
        if hasattr(self,'campaign_tick'):
            try:self.campaign_tick(status)
            except Exception:debug_logger.exception('[CAMPAIGN_ARCHIVE] Optional archive update failed')
        if time.monotonic() < getattr(self, '_resize_busy_until', 0):
            return
        if getattr(self, "is_minimized", False):
            return
        if not self.hooker.h_process:
            new_text = "○ 等待连接游戏：启动游戏后将自动开启全岛 Boss 侦测雷达"
            new_fg = "#94A3B8"
        elif time.time() < self.overlay.test_mode_end_time:
            new_text = "🎯 [测试模式] 正在屏幕两侧模拟展示 Boss 突袭指引图标..."
            new_fg = "#FBBF24"
        elif not status:
            new_text = "○ HUD 已关闭，雷达采集已暂停" if not self.boss_hud_enabled.get() else "○ 等待游戏画面或地图数据恢复：当前雷达状态未知"
            new_fg = "#94A3B8"
        elif status.get("breach"):
            b = status["breach"]
            new_text = f"🚨 紧急防线警报：{b['side']}城墙已被攻破推倒！({b['name']} 倒塌失守，距君主 {int(b['dist'])}米)"
            new_fg = "#FF1744"
        else:
            left_b = status.get("bosses_left")
            right_b = status.get("bosses_right")
            onscreen_b = status.get("on_screen_bosses")

            if left_b and right_b:
                l_dist = int(left_b[0]["dist"])
                r_dist = int(right_b[0]["dist"])
                new_text = f"⚠️ 双向夹击警报！左侧({l_dist}m) 与 右侧({r_dist}m) 均有 Boss 突袭！"
                new_fg = "#FF1744"
            elif left_b:
                dist = int(left_b[0]["dist"])
                name = left_b[0]["name"]
                new_text = f"⚠️ 突袭警报：侦测到【{name}】正在从【左侧】进攻！(距君主 {dist} 米)"
                new_fg = "#FF1744"
            elif right_b:
                dist = int(right_b[0]["dist"])
                name = right_b[0]["name"]
                new_text = f"⚠️ 突袭警报：侦测到【{name}】正在从【右侧】进攻！(距君主 {dist} 米)"
                new_fg = "#FF1744"
            elif onscreen_b:
                name = onscreen_b[0]["name"]
                new_text = f"👁️ 目标现身：【{name}】已进入屏幕显示器画面，指引图标已自动隐去！"
                new_fg = "#38BDF8"
            else:
                new_text = "🟢 全岛安全：未侦测到 Boss 进攻威胁 (夜间 Boss 突袭时自动指引)"
                new_fg = "#4ADE80"

        cur_display = (new_text, new_fg)
        if getattr(self, "_last_radar_display", None) != cur_display:
            self._last_radar_display = cur_display
            self.lbl_radar_status.config(text=new_text, fg=new_fg)

    def paint_resource_button(self, cheat_id):
        widget = self.cheat_widgets.get(cheat_id)
        if not widget:
            return
        amount = parse_grant_amount(self.resource_amounts[cheat_id].get())
        pending = getattr(self, '_resource_pending', None)
        caption = '正在领取…' if pending == cheat_id else (
            '数量须为 1–256' if amount is None else f'领取 +{amount}')
        widget['button'].configure(text=caption,
            state='disabled' if pending or amount is None else 'normal',
            fg='#F5DCA7', bg='#30313F', activebackground='#454258', activeforeground='#FFFFFF')

    def update_cheat_ui(self, cheat_id):
        if hasattr(self,'feature_memory'):self.cache_feature_memory()
        if cheat_id in BASIC_FEATURES or cheat_id in BASIC_ACTIONS:
            return self.paint_basic_button(cheat_id)
        widget = self.cheat_widgets.get(cheat_id)
        if not widget:
            return
        btn = widget["button"]
        row = widget["row"]
        cheat = widget.get("cheat") or next((c for c in CHEATS if c["id"] == cheat_id), {})

        if cheat.get("deprecated"):
            btn.config(text="该功能已废弃", state="disabled", bg="#30333F", disabledforeground="#9298A8", cursor="arrow")
            return

        if 'action_currency' in cheat:
            self.paint_resource_button(cheat_id)
            return

        if (cheat_id=='infinite_stamina' and getattr(self.hooker,'h_process',None)
            and getattr(self,'_feature_observed_scope',None)!=self.hooker.scene_identity()):
            btn.configure(text='正在检测实际状态…',state='disabled',fg='#FBBF24',bg='#30313F')
            return
        if cheat_id=='infinite_stamina':btn.configure(state='normal')
        if (cheat_id=='preserve_camps' and getattr(self,'_camp_preference',None)
            and (self._camp_preference.enabled or getattr(self,'_camp_reconcile',False))
            and not self.cheat_states.get(cheat_id,False)):
            btn.configure(text='等待恢复' if self._camp_preference.enabled else '等待核对',fg='#FBBF24',bg='#30313F')
            return
        if cheat_id in getattr(self,'_feature_unknown',set()):
            btn.configure(text='状态未读取',fg='#FBBF24',bg='#30313F')
            return

        if cheat_id == "unlock_debug":
            applied = self.is_debug_console_mod_applied()
            self.cheat_states["unlock_debug"] = applied
            if applied:
                btn.config(
                    text="🟢 底层已解锁 (点击恢复原版)",
                    fg="#4ADE80",
                    bg="#163B2B",
                    activebackground="#1E4D38",
                    activeforeground="#FFFFFF"
                )
                row.config(highlightbackground="#22C55E")
            else:
                btn.config(
                    text="⚪ 启用底层支持 (点击注入)",
                    fg="#94A3B8",
                    bg="#25293B",
                    activebackground="#333852",
                    activeforeground="#FFFFFF"
                )
                row.config(highlightbackground="#2C2E42")
            return

        if cheat_id == "day_night_pause":
            btn.configure(state="normal")
        is_on = self.cheat_states.get(cheat_id, False)
        if is_on:
            btn_txt = cheat.get("btn_on_text", "🟢 已开启")
            btn_bg = cheat.get("btn_on_bg", "#163B2B")
            btn_fg = cheat.get("btn_on_fg", "#4ADE80")
            btn_border = cheat.get("btn_on_border", "#22C55E")
            btn.config(
                text=btn_txt,
                fg=btn_fg,
                bg=btn_bg,
                activebackground=btn_bg,
                activeforeground="#FFFFFF"
            )
            row.config(highlightbackground=btn_border)
        else:
            btn.config(
                text="⚪ 未开启",
                fg="#94A3B8",
                bg="#25293B",
                activebackground="#333852",
                activeforeground="#FFFFFF"
            )
            row.config(highlightbackground="#2C2E42")

    def enable_recommended_tab(self, tab_id="general"):
        if not self.hooker.h_process:
            messagebox.showinfo("游戏未运行", "请先启动游戏，连接成功后即可一键开启！")
            return
        count = 0
        for cheat in CHEATS:
            if cheat.get("tab") == tab_id and cheat.get("recommended", False):
                if not self.cheat_states[cheat["id"]]:
                    self.toggle_cheat(cheat["id"], play_beep=False)
                    count += 1
        play_ui(self, 'confirm')
        tab_names = {"general": "通用与基础辅助", "campaign": "战役模式专区", "challenge": "挑战岛极限专区"}
        self.log(f"已一键开启【{tab_names.get(tab_id, '当前模式')}】所有推荐功能 (共 {count} 项修改)")

    def disable_tab(self, tab_id="general"):
        if not self.hooker.h_process:
            return
        count = 0
        for cheat in CHEATS:
            if cheat.get("tab") == tab_id and self.cheat_states[cheat["id"]]:
                self.toggle_cheat(cheat["id"], play_beep=False)
                count += 1
        play_ui(self, 'disable')
        tab_names = {"general": "通用与基础辅助", "campaign": "战役模式专区", "challenge": "挑战岛极限专区"}
        self.log(f"已全部恢复关闭【{tab_names.get(tab_id, '当前模式')}】功能 (共恢复 {count} 项修改)")

    def is_game_process_running(self):
        """Check if KingdomTwoCrowns.exe process is currently running."""
        if self.hooker and self.hooker.h_process:
            return True
        try:
            res = subprocess.run(
                ["tasklist", "/FI", "IMAGENAME eq KingdomTwoCrowns.exe", "/NH"],
                capture_output=True,
                text=True,
                timeout=3,
                creationflags=0x08000000 if hasattr(subprocess, "CREATE_NO_WINDOW") else 0
            )
            return "KingdomTwoCrowns.exe" in res.stdout
        except Exception:
            debug_logger.exception('[GAME_PROCESS_CHECK_FAILED]')
            return True

    from localization_terms import DEBUG_MENU_TERMS as _DEBUG_MENU_TERMS
    LEVEL0_LOC_TABLE = [(english.encode('utf8'),chinese.encode('utf8')) for english,chinese in _DEBUG_MENU_TERMS]

    def apply_level0_localization_file(self, to_chinese=True):
        if self.is_game_process_running():
            raise RuntimeError('请先退出游戏')
        from disk_integrity import localize_level0
        count=localize_level0(self.level0_path,to_chinese,self.LEVEL0_LOC_TABLE)
        debug_logger.info('[LEVEL0_LOC] enabled=%s changed=%s',to_chinese,count)
        return count

    def is_debug_console_mod_applied(self):
        """Check if the two-stage debug console disk patches are applied on local files."""
        if not hasattr(self, "level0_path") or not hasattr(self, "dll_path"):
            return False
        if not os.path.exists(self.level0_path) or not os.path.exists(self.dll_path):
            return False
        try:
            with open(self.level0_path, "rb") as f:
                f.seek(0x40676)
                lvl_b = f.read(1)
                f.seek(0x4C446)
                lvl_b2 = f.read(1)
            with open(self.dll_path, "rb") as f:
                f.seek(0x009CE6A6)
                ga_b1 = f.read(2)
                f.seek(0x0053DD40)
                ga_b2 = f.read(6)
            return (lvl_b == b"\x01") and (lvl_b2 == b"\x00") and (ga_b1 == b"\xb2\x01") and (ga_b2 == b"\xb8\x02\x00\x00\x00\xc3")
        except Exception:
            return False

    def toggle_debug_console_disk_mod(self):
        if self.is_game_process_running():
            messagebox.showwarning('游戏正在运行','请先保存并退出游戏');return
        from disk_support import toggle_support
        level0,dll=self.level0_path,self.dll_path
        localize=bool(self.cheat_states.get('debug_menu_localize',False))
        def operation():
            return toggle_support(level0,dll,self.LEVEL0_LOC_TABLE,localize,self.is_game_process_running)
        def finish(receipt):
            self.update_cheat_ui('unlock_debug')
            if receipt.get('partial'):
                self.cheat_states['debug_menu_localize']=bool(receipt.get('localization_applied'))
                self.update_cheat_ui('debug_menu_localize')
                self.log(receipt['warning']);messagebox.showwarning('操作未全部完成',receipt['warning']);return
            text='底层支持已启用' if receipt['enabled'] else '已恢复本次修改前的文件'
            self.log(text);messagebox.showinfo('完成',text)
        self._queue_file_job(operation,finish)

    def _queue_file_job(self,operation,finish):
        if getattr(self,'_disk_job',False):
            self.log('文件操作正在处理');return False
        self._disk_job=True
        def done(result):
            self._disk_job=False
            if isinstance(result,BaseException):
                debug_logger.error('[DISK_JOB_FAILED] %s',result,exc_info=(type(result),result,result.__traceback__))
                self.update_cheat_ui('unlock_debug')
                message='未完成操作，详情已记录到排查日志'
                if 'verified recovery metadata' in str(result) or isinstance(result,FileNotFoundError):
                    message='未找到旧版补丁的校验记录，请先验证游戏文件，或核对原文件备份'
                messagebox.showerror('文件操作失败',message);return
            debug_logger.info('[DISK_JOB_COMPLETE] %s',result)
            finish(result)
        try:
            self._workshop_jobs.append((self._workshop_executor.submit(operation),done))
            return True
        except Exception:
            self._disk_job=False;debug_logger.exception('[DISK_JOB_START_FAILED]')
            messagebox.showerror('文件操作失败','无法开始文件操作');return False

    def action_toggle_debug_menu(self):
        """
        Two-stage switch Phase 2: Runtime in-game toggle [F10].
        """
        if not self.is_debug_console_mod_applied():
            debug_logger.info("[DEBUG_MENU_PROMPT] 用户尝试呼出控制台，但尚未注入底层支持。")
            messagebox.showinfo(
                "请先启用底层支持",
                "⚠️ 尚未启用开发者控制台底层支持！\n\n"
                "官方开发者控制台需要先点击左侧【启用底层支持 (点击注入)】激活场景组件支持。\n"
                "请先在游戏关闭时点击该按钮注入底层支持，之后启动游戏即可随时按 F10 呼出！"
            )
            return

        if not self.hooker.h_process:
            debug_logger.warning(f"[{STAGE_GAME_DISCONNECTED}] 尝试呼出开发者控制台，但未连接到游戏进程。")
            messagebox.showinfo("游戏未运行", "游戏尚未运行，请启动游戏并进入战役场景后按 F10 呼出/折叠！")
            return

        debug_logger.info(f"[{STAGE_DEBUG_TOGGLE_TRIGGERED}] 用户请求呼出/折叠开发者控制台 (PID: {self.hooker.pid})")

        ok = self.hooker.toggle_debug_menu(-1)
        if ok:
            debug_logger.info(f"[{STAGE_DEBUG_TOGGLE_SUCCESS}] 成功在 Unity 主线程发送切换指令。")
            def _check_state():
                time.sleep(0.08)
                st = self.hooker.get_debug_menu_state()
                if st == 3:
                    post_ui(self, lambda: self.log("⚙️ 官方开发者菜单：【已呼出/展开】(按 F10 或点击按钮可随时收起)"))
                elif st == 1:
                    post_ui(self, lambda: self.log("⚙️ 官方开发者菜单：【已折叠/收起】(按 F10 或点击按钮可随时呼出)"))
                else:
                    post_ui(self, lambda: self.log("⚙️ 官方开发者菜单：指令已发送至 Unity 主线程！(按 F10 可随时切换)"))
            threading.Thread(target=_check_state, daemon=True).start()
            if self.cheat_states.get("debug_menu_localize", False):
                threading.Thread(target=lambda: self.hooker.localize_debug_menu(True), daemon=True).start()
        else:
            debug_logger.warning(f"[{STAGE_DEBUG_TOGGLE_FAILED}] toggle_debug_menu 正在等待主线程桥接响应...")
            self.log("ℹ️ 开发者控制台唤醒中：若在加载中或主菜单，进入战役后按 F10 即可呼出！")

    def request_resource(self, cheat, play_beep=True):
        if not binding(self.hooker).classic_writes:
            self.log(HUD_ONLY_ACTION)
            return False
        if not memory_allowed(self):
            return False
        if getattr(self, '_resource_pending', None):
            self.log('正在领取，请稍候再点击');return False
        if getattr(self,'_capacity_preparing',False) or getattr(self,'_treasury_preparing',False):
            self.log('钱袋正在切换，请稍候再领取');return False
        if getattr(self,'wallet_mode_pending',lambda:False)():
            self.log('钱袋切换待确认，请先在钱袋模式中读取结果。');return False
        key = cheat['id']
        currency = cheat['action_currency']
        amount = parse_grant_amount(self.resource_amounts[key].get())
        if amount is None:
            self.log('请输入 1–256 的整数作为领取数量')
            return False
        limit_35 = self.resource_limit_35.get()
        if not self.hooker.h_process or not self.hooker.is_gameplay_ready():
            self.log('请先进入可操控的地图');return False
        self.cheat_states[key] = False
        self._resource_pending = key
        for resource_key in self.resource_amounts:
            self.paint_resource_button(resource_key)
        pid=self.hooker.pid
        from capacity_restore import wallet_scope
        ticket=wallet_scope(self.hooker)
        def run():
            if pid!=self.hooker.pid:
                raise WorkshopUnavailable('游戏连接已变化，本次未领取')
            return self.hooker.grant_resource(currency, amount, limit_35=limit_35)
        def finish(result):
            self._resource_pending = None
            for resource_key in self.resource_amounts:
                self.paint_resource_button(resource_key)
            current=wallet_scope(self.hooker)
            if ticket!=current:
                self.log('地图已切换');return
            if isinstance(result,Exception):
                message=str(result)
                if play_beep:play_ui(self, 'error')
                self.log(message);self.overlay.notify_workshop(message,False);return
            debug_logger.info('[RESOURCE_GRANT] pid=%s result=%s',pid,result)
            resource='金币' if result['currency']==0 else '宝石'
            message=f"已领取 {result['amount']} {'枚' if result['currency']==0 else '颗'}{resource}"
            if result['after'] is not None:message+=f"；当前余额 {result['after']}"
            else:message+='；地图已切换，请查看钱袋余额'
            if result['sync']=='deferred':message+='；联机同步待确认'
            self.log(message);self.overlay.notify_workshop(message,True)
            if play_beep:play_ui(self, 'coins_received' if result['currency']==0 else 'gems_received')
        self._workshop_jobs.append((self._workshop_executor.submit(bind_scene_task(self.hooker, run)),finish))
        return True

    def toggle_cheat(self, cheat_id, play_beep=True,diagnostic_origin='user'):
        if cheat_id != 'mouse_pointer' and not binding(self.hooker).supports_write(cheat_id):
            self.log(HUD_ONLY_ACTION)
            return False
        if self.author_write_busy():
            self.log('开发者实机自检正在切换功能，请等这一轮完成。');return False
        if getattr(self,'_memory_busy',False) or getattr(self,'_memory_sampling_paused',False):
            self.log('正在关闭切档前的功能，请稍候');return False
        if not memory_allowed(self):
            return False
        cheat = next((c for c in CHEATS if c["id"] == cheat_id), None)
        if not cheat:
            return

        if cheat.get("deprecated"):
            return False
        record_feature_intent(self.hooker,cheat_id,None if 'action_currency' in cheat or cheat_id in BASIC_ACTIONS else not self.cheat_states.get(cheat_id,False),diagnostic_origin)
        if cheat_id in BASIC_FEATURES:return self.request_basic_feature(cheat_id,audible=play_beep)
        if cheat_id in BASIC_ACTIONS:return self.request_remote_action(cheat_id)
        if cheat_id in ADVANCED_RULE_LABELS:return self.request_advanced_rule(cheat_id,audible=play_beep)
        if getattr(self,'_remote_pending',False) and cheat_id in MONEY_FEATURES:
            self.log('远程交易尚未完成，请稍后再切换钱袋功能');return False
        if cheat_id=='mouse_pointer':
            active=not self.cheat_states.get(cheat_id,False)
            self.cheat_states[cheat_id]=active;self.update_cheat_ui(cheat_id)
            prefs=self._load_user_preferences();prefs['mouse_pointer']=active;self._save_user_preferences(prefs)
            self.log('游戏内鼠标指针已'+('开启' if active else '关闭'))
            self.overlay.notify_workshop('游戏内鼠标指针：'+('已开启' if active else '已关闭'),active)
            if play_beep:play_ui(self, 'enable' if active else 'disable')
            if not active:self.mouse_pointer.hide()
            return True
        if 'action_currency' in cheat:
            return self.request_resource(cheat, play_beep)
        if cheat_id == "day_night_pause":
            return self.workshop_action("暂停昼夜交替", "DIR_DAY_NIGHT_TOGGLE", audible=play_beep)

        if getattr(self, '_resource_pending', None) and (cheat_id=='wallet_capacity' or cheat_id in CAPACITY_CONFLICTS):
            self.log('资源正在领取，请完成后再切换钱袋功能');return False
        if getattr(self,'_capacity_preparing',False) and (cheat_id=='wallet_capacity' or cheat_id in CAPACITY_CONFLICTS):
            self.log('钱袋正在切换，请稍候');return False
        if getattr(self,'_treasury_preparing',False) and (cheat_id=='wallet_capacity' or cheat_id in CAPACITY_CONFLICTS):
            self.log('国库正在切换，请稍候');return False
        if ((cheat_id=='wallet_capacity' or cheat_id in CAPACITY_CONFLICTS) and
                getattr(self,'wallet_mode_pending',lambda:False)()):
            self.log('钱袋切换待确认，请先在钱袋模式中读取结果。');return False
        if (cheat_id in ('wallet_capacity','treasury_link') and binding(self.hooker).native_layout==3
                and not getattr(self,'_capacity_followup',None)):
            # Preserve the original free-spend follow-up through the existing dispatcher.
            if self.cheat_states.get('free_spend'):
                if not self.toggle_cheat('free_spend',play_beep=False,diagnostic_origin='mutual_exclusion'):
                    return False
            return self.request_wallet_mode(cheat_id, audible=play_beep)
        if not self.cheat_states.get(cheat_id) and cheat_id in CAPACITY_CONFLICTS and self.cheat_states.get('wallet_capacity'):
            self._capacity_followup=(cheat_id,play_beep,diagnostic_origin)
            if not self.toggle_cheat('wallet_capacity',play_beep=False,diagnostic_origin='mutual_exclusion'):
                self._capacity_followup=None
                self.log('容量模式仍在使用，这项资源功能未开启');return False
            return True
        if cheat_id=='wallet_capacity' and not self.cheat_states.get(cheat_id):
            if not self.hooker.h_process:
                self.log('请先启动游戏并进入地图');return False
            for key in CAPACITY_CONFLICTS:
                if self.cheat_states.get(key) and not self.toggle_cheat(key,play_beep=False,diagnostic_origin='mutual_exclusion'):
                    self.log('冲突的资源功能未能关闭，扩容未开启');return False
            self._capacity_preparing=True
            self.cheat_widgets[cheat_id]['button'].configure(state='disabled',text='正在检测钱袋…')
            pid=self.hooker.pid
            from capacity_restore import wallet_scope
            ticket=wallet_scope(self.hooker)
            def finish(result):
                self._capacity_preparing=False
                self.cheat_widgets['wallet_capacity']['button'].configure(state='normal')
                current=wallet_scope(self.hooker)
                active=ticket[:2]==current[:2] and bool(self.hooker.core.Core_GetCheat(26))
                if ticket[:2]==current[:2]:
                    self.cheat_states['wallet_capacity']=active;self.update_cheat_ui('wallet_capacity')
                if ticket!=current:
                    self.log('地图已切换');return
                message='容量无限已开启，拾取增加余额、消费正常扣款。' if active else str(result)
                self.log(message);self.overlay.notify_workshop(message,active)
                if play_beep:play_ui(self, 'enable' if active else 'error')
            self._workshop_jobs.append((self._workshop_executor.submit(bind_scene_task(self.hooker, self.hooker.prepare_wallet_capacity)),finish))
            return True

        if cheat_id=='wallet_capacity' and self.cheat_states.get(cheat_id):
            self._capacity_preparing=True
            self.cheat_widgets[cheat_id]['button'].configure(state='disabled',text='正在恢复钱袋…')
            pid=self.hooker.pid
            from capacity_restore import wallet_scope
            ticket=wallet_scope(self.hooker)
            def finish(result):
                self._capacity_preparing=False
                self.cheat_widgets['wallet_capacity']['button'].configure(state='normal')
                current=wallet_scope(self.hooker)
                active=ticket[:2]==current[:2] and bool(self.hooker.core.Core_GetCheat(26))
                if ticket[:2]==current[:2]:
                    self.cheat_states['wallet_capacity']=active;self.update_cheat_ui('wallet_capacity')
                if ticket!=current:
                    self._capacity_followup=None;self.log('地图已切换');return
                if isinstance(result,Exception):message=str(result)
                else:
                    stored=result.get('stored',0)
                    message=f'已恢复普通钱袋 · {stored} 枚金币存入国库' if stored else '已恢复普通钱袋'
                self.log(message);self.overlay.notify_workshop(message,not active)
                if play_beep:play_ui(self, 'error' if active or isinstance(result, Exception) else 'disable')
                followup=getattr(self,'_capacity_followup',None);self._capacity_followup=None
                if followup and not active and not isinstance(result,Exception):
                    self.toggle_cheat(followup[0],play_beep=followup[1],diagnostic_origin=followup[2])
            self._workshop_jobs.append((self._workshop_executor.submit(bind_scene_task(self.hooker,self.hooker.close_wallet_capacity)),finish))
            return True

        if cheat_id == "unlock_debug":
            return self.toggle_debug_console_disk_mod()

        if cheat_id == 'debug_menu_localize':
            new_state=not self.cheat_states.get(cheat_id,False)
            if getattr(self,'_disk_job',False):
                self.log('文件操作正在处理');return False
            def commit(count):
                self.cheat_states[cheat_id]=new_state;self.update_cheat_ui(cheat_id)
                self.log('菜单汉化'+('已开启' if new_state else '已关闭')+' · '+str(count)+'处')
                if play_beep:play_toggle(self,new_state)
            if self.is_debug_console_mod_applied() and not self.is_game_process_running():
                return self._queue_file_job(lambda:self.apply_level0_localization_file(new_state),commit)
            if self.hooker.h_process:
                return self._queue_file_job(lambda:self.hooker.localize_debug_menu(new_state),commit)
            commit(0)
            return True

        if cheat_id == 'treasury_link' and not self.cheat_states.get(cheat_id):
            if getattr(self, '_treasury_preparing', False):
                return False
            self._treasury_preparing = True
            self.cheat_widgets['treasury_link']['button'].configure(state='disabled',text='正在检测国库…')
            self.log('正在检测当前地图的税官和国库…')
            pid = self.hooker.pid
            from capacity_restore import wallet_scope
            ticket=wallet_scope(self.hooker)
            def finish(result):
                self._treasury_preparing = False
                self.cheat_widgets['treasury_link']['button'].configure(state='normal')
                self.update_cheat_ui('treasury_link')
                if isinstance(result, Exception) or ticket!=wallet_scope(self.hooker):
                    self.log('连接变化，国库互通未开启，请重试')
                    return
                ok, message = result
                if not ok:
                    self.log(message)
                    self.overlay.notify_workshop(message, False)
                    if play_beep:play_ui(self, 'error')
                    return
                for key in TREASURY_CONFLICTS:
                    if self.cheat_states.get(key):
                        self.toggle_cheat(key, play_beep=False,diagnostic_origin='mutual_exclusion')
                if any(self.cheat_states.get(key) for key in TREASURY_CONFLICTS):
                    self.log('冲突的金币功能未能关闭，国库互通未开启')
                    return
                if self.hooker.set_cheat(25, True):
                    self.cheat_states['treasury_link'] = True
                    self.update_cheat_ui('treasury_link')
                    self.log(message)
                    self.overlay.notify_workshop('国库互通已开启；冲突的金币功能已关闭', True)
                    if play_beep:play_ui(self, 'enable')
            self._workshop_jobs.append((self._workshop_executor.submit(bind_scene_task(self.hooker, self.hooker.prepare_treasury_link)),finish))
            return True
        if cheat_id in TREASURY_CONFLICTS and not self.cheat_states.get(cheat_id) and self.cheat_states.get('treasury_link'):
            if not self.hooker.set_cheat(25, False):
                self.log('国库互通未能关闭，此金币功能未开启')
                return False
            self.cheat_states['treasury_link'] = False
            self.update_cheat_ui('treasury_link')
            self.log('已关闭国库互通，避免金币功能重复入账')

        if cheat_id=='infinite_stamina':
            actual=native_stamina(self.hooker)
            if actual is not None:
                self.cheat_states[cheat_id]=bool(actual or self.hooker.core.Core_GetCheat(1))
        current_state = self.cheat_states[cheat_id]
        if cheat_id == 'super_build' and self.hooker.h_process:
            current_state = bool(self.hooker.core.Core_GetCheat(7))
        new_state = not current_state

        if not self.hooker.h_process:
            messagebox.showinfo("游戏未运行", "游戏尚未运行！\n请先启动《Kingdom Two Crowns》，修改器将自动检测并连接。")
            return

        # Apply or Restore in Memory via Native Protected Core Engine
        if cheat_id == 'mount_skill_no_cd' and new_state and not self.cheat_states.get('infinite_stamina'):
            if not self.toggle_cheat('infinite_stamina', play_beep=False,diagnostic_origin='mutual_exclusion'):
                self.log('无限体力未能开启，坐骑特技连用未开启')
                return False
        if cheat_id == 'infinite_stamina' and not new_state and self.cheat_states.get('mount_skill_no_cd'):
            if not self.toggle_cheat('mount_skill_no_cd', play_beep=False,diagnostic_origin='mutual_exclusion'):
                self.log('坐骑特技连用未能关闭，无限体力仍保持开启')
                return False
        success = self.hooker.set_cheat(cheat["cheat_id"], new_state)
        if success:
            self.cheat_states[cheat_id] = new_state
            if cheat_id == 'super_build' and new_state:
                self._workshop_states['BUILD_ALL_AUTO'] = False
                self.paint_workshop_switch('BUILD_ALL_AUTO')
            debug_logger.info(f"[CHEAT_ACTION] id={cheat_id}, name={cheat['name']}, state={new_state}, pid={self.hooker.pid}")
            if cheat_id == 'mount_skill_no_cd' and new_state:
                self.log('坐骑特技免冷却已开启，并联动无限体力；攻击动作仍需完成。关闭此功能后可单独关闭 F2。')
            if cheat_id == "companion_anti_steal":
                self.cheat_states["campaign_dog_protect"] = new_state
                self.update_cheat_ui("campaign_dog_protect")
            elif cheat_id == "campaign_dog_protect":
                self.cheat_states["companion_anti_steal"] = new_state
                self.update_cheat_ui("companion_anti_steal")
            elif cheat_id == "invulnerable_walls":
                self.log('城墙保护：'+('已开启' if new_state else '已关闭'))
            elif cheat_id == "infinite_stamina":
                self.hooker.reset_steed_stamina(new_state)
                if not new_state:
                    self.log("🐎 坐骑体力已恢复正常消耗：奔跑将自然消耗耐力并触发疲劳气喘")
            if cheat_id in ('campaign_dog_protect','companion_anti_steal','hermit_protect'):
                self.hooker.maintain_custom_cheats(dict(self.cheat_states))
            self.update_cheat_ui(cheat_id)
            if cheat_id == 'treasury_link':
                self.overlay.notify_workshop('国库互通已关闭，恢复原有存取方式', False)
            state_str = "【已开启】" if new_state else "【已关闭】"
            self.log(f"快捷键 [{cheat['hotkey_name']}] 触发：{cheat['name']} -> {state_str}")
            self.overlay.notify_workshop(f"{cheat['name']}：{'已开启' if new_state else '已关闭'}",new_state)
            if play_beep:
                play_ui(self, 'enable' if new_state else 'disable')
            return True
        else:
            debug_logger.error(f"[CHEAT_FAILED] id={cheat_id}, name={cheat['name']}, pid={self.hooker.pid}")
            execution = getattr(self.hooker, '_feature_execution', {}).get(str(cheat['cheat_id']), {})
            message = execution.get('failure_message')
            self.log(message or f"修改失败：无法向进程写入数据 (PID: {self.hooker.pid})")
            self.handle_cheat_failure(cheat)
            return False

    def open_log_directory(self):
        try:
            if not os.path.exists(_LOG_DIR):
                os.makedirs(_LOG_DIR, exist_ok=True)
            os.startfile(_LOG_DIR)
        except Exception as e:
            messagebox.showerror("打开失败", f"无法打开日志目录: {e}")

    def collect_diagnostic_report(self, file_hashes=None, compatibility=None):
        """
        Generate a comprehensive, structured system diagnostic and troubleshooting report.
        Can be copied to clipboard by players and sent to the author for debugging.
        """
        lines = []
        lines.append("=" * 80)
        lines.append("Crownwatch - 综合运行诊断与故障排查报告")
        lines.append(f"报告生成时间: {time.strftime('%Y-%m-%d %H:%M:%S')}")
        lines.append(f"修改器版本: v{APP_DISPLAY_VERSION} / {BUILD_ID} (独立单机辅助)")
        lines.append(f"本次运行编号: {SESSION_ID}")
        lines.append(f"HUD 扫描耗时: {getattr(self.hooker, '_hud_scan_ms', 0):.2f} ms; 内存读取次数: {getattr(self.hooker, '_hud_read_count', None)}")
        lines.append('HUD 绘制方式 '+ ' / '.join(getattr(self.overlay,'_hud_backend',('off','not_started'))))
        lines.append(f"游戏窗口: {getattr(self, '_hud_window_state', None)}; 功能状态: {self.cheat_states}")
        lines.append('运行架构: '+json.dumps(cached_engine_report(self),ensure_ascii=False))
        diary=getattr(self.hooker,'_runtime_diagnostics',None)
        if diary:lines.append('缓存运行证据: '+json.dumps(diary.export(details=True),ensure_ascii=False))
        try:
            from diagnostic_environment import collect_environment
            lines.append('设备与资源概况: '+json.dumps(collect_environment(),ensure_ascii=False))
        except Exception as error:lines.append('设备概况暂不可用: '+type(error).__name__)
        lines.append("=" * 80)

        # 1. 系统与运行环境
        is_admin = False
        try:
            is_admin = bool(ctypes.windll.shell32.IsUserAnAdmin())
        except Exception:
            pass

        lines.append("\n[1. 系统与运行环境]")
        lines.append(f"- 操作系统: {platform.platform()} ({platform.machine()})")
        lines.append(f"- Windows 构建版本: {platform.version()}")
        lines.append(f"- Python 运行环境: {platform.python_implementation()} {platform.python_version()} ({'64-bit' if sys.maxsize > 2**32 else '32-bit'})")
        lines.append(f"- 程序打包状态: {'PyInstaller 独立打包程序' if getattr(sys, 'frozen', False) else 'Python 源码解释运行'}")
        lines.append(f"- 管理员权限状态: {'✅ 已获取管理员权限 (完全访问)' if is_admin else '⚠️ 普通用户权限 (如遇内存读写失败请尝试以管理员身份运行)'}")
        lines.append(f"- 程序所在目录: {os.getcwd()}")
        lines.append(f"- 用户配置存储路径: {self._get_user_preferences_path()}")
        if compatibility is not None:
            lines.append('\n[基础兼容性]')
            lines.append(json.dumps(compatibility, ensure_ascii=False, indent=2))

        # 2. 游戏客户端与本地文件状态
        lines.append("\n[2. 游戏客户端与本地文件检测]")
        detected_ver = getattr(self, "detected_game_version", None)
        if not detected_ver and hasattr(self, "detect_game_version"):
            detected_ver = self.detect_game_version()
        lines.append(f"- 检测到的游戏版本: {detected_ver or '尚未检测到 (需启动游戏)'}")
        fingerprint = getattr(self.hooker, 'fingerprint_report', None) or self.hooker.fingerprint_collector.last_report
        if fingerprint:
            lines.append("- 游戏构建指纹: " + json.dumps(fingerprint, ensure_ascii=False))

        for row in file_hashes or ():
            label=row['title']+' ('+row['path']+')'
            if row['status']=='ok':
                lines.append(f"- {label}: {row['size']:,} 字节 | SHA256: {row['sha256']}")
            else:lines.append('- '+label+': '+row['status'])
        if file_hashes is None:lines.append('- 文件指纹：尚未采集')

        mod_applied = self.is_debug_console_mod_applied()
        lines.append(f"- 控制台底层支持注入状态: {'🟢 已注入就绪 (level0 + GameAssembly.dll 已优化)' if mod_applied else '⚪ 未检测到本工具的控制台补丁'}")

        # 3. 游戏进程与内存挂钩状态
        lines.append("\n[3. 游戏进程与内存挂钩状态]")
        if self.hooker and self.hooker.h_process:
            lines.append(f"- 游戏进程连接: ✅ 已连接 (PID: {self.hooker.pid})")
            lines.append(f"- 模块基址 (Module Base): 0x{self.hooker.module_base:X}" if self.hooker.module_base else "- 模块基址: 未获取")
            core_st = self.hooker.get_core_status() if hasattr(self.hooker, "get_core_status") else "N/A"
            lines.append(f"- 核心挂钩诊断状态: {core_st}")
            try:
                in_play = self.hooker.is_game_in_play()
                lines.append(f"- 战役场景就绪 (InPlay): {'✅ 已进入战役场景' if in_play else '⏳ 正在加载场景或处于主菜单'}")
            except Exception:
                pass
        else:
            lines.append("- 游戏进程连接: ❌ 未运行或未连接")

        if hasattr(self.hooker,'native_error_events'):
            lines.append('原生核心最近事件: '+json.dumps(self.hooker.native_error_events(),ensure_ascii=False))
        lines.append('日志存储: '+('文件' if _logging_state.storage_available else '内存缓冲区'))
        if _logging_state.storage_errors:lines.append('日志目录尝试: '+str(_logging_state.storage_errors))

        # 4. 当前功能与修改状态汇总
        lines.append("\n[4. 修改器功能开启状态汇总]")
        active_cheats = []
        for c in CHEATS:
            if self.cheat_states.get(c["id"], False):
                active_cheats.append(f"{c['name']} [{c.get('hotkey_name', '')}]")
        if active_cheats:
            lines.append("- 已开启功能列表: " + ", ".join(active_cheats))
        else:
            lines.append("- 已开启功能列表: (全部关闭)")
        lines.append(f"- 君主坐骑速度: {self.monarch_speed.get():.1f}x")
        lines.append(f"- NPC村民速度: {self.npc_speed.get():.1f}x")
        lines.append(f"- 主HUD血条显示: {'开启' if self.boss_hud_enabled.get() else '关闭'}")
        lines.append(f"- 战术雷达: {'开启' if self.boss_radar_enabled.get() else '关闭'}")

        # 5. 最近运行日志 (最近 60 行)
        lines.append("\n[5. 最近运行日志 (debug.log 尾部摘录)]")
        if os.path.exists(_LOG_FILE):
            try:
                with open(_LOG_FILE, "rb") as f:
                    f.seek(max(0,os.fstat(f.fileno()).st_size-512*1024))
                    log_lines = f.read(512*1024).decode('utf-8',errors='replace').splitlines(keepends=True)
                tail = log_lines[-60:] if len(log_lines) > 60 else log_lines
                lines.append("".join(tail).rstrip())
            except Exception as e:
                lines.append(f"读取日志失败: {e}")
        else:
            lines.append("(日志文件尚未生成)")

        lines.append("\n" + "=" * 80)
        lines.append("【排查提示】若遇到任何功能未生效或异常闪退，可将本报告直接发送给作者。感谢支持！")
        lines.append("=" * 80)
        from feedback import redact
        return redact("\n".join(lines),(self.game_folder,os.environ.get('USERPROFILE'),str(data_directory())))

    def copy_diagnostic_report_to_clipboard(self, parent=None):
        if getattr(self,'_diagnostic_job',False):return
        from diagnostic_files import collect_file_hashes
        from compatibility_checks import submit_report
        folder=self.game_folder;core_path=getattr(getattr(self.hooker,'core',None),'_name',None)
        probe = self.prepare_compatibility_probe()
        self._diagnostic_job=True
        def work():
            compatibility, _ = probe()
            return collect_file_hashes(folder, core_path), compatibility
        def finish(result):
            self._diagnostic_job=False
            if isinstance(result,BaseException):
                debug_logger.error('[DIAGNOSTIC_FILES_FAILED] %s',result,
                    exc_info=(type(result),result,result.__traceback__))
                messagebox.showerror('复制失败','报告未完成，详情已记录到日志',parent=parent or self.root);return
            try:
                report=self.collect_diagnostic_report(*result)
                self.root.clipboard_clear();self.root.clipboard_append(report)
                messagebox.showinfo('排查报告已复制','排查报告已复制',parent=parent or self.root)
            except Exception:
                debug_logger.exception('[DIAGNOSTIC_REPORT_FAILED]')
                messagebox.showerror('复制失败','无法复制排查报告',parent=parent or self.root)
        try:self._workshop_jobs.append((submit_report(work),finish))
        except Exception:
            self._diagnostic_job=False;debug_logger.exception('[DIAGNOSTIC_JOB_START_FAILED]')

    def show_debug_log_window(self):
        from crownwatch_ui.window_registry import new_page, when_opened
        win = new_page(self.root)
        win.title("📋 全局运行诊断与故障排查日志 (logs/debug.log)")
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        tw = min(820, sw - 60)
        th = min(580, sh - 70)
        rx = self.root.winfo_rootx()
        ry = self.root.winfo_rooty()
        rw = self.root.winfo_width() or 740
        rh = self.root.winfo_height() or 800
        tx = max(10, rx + (rw - tw) // 2)
        ty = max(10, ry + (rh - th) // 2)
        win.geometry(f"{tw}x{th}+{tx}+{ty}")
        win.minsize(640, 420)
        win.configure(bg="#12131A")
        win.attributes("-topmost", True)
        win.transient(self.root)

        from crownwatch_ui.modal_shell import Shell, Panel
        from crownwatch_ui.layout import VIOLET
        shell = Shell(win, '运行诊断与故障排查日志', VIOLET, 'book')
        btn_box = shell.actions

        # Quick Status Strip
        stat_strip = tk.Frame(shell.navigation, bg="#161824", padx=14, pady=5)
        stat_strip.pack(fill="x")

        is_adm = False
        try:
            is_adm = bool(ctypes.windll.shell32.IsUserAnAdmin())
        except Exception:
            pass

        game_txt = f"🟢 游戏已连接 (PID: {self.hooker.pid})" if self.hooker.h_process else "⚪ 游戏未运行"
        game_fg = "#4ADE80" if self.hooker.h_process else "#94A3B8"
        mod_txt = "🟢 控制台底层已注入" if self.is_debug_console_mod_applied() else "⚪ 控制台原版未改动"
        mod_fg = "#4ADE80" if self.is_debug_console_mod_applied() else "#94A3B8"
        adm_txt = "🛡️ 管理员" if is_adm else "👤 普通权限"

        tk.Label(stat_strip, text=game_txt, font=("Microsoft YaHei UI", 8, "bold"), fg=game_fg, bg="#161824").pack(side="left", padx=(0, 12))
        tk.Label(stat_strip, text=mod_txt, font=("Microsoft YaHei UI", 8, "bold"), fg=mod_fg, bg="#161824").pack(side="left", padx=(0, 12))
        tk.Label(stat_strip, text=adm_txt, font=("Microsoft YaHei UI", 8), fg="#94A3B8", bg="#161824").pack(side="left")

        log_panel = Panel(shell.body, '最近运行日志', VIOLET, 'book')
        log_panel.pack(fill='both', expand=True)
        txt_frame = log_panel.content

        log_text = tk.Text(
            txt_frame,
            bg="#0F1117",
            fg="#E2E8F0",
            insertbackground="#FFFFFF",
            font=("Consolas", 9),
            wrap="word",
            padx=10,
            pady=8,
            relief="flat",
            highlightthickness=1,
            highlightbackground="#2C2E42"
        )
        scroll = ttk.Scrollbar(txt_frame, orient="vertical", command=log_text.yview)
        log_text.configure(yscrollcommand=scroll.set)
        log_text.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

        def _refresh():
            log_text.delete("1.0", tk.END)
            if os.path.exists(_LOG_FILE):
                try:
                    from logging_setup import read_log_tail
                    log_text.insert('1.0',read_log_tail(_LOG_FILE))
                    log_text.see(tk.END)
                except Exception as e:
                    log_text.insert("1.0", f"读取日志出错: {e}")
            else:
                log_text.insert('1.0','\n'.join(_logging_state.memory_records))

        def _copy_report():
            self.copy_diagnostic_report_to_clipboard(parent=win)

        def _copy_raw():
            try:
                win.clipboard_clear()
                win.clipboard_append(__import__('feedback').redact(log_text.get('1.0',tk.END),(self.game_folder,os.environ.get('USERPROFILE'),str(data_directory()))))
                messagebox.showinfo("复制成功", "原始诊断日志已复制到系统剪贴板！", parent=win)
            except Exception:
                pass

        def _open_dir():
            try:
                self.open_log_directory()
            except Exception as e:
                messagebox.showerror("打开失败", f"无法打开日志目录: {e}", parent=win)

        def _clear():
            try:
                from logging_setup import clear_owned_log
                clear_owned_log(debug_logger,_LOG_FILE)
                _refresh()
            except Exception:
                pass

        desktop_button(
            btn_box, text="🔄 刷新", font=("Microsoft YaHei UI", 8, "bold"),
            fg="#38BDF8", bg="#1E2A4A", activebackground="#2A3B66", activeforeground="#FFFFFF",
            relief="flat", padx=8, pady=3, cursor="hand2", command=_refresh
        ).pack(side="left", padx=3)

        desktop_button(
            btn_box, text="📑 复制排查报告", font=("Microsoft YaHei UI", 8, "bold"),
            fg="#4ADE80", bg="#143A2A", activebackground="#1E4D38", activeforeground="#FFFFFF",
            relief="flat", padx=8, pady=3, cursor="hand2", command=_copy_report
        ).pack(side="left", padx=3)

        desktop_button(
            btn_box, text="📋 复制原始日志", font=("Microsoft YaHei UI", 8),
            fg="#CBD5E1", bg="#25293B", activebackground="#333852", activeforeground="#FFFFFF",
            relief="flat", padx=8, pady=3, cursor="hand2", command=_copy_raw
        ).pack(side="left", padx=3)

        desktop_button(
            btn_box, text="📁 打开目录", font=("Microsoft YaHei UI", 8, "bold"),
            fg="#A78BFA", bg="#261E38", activebackground="#3A2A56", activeforeground="#FFFFFF",
            relief="flat", padx=8, pady=3, cursor="hand2", command=_open_dir
        ).pack(side="left", padx=3)

        desktop_button(
            btn_box, text="🧹 清空", font=("Microsoft YaHei UI", 8),
            fg="#F87171", bg="#3B1818", activebackground="#522020", activeforeground="#FFFFFF",
            relief="flat", padx=8, pady=3, cursor="hand2", command=_clear
        ).pack(side="left", padx=3)

        when_opened(win,_refresh)

    def enable_recommended(self):
        if not self.hooker.h_process:
            messagebox.showinfo("游戏未运行", "请先启动游戏，连接成功后即可一键开启！")
            return
        count = 0
        for cheat in CHEATS:
            if cheat.get("recommended", False):
                if not self.cheat_states[cheat["id"]]:
                    self.toggle_cheat(cheat["id"], play_beep=False)
                    count += 1
        play_ui(self, 'confirm')
        self.log(f"已一键开启所有推荐功能 (共 {count} 项修改)")

    def disable_all(self):
        if not self.hooker.h_process:
            return
        count = 0
        for cheat in CHEATS:
            if self.cheat_states[cheat["id"]]:
                self.toggle_cheat(cheat["id"], play_beep=False)
                count += 1
        play_ui(self, 'disable')
        self.log(f"已全部恢复关闭 (共恢复 {count} 项修改)")

    def reconcile_new_process(self,generation):
        if generation!=getattr(self.hooker,'_process_generation',0):return
        if hasattr(self,'feature_memory'):
            transition=getattr(self,'_memory_transition_identity',None)
            identity=getattr(self.hooker,'_process_identity',None)
            if transition is not None and transition==identity and getattr(self,'_memory_waiting_entry',False):
                self._memory_transition_identity=None
                self._memory_sampling_paused=False
                return
            self._memory_transition_identity=None
            old_key=getattr(self,'_memory_current_key',None)
            cached=getattr(self,'_memory_cached_snapshot',None)
            if old_key and cached and getattr(self,'_memory_cached_key',None)==old_key:
                self._memory_record(cached);self._memory_persist()
            self._memory_restore_generation=getattr(self,'_memory_restore_generation',0)+1
            self._memory_restore_queue=[];self._memory_restore_basic_pending=None
            self._memory_restore_active=False;self._memory_unapplied=None
            self._memory_current=None;self._memory_current_key=None;self._memory_ready=False
            if hasattr(self,'monarch_speed'):self._memory_reset_speed_display()
            self._memory_waiting_entry=False;self._memory_busy=False
            self._memory_choice=None;self._memory_guard_pending=False
            deferred=tuple(getattr(self,'_memory_deferred_switches',()))
            if deferred:
                orphaned=list(getattr(self,'_memory_orphaned_switches',()))
                orphaned.append((getattr(self,'_memory_deferred_identity',None),deferred))
                self._memory_orphaned_switches=orphaned[-32:]
                self.log('上一游戏进程的原生开关尚未确认；不会向当前进程自动写入，请手动核对。')
            self._memory_deferred_switches=[];self._memory_deferred_identity=None
            self._memory_sailing=False;self._memory_source_key=None;self._memory_old_snapshot=None
            dialog=getattr(self,'_memory_dialog',None)
            if dialog is not None and dialog.winfo_exists():dialog.destroy()
            self._memory_dialog=None;self._memory_pointer_override=False
        # Disk/language preferences, cursor and the camp whitelist have their
        # own lifetime. Game-owned toggles need fresh observations/profile replay.
        keep={'unlock_debug','debug_menu_localize','mouse_pointer','preserve_camps'}
        for cheat in CHEATS:
            code=cheat['id']
            if code not in keep and self.cheat_states.get(code):
                self.cheat_states[code]=False;self.update_cheat_ui(code)
        for code in getattr(self,'_workshop_states',{}):
            self._workshop_states[code]=None
        self._memory_sampling_paused=False

    def process_monitor_loop(self):
        while self.running and self._memory_workers_active:
            if getattr(self,'_memory_sampling_paused',False):
                time.sleep(.1);continue
            try:
                was_connected = bool(self.hooker.h_process)
                old_generation = getattr(self.hooker, '_process_generation', 0)
                is_connected = self.hooker.attach()

                if is_connected and (not was_connected or old_generation != getattr(self.hooker, '_process_generation', 0)):
                    # Newly connected
                    ver = self.detect_game_version()
                    self.detected_game_version = ver
                    post_ui(self, lambda v=ver: self.update_ui_status(True, self.hooker.pid, self.hooker.module_base, v))
                    if ver:
                        post_ui(self, lambda v=ver: self.log(f"检测到游戏已运行！已自动连接 (Steam 官方版 v{v} | PID: {self.hooker.pid})"))
                        post_ui(self, lambda v=ver: self.check_game_version_compatibility(v))
                    else:
                        post_ui(self, lambda: self.log(f"检测到游戏已运行！已自动连接 (PID: {self.hooker.pid})"))
                    post_ui(self, self.sync_all_hud_options)
                    post_ui(self, lambda: play_ui(self, 'connect'))
                    self._memory_sampling_paused=True
                    generation=getattr(self.hooker,'_process_generation',0)
                    post_ui(self,lambda generation=generation:self.reconcile_new_process(generation))

                elif not is_connected and was_connected:
                    if hasattr(self,'feature_memory') and self._memory_current and (self.feature_memory.data['guard'] or self.feature_memory.data['enabled']):
                        self._memory_sampling_paused=True
                        post_ui(self,self.memory_leave)
                    # Disconnected - immediately hide overlay and clear status
                    self._latest_hud_status = None
                    self.detected_game_version = None
                    self._version_warned = False
                    if self.overlay:
                        post_ui(self, self.overlay.hide)
                    post_ui(self, lambda: self.update_ui_status(False))
                    post_ui(self, lambda: self.log(connection_notice(self.hooker)))
                    if not getattr(self,'_memory_sampling_paused',False):
                        for cid in self.cheat_states:
                            if cid in ('unlock_debug','debug_menu_localize','mouse_pointer','preserve_camps'):continue
                            self.cheat_states[cid] = False
                            post_ui(self, lambda c=cid: self.update_cheat_ui(c))
                elif not is_connected:
                    post_ui(self, lambda: self.update_ui_status(False))
                else:
                    if getattr(self.hooker, '_rewind_arrival', None) is not None:
                        from calendar_rewind import synchronize_arrival
                        synchronize_arrival(self.hooker)
                    self.hooker.poll_workshop_pin()
            except Exception:
                record_exception(self.hooker,debug_logger,'CONNECTION_MONITOR_FAILED')

            time.sleep(1.0)

    def _overlay_render_tick(self):
        # A window/capture failure must not cancel future draws or mode changes.
        if not self.running or not memory_allowed(self): return
        delay=50
        try:
            delay=self._render_overlay_frame()
        except Exception:
            now=time.monotonic()
            if now>=getattr(self,'_hud_error_log_due',0):
                debug_logger.exception('[HUD_FRAME_FAILED] Drawing will retry')
                self._hud_error_log_due=now+5
            self._hud_last_signature=None
        finally:
            if self.running:
                self.root.after(delay,self._overlay_render_tick)

    def _hud_surface_state(self, now):
        foreground = user32.GetForegroundWindow()
        rect = getattr(self, '_hud_window_state', None)
        if (rect is None or foreground != getattr(self, '_hud_foreground', None)
                or now >= getattr(self, '_hud_window_check_due', 0)):
            rect = self._hud_window_state = self.hooker.get_game_window_rect()
            self._hud_foreground = foreground
            self._hud_window_check_due = now + .05
            self._hud_trainer_foreground = None
            if rect[0] and foreground and foreground != rect[0] and hud_foreground_owned(user32,foreground,rect[0]):
                self._hud_trainer_foreground = foreground
            pointer = getattr(self, 'mouse_pointer', None)
            if pointer is not None:
                pointer.configure(self.cheat_states.get('mouse_pointer', False), rect[0])
        auxiliary = self._hud_trainer_foreground
        game_window = rect[0]
        visible = bool(game_window and (not foreground or foreground in (game_window, auxiliary)))
        self.overlay.set_hud_focus(auxiliary, visible)
        self._hud_sampling_visible = visible
        self._hud_active_windows = game_window, auxiliary
        # In-game search focus does not change the HUD's visual identity.
        state = visible, rect
        changed = state != getattr(self, '_hud_visibility_context', None)
        self._hud_visibility_context = state
        return visible, changed

    def _render_overlay_frame(self):
        if not self.running or not memory_allowed(self):
            return 50
        started = time.perf_counter()
        now = time.monotonic()
        visible, window_changed = self._hud_surface_state(now)
        testing = time.time() < self.overlay.test_mode_end_time
        launcher=getattr(self,'hud_launcher',None)
        search_hotspot=getattr(self,'_map_search_hotspot',None)
        if not visible and not testing:
            if launcher is not None:launcher.hide()
            if search_hotspot is not None:search_hotspot.hide()
            if not self.hooker.h_process and self.overlay.last_rect is not None:
                self.overlay.hide()
            else:
                self.overlay.suspend_display()
            return 35
        locator_dirty = getattr(self,'_map_locator_dirty',False)
        ui = getattr(self,'_crownwatch_ui',None)
        work = getattr(ui,'idle_work',None)
        desktop_input = (getattr(self,'_hud_trainer_foreground',None) or
                         now < getattr(self,'_hud_passive_ui_until',0.))
        if (not (testing or window_changed or locator_dirty)
                and desktop_input and work is not None and work.busy()):
            # Both renderers leave Tcl/Tk to desktop input, layout and paint.
            # The independent native presenter keeps the submitted frame live.
            return 32
        self._hud_options = {
            'hud': render_variable(self, 'boss_hud_enabled'), 'boss': render_variable(self, 'boss_bar_enabled') or render_variable(self, 'boss_radar_enabled'),
            'payment_hint':render_variable(self, 'payment_hint'),
            'hermit_hint':render_variable(self, 'hermit_hint'),
            'upgrade_hint':render_variable(self, 'upgrade_hint'),
            'upgrade_cleared_only':render_variable(self, 'upgrade_cleared_only'),
            'building_hide':bool(getattr(getattr(self,'building_card_options',None),'hide_on_interact',False)),
            'wall_cards':'garrison' in getattr(getattr(self,'building_card_options',None),'fields',()),
            'greed': render_variable(self, 'greed_bar_enabled'), 'citizens': render_variable(self, 'citizen_bar_enabled'),
            'structures': render_variable(self, 'structure_bar_enabled'), 'stats': render_variable(self, 'stats_hud_enabled'),
            'information': getattr(self.overlay,'information_enabled',False),
            'information_background':getattr(self.overlay,'information_background',True),
            'management_text_background':getattr(self.overlay,'management_text_background',True),
            'facility_text_background':getattr(self.overlay,'facility_text_background',True),
            'stamina': render_variable(self, 'stamina_bar_enabled'),
            'map_master': getattr(self.overlay,'map_master_enabled',True),
            'minimap': getattr(self.overlay,'map_master_enabled',True) and render_variable(self, 'minimap_enabled'), 'clock': render_variable(self, 'clock_enabled'),
            'map_mode': getattr(self.overlay,'minimap_mode','panorama'),
            'map_zoom': getattr(self.overlay,'minimap_zoom',1.0),
            'map_icon_layout': getattr(self.overlay,'minimap_icon_layout','classic'),
            'map_icon_pack': getattr(self.overlay,'minimap_icon_pack','builtin'),
            'map_workers': getattr(self.overlay,'minimap_workers',False),
            'map_farmers': getattr(self.overlay,'minimap_farmers',False),
            'map_enemies': getattr(self.overlay,'minimap_enemies',True),
            'map_background': getattr(self.overlay,'minimap_background',True),
            'map_label_background': getattr(self.overlay,'minimap_label_background',True),
            'map_zero_level': getattr(self.overlay,'minimap_zero_level',True),
            'map_trees': getattr(self.overlay,'minimap_trees',True),
            'map_categories': getattr(self.overlay,'minimap_categories',tuple(MAP_CATEGORIES)),
            'map_levels': getattr(self.overlay,'minimap_levels',True),
            'map_wall_health': getattr(self.overlay,'minimap_wall_health',True),
            'map_fog': getattr(self.overlay,'minimap_fog',False),
            'map_auto_fold': getattr(self.overlay,'minimap_auto_fold',False),
            'advisor_enemy_types':getattr(self.overlay,'advisor_enemy_types',False),
            'advisor_frontline':getattr(self,'_advisor_options',{}).get('frontline',False),
            'advisor':tuple(getattr(self,'_advisor_options',{}).items()),
            'rate': render_variable(self, 'hud_refresh_rate'),
        }
        automatic=bool(render_variable(self, 'hud_refresh_auto'))
        clock=getattr(self.overlay,'motion_clock',None)
        if automatic and clock:
            rect=getattr(self,'_hud_window_state',None)
            self._hud_options['rate']=clock.monitor_rate(rect[0] if rect else None,now)
        self._hud_options['refresh_auto']=automatic
        caption=getattr(self,'_hud_rate_caption',None)
        if caption is not None:
            mode=getattr(self.overlay,'_hud_backend',(None,None))[0] if self._hud_options['hud'] else None
            key=automatic,self._hud_options['rate'],mode,current_language()
            if getattr(self, '_hud_rate_text', None) != key:
                self._hud_rate_text = key
                text=(tr('自动')+' · ' if automatic else '')+str(self._hud_options['rate'])+' Hz'
                badge={'legacy':'兼容绘制','native':'原生绘制','waiting':'正在准备原生绘制'}.get(mode)
                if badge:
                    text+=' · '+tr(badge)
                caption.set(text)
        if not (testing or window_changed or getattr(self,'_map_locator_dirty',False)) and now < getattr(self, '_resize_busy_until', 0):
            return 50
        source_status = getattr(self, '_latest_hud_status', None)
        status = source_status
        menu_reader=getattr(self,'_hud_menu_visibility',None)
        menu_hidden=bool(menu_reader and menu_reader.read(self.hooker,render_variable(self, 'hud_hide_on_menu'),now))
        if menu_hidden!=getattr(self,'_hud_pause_hidden',False):
            self._hud_pause_hidden=menu_hidden;self._hud_last_signature=None
            self._hud_content_due=0.;self._hud_next_static_draw=0.
        if menu_hidden:
            if launcher is not None:launcher.hide()
            if search_hotspot is not None:search_hotspot.hide()
            self.overlay.hide()
            clock=getattr(self.overlay,'motion_clock',None)
            if clock:clock.set_active(False)
            return 50
        if status and self._hud_options['hud'] and getattr(self,'_hud_sampling_visible',True):
            status=refresh_projection(self.hooker,status)
        navigation=(status or {}).get('navigation')
        pan=getattr(self.overlay,'map_pan',None) if self._hud_options['map_master'] else None
        pan_center=pan.value(navigation) if pan else None
        popup=getattr(self.overlay,'map_popup',None) if self._hud_options['map_master'] else None
        if popup and getattr(self,'_hud_window_state',None):
            point=wintypes.POINT()
            if user32.GetCursorPos(ctypes.byref(point)):
                rect=self._hud_window_state;self.map_popup_pointer(point.x-rect[1],point.y-rect[2])
                popup=self.overlay.map_popup
        if popup and (time.monotonic()>=popup['until'] or not navigation or popup['scope']!=navigation.get('_scope')):
            popup=self.overlay.map_popup=None
        rest=getattr(self.overlay,'map_rest',None) if self._hud_options['map_master'] else None
        search_open=getattr(self,'_advisor_search',None) is not None
        folded=rest.update(navigation,(status or {}).get('views',()),self._hud_options['map_auto_fold'],
            bool(search_open or popup or pan_center is not None or getattr(self.overlay,'garrison_card',None)),now) if rest else False
        self.overlay.minimap_collapsed=folded
        if folded:popup=self.overlay.map_popup=None
        map_enabled=bool(navigation and navigation.get('bounds') and self._hud_options['hud']
                         and self._hud_options['minimap'] and not folded and not testing
                         and hasattr(self.overlay,'refresh_map_motion'))
        map_motion=map_enabled and bool(getattr(self.overlay,'_map_draw_context',None))
        focus=getattr(self.overlay,'advisor_focus',None)
        if focus and (now>=focus[2] or (navigation and focus[1]!=navigation.get('_scope'))):
            self.overlay.advisor_focus=focus=None
        quick_signature = (tuple(self.cheat_states.items()), self.applied_monarch_speed,
            self.applied_npc_speed, tuple(self._hud_options.items()), self.overlay.hotkey_deck_enabled, getattr(getattr(self.overlay,'hud_layout',None),'revision',0),
            self.overlay.merge_bars_enabled, self.overlay.workshop_notice_active(),
            getattr(self.overlay,'workshop_notice',None),None if map_enabled else pan_center,folded,
            focus,
            repr(getattr(self.overlay,'advisor_frontline',{})),
            repr(getattr(self.overlay,'advisor_wave_events',{})),
            getattr(self.overlay,'campaign_hud_revision',0),
            repr({key:popup.get(key) for key in ('targets','anchor','scope','page')} if popup else None))
        controls_changed = quick_signature != getattr(self, '_hud_quick_signature', None)
        camera_signature = tuple((v.get('_camera_native'),v['cam_x'],v['cam_w']) for v in (status or {}).get('views',()))
        previous_camera=getattr(self,'_hud_camera_signature',None)
        projection_pending = bool((status or {}).get('_projection_pending'))
        process = ((status or {}).get('_projection_process'), (status or {}).get('_projection_scene'), projection_pending)
        native_layout = getattr(self.overlay,'_native_layout_active',False)
        window_pixels = (getattr(self,'_hud_window_state',None) or (None,0,0,1920,1080))[3]
        discontinuity=(previous_camera is not None and (len(previous_camera)!=len(camera_signature) or
            any(a[0]!=b[0] or abs(a[1]-b[1])>b[2]/3
                or (not compatible_camera_span(a[2],b[2],window_pixels) if native_layout
                    else abs(a[2]-b[2])>1e-6)
                for a,b in zip(previous_camera,camera_signature)))) or process!=getattr(self,'_hud_projection_process',process)
        self._hud_projection_process=process
        # QPC for frame deadlines: this Python build uses 15.6ms GetTickCount64
        # for monotonic(), too coarse for the game monitor at 180Hz. Lifecycle
        # and persisted feature timers above retain their existing clock domain.
        content_due = started >= getattr(self, '_hud_content_due', 0)-.0001 or controls_changed or discontinuity
        # Real-scene maps show each camera's viewport. Keep that map overlay at
        # the selected content rate even when only a camera drifts/recenters.
        map_projection=camera_signature if (navigation and self._hud_options['minimap'] and
            self._hud_options['map_mode']=='real' and self._hud_options['map_background'] and not folded
            and not map_enabled) else None
        terrain_signature=tuple(v.get('_terrain_band') for v in (status or {}).get('views',()))
        vertical_change=terrain_signature!=getattr(self,'_hud_terrain_signature',None)
        self._hud_terrain_signature=terrain_signature
        signature = getattr(self, '_hud_last_signature', None)
        if content_due:
            # The scanner publishes a finished dictionary once per pass.
            # Faster camera ticks reuse its content key without keeping an older snapshot alive.
            visible_source = source_status if status is not None else None
            revision = visible_source.get('_hud_snapshot_revision') if visible_source else None
            if (revision is None or revision != getattr(self, '_hud_signed_revision', None)
                    or map_enabled!=getattr(self,'_hud_signed_map_mode',None)):
                self._hud_signed_revision = revision
                self._hud_signed_map_mode=map_enabled
                if map_enabled and visible_source and visible_source.get('navigation'):
                    visible_source=dict(visible_source,navigation={
                        k:v for k,v in visible_source['navigation'].items() if k not in MOVING_FIELDS})
                self._hud_world_signature = visual_signature(visible_source)
            signature = self._hud_world_signature, quick_signature, map_projection
        locator_dirty = getattr(self,'_map_locator_dirty',False)
        changed = discontinuity or locator_dirty or (content_due and signature != getattr(self, '_hud_last_signature', None))
        camera_changed = camera_signature != previous_camera or vertical_change
        if discontinuity or not self._hud_options['hud']:
            self._hud_pan_until=0.
        elif previous_camera and camera_changed and not projection_pending:
            self._hud_pan_until=started+.12
        if (camera_changed or content_due) and not changed and self._hud_options['hud']:
            needs_layout = getattr(self.overlay, 'viewport_needs_layout', None)
            changed = bool(needs_layout and needs_layout(status, buildings_only=not content_due))
        self._hud_camera_signature = camera_signature
        if changed or camera_changed:
            self._hud_last_change = started
        animated = bool(status and (status.get('bosses_left') or status.get('bosses_right') or status.get('breach')))
        animated = animated or not self.overlay.integrity_ok or time.time() < self.overlay.test_mode_end_time
        active = changed or camera_changed or animated or started-getattr(self, '_hud_last_change', started) < .7
        self._hud_motion_active = active
        changed = changed or window_changed
        if changed:
            active = True
            self._hud_last_change = started
            self._hud_motion_active = True
        painted = False
        draw_started = None
        if changed or (animated and content_due) or started >= getattr(self, '_hud_next_static_draw', 0):
            draw_started = time.perf_counter()
            self.overlay.update_overlay(status, cheat_states=self.cheat_states,
                monarch_speed=self.applied_monarch_speed, npc_speed=self.applied_npc_speed)
            if locator_dirty and self.overlay.is_visible:
                self._map_locator_dirty = False
            painted = True
            self._hud_last_signature = signature
            self._hud_quick_signature = quick_signature
            self._hud_next_static_draw = started + 1.0
        # Content drawing may have taken several milliseconds. Move only the
        # existing world bars to the latest camera immediately before painting.
        # This path also runs between content frames, without a new entity scan,
        # label layout, map rendering or a new visual_signature of all entities.
        followed = False
        if status and not projection_pending and self._hud_options['hud'] and getattr(self,'_hud_sampling_visible',True) and hasattr(self.overlay,'follow_projection'):
            if not painted:
                followed = self.overlay.follow_projection(status)
                if followed is None and camera_changed and self.overlay.has_world_bars():
                    # A long pan can exhaust the origin with unchanged HP and text.
                    draw_started = time.perf_counter()
                    self.overlay.update_overlay(status, cheat_states=self.cheat_states,
                        monarch_speed=self.applied_monarch_speed, npc_speed=self.applied_npc_speed)
                    painted = True
            if painted:
                latest = refresh_projection(self.hooker, source_status)
                if latest is not None and latest.get('_projection_pending'):
                    # The native presenter verifies the camera at commit time
                    # and withholds world sprites when its own sample expires.
                    # Preserve its prepared frame and fixed HUD through a gap
                    # in the Python camera read. Canvas still needs a fixed-only frame.
                    if not getattr(self.overlay, '_native_layout_active', False):
                        self.overlay.update_overlay(latest, cheat_states=self.cheat_states,
                            monarch_speed=self.applied_monarch_speed, npc_speed=self.applied_npc_speed)
                        self._hud_last_signature = None
                    followed = False
                elif latest is not None:
                    current_views=status.get('views',())
                    final_views=latest.get('views',())
                    # The last read can cross the visibility edge while a
                    # content frame is being built. Rebase before submission
                    # instead of sliding a card that has already left view.
                    layout_needed=getattr(self.overlay,'viewport_needs_layout',None)
                    geometry_changed=any(
                        (not compatible_camera_span(a['cam_w'],b['cam_w'],window_pixels)
                         if getattr(self.overlay,'_native_layout_active',False) else a['cam_w']!=b['cam_w'])
                        for a,b in zip(current_views,final_views))
                    same_scope=(len(current_views)==len(final_views) and
                                status.get('_projection_process')==latest.get('_projection_process') and
                                status.get('_projection_scene')==latest.get('_projection_scene') and
                                all(a.get('_camera_native')==b.get('_camera_native')
                                    for a,b in zip(current_views,final_views)))
                    crossed=latest is not status and layout_needed and layout_needed(latest,buildings_only=True)
                    native_follow = (same_scope and not geometry_changed and
                                     getattr(self.overlay, '_native_layout_active', False) and
                                     all(abs(a['cam_x']-b['cam_x']) < a['cam_w']/3
                                         for a,b in zip(current_views,final_views)))
                    if crossed and native_follow:
                        # The native presenter clips outgoing cards against its live
                        # camera. Queue the arriving edge for the next content frame
                        # instead of discarding the layout and drawing it twice.
                        self._hud_next_static_draw = 0.
                    if same_scope and (geometry_changed or (crossed and not native_follow)):
                        self.overlay.update_overlay(latest, cheat_states=self.cheat_states,
                            monarch_speed=self.applied_monarch_speed, npc_speed=self.applied_npc_speed)
                        self._hud_camera_signature=tuple(
                            (v.get('_camera_native'),v['cam_x'],v['cam_w']) for v in final_views)
                        if geometry_changed:
                            self._hud_last_signature=None
                        followed=False
                    else:
                        followed = self.overlay.follow_projection(latest)
                if latest is None or (followed is None and self.overlay.has_world_bars()):
                    # A camera or scene replaced during layout invalidates that frame.
                    self.overlay.hide()
                    self._hud_last_signature = None
                    self._hud_next_static_draw = 0.
                    painted = False
                    followed = False
        if (painted or followed) and hasattr(self.overlay,'present'):
            self.overlay.present()
        map_painted=False
        map_rate=min(60,self._hud_options['rate'])
        if map_motion and not projection_pending:
            map_due=getattr(self,'_map_motion_due',0.)
            if started>=map_due-.001:
                map_started=time.perf_counter()
                if not painted:
                    map_painted=self.overlay.refresh_map_motion(status,map_started,pan_center)
                tick=1./map_rate
                map_finished=time.perf_counter()
                # Keep a small gap after expensive frames without skipping an
                # entire display interval while the partially painted HUD waits.
                gap=max(.001,(map_finished-map_started)*.25) if map_painted else .001
                self._map_motion_due=max(started+tick if started-map_due>tick else map_due+tick,
                                         map_finished+gap)
                if map_painted:
                    self._last_map_draw_ms=(map_finished-map_started)*1000
                    self._hud_last_change=started
                    active=self._hud_motion_active=True
        else:
            self._map_motion_due=0.
        if launcher is not None:
            mount=getattr(self.overlay,'_launcher_mount',None)
            launcher.sync(getattr(self,'_hud_window_state',None),getattr(self,'_hud_foreground',None),
                          bool(visible and not testing and status and self._hud_options['hud'] and mount is not None
                               and self.overlay.is_visible and getattr(self.hooker,'h_process',0)),
                          mount,getattr(self,'current_theme','medieval'))
        if search_hotspot is not None:
            panel=getattr(self,'_advisor_search_hwnd',None) if search_open else None
            if (self.overlay.is_visible and not testing and navigation and
                    self._hud_options['hud'] and self._hud_options['minimap']):
                search_hotspot.sync(self._hud_window_state,self._hud_foreground,
                                    input_frame(self.overlay).canvas,navigation.get('_scope'),
                                     above=getattr(self.overlay,'_hud_input_surface',None),panel=panel)
            else:search_hotspot.hide()
            pointer=getattr(self,'mouse_pointer',None)
            if pointer is not None:
                pointer.set_input(panel,search_hotspot.window_for(self._hud_window_state[0]))
        draw_cost = getattr(self, '_hud_draw_cost', 0.)
        if draw_started is not None:
            finished = time.perf_counter()
            cost_bound = .045 if getattr(self.overlay,'_native_layout_active',False) else .025
            draw_cost = min(cost_bound, max(finished - draw_started, draw_cost * .85))
            self._hud_draw_cost = draw_cost
        period = content_period(self._hud_options['rate'], draw_cost,
                                started<getattr(self,'_hud_pan_until',0.),
                                native=getattr(self.overlay,'_native_layout_active',False))
        if content_due or draw_started is not None:
            deadline = getattr(self, '_hud_content_due', 0.)
            next_content = (started if controls_changed or started-deadline > period else deadline) + period
            if draw_started is not None:
                next_content = max(next_content, draw_started + period, finished + .002)
            self._hud_content_due = next_content
        target = self._hud_options['rate']
        clock = getattr(self.overlay,'motion_clock',None)
        if clock:
            following = bool(active and getattr(self,'_hud_sampling_visible',False) and
                             (self.overlay.has_world_bars() or map_motion))
            clock.set_active(following)
            if getattr(self.overlay,'_native_layout_active',False):
                target=min(target,60)
            elif following:
                rect=getattr(self,'_hud_window_state',None)
                target=max(target,clock.monitor_rate(rect[0] if rect else None,now))
        delay = 1000 / max(1, target) if active else 50
        elapsed = (time.perf_counter()-started)*1000
        content_limit = round(1 / period)
        self._diagnostic_last_render=(elapsed,target,content_limit,painted,bool(followed),now)
        if now >= getattr(self, '_hud_perf_due', 0):
            self._hud_perf_due = now + 15
            debug_logger.info('[HUD_PERF] tick_ms=%.2f scan_ms=%.2f window=%s active=%s follow_limit=%s content_limit=%s backend=%s toggles=%s',
                elapsed, getattr(self.hooker, '_hud_scan_ms', 0), getattr(self, '_hud_window_state', None),
                active, target, content_limit, getattr(self.overlay,'_hud_backend',('off','not_started'))[0],self.cheat_states)
        if clock and active:
            finished=time.perf_counter()
            delay=clock.delay(target,started,finished)
            if map_motion and not projection_pending:
                delay=min(delay,max(1,round((self._map_motion_due-finished)*1000)))
            return delay
        return max(2,int(delay-elapsed))

    def radar_monitor_loop(self):
        next_maintenance = next_context = next_ui = 0.0
        while self.running and self._memory_workers_active:
            frame_started = time.perf_counter()
            started = time.monotonic()
            try:
                options = getattr(self, '_hud_options', {})
                sampling_visible = getattr(self, '_hud_sampling_visible', True)
                active_windows = getattr(self, '_hud_active_windows', ())
                if sampling_visible and active_windows:
                    foreground = user32.GetForegroundWindow()
                    sampling_visible = not foreground or foreground in active_windows
                map_master=getattr(self.overlay,'map_master_enabled',True)
                if not map_master:
                    options=dict(options,map_master=False,minimap=False,information=False)
                    suspend_map_backend(self)
                else:self._map_backend_suspended=False
                ready = bool(self.hooker.h_process and self.hooker.module_base and self.hooker.is_gameplay_ready())
                classic_writes = binding(self.hooker).classic_writes
                if classic_writes:
                    self.sample_camp_preference(ready,started)
                sampled = not hasattr(self,'feature_memory') or self.memory_sample(ready,started)
                plugins = getattr(self.hooker, 'gameplay_plugins', None)
                if classic_writes and plugins is not None and plugins.wanted(started):
                    prior = plugins.state, plugins.lease
                    self.hooker.tick_gameplay_plugins(ready and sampled, started)
                    notify = getattr(self, '_paint_gameplay_plugins', None)
                    if notify is not None and prior != (plugins.state, plugins.lease):
                        post_ui(self, notify)
                if not sampled:
                    record_runtime_sample(self,False,None,started)
                    time.sleep(.1);continue
                self.hooker.audit_wallet(ready=ready)
                if not ready and getattr(self,'_protected_scene_was_ready',False):
                    self.hooker.clear_scene_caches('map_unloaded')
                    self.hooker.core.Core_SetProtectedPickups(None,0)
                self._protected_scene_was_ready = ready
                status = None
                if not classic_writes and not binding(self.hooker).hud_only and started >= next_maintenance:
                    self.hooker.core.Core_MaintainHooks()
                    next_maintenance = started + 0.5
                if ready:
                    if classic_writes and started >= next_maintenance:
                        if any(self.cheat_states.get(key) for key in ('invulnerable_walls', 'free_spend','wallet_capacity')) or self.applied_monarch_speed != 1.0 or self.applied_npc_speed != 1.0:
                            self.hooker.core.Core_MaintainHooks()
                        self.hooker.maintain_custom_cheats(dict(self.cheat_states))
                        from capacity_returns import maintain_capacity_returns
                        maintain_capacity_returns(self.hooker,dict(self.cheat_states),started)
                        if getattr(self.hooker,'_wallet_travel_guard',False):
                            from wallet_transit import poll_travel_guard
                            try:
                                with self.hooker._workshop_lock:travel_state=poll_travel_guard(self.hooker,started)
                                if travel_state is not None:
                                    def paint_travel(active=travel_state):
                                        self.cheat_states['wallet_capacity']=active;self.update_cheat_ui('wallet_capacity')
                                        message='跨岛钱袋保护：余额过多，暂保容量' if active else '跨岛钱袋保护结束，已恢复普通钱袋'
                                        if message!=getattr(self,'_wallet_travel_message',None):
                                            self._wallet_travel_message=message;self.log(message);self.overlay.notify_workshop(message,True)
                                    post_ui(self,paint_travel)
                            except WorkshopUnavailable:pass
                        if self.cheat_states.get('treasury_link'):
                            with self.hooker._workshop_lock:
                                link = getattr(self.hooker, '_treasury_link', None)
                                if link:
                                    try:
                                        result = link.tick(self.hooker._get_workshop_runtime(),dict(self.cheat_states))
                                    except WorkshopUnavailable as error:
                                        result = None
                                        link.status = str(error)
                                    if link.status != getattr(self, '_treasury_status_seen', None):
                                        self._treasury_status_seen = link.status
                                        post_ui(self, lambda message=link.status:self.log('🏦 '+message))
                                        if link.overflow_blocked:
                                            post_ui(self,lambda message=link.status:self.overlay.notify_workshop(message,False))
                                    if result:
                                        debug_logger.info('[TREASURY_TRANSFER] bank_before=%s deposited=%s withdrawn=%s',*result)
                        next_maintenance = started + .1
                    if options.get('hud', True) and sampling_visible and not getattr(self,'_hud_pause_hidden',False):
                        self.hooker._hud_scan_budget_ms=1000/min(options.get('rate',60),60) if getattr(self,'_hud_motion_active',True) else 100.
                        status = self.hooker.get_boss_status(
                            scan_boss=options.get('boss', True), scan_greed=options.get('greed', True),
                            scan_citizens=options.get('citizens', True), scan_structures=True,
                            scan_stats=options.get('stats', True) or options.get('information',False), scan_stamina=options.get('stamina', True),
                            smart_throttle=False)
                        if status and options.get('information',False) and getattr(self.overlay,'map_master_enabled',True):
                            information=getattr(self.hooker,'_kingdom_information',None)
                            if information is None:information=self.hooker._kingdom_information=KingdomInfoSnapshot()
                            status['kingdom_information']=information.read_game(self.hooker)
                        elif getattr(self.hooker,'_kingdom_information',None):
                            self.hooker._kingdom_information.clear();self.hooker._kingdom_information=None
                    elif self.cheat_states.get('wallet_capacity'):
                        status={'wallet_balances':self.hooker.capacity_balances()}
                    if status and options.get('hud',True) and sampling_visible and not getattr(self,'_hud_pause_hidden',False):
                        if not map_master or not getattr(self.overlay,'map_master_enabled',True):
                            clock_only(self,status,options,MapClockSnapshot)
                        else:
                            if options.get('minimap', True) or options.get('clock', True) or options.get('information',False):
                                navigation = getattr(self.hooker, '_navigation', None)
                                if navigation is None:
                                    navigation = self.hooker._navigation = MapClockSnapshot(self.hooker)
                                    navigation.exploration=MapExploration(data_directory()/'map_exploration.json')
                                navigation.advisor_types=getattr(self.overlay,'advisor_enemy_types',False)
                                navigation.scan_budget_ms=.8
                                managers = self.hooker.get_managers_inst()
                                unit_options=({'show_workers':bool(options.get('map_workers')), 'show_farmers':bool(options.get('map_farmers'))}
                                    if options.get('minimap',True) and (options.get('map_workers') or options.get('map_farmers')) else {})
                                status['navigation'] = navigation.read(managers,self.hooker.read_ptr(managers+0x58),
                                    options.get('minimap',True) or options.get('information',False),options.get('clock',True),options.get('map_enemies',True),**unit_options)
                                nav = status.get('navigation')
                                if nav:
                                    ruler=next((view.get('player_x') for view in status.get('views',())
                                                if view.get('player')==1),None)
                                    if options.get('minimap',True) and ruler is not None and math.isfinite(ruler):
                                        stamp=time.perf_counter()
                                        times=dict(nav.get('_position_times',{}),player=stamp)
                                        nav=status['navigation']=dict(nav,player_x=ruler,_position_times=times)
                                    exploration=getattr(navigation,'exploration',None)
                                    if exploration:
                                        identity=getattr(getattr(self,'_save_identity_reader',None),'latest',None)
                                        nav=exploration.observe(nav,status.get('views',()),identity.get('key') if identity else None)
                                        status['navigation']=nav
                                        pending=exploration.prepare_write(started)
                                        if pending:self._workshop_executor.submit(exploration.write_prepared,*pending)
                                    nav['front_walls'] = status.get('front_walls', {})
                                    if getattr(navigation,'advisor_types',False) and options.get('map_enemies',True):
                                        nav['enemy_types']=getattr(navigation,'enemy_types',())
                                if getattr(self.overlay,'map_master_enabled',True) and options.get('minimap') and options.get('map_mode') == 'real' and options.get('map_background',True) and nav:
                                    if not hasattr(self,'_scene_atlas'):
                                        self._scene_atlas = WorldSceneAtlas()
                                    capture_views=status.get('views',())
                                    layout=tuple((v['player'],v['rect']) for v in capture_views)
                                    turn=self._scene_atlas.capture_turn if self._scene_atlas.scope==nav.get('_scope') and self._scene_atlas.layout==layout else 0
                                    capture_view=capture_views[turn%len(capture_views)] if capture_views else None
                                    capture_player=capture_view['player'] if capture_view else 1
                                    def scene_projection(player=capture_player):
                                        scene=self.hooker.scene_identity()
                                        if not scene: return None
                                        views=read_views(self.hooker,scene[0],scene[1],scene[2],False)
                                        view=next((v for v in views if v['player']==player),None)
                                        if not view:return None
                                        return (scene,view['cam_x'],view['cam_w'],view['rect'])
                                    viewport=capture_view['rect'] if capture_view else (0.,0.,1.,1.)
                                    cx,cw=(capture_view['cam_x'],capture_view['cam_w']) if capture_view else (status.get('cam_x'),status.get('cam_w'))
                                    self._scene_atlas.update(nav.get('_scope'),nav.get('bounds'),cx,cw,self.hooker.pid,scene_projection,viewport,layout)
                                    nav = dict(nav,cam_x=status.get('cam_x'),cam_w=status.get('cam_w'),**self._scene_atlas.snapshot())
                                    status['navigation'] = nav
                if not ready and getattr(self,'_scene_atlas',None) and self._scene_atlas.scope is not None:
                    self._scene_atlas.reset(None)
                if status:
                    if options.get('advisor_frontline') and options.get('hud',True) and sampling_visible and not getattr(self,'_hud_pause_hidden',False):
                        from advisor_reader import frontline_enemy_snapshot
                        status['_advisor_enemy_positions']=frontline_enemy_snapshot(self.hooker,status,True,
                            bool(options.get('map_master',True) and options.get('minimap',True) and options.get('map_enemies',True)))
                    elif getattr(self.hooker,'_advisor_front_enemies',None) is not None:
                        self.hooker._advisor_front_enemies=None
                    motion=getattr(self.hooker,'_map_enemy_motion',None)
                    motion_scope=(self.hooker.pid,self.hooker.module_base,getattr(self.hooker,'_process_generation',0),getattr(self.hooker,'_scene_generation',0))
                    if options.get('advisor_frontline') and motion and tuple(motion.get('scope',()))[:4]==motion_scope:
                        status['_advisor_enemy_motion']=motion
                    facts=getattr(self,'_advisor_facts',{})
                    scope=facts.get('scope')
                    if scope and scope[:3]==(self.hooker.pid,getattr(self.hooker,'_process_generation',0),getattr(self.hooker,'_scene_generation',0)):
                        if getattr(self,'_hud_options',{}).get('wall_cards'):
                            status['wall_card_garrisons']=facts.get('wall_card_garrisons',{})
                        status['advisor']={'skills':facts.get('skills',{}) if getattr(self.overlay,'advisor_skills',False) else {}}
                        advisor_options=getattr(self,'_advisor_options',{})
                        if advisor_options.get('facilities') and options.get('map_master',True) and options.get('minimap',True):
                            status['advisor']['facility_stock']=facts.get('facility_stock',())
                        if advisor_options.get('construction') or advisor_options.get('construction_list'):
                            progress=tuple(dict(uid=r['target'][0],name=r['name'],x=r['x'],
                                _building=r.get('identity'),**r['construction'])
                                for r in facts.get('facilities',()) if r.get('construction') and r['construction']['percent']<100)
                            if advisor_options.get('construction'):status['advisor']['construction']=progress
                            if advisor_options.get('construction_list'):status['advisor']['construction_list']=progress
                from context_hud import ContextCues, active_upgrade_cues
                cues=getattr(self,'_context_cues',None)
                if status:
                    for key in ('payment_cues','hermit_cues','_upgrade_candidates','upgrade_cues','building_occlusion','ridge_farms'):
                        status.pop(key,None)
                cues_active=bool(status and options.get('hud',True) and sampling_visible and not getattr(self,'_hud_pause_hidden',False))
                hide_buildings=bool(options.get('building_hide') and (options.get('hermit_hint') or
                    options.get('upgrade_hint') or options.get('wall_cards') or ((status or {}).get('advisor') or {}).get('construction')))
                if cues_active and (options.get('payment_hint') or options.get('hermit_hint') or options.get('upgrade_hint') or hide_buildings):
                    if cues is None:cues=self._context_cues=ContextCues()
                    self.hooker._context_treasury_enabled=bool(self.cheat_states.get('treasury_link'))
                    status.update(cues.read(self.hooker,status,options.get('payment_hint',False),options.get('hermit_hint',False),
                        bool(self.cheat_states.get('free_spend')),upgrade=options.get('upgrade_hint',False),hide=hide_buildings))
                    facts=getattr(self,'_advisor_facts',{})
                    scope=facts.get('scope')
                    if options.get('upgrade_hint') and scope and scope[:3]==(self.hooker.pid,getattr(self.hooker,'_process_generation',0),getattr(self.hooker,'_scene_generation',0)):
                        status['upgrade_cues']=active_upgrade_cues(
                            status,facts,time.monotonic(),options.get('upgrade_cleared_only',True))
                elif cues is not None:cues.clear()
                if status:
                    self._hud_snapshot_revision = getattr(self, '_hud_snapshot_revision', 0) + 1
                    status['_hud_snapshot_revision'] = self._hud_snapshot_revision
                self._latest_hud_status = status
                record_runtime_sample(self,ready,status,started)
                if self.hooker.h_process and started >= next_context:
                    context = self.hooker.detect_game_context()
                    post_ui(self, lambda c=context: self.sync_game_context_ui(c),latest='game_context')
                    next_context = started + .5
                if started >= next_ui:
                    post_ui(self, lambda value=status: self.update_boss_radar_ui(value),latest='hud_status')
                    next_ui = started + .2
                if (not ready or not options.get('hud', True) or not sampling_visible
                        or getattr(self, '_hud_trainer_foreground', None)):
                    interval = .1
                elif not getattr(self, '_hud_motion_active', True):
                    # Keep detecting autonomous game changes; only drawing falls to 1 Hz.
                    interval = .1
                else:
                    interval = 1.0 / min(options.get('rate', 60), 60)
                work = time.perf_counter() - frame_started
                # Avoid immediately starting another full scan after a slow pass.
                # Follow frames run separately and still read the live camera.
                rest = min(.033, work / 2) if status and options.get('hud', True) else .002
                time.sleep(max(.002, rest, interval - work))
            except Exception:
                record_exception(self.hooker,debug_logger,'HUD_SCAN_FAILED')
                time.sleep(.1)

    def hotkey_listener_loop(self):
        from gamepad_shortcuts import cheat_shortcuts
        from standalone_runtime import post_ui, post_game_ui
        from map_interaction import MapDrag
        def held(vk):
            return bool(user32.GetAsyncKeyState(vk) & 0x8000)

        bound_cheats = tuple(cheat_shortcuts(CHEATS))
        controller = getattr(self, '_controller', None)
        cheat_vk_states = dict.fromkeys((vk for vk, _, _, _ in bound_cheats), False)
        speed_map = {0x31+i: value for i, value in enumerate(SPEED_PRESETS)}
        speed_states = dict.fromkeys(speed_map, False)
        f11_was_down = False
        alt_f10_was_down = False
        alt_f9_was_down = False
        map_key_states={0xBB:False,0xBD:False,0x6B:False,0x6D:False,0xBC:False,0xBE:False}
        mouse_was_down=False
        advisor_detail_was_down=False
        downgrade_was_down=False
        last_map_click=None
        map_drag=None
        drag_to=None
        drag_sent=0.

        while self.running:
            interval = .03
            try:
                alt_down, ctrl_down, shift_down = held(0x12), held(0x11), held(0x10)
                foreground_pid = wintypes.DWORD()
                foreground=user32.GetForegroundWindow()
                user32.GetWindowThreadProcessId(foreground, ctypes.byref(foreground_pid))
                connected = bool(self.hooker.h_process)
                game_focus = connected and foreground_pid.value == self.hooker.pid
                search_focus=connected and bool(foreground) and foreground==getattr(self,'_advisor_search_hwnd',None)
                if not (game_focus or search_focus):
                    last_map_click = None
                    map_drag=drag_to=None
                app_focus = foreground_pid.value == os.getpid()
                shortcut_focus = game_focus or (app_focus and not getattr(self, '_basic_typing', False))
                if connected and (shortcut_focus or search_focus):
                    interval = .010
    
                # Global Check for Alt + F9 (Diagnostics & Troubleshooting Center)
                f9_state = user32.GetAsyncKeyState(0x78) # VK_F9
                is_f9_down = bool(f9_state & 0x8000)
                if alt_down and is_f9_down and not alt_f9_was_down:
                    post_ui(self, lambda: self.open_diagnostics_window(None),priority=True)
                alt_f9_was_down = (alt_down and is_f9_down)
    
                # Global Check for Alt + F10 (Consumer Rights Protection & Anti-Piracy Reporting Toolbox)
                f10_state = user32.GetAsyncKeyState(0x79) # VK_F10
                is_f10_down = bool(f10_state & 0x8000)
                if alt_down and is_f10_down and not alt_f10_was_down:
                    post_ui(self, self.open_rights_protection_toolbox,priority=True)
                alt_f10_was_down = (alt_down and is_f10_down)
    
                # Game-only shortcuts do not change zoom while typing feedback or
                # while another application's +/- shortcuts are being used.
                keyboard_wheel = hasattr(self,'poll_radial_keys') and self.poll_radial_keys(user32,alt_down,ctrl_down)
                controller_overlay = False
                if controller is not None and controller.preferences['enabled']:
                    reserved = (keyboard_wheel or alt_down or ctrl_down or held(0x5B) or held(0x5C)
                                or bool(controller.mode and held(0x1B)))
                    controller_overlay = controller.poll(user32,foreground,app_focus,game_focus,reserved)
                if keyboard_wheel or controller_overlay:
                    # Consume edges during the gesture so keys/clicks cannot
                    # become delayed minimap, resource or speed actions.
                    for bank in (cheat_vk_states, map_key_states, speed_states):
                        for key in bank:bank[key]=held(key)
                    f11_was_down=held(0x7A)
                    mouse_was_down=held(1)
                    map_drag=drag_to=None
                    advisor_detail_was_down=held(0x49)
                    downgrade_was_down=held(0x5A)
                    last_map_click=None
                    time.sleep(interval);continue
                advisor_detail_down=ctrl_down and not alt_down and not shift_down and held(0x49)
                if advisor_detail_down and not advisor_detail_was_down and connected:
                    if game_focus or (shortcut_focus and getattr(self,'_advisor_pointer_override',False)):
                        self.queue_advisor_action('details')
                advisor_detail_was_down=advisor_detail_down
                downgrade_down=ctrl_down and not alt_down and not shift_down and held(0x5A)
                if downgrade_down and not downgrade_was_down and game_focus:
                    post_game_ui(self,self.downgrade_nearby)
                downgrade_was_down=downgrade_down
                mouse_down=held(1)
                mouse_point=None
                if ((mouse_down and not mouse_was_down) or map_drag is not None) and (game_focus or search_focus):
                    rect=getattr(self,'_hud_window_state',None)
                    search=getattr(self,'_map_search_hotspot',None)
                    search_window=search.window_for(rect[0]) if search is not None and rect else None
                    if game_focus or search_window:
                        mouse_point=game_client_cursor(user32,rect,search_window=search_window,captured=map_drag is not None)
                    shown=input_frame(self.overlay)
                    if map_drag is not None:
                        area=getattr(shown.canvas,'_map_gesture_area',None)
                        if (not mouse_point or not area or area[-2:]!=map_drag.area[-2:] or
                                area[:6]!=map_drag.area[:6] or alt_down or ctrl_down):
                            map_drag=drag_to=mouse_point=last_map_click=None
                        else:
                            target=map_drag.update(*mouse_point)
                            stamp=time.monotonic()
                            if target is not None and (target!=drag_to or not mouse_down or stamp-drag_sent>.5):
                                drag_to=target
                                drag_sent=stamp
                                post_ui(self,lambda value=target:self.drag_minimap(*value),
                                        priority=True,latest='minimap_drag')
                            if mouse_down or map_drag.moved:
                                mouse_point=None
                            if not mouse_down:
                                if map_drag.moved:last_map_click=None
                                map_drag=drag_to=None
                    elif (mouse_point is not None and self.overlay.is_visible and not alt_down and not ctrl_down
                          and not getattr(self.overlay,'map_popup',None)):
                        map_drag=MapDrag.start(shown.canvas,*mouse_point)
                        if map_drag is not None:
                            mouse_point=None
                    elif mouse_point is None and game_focus:
                        last_map_click=None
                if mouse_point is not None:
                    px,py=mouse_point
                    click=None
                    group=None
                    outside_garrison=False
                    campaign_consumed=False
                    shown=input_frame(self.overlay)
                    if self.overlay.is_visible and getattr(self.overlay,'garrison_card',None):
                        from garrison_hud import card_hit
                        hit=card_hit(shown,px,py)
                        campaign_consumed=bool(hit)
                        if hit=='close':post_game_ui(self,self.close_garrison)
                        elif hit=='squads' and not alt_down and not ctrl_down:
                            selection=getattr(self,'_garrison_selection',None)
                            post_game_ui(self,lambda selected=selection:self.open_wall_squads(selected))
                        outside_garrison=hit is None
                    if not campaign_consumed and not alt_down and not ctrl_down and self.overlay.hud_enabled and self.overlay.is_visible and hasattr(self,'campaign_hud_click') and any(
                            getattr(c,'_campaign_battle_hit',None) or getattr(c,'_campaign_blessings_hit',None) for c in (shown.canvas,*getattr(shown,'_split_canvases',{}).values())):
                        from campaign_hud import battle_hit,blessing_hit
                        if battle_hit(shown,px,py) or blessing_hit(shown,px,py):
                            scope=self._advisor_context();campaign_consumed=True
                            post_game_ui(self,lambda x=px,y=py,s=scope:self.campaign_hud_click(x,y,s))
                    if not campaign_consumed and self.overlay.hud_enabled and self.overlay.is_visible and hasattr(self,'_advisor_construction_click') and any(
                            getattr(c,'_construction_list_hits',()) for c in (shown.canvas,*getattr(shown,'_split_canvases',{}).values())):
                        post_game_ui(self,lambda x=px,y=py:self._advisor_construction_click(x,y))
                    if getattr(self.overlay,'map_popup',None):
                        post_game_ui(self,lambda x=px,y=py:self.map_popup_pointer(x,y,True))
                    if not campaign_consumed and not alt_down and not ctrl_down and self.overlay.hud_enabled and self.overlay.minimap_enabled and self.overlay.is_visible:
                        from map_interaction import map_input
                        hit,group=map_input(shown.canvas,px,py)
                        if hit:click=(time.monotonic(),px,py,*hit)
                    from garrison_hud import wall_target
                    wants_roster=bool(click and not group and getattr(self,'_campaign_options',{}).get('garrison')
                                      and (len(click[3])==4 or click[3][4]=='garrison') and wall_target(click[3]))
                    if outside_garrison and not wants_roster:post_game_ui(self,self.close_garrison)
                    if click and len(click[3])>4 and click[3][4]=='search':
                        self.queue_advisor_action('search')
                        last_map_click=None
                    elif click and len(click[3])>4 and click[3][4]=='enemy_info':
                        post_game_ui(self,lambda kinds=click[3][1],scope=click[4]:self.show_enemy_composition(kinds,scope))
                        last_map_click=None
                    elif click and len(click[3])>4 and click[3][4]=='page':
                        post_game_ui(self,lambda page=click[3][1],scope=click[4]:self.change_map_detail_page(page,scope))
                        last_map_click=None
                    elif click and len(click[3])>4 and click[3][4]=='garrison':
                        post_game_ui(self,lambda target=click[3],scope=click[4],x=click[1]:self.open_wall_garrison(target,scope,x))
                        last_map_click=None
                    elif click and len(click[3])>4 and click[3][4]=='single':
                        post_game_ui(self,lambda target=click[3],scope=click[4]:self.map_teleport_action(target,scope))
                        post_game_ui(self,lambda:setattr(self.overlay,'map_popup',None))
                        last_map_click=None
                    elif click and last_map_click and click[0]-last_map_click[0]<=user32.GetDoubleClickTime()/1000 and abs(click[1]-last_map_click[1])<=6 and abs(click[2]-last_map_click[2])<=6 and click[3][0]==last_map_click[3][0] and click[4]==last_map_click[4]:
                        post_game_ui(self,lambda target=click[3],scope=click[4]:self.map_teleport_action(target,scope))
                        last_map_click=None
                    else:
                        last_map_click=click
                        if group:
                            label,scope=group
                            if hasattr(label,'payload'):
                                post_game_ui(self,lambda detail=label,scope=scope:self.show_map_group(detail,scope))
                            else:
                                post_game_ui(self,lambda text=label:self.overlay.notify_workshop('地点组合：'+text,False))
                        elif wants_roster:
                            post_game_ui(self,lambda target=click[3],scope=click[4],x=click[1]:self.open_wall_garrison(target,scope,x))
                mouse_was_down=mouse_down
                for vk in map_key_states:
                    is_down=held(vk)
                    if is_down and not map_key_states[vk] and game_focus and not alt_down and not ctrl_down:
                        if vk in (0xBC,0xBE):
                            if self.overlay.hud_enabled and self.overlay.minimap_enabled:
                                post_game_ui(self,lambda direction=(-1 if vk==0xBC else 1):self.pan_minimap(direction))
                        else:
                            post_ui(self,lambda direction=(1 if vk in (0xBB,0x6B) else -1):self._map_zoom_shortcut(direction),priority=True)
                    map_key_states[vk]=is_down
    
                if connected:
                    # Observe keys even through an inactive window so held keys do not fire on focus.
                    modifiers={name for name,pressed in (('alt',alt_down),('ctrl',ctrl_down),
                        ('shift',shift_down)) if pressed}
                    physical_keys={vk:held(vk) for vk in cheat_vk_states}
                    if shortcut_focus:
                        for vk, required, cid, in_game_only in bound_cheats:
                            if not physical_keys[vk] or cheat_vk_states[vk] or modifiers!=required:
                                continue
                            if in_game_only and (not game_focus or not getattr(self,'_protected_scene_was_ready',False)
                                                or getattr(self,'_advisor_input_owned',False) or held(0x5B) or held(0x5C)):
                                continue
                            if cid == "unlock_debug":
                                post_game_ui(self, self.action_toggle_debug_menu)
                            elif cid == 'specialist_durability':
                                post_game_ui(self,lambda: self.toggle_cheat(
                                    shortcut_target('specialist_durability',self.current_theme)))
                            else:
                                post_game_ui(self, lambda c=cid: self.toggle_cheat(c))
                    cheat_vk_states.update(physical_keys)
    
                    # Check F11 for Master HUD & Health Bar toggle
                    is_f11_down = held(0x7A)
                    if shortcut_focus and is_f11_down and not f11_was_down and not modifiers:
                        post_ui(self, self.toggle_master_hud_hotkey,priority=True)
                    elif shortcut_focus and is_f11_down and not f11_was_down and modifiers=={'ctrl'}:
                        post_ui(self, self.toggle_hotkey_deck,priority=True)
                    f11_was_down = is_f11_down
    
                    # Check Alt+1 through Alt+9 and Ctrl+1 through Ctrl+9.
                    for vk, target_spd in speed_map.items():
                        is_down = held(vk)
                        if shortcut_focus and is_down and not speed_states[vk]:
                            if alt_down and not ctrl_down:
                                post_game_ui(self, lambda s=target_spd: self.set_monarch_speed(s, play_beep=True))
                            elif ctrl_down and not alt_down:
                                post_game_ui(self, lambda s=target_spd: self.set_npc_speed(s, play_beep=True))
                        speed_states[vk] = is_down
            except Exception:
                if not self.running:break
                record_exception(self.hooker,debug_logger,'HOTKEY_LOOP_FAILED')
            time.sleep(interval)

    # --- Disk Mod / Permanent Patch Manager ---
    def open_patch_manager(self):
        from crownwatch_ui.utility_pages import patch_manager
        return patch_manager(self)

    def apply_file_patches(self, dialog, custom_speed=1.0):
        if not memory_allowed(self):return
        if self.is_game_process_running():
            messagebox.showwarning('游戏正在运行','请先保存并退出游戏');return
        from permanent_file_patch import apply_permanent_patch
        dll=self.dll_path;core=self.hooker.core
        def operation():
            return apply_permanent_patch(dll,lambda path:core.Core_PatchFile(str(path),float(custom_speed)),
                self.is_game_process_running)
        def finish(receipt):
            self.log('已写入 '+str(receipt['count'])+' 项文件补丁')
            messagebox.showinfo('完成','文件补丁已写入，备份已校验')
            if dialog.winfo_exists():dialog.destroy()
        self._queue_file_job(operation,finish)

    def restore_original_file(self, dialog):
        if not memory_allowed(self):return
        if self.is_game_process_running():
            messagebox.showwarning('游戏正在运行','请先保存并退出游戏');return
        from permanent_file_patch import restore_permanent_patch
        dll=self.dll_path
        def finish(receipt):
            self.log('已恢复本次文件补丁前的备份')
            messagebox.showinfo('完成','已恢复补丁前的备份')
            if dialog.winfo_exists():dialog.destroy()
        self._queue_file_job(lambda:restore_permanent_patch(dll,self.is_game_process_running),finish)

    @advisor_close_guard
    @campaign_close_guard
    @close_outcome
    def on_close(self):
        controller = getattr(self, '_controller', None)
        if controller is not None:controller.dismiss()
        if hasattr(self,'close_radial'):self.close_radial()
        if getattr(self, '_selfcheck_job', None):
            self.cancel_author_selfcheck()
        if getattr(self,'_native_closing',False):return False
        if getattr(self,'_disk_job',False):
            self.log('文件操作正在处理，请稍后再关闭');return
        if getattr(self,'_resource_pending',None) or getattr(self,'_remote_pending',False) or getattr(self,'_basic_job',False) or getattr(self,'_rule_job',False):
            self.log('基础功能或远程交易正在处理，请稍候再关闭');return
        arena_stop = getattr(self, '_arena_stop', None)
        if arena_stop is not None:
            arena_stop.set()
        if any(not future.done() for future,callback in getattr(self,'_workshop_jobs',())):
            if not getattr(self,'_close_waiting',False):
                self._close_waiting=True
                def retry_close():
                    self._close_waiting=False
                    if self.running:self.on_close()
                self.root.after(50,retry_close)
            return False
        if not getattr(self,'_restarting',False) and not self.exit_survey_gate():return
        if hasattr(self,'feature_memory') and not self.memory_before_close():return
        if getattr(self,'_capacity_preparing',False):
            self.log('钱袋正在切换，请稍候再关闭修改器。')
            return
        exit_code=wintypes.DWORD()
        game_alive=bool(self.hooker.h_process and kernel32.GetExitCodeProcess(self.hooker.h_process,ctypes.byref(exit_code)) and exit_code.value==259)
        if self.cheat_states.get('wallet_capacity') and game_alive:
            if not self.hooker.set_cheat(26,False):
                message='扩容钱袋尚不能安全恢复。请先将资源存入国库或消费至普通容量，或先退出游戏再关闭修改器。'
                self.log(message);self.overlay.notify_workshop(message,False)
                return
            self.cheat_states['wallet_capacity']=False
            try:self.hooker.refresh_wallet_purse()
            except Exception:debug_logger.info('[CAPACITY] Purse refresh deferred while closing')
        rules=getattr(self.hooker,'_advanced_rules',None)
        keep_rules=self.camp_rules_to_keep()
        record_diagnostic_event(self.hooker,'reset_requested','app_closing',self.cheat_states,keep_rules)
        if rules:
            try:rules.close(exclude=keep_rules) if keep_rules else rules.close()
            except WorkshopUnavailable as error:
                for key in ADVANCED_RULE_LABELS:
                    self.cheat_states[key]=rules.enabled[key];self.update_cheat_ui(key)
                self.log(str(error));self.overlay.notify_workshop(str(error),False);return
        previous_paused=getattr(self,'_memory_sampling_paused',False)
        self._native_closing=True;self._memory_sampling_paused=True
        def cleanup(stage,operation):
            try:operation()
            except Exception:record_exception(self.hooker,debug_logger,'CLOSE_'+stage)
        exploration=getattr(getattr(self.hooker,'_navigation',None),'exploration',None)
        def save_exploration():
            if exploration:
                pending=exploration.prepare_write(force=True)
                if pending:exploration.write_prepared(*pending)
        cleanup('EXPLORATION',save_exploration)
        if self.hooker.h_process:
            if self.applied_monarch_speed!=1.0:cleanup('MONARCH_SPEED',self.hooker.restore_monarch_speed)
            if self.applied_npc_speed!=1.0:cleanup('NPC_SPEED',lambda:self.hooker.set_npc_speed(1.0))
        detached=False
        try:
            self.hooker.detach(keep_rules=keep_rules,diagnostic_reason='app_closing')
            detached=not bool(self.hooker.h_process)
        except Exception:record_exception(self.hooker,debug_logger,'CLOSE_DETACH')
        if not detached:
            self._native_closing=False;self._memory_sampling_paused=previous_paused
            if self.hooker.h_process:
                try:
                    if self.applied_monarch_speed!=1.0 and not self.hooker.set_monarch_speed(self.applied_monarch_speed):
                        self.log('君主速度恢复未确认，请检查当前状态。')
                    if self.applied_npc_speed!=1.0 and not self.hooker.set_npc_speed(self.applied_npc_speed):
                        self.log('子民速度恢复未确认，请检查当前状态。')
                except Exception:record_exception(self.hooker,debug_logger,'CLOSE_SPEED_RECOVERY')
            if rules:
                for key in ADVANCED_RULE_LABELS:
                    self.cheat_states[key]=rules.enabled[key];self.update_cheat_ui(key)
            self.log('连接清理未完成，请重试关闭')
            messagebox.showerror('尚未关闭','连接清理未完成，请重试关闭',parent=self.root)
            return False
        self.running=False
        cleanup('RUNTIME',self.shutdown_standalone_runtime)
        if hasattr(self,'_native_detached'):self._native_detached.set()
        self._close_waiting=True
        return self.finish_campaign_on_close(self._finish_confirmed_close)

    def _finish_confirmed_close(self):
        self._close_waiting=False
        self.root.withdraw()
        def cleanup(stage,operation):
            try:operation()
            except Exception:record_exception(self.hooker,debug_logger,'CLOSE_'+stage)
        if hasattr(self,'_workshop_executor'):
            cleanup('WORKERS',lambda:self._workshop_executor.shutdown(wait=False,cancel_futures=True))
        if getattr(self, '_resource_prefs_after', None) is not None:
            cleanup('RESOURCE_PREFERENCES', self._save_resource_grant_preferences)
        if hasattr(self,'finish_radial'):cleanup('RADIAL',self.finish_radial)
        if hasattr(self,'mouse_pointer'):cleanup('POINTER',self.mouse_pointer.hide)
        if hasattr(self,'hud_launcher'):cleanup('HUD_LAUNCHER',self.hud_launcher.close)
        if hasattr(self,'_map_search_hotspot'):cleanup('MAP_SEARCH_HOTSPOT',self._map_search_hotspot.close)
        if hasattr(self,'_sounds'):cleanup('AUDIO',self._sounds.close)
        cleanup('OVERLAY',self.overlay.close)
        if winmm:cleanup('TIMER',lambda:winmm.timeEndPeriod(1))
        cleanup('WINDOW',self.root.destroy)
        return True


from crownwatch_ui.production import CrownwatchLayout
from crownwatch_ui.window_registry import install_single_pages
install_single_pages(TrainerGUIBase)


class TrainerGUI(CrownwatchLayout, TrainerGUIBase):
    pass


def queue_author_homepage(root,owner):
    from startup_agreement import open_author_homepage
    def start_request():
        threading.Thread(target=open_author_homepage,daemon=True).start()
        prefs=owner._load_user_preferences()
        if prefs.get('author_home_first_request_pending') is True:
            prefs['author_home_first_request_pending']=False
            prefs['author_home_first_request_status']='browser_request_thread_started'
            owner._save_user_preferences(prefs)
    return root.after(350,start_request)


def launch_application(root, gui_type=TrainerGUI):
    """Consent and the existing author check precede game workers and settings restore."""
    from startup_agreement import notice_required,signature_snapshot,store_for
    from developer_debug import available, enabled
    from crownwatch_ui.game_focus import install as install_game_focus
    root.withdraw()
    focus = install_game_focus(root, user32)
    root._crownwatch_launching=True;root._crownwatch_home_pending=False
    integrity=check_runtime_integrity()
    root._crownwatch_preflight_integrity=integrity
    notice=object.__new__(gui_type)
    notice.root=root;notice.integrity_ok=integrity
    notice._signature=signature_snapshot(integrity)
    prefs=notice._load_user_preferences()
    root._crownwatch_can_debug=available(integrity)
    root._crownwatch_author_debug=bool(root._crownwatch_can_debug and enabled(prefs,notice._get_user_preferences_path()))
    if not root._crownwatch_author_debug and notice_required(prefs,store_for(notice)):
        window=notice.show_anti_scalper_notice(manual_click=False)
        if window is not None:root.wait_window(window)
        if not (getattr(notice,'_release_notice_accepted',False) or root._crownwatch_author_debug):
            root._crownwatch_launching=False;root.destroy();return None
    from release_advisory import KEY, PENDING, show as show_play_advisory
    if not root._crownwatch_author_debug and notice._load_user_preferences().get(KEY) == PENDING:
        if not show_play_advisory(notice, notice._load_user_preferences, notice._save_user_preferences):
            root._crownwatch_launching=False;root.destroy();return None
    root._crownwatch_agreement_checked=True
    from automatic_diagnostics import sync_owner
    sync_owner(notice,APP_DISPLAY_VERSION,BUILD_ID,debug_logger)
    app=gui_type(root)
    if focus is not None:
        focus.owner = app
    presentation=getattr(app,'_crownwatch_ui',None)
    if presentation is not None:
        presentation.show_ready()
    else:
        root.deiconify()
    root._crownwatch_launching=False
    if not root._crownwatch_author_debug and (
            root._crownwatch_home_pending or app._load_user_preferences().get('author_home_first_request_pending') is True):
        root._crownwatch_home_pending=False;queue_author_homepage(root,app)
    return app


def wait_for_restart_parent(arguments):
    if '--wait-parent' not in arguments:return True
    try:
        from restart_handshake import wait_parent
        index=arguments.index('--wait-parent');pid=int(arguments[index+1])
        event_index=arguments.index('--restart-event');name=arguments[event_index+1]
        if not wait_parent(pid,name):return False
        for flag in ('--wait-parent','--restart-event'):
            index=arguments.index(flag);del arguments[index:index+2]
        return True
    except Exception:
        debug_logger.exception('[RESTART_PARENT_WAIT_FAILED]')
        return False


if __name__ == "__main__":
    try:
        if sys.argv[1:2] == ['--check-game-update']:
            from game_update_check import run_local_check
            raise SystemExit(run_local_check(sys.argv[2:]))
        if wait_for_restart_parent(sys.argv):
            root=tk.Tk()
            def early_tk_error(kind,error,tb):record_exception(None,debug_logger,'TK_CALLBACK_FAILED',(kind,error,tb))
            early_tk_error._kingdom_early_hook=True
            root.report_callback_exception=early_tk_error
            bootstrap_language(root)
            app=launch_application(root)
        if app is not None:
            from crownwatch_ui.official_rule_updates import start
            start(app)
            root.mainloop()
    except Exception:
        debug_logger.exception('[APPLICATION_STARTUP_FAILED]')
        raise
