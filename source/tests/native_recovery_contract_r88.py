"""Recognize only the exact reviewed R88 native correction before old contracts.

The new failure-injection tests validate its behavior. The old unchanged-body
contracts continue to run on the immutable R87 snapshot, never a wildcard skip.
"""
from pathlib import Path
import hashlib,json
ROOT=Path(__file__).resolve().parents[1]
def native_before_recovery(source):
    from native_summons_contract_r91 import native_before_summons
    source=native_before_summons(source)
    if '#include "native_state.h"' not in source:return source
    evidence=json.loads((ROOT/'tests/r88_native_review.json').read_text(encoding='utf8'))
    digest=lambda text:hashlib.sha256(text.encode('utf8')).hexdigest()
    assert digest(source)==evidence['current_sha256'],'Unreviewed R86 native change: Unreviewed R86 native body set or unpinned R88 recovery code; Native change outside pinned R86 audit fragments'
    baseline=(ROOT/'scratch/session_r88/before/trainer_core.cpp').read_text(encoding='utf8')
    assert digest(baseline)==evidence['R87_sha256'],'R87 baseline changed'
    return baseline
