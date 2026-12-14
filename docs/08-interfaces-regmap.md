# 08 — Interfaces and Register Map

| Version | 0.1, 14 Dec 2026 (base addresses and interrupts measured; register fields still outline) |
|---|---|
| Owner milestone | M4 (decoder), M6 (verification, PA) |

> **Partly frozen.** The base addresses in §2 and §3 and the interrupt map in §4 are read out of the stage-16 block design and are facts. The register *fields* below are still the proposed layout and freeze at M4 — except PA's, which are implemented as listed in §3.

## 1. AXI4-Stream

| Stream | Direction | TDATA | Content per frame (packing per [05 §2](05-algorithm-spec.md#2-conventions)) |
|---|---|---|---|
| `s_axis_frame` | PS → PL | 64 bit | Header word, then $y$ ($n/64$ words), then $s$ ($m/64$ words); TLAST on the last word |
| `m_axis_key` | PL → PS | 64 bit | Header/status word, then $\hat{x}_{key}$; TLAST on the last word |
There is **one** AXI DMA and **one** stream pair for the whole system. Stage 16 puts `pa_axi` in series between the DMA and the decoder rather than giving PA its own DMA, so the same `M_AXIS_MM2S` / `S_AXIS_S2MM` carry both decoder and PA traffic; `CTRL.pa_mode` on the PA peripheral selects which block the stream reaches. See [results/stage16_pa_integration](../results/stage16_pa_integration/README.md) for why. The consequence for software is that **decode and hash cannot overlap** — set `pa_mode`, run one phase, clear it, run the other.

| PA stream phase | Direction | TDATA | Content |
|---|---|---|---|
| seed packet | PS → PL | 64 bit | $N + \ell - 1$ bits of Toeplitz seed, TLAST on the last word |
| block packet | PS → PL | 64 bit | the $N$-bit corrected block; **$N$ is measured from TLAST**, not a register |
| output | PL → PS | 64 bit | $\ell$ bits of key, $\ell = 256 \times$ `NCHUNKS` |

Header word fields (proposed): `frame_seq[31:0]`, `mask_id[7:0]`, `A[7:0]`, `flags[15:0]`.

## 2. Decoder register map — `ldpc_axi_wrap_0` (fields proposed)

**Base address: `0x4000_0000`**, 4 KB range. Assigned to `ldpc_axi_wrap_0/s_axi` in the stage-13 block design and **unchanged by stage 16** — verified against the saved `qkd_system.bd` on 14 Dec 2026. Every offset below is relative to it, so `STATUS` is at `0x4000_0008`.

Base addresses are the numbers software cannot derive from anything else in this repository: they come out of the block design and move if the Address Editor reassigns. The full map as built:

| Slave | Offset | Range |
|---|---|---|
| `ldpc_axi_wrap_0/s_axi` | `0x4000_0000` | 4 KB |
| `pa_axi_wrap_0/s_axi` | `0x4000_1000` | 4 KB |
| `axi_dma_0/S_AXI_LITE` | `0x4040_0000` | 64 KB |
| `axi_dma_0` → `S_AXI_HP0` (both directions) | `0x0000_0000` | 512 MB |

| Offset | Name | Access | Fields |
|---|---|---|---|
| 0x00 | `ID` | RO | Magic `0x514B4431` ("QKD1"), version |
| 0x04 | `CTRL` | RW | `start`, `soft_reset`, `irq_en` |
| 0x08 | `STATUS` | RO | `busy`, `done`, `err` |
| 0x0C | `IMAX` | RW | `i_max[5:0]` |
| 0x10 | `MASK_ID` | RW | Default mask if not in header |
| 0x14 | `CH_LLR_A` | RW | $A$ (default if not in header) |
| 0x18 | `LAST_ITERS` | RO | Iterations of the last frame |
| 0x1C | `FRAMES_OK` | RO | Counter |
| 0x20 | `FRAMES_FAIL` | RO | Counter |
| 0x24 | `CYCLES` | RO | Cycle counter (for on-chip throughput checks) |

> An earlier version of this table reserved `0x40+` inside this map for "PA / verification registers". That is superseded: PA is a separate AXI peripheral with its own base address, listed in §3.

## 3. Privacy amplification register map — `pa_axi_wrap_0` (implemented)

**Base address: `0x4000_1000`**, 4 KB range, assigned in the stage-16 block design on 14 Dec 2026. Unlike §2 these fields are built and verified, not proposed — see [rtl/pa_axi.sv](../rtl/pa_axi.sv).

| Offset | Name | Access | Fields |
|---|---|---|---|
| 0x00 | `ID` | RO | `0x51504131` ("QPA1") |
| 0x04 | `CTRL` | RW | `start[0]` (self-clearing), `soft_reset[1]`, `irq_en[2]`, `pa_mode[3]` |
| 0x08 | `STATUS` | RO | `busy[0]`, `done[1]` |
| 0x0C | `NCHUNKS` | RW | $\ell / 256$ — number of 256-bit output chunks |
| 0x10 | `CYCLES` | RO | Hashing cycles of the last completed run |

Three things software must get right:

- **`pa_mode` gates `start`.** A `start` written while `pa_mode = 0` is ignored by design; the engine would otherwise consume decoder traffic as a seed packet and then drop the next legitimate start.
- **`done` means "completed since the last `start`"**, not "the engine is idle". It is cleared by `start` and set on completion, so polling it after starting the next block is safe.
- **$\ell$ is a multiple of 256.** Round the finite-key length *down* to a chunk boundary. This is safe: the first $\ell'$ rows of a Toeplitz matrix are themselves a Toeplitz matrix, so a shortened output is still a valid 2-universal hash.

## 4. Interrupts

`IRQ_F2P[3:0]` via `xlconcat_0`, as built in stage 16:

| Bit | Source |
|---|---|
| 0 | `axi_dma_0/mm2s_introut` |
| 1 | `axi_dma_0/s2mm_introut` |
| 2 | `ldpc_axi_wrap_0/irq` |
| 3 | `pa_axi_wrap_0/irq` |

PA was added at the top, so bits 0–2 keep the meanings stage 13 gave them.

## 5. Error and status codes
To define: decode failure, stream framing error (TLAST in the wrong place), unsupported mask_id.
