"""Amerikanske selskaper: S&P 500-listen (ticker, navn, GICS-sektor, CIK) og de andre i usa.csv.

usa.csv har amerikanske selskaper utenfor S&P 500 med over 1 mrd. dollar i fri flyt (børsverdien av aksjene som ikke eies av
innsidere og store eiere, slik selskapet oppgir den i årsrapporten til SEC). Banker, forsikring og andre finansselskaper er
ikke med. Sektor og bransje er fra Yahoo, med sektornavnene fra GICS. Listen ble laget i desember 2026 og bør lages på nytt
omtrent én gang i året. Kjøringen hver lørdag skriver ut selskaper i indeksene som mangler (se indekser.py).
"""
import csv, io, json, os, sys
from .http import hent

KILDE = "https://raw.githubusercontent.com/datasets/s-and-p-500-companies/main/data/constituents.csv"

# GICS-sektor -> type selskap for valg av langsiktig vekst g
SYKLISKE = {"Energy", "Materials"}


SEC_TICKERE = "https://www.sec.gov/files/company_tickers.json"

# Selskaper som har fått nytt SEC-nummer der S&P-listen ikke har det gamle: regnskapshistorikken ligger under det gamle
GAMLE_CIK = {"XOM": [34088]}


def sp500():
    tekst = hent(KILDE).decode("utf-8")
    try:  # SECs egen ticker->CIK-liste er mest pålitelig
        sec = {v["ticker"].upper(): int(v["cik_str"]) for v in json.loads(hent(SEC_TICKERE)).values()}
    except Exception as e:
        print(f"Fikk ikke SECs ticker-liste ({e}), bruker CIK fra S&P-listen", file=sys.stderr)
        sec = {}
    ut = []
    for rad in csv.DictReader(io.StringIO(tekst)):
        t = rad["Symbol"].strip()
        cik = sec.get(t.replace(".", "-"), int(rad["CIK"]))
        alt = [c for c in [int(rad["CIK"]), *GAMLE_CIK.get(t, [])] if c != cik]
        ut.append({"cik_alt": sorted(set(alt)), "ticker": rad["Symbol"].strip(), "navn": rad["Security"].strip(),
                   "sektor": rad["GICS Sector"].strip(),
                   "bransje": (rad.get("GICS Sub-Industry") or "").strip() or None, "cik": sec.get(rad["Symbol"].strip().replace(".", "-"), int(rad["CIK"]))})
    return ut


USA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "usa.csv")


# Selskaper i usa.csv der modellen gir en verdi som er langt fra riktig, med grunnen som vises på siden. De står fortsatt i
# listen, så de finnes i søket og telles med i indeksene.
DELEID = ("regnskapet viser hele virksomheten, men aksjene på børsen eier bare en del av den, så kontantstrømmen per aksje "
          "blir for høy")
UTELATT = {
    "CAR": "kjøp av biler til utleie er ikke med i investeringene i tallene fra SEC, så fri kontantstrøm blir altfor høy",
    "CWEN": DELEID,
    "HESM": DELEID,
    "PAGP": "eier bare en del av Plains All American, men regnskapet viser hele selskapet, så kontantstrømmen per aksje blir for høy",
}


def usa(utelat=()):
    """Selskapene i usa.csv på samme form som sp500(), uten SEC-numrene i `utelat` (allerede med, f.eks. kommet inn i S&P 500)."""
    with open(USA, encoding="utf-8", newline="") as f:
        return [{"cik_alt": [], "ticker": r["ticker"], "navn": r["navn"], "sektor": r["sektor"], "bransje": r["bransje"] or None,
                 "cik": int(r["cik"]), **({"utelatt": UTELATT[r["ticker"]]} if r["ticker"] in UTELATT else {})}
                for r in csv.DictReader(f, delimiter=";") if int(r["cik"]) not in utelat]
