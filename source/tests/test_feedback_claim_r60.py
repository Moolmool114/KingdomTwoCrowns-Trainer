import json,zipfile
from urllib.parse import urlparse,parse_qs
import pytest
import feedback
from feedback_claim import generate_claim,claim_verifier
from feedback import FeedbackStore,anonymous_url

def test_claim_codes_have_independent_randomness_and_validate_typing_errors():
    values=[generate_claim() for _ in range(100)]
    assert len({v[0] for v in values})==100
    for code,digest in values:
        assert claim_verifier(code)==digest
        assert claim_verifier(code.lower().replace('-',' '))==digest
        with pytest.raises(ValueError):claim_verifier(code[:-1]+('0' if code[-1]!='0' else '1'))
        with pytest.raises(ValueError):claim_verifier(digest)

def test_optional_claim_keeps_the_secret_out_of_logs_zip_and_browser_url(tmp_path, monkeypatch):
    monkeypatch.setattr(feedback, 'CLAIM_CODES_PAUSED', False)
    store=FeedbackStore(tmp_path)
    kwargs=dict(kind='问题反馈',category='小地图与时钟 / 小地图',title='测试地图',description='合成反馈',context={})
    # Use a real existing category; these tests never use a fan report.
    from feedback import CATEGORIES
    group=next(iter(CATEGORIES));kwargs['category']=group+' / '+CATEGORIES[group][0]
    plain=store.prepare(**kwargs);assert 'claim_code' not in plain
    claimed=store.prepare(**kwargs,include_claim=True)
    code,digest=claimed['claim_code'],claimed['claim_verifier'];assert claim_verifier(code)==digest
    with zipfile.ZipFile(claimed['zip_path']) as archive:
        assert code.encode() not in b'\n'.join(archive.read(n) for n in archive.namelist())
    url=anonymous_url(claimed);assert code not in url
    assert digest in parse_qs(urlparse(url).query)['report_body'][0]
    assert next(row for row in store.history() if row['report_id']==claimed['report_id']).get('claim_code')==code
