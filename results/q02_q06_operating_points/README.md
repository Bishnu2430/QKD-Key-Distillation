# Q = 2% and Q = 6% — the treatment works, and the selection rule still gets it wrong

| Field | Value |
|---|---|
| Question | ver01 left two points with non-zero FER. Does dropping the punctured columns help, as it did at Q = 5%? |
| Model level | L2 fixed-point, layered normalized min-sum, 1,000 frames per point, seed 11 |
| Cycle model | Per code, measured — see [decoder_cycle_model](../decoder_cycle_model/README.md) |
| Answer | **Yes: FER → 0, iterations halve, 1.65–2.24× the secret key.** But both incumbents *qualify*, so this is an optimisation, not a correctness fix |
| **Headline** | **[Spec §6](../../docs/05-algorithm-spec.md#6-rate-selection-ps) still selects the incumbents at both points, even with the new §6.1.** The constraint fix was necessary and is not sufficient |
| Data | [q02_q06_1000.csv](q02_q06_1000.csv), [q02_q06_1000.log](q02_q06_1000.log), [imax_q02_q06_1000.log](imax_q02_q06_1000.log) |

## 0. The result in one line

Dropping the puncturing more than doubles the secret key at Q = 2% and adds two thirds at Q = 6% — and the rule that is supposed to choose operating points would take neither.

## 1. The measurement

1,000 frames per point, `I_max` = 32 (ver01's setting), zero undetected errors anywhere.

| Point | leak | *f* | *k* | FER | UB95 | Qualified | Iters | *n*ₖₑᵧ | Goodput | Secret |
|---|---|---|---|---|---|---|---|---|---|---|
| **Q = 2%**, `r850`, h = 0.1414 | | | | | | | | | | |
| `m16s200` (ver01 incumbent) | **7,872** | 1.469 | 3 | 0.30% | 0.65% | ✅ | 11.6 | 37,888 | 46.6 | 30.3 |
| `m0s170` | 9,920 | 1.602 | 0 | 0.00% | 0.30% | ✅ | 6.3 | 43,776 | 99.1 | 62.6 |
| `m0s200` | 9,920 | 1.756 | 0 | 0.00% | 0.30% | ✅ | **5.1** | 39,936 | **111.5** | 68.0 |
| `m0s230` | 9,920 | 1.943 | 0 | 0.00% | 0.30% | ✅ | 4.3 | 36,096 | 120.3 | **70.2** |
| **Q = 6%**, `r700`, h = 0.3274 | | | | | | | | | | |
| `m16s180` (ver01 incumbent) | **17,728** | 1.339 | 2 | 0.20% | 0.48% | ✅ | 13.1 | 40,448 | 34.0 | 8.0 |
| `m0s150` | 19,776 | 1.303 | 0 | 0.00% | 0.30% | ✅ | 12.7 | 46,336 | 40.6 | 10.0 |
| `m0s180` | 19,776 | 1.421 | 0 | 0.00% | 0.30% | ✅ | **7.4** | 42,496 | **63.4** | **13.1** |
| `m0s210` | 19,776 | 1.562 | 0 | 0.00% | 0.30% | ✅ | 5.5 | 38,656 | 77.7 | 12.5 |

The puncturing signature from Q = 5% repeats at both points: **the 16 punctured columns roughly double the iteration count** (11.6 vs 5.1, 13.1 vs 7.4). Punctured variables arrive with no channel information and the decoder has to reconstruct them from neighbours.

## 2. The finding: §6.1 was necessary and is not sufficient

The [spec v0.2 fix](../../docs/05-algorithm-spec.md#61-qualifying-a-mask) filters masks by frame error rate, then minimises leakage among what survives. At Q = 5% that worked, because the punctured mask had a 10.7% FER and was filtered out.

**Here both incumbents pass the filter** — 0.65% and 0.48% upper bounds, inside the 10⁻² ceiling. So leakage minimisation runs, and:

| Q | §6 selects | Secret key | Best available | Secret key | Cost of the rule |
|---|---|---|---|---|---|
| 2% | `m16s200` | 30.3 | `m0s230` | **70.2** | **2.3× worse** |
| 6% | `m16s180` | 8.0 | `m0s180` | **13.1** | **1.6× worse** |

### Why this is structural, not bad luck

Leakage is $m - p$: a punctured bit is never transmitted, so **puncturing reduces leakage by construction**. Sixteen punctured columns at Z = 128 remove exactly 2,048 bits, which is the entire gap in the table — 9,920 → 7,872 and 19,776 → 17,728.

So minimising leakage *systematically prefers punctured masks*, and punctured masks are precisely the ones that decode worst. The objective and the failure mode are aligned. §6.1 only intervenes when a punctured mask fails outright; when one merely limps, leakage minimisation still takes it.

**I argued when writing §6.1 that E3's secret-key objective was "a change of objective, not a correctness fix" and deferred it. That judgement was incomplete.** The constraint fix resolves one of three points. At the other two the rule still chooses a mask that is 1.6–2.3× worse, for the same underlying reason, and no tightening of the FER filter changes that — the incumbents genuinely decode.

## 3. Where the optimum sits depends on QBER, which the rule cannot see

| | Q = 2% | Q = 6% |
|---|---|---|
| h(Q) | 0.1414 | 0.3274 |
| Secret fraction across the candidates | 0.58 – 0.65 | 0.16 – 0.23 |
| Best candidate | `m0s230`, the **most** shortened | `m0s180`, the **middle** |
| What dominates | throughput | efficiency |

At low QBER the secret fraction is high and barely moves with *f*, so raw speed wins and the optimum keeps sliding toward more shortening. At high QBER the secret fraction is small and acutely sensitive to *f*, so the aggressive `m0s210` loses to `m0s180` despite being 23% faster.

A single fixed objective — lowest leakage, or lowest *f*, or highest throughput — cannot track that. Secret key rate can, because it is the quantity that actually matters.

**The Q = 2% optimum is not bounded here.** `m0s230` beats the `m0s200` this work set out to test, and nothing rules out `m0s260` or beyond; the ladder was not extended. Any mask table built from this needs the sweep run until secret key turns over.

## 4. I_max — REQ-PERF-05 needs a cap at both points

Worst-case latency is mask-independent, so every mask on both codes breaches the 2 ms bound at `I_max` = 32 (2.23 ms on `r850`, 2.88 ms on `r700`). Measured ladders for the unpunctured masks:

| `I_max` | Q = 2% `m0s200` (`r850`) | | Q = 6% `m0s180` (`r700`) | |
|---|---|---|---|---|
| | FER | Worst case | FER | Worst case |
| 32 | 0.00% | 2.23 ms ❌ | 0.00% | 2.88 ms ❌ |
| 24 | 0.00% | 1.67 ms ✅ | 0.00% | 2.16 ms ❌ |
| 20 | 0.00% | 1.39 ms ✅ | 0.00% | 1.80 ms ✅ |
| 16 | 0.00% | 1.11 ms ✅ | 0.00% | **1.44 ms ✅** |
| 12 | 0.00% | **0.84 ms ✅** | 0.00% | 1.08 ms ✅ |
| 10 | 0.00% | 0.70 ms ✅ | 0.00% | 0.90 ms ✅ |
| 8 | 0.00% | 0.56 ms ✅ | **2.50%** ❌ | 0.72 ms ✅ |

**Recommended: `I_max` = 12 at Q = 2%, `I_max` = 16 at Q = 6%** — the same figure Q = 5% settled on. Both are register writes to `0x4000_000C`, no rebuild.

Q = 6% has its knee at 8 (25 failures, UB95 3.50%, does not qualify), so 16 sits two ladder steps clear. **Q = 2% has no knee anywhere on the ladder** — FER 0 and 5.12 iterations identically from 32 down to 8 — so 12 is chosen for margin rather than because 10 or 8 failed. The knee there is below 8 and was not located.

## 5. What this does not establish

- **Model only.** Neither replacement has been through the RTL. Q = 5%'s replacement was confirmed at 1,000 frames under Verilator; these have not been, and no test vectors were generated.
- **The incumbents are not broken.** Both qualify under §6.1. Nothing here says the current system produces wrong keys at Q = 2% or Q = 6% — only that it produces far less key than it could.
- **One seed.** Seed 11 throughout. The Q = 6% incumbent measured *k* = 2 here against ver01's *k* = 5 on its own seed; pooled that is 7 failures in 2,000 frames, UB95 0.61%, still qualifying. The two readings bracket a true FER of a few tenths of a percent.
- **No spec change is made here.** §6's objective is still lowest leakage. Changing it is a decision about what the system optimises, and this result is the evidence for taking it, not the taking of it.

## 6. Files

| File | Content |
|---|---|
| [sweep_q02_q06.py](sweep_q02_q06.py) | The mask sweep. Verifies the incumbents reproduce ver01's rate and *n*ₖₑᵧ |
| [imax_q02_q06.py](imax_q02_q06.py) | Secret-key comparison and the `I_max` ladders |
| [q02_q06_1000.csv](q02_q06_1000.csv) / [.log](q02_q06_1000.log) | The mask sweep result |
| [imax_q02_q06_1000.log](imax_q02_q06_1000.log) | Secret key and `I_max` |

```bash
uv run python results/q02_q06_operating_points/sweep_q02_q06.py 1000
uv run python results/q02_q06_operating_points/imax_q02_q06.py 1000
```
