#!/usr/bin/env python3
"""
Jobwatch collector for Sarandeep.

Runs every morning on GitHub Actions. Pulls metallurgy / materials / testing / quality / PhD roles
from free official APIs and Apify actors, filters them to the 8 target countries, scores each one
against profile.json, flags companies already applied to (data/applied.json), builds CV-tailoring
hints, and writes jobs.json for the dashboard (index.html).

Rule: every source is isolated. If one fails it is logged in the status bar and the run continues.
The previous jobs.json is merged forward so a bad day never empties the board.
"""

import os, re, json, html, base64, datetime, traceback
import requests

from common import company_key, role_key, h

HERE = os.path.dirname(os.path.abspath(__file__))
P = lambda *a: os.path.join(HERE, *a)
APIFY_TOKEN = os.environ.get("APIFY_TOKEN", "").strip()
NOW = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
TODAY = NOW.strftime("%Y-%m-%d")

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36",
      "Accept": "application/json, text/html;q=0.9"}


def scrub(text):
    """Never let a token reach a committed file or the log."""
    text = re.sub(r"apify_api_[A-Za-z0-9]{20,}", "[redacted]", text)
    if APIFY_TOKEN:
        text = text.replace(APIFY_TOKEN, "[redacted]")
    return text


def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


CFG = load_json(P("config.json"), {})
PROFILE = load_json(P("profile.json"), {})
APPLIED = load_json(P("data", "applied.json"), {"companies": {}, "roles": {}})
SET = CFG.get("settings", {})
TARGETS = set(SET.get("target_countries", ["DE", "AT", "CH", "SE", "BE", "NL", "LU", "FR"]))
DESC_KEEP = SET.get("desc_chars_kept", 2500)

# ---------------------------------------------------------------------------
# Country detection
# ---------------------------------------------------------------------------
COUNTRY_WORDS = {
    "DE": ["germany", "deutschland", "allemagne", "tyskland", "duitsland"],
    "AT": ["austria", "österreich", "oesterreich", "autriche"],
    "CH": ["switzerland", "schweiz", "suisse", "svizzera"],
    "SE": ["sweden", "sverige", "schweden", "suède"],
    "BE": ["belgium", "belgië", "belgie", "belgique", "belgien"],
    "NL": ["netherlands", "nederland", "niederlande", "pays-bas", "holland"],
    "LU": ["luxembourg", "luxemburg"],
    "FR": ["france", "frankreich"],
}
OTHER_COUNTRIES = ["united states", "usa", "india", "china", "united kingdom", "england", "poland", "polska", "italy", "italia",
                   "spain", "españa", "finland", "norway", "denmark", "czech", "romania", "hungary", "slovakia", "portugal",
                   "canada", "mexico", "brazil", "japan", "korea", "singapore", "turkey", "türkiye", "ireland", "greece"]


def detect_country(loc, hint=""):
    low = " " + (loc or "").lower() + " "
    for cc, words in COUNTRY_WORDS.items():
        if any(w in low for w in words):
            return cc
    m = re.search(r",\s*([A-Za-z]{2})\s*$", loc or "")
    if m and m.group(1).upper() in TARGETS:
        return m.group(1).upper()
    if any(w in low for w in OTHER_COUNTRIES):
        return "XX"
    return (hint or "").upper()

# ---------------------------------------------------------------------------
# Filters
# ---------------------------------------------------------------------------
TARGET_ROLE = ["engineer", "ingenieur", "ingénieur", "ingenjör", "metallurg", "métallurg", "material", "werkstoff", "matériaux",
               "process", "prozess", "verfahren", "procédé", "quality", "qualität", "qualitaet", "qualité", "kvalitet", "qs-", "qm-",
               "r&d", "research", "forschung", "entwicklung", "development", "développement", "scientist", "wissenschaft",
               "phd", "ph.d", "doktorand", "doctoral", "promotion", "doctorant", "postdoc", "research associate", "research assistant",
               "labor", "laboratory", "lab ", "prüf", "testing", "tester", "metallograph", "analytik", "analyst", "produkt", "product",
               "production", "produktion", "casting", "gieß", "giess", "foundry", "walz", "rolling", "umform", "forming",
               "heat treat", "wärmebehandlung", "corrosion", "korrosion", "steel", "stahl", "laborant", "technician", "techniker"]
EXCLUDE_ROLE = ["sales", "vertrieb", "vente", "account manager", "key account", "business development", "einkauf", "purchas",
                "procurement", "buyer", "controller", "accountant", "buchhalt", "finance", "recruit", "human resources", "hr business",
                "marketing", "software", "developer", "entwickler software", "it-", " it ", "data scientist", "sap consultant",
                "electrician", "elektriker", "elektroniker", "mechatroniker", "schlosser", "welder", "schweißer", "operator", "bediener",
                "fahrer", "driver", "lager", "warehouse", "reinigung", "helfer", "verkäufer", "kaufmann", "kauffrau",
                "head of", "director", "direktor", "vice president", "geschäftsführer", "abteilungsleiter", "bereichsleiter", "chief",
                "werkstudent", "working student", "praktikum", "praktikant", "internship", " intern ", "ausbildung", "azubi",
                "apprentice", "duales studium", "dual student", "abschlussarbeit", "masterarbeit", "bachelorarbeit", "thesis",
                "stage ", "alternance", "examensarbete", "hilfskraft", "studentische", "student assistant", "schüler",
                "professor", "professur", "lecturer", "dozent", "leitung", "leiter ", "leiter/", "leiterin"]


