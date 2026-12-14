import os
from app.routers.ai import decide, parse

def test_parse():
    assert parse('here: {"a": 1} done') == {'a': 1}

def test_hard_rule_skips_llm():
    c = dict(anomaly=1, duplicate=0, price=10, product_id='P1')
    assert decide(c)['route'] == 'human'

def test_vlm_failure_goes_to_human():
    c = dict(anomaly=0, duplicate=0, price=10, product_id='unknown', severity='unknown', defect='unknown')
    assert decide(c) == {'route': 'human', 'reason': 'hard rule: vision model could not read the photo'}

def test_high_severity_goes_to_human():
    c = dict(anomaly=0, duplicate=0, price=10, product_id='P1', severity='high', defect='tear')
    assert decide(c)['reason'] == 'hard rule: high severity defect'

    