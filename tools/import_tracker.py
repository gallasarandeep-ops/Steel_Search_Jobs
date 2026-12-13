#!/usr/bin/env python3
"""Convert your Tracker.txt (markdown table) into data/applied.json.

Only salted hashes of company and company+role are stored, plus counts, so the public repo
does not reveal which companies you applied to.

Usage:  python tools/import_tracker.py path/to/Tracker.txt
"""
import sys, os, json
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from common import company_key, role_key, h

def main(path):
    companies, roles = {}, {}
    for line in open(path, encoding="utf-8"):
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 3 or not cells[0].isdigit() or not cells[1]:
            continue
        ck = company_key(cells[1])
        if not ck:
            continue
        companies[h(ck)] = companies.get(h(ck), 0) + 1
        rk = h(ck + "|" + role_key(cells[2]))
        roles[rk] = roles.get(rk, 0) + 1
    out = {"companies": companies, "roles": roles, "total": sum(companies.values())}
    dest = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "applied.json")
    with open(dest, "w") as f:
        json.dump(out, f, indent=0, sort_keys=True)
    print(f"Imported {out['total']} applications across {len(companies)} companies -> data/applied.json")

if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "Tracker.txt")