DOMAIN_TITLE = ["metallurg", "métallurg", "material", "werkstoff", "matériau", "materiaal", "steel", "stahl", "stål", "acier", "staal",
                "metal", "alloy", "legier", "quality", "qualität", "qualitaet", "qualité", "kvalitet", "kwaliteit", "qs-", "qm-",
                "process", "prozess", "procédé", "verfahren", "processingenjör", "prüf", "test engineer", "testing", "tester",
                "labor", "laborat", "metallograph", "corrosion", "korrosion", "casting", "gieß", "giess", "foundry", "fonderie",
                "forging", "schmied", "rolling", "walz", "umform", "forming", "heat treat", "wärmebehandl", "weld", "schweiß",
                "phd", "ph.d", "doktorand", "doctoral", "doctorant", "promotion", "postdoc", "wissenschaftlich", "research",
                "forschung", "r&d", "entwicklung", "development engineer", "production engineer", "produktion", "fertigung",
                "failure", "schaden", "analytik", "werkstofftechn", "surface", "oberfläche", "coating", "beschichtung"]
IT_TITLE = ["software", "cloud", "data ", "data-", "daten", "devops", "network", "netzwerk", "security", "cyber", "kubernetes",
            "linux", "sap ", "machine learning", "ml ", "mlops", "ai ", " ki ", "frontend", "backend", "full stack", "fullstack",
            "web", "platform engineer", "embedded", "firmware", "electrical", "electronic", "elektro", "elektronik", "it ",
            "it-", "informatik", "database", "site reliability", "test automation", "testautomat", "app ", "ui ", "ux ",
            "bioinformatic", "biolog", "medical", "medizin", "pharma", "clinical", "klinisch", "food", "lebensmittel",
            "accounting", "account", "economics", "finance", "law ", "recht", "beton", "concrete", "asphalt", "holz", "wood",
            "textil", "arbeiter", "worker", "helfer", "monteur", "fahrer", "pflege", "nurse"]
METAL_DOMAIN = ["steel", "stahl", "stål", "acier", "staal", "metal", "metall", "alloy", "legierung", "metallurg", "werkstoff",
                "materials science", "materialwissenschaft", "materials engineering", "casting", "gieß", "giess", "foundry", "forging",
                "schmied", "rolling mill", "walzwerk", "umformtechnik", "welding", "schweiß", "heat treatment", "wärmebehandlung",
                "corrosion", "korrosion", "aluminium", "aluminum", "titan", "nickel", "copper", "kupfer", "powder metallurgy",
                "pulvermetallurgie", "metallograph", "slag", "schlacke", "superalloy", "hardness", "härteprüf", "fractograph",
                "microstructure", "gefüge", "mikrostruktur", "sem-eds", "rem-edx", "materialprüf", "werkstoffprüf", "materials testing"]


def keep_job(j):
    title = " " + j["t"].lower() + " "
    if not any(k in title for k in TARGET_ROLE) or not any(k in title for k in DOMAIN_TITLE):
        return False
    if any(k in title for k in EXCLUDE_ROLE) or any(k in title for k in IT_TITLE):
        return False
    return j.get("country") in TARGETS


