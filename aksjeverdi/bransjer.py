"""Norske navn på GICS-sektorer og -bransjer (sub-industry) i S&P 500. Ukjente navn vises på engelsk."""

SEKTOR = {
    "Information Technology": "Informasjonsteknologi", "Health Care": "Helse", "Industrials": "Industri",
    "Consumer Discretionary": "Forbruksvarer (sykliske)", "Consumer Staples": "Dagligvarer og basisvarer",
    "Communication Services": "Kommunikasjon og medier", "Energy": "Energi", "Materials": "Materialer og råvarer",
    "Utilities": "Kraft og forsyning", "Real Estate": "Eiendom", "Financials": "Finans",
}

BRANSJE = {
    "Advertising": "Reklame", "Aerospace & Defense": "Luftfart og forsvar",
    "Agricultural & Farm Machinery": "Landbruksmaskiner", "Agricultural Products & Services": "Landbruksprodukter",
    "Air Freight & Logistics": "Flyfrakt og logistikk", "Apparel Retail": "Klesbutikker",
    "Apparel, Accessories & Luxury Goods": "Klær, tilbehør og luksusvarer", "Application Software": "Programvare (applikasjoner)",
    "Automobile Manufacturers": "Bilprodusenter", "Automotive Parts & Equipment": "Bildeler og utstyr",
    "Automotive Retail": "Bilforhandlere og bildeler", "Biotechnology": "Bioteknologi", "Broadcasting": "Kringkasting",
    "Broadline Retail": "Bred detaljhandel og netthandel", "Building Products": "Byggevarer", "Cable & Satellite": "Kabel- og satellitt-TV",
    "Cargo Ground Transportation": "Godstransport på vei", "Casinos & Gaming": "Kasino og spill",
    "Commodity Chemicals": "Basiskjemikalier", "Communications Equipment": "Kommunikasjonsutstyr",
    "Computer & Electronics Retail": "Elektronikkbutikker", "Construction & Engineering": "Bygg og anlegg",
    "Construction Machinery & Heavy Transportation Equipment": "Anleggsmaskiner og tunge kjøretøy",
    "Construction Materials": "Byggematerialer", "Consumer Electronics": "Forbrukerelektronikk",
    "Consumer Staples Merchandise Retail": "Lavpris- og varehus", "Copper": "Kobber", "Data Center REITs": "Datasentre (eiendom)",
    "Data Processing & Outsourced Services": "Databehandling og utsetting av tjenester", "Distillers & Vintners": "Brennevin og vin",
    "Distributors": "Distributører", "Diversified Support Services": "Støttetjenester",
    "Electric Utilities": "Strømselskaper", "Electrical Components & Equipment": "Elektriske komponenter og utstyr",
    "Electronic Components": "Elektroniske komponenter", "Electronic Equipment & Instruments": "Elektronisk utstyr og instrumenter",
    "Electronic Manufacturing Services": "Kontraktsproduksjon av elektronikk",
    "Environmental & Facilities Services": "Avfall, miljø og driftstjenester",
    "Fertilizers & Agricultural Chemicals": "Gjødsel og landbrukskjemikalier", "Food Distributors": "Matgrossister",
    "Food Retail": "Dagligvarebutikker", "Footwear": "Sko", "Gas Utilities": "Gassdistribusjon", "Gold": "Gull",
    "Health Care Distributors": "Helsegrossister", "Health Care Equipment": "Medisinsk utstyr",
    "Health Care Facilities": "Sykehus og klinikker", "Health Care REITs": "Helseeiendom",
    "Health Care Services": "Helsetjenester", "Health Care Supplies": "Medisinske forbruksvarer",
    "Health Care Technology": "Helseteknologi", "Heavy Electrical Equipment": "Tungt elektrisk utstyr",
    "Home Improvement Retail": "Byggvarehus", "Homebuilding": "Boligbygging", "Homefurnishing Retail": "Møbel- og interiørbutikker",
    "Hotel & Resort REITs": "Hotelleiendom", "Hotels, Resorts & Cruise Lines": "Hotell, feriesteder og cruise",
    "Household Appliances": "Husholdningsapparater", "Household Products": "Husholdningsprodukter",
    "Human Resource & Employment Services": "Bemanning og HR-tjenester", "IT Consulting & Other Services": "IT-rådgivning og -tjenester",
    "Independent Power Producers & Energy Traders": "Kraftprodusenter og krafthandel", "Industrial Conglomerates": "Industrikonglomerater",
    "Industrial Gases": "Industrigasser", "Industrial Machinery & Supplies & Components": "Industrimaskiner og komponenter",
    "Industrial REITs": "Industri- og lagereiendom", "Integrated Oil & Gas": "Integrerte olje- og gasselskaper",
    "Integrated Telecommunication Services": "Telekom", "Interactive Home Entertainment": "Dataspill",
    "Interactive Media & Services": "Søk og sosiale medier", "Internet Services & Infrastructure": "Internettjenester og infrastruktur",
    "Leisure Products": "Fritidsprodukter", "Life Sciences Tools & Services": "Laboratorieutstyr og -tjenester",
    "Managed Health Care": "Helseforsikring", "Metal, Glass & Plastic Containers": "Emballasje (metall, glass, plast)",
    "Movies & Entertainment": "Film og underholdning", "Multi-Family Residential REITs": "Utleieleiligheter (eiendom)",
    "Multi-Utilities": "Strøm og gass", "Office REITs": "Kontoreiendom", "Oil & Gas Equipment & Services": "Oljeservice",
    "Oil & Gas Exploration & Production": "Leting og produksjon av olje og gass",
    "Oil & Gas Refining & Marketing": "Raffinering og salg av drivstoff", "Oil & Gas Storage & Transportation": "Rørledninger og lagring av olje og gass",
    "Other Specialized REITs": "Spesialisert eiendom", "Other Specialty Retail": "Spesialbutikker",
    "Packaged Foods & Meats": "Matvarer", "Paper & Plastic Packaging Products & Materials": "Emballasje (papir og plast)",
    "Passenger Airlines": "Flyselskaper", "Passenger Ground Transportation": "Persontransport", "Personal Care Products": "Personlig pleie",
    "Pharmaceuticals": "Legemidler", "Publishing": "Forlag", "Rail Transportation": "Jernbane",
    "Real Estate Services": "Eiendomstjenester", "Research & Consulting Services": "Analyse og rådgivning",
    "Restaurants": "Restauranter", "Retail REITs": "Handelseiendom", "Self-Storage REITs": "Lagerhotell",
    "Semiconductor Materials & Equipment": "Utstyr for halvlederproduksjon", "Semiconductors": "Halvledere",
    "Single-Family Residential REITs": "Utleieboliger (eiendom)", "Soft Drinks & Non-alcoholic Beverages": "Brus og alkoholfrie drikker",
    "Specialized Consumer Services": "Forbrukertjenester", "Specialty Chemicals": "Spesialkjemikalier", "Steel": "Stål",
    "Systems Software": "Programvare (systemer)", "Technology Distributors": "Teknologigrossister",
    "Technology Hardware, Storage & Peripherals": "Datamaskiner, lagring og tilbehør", "Telecom Tower REITs": "Telemaster (eiendom)",
    "Timber REITs": "Skog (eiendom)", "Tobacco": "Tobakk", "Trading Companies & Distributors": "Handels- og grossistselskaper",
    "Water Utilities": "Vannforsyning", "Wireless Telecommunication Services": "Mobiltelefoni",
}


def sektor_no(s):
    return SEKTOR.get(s, s)


def bransje_no(b):
    return BRANSJE.get(b, b) if b else None
