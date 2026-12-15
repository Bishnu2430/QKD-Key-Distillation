"""Check the 40-frame pass against design.json field by field.

Console output rounds to 2dp, which is not good enough to claim an exact
reproduction. This compares the stored values.
"""
import json
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]

design = json.loads(
    (REPO / "results/m3_code_design_v3/design.json").read_text(encoding="utf-8")
)
pub = {v["qber"]: v for v in design["validation"]}

got = {
    r["qber"]: r
    for r in json.loads(
        (REPO / "results/mask_table_qualification/remeasure_40.json").read_text(
            encoding="utf-8"
        )
    )["rows"]
}

FIELDS = ["fer", "avg_iters_ok", "max_iters_ok", "undetected", "n_key", "rate",
          "p", "s", "leak_bits", "efficiency", "frames", "mask_id"]

bad = 0
for q in sorted(pub):
    for f in FIELDS:
        a, b = pub[q][f], got[q][f]
        same = abs(a - b) < 1e-12 if isinstance(a, float) else a == b
        if not same:
            print(f"  MISMATCH q={q} {f}: published {a!r} vs reproduced {b!r}")
            bad += 1
    pi = pub[q]["avg_iters_ok"]
    gi = got[q]["avg_iters_ok"]
    print(f"q={q * 100:4.1f}%  iters {pi:.9f} vs {gi:.9f}   "
          f"max {pub[q]['max_iters_ok']} vs {got[q]['max_iters_ok']}   "
          f"fer {pub[q]['fer']} vs {got[q]['fer']}")

print()
print(f"fields compared: {len(FIELDS)} x {len(pub)} = {len(FIELDS) * len(pub)}")
print("EXACT MATCH on every field" if bad == 0 else f"{bad} MISMATCHES")