# ---------------------------------------------------------------------------
# Scoring
# ---------------------------------------------------------------------------
# (label, weight, terms) matched against title + description in DE/EN/FR/SV/NL.
CONCEPTS = [
    ("Steel", 10, ["steel", "stahl", "acier", "stål", "staal", "edelstahl", "100cr6"]),
    ("Steelmaking / sec. metallurgy", 14, ["steelmaking", "stahlerzeugung", "stahlwerk", "steel plant", "electric arc", "lichtbogenofen", "eaf",
                                          "ladle", "pfanne", "secondary metall", "sekundärmetall", "vacuum degas", "vakuum", "aciérie", "stålverk", "converter", "konverter"]),
    ("Metallurgy", 14, ["metallurg", "métallurg", "metallurgi", "metal powder", "metallpulver", "alloy", "legierung"]),
    ("Materials", 12, ["material", "werkstoff", "matériau", "materiaal"]),
    ("Testing / characterisation", 14, ["werkstoffprüf", "materialprüf", "werkstofftechnische prüf", "werkstoffuntersuch", "materials testing", "material testing", "prüflabor", "hardness", "härte",
                                       "tensile", "zugversuch", "metallograph", "metallografie", "schliff", "sem", "rem", "edx", "eds", "microscop",
                                       "mikroskop", "spectrom", "spektrom", "ndt", "zfp", "prüflabor", "werkstofflabor", "materials lab"]),
    ("Failure analysis", 10, ["failure analysis", "schadensanalyse", "schadensfall", "schadensursache", "bauteilfehler", "fehleranalyse", "damage", "fractograph", "root cause", "ursachenanalyse"]),
    ("Inclusions / cleanliness", 10, ["inclusion", "einschl", "reinheitsgrad", "cleanliness"]),
    ("Slag / thermodynamics", 10, ["slag", "schlacke", "laitier", "factsage", "thermo-calc", "thermodynam", "calphad"]),
    ("Forming / casting / heat treatment", 8, ["rolling", "walz", "umform", "forming", "forging", "schmied", "casting", "gieß", "giess",
                                              "strangguss", "heat treatment", "wärmebehandlung", "härterei"]),
    ("Corrosion", 8, ["corrosion", "korrosion"]),
    ("Quality (QA/QC/CAPA)", 10, ["quality", "qualität", "qualité", "kvalitet", "kwaliteit", "capa", "8d", "fmea", "wareneingang",
                                 "incoming inspection", "supplier quality", "lieferant", "iso 9001", "iatf"]),
    ("Process optimisation", 10, ["process engineer", "prozessingenieur", "verfahrensingenieur", "process optimi", "prozessoptimierung",
                                  "ingénieur procédé", "processingenjör", "continuous improvement"]),
    ("R&D / PhD / research", 10, ["research", "forschung", "r&d", "entwicklung", "doktorand", "phd", "promotion", "doctoral", "doctorant",
                                  "wissenschaftlich", "recherche", "forskning"]),
    ("Data analysis", 4, ["data analysis", "datenanalyse", "excel", "statisti", "kpi"]),
]
LEVEL = ["entry level", "entry-level", "junior", "graduate", "absolvent", "berufseinsteiger", "young professional", "trainee",
         "jeune diplômé", "nyutexaminerad", "starter", "0-2 years", "0-3 years", "first professional"]
AGENCY = ["€/std", "€ / std", "euro/std", "/stunde", "pro stunde", "arbeitnehmerüberlassung", "zeitarbeit", "personaldienstleist",
          "personalservice", "personal gmbh", "personalmanagement", "manpower", "randstad", "adecco", "persona service", "ferchau",
          "expertum", "jobwolf", "dekra arbeit", "synergie personal", "temperso", "cavio", "kdw hr", "epos personal", "alphaconsult",
          "akkodis", "apero gmbh", "jobag", "arnold gmbh", "geat mbh", "iSK gmbh".lower(), "younivers"]
SPONSOR = ["visa sponsorship", "visa support", "relocation support", "relocation package", "work permit support", "sponsor your visa",
           "relocation assistance", "we support relocation", "umzugsunterstützung"]
SENIOR = ["senior", "lead ", "teamleiter", "team lead", "gruppenleiter", "principal", "manager", "leiter", "meister", "expert", "experte"]
EXPERIENCE = [r"\b([5-9]|1[0-9])\+?\s*(years|jahre|ans|år)", r"mindestens\s+([5-9])\s+jahre", r"mehrjährige", r"langjährige",
              r"several years", r"extensive experience",
              r"(minst|mindestens|at least|minimum)\s+(fem|fünf|five|sechs|six|sex)\s", r"minst\s+[5-9]\s+år"]
GERMAN_HIGH = ["verhandlungssicher", "fließend deutsch", "fliessend deutsch", "sehr gute deutsch", "deutsch c1", "deutsch c2",
               "deutsch auf muttersprach", "muttersprache deutsch", "fluent german", "native german", "german (c1", "german c1",
               "exzellente deutsch", "hervorragende deutsch"]
LANG_ASK = [("Swedish asked", ["svenska", "swedish", "schwedisch"]), ("French asked", ["français", "francais", "french", "französisch"]),
            ("Dutch asked", ["nederlands", "dutch", "niederländisch"])]

TRACKS = [
    ("PhD & Research", ["phd", "ph.d", "doktorand", "doctoral", "doctorant", "promotion", "postdoc", "wissenschaftliche", "wissenschaftlicher",
                        "research associate", "research assistant", "scientist", "researcher", "doktorand"]),
    ("Testing & Lab", ["prüf", "testing", "tester", "labor", "laborat", "lab ", "metallograph", "analytik", "failure analysis",
                       "schadensanalyse", "technician", "techniker"]),
    ("Quality", ["quality", "qualität", "qualitaet", "qualité", "kvalitet", "kwaliteit", "qs-", "qm-", "supplier"]),
    ("Metallurgy & Process", ["metallurg", "process", "prozess", "verfahren", "procédé", "steelmaking", "stahlwerk", "casting", "gieß",
                              "giess", "rolling", "walz", "umform", "heat treat", "wärmebehandlung"]),
    ("Materials", ["material", "werkstoff", "matériau", "r&d", "entwicklung", "development", "corrosion", "korrosion"]),
]

