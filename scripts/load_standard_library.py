#!/usr/bin/env python3
"""Load the full standards library into a domain, in one idempotent command.

Change: add-ontology-and-bench-standards-alignment. Reads data/standard_alignment/*
and, in the target domain:

1. creates the ``standards-observer`` template + ``standards`` domain if absent;
2. seeds real instances (ISO 3166 countries, GB/T 2260 provinces, GB/T 4754
   industries, our type concepts);
3. registers the 7 standards (verified);
4. builds instance->code alignments (country/place/industry/types);
5. loads the full standard term tables (schema.org / FIBO / LKIF / Akoma) as
   queryable ``concept`` units, each exact-aligned to its term.

Idempotent on every step (upsert by key). Re-running only fills gaps.

Run (needs database_url; offline -- reads only repo files):
    uv run python scripts/load_standard_library.py --domain standards
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))
DATA = REPO_ROOT / "data" / "standard_alignment"


def _j(name):
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--domain", default="standards")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    import psycopg
    from src.eval import db as edb
    from src.eval.store import ensure_schema
    from src.bench import templates, workspaces, authoring, instance_seeding as isd
    from src.bench.promotion import SENSITIVITY_LEVELS
    from src.bench.tiers import TIERS

    iso, gb26, gb47 = _j("iso3166_countries.json"), _j("gbt2260_provinces.json"), _j("gbt4754_industries.json")
    schemaorg, fibo, lkif, akoma = _j("schemaorg_alignment.json"), _j("fibo_instruments.json"), _j("lkif_classes.json"), _j("akoma_ntoso.json")
    sg_types = _j("schemaorg_types.json")
    actus = _j("actus_dictionary.json")
    ubl = _j("ubl_entities.json")
    eucb = _j("eu_core_business.json")
    euperson = _j("eu_core_person.json")
    euloc = _j("eu_core_location.json")
    eupo = _j("eu_core_public_organisation.json")
    eups = _j("eu_core_public_service.json")
    iso22 = _j("iso20022_messages.json")
    gloss = _j("glossary.json")

    if args.dry_run:
        planned = {
            "countries": len(iso["countries"]), "provinces": len(gb26["provinces"]),
            "industries": len(gb47["industries"]),
            "glossary_terms": len(gloss.get("terms", [])),
            "iso20022_messages": len(iso22.get("messages", [])),
        }
        print(f"domain={args.domain} dry_run=True planned={planned}")
        return 0
    ensure_schema()
    conn = psycopg.connect(edb._dsn(), row_factory=psycopg.rows.dict_row)

    # 1. domain
    if conn.execute("SELECT 1 FROM domains WHERE key=%s", (args.domain,)).fetchone() is None:
        trow = conn.execute("SELECT version FROM ontology_templates WHERE name=%s "
                            "ORDER BY version DESC LIMIT 1", ("standards-observer",)).fetchone()
        tver = trow["version"] if trow else templates.create_template(
            conn, name="standards-observer", schema={
                "entity_types": ["country", "place", "industry", "concept"],
                "concept_structures": {}, "relationship_kinds": ["part_of"],
                "tier_vocabulary": list(TIERS),
                "sensitivity_vocabulary": list(SENSITIVITY_LEVELS),
                "corpus_declaration": {"source_types": []}, "layer": "observation",
                "authority": {"kind": "platform"}}, created_by="import:standards")["version"]
        workspaces.instantiate_domain(conn, key=args.domain, name="Standards",
            template_name="standards-observer", template_version=tver, created_by="import:standards")
        conn.commit()

    china = _j("china_local_vocab.json")
    std = {e["id"]: e for e in _j("standards.json")["standards"]}

    # 2. seed instances
    units, ents = [], []
    def add(kind, key, body, src):
        units.append({"kind": kind, "external_key": key, "body": body,
                      "provenance": {"source": src, "source_version": "2026-11-30", "locator": key}})
        ents.append(f"{kind}:{key}")
    for c in iso["countries"]:
        add("country", c["alpha2"].lower(), c["name"], "ISO-3166-1")
    for p in gb26["provinces"]:
        # prefix 'p' so provincial codes (e.g. '12') cannot collide with GB/T 4754
        # industry 2-digit codes ('12') in the same domain — manifest identity is
        # external_key, so two kinds sharing a bare code corrupts the publication.
        add("place", "p" + p["code"], p["name"], "GB-T-2260")
    for i in gb47["industries"]:
        add("industry", i["code"], i["name"], "GB-T-4754")
    for t in sorted({a["our_type"] for a in schemaorg["alignments"]}
                    | {"law", "clause", "instrument", "invoice", "purchase_order",
                       "payment", "agency", "policy", "position", "quote"}):
        add("concept", t, t, "self:type")
    plan = isd.seed_plan(authoring.authoring_instance_sources(conn, domain_key=args.domain), units)
    for u in plan["new"]:
        authoring.authoring_create_unit(conn, domain_key=args.domain, kind=u["kind"], external_key=u["external_key"],
            body=u["body"], operator="import:standards", provenance=u["provenance"])
    conn.commit()

    # 2b. GB/T 4754 industry hierarchy as part_of edges (门→大→中→小), so the
    # relationship graph has real structure. Derived deterministically from the
    # code sequence (letter=门, 2-digit=大类, 3=中类, 4=小类).
    men = da = zh = None
    edges = []
    for it in gb47["industries"]:
        c = it["code"]
        if c.isalpha():
            men, da, zh = c, None, None
        elif len(c) == 2:
            if men: edges.append((c, men))
            da, zh = c, None
        elif len(c) == 3:
            if da: edges.append((c, da))
            zh = c
        elif len(c) == 4:
            if zh: edges.append((c, zh))
    for child, parent in edges:
        try:
            authoring.authoring_create_relationship(conn, domain_key=args.domain, kind="part_of",
                from_key=child, to_key=parent, body=f"{child} part_of {parent}",
                operator="import:standards")
        except Exception:  # noqa: BLE001 - endpoint may be absent on a partial seed
            pass
    conn.commit()

    # 3. register standards
    for sid in ("ISO-3166-1", "GB-T-2260", "GB-T-4754", "schema.org", "FIBO", "LKIF-Core", "Akoma-Ntoso", "ACTUS", "UBL", "EU-Core-Business", "EU-Core-Person", "EU-Core-Location",
                    "EU-Core-Public-Organisation", "EU-Core-Public-Service", "ISO-20022", "FD-Glossary", "GB-32100", "GB-T-19488", "JR-T"):
        if sid in std:
            authoring.authoring_create_standard(conn, domain_key=args.domain, standard_id=sid,
                body=std[sid].get("label", sid), operator="import:standards", attrs=std[sid])
    conn.commit()

    # 4. instance alignments
    def align(et, ek, sid, term, rel, quote):
        authoring.authoring_create_standard_alignment(conn, domain_key=args.domain,
            external_key=f"{et}:{ek}#{sid}:{term}", body=ek, operator="import:standards",
            attrs={"standard": sid, "term": term, "relation": rel, "confidence": 1.0,
                   "evidence": {"source": sid, "quote": quote}})
    for c in iso["countries"]:
        align("country", c["alpha2"].lower(), "ISO-3166-1", c["alpha2"], "exact", f"{c['alpha2']}={c['name']}")
    for p in gb26["provinces"]:
        align("place", "p" + p["code"], "GB-T-2260", p["code"], "exact", f"{p['code']}={p['name']}")
    for i in gb47["industries"]:
        align("industry", i["code"], "GB-T-4754", i["code"], "exact", f"{i['code']}={i['name']}")
    for a in schemaorg["alignments"]:
        align("concept", a["our_type"], "schema.org", a["schema_class"], "close", f"{a['our_type']}~{a['schema_class']}")
    if any(c["name"] == "FinancialInstrument" for c in fibo["classes"]):
        align("concept", "instrument", "FIBO", "FinancialInstrument", "close", "instrument~FinancialInstrument")
    if "Act_of_Law" in lkif["classes"]:
        align("concept", "law", "LKIF-Core", "Act_of_Law", "close", "law~Act_of_Law")
    if "act" in akoma["elements"] and "article" in akoma["elements"]:
        align("concept", "law", "Akoma-Ntoso", "act", "close", "law~akn:act")
        align("concept", "clause", "Akoma-Ntoso", "article", "close", "clause~akn:article")
    # industry type-level alignment to public business/finance vocabularies
    ubl_names = set(ubl.get("entities", []))
    sg_names = {t["name"] for t in sg_types.get("types", [])}
    for ot, term in (("invoice", "Invoice"), ("purchase_order", "Order"), ("payment", "Payment")):
        if term in ubl_names:
            align("concept", ot, "UBL", term, "close", f"{ot}~UBL:{term}")
    if "GovernmentOrganization" in sg_names:
        align("concept", "agency", "schema.org", "GovernmentOrganization", "close", "agency~schema:GovernmentOrganization")
    if any(c["id"] == "AccountingDocument" for c in eucb.get("classes", [])):
        align("concept", "invoice", "EU-Core-Business", "AccountingDocument", "close", "invoice~m8g:AccountingDocument")
    if any(c["id"] == "PublicOrganisation" for c in eupo.get("classes", [])) \
            and "concept:agency" in ents:
        align("concept", "agency", "EU-Core-Public-Organisation", "PublicOrganisation", "close",
              "agency~m8g:PublicOrganisation")
    if any(c["id"] == "ontology_LegalResource" for c in eups.get("classes", [])) \
            and "concept:document" in ents:
        align("concept", "document", "EU-Core-Public-Service", "ontology_LegalResource", "close",
              "document~cpsv:LegalResource")
    # ISO 20022 messages are message families, not entity classes: `related`, not `close`.
    iso_by_id = {m["id"]: m for m in iso22.get("messages", [])}
    for ot, mid in (("payment", "pacs.008.001.08"), ("invoice", "pain.001.001.09"),
                    ("account", "camt.053.001.08")):
        if mid in iso_by_id and f"concept:{ot}" in ents:
            align("concept", ot, "ISO-20022", mid, "related",
                  f"{ot}~ISO 20022 {mid} ({iso_by_id[mid].get('message')})")
    conn.commit()

    # 5. full term tables
    term_sets = [
        ("schema.org", "schema_", sg_types.get("types", []), lambda t: (t["name"], t["name"], t["iri"])),
        ("FIBO", "fibo_", fibo.get("classes", []), lambda c: (c["name"], c["name"], c["iri"])),
        ("LKIF-Core", "lkif_", lkif.get("classes", []), lambda c: (c, c, "lkif:" + c)),
        ("Akoma-Ntoso", "akn_", akoma.get("elements", []), lambda e: (e, e, "akn:" + e)),
        ("ACTUS", "actus_",
         actus.get("contract_types", []) + [{"name": x} for x in actus.get("terms", [])]
         + [{"name": x} for x in actus.get("states", [])] + [{"name": x} for x in actus.get("events", [])],
         lambda x: (x["name"], x["name"], "actus:" + str(x["name"]))),
        ("UBL", "ubl_", [{"name": n} for n in ubl.get("entities", [])], lambda x: (x["name"], x["name"], "ubl:" + str(x["name"]))),
        ("EU-Core-Business", "eucb_", eucb.get("classes", []), lambda c: (c["id"], c["label"], "m8g:" + c["id"])),
        ("EU-Core-Person", "eucp_", euperson.get("classes", []), lambda c: (c["id"], c["label"], "m8g:" + c["id"])),
        ("EU-Core-Location", "eucl_", euloc.get("classes", []), lambda c: (c["id"], c["label"], "m8g:" + c["id"])),
        ("EU-Core-Public-Organisation", "eupo_", eupo.get("classes", []), lambda c: (c["id"], c["label"], "m8g:" + c["id"])),
        ("EU-Core-Public-Service", "eups_", eups.get("classes", []), lambda c: (c["id"], c["label"], "m8g:" + c["id"])),
        ("ISO-20022", "iso22_", iso22.get("messages", []), lambda m: (m["id"], m.get("message") or m["id"], "iso20022:" + m["id"])),
    ]
    for sid, prefix, items, ex in term_sets:
        for it in items:
            name, body, iri = ex(it)
            ck = prefix + str(name)
            authoring.authoring_create_unit(conn, domain_key=args.domain, kind="concept", external_key=ck,
                body=str(body), operator="import:terms",
                provenance={"source": sid, "source_version": "2026-11-30", "locator": iri})
            authoring.authoring_create_standard_alignment(conn, domain_key=args.domain,
                external_key=f"concept:{ck}#{sid}:{name}", body=str(body), operator="import:terms",
                attrs={"standard": sid, "term": str(name), "relation": "exact", "confidence": 1.0,
                       "evidence": {"source": sid, "quote": str(iri)}})
        conn.commit()

    # Platform glossary (authority=platform): our own controlled terms.
    gl = gloss.get("standard") or {}
    authoring.authoring_create_standard(conn, domain_key=args.domain, standard_id="FD-Glossary",
        body=gl.get("label", "FD-Glossary"), operator="import:glossary",
        attrs={"id": "FD-Glossary", "label": gl.get("label", ""), "authority": "platform",
               "edition": gl.get("edition", "2026-12-01"),
               "source_uri": gl.get("source_uri", "platform-built"),
               "license": "platform-built", "verified_at": gl.get("verified_at", "2026-12-01T00:40:00Z")})
    for t in gloss.get("terms", []):
        ck = "gloss_" + str(t["id"])
        authoring.authoring_create_unit(conn, domain_key=args.domain, kind="concept", external_key=ck,
            body=f"{t.get('name_zh','')} ({t.get('name_en','')})", operator="import:glossary",
            provenance={"source": "FD-Glossary", "source_version": "platform-built", "locator": str(t["id"])})
        align("concept", ck, "FD-Glossary", str(t["id"]), "exact", f"glossary term {t['id']}")
    conn.commit()

    # China-specific local vocab (platform-built structure, not official catalog text)
    for de in china.get("data_elements", []):
        ck = "cn_" + str(de.get("id"))
        authoring.authoring_create_unit(conn, domain_key=args.domain, kind="concept", external_key=ck,
            body=str(de.get("id")), operator="import:china",
            provenance={"source": de.get("registry"), "source_version": "platform-built", "locator": de.get("format")})
        align("concept", ck, de.get("registry"), str(de.get("id")), "exact", f"data-element {de.get('id')} ({de.get('format')})")
    conn.commit()

    rows = conn.execute("SELECT kind, count(*) c FROM knowledge_units WHERE namespace=%s "
                        "AND (tags->>'deleted') IS NULL GROUP BY kind ORDER BY kind", (args.domain,)).fetchall()
    print("domain=%s" % args.domain)
    for r in rows:
        print("  %-20s %d" % (r["kind"], r["c"]))
    conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
