"""S&P 500-listen (ticker, navn, GICS-sektor, CIK)."""
import csv, io
from .http import hent

KILDE = "https://raw.githubusercontent.com/datasets/s-and-p-500-companies/main/data/constituents.csv"

# GICS-sektor -> type selskap for valg av langsiktig vekst g
SYKLISKE = {"Energy", "Materials"}


def sp500():
    tekst = hent(KILDE).decode("utf-8")
    ut = []
    for rad in csv.DictReader(io.StringIO(tekst)):
        ut.append({"ticker": rad["Symbol"].strip(), "navn": rad["Security"].strip(),
                   "sektor": rad["GICS Sector"].strip(), "cik": int(rad["CIK"])})
    return ut