FR_STOP = [" le ", " la ", " les ", " des ", " une ", " pour ", " vous ", " nous ", " avec ", " dans ", " est ", " du ", " votre "]
DE_STOP = [" und ", " der ", " die ", " das ", " mit ", " für ", " sie ", " wir ", " ihre ", " eine ", " von ", " bei ", " zur "]
EN_STOP = [" the ", " and ", " for ", " you ", " with ", " are ", " our ", " will ", " your ", " we ", " of "]
SV_STOP = [" och ", " att ", " som ", " för ", " med ", " är ", " vi ", " du ", " på ", " till "]
NL_STOP = [" de ", " het ", " een ", " en ", " voor ", " met ", " wij ", " jij ", " je ", " zijn ", " van "]


def guess_lang(text):
    t = " " + (text or "").lower() + " "
    counts = {lang: sum(t.count(w) for w in stops) for lang, stops in
              [("en", EN_STOP), ("de", DE_STOP), ("fr", FR_STOP), ("sv", SV_STOP), ("nl", NL_STOP)]}
    lang, n = max(counts.items(), key=lambda x: x[1])
    return lang if n >= 3 else ""


def has(text, terms):
    for t in terms:
        if len(t) <= 4 and t.isalnum():                 # short acronyms (sem, eds, eaf...) need word boundaries
            if re.search(r"(?<![a-z0-9])" + re.escape(t) + r"(?![a-z0-9])", text):
                return True
        elif t in text:
            return True
    return False


def score(j, desc):
    title = " " + j["t"].lower() + " "
    text = " " + (j["t"] + " " + desc).lower() + " "
    co_text = " " + (j["co"] + " " + j["t"]).lower() + " "
    total, tags, flags = 30, [], []
    for label, w, terms in CONCEPTS:
        if has(text, terms):
            total += w
            tags.append(label)
    if has(title, LEVEL) or has(text, ["berufseinsteiger", "absolvent", "graduate", "entry level", "entry-level"]):
        total += 8
        flags.append("Entry level")
    if has(text, SPONSOR):
        total += 5
        flags.append("Mentions visa/relocation support")
    if has(title, ["ingenieur", "engineer", "ingénieur", "ingenjör", "metallurg", "wissenschaftlich", "scientist", "doktorand",
                   "phd", "research associate", "researcher", "werkstoffwissenschaft"]):
        total += 14
    elif has(title, ["prüfer", "pruefer", "techniker", "technician", "mitarbeiter"]):
        total -= 4
    if has(co_text, AGENCY) or has(text, ["arbeitnehmerüberlassung", "zeitarbeit"]):
        total -= 8
        flags.append("Temp agency / Zeitarbeit: check visa rules")
    if has(title, SENIOR):
        total -= 20
        flags.append("Senior title")
    if any(re.search(p, text) for p in EXPERIENCE):
        total -= 8
        flags.append("Asks for 5+ / several years")
    if has(text, GERMAN_HIGH):
        total -= 6
        flags.append("German C1+ asked")
    for label, terms in LANG_ASK:
        if has(text, terms) and j["country"] != "DE":
            flags.append(label)
    lang = guess_lang(desc) or guess_lang(j["t"])
    if lang == "en":
        total += 4
    if not has(text, METAL_DOMAIN):                 # nothing about metals/materials anywhere: not your field
        total = min(total, 30)
        flags.append("No metals/materials content")
    return max(0, min(100, total)), tags[:5], flags, lang


def track_of(j, desc):
    title = " " + j["t"].lower() + " "
    for name, kws in TRACKS:
        if has(title, kws):
            return name
    text = " " + desc.lower() + " "
    for name, kws in TRACKS:
        if has(text, kws):
            return name
    return "Production & General"

# ---------------------------------------------------------------------------
# CV tailoring hints (rule based, uses only real CV facts from profile.json)
# ---------------------------------------------------------------------------
TAG_FOR = {"Steelmaking / sec. metallurgy": "steelmaking", "Metallurgy": "steelmaking", "Testing / characterisation": "testing",
           "Failure analysis": "rca", "Inclusions / cleanliness": "inclusion", "Quality (QA/QC/CAPA)": "quality",
           "Process optimisation": "process", "R&D / PhD / research": "research", "Data analysis": "data", "Materials": "materials"}


def tailor(j, desc, tags):
    text = " " + (j["t"] + " " + desc).lower() + " "
    match = [s["label"] for s in PROFILE.get("skills", []) if has(text, s["terms"])]
    gaps = [label for label, terms in PROFILE.get("gap_terms", []) if has(text, terms)]
    tr = PROFILE.get("tracks", {}).get(j["track"], {})
    de = j.get("lang") == "de" or (j.get("lang") == "" and j["country"] in ("DE", "AT", "CH"))
    want = {TAG_FOR[t] for t in tags if t in TAG_FOR}
    bullets = PROFILE.get("bullets", [])
    lead = list(tr.get("lead", []))
    ranked = sorted(bullets, key=lambda b: -len(want & set(b["tags"])))
    for b in ranked:
        if b["id"] not in lead and want & set(b["tags"]):
            lead.append(b["id"])
    lead = lead[:4]
    by_id = {b["id"]: b for b in bullets}
    k = "de" if de else "en"
    return {
        "lang": k,
        "headline": tr.get("headline_" + k, ""),
        "summary": tr.get("summary_" + k, ""),
        "lead": [by_id[i][k] for i in lead if i in by_id],
        "match": match[:12],
        "gaps": gaps[:8],
    }

