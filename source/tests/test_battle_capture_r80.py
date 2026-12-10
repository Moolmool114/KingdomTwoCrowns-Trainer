from battle_events import BattleEvents

def event(seq,kind,**kwargs):
    row=dict(seq=seq,epoch=5,kind=kind,actor_native=100,actor_name='Knight(Clone)',amount=1,flags=16)
    row.update(kwargs);return row

def sequence(final=300):
    return [event(1,10,flags=256|64),
        event(2,5,flags=1|256,cause_hit_seq=1,amount=3),
        event(3,2,flags=1|16|32|256,cause_hit_seq=1,other_native=200),
        event(4,4,flags=1|256,cause_hit_seq=1,actor_native=200,actor_name='Peasant(Clone)',other_name='Bow'),
        event(5,2,flags=1|16|256,cause_hit_seq=1,actor_native=200,actor_name='Peasant(Clone)',other_native=300),
        event(6,11,flags=1|16|256|64,cause_hit_seq=1,other_native=300),
        event(7,7,flags=16|64,other_native=final)]

def test_exact_grab_window_commits_drop_only_with_actual_capture():
    r=BattleEvents();r.consume(sequence()[:-1],5)
    assert not r.totals['currency_dropped'] and not r.totals['captured']
    r.consume(sequence()[-1:],5)
    assert r.totals['captured']=={'knight':1} and r.totals['demoted']=={'knight':1}
    assert r.totals['currency_dropped']=={'coin':3} and r.totals['equipment_dropped']=={'bow':1}
    assert r.pending_children==0 and not r.diagnostics['capture_drops_untracked']

def test_missing_commit_or_wrong_return_never_counts_drop():
    r=BattleEvents();r.consume(sequence(999),5)
    assert not r.totals['currency_dropped'] and not r.totals['equipment_dropped']
    assert r.diagnostics['capture_drops_untracked']==1

def test_split_batches_keep_exact_context_and_do_not_invent_hit_damage():
    r=BattleEvents()
    for row in sequence():r.consume([row],5)
    assert not r.totals['harmed'] and not r.totals['damage']
    assert r.totals['demoted']=={'knight':1}
