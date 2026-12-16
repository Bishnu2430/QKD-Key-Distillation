# The Q = 5% operating point: dropping the puncturing

| Field | Value |
|---|---|
| Date | 15 Dec 2026 |
| Question | Can the failing Q = 5% reference mask be replaced without touching the RTL? |
| Answer | Yes. A different mask memory and a smaller `IMAX`, no rebuild |
| Model | L2 bit-true, 1,000 frames per point, two independent seeds |
| RTL | `ldpc_decoder_chunk`, Verilator 5.052, **1000/1000 decoded, 0 mismatches** |
| Chosen | `r700_q05_m0s125` with `IMAX` = 16 |
| Requirements | REQ-PERF-03 ✅ (was ❌), REQ-PERF-04 ✅ (was ❌), REQ-PERF-05 ✅ (was ❌) |

## 0. The result in one line

**64.1 Mbit/s goodput and a zero frame error rate at Q = 5%, against 23.2 Mbit/s and 10.7% — with no RTL change.**

## 1. The problem

`r700_q05_m16s125` had been the project's Q = 5% operating point since stage 5, used as the oracle for stages 5, 7, 8, 12 and 14. It was always run at four frames, so its frame error rate was never visible. [The REQ-VER-01 campaign](../ver01_bit_exactness/README.md) ran it at 1,000 and found **FER 9.4%** — nine times REQ-PERF-03's ceiling — which also pulled throughput below REQ-PERF-04's floor.

[E3](../e3_throughput_tradeoff/README.md) had already identified the cause and the cure: the 16 punctured columns nearly double the decode time, and dropping them in favour of pure shortening fixes it. E3 measured that at **40 frames** — the same sample size that hid the original problem. This work re-measures it at 1,000 before acting on it.

## 2. The candidate holds

Measured at 1,000 frames, seed 11, `I_max` = 32, on `v3_mother_1_r700`:

| Mask | Punctured | Shortened | Rate | *f* | FER | Iterations | Goodput | Secret |
|---|---|---|---|---|---|---|---|---|
| `m0s96` | 0 | 96 | 0.630 | 1.297 | **1.00%** | 14.6 | 39.6 | 13.5 |
| **`m0s125`** ← chosen | **0** | **125** | 0.602 | 1.394 | **0.00%** | **8.6** | **63.7** | **20.0** |
| `m0s128` | 0 | 128 | 0.599 | 1.405 | 0.00% | 8.2 | 66.3 | 20.6 |
| `m0s160` | 0 | 160 | 0.562 | 1.533 | 0.00% | 6.1 | 81.5 | 22.4 |
| `m16s125` (incumbent) | 16 | 125 | 0.628 | 1.303 | **10.70%** | 18.9 | 23.2 | 7.9 |

Goodput charges failed frames their full `I_max` and credits them nothing, which is what a link actually receives; it equals raw throughput whenever FER is 0. Secret is goodput × (1 − *f*·h(Q) − h(Q)), asymptotic BB84.

**The candidate gives 2.75× the goodput and 2.54× the secret key of the mask it replaces**, for 0.09 in reconciliation efficiency.

The goodput column above is the model's iteration counts put through the measured cycle model. The RTL run measures the chosen mask directly at **64.1 Mbit/s** on 8.55 mean iterations, against the model's 63.7 on 8.6 — agreement to 0.6%, the difference being rounding in the mean.

### Three independent confirmations of FER 0

| | Seed | Frames | Decoded |
|---|---|---|---|
| L2 model sweep | 11 | 1,000 | **1000/1000** |
| Vector generation (L2, bit-exact against Alice) | 7 | 1,000 | **1000/1000** |
| **RTL, Verilator 5.052** | 7 | 1,000 | **1000/1000, 0 mismatches** |

The RTL run agrees with the model on `ok` for 1000/1000 frames and on the iteration count for 1000/1000 frames, and every key bit matches on every frame.

