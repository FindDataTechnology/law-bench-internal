"""materialize_fd_open_data_ontology.py: dry-run purity, idempotency, no cross-kind collision."""

import importlib.util
import json
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parent.parent
_SCRIPT = _ROOT / "scripts" / "materialize_fd_open_data_ontology.py"
_PLAN = _ROOT / "data" / "observatory" / "fd_observatory.json"
_DOMAIN = "fd-open-data-ontology"


@pytest.fixture()
def mod():
    spec = importlib.util.spec_from_file_location(
        "materialize_fd_open_data_ontology", _SCRIPT)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _units(conn, domain):
    rows = conn.execute(
        "SELECT kind, count(*) c FROM knowledge_units WHERE namespace=%s "
        "AND (tags->>'deleted') IS NULL GROUP BY kind", (domain,)).fetchall()
    return {r["kind"]: r["c"] for r in rows}


def _relation_kinds(built):
    counts = {}
    for e in built["relationships"]:
        counts[e["kind"]] = counts.get(e["kind"], 0) + 1
    return counts


def _duplicate_external_keys(conn, domain):
    return conn.execute(
        "SELECT external_key, count(*) c FROM knowledge_units WHERE namespace=%s "
        "AND (tags->>'deleted') IS NULL GROUP BY external_key HAVING count(*) > 1",
        (domain,)).fetchall()


def test_build_plan_counts_and_kind_prefixes(mod):
    built = mod.build_plan()
    assert built["kinds"] == {
        "country": 249, "place": 31, "industry": 1699,
        "concept": 154, "family": 12, "source": 14, "organization": 7,
        "stock": 4, "event": 66,
    }
    # 171 indicator->family belongs_to + 31 place->country located_in
    # + 66 event->stock affects + 66 organization->event actor_of.
    assert len(built["relationships"]) == 334
    assert _relation_kinds(built) == {
        "belongs_to": 171, "located_in": 31, "affects": 66, "actor_of": 66}

    keys = {u["external_key"] for u in built["units"]}
    # The standards collision case: province code `12` and industry code `12`.
    assert "place:12" in keys and "industry:12" in keys
    assert "12" not in keys
    for e in built["relationships"]:
        assert e["from"] in keys and e["to"] in keys  # no dangling endpoint

    # Judgement-required relations are candidates, never built edges.
    candidates = built["proposal_candidates"]
    assert len(candidates) == 3
    edges = {(e["from"], e["kind"], e["to"]) for e in built["relationships"]}
    for c in candidates:
        assert c["kind"] == "has_sector"
        assert c["from"] in keys and c["to"] in keys
        assert c["from"].startswith("organization:")
        assert c["to"].startswith("industry:")
        assert 0.0 <= c["confidence"] <= 1.0
        assert c["evidence"]["from_key"] == c["from"]
        assert c["evidence"]["to_key"] == c["to"]
        assert c["evidence"]["basis"]
        assert (c["from"], c["kind"], c["to"]) not in edges


def test_derived_relations_closed_set_and_shape(mod):
    built = mod.build_plan()
    keys = {u["external_key"] for u in built["units"]}
    assert set(mod.RELATIONSHIP_KINDS) == {
        "belongs_to", "located_in", "has_sector", "actor_of", "affects"}
    assert {e["kind"] for e in built["relationships"]} <= set(mod.RELATIONSHIP_KINDS)

    located = [e for e in built["relationships"] if e["kind"] == "located_in"]
    assert len(located) == 31
    for e in located:  # every place points at the one ISO country
        assert e["from"].startswith("place:") and e["to"] == "country:cn"
    assert "country:cn" in keys

    belongs = [e for e in built["relationships"] if e["kind"] == "belongs_to"]
    families = {k for k in keys if k.startswith("family:")}
    for e in belongs:  # indicator/source -> family only, family endpoint exists
        assert e["from"].startswith(("concept:", "source:")) and e["to"] in families


def test_closed_gate_rejects_dangling_endpoint_and_unknown_kind(mod):
    built = mod.build_plan()
    dangling = dict(built)
    dangling["relationships"] = built["relationships"] + [
        {"from": "concept:missing", "kind": "belongs_to",
         "to": "family:finance", "body": "x"}]
    with pytest.raises(ValueError, match="dangling endpoint"):
        mod.assert_relationships_closed(dangling)

    unknown = dict(built)
    unknown["relationships"] = built["relationships"] + [
        {"from": "concept:emission.co2", "kind": "invented",
         "to": "family:finance", "body": "x"}]
    with pytest.raises(ValueError, match="outside closed set"):
        mod.assert_relationships_closed(unknown)


