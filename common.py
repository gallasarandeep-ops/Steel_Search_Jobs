"""Shared helpers: company/role normalisation and hashing (used by scraper and tracker import)."""
import re, hashlib, unicodedata

GENERIC = {"the", "deutsche", "group", "gruppe", "groupe", "ag", "gmbh", "se", "sa", "ab", "nv", "bv", "kg", "co", "und", "and",
           "&", "steel", "stahl", "international", "global", "germany", "europe", "de", "la", "le"}
LEGAL = r"\b(gmbh|ag|se|sa|s\.a\.|ab|nv|n\.v\.|bv|b\.v\.|kg|kgaa|co|mbh|ltd|limited|inc|plc|oy|oyj|as|spa|s\.p\.a\.|sarl|sas|& co\.?)\b"

def _ascii(s):
    s = (s or "").lower().replace("ß", "ss")
    s = unicodedata.normalize("NFKD", s)
    return "".join(c for c in s if not unicodedata.combining(c))

def company_key(name):
    """Short, stable key for a company: first distinctive word (two words if the first is generic)."""
    s = _ascii(name)
    s = re.sub(LEGAL, " ", s)
    words = [w for w in re.split(r"[^a-z0-9]+", s) if w]
    while words and words[0] in {"the", "la", "le", "les", "de", "die", "der"}:
        words = words[1:]
    if not words:
        return ""
    if words[0] in GENERIC and len(words) > 1:
        return words[0] + " " + words[1]
    return words[0]

def role_key(title):
    s = _ascii(title)
    s = re.sub(r"\(.*?\)", " ", s)            # drop (m/w/d) etc.
    s = re.sub(r"[^a-z0-9]+", " ", s)
    stop = {"m", "w", "d", "f", "x", "h", "all", "genders", "mwd", "fmd", "junior", "jr"}
    return " ".join(w for w in s.split() if w not in stop)

def h(text):
    return hashlib.sha256(("jobwatch|" + text).encode()).hexdigest()[:16]
