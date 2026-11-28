import json

import pytest

from grant_binder.domain.reconcile import DomainError, run
from grant_binder.iface.config import PRODUCT


def test_sample_runs_and_keeps_business_expectation():
    result = run(PRODUCT["sample"])
    assert result["sections"]
    assert result["artifact"]["content"]
    assert '2 件材料缺失' in json.dumps(result, ensure_ascii=False)


def test_empty_input_is_explained():
    with pytest.raises(DomainError, match="为空"):
        run({"{first}": ""})
