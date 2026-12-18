"""S&P 500-listen (ticker, navn, GICS-sektor, CIK)."""
import csv, io, json
from .http import hent

KILDE = "https://raw.githubusercontent.com/datasets/s-and-p-500-companies/main/data/constituents.csv"

# GICS-sektor -> type selskap for valg av langsiktig vekst g
SYKLISKE = {"Energy", "Materials"}


SEC_TICKERE = "https://www.sec.gov/files/company_tickers.json"


def sp500():
    tekst = hent(KILDE).decode("utf-8")
    try:  # SECs egen ticker->CIK-liste er mest pålitelig
        sec = {v["ticker"].upper(): int(v["cik_str"]) for v in json.loads(hent(SEC_TICKERE)).values()}
    except Exception:
        sec = {}
    ut = []
    for rad in csv.DictReader(io.StringIO(tekst)):
        ut.append({"ticker": rad["Symbol"].strip(), "navn": rad["Security"].strip(),
                   "sektor": rad["GICS Sector"].strip(), "cik": sec.get(rad["Symbol"].strip().replace(".", "-"), int(rad["CIK"]))})
    return ut
