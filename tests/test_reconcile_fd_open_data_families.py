"""reconcile_fd_open_data_families.py: prefix grouping, human confirmation,
private vs unmapped buckets, and the exactly-once partition."""

import importlib.util
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parent.parent
_SCRIPT = _ROOT / "scripts" / "reconcile_fd_open_data_families.py"


@pytest.fixture()
def mod():
    spec = importlib.util.spec_from_file_location(
        "reconcile_fd_open_data_families", _SCRIPT)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _plan(*concepts, families=("finance", "market_price", "agriculture_food")):
    units = [{"kind": "family", "external_key": f} for f in families]
    units += [{"kind": "concept", "external_key": c,
               "attrs": {"family": (f or None)}}
              for c, f in concepts]
    return {"units": units}


def _confirm(prefix_family=None, code_family=None, private=None):
    return {"prefix_family": prefix_family or {}, "code_family": code_family or {},
            "private": private or {}}


def test_prefix_grouping_on_samples(mod):
    plan = _plan(("agriculture.crop_area", None), ("agriculture.cotton", None),
                 ("banking.rate", None))
    out = mod.classify(plan, _confirm(prefix_family={
        "agriculture": "agriculture_food", "banking": "finance"}))
    assert out["assigned"] == {
        "agriculture.crop_area": "agriculture_food",
        "agriculture.cotton": "agriculture_food",
        "banking.rate": "finance",
    }
    assert out["families"] == {"agriculture_food": 2, "finance": 1}
    assert out["private"] == {} and out["unmapped"] == {}


def test_longest_dotted_prefix_wins(mod):
    plan = _plan(("area.flower.rose.planted", None), ("area.other", None),
                 families=("industry_assets", "agriculture_food"))
    out = mod.classify(plan, _confirm(prefix_family={
        "area": "industry_assets", "area.flower": "agriculture_food"}))
    assert out["assigned"] == {
        "area.flower.rose.planted": "agriculture_food",
        "area.other": "industry_assets",
    }


def test_private_code_stays_private_and_unassigned(mod):
    plan = _plan(("banking.rate", None), ("internal.secret_metric", None),
                 ("internal.other_metric", None))
    out = mod.classify(plan, _confirm(
        prefix_family={"banking": "finance"},
        private={"internal.secret_metric": "branch-only source"}))
    assert out["private"] == {"internal.secret_metric": "branch-only source"}
    assert "internal.secret_metric" not in out["assigned"]
    assert "internal.secret_metric" not in out["unmapped"]
    # Unconfirmed prefixes are not guessed even when the plan suggests a family.
    assert out["unmapped"]["internal.other_metric"]["prefix"] == "internal"


def test_unmapped_code_listed_separately_and_strict_fails(mod, capsys):
    plan = _plan(("banking.rate", None), ("weather.temperature", "market_price"))
    out = mod.classify(plan, _confirm(prefix_family={"banking": "finance"}))
    assert out["assigned"] == {"banking.rate": "finance"}
    assert out["unmapped"] == {
        "weather.temperature": {"prefix": "weather",
                                "suggested_family": "market_price"}}
    assert "weather.temperature" not in out["private"]

    out_path = _ROOT / "tests" / "_tmp_family_plan.json"
    import json
    out_path.write_text(json.dumps(plan), encoding="utf-8")
    conf_path = _ROOT / "tests" / "_tmp_family_conf.json"
    conf_path.write_text(json.dumps(_confirm(prefix_family={"banking": "finance"})),
                         encoding="utf-8")
    try:
        rc = mod.main(["--plan", str(out_path), "--confirmation", str(conf_path),
                       "--strict"])
    finally:
        out_path.unlink()
        conf_path.unlink()
    printed = capsys.readouterr().out
    assert rc == 1
    assert "unmapped=1" in printed
    assert "weather.temperature" in printed


def test_code_override_beats_prefix(mod):
    plan = _plan(("price.flower.dounan.avg", None))
    out = mod.classify(plan, _confirm(
        prefix_family={"price": "market_price"},
        code_family={"price.flower.dounan.avg": "agriculture_food"}))
    assert out["assigned"] == {"price.flower.dounan.avg": "agriculture_food"}


def test_conflicting_private_and_family_raises(mod):
    plan = _plan(("banking.rate", None))
    with pytest.raises(ValueError, match="private but also has a family"):
        mod.classify(plan, _confirm(
            prefix_family={"banking": "finance"},
            private={"banking.rate": "should not also be family"}))


def test_unknown_family_raises(mod):
    plan = _plan(("banking.rate", None))
    with pytest.raises(ValueError, match="unknown family 'nope'"):
        mod.classify(plan, _confirm(prefix_family={"banking": "nope"}))


def test_real_plan_counts_reconcile(mod):
    plan = mod._j(mod.DEFAULT_PLAN)
    out = mod.classify(plan, mod.load_confirmation())
    total = len(out["assigned"]) + len(out["private"]) + len(out["unmapped"])
    assert total == out["codes"] == 154
    assert sum(out["families"].values()) + len(out["private"]) + len(out["unmapped"]) == 154
    assert out["codes"] == len(set(out["assigned"]) | set(out["private"])
                              | set(out["unmapped"]))
    assert set(out["assigned"]).isdisjoint(out["private"])
    assert set(out["assigned"]).isdisjoint(out["unmapped"])
    assert set(out["private"]).isdisjoint(out["unmapped"])
    assert mod.main(["--strict"]) == 0
