# Mask table qualification — the seven design rows at 1,000 frames

| Field | Value |
|---|---|
| Question | Do the seven [code-design §6](../../docs/06-ldpc-code-design.md#6-mask-table-and-measured-performance) mask rows meet REQ-PERF-03 on evidence, not on a point estimate? |
| Trigger | [Spec v0.2 §6.1](../../docs/05-algorithm-spec.md#61-qualifying-a-mask) requires *n* ≥ 1,000 and a 95% upper confidence bound ≤ 10⁻². The published column was measured at **40 frames** with no *n* recorded |
| Model level | L2 fixed-point, layered normalized min-sum, `max_iters` = 100, `backend="fixed"` — the knobs `design_codes3.py` used |
| Masks | Rebuilt from `codes/v3_mother_{0,1,2}_*.npz` and **checked field by field against `design.json`** before measuring |
| Seeds | The originals, `2026 + round(QBER·10⁴)` — so the first 40 frames of each run reproduce the published result |
| Answer | **All seven qualify. 7,000 frames, 0 failures, 0 undetected errors** |
| Data | [remeasure_1000.csv](remeasure_1000.csv), [remeasure_1000.json](remeasure_1000.json), [run_1000.log](run_1000.log) |

## 0. The result in one line

The masks were sound; the column was never evidence. Re-measuring at 25× the sample size confirmed every row and changed no mask.

## 1. The result

| QBER | mask rate | *f* | *n* | *k* | FER | UB95 | Qualified | Mean iters | Worst iters |
|---|---|---|---|---|---|---|---|---|---|
| 1% | 0.850 | 1.874 | 1,000 | 0 | 0.00% | 0.30% | ✅ | 5.1 | 7 |
| 2% | 0.775 | 1.602 | 1,000 | 0 | 0.00% | 0.30% | ✅ | 6.3 | 8 |
| 3% | 0.701 | 1.545 | 1,000 | 0 | 0.00% | 0.30% | ✅ | 6.3 | 8 |
| 4% | 0.625 | 1.551 | 1,000 | 0 | 0.00% | 0.30% | ✅ | 6.0 | 7 |
| 5% | 0.575 | 1.490 | 1,000 | 0 | 0.00% | 0.30% | ✅ | 6.6 | 8 |
| 6% | 0.525 | 1.456 | 1,000 | 0 | 0.00% | 0.30% | ✅ | 6.6 | 8 |
| 8% | 0.400 | 1.493 | 1,000 | 0 | 0.00% | 0.30% | ✅ | 5.9 | 7 |

970 s wall, seven points in parallel. `k` = 0 everywhere, so the bound is 3/*n* = 0.30% — a factor 3.3 inside REQ-PERF-03's ceiling.

## 2. Why 40 frames could never have qualified these rows

This is the part worth keeping. At *n* = 40 and *k* = 0 the 95% upper bound is

$$3/40 = 7.50\%$$

**whatever the measurement shows.** Not one of the seven rows could have been qualified at that sample size — not because the masks were bad, but because 40 frames carries no information at the 10⁻² scale. The published column read `0.00` seven times and meant, strictly, "no failure in 40 tries", which is consistent with a true FER anywhere up to 7.5%.

The 40-frame pass is kept here as [remeasure_40.json](remeasure_40.json). Every field reproduces `design.json` exactly:

| QBER | Published iters | Reproduced | Published max | Reproduced |
|---|---|---|---|---|
| 1% | 4.95 | **4.95** | 6 | **6** |
| 2% | 6.425 | **6.425** | 8 | **8** |
| 3% | 6.55 | **6.55** | 8 | **8** |
| 4% | 5.875 | **5.875** | 7 | **7** |
| 5% | 6.60 | **6.60** | 7 | **7** |
| 6% | 6.60 | **6.60** | 8 | **8** |
| 8% | 5.875 | **5.875** | 6 | **6** |

All 84 comparisons (12 fields x 7 rows) are exact; [verify_40.py](verify_40.py) does the checking. That match is the evidence that the masks rebuilt here are the published masks and the measurement chain is unchanged. Without it, a clean 1,000-frame result would prove only that *some* set of masks decodes.

## 3. What this does and does not license

**Does:** every row may now be promoted to a PS mask table under §6.1. The iteration headroom is wide — the worst single frame in 7,000 took 8 iterations against `max_iters` = 100.

**Does not: this is not a general reprieve for small samples.** The reason these rows survived is that they were built conservatively. Compare what failed:

| | Margin-1.25 design rows | The Q = 5% mask that failed |
|---|---|---|
| *f* | 1.46 – 1.87 | 1.30 |
| Punctured columns | 0, except 1 at Q = 3% | **16** |
| FER at 1,000 | 0.00% | **10.70%** |

The design table trades a great deal of efficiency for threshold margin, and that margin is exactly what made it robust to a bad sample size. The masks that failed were the aggressive ones — chasing REQ-PERF-01 — and those are precisely the ones a 40-frame screen cannot be trusted on. Two of them passed such a screen and failed at 1,000: see [q05_operating_point](../q05_operating_point/README.md).

So the lesson survives the good news: **the sample size was wrong even though the answer was right.**

## 4. Mask integrity

`p`, `s`, `leak`, `rate`, `n_key`, `code_rate0` and `rank_ok` were asserted equal to `design.json` for all seven masks before any frame was decoded; a mismatch aborts. Every punctured column set still passes the GF(2) rank check, so the `leak = m − p` accounting of [spec §3.5](../../docs/05-algorithm-spec.md) holds.

**Zero undetected errors in 7,000 frames.** A decoder that converges to a wrong codeword would break the leakage accounting rather than merely cost a frame, so this is the safety-relevant number, not the FER.

## 5. What is still open

- **REQ-PERF-01 is untouched.** *f* = 1.46–1.87 here against a 1.15 target. Qualifying the table says these rows decode; it says nothing about their efficiency, and the conservative margin that makes them qualify is the same thing that makes *f* bad. The tension between REQ-PERF-01 and REQ-PERF-03 is now measured at both ends.
- **Only the L2 model.** These seven were not run through the RTL. All three mother codes are generated into `rtl/gen/`, so they could be; only `r700` at Q = 5% has been.
- **No 10⁻³ claim.** *n* = 1,000 resolves 10⁻² with a factor 3.3 of margin and cannot address REQ-PERF-03's stretch target, which needs *n* ≥ 3,000 for a bound alone.

## 6. Files

| File | Content |
|---|---|
| [remeasure.py](remeasure.py) | Rebuilds the masks, verifies them against `design.json`, measures. `python remeasure.py 1000` |
| [render_table.py](render_table.py) | Generates the doc's markdown table from the JSON, so no number is retyped |
| [remeasure_1000.csv](remeasure_1000.csv) / [.json](remeasure_1000.json) | The result, with *k*, UB95 and the qualification flag per row |
| [remeasure_40.json](remeasure_40.json) | The 40-frame reproduction of the published figures |
| [verify_40.py](verify_40.py) | Compares the 40-frame pass to design.json field by field - 84/84 exact |
| [run_1000.log](run_1000.log) | Full run log, including the mask verification |

```bash
uv run python results/mask_table_qualification/remeasure.py 1000
uv run python results/mask_table_qualification/render_table.py 1000
```