### What 0 failures in 1,000 frames does and does not say

By the rule of three, zero events in 1,000 trials puts the 95% upper bound at **3.0 × 10⁻³**. That clears REQ-PERF-03's 10⁻² ceiling with confidence. It **cannot** resolve the 10⁻³ stretch goal — distinguishing 10⁻³ from 0 needs ~10⁴ frames, which is L2 model work, not RTL work.

## 3. Forty frames lied a second time

`m0s96` — one mask step below the candidate — reported:

| | 40 frames | 1,000 frames |
|---|---|---|
| FER | **0.00%** | **1.00%** |
| Iterations | 14.2 | 14.6 |

Exactly on REQ-PERF-03's ceiling, and invisible at the sample size E3 used. This is the second time a 40-frame row has hidden a frame error rate that matters, after `m16s125`'s 9.4%.

It also shows how steep the cliff is. Between 96 and 125 shortened columns — one step in the mask table — FER goes from 1% to 0 and mean iterations barely move. **The operating point needs margin, not just a passing number**, and `m0s125` has it where `m0s96` does not.

## 4. The throughput numbers in E3 are for a decoder that is not the one implemented

`scripts/sweep_e3.py` carries `CYCLES_PER_ITER = 10_149`, taken from `results/stage8_deep_pipeline`. That is the **flat** decoder. [Stage 11](../stage11_chunked_records/README.md) records both figures side by side:

| | r850 chunked | r700 chunked | r700 flat | r400 flat |
|---|---|---|---|---|
| Cycles per iteration | 8,686 | **11,227** | **10,149** | 16,276 |

`rtl/ldpc_axi.sv:117` instantiates `ldpc_decoder_chunk` with `CN_CHUNKS = 4`, so the implemented, integrated and bitstreamed decoder is the **chunked** one. Chunking was chosen at stage 11 for block RAM (44.5 against 71.5 tiles) and power (0.791 against 1.093 W), at a cost of 10.6% in cycles per iteration.

The RTL run confirms it independently, and the confirmation came before the constant was looked up. Regressing the testbench's per-frame cycle counts against iteration counts over all 1,000 frames gives

```
cycles = 617 + 11227 * iters
worst residual     0.0 cycles  (exact)
iteration range    7..11
```

**Zero residual on 1,000 frames** — the layered schedule is perfectly deterministic, so this is not a fit, it is the cycle count. The slope matches stage 11's recorded r700-chunked figure to the cycle.

Throughput therefore comes from measurement, not from a model: 49,536,000 key bits in 96,596,623 cycles at 125 MHz is **64.1 Mbit/s**. E3's constant would have predicted 70.4 — **9.8% optimistic**.

So every throughput figure derived from E3's table overstates the implemented design by about 10%. The conclusion is unaffected — REQ-PERF-04's floor is 50 Mbit/s — but the margin is 28%, not 43%.

`results/ver01_bit_exactness/README.md` already recorded the 10,149-against-11,227 distinction. It simply never propagated back into E3's throughput column.

## 5. I_max can drop to 16 for free, which closes REQ-PERF-05

At 11,227 cycles per iteration, worst-case latency at `I_max` = 32 is **2.88 ms**, over REQ-PERF-05's 2 ms bound. Measured at 1,000 frames on the candidate:

| I_max | FER | Mean iterations | Goodput | Latency | REQ-PERF-05 |
|---|---|---|---|---|---|
| 32 | 0.00% | 8.56 | 64.1 | 2.88 ms | ❌ |
| 24 | 0.00% | 8.56 | 64.1 | 2.16 ms | ❌ |
| 20 | 0.00% | 8.56 | 64.1 | 1.80 ms | ✅ |
| **16** ← chosen | **0.00%** | **8.56** | **64.1** | **1.44 ms** | ✅ |
| 12 | 0.00% | 8.56 | 64.1 | 1.08 ms | ✅ |
| 10 | 0.70% | 8.53 | 63.7 | 0.90 ms | ✅ |

