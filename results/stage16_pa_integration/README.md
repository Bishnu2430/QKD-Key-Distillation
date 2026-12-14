# Stage 16 — privacy amplification as an AXI peripheral: the whole wrapper costs 74 LUTs

| Field | Value |
|---|---|
| Built by | Bishnu, Vivado GUI |
| Date | 14 Dec 2026 (simulation 25 Nov 2026) |
| Design | `pa_axi` — AXI4-Lite control + AXI4-Stream router around `toeplitz_pa` |
| Tool | Vivado ML Standard 2025.2, `xc7z020clg400-1`, out-of-context, 125 MHz |
| Pre-check | Verilator 5.052, six tests, zero width warnings |
| Confirmed | xsim, six tests, `STAGE 16 PASSED`, `CYCLES = 177` |

## The result

| | Target | Measured | |
|---|---|---|---|
| REQ-IMP-02 timing at 125 MHz | WNS ≥ 0 | **+0.189 ns**, 0 failing of 3,232 | ✅ |
| Slice LUTs | — | **6,858 (12.89%)** | |
| Slice registers | — | 901 (0.85%) | |
| Block RAM | — | 11.5 tiles (8.21%) | |
| Dynamic power | — | 0.057 W | |
| Route status | — | 10,228 routable nets, 0 routing errors | |

The only DRC check raised is `ZPS7-1` (PS7 block required), which is expected and harmless in an out-of-context build with no processing system instantiated.

## What the wrapper actually costs

Stage 15 built the bare engine on the same device with the same constraints, so the two builds subtract cleanly:

| | `toeplitz_pa` (stage 15) | `pa_axi` (stage 16) | Wrapper |
|---|---|---|---|
| Slice LUTs | 6,784 | 6,858 | **+74** |
| Slice registers | 775 | 901 | **+126** |
| Block RAM tiles | 11.5 | 11.5 | **0** |
| WNS | +0.156 ns | +0.189 ns | **+0.033 ns** |
| Dynamic power | 0.054 W | 0.057 W | **+3 mW** |

Vivado's per-hierarchy power table makes the split explicit and confirms the subtraction is not an artefact of two separate runs:

```
+--------+-----------+
| Name   | Power (W) |
+--------+-----------+
| pa_axi |     0.057 |
|   u_pa |     0.054 |
+--------+-----------+
```

The engine reproduces stage 15's 0.054 W to the milliwatt, and the wrapper is the 3 mW difference.

### Confirmed a second way (15 Dec 2026)

The +74 above is a *subtraction* across two separate builds. A hierarchical utilisation report on the routed `pa_axi` design measures the split directly inside one build, with no subtraction at all:

```
+------------+-------------+------------+------------+---------+------+-----+--------+--------+
|  Instance  |    Module   | Total LUTs | Logic LUTs | LUTRAMs | SRLs | FFs | RAMB36 | RAMB18 |
+------------+-------------+------------+------------+---------+------+-----+--------+--------+
| pa_axi     |       (top) |       6858 |       6858 |       0 |    0 | 901 |     11 |      1 |
|   (pa_axi) |       (top) |         85 |         85 |       0 |    0 | 122 |      0 |      0 |
|   u_pa     | toeplitz_pa |       6774 |       6774 |       0 |    0 | 779 |     11 |      1 |
+------------+-------------+------------+------------+---------+------+-----+--------+--------+
```

The `(pa_axi)` row is logic living at the wrapper's own level — the AXI4-Lite register file and the stream router, and nothing else: **85 LUTs and 122 registers**.

The two methods differ slightly and the difference is itself informative. Built inside the wrapper the engine comes out at 6,774 LUTs / 779 FFs, against 6,784 / 775 standalone — it lost 10 LUTs and gained 4 registers to cross-hierarchy optimisation. That reconciles the two numbers exactly:

| | LUTs | Registers |
|---|---|---|
| Wrapper's own level (measured) | 85 | 122 |
| Change in the engine | −10 | +4 |
| **Net cost of adding the wrapper** | **75** | **126** |
| Subtraction across builds | 74 | 126 |

Registers agree to the register. LUTs agree to within one, which is the cross-hierarchy LUT combining the report's own footnote warns about. **74 LUTs is not an artefact of comparing two runs** — the wrapper really is that small.

Block RAM confirms independently: all 11 RAMB36 and the 1 RAMB18 sit inside `u_pa`, and the wrapper adds zero memory, zero LUTRAM and zero SRL.

**74 LUTs is far below the 200 predicted**, and far below stage 12's precedent of ~450 LUTs for the decoder's wrapper. The primitive counts say where it went, and they are a better witness than the slice total:

| Primitive | Stage 15 | Stage 16 | Δ |
|---|---|---|---|
| LUT2 | 199 | 264 | **+65** |
| LUT3 | 208 | 275 | **+67** |
| LUT4 | 6,044 | 6,063 | +19 |
| LUT5 | 408 | 421 | +13 |
| LUT6 | 2,989 | 3,028 | +39 |
| LUT1 | 28 | 29 | +1 |
| **LUT primitives** | **9,876** | **10,080** | **+204** |
| **Slice LUTs (sites)** | **6,784** | **6,858** | **+74** |
| CARRY4 | 26 | 34 | +8 |
| FDRE + FDSE | 775 | 901 | +126 |

Two things are visible here. First, the wrapper is **+65 LUT2 and +67 LUT3** — one or two small gates per bit of a 64-bit word, which is exactly the shape of the stream router: a 2:1 select on `tdata` one way and a gate on `tdata` the other. Second, the 204 new primitives occupy only 74 new sites, because LUT combining absorbed the rest: dual-output LUTs rose from 3,092 to 3,222, so 130 of the new primitives moved in as the second half of a LUT already there. A design this sparse in small gates packs almost for free.

The +8 CARRY4 is the 32-bit `CYCLES` counter. The +126 registers are the register file and its handshake — `CTRL`/`NCHUNKS`/`CYCLES` plus the cycle counter, the latched AXI addresses and the response flags (`ID` is a constant and `STATUS` is derived, so neither costs storage). That is storage, not logic, and on a part with 106,400 flip-flops it is free.

This is the project's fifth resource prediction and the second that was not wildly off, but it erred in the direction that matters least: **predicted 7,000–7,400 LUTs, measured 6,858 — below the range, not above it.**

### What it means for the device budget

| | Stage 13 system | + stage 16 | REQ-IMP-03 | |
|---|---|---|---|---|
| Slice LUTs | 28,241 (53.08%) | **35,099 (65.98%)** | ≤ 70% | ✅ 4.0 points spare |
| Block RAM | 53.5 (38.21%) | 65.0 (46.43%) | ≤ 80% | ✅ |
| PL dynamic power | 0.847 W | **0.904 W** | ≤ 1.0 W (REQ-PERF-06) | ✅ |

Still a sum of two out-of-context builds rather than a measurement of an integrated design, and the AXI interconnect the block design adds is not in it. But the wrapper costing 74 LUTs instead of 450 means stage 15's 4.2 points of margin became 4.0 rather than 3.3, which is the difference between tight and uncomfortable.

## Timing: the wrapper is not on the critical path

```
Slack (MET):       0.189 ns
Source:            u_pa/blk_mem_reg_1/CLKBWRCLK   (block RAM output)
Destination:       u_pa/acc_reg[133]/D            (the accumulator)
Data Path Delay:   7.806 ns  (logic 3.202 ns / 41%, route 4.604 ns / 59%)
Logic Levels:      4  (LUT4=1, LUT6=3)
```

Both endpoints are inside `u_pa`. The critical path is the same block RAM → AND-XOR tree → accumulator path stage 15 measured, with the same 3.202 ns of logic and the same four LUT levels; only the route delay moved, by 14 ps. **Nothing the wrapper adds appears in the top ten paths at all.**