# ---------------------------------------------------------------------------
# Job construction
# ---------------------------------------------------------------------------
def clean(s):
    s = html.unescape(re.sub(r"<[^>]+>", " ", str(s or "")))
    return re.sub(r"\s+", " ", s).strip()


def norm_date(v):
    if not v:
        return ""
    v = str(v)
    if re.fullmatch(r"\d{12,13}", v):                      # epoch millis
        return datetime.datetime.utcfromtimestamp(int(v) / 1000).strftime("%Y-%m-%d")
    m = re.search(r"\d{4}-\d{2}-\d{2}", v)
    if m:
        return m.group(0)
    low = v.lower()
    m2 = re.search(r"(\d+)\+?\s*(day|tag|d\b)", low)
    days = int(m2.group(1)) if m2 else 0
    m3 = re.search(r"(\d+)\s*(week|woche)", low)
    if m3:
        days = 7 * int(m3.group(1))
    return (NOW - datetime.timedelta(days=days)).strftime("%Y-%m-%d")


def _loc_text(loc):
    if isinstance(loc, dict):
        return ", ".join(str(loc[k]) for k in ("location", "city", "town", "region", "country") if loc.get(k))
    if isinstance(loc, list):
        return _loc_text(loc[0]) if loc else ""
    return str(loc or "")


def make_job(title, co, loc, country_hint, url, posted, source, desc=""):
    loc = _loc_text(loc)
    title, co, loc, desc = clean(title), clean(co), clean(loc), clean(desc)
    j = {"t": title, "co": co, "loc": loc, "country": detect_country(loc, country_hint), "url": url or "",
         "posted": norm_date(posted), "src": source}
    j["fit"], j["tags"], j["flags"], j["lang"] = score(j, desc)
    j["track"] = track_of(j, desc)
    j["tailor"] = tailor(j, desc, j["tags"])
    j["desc"] = desc[:DESC_KEEP]
    ck = company_key(co)
    j["id"] = h(ck + "|" + role_key(title) + "|" + loc.lower())[:12]
    return j


def first(d, *keys):
    for k in keys:
        v = d
        for part in k.split("."):
            v = v.get(part) if isinstance(v, dict) else None
        if v:
            return v if not isinstance(v, list) else ", ".join(map(str, v[:2]))
    return ""

# ---------------------------------------------------------------------------
# Apify helpers with a monthly budget guard
# ---------------------------------------------------------------------------
def apify_month_usage():
    r = requests.get("https://api.apify.com/v2/users/me/usage/monthly",
                     headers={"Authorization": f"Bearer {APIFY_TOKEN}"}, timeout=30)
    r.raise_for_status()
    d = r.json().get("data", {})
    return float(d.get("totalUsageCreditsUsdAfterVolumeDiscount") or d.get("totalUsageCreditsUsdBeforeVolumeDiscount") or 0)


def apify_run(actor, payload, timeout=300):
    if not APIFY_TOKEN:
        raise RuntimeError("no APIFY_TOKEN secret set")
    url = f"https://api.apify.com/v2/acts/{actor}/run-sync-get-dataset-items"
    r = requests.post(url, json=payload, timeout=timeout, headers={"Authorization": f"Bearer {APIFY_TOKEN}"})
    r.raise_for_status()
    return r.json()


def runs_today(s):
    days = s.get("run_weekdays")
    return days is None or NOW.weekday() in days

# ---------------------------------------------------------------------------
# Sources
# ---------------------------------------------------------------------------
BA_BASE = "https://rest.arbeitsagentur.de/jobboerse/jobsuche-service"
BA_PATHS = ["/pc/v6/jobs", "/pc/v4/jobs", "/pc/v4/app/jobs"]   # the BA moves versions; first that answers wins


def _ba_get(params):
    last = None
    for path in list(BA_PATHS):
        r = requests.get(BA_BASE + path, headers={**UA, "X-API-Key": "jobboerse-jobsuche"}, params=params, timeout=40)
        if r.status_code == 200:
            if BA_PATHS[0] != path:                       # remember the working version for the next queries
                BA_PATHS.remove(path)
                BA_PATHS.insert(0, path)
            return r.json()
        last = f"{path} -> HTTP {r.status_code}"
    raise RuntimeError(last)


