# Decoder cycle model — one constant was standing in for three

| Field | Value |
|---|---|
| Question | How many cycles does a frame actually take, per mother code? |
| Why | `scripts/sweep_e3.py` uses `CYCLES_PER_ITER = 10,149` for everything. Every throughput and latency figure derived from it inherits that |
| Method | Regressed from [ver01](../ver01_bit_exactness/summary.csv)'s **measured RTL** `cycles_max` / `iters_max_converged`, two points per code; the rest check it |
| Answer | **8,686 / 11,227 / 16,276 cycles an iteration** for `r850` / `r700` / `r400`. All eleven ver01 points reproduce **exactly** |
| Consequence | **REQ-PERF-05 is breached at every operating point the project has**, not only at Q = 5% |
| Data | [cycle_models.log](cycle_models.log), [cycle_models.py](cycle_models.py) |

## 1. The model

$$\text{cycles} = C_{\text{fixed}} + C_{\text{iter}} \cdot \text{iterations}$$

| Code | base | $C_{\text{fixed}}$ | $C_{\text{iter}}$ | Points reproduced |
|---|---|---|---|---|
| `v3_mother_0_r850` | 77 × 512 | 309 | **8,686** | 2/2 exact |
| `v3_mother_1_r700` | 154 × 512 | 617 | **11,227** | 3/3 exact |
| `v3_mother_2_r400` | 307 × 512 | 1,229 | **16,276** | 2/2 exact |

Two parameters per code, fitted on two points, predicting eleven. The three points that *failed* in ver01 are the sharpest check, because their `cycles_max` is set by a frame that ran the full 32 iterations and never converged — a value the fit never saw:

| Point | Measured `cycles_max` | Model at 32 iterations | |
|---|---|---|---|
| `r850_q02_m16s200` | 278,261 | 278,261 | exact |
| `r700_q05_m16s125` | 359,881 | 359,881 | exact |
| `r700_q06_m16s180` | 359,881 | 359,881 | exact |

A further consistency check falls out for free: `r400_q08_m16s0` and `r400_q10_m16s64` are **different masks** at the same iteration count, and their `cycles_max` is **identical** (131,437). Cycle cost is a function of the code and the iteration count only — not of the mask. That is what licenses the model's form, and it is why a mask change costs nothing in cycles per iteration.

`C_iter` rises with the number of block rows (77 → 154 → 307), which is what a layered schedule walking block rows should do, but not proportionally: 112.8, 72.9 and 53.0 cycles per block row respectively. There is per-layer overhead that amortises as layers grow.

## 2. The single constant is wrong three times

| Code | Measured | `sweep_e3.py`'s 10,149 | Error in every derived throughput |
|---|---|---|---|
| `r850` | 8,686 | | **+16.8%** — figures *overstated* |
| `r700` | 11,227 | | −9.6% — figures understated |
| `r400` | 16,276 | | **−37.6%** — figures badly understated |

The 10,149 figure is the **flat** decoder from stage 8. `rtl/ldpc_axi.sv:117` instantiates `ldpc_decoder_chunk`. The [Q = 5% work](../q05_operating_point/README.md) corrected this for `r700` by measuring that path directly; this generalises it, and shows the correction has a different sign on `r850`.

## 3. REQ-PERF-05 was never met anywhere

This is the finding that matters. Worst-case latency is $(C_{\text{fixed}} + C_{\text{iter}} \cdot I_{max}) / f_{clk}$, mask-independent, so at ver01's $I_{max} = 32$ and 125 MHz:

| Code | Serves | Worst case at $I_{max}$ = 32 | REQ-PERF-05 (≤ 2 ms) | Largest $I_{max}$ that fits |
|---|---|---|---|---|
| `r850` | Q = 1–2% | 2.23 ms | ❌ | **28** |
| `r700` | Q = 3–6% | 2.88 ms | ❌ | **22** |
| `r400` | Q = 8–10% | **4.18 ms** | ❌ | **15** |

Q = 5% was not a special case. **Every operating point in the project breaches the 2 ms bound at $I_{max}$ = 32**, and `r400` — which serves the top of the QBER range — is more than double it. The bound had only ever been checked against the flat decoder's cycle count, where $32 \times 10{,}149 = 325{,}000$ cycles is 2.60 ms and would have failed too.

Because $I_{max}$ is a runtime input (`reg_imax`, register `0x4000_000C`), every one of these is a register write rather than a rebuild. What it costs is frames that would have converged between the new $I_{max}$ and 32 — which is why the figure has to be chosen per operating point against a measured iteration distribution, not set globally.

## 4. Scope and limits

- **The model is measured, not derived.** It comes from ver01's RTL runs. It is not a reading of the RTL's schedule, so it describes the configuration ver01 ran — `CN_CHUNKS = 4`, that edge table, that layer count.
- **It covers converged and timed-out frames**, which is all ver01 recorded. It says nothing about the AXI wrapper's framing overhead; stage 12's measurements cover that separately.
- **Two points per code is thin for a two-parameter fit** — it is exactly determined, not over-determined, for `r850` and `r400`. The eleven-point agreement is what makes it credible, in particular the three timed-out points the fit never saw.
- `r400` has only two distinct iteration counts among its clean points, so its fit leans on the Q = 8% pair; the Q = 10% point agrees but adds no new iteration value.

## 5. Reproduce

```bash
uv run python results/decoder_cycle_model/cycle_models.py
```

Reads `results/ver01_bit_exactness/summary.csv` only. No decoding, no RTL run — it is arithmetic over measurements already committed.
