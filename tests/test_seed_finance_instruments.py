"""seed_finance_instruments.build_plan: keys, FIBO mapping, indices unaligned."""

import importlib.util
from pathlib import Path

_SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "seed_finance_instruments.py"


def _load():
    spec = importlib.util.spec_from_file_location("seed_finance_instruments", _SCRIPT)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_plan_keys_and_alignment():
    doc = {"instruments": [
        {"key": "stock:000001", "type": "stock", "code": "000001", "name": "平安银行", "attrs": {}},
        {"key": "fund:000001", "type": "fund", "code": "000001", "name": "某基金", "attrs": {}},
        {"key": "index:000001", "type": "index", "code": "000001", "name": "上证指数", "attrs": {}},
    ]}
    plan = _load().build_plan(doc)
    assert [u["external_key"] for u in plan["units"]] == ["stock:000001", "fund:000001", "index:000001"]
    assert plan["counts"] == {"stock": 1, "fund": 1, "index": 1}
    terms = {a["external_key"].split("#")[1] for a in plan["alignments"]}
    assert terms == {"FIBO:EquityInstrument", "FIBO:PackagedFinancialProduct"}  # index unaligned