def src_arbeitsagentur(s, status):
    out, errs = [], []
    for q in s["queries"]:
        try:
            data = _ba_get({"was": q, "angebotsart": 1, "veroeffentlichtseit": s.get("days", 7),
                            "size": s.get("size", 50), "page": 1, "pav": "false"})
            items = data.get("stellenangebote") or data.get("ergebnisliste") or data.get("ergebnisse") or []
            for it in items:
                refnr = it.get("refnr") or it.get("referenznummer") or ""
                url = it.get("externeUrl") or f"https://www.arbeitsagentur.de/jobsuche/jobdetail/{refnr}"
                ort = it.get("arbeitsort") or {}
                if not ort and it.get("stellenlokationen"):
                    ort = (it["stellenlokationen"][0] or {}).get("adresse", {})
                if isinstance(ort, list):
                    ort = ort[0] if ort else {}
                loc = ", ".join(x for x in [ort.get("ort", ""), "Germany"] if x)
                title = (it.get("titel") or it.get("stellenangebotsTitel") or it.get("beruf") or it.get("hauptberuf", ""))
                emp = it.get("arbeitgeber") or it.get("firma") or ""
                berufe = " ".join(filter(None, [it.get("hauptberuf"), it.get("alternativBeruf1"), " ".join(it.get("alleBerufe") or [])]))
                out.append(make_job(title, emp, loc, "DE", url,
                                    it.get("datumErsteVeroeffentlichung") or it.get("aktuelleVeroeffentlichungsdatum") or it.get("eintrittsdatum"),
                                    "Arbeitsagentur", berufe))
        except Exception as e:
            errs.append(f"{q}: {e}")
    return out, errs


def src_jobtech(s, status):
    out, errs = [], []
    after = (NOW - datetime.timedelta(days=s.get("days", 7))).strftime("%Y-%m-%dT00:00:00")
    for q in s["queries"]:
        try:
            r = requests.get("https://jobsearch.api.jobtechdev.se/search", headers={"accept": "application/json"}, timeout=40,
                             params={"q": q, "limit": s.get("limit", 50), "published-after": after})
            r.raise_for_status()
            for it in r.json().get("hits", []):
                loc = ", ".join(x for x in [first(it, "workplace_address.municipality"), "Sweden"] if x)
                out.append(make_job(it.get("headline", ""), first(it, "employer.name"), loc, "SE",
                                    it.get("webpage_url") or first(it, "application_details.url"),
                                    it.get("publication_date"), "Arbetsförmedlingen", first(it, "description.text")))
        except Exception as e:
            errs.append(f"{q}: {e}")
    return out, errs


def src_indeed(s, status):
    out, errs = [], []
    for q in s["queries"]:
        try:
            items = apify_run(s["actor"], {"title": q["title"], "location": q.get("location", ""), "country": q["country"],
                                           "limit": s.get("limit_per_query", 20), "datePosted": s.get("date_posted", "3")})
            for it in items:
                title = first(it, "title", "positionName", "jobTitle")
                if not title:
                    continue
                loc = first(it, "location.formattedAddressShort", "location.city", "location.fullAddress", "location")
                out.append(make_job(title, first(it, "employer.name", "company", "companyName"), str(loc), q["country"],
                                    first(it, "jobUrl", "url", "link"), first(it, "datePublished", "dateOnIndeed", "datePosted", "date"),
                                    "Indeed", first(it, "description.text", "descriptionText", "description", "snippet")))
        except Exception as e:
            errs.append(f"{q['country']}/{q['title']}: {e}")
    return out, errs


def src_linkedin(s, status):
    out, errs = [], []
    for q in s["queries"]:
        try:
            payload = {"keywords": q["keywords"], "location": q["location"], "datePosted": s.get("date_posted", "r86400"),
                       "limit": s.get("limit_per_query", 25)}
            if s.get("title_exclude"):
                payload["titleExclude"] = s["title_exclude"]
            for it in apify_run(s["actor"], payload):
                title = first(it, "title", "jobTitle", "position")
                if not title:
                    continue
                out.append(make_job(title, first(it, "companyName", "company.name", "company"),
                                    str(first(it, "location", "formattedLocation", "jobLocation")), q.get("country", ""),
                                    first(it, "url", "jobUrl", "link", "applyUrl"),
                                    first(it, "postedAt", "postedDate", "publishedAt", "listedAt", "postedTime"), "LinkedIn",
                                    first(it, "descriptionText", "description", "jobDescription")))
        except Exception as e:
            errs.append(f"{q['location']}/{q['keywords']}: {e}")
    return out, errs


def src_stepstone(s, status):
    out, errs = [], []
    for q in s["queries"]:
        try:
            payload = {"keywords": q, "location": "Deutschland", "limit": s.get("limit_per_query", 25), "sort": "2"}
            if s.get("age"):
                payload["ag"] = s["age"]
            for it in apify_run(s["actor"], payload):
                title = first(it, "title", "jobTitle", "name")
                if not title:
                    continue
                out.append(make_job(title, first(it, "companyName", "company.name", "company"),
                                    it.get("location") or it.get("locations") or it.get("city") or "", "DE",
                                    first(it, "url", "jobUrl", "link"), first(it, "datePosted", "postedAt", "date", "publishedAt"),
                                    "StepStone", first(it, "description", "descriptionText", "textSnippet")))
        except Exception as e:
            errs.append(f"{q}: {e}")
    return out, errs


