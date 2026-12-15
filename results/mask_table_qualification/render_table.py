"""Render the docs/06 mask table from measured JSON, so no number is retyped.

Reads remeasure_<n>.json and writes the markdown table to stdout. The whole
reason this file exists is that the FER column it replaces was hand-carried
from a 40-frame run and never re-checked.

Measured quantities come from the JSON. R0 and the rank check are properties of
the mask rather than of the measurement, so they come from design.json - which
remeasure.py asserts the rebuilt masks match field by field before measuring.
Nothing in the output is typed by hand.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parent
REPO = Path(__file__).resolve().parents[2]

frames = int(sys.argv[1]) if len(sys.argv) > 1 else 1000
data = json.loads((OUT / f"remeasure_{frames}.json").read_text(encoding="utf-8"))
rows = sorted(data["rows"], key=lambda r: r["qber"])

design = json.loads(
    (REPO / "results/m3_code_design_v3/design.json").read_text(encoding="utf-8")
)
by_qber = {m["qber"]: m for m in design["masks"]}

print("| QBER | code R₀ | mask rate | punctured | shortened | leak | rank OK "
      "| f | *n* | *k* | **FER** | **UB95** | **Qualified** | iterations |")
print("|" + "---|" * 14)

for r in rows:
    src = by_qber[r["qber"]]
    r0 = f"{src['code_rate0']:.3f}"
    rank_ok = "✓" if src["rank_ok"] else "**✗**"
    qual = "✅" if r["qualified"] else "❌"
    print(
        f"| {r['qber'] * 100:.0f}% | {r0} | {r['rate']:.3f} | {r['p']:,} "
        f"| {r['s']:,} | {r['leak_bits']:,} | {rank_ok} | {r['efficiency']:.3f} "
        f"| {r['frames']:,} | {r['k']} | **{r['fer'] * 100:.2f}%** "
        f"| **{r['ub95'] * 100:.2f}%** | {qual} | {r['avg_iters_ok']:.1f} |"
    )

n_qual = sum(1 for r in rows if r["qualified"])
undet = sum(r["undetected"] for r in rows)
print()
print(f"qualified: {n_qual}/{len(rows)}   undetected: {undet}   "
      f"frames total: {sum(r['frames'] for r in rows):,}")
print(f"FER range: {min(r['fer'] for r in rows) * 100:.2f}% - "
      f"{max(r['fer'] for r in rows) * 100:.2f}%")
print(f"iterations range: {min(r['avg_iters_ok'] for r in rows):.1f} - "
      f"{max(r['avg_iters_ok'] for r in rows):.1f}")
print(f"max iterations seen: {max(r['max_iters_ok'] for r in rows)}")