def test_key_sources_go_from_zero_to_edges(mod, tmp_path):
    """Task 3.3: without the declarations the domain has 0 source units and 0
    source edges; with them every key source has at least one edge."""
    import json

    plan = json.loads((_ROOT / "data" / "observatory" /
                       "fd_observatory.json").read_text(encoding="utf-8"))
    before_plan = tmp_path / "no_sources.json"
    plan.pop("source_declarations")
    before_plan.write_text(json.dumps(plan), encoding="utf-8")

    before = mod.build_plan(plan_path=before_plan)
    assert before["kinds"].get("source", 0) == 0
    assert len(before["relationships"]) == 317
    source_keys_before = {u["external_key"] for u in before["units"]
                          if u["kind"] == "source"}
    assert source_keys_before == set()

    after = mod.build_plan()
    assert after["kinds"]["source"] == 14
    assert len(after["relationships"]) == 334
    source_keys = {u["external_key"] for u in after["units"]
                   if u["kind"] == "source"}
    edge_from = {e["from"] for e in after["relationships"]}
    assert source_keys and source_keys <= edge_from  # every source has an edge


def test_source_edges_sampled_are_correct(mod):
    """Sampled edges: source -> family, kind closed, both endpoints are units."""
    built = mod.build_plan()
    keys = {u["external_key"] for u in built["units"]}
    edges = {(e["from"], e["kind"], e["to"]) for e in built["relationships"]}

    # restaurant-rpi contributes 11 concepts, all in the `restaurant` family.
    assert ("source:restaurant-rpi", "belongs_to", "family:restaurant") in edges
    # spb-express spans two families, so it carries two edges.
    spb = {e for e in edges if e[0] == "source:spb-express"}
    assert spb == {("source:spb-express", "belongs_to", "family:organization_document"),
                   ("source:spb-express", "belongs_to", "family:trade_logistics")}
    for frm, kind, to in edges:
        if frm.startswith("source:"):
            assert kind in mod.RELATIONSHIP_KINDS
            assert frm in keys and to in keys


@pytest.mark.parametrize("mutation,match", [
    (lambda d: d.update(entity_type="dataset"), "not in the closed set"),
    (lambda d: d.update(relationships=[]), "must have at least one edge"),
    (lambda d: d["relationships"][0].update(kind="part_of"), "outside the closed set"),
    (lambda d: d["relationships"][0].update(target="no_such_family"),
     "cannot prefix it unambiguously"),
])
def test_source_gate_rejects_bad_declarations(mod, tmp_path, mutation, match):
    import json

    plan = json.loads((_ROOT / "data" / "observatory" /
                       "fd_observatory.json").read_text(encoding="utf-8"))
    mutation(plan["source_declarations"][0])
    bad = tmp_path / "bad_sources.json"
    bad.write_text(json.dumps(plan), encoding="utf-8")
    with pytest.raises(ValueError, match=match):
        mod.build_plan(plan_path=bad)


def test_dry_run_writes_nothing(empty_db, mod, capsys):
    from src.eval.db import close_shared_conn
    from src.eval.store import ensure_schema

    ensure_schema(db_path=empty_db)
    try:
        mod.main(["--dry-run"])
        assert empty_db.execute("SELECT count(*) c FROM domains").fetchone()["c"] == 0
        out = capsys.readouterr().out
        assert "units=2236" in out
        assert "relationships=334" in out
        assert "proposals=3" in out
        assert "dry_run=True" in out
    finally:
        close_shared_conn()


