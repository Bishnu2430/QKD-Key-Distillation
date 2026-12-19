"""Derive a per-code cycle model from ver01's measured RTL data and check it.

scripts/sweep_e3.py uses CYCLES_PER_ITER = 10,149 for everything. That figure
is the flat decoder from stage 8, and the implemented decoder is the chunked
one - but the per-iteration cost also differs per mother code, because the
layered schedule walks m_b block rows. So a single constant is wrong three
times over.

ver01 measured cycles_max and iters_max_converged for eleven points across all
three codes. Where a point decoded every frame, cycles_max is the cost of its
longest converged frame, so (iters_max, cycles_max) is an exact sample of the
line. Two such points per code determine it; the rest check it.
"""

from __future__ import annotations

import csv
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
F_CLK = 125e6
SRC = REPO / "results/ver01_bit_exactness/summary.csv"

rows = list(csv.DictReader(SRC.open()))
by_code: dict[str, list[dict]] = {}
for r in rows:
    by_code.setdefault(r["code"], []).append(r)

print(f"{'code':<20}{'fixed':>8}{'per-iter':>10}  derived from / checked against")
print("-" * 78)

models = {}
for code, pts in by_code.items():
    # Only points that decoded every frame: there cycles_max belongs to a
    # converged frame at iters_max_converged. A point with failures has its
    # cycles_max set by a frame that ran to max_iters and never converged.
    clean = [p for p in pts if float(p["fer"]) == 0.0]
    uniq = {}
    for p in clean:
        uniq[int(p["iters_max_converged"])] = int(p["cycles_max"])
    if len(uniq) < 2:
        print(f"{code:<20}{'--':>8}{'--':>10}  only {len(uniq)} distinct point(s)")
        continue

    (i1, c1), (i2, c2) = sorted(uniq.items())[:2]
    per_iter = (c2 - c1) // (i2 - i1)
    fixed = c1 - i1 * per_iter
    models[code] = (fixed, per_iter)

    checked, exact = 0, 0
    for i, c in uniq.items():
        checked += 1
        exact += (fixed + per_iter * i) == c
    names = ", ".join(p["point"] for p in clean)
    print(f"{code:<20}{fixed:>8}{per_iter:>10}  {exact}/{checked} exact   ({names})")

print()
print("Cross-check against the points that DID fail, whose cycles_max should be")
print("the cost of a frame that ran the full 32 iterations:")
print()
for r in rows:
    if float(r["fer"]) == 0.0:
        continue
    fixed, per_iter = models[r["code"]]
    pred32 = fixed + per_iter * 32
    got = int(r["cycles_max"])
    mark = "exact" if pred32 == got else f"off by {got - pred32}"
    print(f"  {r['point']:<20} cycles_max {got:>8}   model at 32 iters "
          f"{pred32:>8}   {mark}")

print()
print("REQ-PERF-05: largest I_max whose worst-case frame fits 2 ms at 125 MHz")
print()
budget = int(2.0e-3 * F_CLK)
for code, (fixed, per_iter) in sorted(models.items()):
    imax_ok = (budget - fixed) // per_iter
    at32 = (fixed + per_iter * 32) / F_CLK * 1e3
    print(f"  {code:<20} I_max <= {imax_ok:>3}   "
          f"(at I_max 32: {at32:.2f} ms, {'ok' if at32 <= 2 else 'BREACH'})")

print()
print("The single 10,149 constant in scripts/sweep_e3.py, for comparison:")
for code, (fixed, per_iter) in sorted(models.items()):
    err = (10_149 - per_iter) / per_iter * 100
    print(f"  {code:<20} measured {per_iter:>6}   10,149 is {err:+.1f}%")