def src_career_feed(s, status):
    payload = {"limit": s.get("limit", 40), "organizationSearch": s.get("organizations", []),
               "locationSearch": s.get("locations", []), "titleSearch": s.get("titles", [])}
    out = []
    for it in apify_run(s["actor"], payload, timeout=240):
        if str(it.get("ai_experience_level", "")) in {"5-10", "10+"}:
            continue
        loc = ", ".join([*(it.get("cities_derived") or [])[:1], *(it.get("countries_derived") or [])[:1]])
        out.append(make_job(it.get("title", ""), it.get("organization", ""), loc, "", it.get("url", ""),
                            it.get("date_posted") or it.get("date_created"), "Career page", it.get("description_text", "")))
    return out, []


def src_successfactors(s, status):
    out = []
    items = apify_run(s["actor"], {"startUrls": [{"url": u} for u in s.get("startUrls", [])], "maxJobsPerSource": s.get("max_jobs", 40),
                                   "details": True, "descriptionType": "text", "postedLastDays": s.get("posted_last_days", 14)})
    for it in items:
        if not it.get("title"):
            continue
        out.append(make_job(it["title"], first(it, "company"), first(it, "location"), "", first(it, "applyUrl", "url"),
                            first(it, "postedAt", "posted"), "Career page", first(it, "description")))
    return out, []


def src_euraxess(s, status):
    """EURAXESS job search pages, parsed from HTML. Best effort."""
    out, errs = [], []
    for q in s["queries"]:
        try:
            r = requests.get("https://euraxess.ec.europa.eu/jobs/search", params={"f[0]": f"keywords:{q}"},
                             headers={**UA, "Accept": "text/html"}, timeout=40)
            r.raise_for_status()
            page = r.text
            for m in re.finditer(r'<a[^>]+href="(/jobs/\d+)"[^>]*>(.*?)</a>', page, re.S):
                href, title = m.group(1), clean(m.group(2))
                if not title or len(title) < 8:
                    continue
                chunk = page[m.end(): m.end() + 3000]
                chunk_txt = clean(chunk)
                cc = ""
                for cname in s.get("countries", []):
                    if cname.lower() in chunk_txt.lower()[:1500]:
                        cc = detect_country(cname)
                        break
                if not cc:
                    continue
                org = ""
                mo = re.search(r"(?:Organisation/Company|Organisation)\s*[:\-]?\s*(.{3,90}?)\s{2,}", chunk_txt)
                if mo:
                    org = mo.group(1)
                md = re.search(r"(\d{1,2}\s+\w{3,9}\s+20\d\d|20\d\d-\d\d-\d\d)", chunk_txt)
                posted = ""
                if md:
                    try:
                        posted = datetime.datetime.strptime(md.group(1), "%d %B %Y").strftime("%Y-%m-%d")
                    except Exception:
                        posted = md.group(1) if "-" in md.group(1) else ""
                out.append(make_job(title, org or "EURAXESS", cname, cc, "https://euraxess.ec.europa.eu" + href,
                                    posted or TODAY, "EURAXESS", chunk_txt[:1500]))
        except Exception as e:
            errs.append(f"{q}: {e}")
    return out, errs


def src_workday(c, status):
    api = f"https://{c['host']}/wday/cxs/{c['tenant']}/{c['site']}/jobs"
    r = requests.post(api, json={"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": c.get("search", "")}, timeout=40,
                      headers={**UA, "Content-Type": "application/json"})
    r.raise_for_status()
    return [make_job(p.get("title", ""), c["name"], p.get("locationsText", ""), c["country"],
                     f"https://{c['host']}/en-US/{c['site']}{p.get('externalPath', '')}", p.get("postedOn", ""), "Career page")
            for p in r.json().get("jobPostings", [])], []


def src_oracle(c, status):
    host, site = c["host"], c.get("site", "")
    sites = requests.get(f"https://{host}/hcmRestApi/resources/latest/recruitingCESites?onlyData=true&limit=100", headers=UA, timeout=40).json()
    num = None
    for it in sites.get("items", []):
        if str(it.get("Name") or it.get("SiteName") or "").lower() == site.lower():
            num = it.get("SiteNumber")
            break
    if not num and sites.get("items"):
        num = sites["items"][0].get("SiteNumber")
    q = (f"https://{host}/hcmRestApi/resources/latest/recruitingCEJobRequisitions?onlyData=true"
         f"&finder=findReqs;siteNumber={num},limit=100,sortBy=POSTING_DATES_DESC")
    items = requests.get(q, headers=UA, timeout=60).json().get("items", [])
    reqs = (items[0].get("requisitionList") or []) if items else []
    return [make_job(r.get("Title", ""), c["name"], r.get("PrimaryLocation", ""), c["country"],
                     f"https://{host}/hcmUI/CandidateExperience/en/sites/{site}/job/{r.get('Id', '')}", r.get("PostedDate", ""),
                     "Career page", r.get("ShortDescriptionStr", "")) for r in reqs if r.get("Title")], []


