"""Read-only wallet evidence; a missing/loading object is never a zero balance."""
import json
import logging
import struct
import threading
import time
from datetime import datetime,timezone

CURRENCIES = ('Coins', 'Gems', 'Crown', 'Skulls', 'Shades', 'Merchandise', 'Candle', 'Egg')
MONEY_CHEATS = (2, 3, 4, 5, 11, 25, 26)
ENTRY_METHODS = {'set_currency': ('SetCurrency', 2),
                 'apply_saved_currency': ('Persistent.IBehaviour.ApplyData', 1),
                 'remove_currency': ('RemoveCurrency', 2),
                 'on_sail_away': ('OnSailAwayHandler', 0)}


class WalletUnavailable(Exception):
    pass


def _bytes(game, address, size):
    value = game.read_mem(address, size)
    if value is None or len(value) != size:
        raise WalletUnavailable('memory_unavailable')
    return value


def _ptr(game, address):
    return struct.unpack('<Q', _bytes(game, address, 8))[0]


def _class_name(game, obj):
    klass = _ptr(game, obj)
    address = _ptr(game, klass + 0x10)
    return _bytes(game, address, 32).split(b'\0', 1)[0]


def _name(game, address):
    value = b''
    for offset in range(0, 256, 32):
        chunk = _bytes(game, address + offset, 32)
        value += chunk.split(b'\0', 1)[0]
        if b'\0' in chunk:
            return value.decode('utf-8', errors='strict')
    raise WalletUnavailable('wallet_metadata_name_unavailable')


def _wallet_binding(game, klass):
    """Resolve from this actual Wallet class once per process, never from an old RVA."""
    key = (game.pid, getattr(game, '_process_generation', 0), klass)
    cached = getattr(game, '_wallet_audit_binding', None)
    if cached and cached[0] == key:
        return cached[1]
    method_count, _, field_count, _ = struct.unpack('<4H', _bytes(game, klass + 0x120, 8))
    if not 0 < method_count <= 512 or not 0 < field_count <= 128:
        raise WalletUnavailable('wallet_metadata_counts_unavailable')
    field_table = _ptr(game, klass + 0x80)
    raw = _bytes(game, field_table, field_count * 32)
    flag_offsets = []
    for position in range(0, len(raw), 32):
        name, field_type, owner, offset = struct.unpack_from('<QQQi', raw, position)
        if owner != klass:
            raise WalletUnavailable('wallet_field_owner_unavailable')
        if _name(game, name) == '<InfiniteMoney>k__BackingField':
            bits = struct.unpack('<I', _bytes(game, field_type + 8, 4))[0]
            if bits & 0x10 and (bits >> 16) & 0xff == 2 and 0 <= offset < 256:
                flag_offsets.append(offset)
    if len(flag_offsets) != 1:
        raise WalletUnavailable('wallet_infinite_money_field_unavailable')
    table = _ptr(game, klass + 0x98)
    entries = _bytes(game, table, method_count * 8)
    matches = {key: set() for key in ENTRY_METHODS}
    for info, in struct.iter_unpack('<Q', entries):
        data = _bytes(game, info, 0x58)
        if struct.unpack_from('<Q', data, 0x20)[0] != klass:
            raise WalletUnavailable('wallet_method_owner_unavailable')
        signature = (_name(game, struct.unpack_from('<Q', data, 0x18)[0]), data[0x52])
        for name, requested in ENTRY_METHODS.items():
            if signature == requested:
                address = struct.unpack_from('<Q', data)[0]
                if not game.module_base <= address < game.module_base + 0x10000000:
                    raise WalletUnavailable('wallet_method_address_unavailable')
                matches[name].add(address)
    if any(len(values) != 1 for values in matches.values()):
        raise WalletUnavailable('wallet_method_entry_unavailable')
    binding = {'flag_offset': flag_offsets[0], 'entries': {name: next(iter(values)) for name, values in matches.items()}}
    # One bounded cache, replaced rather than accumulated on restarts/class changes.
    game._wallet_audit_binding = (key, binding)
    return binding


