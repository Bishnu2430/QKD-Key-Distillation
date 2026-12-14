# Stage 17 — the whole system with privacy amplification: closes at 125 MHz, 66% full

| Field | Value |
|---|---|
| Built by | Bishnu, Vivado GUI |
| Date | 14 Dec 2026 |
| Design | `qkd_system_wrapper` — PS7 + DMA + interconnect + `ldpc_axi_wrap_0` + `pa_axi_wrap_0` |
| Tool | Vivado ML Standard 2025.2, `xc7z020clg400-1`, 125 MHz (`FCLK_CLK0`) |
| Outcome | `write_bitstream completed successfully`, `qkd_system_wrapper.bit`, 4,045,694 bytes |

This is the first build of the complete datapath: both engines, the DMA, and the processing system on one device. Stage 13 was the same system without privacy amplification, so the two subtract cleanly.

## The result

| | Target | Measured | |
|---|---|---|---|
| REQ-IMP-02 timing at 125 MHz | WNS ≥ 0 | **+0.079 ns**, 0 failing of 52,749 | ✅ |
| REQ-IMP-03 LUT budget | ≤ 70% | **66.24%** (35,240 of 53,200) | ✅ |
| Hold | WHS ≥ 0 | +0.020 ns, 0 failing of 52,749 | ✅ |
| Pulse width | WPWS ≥ 0 | +2.750 ns, 0 failing of 20,946 | ✅ |
| Route status | 0 errors | 54,157 routable nets, **0 routing errors** | ✅ |
| DRC | no errors | 9 checks, **all Warning**, none in our RTL | ✅ |
| Bitstream | written | yes, `Bitgen Completed Successfully` | ✅ |

`All user specified timing constraints are met.`

## Against stage 13 — what adding privacy amplification cost the system

| | Stage 13 (no PA) | Stage 17 (with PA) | Δ |
|---|---|---|---|
| Slice LUTs | 28,241 (53.08%) | **35,240 (66.24%)** | **+6,999** (+13.16 pts) |
| — LUT as logic | 27,553 | 34,552 | +6,999 |
| — LUT as memory | 688 | 688 | **0** |
| Slice registers | 18,996 (17.85%) | 20,019 (18.81%) | +1,023 |
| **Occupied slices** | 8,184 (61.53%) | **10,292 (77.38%)** | **+2,108** (+15.85 pts) |
| Block RAM tiles | 53.5 (38.21%) | 65 (46.43%) | +11.5 |
| Unique control sets | 946 | 975 | +29 |
| F7 / F8 muxes | 100 / 36 | 100 / 36 | 0 / 0 |
| Logical nets | 59,170 | 70,647 | +11,477 |
| Routable nets | 43,626 | 54,157 | +10,531 |
| Timing endpoints | 49,364 | 52,749 | +3,385 |
| **WNS** | +0.072 ns | **+0.079 ns** | **+0.007 ns** |
| WHS | +0.033 ns | +0.020 ns | −0.013 ns |
| Total on-chip power | 2.541 W | 2.586 W | +45 mW |
| Junction temperature | 54.3 °C | 54.8 °C | +0.5 °C |

The block RAM delta is exactly the PA's 11.5 tiles (+11 RAMB36, +1 RAMB18). Zero distributed RAM or SRL was added — the PA keeps its seed and block storage entirely in block RAM.

### The resource prediction

Sum of parts was 28,241 (stage 13 system) + 6,858 (stage 16 PA out-of-context) = **35,099**. Measured **35,240**, an error of **+141 LUTs, +0.40%**.

That is the sixth resource prediction on this project and by a wide margin the most accurate. The +141 is not slop in the estimate — it is real logic that neither input build contained: `axi_smc` grew from two master ports to three for the PA's AXI4-Lite slave, and `xlconcat_0` grew from three interrupt inputs to four. Registers tell the same story: +1,023 measured against the PA's own 901, leaving +122 for the extra interconnect port.

## The question stage 16 left open, and the answer

Stage 16 measured the PA out-of-context at **WNS +0.189 ns** and the open question was whether that margin would survive at ~66% occupancy with an AXI interconnect in the way. It did not survive as +0.189 ns — but it did not need to, and the framing was wrong.

The system came in at **+0.079 ns, which is 7 ps *better* than stage 13's +0.072 ns.** Adding privacy amplification did not cost the system any timing margin at all.

What actually happened is that the worst path moved house:

| | Stage 13 worst path | Stage 17 worst path |
|---|---|---|
| Source | `ldpc_axi_wrap_0/.../u_dec/t_q_reg[32][0]/C` | `pa_axi_wrap_0/.../u_pa/blk_mem_reg_0/CLKBWRCLK` |
| Destination | `.../u_dec/idx_reg[32][0]/CE` | `.../u_pa/acc_reg[235]/D` |
| Data path delay | 7.335 ns (logic 28.2% / route 71.8%) | 7.570 ns (logic 42.0% / route 58.0%) |
| Logic levels | 6 (CARRY4=1 LUT3=1 LUT4=2 LUT5=2) | 4 (LUT4=1 LUT5=1 LUT6=2) |
| Clock path skew | −0.263 ns | −0.259 ns |
| Slack | **+0.072 ns** | **+0.079 ns** |

The decoder's own worst path in this build is +0.081 ns — 9 ps *better* than it was in stage 13, because the placer had to spread it and happened to find a shorter route. The ten worst setup paths in the design sit between +0.079 and +0.135 ns: two in the PA, eight in the decoder. Both engines independently land in the same 56 ps band.

### Why they land there: the clock, not the logic

Both builds report a clock path skew of about **−0.26 ns** — the source flop's clock arrives later than the destination flop's, which comes straight off the setup budget. On the stage-17 critical path:

```
Clock Path Skew:        -0.259ns (DCD - SCD + CPR)
  Destination Clock Delay (DCD):    2.826ns
  Source Clock Delay      (SCD):    3.231ns
  Clock Pessimism Removal (CPR):    0.147ns
Clock Uncertainty:      0.125ns
```

There is one BUFG (`BUFGCTRL_X0Y16`) carrying `clk_fpga_0` to **20,438 loads** across all six clock regions of the device. The insertion delay down that tree differs by a few hundred picoseconds depending on where a flop sits, and skew plus uncertainty together take 384 ps out of the 8 ns period before any logic runs. That cost is identical in stage 13 and stage 17, which is why both builds converge on the same slack regardless of what is in the fabric.

The practical consequence: **this design is clock-distribution-limited at 125 MHz, not logic-limited.** Shortening a datapath buys very little. If a future stage needs more margin, the lever is the clock tree (a second BUFG, or regional buffers), not the arithmetic.

## Congestion — the router noticed

Placement took 8:54; routing took **33:21**. The log explains why:

```
WARNING: [Route 35-447] Congestion is preventing the router from routing all nets.
The router will prioritize the successful completion of routing all nets over
timing optimizations.
```

Post-placement congestion estimate:

| Direction | Global congestion region | Short congestion region |
|---|---|---|
| North | 2×2 | 4×4 |
| South | 4×4 | 8×8 |
| **East** | **16×16** | 8×8 |
| **West** | **16×16** | 8×8 |

Global routing utilisation is comfortable in aggregate — 24.4% vertical, 32.6% horizontal — so the congestion is local and east-west, which is the signature of the decoder's wide permute and shift network rather than of the design being globally too big.

The warning is worth recording honestly: the router **gave up on timing optimisation** in order to finish routing, and the design still closed at +0.079 ns with 0 failed nets, 0 unrouted nets, 0 partially routed nets and 0 node overlaps. It got there, but it got there without the router's help on timing, which means the margin is not the result of effort that could be repeated if the design grew.

The binding number for future work is not the 66.24% LUT figure — it is **77.38% slice occupancy**. LUTs pack into slices unevenly, and the slice count is what the placer and router actually contend for.

## Power

| | Stage 13 | Stage 17 |
|---|---|---|
| Total on-chip | 2.541 W | **2.586 W** |
| Dynamic | 2.371 W | 2.413 W |
| Device static | 0.170 W | 0.173 W |
| Junction temperature | 54.3 °C | 54.8 °C |
| Max ambient | — | 55.2 °C |

By hierarchy:

| Instance | Stage 13 | Stage 17 |
|---|---|---|
| `processing_system7_0` | 1.524 W | 1.524 W |
| `ldpc_axi_wrap_0` | 0.824 W | 0.822 W |
| `pa_axi_wrap_0` | — | **0.042 W** |
| `axi_dma_0` | 0.012 W | 0.012 W |
| `axi_smc` | 0.008 W | 0.009 W |
| `axi_mem_intercon` | 0.003 W | 0.004 W |