def test_reanchors_template_that_predates_new_kinds(empty_db, mod):
    """An existing domain on an old template must gain the kinds the plan writes."""
    from src.bench import templates, workspaces
    from src.bench.promotion import SENSITIVITY_LEVELS
    from src.bench.tiers import TIERS
    from src.eval.db import close_shared_conn
    from src.eval.store import ensure_schema

    ensure_schema(db_path=empty_db)
    name = f"{_DOMAIN}-observer"
    try:
        old = templates.create_template(empty_db, name=name, schema={
            "entity_types": ["country", "place", "industry", "concept", "family"],
            "concept_structures": {},
            "relationship_kinds": ["belongs_to"],
            "tier_vocabulary": list(TIERS),
            "sensitivity_vocabulary": list(SENSITIVITY_LEVELS),
            "corpus_declaration": {"source_types": []}, "layer": "observation",
            "authority": {"kind": "platform"}}, created_by=mod.OPERATOR)
        workspaces.instantiate_domain(
            empty_db, key=_DOMAIN, name="old", template_name=name,
            template_version=old["version"], created_by=mod.OPERATOR)

        mod._ensure_domain(empty_db, _DOMAIN)

        latest = templates.get_template(empty_db, name=name)
        domain = workspaces.get_domain(empty_db, domain_key=_DOMAIN)
        assert latest["version"] == old["version"] + 1
        assert domain["template_version"] == latest["version"]
        assert set(mod.ENTITY_TYPES) <= set(latest["schema"]["entity_types"])
        assert set(mod.RELATIONSHIP_KINDS) <= set(
            latest["schema"]["relationship_kinds"])
        assert latest["schema"]["event_types"] == json.loads(
            _PLAN.read_text(encoding="utf-8"))["event_types"]

        mod._ensure_domain(empty_db, _DOMAIN)  # idempotent: no second bump
        assert templates.get_template(empty_db, name=name)["version"] \
            == latest["version"]
    finally:
        close_shared_conn()


def test_materialize_idempotent_and_publishes_without_collision(empty_db, mod):
    from src.eval.db import close_shared_conn
    from src.eval.store import ensure_schema

    ensure_schema(db_path=empty_db)
    try:
        mod.main([])
        expected = {"country": 249, "place": 31, "industry": 1699,
                    "concept": 154, "family": 12, "source": 14, "organization": 7,
                    "stock": 4, "event": 66,
                    "belongs_to": 171, "located_in": 31,
                    "affects": 66, "actor_of": 66,
                    "standard": 2, "standard-alignment": 498}
        assert _units(empty_db, _DOMAIN) == expected
        assert _duplicate_external_keys(empty_db, _DOMAIN) == []

        mod.main([])  # idempotent: same node/edge counts, no duplicates
        assert _units(empty_db, _DOMAIN) == expected
        assert _duplicate_external_keys(empty_db, _DOMAIN) == []

        mod.main(["--publish"])  # publishes only if no cross-entry key collision
        pub = empty_db.execute(
            "SELECT p.version, p.manifest FROM ontology_publications p "
            "JOIN domains d ON d.id = p.domain_id WHERE d.key = %s "
            "ORDER BY p.version DESC LIMIT 1", (_DOMAIN,)).fetchone()
        assert pub["version"] == 1
        assert len(pub["manifest"]["relationships"]) == 334 > 0
        # Publication identity is the bare external_key: no key may repeat.
        published_keys = [e["external_key"] for e in pub["manifest"]["entities"]]
        assert len(published_keys) == len(set(published_keys)) == 2236
        assert _units(empty_db, _DOMAIN) == expected
        assert _duplicate_external_keys(empty_db, _DOMAIN) == []
    finally:
        close_shared_conn()


@pytest.mark.parametrize("dup_kind", ["place", "concept"])
def test_gate_rejects_duplicate_external_key_before_writing(empty_db, mod, dup_kind):
    """Same-kind and cross-kind duplicates both abort before any DB write."""
    from src.eval.db import close_shared_conn
    from src.eval.store import ensure_schema

    ensure_schema(db_path=empty_db)
    try:
        built = mod.build_plan()
        dup = dict(next(u for u in built["units"] if u["external_key"] == "place:12"))
        dup["kind"] = dup_kind  # same kind for 'place', cross-kind for 'concept'
        built["units"].append(dup)

        with pytest.raises(ValueError, match="external_key collision.*'place:12'"):
            mod._materialize(empty_db, built, publish=True)

        # Nothing was written or published: the gate fired before the first write.
        assert empty_db.execute("SELECT count(*) c FROM domains").fetchone()["c"] == 0
        assert empty_db.execute(
            "SELECT count(*) c FROM ontology_publications").fetchone()["c"] == 0
        assert empty_db.execute(
            "SELECT count(*) c FROM knowledge_units").fetchone()["c"] == 0
    finally:
        close_shared_conn()