def wallet_evidence(game, wallet):
    """Optional code/control evidence must never discard a valid balance snapshot."""
    try:
        klass = _ptr(game, wallet)
        binding = _wallet_binding(game, klass)
    except (WalletUnavailable, UnicodeError, struct.error):
        return {'status': 'unavailable', 'reason': 'wallet_metadata_unavailable',
                'native_infinite_money': None, 'entry_prefixes': {}, 'entry_rvas': {}}
    result = {'status': 'ready', 'native_infinite_money': None, 'entry_prefixes': {},
              'entry_rvas': {name: hex(address - game.module_base) for name, address in binding['entries'].items()}}
    try:
        static = _ptr(game, klass + 0xB8)
        value = _bytes(game, static + binding['flag_offset'], 1)[0] if static else None
        if value not in (0, 1):
            raise WalletUnavailable('wallet_flag_value_unavailable')
        result['native_infinite_money'] = bool(value)
    except WalletUnavailable:
        result.update(status='partial', reason='wallet_static_flag_unavailable')
    for name, address in binding['entries'].items():
        try:
            result['entry_prefixes'][name] = _bytes(game, address, 5).hex()
        except WalletUnavailable:
            result.update(status='partial', reason='wallet_code_evidence_unavailable')
    return result


def wallet_values(game, wallet):
    """Read one complete, version-checked currency map rather than eight getters."""
    amounts = _ptr(game, wallet + 0x60)
    if not _class_name(game, amounts).startswith(b'CurrencyMap`'):
        raise WalletUnavailable('currency_layout_unavailable')
    mapping = _ptr(game, amounts + 0x30)
    header = _bytes(game, mapping + 0x18, 16)
    entries, count, _version = struct.unpack('<Qii', header)
    if not 0 <= count <= 128:
        raise WalletUnavailable('currency_count_unavailable')
    values = [0] * len(CURRENCIES)
    if count:
        length = struct.unpack('<Q', _bytes(game, entries + 0x18, 8))[0]
        if length < count or length > 4096:
            raise WalletUnavailable('currency_entries_unavailable')
        raw = _bytes(game, entries + 0x20, count * 16)
        seen = set()
        for hash_code, _, kind, amount in struct.iter_unpack('<4i', raw):
            if hash_code < 0:
                continue
            if not 0 <= kind < len(CURRENCIES) or amount < 0 or kind in seen:
                raise WalletUnavailable('currency_entries_unavailable')
            seen.add(kind)
            values[kind] = amount
    if _ptr(game, wallet + 0x60) != amounts or _ptr(game, amounts + 0x30) != mapping or _bytes(game, mapping + 0x18, 16) != header:
        raise WalletUnavailable('currency_changed_during_read')
    return dict(zip(CURRENCIES, values))


def saved_context(game):
    """Reuse the context cache; this describes the last disk save, not live memory."""
    cache = getattr(game, '_save_cache', {})
    data = cache.get('json', {})
    index = data.get('_currentCampaign')
    campaigns = data.get('campaigns', [])
    if not isinstance(index, int) or not 0 <= index < len(campaigns):
        return None
    campaign = campaigns[index]
    return {'source': 'last_disk_campaign', 'slot': index + 1,
            'biome_index': campaign.get('biomeIndex'), 'land_index': campaign.get('currentLand'),
            'days': campaign.get('totalGameDays'), 'campaign_start': campaign.get('realStartDateTime'),
            'mtime': cache.get('mtime')}


