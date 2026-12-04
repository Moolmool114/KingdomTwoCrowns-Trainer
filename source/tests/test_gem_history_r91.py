"""Gem history uses existing one-hertz snapshots; unknown is never spending."""
import json,logging
from unittest.mock import Mock
from wallet_audit import WalletAudit
from test_wallet_evidence_r61 import Memory


def test_gem_changes_written_at_info_without_extra_sampling_and_coins_stay_debug():
    g=Memory();clock=Mock(return_value=0.);logger=Mock();logger.isEnabledFor.return_value=False
    a=WalletAudit(g,logger,clock=clock);a.sample();logger.reset_mock()
    g.put(0x1103c,'<i',3);clock.return_value=1.;a.sample()
    assert logger.info.call_count==1
    record=json.loads(logger.info.call_args.args[1])
    assert record['gem_changes']==[dict(player=1,before=4,after=3,cause='unattributed')]
    reads=len(g.reads);a.sample();assert len(g.reads)==reads
    logger.reset_mock();g.put(0x1102c,'<i',20);clock.return_value=2.;a.sample()
    logger.info.assert_not_called()


def test_missing_map_does_not_fabricate_gem_loss():
    g=Memory();logger=Mock();clock=Mock(return_value=0.);a=WalletAudit(g,logger,clock=clock)
    a.sample();logger.reset_mock();g.h_process=None;clock.return_value=1.;a.sample()
    assert 'gem_changes' not in json.loads(logger.info.call_args.args[1])
