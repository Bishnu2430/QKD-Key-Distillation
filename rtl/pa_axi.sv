`default_nettype none

// Stage 16: privacy amplification as an AXI peripheral.
//
// toeplitz_pa speaks one 64-bit stream in (seed packet, then block packet) and
// one 64-bit stream out. That is already the shape a DMA engine moves, so this
// wrapper is mostly a register file - except for one decision that is worth
// more than the rest of the file put together.
//
// ---------------------------------------------------------------------------
// Why this sits IN SERIES with the decoder instead of beside it
//
// The obvious block design gives PA its own AXI DMA. An AXI DMA in simple mode
// costs 1,200-1,800 LUTs, and after stage 15 the system is at 35,025 of the
// 37,240 that REQ-IMP-03's 70% ceiling allows - about 2,200 spare. A second
// DMA would eat most of that and quite possibly all of it.
//
// It is also unnecessary. The protocol is strictly sequential: decode every
// frame of a block, verify each one, then amplify what survived. The decoder
// and PA are never busy at the same time, so they can share one DMA.
//
// Sharing it needs a stream router, and the cheapest place to put a router is
// inside one of the two peripherals rather than in a third module with its own
// control register. So this module sits between the DMA and the decoder:
//
//    DMA MM2S ──> s_axis ──┬── (pa_mode=0) ──> m_axis_dec ──> ldpc_axi.s_axis
//                          └── (pa_mode=1) ──> toeplitz_pa
//
//    DMA S2MM <── m_axis ──┬── (pa_mode=0) ──< s_axis_dec <── ldpc_axi.m_axis
//                          └── (pa_mode=1) ──< toeplitz_pa
//
// In bypass - which is the reset state - every decoder stream signal is wired
// straight through, so a system built with this module in place behaves
// exactly as the stage-13 system did until software sets pa_mode.
//
// The cost is two 64-bit 2:1 muxes and their handshakes, about 200 LUTs, and
// one extra LUT level on the decoder's stream path. That path is nowhere near
// the decoder's critical path, which lives inside the layer datapath.
//
// ---------------------------------------------------------------------------
// Nothing existing changes
//
// ldpc_axi.sv, ldpc_axi_wrap.v and toeplitz_pa.sv are untouched by this stage.
// The decoder closes at +0.074 ns out of context and the PA engine at
// +0.156 ns; neither is re-synthesised with different source, only re-placed in
// a fuller device.
//
// ---------------------------------------------------------------------------
// Per block, software:
//
//   1. writes NCHUNKS = L/B                       (B = 256, so L/256)
//   2. writes CTRL = pa_mode | start
//   3. DMAs the seed packet   ceil((N + L - 1)/64) words, TLAST on the last
//   4. DMAs the block packet  N/64 words, TLAST on the last
//   5. waits for STATUS.done (or the interrupt)
//   6. DMAs L/64 words out
//   7. writes CTRL = 0 to hand the streams back to the decoder
module pa_axi #(
    parameter int unsigned AXI_ADDR_W = 12,
    parameter int unsigned W          = 64,
    parameter int unsigned B          = 256,
    parameter int unsigned BLK_DEPTH  = 2048,
    parameter int unsigned SEED_DEPTH = 3072
) (
    input  wire                     aclk,
    input  wire                     aresetn,

    // ---- AXI4-Lite slave: control and status
    input  wire [AXI_ADDR_W-1:0]    s_axi_awaddr,
    input  wire                     s_axi_awvalid,
    output logic                    s_axi_awready,
    input  wire [31:0]              s_axi_wdata,
    input  wire [3:0]               s_axi_wstrb,
    input  wire                     s_axi_wvalid,
    output logic                    s_axi_wready,
    output logic [1:0]              s_axi_bresp,
    output logic                    s_axi_bvalid,
    input  wire                     s_axi_bready,
    input  wire [AXI_ADDR_W-1:0]    s_axi_araddr,
    input  wire                     s_axi_arvalid,
    output logic                    s_axi_arready,
    output logic [31:0]             s_axi_rdata,
    output logic [1:0]              s_axi_rresp,
    output logic                    s_axi_rvalid,
    input  wire                     s_axi_rready,

    // ---- AXI4-Stream slave: from the DMA
    input  wire [63:0]              s_axis_tdata,
    input  wire                     s_axis_tvalid,
    output logic                    s_axis_tready,
    input  wire                     s_axis_tlast,

    // ---- AXI4-Stream master: to the DMA
    output logic [63:0]             m_axis_tdata,
    output logic                    m_axis_tvalid,
    input  wire                     m_axis_tready,
    output logic                    m_axis_tlast,

    // ---- AXI4-Stream master: forwarded to the decoder's slave port
    output logic [63:0]             m_axis_dec_tdata,
    output logic                    m_axis_dec_tvalid,
    input  wire                     m_axis_dec_tready,
    output logic                    m_axis_dec_tlast,

    // ---- AXI4-Stream slave: forwarded from the decoder's master port
    input  wire [63:0]              s_axis_dec_tdata,
    input  wire                     s_axis_dec_tvalid,
    output logic                    s_axis_dec_tready,
    input  wire                     s_axis_dec_tlast,

    output logic                    irq
);

  localparam logic [31:0] ID_MAGIC = 32'h51504131;   // "QPA1"

  // register offsets, docs/08-interfaces-regmap.md section 2a
  localparam logic [AXI_ADDR_W-1:0]
      A_ID      = 'h000, A_CTRL   = 'h004, A_STATUS = 'h008,
      A_NCHUNKS = 'h00C, A_CYCLES = 'h010;

  logic        reg_irq_en, reg_pa_mode;
  logic [15:0] reg_nchunks;
  logic [31:0] reg_cycles, cycle_cnt;
  logic        start_pulse, soft_reset;

  logic [63:0] pa_out_data;
  logic        pa_out_valid, pa_out_last, pa_in_ready;
  logic        pa_busy, pa_done, pa_done_q;
  logic        reg_done;

  // A start written while the decoder owns the streams is ignored outright -
  // not queued, and not even enough to clear a stale done. Without this the
  // engine would leave S_IDLE and begin treating the decoder's traffic as a
  // seed packet, and because its FSM accepts start only in S_IDLE, the next
  // *correct* start would be dropped and the peripheral wedged until a soft
  // reset. reg_pa_mode is written in the same AXI transaction as start_pulse
  // and settles a cycle earlier, so the intended single write of
  // pa_mode | start still starts.
  logic pa_start;
  assign pa_start = start_pulse & reg_pa_mode;

  // ------------------------------------------------------------ the engine
  toeplitz_pa #(
      .W          (W),
      .B          (B),
      .BLK_DEPTH  (BLK_DEPTH),
      .SEED_DEPTH (SEED_DEPTH)
  ) u_pa (
      .clk       (aclk),
      .rst_n     (aresetn & ~soft_reset),
      .start     (pa_start),
      .n_chunks  (reg_nchunks),
      // Belt and braces, not the safety argument. pa_start above is what keeps
      // the engine in S_IDLE while the decoder owns the stream, and in S_IDLE
      // in_ready is low and in_valid is ignored - so mutating this gate to a
      // plain s_axis_tvalid passes every test. It is kept because it states the
      // intent at the port and costs one LUT.
      .in_data   (s_axis_tdata),
      .in_valid  (s_axis_tvalid & reg_pa_mode),
      .in_last   (s_axis_tlast),
      .in_ready  (pa_in_ready),
      .out_data  (pa_out_data),
      .out_valid (pa_out_valid),
      .out_last  (pa_out_last),
      .out_ready (m_axis_tready & reg_pa_mode),
      .busy      (pa_busy),
      .done      (pa_done)
  );

  // ----------------------------------------------------------- the router
  // Two 64-bit 2:1 muxes. Bypass is the reset state, so a system with this
  // module inserted behaves as the stage-13 system until pa_mode is set.
  always_comb begin
    if (reg_pa_mode) begin
      s_axis_tready     = pa_in_ready;
      m_axis_tdata      = pa_out_data;
      m_axis_tvalid     = pa_out_valid;
      m_axis_tlast      = pa_out_last;
      // the decoder is parked: nothing offered to it, nothing taken from it
      m_axis_dec_tdata  = '0;
      m_axis_dec_tvalid = 1'b0;
      m_axis_dec_tlast  = 1'b0;
      s_axis_dec_tready = 1'b0;
    end else begin
      s_axis_tready     = m_axis_dec_tready;
      m_axis_tdata      = s_axis_dec_tdata;
      m_axis_tvalid     = s_axis_dec_tvalid;
      m_axis_tlast      = s_axis_dec_tlast;
      m_axis_dec_tdata  = s_axis_tdata;
      m_axis_dec_tvalid = s_axis_tvalid;
      m_axis_dec_tlast  = s_axis_tlast;
      s_axis_dec_tready = m_axis_tready;
    end
  end

  assign irq = reg_irq_en && reg_done;

  // ------------------------------------------------------- status and count
  // STATUS.done must mean "an operation has completed since the last start",
  // not "the engine's done output is high". The engine holds done asserted
  // from one operation until the next start clears it, so a level-sensitive
  // latch here reports done the instant software starts the *next* block -
  // software polls, sees done, and reads the previous block's output. The
  // stage-16 testbench caught exactly that: the comparison passed on stale
  // data from the run before while the new run had emitted nothing. Latching
  // the rising edge, with start taking priority, is what makes the poll mean
  // what software thinks it means.
  always_ff @(posedge aclk) begin
    if (!aresetn || soft_reset) begin
      reg_done   <= 1'b0;
      reg_cycles <= '0;
      cycle_cnt  <= '0;
      pa_done_q  <= 1'b0;
    end else begin
      pa_done_q <= pa_done;

      if (pa_start)     cycle_cnt <= '0;
      else if (pa_busy) cycle_cnt <= cycle_cnt + 1'b1;

      if (pa_start) begin
        reg_done <= 1'b0;
      end else if (pa_done && !pa_done_q) begin
        reg_done   <= 1'b1;
        reg_cycles <= cycle_cnt;
      end
    end
  end

  // ------------------------------------------------------------- AXI4-Lite
  // Same idiom as ldpc_axi: address and data accepted together, one
  // transaction at a time, no outstanding reads.
  logic aw_hs, ar_hs;
  assign aw_hs = s_axi_awvalid && s_axi_awready && s_axi_wvalid && s_axi_wready;
  assign ar_hs = s_axi_arvalid && s_axi_arready;

  always_ff @(posedge aclk) begin
    if (!aresetn) begin
      s_axi_awready <= 1'b0;
      s_axi_wready  <= 1'b0;
      s_axi_bvalid  <= 1'b0;
      s_axi_bresp   <= 2'b00;
      s_axi_arready <= 1'b0;
      s_axi_rvalid  <= 1'b0;
      s_axi_rresp   <= 2'b00;
      s_axi_rdata   <= '0;
      reg_irq_en    <= 1'b0;
      reg_pa_mode   <= 1'b0;      // bypass: the decoder owns the streams
      reg_nchunks   <= 16'd256;   // L = 65,536, the REQ-PERF-08 operating point
      start_pulse   <= 1'b0;
      soft_reset    <= 1'b0;
    end else begin
      start_pulse <= 1'b0;
      soft_reset  <= 1'b0;

      if (s_axi_awvalid && s_axi_wvalid && !s_axi_bvalid &&
          !s_axi_awready && !s_axi_wready) begin
        s_axi_awready <= 1'b1;
        s_axi_wready  <= 1'b1;
      end else begin
        s_axi_awready <= 1'b0;
        s_axi_wready  <= 1'b0;
      end

      if (aw_hs) begin
        s_axi_bvalid <= 1'b1;
        s_axi_bresp  <= 2'b00;
        case (s_axi_awaddr)
          A_CTRL: begin
            start_pulse <= s_axi_wdata[0];
            soft_reset  <= s_axi_wdata[1];
            reg_irq_en  <= s_axi_wdata[2];
            reg_pa_mode <= s_axi_wdata[3];
          end
          A_NCHUNKS: reg_nchunks <= s_axi_wdata[15:0];
          default: ;
        endcase
      end else if (s_axi_bvalid && s_axi_bready) begin
        s_axi_bvalid <= 1'b0;
      end

      if (s_axi_arvalid && !s_axi_rvalid && !s_axi_arready) s_axi_arready <= 1'b1;
      else                                                  s_axi_arready <= 1'b0;

      if (ar_hs) begin
        s_axi_rvalid <= 1'b1;
        s_axi_rresp  <= 2'b00;
        case (s_axi_araddr)
          A_ID:      s_axi_rdata <= ID_MAGIC;
          A_CTRL:    s_axi_rdata <= {28'd0, reg_pa_mode, reg_irq_en, 2'b00};
          A_STATUS:  s_axi_rdata <= {30'd0, reg_done, pa_busy};
          A_NCHUNKS: s_axi_rdata <= {16'd0, reg_nchunks};
          A_CYCLES:  s_axi_rdata <= reg_cycles;
          default:   s_axi_rdata <= 32'hDEADBEEF;
        endcase
      end else if (s_axi_rvalid && s_axi_rready) begin
        s_axi_rvalid <= 1'b0;
      end
    end
  end

endmodule

`default_nettype wire
