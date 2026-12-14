`timescale 1ns/1ps
`default_nettype none

// Stage 16 testbench: privacy amplification as an AXI peripheral.
//
// This drives pa_axi_wrap, the Verilog shell, NOT pa_axi directly. The shell
// is sixty port connections written by hand and a single crossed pair would be
// a silent failure in the block design, where nothing type-checks it. Driving
// the shell checks the shell.
//
// Five tests, and the two in the middle are the ones that protect work already
// finished:
//
//   1  AXI4-Lite    ID magic reads back, NCHUNKS round-trips
//   2  bypass fwd   words pushed in appear on the decoder port unchanged
//   3  bypass rev   words from the decoder port appear on the DMA port
//   4  PA mode      a full block, bit-exact against the L2 model
//   5  bypass again forwarding still works after PA has run
//
// Tests 2, 3 and 5 are the stage-13 system's guarantee. Inserting this module
// in series with the decoder is only safe if bypass is transparent, and only
// useful if it is still transparent once PA has been used.
module tb_pa_axi;

  localparam int unsigned W      = 64;
  localparam int unsigned B      = 256;
  localparam string       DIR    = "D:/QKD-Key-Distillation/tv/pa/n1024_l512/";
  localparam int unsigned N_BITS = 1024;
  localparam int unsigned L_BITS = 512;

  localparam int unsigned N_WORDS    = N_BITS / W;
  localparam int unsigned L_WORDS    = L_BITS / W;
  localparam int unsigned N_CHUNKS   = L_BITS / B;
  localparam int unsigned SEED_BITS  = N_BITS + L_BITS - 1;
  localparam int unsigned SEED_WORDS = (SEED_BITS + W - 1) / W;

  localparam logic [11:0] A_ID      = 12'h000, A_CTRL   = 12'h004,
                          A_STATUS  = 12'h008, A_NCHUNKS= 12'h00C,
                          A_CYCLES  = 12'h010;

  logic aclk = 1'b0, aresetn = 1'b0;
  always #4 aclk = ~aclk;                 // 125 MHz

  // AXI4-Lite
  logic [11:0] awaddr = '0, araddr = '0;
  logic        awvalid = 1'b0, wvalid = 1'b0, bready = 1'b0;
  logic        arvalid = 1'b0, rready = 1'b0;
  logic [31:0] wdata = '0;
  logic [3:0]  wstrb = 4'hF;
  wire         awready, wready, bvalid, arready, rvalid;
  wire [1:0]   bresp, rresp;
  wire [31:0]  rdata;

  // streams
  logic [63:0] s_tdata = '0;
  logic        s_tvalid = 1'b0, s_tlast = 1'b0;
  wire         s_tready;
  wire [63:0]  m_tdata;
  wire         m_tvalid, m_tlast;
  logic        m_tready = 1'b0;

  wire [63:0]  dec_m_tdata;              // DUT -> fake decoder
  wire         dec_m_tvalid, dec_m_tlast;
  logic        dec_m_tready = 1'b1;

  logic [63:0] dec_s_tdata = '0;         // fake decoder -> DUT
  logic        dec_s_tvalid = 1'b0, dec_s_tlast = 1'b0;
  wire         dec_s_tready;

  wire         irq;

  pa_axi_wrap #(.AXI_ADDR_W(12)) dut (
      .aclk(aclk), .aresetn(aresetn),
      .s_axi_awaddr(awaddr), .s_axi_awvalid(awvalid), .s_axi_awready(awready),
      .s_axi_wdata(wdata),   .s_axi_wstrb(wstrb),
      .s_axi_wvalid(wvalid), .s_axi_wready(wready),
      .s_axi_bresp(bresp),   .s_axi_bvalid(bvalid), .s_axi_bready(bready),
      .s_axi_araddr(araddr), .s_axi_arvalid(arvalid), .s_axi_arready(arready),
      .s_axi_rdata(rdata),   .s_axi_rresp(rresp),
      .s_axi_rvalid(rvalid), .s_axi_rready(rready),
      .s_axis_tdata(s_tdata), .s_axis_tvalid(s_tvalid),
      .s_axis_tready(s_tready), .s_axis_tlast(s_tlast),
      .m_axis_tdata(m_tdata), .m_axis_tvalid(m_tvalid),
      .m_axis_tready(m_tready), .m_axis_tlast(m_tlast),
      .m_axis_dec_tdata(dec_m_tdata), .m_axis_dec_tvalid(dec_m_tvalid),
      .m_axis_dec_tready(dec_m_tready), .m_axis_dec_tlast(dec_m_tlast),
      .s_axis_dec_tdata(dec_s_tdata), .s_axis_dec_tvalid(dec_s_tvalid),
      .s_axis_dec_tready(dec_s_tready), .s_axis_dec_tlast(dec_s_tlast),
      .irq(irq)
  );

  logic [W-1:0] seed_words [SEED_WORDS];
  logic [W-1:0] blk_words  [N_WORDS];
  logic [W-1:0] exp_words  [L_WORDS];
  logic [W-1:0] got_words  [L_WORDS];
  logic [W-1:0] dec_got    [64];
  logic         dec_got_last [64];

  int unsigned got_n = 0, dec_n = 0, errors = 0, last_at = 0;
  int unsigned i, bad;
  logic [31:0] rv;

  // xorshift32: unsigned, so the modulo cannot come out negative, and
  // identical in Verilator and xsim from the same seed.
  int unsigned rnd_state = 32'h2468_ACE0;
  function automatic int unsigned rnd();
    rnd_state ^= rnd_state << 13;
    rnd_state ^= rnd_state >> 17;
    rnd_state ^= rnd_state << 5;
    return rnd_state;
  endfunction

  // ------------------------------------------------------------- the sinks
  always @(posedge aclk) begin
    if (!aresetn) begin
      m_tready <= 1'b0;
    end else begin
      m_tready <= (rnd() % 100) < 70;     // 30% back-pressure
      if (m_tvalid && m_tready) begin
        if (got_n < L_WORDS) got_words[got_n] <= m_tdata;
        got_n <= got_n + 1;
        if (m_tlast) last_at <= got_n + 1;
      end
      if (dec_m_tvalid && dec_m_tready) begin
        if (dec_n < 64) begin
          dec_got[dec_n]      <= dec_m_tdata;
          dec_got_last[dec_n] <= dec_m_tlast;
        end
        dec_n <= dec_n + 1;
      end
    end
  end

  // ------------------------------------------------------- AXI4-Lite tasks
  task automatic axi_write(input logic [11:0] a, input logic [31:0] d);
    begin
      @(negedge aclk);
      awaddr = a; wdata = d; wstrb = 4'hF;
      awvalid = 1'b1; wvalid = 1'b1; bready = 1'b1;
      while (!(awready && wready)) @(negedge aclk);
      @(posedge aclk);
      @(negedge aclk);
      awvalid = 1'b0; wvalid = 1'b0;
      while (!bvalid) @(negedge aclk);
      @(posedge aclk);
      @(negedge aclk);
      bready = 1'b0;
    end
  endtask

  task automatic axi_read(input logic [11:0] a, output logic [31:0] d);
    begin
      @(negedge aclk);
      araddr = a; arvalid = 1'b1; rready = 1'b1;
      while (!arready) @(negedge aclk);
      @(posedge aclk);
      @(negedge aclk);
      arvalid = 1'b0;
      while (!rvalid) @(negedge aclk);
      d = rdata;
      @(posedge aclk);
      @(negedge aclk);
      rready = 1'b0;
    end
  endtask

  // --------------------------------------------------------- stream drivers
  // Same negedge discipline as the stage-15 testbench: ready is sampled in the
  // middle of the cycle whose posedge does the accepting. Polling it after the
  // edge deadlocks on the last word of a packet.
  task automatic send(input logic [W-1:0] d, input logic lastf);
    begin
      repeat (rnd() % 3) @(negedge aclk);
      @(negedge aclk);
      s_tdata = d; s_tlast = lastf; s_tvalid = 1'b1;
      while (!s_tready) @(negedge aclk);
      @(posedge aclk);
      @(negedge aclk);
      s_tvalid = 1'b0; s_tlast = 1'b0;
    end
  endtask

  task automatic send_dec(input logic [W-1:0] d, input logic lastf);
    begin
      @(negedge aclk);
      dec_s_tdata = d; dec_s_tlast = lastf; dec_s_tvalid = 1'b1;
      while (!dec_s_tready) @(negedge aclk);
      @(posedge aclk);
      @(negedge aclk);
      dec_s_tvalid = 1'b0; dec_s_tlast = 1'b0;
    end
  endtask

  task automatic check(input string what, input logic cond);
    begin
      if (!cond) begin $display("  MISMATCH: %s", what); errors++; end
    end
  endtask

  initial begin
    $display("vectors: %s", DIR);

    // The project's file guards are $display + $finish, never $fatal: xsim
    // silently skips a $fatal whose format string carries a string parameter.
    for (i = 0; i < SEED_WORDS; i++) seed_words[i] = {W{1'bx}};
    $readmemh({DIR, "seed.hex"}, seed_words);
    if (seed_words[0] === {W{1'bx}}) begin
      $display("ERROR: could not read %sseed.hex", DIR); $finish;
    end
    for (i = 0; i < N_WORDS; i++) blk_words[i] = {W{1'bx}};
    $readmemh({DIR, "blk.hex"}, blk_words);
    if (blk_words[0] === {W{1'bx}}) begin
      $display("ERROR: could not read %sblk.hex", DIR); $finish;
    end
    for (i = 0; i < L_WORDS; i++) exp_words[i] = {W{1'bx}};
    $readmemh({DIR, "out.hex"}, exp_words);
    if (exp_words[0] === {W{1'bx}}) begin
      $display("ERROR: could not read %sout.hex", DIR); $finish;
    end

    repeat (5) @(negedge aclk);
    aresetn = 1'b1;
    repeat (3) @(posedge aclk);

    // ------------------------------------------------- 1  AXI4-Lite
    axi_read(A_ID, rv);
    $display("test 1  ID = %08x (expected 51504131)", rv);
    check("ID magic", rv == 32'h51504131);

    axi_write(A_NCHUNKS, 32'd7);
    axi_read(A_NCHUNKS, rv);
    check("NCHUNKS round-trip", rv == 32'd7);

    axi_read(A_CTRL, rv);
    check("pa_mode low after reset", rv[3] == 1'b0);
    $display("test 1  AXI4-Lite ok");

    // ------------------------------------------------- 2  bypass forward
    dec_n = 0;
    for (i = 0; i < 8; i++) send(64'hA000_0000_0000_0000 + 64'(i), i == 7);
    repeat (6) @(posedge aclk);
    check("bypass forwarded 8 words", dec_n == 8);
    bad = 0;
    for (i = 0; i < 8; i++) begin
      if (dec_got[i] !== 64'hA000_0000_0000_0000 + 64'(i)) bad++;
      if (dec_got_last[i] !== (i == 7))               bad++;
    end
    check("bypass forward data and TLAST", bad == 0);
    $display("test 2  bypass forward ok (%0d words, TLAST on the last)", dec_n);

    // ------------------------------------------------- 3  bypass reverse
    got_n = 0;
    for (i = 0; i < 8; i++) send_dec(64'hB000_0000_0000_0000 + 64'(i), i == 7);
    repeat (6) @(posedge aclk);
    check("bypass reverse carried 8 words", got_n == 8);
    bad = 0;
    for (i = 0; i < 8; i++)
      if (got_words[i] !== 64'hB000_0000_0000_0000 + 64'(i)) bad++;
    check("bypass reverse data", bad == 0);
    $display("test 3  bypass reverse ok (%0d words)", got_n);

    // ------------------------------------------------- 4  PA mode
    got_n = 0; last_at = 0;
    axi_write(A_NCHUNKS, 32'(N_CHUNKS));
    axi_write(A_CTRL, 32'h0000_0009);        // pa_mode | start
    @(posedge aclk);

    for (i = 0; i < SEED_WORDS; i++) send(seed_words[i], i == SEED_WORDS - 1);
    for (i = 0; i < N_WORDS;    i++) send(blk_words[i],  i == N_WORDS    - 1);

    // poll STATUS.done rather than peeking at an internal signal - this is the
    // sequence software will actually use
    rv = '0;
    while (!rv[1]) axi_read(A_STATUS, rv);

    check("output word count", got_n == L_WORDS);
    check("out_last position", last_at == L_WORDS);
    bad = 0;
    for (i = 0; i < L_WORDS; i++)
      if (got_words[i] !== exp_words[i]) begin
        if (bad < 4)
          $display("  MISMATCH word %0d: got %016x expected %016x",
                   i, got_words[i], exp_words[i]);
        bad++;
      end
    check("PA output bit-exact", bad == 0);

    axi_read(A_CYCLES, rv);
    $display("test 4  PA mode ok (%0d words out, CYCLES = %0d)", got_n, rv);
    check("CYCLES plausible", rv > 32'd40 && rv < 32'd400);

    // ------------------------------------------------- 5  bypass again
    axi_write(A_CTRL, 32'h0000_0000);        // hand the streams back
    @(posedge aclk);
    dec_n = 0;
    for (i = 0; i < 8; i++) send(64'hC000_0000_0000_0000 + 64'(i), i == 7);
    repeat (6) @(posedge aclk);
    check("bypass works again after PA", dec_n == 8);
    bad = 0;
    for (i = 0; i < 8; i++)
      if (dec_got[i] !== 64'hC000_0000_0000_0000 + 64'(i)) bad++;
    check("bypass data after PA", bad == 0);
    $display("test 5  bypass after PA ok (%0d words)", dec_n);

    // ------------------------------------------------- 6  start in bypass
    // A driver bug: start written while the decoder still owns the streams.
    // The engine must ignore it. If it did not, it would leave S_IDLE, eat the
    // decoder's traffic as a seed packet, and - because its FSM accepts start
    // only in S_IDLE - drop the next correct start and wedge the peripheral.
    axi_write(A_CTRL, 32'h0000_0001);        // start, pa_mode still 0
    @(posedge aclk);
    axi_read(A_STATUS, rv);
    check("start in bypass ignored (not busy)", rv[0] == 1'b0);

    dec_n = 0;
    for (i = 0; i < 8; i++) send(64'hD000_0000_0000_0000 + 64'(i), i == 7);
    repeat (6) @(posedge aclk);
    check("bypass still forwards after a stray start", dec_n == 8);

    // and a correct run still works, with no soft reset in between
    got_n = 0; last_at = 0;
    axi_write(A_CTRL, 32'h0000_0009);        // pa_mode | start
    @(posedge aclk);
    for (i = 0; i < SEED_WORDS; i++) send(seed_words[i], i == SEED_WORDS - 1);
    for (i = 0; i < N_WORDS;    i++) send(blk_words[i],  i == N_WORDS    - 1);
    rv = '0;
    while (!rv[1]) axi_read(A_STATUS, rv);
    bad = 0;
    for (i = 0; i < L_WORDS; i++)
      if (got_words[i] !== exp_words[i]) bad++;
    check("PA still correct after a stray start", bad == 0 && got_n == L_WORDS);
    $display("test 6  stray start rejected, PA still correct");

    if (errors == 0) $display("STAGE 16 PASSED");
    else             $display("STAGE 16 FAILED (%0d problems)", errors);
    $finish;
  end

  initial begin
    #(64'd200_000_000);
    $display("ERROR: timeout");
    $finish;
  end

endmodule

`default_nettype wire
