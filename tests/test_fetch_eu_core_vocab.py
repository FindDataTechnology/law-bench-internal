"""fetch_eu_core_vocab.parse_ttl: pure TTL -> classes/properties."""

import importlib.util
from pathlib import Path

_SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "fetch_eu_core_vocab.py"

TTL = '''@prefix owl: <http://www.w3.org/2002/07/owl#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .

<http://data.europa.eu/m8g/PublicOrganisation> a owl:Class;
  rdfs:label "Public Organisation"@en;
  rdfs:comment "An Organization <b>in</b> the public sector."@en .

<http://data.europa.eu/m8g/adminUnit> a owl:ObjectProperty;
  rdfs:label "admin unit"@en;
  rdfs:domain <http://data.europa.eu/m8g/PublicOrganisation>;
  rdfs:range <http://www.w3.org/2004/02/skos/core#Concept> .
'''


def _load():
    spec = importlib.util.spec_from_file_location("fetch_eu_core_vocab", _SCRIPT)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_parse_classes_and_properties():
    mod = _load()
    out = mod.parse_ttl(TTL, namespace="http://data.europa.eu/m8g/")
    assert [c["id"] for c in out["classes"]] == ["PublicOrganisation"]
    assert out["classes"][0]["label"] == "Public Organisation"
    assert out["classes"][0]["comment"] == "An Organization in the public sector."  # tags stripped
    prop = out["properties"][0]
    assert prop["id"] == "adminUnit"
    assert prop["domain"].endswith("PublicOrganisation")
    assert prop["range"].endswith("Concept")


def test_parse_ignores_ontology_header():
    mod = _load()
    assert mod.parse_ttl("@prefix x: <http://x> .\n\n<http://a/Ont> a owl:Ontology .\n",
                         namespace="http://a/") == {"classes": [], "properties": []}
