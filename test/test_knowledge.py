"""Runs every sample program in server/knowledge.txt on the CoCo's ROMs."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "server"))
import basic, lookup
bad = n = 0
for c in lookup.cards():
    if not c.code: continue
    n += 1
    r = basic.run(c.code, 40)
    p = basic.parse(c.code); q, notes = basic.tidy(p); notes += basic.lint(p) + ([] if q == p else [[(n, p[n], q[n]) for n in p if p[n] != q[n]]])
    if r.status in ("error", "badline") or notes: bad += 1; print("FAIL", c.title, r.status, r.error, r.line, notes)
print(n - bad, "of", n, "samples run"); sys.exit(bad > 0)
