"""Re-measure the seven docs/06 mask-table rows at 1,000 frames.

The published FER column came from 40-frame runs (results/m3_code_design_v3/
design.json, validation[]). Spec v0.2 section 6.1 requires n >= 1000 and judges
qualification on the 95% upper confidence bound, not the point estimate.

Masks are rebuilt exactly as scripts/design_codes3.py built them and checked
against design.json before anything is measured. Seeds are the originals, so
the first 40 frames of each 1,000-frame run are the same draws as the published
result - which makes the 40-frame pass a reproduction test, not a separate
experiment.
"""
from __future__ import annotations

import csv
import json
import math
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from model import code as qc
from model import rank, sweeps

PUNCTURE_BUDGET = 0.10
SEED = 2026
MAX_ITERS = 100
OUT = Path(__file__).resolve().parent

design = json.loads((REPO / "results/m3_code_design_v3/design.json").read_text())
frames = int(sys.argv[1]) if len(sys.argv) > 1 else 1000


def upper_bound(k: int, n: int) -> float:
    """95% upper confidence bound on FER (spec v0.2 section 6.1)."""
    return 3.0 / n if k == 0 else (k + 2.0 * math.sqrt(k)) / n


# ---------------------------------------------------------------- rebuild
mothers = design["mother_rates"]
codes = []
for i, r0 in enumerate(mothers):
    path = REPO / "codes" / f"v3_mother_{i}_r{int(r0 * 1000):03d}.npz"
    codes.append((r0, qc.load_code(path), path))
    print(f"loaded {path.name}: R0={codes[-1][1].rate0:.6f}")

print("\nrebuilding masks and checking them against design.json")
assignments = []
for want in design["masks"]:
    target = want["target_rate"]
    usable = [c for c in codes if c[0] >= target] or [max(codes, key=lambda c: c[0])]
    r0, code, _ = min(usable, key=lambda c: c[0])
    mask = qc.mask_for_rate(code, target, mask_id=len(assignments))
    if mask.p / code.n > PUNCTURE_BUDGET:
        cap = int(PUNCTURE_BUDGET * code.n_b)
        mask = qc.make_mask(code, len(assignments),
                           punctured_cols=qc.spread_columns(code.n_b, cap))
    leak, rank_ok = rank.mask_leakage(code, mask)

    for field, got in (("code_rate0", r0), ("rate", mask.rate), ("p", mask.p),
                       ("s", mask.s), ("leak", leak), ("n_key", mask.n_key),
                       ("rank_ok", rank_ok)):
        if isinstance(got, float):
            same = abs(got - want[field]) < 1e-12
        else:
            same = got == want[field]
        if not same:
            raise SystemExit(
                f"MASK MISMATCH at QBER {want['qber']}: {field} "
                f"rebuilt {got!r}, design.json {want[field]!r}. "
                "The masks are not the ones that were published - stopping."
            )
    assignments.append({"qber": want["qber"], "code_rate0": r0, "mask": mask,
                        "leak": leak, "rank_ok": rank_ok})
    print(f"  QBER {want['qber']*100:4.1f}%  r0={r0:.3f}  rate={mask.rate:.6f}  "
          f"p={mask.p:>5}  s={mask.s:>6}  leak={leak:>6}  n_key={mask.n_key:>6}  OK")

print("all seven masks reproduce design.json exactly\n")

# ---------------------------------------------------------------- measure
print(f"measuring {frames} frames per point, max_iters={MAX_ITERS}, backend=fixed")
points = [sweeps.Point(a["mask"], a["qber"], frames,
                       seed=SEED + int(a["qber"] * 10000),
                       label=f"r{a['code_rate0']:.3f}",
                       kwargs={"max_iters": MAX_ITERS, "backend": "fixed"})
          for a in assignments]

t0 = time.time()
done = [0]


def progress(res: dict) -> None:
    done[0] += 1
    k = round(res["fer"] * res["frames"])
    print(f"  [{done[0]}/{len(points)}] QBER {res['qber']*100:4.1f}%  "
          f"FER {res['fer']*100:6.2f}%  k={k:>4}  iters {res['avg_iters_ok']:5.2f}  "
          f"undetected={res['undetected']}  ({time.time()-t0:.0f}s)", flush=True)


measured = sweeps.run_points(points, on_result=progress)
measured.sort(key=lambda r: r["qber"])
print(f"\ndone in {time.time()-t0:.0f}s\n")

# ---------------------------------------------------------------- report
rows = []
print(f"{'QBER':>6} {'rate':>8} {'f':>7} {'k':>5} {'n':>6} {'FER':>8} "
      f"{'UB95':>8} {'qual':>6} {'iters':>7} {'max':>5} {'undet':>6}")
for r in measured:
    k = round(r["fer"] * r["frames"])
    ub = upper_bound(k, r["frames"])
    qual = ub <= 1e-2
    rows.append({**r, "k": k, "ub95": ub, "qualified": qual})
    print(f"{r['qber']*100:5.1f}% {r['rate']:8.4f} {r['efficiency']:7.3f} "
          f"{k:5d} {r['frames']:6d} {r['fer']*100:7.2f}% {ub*100:7.2f}% "
          f"{str(qual):>6} {r['avg_iters_ok']:7.2f} {r['max_iters_ok']:5d} "
          f"{r['undetected']:6d}")

n_qual = sum(1 for r in rows if r["qualified"])
print(f"\nqualified under spec v0.2 section 6.1: {n_qual} of {len(rows)}")
print(f"undetected errors, all points: {sum(r['undetected'] for r in rows)}")

with (OUT / f"remeasure_{frames}.csv").open("w", newline="") as fh:
    w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
    w.writeheader()
    w.writerows(rows)

(OUT / f"remeasure_{frames}.json").write_text(json.dumps(
    {"frames": frames, "max_iters": MAX_ITERS, "seed_base": SEED,
     "source": "results/m3_code_design_v3/design.json",
     "masks_verified_against_design_json": True,
     "rows": rows}, indent=1))
print(f"\nwrote remeasure_{frames}.csv and .json")
