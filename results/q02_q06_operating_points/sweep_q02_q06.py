"""Do the Q=5% treatment at the two points that still fail REQ-PERF-05.

ver01 left three points with non-zero FER. Q=5% was fixed by dropping the 16
punctured columns (results/q05_operating_point). The other two were called
passes on their point estimate, but under spec v0.2 section 6.1:

    r850_q02_m16s200   k=3   FER 0.30%   UB95 0.646%   qualifies
    r700_q06_m16s180   k=5   FER 0.50%   UB95 0.947%   qualifies by ONE frame

and ver01 already flagged both for latency: 2.23 ms and 2.88 ms against
REQ-PERF-05's 2 ms. So both need the same question asked - does dropping the
puncturing help here too?

Cycle models are regressed from ver01's own measured RTL data (summary.csv),
per code, and reproduce every clean point exactly. They differ per code, which
is why scripts/sweep_e3.py's single 10,149 constant is wrong everywhere:

    r850   cycles =   309 +  8,686 * iters
    r700   cycles =   617 + 11,227 * iters
    r400   cycles = 1,229 + 16,276 * iters
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

from model import code as qc  # noqa: E402
from model import sweeps  # noqa: E402

F_CLK = 125e6
FRAMES = int(sys.argv[1]) if len(sys.argv) > 1 else 1000
SEED = 11
IMAX = 32  # ver01's setting, so the comparison is like for like

# measured from results/ver01_bit_exactness/summary.csv, exact on every clean point
CYCLES = {
    "v3_mother_0_r850": (309, 8_686),
    "v3_mother_1_r700": (617, 11_227),
    "v3_mother_2_r400": (1_229, 16_276),
}


def upper_bound(k: int, n: int) -> float:
    """95% upper confidence bound on FER (spec v0.2 section 6.1)."""
    return 3.0 / n if k == 0 else (k + 2.0 * math.sqrt(k)) / n


def spread_shortened(n_b: int, count: int, punct: list[int]) -> list[int]:
    """The exporter's spreader: shortened columns avoid punctured ones."""
    if count <= 0:
        return []
    taken = {int(c) for c in punct}
    if punct:
        free = [c for c in range(n_b) if c not in taken]
        step = len(free) / count
        return sorted({free[int((i + 0.5) * step)] for i in range(count)})
    step = n_b / count
    return sorted({int((i + 0.5) * step) for i in range(count)})


CAMPAIGNS = [
    # (qber, code file, code key, [(label, punctured, shortened), ...])
    (0.02, "codes/v3_mother_0_r850.npz", "v3_mother_0_r850", [
        ("m16s200 (ver01 incumbent)", 16, 200),
        ("m0s200  (puncturing dropped)", 0, 200),
        ("m0s170  (-1 step)", 0, 170),
        ("m0s230  (+1 step)", 0, 230),
    ]),
    (0.06, "codes/v3_mother_1_r700.npz", "v3_mother_1_r700", [
        ("m16s180 (ver01 incumbent)", 16, 180),
        ("m0s180  (puncturing dropped)", 0, 180),
        ("m0s150  (-1 step)", 0, 150),
        ("m0s210  (+1 step)", 0, 210),
    ]),
]


def main() -> None:
    print(f"{FRAMES} frames per point, seed {SEED}, max_iters {IMAX}\n")
    all_rows = []

    for qber, path, key, specs in CAMPAIGNS:
        code = qc.load_code(REPO / path)
        fixed, per_iter = CYCLES[key]
        print(f"=== Q = {qber * 100:.0f}%   {key}   rate0 = {code.rate0:.4f}   "
              f"cycles = {fixed} + {per_iter} * iters ===")

        points = []
        for label, punc, short in specs:
            punct = qc.spread_columns(code.n_b, punc) if punc else []
            scols = spread_shortened(code.n_b, short, punct)
            mask = qc.make_mask(code, mask_id=short,
                                punctured_cols=punct, shortened_cols=scols)
            points.append(sweeps.Point(mask=mask, qber=qber, frames=FRAMES,
                                       seed=SEED, label=label,
                                       kwargs=dict(backend="fixed",
                                                   accelerate=True,
                                                   max_iters=IMAX)))

        rows = sweeps.run_points(
            points, on_result=lambda r: print(f"  landed {r['label']}", flush=True))
        order = {s[0]: i for i, s in enumerate(specs)}
        rows.sort(key=lambda r: order[r["label"]])

        hdr = (f"{'point':<30}{'rate':>7}{'f':>7}{'k':>5}{'FER':>8}{'UB95':>8}"
               f"{'qual':>6}{'iters':>7}{'n_key':>8}{'Mbit/s':>8}{'worst ms':>10}{'P05':>5}")
        print()
        print(hdr)
        print("-" * len(hdr))
        for r in rows:
            k = round(r["fer"] * FRAMES)
            ub = upper_bound(k, FRAMES)
            iters = r["avg_iters_ok"]
            cycles = fixed + per_iter * iters
            worst_ms = (fixed + per_iter * IMAX) / F_CLK * 1e3
            tput = r["n_key"] / (cycles / F_CLK) / 1e6 if iters == iters else 0.0
            r.update(qber=qber, code=key, k=k, ub95=ub, qualified=ub <= 1e-2,
                     cycles_mean_model=cycles, throughput_mbps=tput,
                     worst_ms=worst_ms, req_perf_05=worst_ms <= 2.0,
                     undetected_total=r["undetected"])
            all_rows.append(r)
            print(f"{r['label']:<30}{r['rate']:>7.3f}{r['efficiency']:>7.3f}"
                  f"{k:>5}{r['fer'] * 100:>7.2f}%{ub * 100:>7.2f}%"
                  f"{'YES' if r['qualified'] else 'no':>6}{iters:>7.1f}"
                  f"{r['n_key']:>8}{tput:>8.1f}{worst_ms:>9.2f}m"
                  f"{'ok' if r['req_perf_05'] else 'NO':>5}")
        print()

    undet = sum(r["undetected"] for r in all_rows)
    print(f"undetected errors across every point: {undet}")

    import csv
    out = Path(__file__).resolve().parent / f"q02_q06_{FRAMES}.csv"
    keys = [k for k in all_rows[0] if k != "label"]
    with out.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["label"] + keys)
        w.writeheader()
        w.writerows(all_rows)
    print(f"wrote {out.name}")


if __name__ == "__main__":
    main()
