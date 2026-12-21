from datetime import date
from aksjeverdi import edgar

AAR = range(date.today().year - 6, date.today().year)


def _aar(verdier, **kw):
    return {"units": {kw.get("enhet", "USD"): [
        {"start": f"{y}-01-01", "end": f"{y}-12-31", "val": v,
         "form": "10-K", "filed": f"{y+1}-02-15", "fy": y, "fp": "FY"} for y, v in zip(AAR, verdier)]}}


def _balanse(verdier):
    return {"units": {"USD": [{"end": f"{y}-12-31", "val": v, "form": "10-K", "filed": f"{y+1}-02-15"}
                              for y, v in zip(AAR, verdier)]}}


def fakta():
    return {"facts": {"us-gaap": {
        "NetIncomeLoss": _aar([50, 60, 70, 80, 90, 100]),
        "OperatingIncomeLoss": _aar([60, 70, 80, 70, 110, 120]),
        "NetCashProvidedByUsedInOperatingActivities": _aar([60, 70, 80, 90, 100, 110]),
        "PaymentsToAcquirePropertyPlantAndEquipment": _aar([10, 10, 10, 10, 10, 10]),
        "PaymentsOfDividendsCommonStock": _aar([10, 11, 12, 13, 14, 15]),
        "StockholdersEquity": _balanse([400, 400, 400, 400, 400, 500]),
        "LongTermDebt": _balanse([100] * 6),
        "WeightedAverageNumberOfDilutedSharesOutstanding": _aar([10] * 6, enhet="shares"),
    }}}


def test_nokkeltall():
    t = edgar.nokkeltall(fakta())
    assert t["eps"] == 10 and t["fcf_ps"] == 10
    assert t["resultater_7aar"] == [60, 70, 80, 70, 110, 120]
    assert t["gjeld_ek"] == 0.2
    assert t["fcf_serie"] == [50, 60, 70, 80, 90, 100]
    assert t["utbytte_ps"] == 1.5
    assert abs(t["roe"] - (60/400 + 70/400 + 80/400 + 90/400 + 100/500) / 5) < 1e-9


def test_negativt_nettoresultat_teller_som_underskudd():
    f = fakta()
    f["facts"]["us-gaap"]["NetIncomeLoss"] = _aar([50, -5, 70, 80, 90, 100])
    assert edgar.nokkeltall(f)["resultater_7aar"] == [60, -5, 80, 70, 110, 120]


def test_nyere_rapport_enn_companyfacts(monkeypatch):
    import json
    from aksjeverdi import edgar
    svar = {"filings": {"recent": {"form": ["8-K", "10-Q", "10-Q"], "reportDate": ["2026-12-01", "2026-10-31", "2026-08-01"]}}}
    monkeypatch.setattr(edgar, "hent", lambda url: json.dumps(svar))
    assert edgar.nyere_rapport(745732, "2026-08-01") == "2026-10-31"
    assert edgar.nyere_rapport(745732, "2026-10-31") is None
    assert edgar.nyere_rapport(745732, "2026-10-30") is None
