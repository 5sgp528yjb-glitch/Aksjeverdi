"""S&P 500-listen (ticker, navn, GICS-sektor, CIK)."""
import csv, io, json, sys
from .http import hent

KILDE = "https://raw.githubusercontent.com/datasets/s-and-p-500-companies/main/data/constituents.csv"

# GICS-sektor -> type selskap for valg av langsiktig vekst g
SYKLISKE = {"Energy", "Materials"}


SEC_TICKERE = "https://www.sec.gov/files/company_tickers.json"


def sp500():
    tekst = hent(KILDE).decode("utf-8")
    try:  # SECs egen ticker->CIK-liste er mest pålitelig
        sec = {v["ticker"].upper(): int(v["cik_str"]) for v in json.loads(hent(SEC_TICKERE)).values()}
    except Exception as e:
        print(f"Fikk ikke SECs ticker-liste ({e}), bruker CIK fra S&P-listen", file=sys.stderr)
        sec = {}
    ut = []
    for rad in csv.DictReader(io.StringIO(tekst)):
        ut.append({"ticker": rad["Symbol"].strip(), "navn": rad["Security"].strip(),
                   "sektor": rad["GICS Sector"].strip(),
                   "bransje": (rad.get("GICS Sub-Industry") or "").strip() or None, "cik": sec.get(rad["Symbol"].strip().replace(".", "-"), int(rad["CIK"]))})
    return ut