def read_snapshot(game, ready=None):
    pid = game.pid
    if not game.h_process or not game.module_base:
        return {'pid': pid, 'state': 'disconnected'}
    if ready is False or not game.is_gameplay_ready():
        return {'pid': pid, 'state': 'waiting', 'reason': 'map_not_ready'}
    scope = game.scene_identity()
    if not scope:
        raise WalletUnavailable('scene_unavailable')
    rows = []
    evidence = None
    kingdom = scope[1]
    for offset in (0x80, 0x88):
        player = _ptr(game, kingdom + offset)
        if not player:
            continue
        player_native = _ptr(game, player + 0x10)
        if not player_native or not _bytes(game, player + 0x220, 1)[0]:
            continue
        player_id = struct.unpack('<i', _bytes(game, player + 0x2A4, 4))[0]
        wallet = _ptr(game, player + 0xF0)
        native = _ptr(game, wallet + 0x10)
        if player_id not in (0, 1) or not native or _class_name(game, wallet) != b'Wallet' or _ptr(game, wallet + 0x78) != player:
            raise WalletUnavailable('wallet_identity_unavailable')
        capacity = struct.unpack('<i', _bytes(game, wallet + 0x54, 4))[0]
        show = _bytes(game, wallet + 0x51, 1)[0]
        auto_drop = _bytes(game, player + 0x2A8, 1)[0]
        values = wallet_values(game, wallet)
        if _ptr(game, player + 0xF0) != wallet or _ptr(game, wallet + 0x10) != native or _ptr(game, player + 0x10) != player_native:
            raise WalletUnavailable('wallet_changed_during_read')
        rows.append({'player': player_id + 1, 'wallet': hex(wallet), 'native': hex(native),
                     'capacity': capacity, 'physical_display': bool(show),
                     'auto_drop': bool(auto_drop), 'currency': values})
        if evidence is None:
            evidence = wallet_evidence(game, wallet)
    if not rows:
        raise WalletUnavailable('no_local_wallet')
    flags = {str(i): bool(game.core.Core_GetCheat(i)) for i in MONEY_CHEATS}
    if game.pid != pid or game.scene_identity() != scope or not game.is_gameplay_ready():
        raise WalletUnavailable('scene_changed_during_read')
    return {'pid': pid, 'state': 'ready', 'scene': [hex(p) for p in scope],
            'wallets': rows, 'money_cheats': flags, 'native_infinite_money': evidence['native_infinite_money'],
            'entry_prefixes': evidence['entry_prefixes'], 'entry_rvas': evidence['entry_rvas'],
            'wallet_evidence': {key: value for key, value in evidence.items() if key not in ('native_infinite_money', 'entry_prefixes', 'entry_rvas')},
            'save_context': saved_context(game)}


class WalletAudit:
    """Sample at most 1 Hz; write changes plus a 30-second heartbeat, with no hooks."""
    def __init__(self, game, logger, clock=time.monotonic):
        self.game, self.logger, self.clock = game, logger, clock
        self.lock = threading.RLock()
        self.due = 0.0
        self.last_written = float('-inf')
        self.last_signature = None
        self.last_valid = None
        self.last_valid_at = None
        self.last_valid_utc = None

    def sample(self, reason='poll', force=False, ready=None):
        with self.lock:
            now = self.clock()
            if not force and now < self.due:
                return
            self.due = now + 1.0
            try:
                value = read_snapshot(self.game, ready)
            except WalletUnavailable as error:
                value = {'pid': self.game.pid, 'state': 'waiting', 'reason': str(error)}
            except Exception:
                # Diagnostics must never interrupt protection, rendering or accounting.
                value = {'pid': self.game.pid, 'state': 'waiting', 'reason': 'read_failed'}
            if value['state']=='ready':
                self.last_valid_at=now
                self.last_valid_utc=datetime.now(timezone.utc).isoformat(timespec='milliseconds')
            signature = json.dumps(value, sort_keys=True)
            if not force and signature == self.last_signature and now - self.last_written < 30:
                return value
            event = 'state'
            gem_changes=[]
            if value['state'] == 'ready':
                previous = self.last_valid
                if previous and previous['pid'] == value['pid']:
                    old_wallets = [(r['player'], r['wallet'], r['native']) for r in previous['wallets']]
                    new_wallets = [(r['player'], r['wallet'], r['native']) for r in value['wallets']]
                    event = 'wallet_replaced' if old_wallets != new_wallets or previous['scene'] != value['scene'] else 'balance_or_state'
                    old_by_player={r['player']:r for r in previous['wallets']}
                    for row in value['wallets']:
                        before=old_by_player.get(row['player'])
                        if before and 'Gems' in before['currency'] and 'Gems' in row['currency'] and before['currency']['Gems']!=row['currency']['Gems']:
                            gem_changes.append(dict(player=row['player'],before=before['currency']['Gems'],after=row['currency']['Gems'],cause='unattributed'))
                    value['previous_wallets'] = previous['wallets']
                    value['previous_save_context'] = previous['save_context']
                else:
                    event = 'connected_wallet'
                self.last_valid = {k: v for k, v in value.items() if not k.startswith('previous_')}
            record = dict(value, event=event, trigger=reason)
            if gem_changes:record['gem_changes']=gem_changes
            if force or event!='balance_or_state' or gem_changes:
                self.logger.info('[WALLET_AUDIT] %s', json.dumps(record, ensure_ascii=False, separators=(',', ':')))
            elif self.logger.isEnabledFor(logging.DEBUG):
                self.logger.debug('[WALLET_AUDIT] %s', json.dumps(record, ensure_ascii=False, separators=(',', ':')))
            self.last_signature, self.last_written = signature, now
            return value