The PA accounts for 42 mW of the 42 mW dynamic increase; the decoder is unchanged to within 2 mW. Programmable-logic dynamic power alone (excluding the PS7's fixed 1.524 W estimate) is **0.889 W**, up from 0.847 W.

Two caveats on these numbers, both unchanged from stage 13:

1. **Confidence is Medium.** `Internal nodes activity: User specified less than 25% of internal nodes` — this is vectorless estimation at default toggle rates, not measured switching. REQ-VER-04 wants a SAIF-driven figure and the only SAIF in the repo is `ldpc_decoder_deep` from stage 8, now three generations stale.
2. **The PS7's 1.524 W is a vendor estimate** for the ARM cores and DDR controller at the configured frequencies. It is not something this project's RTL influences, and it dominates the total. Quoting 2.586 W as "the accelerator's power" would be wrong by a factor of three.

## DRC

Nine checks at routed, **all Warning, zero Error, zero Critical Warning**:

| Rule | Severity | Description | Checks |
|---|---|---|---|
| `PDCN-1569` | Warning | LUT equation term check | 3 |
| `REQP-1839` | Warning | RAMB36 async control check | 4 |
| `REQP-1840` | Warning | RAMB18 async control check | 1 |
| `RTSTAT-10` | Warning | No routable loads | 1 |

Methodology DRC adds three more, all `LUTAR-1` (LUT drives async reset).

Every one of the twelve sits inside Xilinx IP — the AXI4-to-AXI3 protocol converters in `axi_mem_intercon` and the datamover FIFOs in `axi_dma_0`. A grep for `pa_axi_wrap` or `ldpc_axi_wrap` across both DRC reports returns **zero hits**. Stage 16's lone `ZPS7-1` is gone, as expected, now that a real PS7 is instantiated.

## What this does and does not establish

Established:

- Both engines fit on one `xc7z020` together with the DMA and the processing system, with timing closed and a bitstream written.
- Privacy amplification costs the system 6,999 LUTs, 1,023 registers, 11.5 BRAM tiles and 42 mW, and zero timing margin.
- The design is clock-distribution-limited, not logic-limited, at 125 MHz.
- Resource prediction from out-of-context builds plus a system baseline is accurate to 0.40% on this flow.

Not established, and not claimed:

- **Nothing has been run on hardware.** A bitstream that passes DRC and timing is not a working system. No PS driver exists, so neither engine has been exercised through its register map on a real device.
- **No system-level simulation.** The two engines have been verified separately (stage 14 for the decoder, stages 15–16 for the PA). The block design's wiring was checked by inspection of the `.bd` and by Vivado's `validate_design`, not by simulating the assembled system. That is M6's work.
- **REQ-VER-03 post-implementation timing simulation has never been run** at any stage, and this build does not change that.
- The throughput figures still come from RTL simulation. Stage 15's 31.07 Mbit/s at N = 2¹⁷ carries over unchanged because the engine and the clock are unchanged, but it has not been measured end-to-end through the DMA.

## One measurement still not taken

The split between "what the PA costs in-system" and "what the interconnect grew by" is **inferred** from the stage-16 out-of-context build rather than measured here. The inference is tight — block RAM matches exactly (+11 RAMB36, +1 RAMB18) and the register delta is consistent — but it is an inference.

A hierarchical utilisation report was attempted on 15 Dec 2026 and **reported on the wrong design**. The Vivado session still held the stage-16 out-of-context `pa_axi` design in memory, so the report came back headed `Design : pa_axi` and described the 6,858-LUT PA rather than the 35,240-LUT system. It is genuine data and has been kept — see `results/stage16_pa_integration/pa_axi_utilization_hier.rpt`, where it independently confirms stage 16's 74-LUT wrapper figure — but it does not close this gap.

This is the same class of mistake as the stale `sources_1` top that made the first stage-16 build silently rebuild stage 15: **Vivado reports on whatever design is currently in memory, which is not necessarily the one most recently built.** Check the `Design :` line of any report before trusting it.

To take the measurement, the implemented design has to be loaded first — Flow Navigator → IMPLEMENTATION → **Open Implemented Design** — and then, with an absolute output path so the file does not land in Vivado's own working directory:

```tcl
report_utilization -hierarchical -file D:/QKD-Key-Distillation/results/stage17_system_build/system_utilization_hier.rpt
```

Stage 13 has the equivalent report (`results/stage13_block_design/system_utilization_hier.rpt`), so the two would subtract directly.

## Files

| File | What it is |
|---|---|
| `system_utilization_placed.rpt` | Resource use, fully placed |
| `system_timing_summary_routed.rpt` | Full timing summary, routed |
| `system_power_routed.rpt` | Power, routed, including the by-hierarchy table |
| `system_route_status.rpt` | Net routing status |
| `system_drc_routed.rpt` | Design rule checks, routed |
| `system_methodology_drc_routed.rpt` | Methodology checks, routed |
| `system_clock_utilization_routed.rpt` | Clock resources and per-region load placement |
| `system_router_congestion.log` | Congestion estimate, router utilisation and phase wall times, excerpted from `impl_1/runme.log` |

Compare against `results/stage13_block_design/` for the same system without privacy amplification, and `results/stage16_pa_integration/` for the PA built out-of-context.
