"""seed_finance_relations.build_plan: dedupe, kind gate, endpoint kinds."""

import importlib.util
from pathlib import Path

import pytest

_SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "seed_finance_relations.py"


def _load():
    spec = importlib.util.spec_from_file_location("seed_finance_relations", _SCRIPT)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_plan_dedupes():
    doc = {"endpoints": [
        {"kind": "industry", "key": "industry:1", "code": "1", "name": "银行"},
        {"kind": "industry", "key": "industry:1", "code": "1", "name": "银行"}],
        "relations": [
            {"from": "stock:1", "kind": "belongs_to", "to": "industry:1"},
            {"from": "stock:1", "kind": "belongs_to", "to": "industry:1"}]}
    plan = _load().build_plan(doc)
    assert len(plan["endpoints"]) == 1 and len(plan["relations"]) == 1
    assert plan["counts"] == {"belongs_to": 1}


def test_unknown_kinds_refused():
    mod = _load()
    with pytest.raises(ValueError):
        mod.build_plan({"endpoints": [{"kind": "city", "key": "city:1", "code": "1", "name": "x"}],
                        "relations": []})
    with pytest.raises(ValueError):
        mod.build_plan({"endpoints": [], "relations": [
            {"from": "a", "kind": "owns", "to": "b"}]})