Slack improved by 33 ps over stage 15 despite 74 more LUTs, which is placement noise, not an effect — a design at 12.89% occupancy has the whole device to spread into, and the accumulator bit that happens to be worst moved from `acc_reg[21]` to `acc_reg[133]`.

> The caveat from stage 15 stands unchanged and is the reason the block design is the next step rather than the last one. **59% of the path is routing at 12.89% occupancy.** Stage 11 is the precedent: r850 failed at −0.094 ns with every top path 80–94% routing, and the fix was reducing block RAM to shorten routes — congestion, not logic. +0.189 ns here is not a prediction that timing closes at 66% occupancy with an AXI interconnect in the way.
>
> If it fails there, the first thing to try is still the block RAM output register synthesis keeps suggesting (`Synth 8-7052`), which would move the 2.454 ns `Prop_ramb36e1_CLKBWRCLK_DOBDO` delay inside the primitive for one extra cycle per chunk out of 2,058.

## Why this design: one DMA, in series

PA sits **between the DMA and the decoder**, not beside it, and routes traffic one way or the other according to `CTRL.pa_mode`:

- `pa_mode = 0` — the decoder path. `S_AXIS` goes to the decoder, the decoder's output goes to `M_AXIS`. The module is a wire with a 2:1 mux in it.
- `pa_mode = 1` — the PA path. `S_AXIS` feeds the hashing engine, the engine's output goes to `M_AXIS`. The decoder is isolated.

The alternative was a second AXI DMA with its own stream pair, which is the conventional answer and would let both blocks run concurrently. It was rejected on cost: an AXI DMA in simple mode is 1,200–1,800 LUTs, against roughly 2,200 LUTs of margin under REQ-IMP-03 at the time the choice was made. Spending two thirds of the remaining device on a second DMA to parallelise two blocks that run in strict sequence per frame anyway — decode, verify, then hash — buys nothing the key rate can use.

The cost of the choice is that the PS must set `pa_mode` between phases and cannot overlap them. At 31 Mbit/s of PA against the decoder's frame rate that is not the bottleneck, and the serial arrangement is what makes the wrapper 74 LUTs instead of 1,500.

## Register map

At the peripheral's own AXI4-Lite base address:

| Offset | Name | Access | Contents |
|---|---|---|---|
| `0x00` | `ID` | R | `0x51504131` — "QPA1" |
| `0x04` | `CTRL` | R/W | `start[0]` (self-clearing), `soft_reset[1]`, `irq_en[2]`, `pa_mode[3]` |
| `0x08` | `STATUS` | R | `busy[0]`, `done[1]` |
| `0x0C` | `NCHUNKS` | R/W | ℓ / 256 — the number of output chunks |
| `0x10` | `CYCLES` | R | hashing cycles of the last completed run |

*N* is not a register: the engine measures it from `TLAST` on the block packet. ℓ comes from `NCHUNKS`, so it is always a multiple of 256 — the PS rounds the finite-key length **down** to the chunk boundary, which is safe because the first ℓ′ rows of a Toeplitz matrix are themselves a Toeplitz matrix, so a shorter output is still a valid 2-universal hash.

## Verification: six tests, and two bugs the tests found

All six pass in both Verilator and xsim, with `CYCLES = 177` identical in the two tools.

| Test | What it proves |
|---|---|
| 1 | AXI4-Lite reads and writes: `ID` reads back, `NCHUNKS` round-trips, `pa_mode` is low after reset |
| 2 | Bypass forward — DMA → decoder, 8 words, `TLAST` on the last |
| 3 | Bypass reverse — decoder → DMA, 8 words |
| 4 | PA mode bit-exact against the L2 model, `CYCLES` readable |
| 5 | Bypass still transparent **after** a PA run |
| 6 | A `start` written while in bypass is rejected, and a correct run afterwards still works |