def test_crosswalk_rules_are_deterministic_and_country_only(mod):
    """Only ISO alpha-3-derived ids: no guessed concept/industry mappings."""
    built = mod.build_plan()
    assert {s["external_key"] for s in built["standards"]} == {
        "WorldBank", "DataCommons"}
    keys = {a["external_key"] for a in built["alignments"]}
    assert len(keys) == 249 * 2
    assert "country:cn#WorldBank:CHN" in keys
    assert "country:cn#DataCommons:country/CHN" in keys
    unit_keys = {u["external_key"] for u in built["units"]}
    for a in built["alignments"]:
        near = a["external_key"].split("#", 1)[0]
        assert near in unit_keys
        assert a["attrs"]["relation"] == "exact" and a["attrs"]["evidence"]
    assert not any(a["external_key"].split(":")[0] != "country"
                   for a in built["alignments"])


def test_crosswalk_ledger_partitions_every_entity_three_states(empty_db, mod):
    from src.bench import coverage_view, workspaces
    from src.eval.db import close_shared_conn
    from src.eval.store import ensure_schema

    ensure_schema(db_path=empty_db)
    try:
        mod.main([])
        ledger = coverage_view.domain_ledger(
            empty_db, domain=workspaces.get_domain(empty_db, domain_key=_DOMAIN))
        counts = ledger["counts"]
        assert ledger["total"] == 2236
        assert counts == {"aligned": 249, "intentionally_unaligned": 12,
                          "unmapped": 1975}
        assert sum(counts.values()) == ledger["total"]

        # Deterministically derivable country -> aligned.
        assert "country:cn" in ledger["aligned"]
        # Deliberately excluded kind carries its reason, never a silent gap.
        intentional = {x["entity"]: x["reason"]
                       for x in ledger["intentionally_unaligned"]}
        assert "family:agriculture_food" in intentional
        assert intentional["family:agriculture_food"].strip()
        # Unmapped is the default for everything without a deterministic rule.
        assert "concept:emission.co2" in ledger["unmapped"]
        assert "industry:A" in ledger["unmapped"]
        assert "event:disclosure-actual:601398:2025:annual" in ledger["unmapped"]

        # Exactly once, in exactly one state.
        seen = (ledger["aligned"]
                + [x["entity"] for x in ledger["intentionally_unaligned"]]
                + ledger["unmapped"])
        assert len(seen) == len(set(seen)) == ledger["total"]
    finally:
        close_shared_conn()


def test_materialize_emits_pending_proposals_not_live_edges(empty_db, mod, capsys):
    """Candidates land in the proposal inbox as pending; none becomes an edge."""
    from src.bench import proposals
    from src.eval.db import close_shared_conn
    from src.eval.store import ensure_schema

    ensure_schema(db_path=empty_db)
    try:
        mod.main([])
        out = capsys.readouterr().out
        assert "proposals_created=3" in out

        pending = proposals.list_proposals(empty_db, domain_key=_DOMAIN, state="pending")
        assert len(pending) == 3
        assert {p["kind"] for p in pending} == {"has_sector"}
        for p in pending:
            # Reviewable: proposed endpoints + evidence + confidence are present.
            assert p["evidence"]["from_key"].startswith("organization:")
            assert p["evidence"]["to_key"].startswith("industry:")
            assert 0.0 <= p["evidence"]["confidence"] <= 1.0
            assert p["evidence"]["basis"]

        # Pending is not materialized: no has_sector KU, only belongs_to edges.
        assert "has_sector" not in _units(empty_db, _DOMAIN)
        assert _units(empty_db, _DOMAIN)["belongs_to"] == 171

        # A second run is idempotent on the inbox too.
        mod.main([])
        assert len(proposals.list_proposals(
            empty_db, domain_key=_DOMAIN, state="pending")) == 3
    finally:
        close_shared_conn()


def test_event_types_come_from_plan_declaration_not_a_local_constant(mod):
    # The closed vocabulary is not declared in the script (change
    # add-ontology-event-units task 3.1): it comes from the template event_types,
    # which materialization seeds from the plan's declared closure.
    assert "EVENT_TYPES" not in _SCRIPT.read_text(encoding="utf-8")
    built = mod.build_plan()
    assert built["event_types"] == [
        "disclosure-appointment", "disclosure-change", "disclosure-actual"]
    decls = built["event_type_declarations"]
    assert {(d["source"], d["event_type"]) for d in decls} == {
        ("eastmoney-disclosure-plan", t) for t in built["event_types"]}
    assert {d["event_type"] for d in decls} <= set(built["event_types"])


