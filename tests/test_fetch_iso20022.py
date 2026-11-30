"""fetch_iso20022.parse_xsd: structure only, message unwrapped from Document."""

import importlib.util
from pathlib import Path

_SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "fetch_iso20022.py"

XSD = """<?xml version="1.0"?>
<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema">
  <xs:element name="Document" type="Document"/>
  <xs:complexType name="Document">
    <xs:sequence>
      <xs:element name="CstmrCdtTrfInitn" type="CustomerCreditTransferInitiationV09"/>
    </xs:sequence>
  </xs:complexType>
  <xs:complexType name="CustomerCreditTransferInitiationV09">
    <xs:sequence>
      <xs:element name="GrpHdr" type="GroupHeader85"/>
      <xs:element name="PmtInf" type="PaymentInstruction30" maxOccurs="unbounded"/>
    </xs:sequence>
  </xs:complexType>
</xs:schema>
"""


def _load():
    spec = importlib.util.spec_from_file_location("fetch_iso20022", _SCRIPT)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_message_unwrapped_from_document():
    mod = _load()
    out = mod.parse_xsd(XSD, message_id="pain.001.001.09")
    assert out["root"] == "Document"
    assert out["message"] == "CstmrCdtTrfInitn"
    assert out["top_level_elements"] == ["GrpHdr", "PmtInf"]  # names only


def test_message_id_from_filename():
    mod = _load()
    assert mod.message_id_from_filename(Path("camt.053.001.08.xsd")) == "camt.053.001.08"