ATS = {"workday": src_workday, "oracle": src_oracle}
FREE = [("Arbeitsagentur", "arbeitsagentur", src_arbeitsagentur), ("Arbetsförmedlingen", "jobtech_se", src_jobtech),
        ("EURAXESS", "euraxess", src_euraxess)]
PAID = [("Indeed", "indeed", src_indeed), ("LinkedIn", "linkedin", src_linkedin), ("StepStone", "stepstone", src_stepstone),
        ("Career pages", "career_feed", src_career_feed), ("SuccessFactors", "successfactors", src_successfactors)]

# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def run_source(name, fn, arg, status, collected):
    try:
        jobs, errs = fn(arg, status)
        collected.extend(jobs)
        if errs and not jobs:
            status[name] = scrub(f"error: all {len(errs)} queries failed ({errs[0][:90]})")
        else:
            status[name] = f"ok ({len(jobs)})" + (f", {len(errs)} query errors" if errs else "")
        if errs:
            print(scrub(f"[{name}] " + " | ".join(errs[:5])))
    except Exception as e:
        status[name] = scrub(f"error: {e}")[:160]


def dedup(jobs):
    prio = {"Career page": 5, "Arbeitsagentur": 3, "Arbetsförmedlingen": 3, "LinkedIn": 4, "StepStone": 3, "Indeed": 2, "EURAXESS": 4}
    best = {}
    for j in jobs:
        k = (company_key(j["co"]) or j.get("loc", "").lower()) + "|" + role_key(j["t"])[:50]
        cur = best.get(k)
        if cur is None:
            best[k] = j
            continue
        srcs = sorted(set(cur.get("also", [cur["src"]]) + [j["src"]]))
        keep = j if (prio.get(j["src"], 0), len(j.get("desc", ""))) > (prio.get(cur["src"], 0), len(cur.get("desc", ""))) else cur
        keep["also"] = srcs
        best[k] = keep
    return list(best.values())


def mark_applied(j):
    ck = company_key(j["co"])
    n = APPLIED.get("companies", {}).get(h(ck), 0)
    same = APPLIED.get("roles", {}).get(h(ck + "|" + role_key(j["t"])), 0)
    j["applied_co"] = n
    j["applied_role"] = bool(same)


def main():
    status, collected = {}, []
    src = CFG.get("sources", {})

    for name, key, fn in FREE:
        s = src.get(key, {})
        if s.get("enabled") and runs_today(s):
            run_source(name, fn, s, status, collected)

    budget_ok = True
    if APIFY_TOKEN:
        try:
            used = apify_month_usage()
            cap = SET.get("apify_monthly_budget_usd", 4.5)
            budget_ok = used < cap
            status["Apify budget"] = f"ok (${used:.2f} of ${cap:.2f} this month)" if budget_ok else f"paused: ${used:.2f} used, cap ${cap:.2f}"
        except Exception as e:
            status["Apify budget"] = scrub(f"unknown ({e})")[:120]
    else:
        status["Apify"] = "off: add the APIFY_TOKEN secret"
    if APIFY_TOKEN and budget_ok:
        for name, key, fn in PAID:
            s = src.get(key, {})
            if s.get("enabled") and runs_today(s):
                run_source(name, fn, s, status, collected)

    for c in CFG.get("companies", []):
        if c.get("enabled") and c.get("ats") in ATS:
            run_source(c["name"], ATS[c["ats"]], c, status, collected)

    prev = load_json(P("jobs.json"), {}).get("jobs", [])
    min_fit = SET.get("min_fit_to_keep", 35)
    jobs = [j for j in dedup(collected + prev) if keep_job(j) and j["fit"] >= min_fit]

    seen = load_json(P("data", "seen.json"), {})
    keep_days = SET.get("keep_job_days", 30)
    fresh = []
    for j in jobs:
        j["firstSeen"] = seen.get(j["id"], TODAY)
        seen[j["id"]] = j["firstSeen"]
        mark_applied(j)
        try:
            age = (NOW - datetime.datetime.strptime(j["firstSeen"], "%Y-%m-%d")).days
        except Exception:
            age = 0
        if age <= keep_days:
            fresh.append(j)
    fresh.sort(key=lambda x: (x["firstSeen"], x["fit"]), reverse=True)
    seen = {k: v for k, v in seen.items() if v >= (NOW - datetime.timedelta(days=120)).strftime("%Y-%m-%d")}

    out = {"generated": NOW.strftime("%Y-%m-%d %H:%M UTC"), "count": len(fresh), "status": status,
           "applied_total": APPLIED.get("total", 0), "jobs": fresh}
    with open(P("jobs.json"), "w", encoding="utf-8") as f:
        f.write(scrub(json.dumps(out, ensure_ascii=False, indent=0)))
    os.makedirs(P("data"), exist_ok=True)
    with open(P("data", "seen.json"), "w") as f:
        json.dump(seen, f, indent=0, sort_keys=True)
    print(scrub(f"Jobwatch: {len(fresh)} jobs kept. Sources: {json.dumps(status, ensure_ascii=False)}"))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        print(scrub(traceback.format_exc()))
        raise SystemExit(1)
