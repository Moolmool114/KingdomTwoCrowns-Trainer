"""Resolve a paired core once at startup, without borrowing a public old DLL."""
import hashlib
import json
from pathlib import Path


def locate_core(entry, build, bundle=None):
    base = Path(entry).resolve().parent
    candidates = [Path(bundle)] if bundle else []
    candidates += [base/'runtime_components'/build, base]
    for folder in candidates:
        core, manifest = folder/'trainer_core.dll', folder/'core_manifest.json'
        if not core.is_file() or not manifest.is_file():continue
        try:
            expected = json.loads(manifest.read_text(encoding='utf-8')).get('core_sha256')
            if expected and hashlib.sha256(core.read_bytes()).hexdigest() == expected:
                return str(core)
        except (OSError, ValueError, AttributeError):continue
    return None


def core_capabilities(core):
    names = ('Core_GrantResource','Core_RefundBuildingCoins','Core_RunBuildingSwap',
             'Core_RunConvertedTowerSwap','Core_BattleObserverConfigure','Core_BattleObserverDrain',
             'Core_StoreCapacityOverflow','Core_ReturnCapacityOverflow',
             'Core_GetCapacityReturnRemaining','Core_GetWalletCapacityOriginal','Core_StorePhysicalPurseOverflow',
             'Core_HandoffPhysicalPurse','Core_IsWorkshopCommandIdle',
             'Core_GrantResourceWithEvidence','Core_GrantResourceCustom',
             'Core_SetMonarchSpeedWithEvidence','Core_ReadMonarchSpeedEvidence')
    return {name:callable(getattr(core,name,None)) for name in names}