def test_each_closed_event_type_is_declarable(mod):
    allowed = mod.build_plan()["event_types"]
    for event_type in allowed:
        mod.assert_event_types_closed([{"source": "some-source",
                                        "event_type": event_type}], allowed)


def test_unknown_event_type_rejected(mod):
    allowed = mod.build_plan()["event_types"]
    with pytest.raises(ValueError, match="not in the closed event-type set"):
        mod.assert_event_types_closed(
            [{"source": "x", "event_type": "ipo"}], allowed)


def test_duplicate_source_event_type_declaration_rejected(mod):
    allowed = mod.build_plan()["event_types"]
    with pytest.raises(ValueError, match="more than once"):
        mod.assert_event_types_closed([
            {"source": "x", "event_type": allowed[0]},
            {"source": "x", "event_type": allowed[0]},
        ], allowed)


def test_event_types_closed_requires_template_vocabulary(mod):
    with pytest.raises(ValueError, match="declares no event_types"):
        mod.assert_event_types_closed(
            [{"source": "x", "event_type": "disclosure-actual"}], [])


def test_build_plan_rejects_unknown_event_type(tmp_path, mod):
    plan = json.loads(_PLAN.read_text(encoding="utf-8"))
    plan["event_type_declarations"].append(
        {"source": "x", "event_type": "ipo"})
    bad = tmp_path / "plan.json"
    bad.write_text(json.dumps(plan), encoding="utf-8")
    with pytest.raises(ValueError, match="not in the closed event-type set"):
        mod.build_plan(plan_path=bad)


def test_materialize_rejects_unknown_event_type_before_writing(empty_db, mod):
    from src.eval.db import close_shared_conn
    from src.eval.store import ensure_schema

    ensure_schema(db_path=empty_db)
    try:
        built = mod.build_plan()
        built["event_type_declarations"].append(
            {"source": "x", "event_type": "ipo"})
        with pytest.raises(ValueError, match="not in the closed event-type set"):
            mod._materialize(empty_db, built, publish=True)
        assert empty_db.execute("SELECT count(*) c FROM domains").fetchone()["c"] == 0
        assert empty_db.execute(
            "SELECT count(*) c FROM knowledge_units").fetchone()["c"] == 0
    finally:
        close_shared_conn()


def test_confirming_a_proposal_materializes_a_closed_kind_edge(empty_db, mod):
    """Accepting a candidate writes one live edge of a closed kind; counts reconcile."""
    from src.bench import authoring, proposals
    from src.eval.db import close_shared_conn
    from src.eval.store import ensure_schema

    ensure_schema(db_path=empty_db)
    try:
        mod.main([])
        pending = proposals.list_proposals(empty_db, domain_key=_DOMAIN, state="pending")
        target = pending[0]

        confirmed = proposals.confirm(
            empty_db, domain_key=_DOMAIN, proposal_id=target["id"],
            actor="user:reviewer")
        assert confirmed["state"] == "confirmed"

        # The live edge exists, with the kernel's deterministic relationship key.
        expected_key = authoring.relationship_external_key(
            from_key=target["evidence"]["from_key"], kind="has_sector",
            to_key=target["evidence"]["to_key"])
        rows = empty_db.execute(
            "SELECT kind, external_key FROM knowledge_units WHERE namespace=%s "
            "AND kind='has_sector' AND (tags->>'deleted') IS NULL", (_DOMAIN,)
        ).fetchall()
        assert [(r["kind"], r["external_key"]) for r in rows] == [
            ("has_sector", expected_key)]

        # Counts reconcile: one candidate accepted, two still pending, derived
        # edges untouched.
        units = _units(empty_db, _DOMAIN)
        assert units["belongs_to"] == 171
        assert units["has_sector"] == 1
        assert len(proposals.list_proposals(
            empty_db, domain_key=_DOMAIN, state="pending")) == 2
        assert len(proposals.list_proposals(
            empty_db, domain_key=_DOMAIN, state="confirmed")) == 1

        # Confirming again is idempotent: no second edge, no second event.
        again = proposals.confirm(
            empty_db, domain_key=_DOMAIN, proposal_id=target["id"],
            actor="user:reviewer")
        assert again["state"] == "confirmed"
        assert _units(empty_db, _DOMAIN)["has_sector"] == 1
    finally:
        close_shared_conn()
