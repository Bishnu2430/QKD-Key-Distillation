"""Secret-key comparison and I_max sweep for the Q=2% and Q=6% replacements.

The 1,000-frame sweep showed dropping the 16 punctured columns takes both
points to FER 0 and roughly halves their iteration count. Two things remain
before either can be an operating point:

  1. throughput is not the figure of merit - secret key is, and the
     replacements pay efficiency for their speed, so the trade has to be
     computed rather than assumed;
  2. every mask on both codes breaches REQ-PERF-05 at I_max = 32
     (2.23 ms on r850, 2.88 ms on r700 against a 2 ms bound), so each needs
     an I_max that fits the bound without touching FER.

Goodput charges a failed frame the full I_max and credits it nothing, which is
what the system actually experiences.
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from model import code as qc  # noqa: E402
from model import info, sweeps  # noqa: E402

F_CLK = 125e6
FRAMES = int(sys.argv[1]) if len(sys.argv) > 1 else 1000
SEED = 11
CYCLES = {"r850": (309, 8_686), "r700": (617, 11_227)}

# (tag, qber, code path, code key, punctured, shortened)
CASES = [
    ("Q=2% incumbent  m16s200", 0.02, "codes/v3_mother_0_r850.npz", "r850", 16, 200),
    ("Q=2% replacement m0s200", 0.02, "codes/v3_mother_0_r850.npz", "r850", 0, 200),
    ("Q=2% alt        m0s170", 0.02, "codes/v3_mother_0_r850.npz", "r850", 0, 170),
    ("Q=6% incumbent  m16s180", 0.06, "codes/v3_mother_1_r700.npz", "r700", 16, 180),
    ("Q=6% replacement m0s180", 0.06, "codes/v3_mother_1_r700.npz", "r700", 0, 180),
    ("Q=6% alt        m0s210", 0.06, "codes/v3_mother_1_r700.npz", "r700", 0, 210),
]
IMAX_LADDER = [32, 24, 20, 16, 12, 10, 8]


def upper_bound(k: int, n: int) -> float:
    return 3.0 / n if k == 0 else (k + 2.0 * math.sqrt(k)) / n


def build(path: str, punc: int, short: int):
    code = qc.load_code(REPO / path)
    punct = qc.spread_columns(code.n_b, punc) if punc else []
    taken = {int(c) for c in punct}
    if punc:
        free = [c for c in range(code.n_b) if c not in taken]
        step = len(free) / short
        scols = sorted({free[int((i + 0.5) * step)] for i in range(short)})
    else:
        step = code.n_b / short
        scols = sorted({int((i + 0.5) * step) for i in range(short)})
    return qc.make_mask(code, mask_id=short, punctured_cols=punct,
                        shortened_cols=scols)


def metrics(r: dict, qber: float, key: str, imax: int) -> dict:
    """Raw, goodput and secret throughput, plus worst-case latency."""
    fixed, per_iter = CYCLES[key]
    iters, n_key, fer = r["avg_iters_ok"], r["n_key"], r["fer"]
    h = info.h(qber)
    sec_frac = max(0.0, 1.0 - r["efficiency"] * h - h)

    ok_cycles = fixed + per_iter * iters
    fail_cycles = fixed + per_iter * imax
    # one average frame: (1-fer) successes at ok_cycles, fer failures at full imax
    mean_cycles = (1 - fer) * ok_cycles + fer * fail_cycles
    raw = n_key / (ok_cycles / F_CLK) / 1e6 if iters == iters else 0.0
    goodput = (1 - fer) * n_key / (mean_cycles / F_CLK) / 1e6 if iters == iters else 0.0
    return {
        "raw_mbps": raw, "goodput_mbps": goodput,
        "secret_mbps": goodput * sec_frac, "sec_frac": sec_frac,
        "worst_ms": fail_cycles / F_CLK * 1e3,
    }


def main() -> None:
    print(f"{FRAMES} frames, seed {SEED}\n")

    # ---------------- part 1: the mask choice, at ver01's I_max = 32 --------
    print("=" * 100)
    print("PART 1 - mask choice at I_max = 32 (ver01's setting)")
    print("=" * 100)
    pts = [sweeps.Point(mask=build(p, pu, sh), qber=q, frames=FRAMES, seed=SEED,
                        label=tag, kwargs=dict(backend="fixed", accelerate=True,
                                               max_iters=32))
           for tag, q, p, _k, pu, sh in CASES]
    rows = sweeps.run_points(pts, on_result=lambda r: print(f"  landed {r['label']}",
                                                           flush=True))
    order = {c[0]: i for i, c in enumerate(CASES)}
    rows.sort(key=lambda r: order[r["label"]])
    meta = {c[0]: c for c in CASES}

    hdr = (f"{'point':<26}{'rate':>7}{'f':>7}{'k':>4}{'FER':>8}{'UB95':>7}{'q':>4}"
           f"{'iters':>7}{'n_key':>7}{'raw':>8}{'good':>8}{'sec.f':>7}{'secret':>8}")
    print()
    print(hdr)
    print("-" * len(hdr))
    for r in rows:
        _t, q, _p, key, _pu, _sh = meta[r["label"]]
        k = round(r["fer"] * FRAMES)
        m = metrics(r, q, key, 32)
        r.update(k=k, ub95=upper_bound(k, FRAMES), qber=q, codekey=key, **m)
        print(f"{r['label']:<26}{r['rate']:>7.3f}{r['efficiency']:>7.3f}{k:>4}"
              f"{r['fer'] * 100:>7.2f}%{r['ub95'] * 100:>6.2f}%"
              f"{'Y' if r['ub95'] <= 1e-2 else 'N':>4}{r['avg_iters_ok']:>7.1f}"
              f"{r['n_key']:>7}{m['raw_mbps']:>8.1f}{m['goodput_mbps']:>8.1f}"
              f"{m['sec_frac']:>7.3f}{m['secret_mbps']:>8.1f}")

    print()
    for q, label in ((0.02, "Q=2%"), (0.06, "Q=6%")):
        grp = [r for r in rows if r["qber"] == q]
        base = grp[0]
        best = max(grp, key=lambda r: r["secret_mbps"])
        print(f"  {label}: best secret key is {best['label'].split()[-1]} at "
              f"{best['secret_mbps']:.1f} Mbit/s vs the incumbent's "
              f"{base['secret_mbps']:.1f} "
              f"({best['secret_mbps'] / base['secret_mbps']:.2f}x)")

    # ---------------- part 2: I_max, for the chosen replacements -----------
    print()
    print("=" * 100)
    print("PART 2 - I_max ladder for the replacements (REQ-PERF-05 bound: 2 ms)")
    print("=" * 100)
    chosen = [c for c in CASES if "replacement" in c[0]]
    for tag, q, path, key, pu, sh in chosen:
        mask = build(path, pu, sh)
        pts = [sweeps.Point(mask=mask, qber=q, frames=FRAMES, seed=SEED,
                            label=f"imax{i}", kwargs=dict(backend="fixed",
                                                          accelerate=True,
                                                          max_iters=i))
               for i in IMAX_LADDER]
        res = {r["label"]: r for r in sweeps.run_points(pts)}
        print(f"\n{tag}   ({key}, cycles = {CYCLES[key][0]} + {CYCLES[key][1]} * iters)")
        print(f"  {'I_max':>6}{'k':>5}{'FER':>8}{'UB95':>8}{'qual':>6}{'iters':>7}"
              f"{'secret':>8}{'worst ms':>10}{'REQ-PERF-05':>13}")
        for i in IMAX_LADDER:
            r = res[f"imax{i}"]
            k = round(r["fer"] * FRAMES)
            ub = upper_bound(k, FRAMES)
            m = metrics(r, q, key, i)
            print(f"  {i:>6}{k:>5}{r['fer'] * 100:>7.2f}%{ub * 100:>7.2f}%"
                  f"{'YES' if ub <= 1e-2 else 'no':>6}{r['avg_iters_ok']:>7.2f}"
                  f"{m['secret_mbps']:>8.1f}{m['worst_ms']:>9.2f}m"
                  f"{'ok' if m['worst_ms'] <= 2.0 else 'BREACH':>13}")


if __name__ == "__main__":
    main()