**Nothing changes at all from 32 down to 12.** The knee is at 10. The observed iteration counts run 7 to 11, so an `I_max` of 12 is already above every frame in the set and anything higher is dead weight.

`I_max = 16` meets the bound with 28% to spare and sits four iterations clear of the knee. It is a write to the `IMAX` register at `0x4000_000C` — `max_iters` is a runtime input on `ldpc_decoder_chunk`, driven from `reg_imax` in `ldpc_axi.sv`, not a parameter. No rebuild.

REQ-PERF-05 was never met at `I_max` = 32 on the chunked decoder and the project had not noticed, because the bound had only been checked against the flat decoder's cycle count.

## 6. No RTL change, verified rather than assumed

Three checks, because "no RTL change" is the entire value of this result:

1. **The code-parameter header is mask-independent.** `rtl/gen/v3_mother_1_r700_params.svh` defines `N_B`, `M_B`, `Z`, `N_BITS`, `M_BITS`, `N_EDGES`, `COL_BITS`, `SHIFT_BITS`, `EDGE_BITS`, `MAX_ROW_DEG` — all properties of the mother code. Nothing about masks.
2. **The testbench derives the key-column count at runtime** by counting `CLS_KEY` entries in `mask.mem`, and `KEY_WORDS` is sized from `N_BITS` as an upper bound. It printed `mask: 387 key columns, 49536 key bits` without being told.
3. **The two mask generators agree.** `sweep_e3.py`'s column spreader and `export_test_vectors.py`'s take different code paths — the latter spreads over non-punctured columns only. With zero punctured columns they emit the identical 125-column set; checked, not assumed. The generated `mask.mem` is 387 key / 0 punctured / 125 shortened, and 387 × 128 = 49,536 key bits, matching the model exactly.

## 7. The spec rule that caused this — now fixed

Spec §6 at v0.1 read, in full:

> Given $\hat{Q}$, the PS selects the mask with the **lowest leakage** among masks whose design QBER $Q_d \ge \hat{Q}$.

There is no frame-error-rate term in it, and lowest leakage means highest rate, so **the rule actively preferred the mask least likely to decode** — rate 0.628 over 0.602, a 10.7% FER over none. Left alone it would have done it again at every other operating point.

