from aksjeverdi.innside import les_form4

MAL = """<?xml version="1.0"?>
<ownershipDocument>
  <issuer><issuerCik>{utsteder}</issuerCik><issuerName>Test</issuerName></issuer>
  <reportingOwner>
    <reportingOwnerId><rptOwnerCik>0000882095</rptOwnerCik><rptOwnerName>GILEAD SCIENCES, INC.</rptOwnerName></reportingOwnerId>
    <reportingOwnerRelationship><isTenPercentOwner>1</isTenPercentOwner></reportingOwnerRelationship>
  </reportingOwner>
  <nonDerivativeTable>
    <nonDerivativeTransaction>
      <transactionDate><value>2026-12-14</value></transactionDate>
      <transactionCoding><transactionCode>S</transactionCode></transactionCoding>
      <transactionAmounts>
        <transactionShares><value>100</value></transactionShares>
        <transactionPricePerShare><value>10</value></transactionPricePerShare>
      </transactionAmounts>
    </nonDerivativeTransaction>
  </nonDerivativeTable>
</ownershipDocument>"""


def test_handel_i_annet_selskap_telles_ikke():
    # Gilead (CIK 882095) selger aksjer i Arcus (CIK 1724521): ikke innsidehandel i Gilead
    assert les_form4(MAL.format(utsteder="0001724521"), 882095) == []


def test_handel_i_egne_aksjer_telles():
    h = les_form4(MAL.format(utsteder="0000882095"), 882095)
    assert len(h) == 1 and h[0]["type"] == "salg" and h[0]["beloep"] == 1000


def test_uten_cik_telles_alt():
    assert len(les_form4(MAL.format(utsteder="0001724521"))) == 1
