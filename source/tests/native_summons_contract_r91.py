"""Pin the three reviewed R91 changes before running historical native guards."""
from pathlib import Path
import hashlib,json

def native_before_summons(source):
    if 'static bool TemporaryCitizen(' not in source:return source
    contract=json.loads(Path(__file__).with_name('r91_native_review.json').read_text(encoding='utf8'))
    digest=lambda s:hashlib.sha256(s.encode()).hexdigest()
    assert digest(source)==contract['after_sha256'],'Native change outside reviewed R91 summon exclusion'
    for change in reversed(contract['changes']):
        assert source.count(change['after'])==1
        source=source.replace(change['after'],change['before'],1)
    assert digest(source)==contract['before_sha256']
    return source