Tests 2, 3 and 5 are the ones that matter for not breaking what already works: inserting this module in series puts it on the decoder's critical data path forever, so bypass transparency in both directions — and after the engine has been used — is the precondition for everything downstream.

**Seven mutations were injected and six were caught.** The survivor is genuinely equivalent to the original once `pa_start` exists (below), so it is not a coverage gap.

Two real bugs came out of writing these tests, both mine, both in the pre-check:

**`STATUS.done` latched a level, not an edge.** The first version set `reg_done` from `pa_done` directly. The engine holds `done` high until the next start, so software that started block *n*+1 and then polled `STATUS` would see `done` immediately and read block *n*'s output — a silent wrong-data bug, not a hang. What makes it worth recording is how it was found: **the testbench passed the data comparison on stale values** left in the capture array from the previous test, reporting `got_n = 0` with all 8 words matching. Only the word count exposed it. A comparison loop that runs zero times reports success. The fix latches the rising edge with `pa_start` taking priority:

```systemverilog
pa_done_q <= pa_done;
if (pa_start) reg_done <= 1'b0;
else if (pa_done && !pa_done_q) begin
  reg_done <= 1'b1; reg_cycles <= cycle_cnt;
end
```

**A stray `start` in bypass mode wedged the peripheral.** Writing `CTRL.start` while `pa_mode = 0` took the engine out of `S_IDLE`, where it began consuming decoder traffic as if it were a seed packet; and because its FSM accepts `start` only in `S_IDLE`, the *next* legitimate start was dropped. One spurious register write would have corrupted a frame and then silently ignored the recovery attempt. The fix is one line, and test 6 exists to keep it:

```systemverilog
assign pa_start = start_pulse & reg_pa_mode;
```

## Files

| File | Contents |
|---|---|
| `pa_axi_utilization_placed.rpt` | 6,858 LUTs (12.89%), 901 registers, 11.5 block RAM |
| `pa_axi_utilization_hier.rpt` | Per-hierarchy split: wrapper level 85 LUTs / 122 FFs, `u_pa` 6,774 / 779 |
| `pa_axi_timing_summary_routed.rpt` | WNS +0.189 ns, 0 failing of 3,232 endpoints |
| `pa_axi_power_routed.rpt` | 0.057 W dynamic, `u_pa` 0.054 W of it, vectorless |
| `pa_axi_route_status.rpt` | 10,228 routable nets, 0 routing errors |
| `pa_axi_simulate.log` | xsim, six tests, `STAGE 16 PASSED` |

## Reproduce

The out-of-context build needs the synthesis top set explicitly. Running a simulation sets `sim_1`'s top, **not** `sources_1`, and this build was launched once against a stale `sources_1` and silently rebuilt stage 15 instead — the reports came back named `toeplitz_pa_*` with 6,784 LUTs. Read the property back before launching:

```bash
set_property top pa_axi [get_filesets sources_1]
get_property top [get_filesets sources_1]
```

The report filenames are the confirmation: `pa_axi_*` means the right design was built.

`pa_axi_wrap.v` — the pure Verilog-2001 shell — is not exercised by this build, which takes `pa_axi` directly as its top. The shell exists because Vivado's Module Reference flow (UG994) cannot take a SystemVerilog module as the top of a referenced hierarchy, and it is wiring only, no logic. The testbench drives the shell rather than `pa_axi`, so its ~60 port connections are checked in simulation; synthesis of the shell happens when the block design instantiates it.

Full click-by-click in `docs/stages/16-pa-integration.md` (kept locally, not tracked).

## What is still open

The block design. This peripheral has never been instantiated alongside the decoder, the DMA and the PS, and the two numbers that matter about this stage — whether timing closes at 66% occupancy, and whether the serial stream arrangement actually works against a real DMA — cannot be answered by an out-of-context build.
