"""Benchmark: toeplitz_hash's two methods, and where `auto` should switch.

`window` and `kronecker` compute the same function and must return identical
bits (asserted in tests/test_model.py). They differ only in cost, and
`method="auto"` picks between them on `model.hashing.AUTO_WINDOW_BUDGET`, a
memory budget: window materialises an `out_len x n` uint8 view.

This prints, per size, which method `auto` would take, what each costs, which
is actually faster, and whether they agree - flagging any size where `auto`
takes the slower one. Run it after changing the budget.

Why it exists: the budget was 4 MB, putting the switch at n = 62,500 for a
64-bit verification tag. The project's unshortened operating points sit at
n_key 65,408-65,536, just over that line, so they took the kronecker path and
spent ~91% of each frame in a bignum multiply - 2 frames/s rather than 20,
which made 10^5-frame runs for REQ-VER-02 look unaffordable when they were not.
Window turned out to be faster at *every* size measured, up to 198x at
n = 524,288, so the budget is now 64 MB. See results/mask_table_publishable.

    uv run python scripts/bench_hashing.py
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
from model import hashing  # noqa: E402

TAG = 64
rng = np.random.default_rng(20261219)

BUDGET = hashing.AUTO_WINDOW_BUDGET
print(f"tag_bits = {TAG}; auto budget {BUDGET:,} bytes "
      f"-> switches at n = {BUDGET // TAG:,}\n")
print(f"{'n':>8} {'n*tag':>12} {'auto picks':>11} {'window s':>10} {'kronecker s':>12} "
      f"{'faster':>10} {'identical':>10}")
print("-" * 80)

for n in (16_384, 32_768, 43_776, 52_608, 62_500, 65_408, 65_536,
          131_072, 262_144, 524_288):
    x = rng.integers(0, 2, size=n, dtype=np.uint8)
    seed = rng.integers(0, 2, size=n + TAG - 1, dtype=np.uint8)

    t0 = time.perf_counter()
    w = hashing.toeplitz_hash(seed, x, TAG, method="window")
    tw = time.perf_counter() - t0

    t0 = time.perf_counter()
    k = hashing.toeplitz_hash(seed, x, TAG, method="kronecker")
    tk = time.perf_counter() - t0

    same = np.array_equal(w, k)
    picks = "window" if n * TAG <= BUDGET else "kronecker"
    faster = "window" if tw < tk else "kronecker"
    flag = "" if picks == faster else "   <-- WRONG"
    print(f"{n:>8} {n * TAG:>12,} {picks:>11} {tw:>10.4f} {tk:>12.4f} "
          f"{faster:>10} {str(same):>10}{flag}")

print()
print("window memory at n = 65,536: "
      f"{65_536 * TAG / 1e6:.1f} MB for the sliding view (uint8)")