Three failures compounded, and all three are now closed by [spec v0.2 §6.1](../../docs/05-algorithm-spec.md#61-qualifying-a-mask):

| Failure | Where | Fix |
|---|---|---|
| No FER constraint in the normative rule | spec §6, v0.1 | eligibility now requires qualification |
| The implementation used FER ≤ **0.10** — a decade looser than REQ-PERF-03 | `scripts/sweep_c1.py --fer-target` default | default now `0.01`, the requirement's ceiling |
| Candidates judged on **25 frames** (C1), later **40** (E3) | both sweeps' defaults | `--frames` default now 1,000; *n* ≥ 1,000 REQUIRED |

A 25-frame sample expects 0.25 failures at a 1% frame error rate and a 40-frame sample 0.4, so both read zero far more often than not. That is not hypothetical: **two separate masks passed small-sample screening and failed at 1,000** — `m16s125` at 9.4% and `m0s96` at 1.00%.

### Qualification is on a confidence bound, not a point estimate

`m0s96` is why. Its point FER is 1.00%, exactly REQ-PERF-03's ceiling, so a point-estimate rule admits it. §6.1 judges the 95% upper bound instead — $3/n$ when no failures are seen, $(k + 2\sqrt{k})/n$ otherwise:

| Mask | *n* | *k* | Point FER | Upper bound | Qualified |
|---|---|---|---|---|---|
| `m0s125` | 1,000 | 0 | 0.00% | **0.30%** | ✅ |
| `m0s128` | 1,000 | 0 | 0.00% | 0.30% | ✅ |
| `m0s160` | 1,000 | 0 | 0.00% | 0.30% | ✅ |
| `m0s96` | 1,000 | 10 | 1.00% | **1.63%** | ❌ |
| `m16s125` | 1,000 | 107 | 10.70% | 12.77% | ❌ |

Lowest leakage among the qualified masks is `m0s125` — so the corrected rule selects the operating point this work chose, rather than that choice being an exception to it.

### What was deliberately not changed

E3 argued for a different *objective* — choose the mask yielding the most secret key — which would select `m0s160` at 22.4 Mbit/s against 20.0. That costs *f* = 1.533 against 1.394, pushing REQ-PERF-01 further out. v0.2 changes the **constraint**, not the objective, and records E3's proposal as open. A correctness fix and a policy change should not ride in together.

> **Follow-up (16 Dec 2026):** at Q = 2% and Q = 6% the punctured incumbents *pass* §6.1, so leakage minimisation still selects them and gives 2.3× and 1.6× less secret key than the best qualified mask ([q02_q06_operating_points](../q02_q06_operating_points/README.md)). The constraint fix settles this point and not those; puncturing lowers leakage by construction, so the objective prefers exactly the masks that decode worst.

## 8. What is still open

- **REQ-PERF-01 is untouched.** *f* = 1.394 against a target of 1.15. Open since M3; a code-design problem, not a mask problem. Gate G2 anticipated it and its stated fallback is to amend the requirement.
- **Two other rate points have non-zero FER.** `r850_q02_m16s200` at 0.3% and `r700_q06_m16s180` at 0.5%, both inside the 1% ceiling but with 0.7 and 0.5 points of margin on a ±0.2 point measurement. Their mean iteration counts, 11.6 and 13.0, are high for their neighbours — the same puncturing signature. All eleven campaign points carry 16 punctured columns. Whether dropping them helps there too has not been measured.
- **The mask table for the PS does not exist, though its seven candidate rows now qualify.** This settles one operating point; REQ-FUN-03 wants ≥ 10. [Code design §6](../../docs/06-ldpc-code-design.md#6-mask-table-and-measured-performance)'s seven rows were re-measured at 1,000 frames and **all seven qualify** under spec §6.1 — 7,000 frames, 0 failures, 0 undetected errors ([mask_table_qualification](../mask_table_qualification/README.md)). The masks were sound; their FER column simply was not evidence, having come from 40-frame runs where the confidence bound is 7.50% whatever the outcome. Note those rows carry *f* = 1.46–1.87 against this point's 1.394, so they are not substitutes for it — assembling a PS table still means choosing, per QBER, between efficiency and the margin that makes a row qualify.
- **xsim confirmation pending.** Verilator ran all 1,000 frames and passed; the committed 20-frame set at `tv/r700_q05_m0s125/` is byte-identical to the leading 20 of that run — verified with `cmp` on `y`, `syndrome`, `xhat` and `mask.mem` — and awaits an xsim pass in Vivado. That overlap is what lets a 20-frame xsim run stand behind a 1,000-frame Verilator result, the same argument the REQ-VER-01 campaign used.
- **No post-implementation timing simulation.** This is behavioural RTL. REQ-VER-03 remains unrun, here as everywhere else.

## 9. Files

| File | What it is |
|---|---|
| `validate_1000.log` | Model sweep, five masks, 1,000 frames, seed 11 |
| `imax_1000.log` | I_max sweep on the candidate, 1,000 frames |
| `verilator_1000.log` | RTL run against the candidate, 1,000 frames |
| `cycle_model.txt` | Regression of measured cycles against iterations |
| `goodput.py` | The three throughput definitions, computed side by side |

Vector sets: `tv/r700_q05_m0s125/` (20 frames, committed) and `tv/ver01/r700_q05_m0s125/` (1,000 frames, gitignored, regenerate with `scripts/export_test_vectors.py --puncture-cols 0 --shorten-cols 125`).
