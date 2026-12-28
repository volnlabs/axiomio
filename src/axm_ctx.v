// AxiomIO execution context: two program banks, one engine, one receipt unit.
// A new image is loaded into the idle bank and becomes active only between
// transactions, only if its CRC matches and its pins are free.
`default_nettype none
module axm_ctx #(parameter N = 4, LN = 2, AW = 6) (
    input  wire         clk, rst,
    input  wire [11:0]  in,
    input  wire [7:0]   other_own,
    // host commands, already checked against the current epoch
    input  wire         ldb_v, ldw_v, com_v, txw_v, sub_v, ack_v, rev_v, estop, txclr,
    input  wire [6:0]   c_idx,
    input  wire [31:0]  c_data,
    output wire         ldw_ok, com_ok, com_busy, sub_ok, sub_full, sub_fresh, ack_ok, rev_ok,
    output wire [7:0]   own, pin, oe,
    output wire         moved, run, has_img,
    output reg  [6:0]   ld_ptr,
    output reg  [6:0]   len,
    output reg  [15:0]  tag,
    output wire [15:0]  last,
    output wire [LN-1:0] wp,
    output wire [3*N-1:0] states,
    input  wire [LN-1:0] rd_i,
    output wire [63:0]  rd_head, rd_data
);
  localparam DEPTH = 1 << AW;
  reg         act, img;
  assign has_img = img;

  // ---- images: 4 configuration words, then up to DEPTH instructions -------
  reg [15:0] mem0 [0:DEPTH-1];
  reg [15:0] mem1 [0:DEPTH-1];
  reg [63:0] cfg0, cfg1;                 // {watchdog, own|0, safe_oe|safe_pin, period}
  reg [15:0] crc;
  function [15:0] crc16(input [15:0] c, input [15:0] d);
    integer k; reg [15:0] t;
    begin t = c; for (k = 15; k >= 0; k = k - 1) t = {t[14:0], 1'b0} ^ ((t[15] ^ d[k]) ? 16'h1021 : 16'h0000); crc16 = t; end
  endfunction
  wire [63:0] cfg    = act ? cfg1 : cfg0;
  wire [63:0] cfg_s  = act ? cfg0 : cfg1;    // staged copy
  wire [7:0]  own_s  = cfg_s[47:40];
  assign own = img ? cfg[47:40] : 8'd0;
  wire [15:0] period = cfg[15:0];
  wire [7:0]  safe_pin = cfg[23:16];
  wire [7:0]  safe_oe  = img ? cfg[31:24] : 8'd0;
  wire [15:0] wlim = cfg[63:48];

  // Ownership as it will be after this clock, so a pin given up in a swap is let go at once.
  wire [7:0] own_n = com_ok ? own_s : own;

  assign ldw_ok   = ldw_v && (c_idx == ld_ptr) && (ld_ptr < DEPTH + 4);
  assign com_busy = run;
  assign com_ok   = com_v && !run && (ld_ptr > 7'd4) && (crc == c_data[15:0]) && ((own_s & other_own) == 8'd0);
  wire [AW-1:0] la = ld_ptr[AW-1:0] - {{(AW-3){1'b0}}, 3'd4};
  always @(posedge clk) begin
    if (ldw_ok && ld_ptr >= 7'd4) begin
      if (act) mem0[la] <= c_data[15:0]; else mem1[la] <= c_data[15:0];
    end
  end
  always @(posedge clk) begin
    if (rst) begin
      act <= 1'b0; img <= 1'b0; ld_ptr <= 7'd0; crc <= 16'hFFFF; len <= 7'd0; tag <= 16'd0;
      cfg0 <= 64'd0; cfg1 <= 64'd0;
    end else if (ldb_v) begin
      ld_ptr <= 7'd0; crc <= 16'hFFFF;
    end else if (ldw_ok) begin
      if (ld_ptr < 7'd4) begin
        if (act) cfg0[16*ld_ptr[1:0] +: 16] <= c_data[15:0]; else cfg1[16*ld_ptr[1:0] +: 16] <= c_data[15:0];
      end
      ld_ptr <= ld_ptr + 7'd1; crc <= crc16(crc, c_data[15:0]);
    end else if (com_ok) begin
      act <= !act; img <= 1'b1; len <= ld_ptr - 7'd4; tag <= crc;
      ld_ptr <= 7'd0; crc <= 16'hFFFF;     // the old bank must be reloaded before reuse
    end
  end

  // ---- transmit payload: written by offset, so a repeated write is harmless
  reg [127:0] txb;
  reg [4:0]   tx_n;
  wire [4:0]  tx_i;
  always @(posedge clk) begin
    if (rst || (txclr && !run)) begin txb <= 128'd0; tx_n <= 5'd0; end
    else begin
      if (txw_v && !run) txb[32*c_idx[1:0] +: 32] <= c_data;
      if (sub_ok) tx_n <= (c_data[20:16] > 5'd16) ? 5'd16 : c_data[20:16];
    end
  end
  wire [7:0] tx_q = txb[8*tx_i[3:0] +: 8];

  // ---- untrusted engine ----------------------------------------------------
  wire [5:0]  pc;
  wire [7:0]  e_pin, e_oe, e_rx;
  wire [3:0]  e_code;
  wire        e_mark, e_done, e_late, e_rx_v, e_trap, e_foul;
  wire [15:0] mem_q = act ? mem1[pc[AW-1:0]] : mem0[pc[AW-1:0]];
  axm_engine u_eng (.clk(clk), .run(run), .pc_o(pc), .mem_q(mem_q), .len(len), .period(period),
    .own(own), .safe_pin(safe_pin), .safe_oe(safe_oe), .in(in), .tx_i(tx_i), .tx_q(tx_q), .tx_n(tx_n),
    .pin(e_pin), .oe(e_oe), .mark(e_mark), .done(e_done), .late(e_late), .rx_v(e_rx_v), .trap(e_trap),
    .foul(e_foul), .code(e_code), .rx(e_rx));

  // ---- trusted watchdog: every transaction ends ----------------------------
  reg [23:0] wd;
  always @(posedge clk) if (!run) wd <= 24'd0; else wd <= wd + 24'd1;
  wire expired = run && (wd[23:8] == wlim) && (&wd[7:0]);

  // ---- revocation causes: 0 host, 1 watchdog, 2 illegal program, 3 foreign pin
  assign rev_ok = rev_v && run && (last == c_data[15:0]);
  wire        revoke = estop || rev_ok || expired || e_trap || e_foul;
  wire [3:0]  cause  = (estop || rev_ok) ? 4'd0 : expired ? 4'd1 : e_foul ? 4'd3 : 4'd2;

  axm_receipt #(.N(N), .LN(LN)) u_rcpt (.clk(clk), .rst(rst),
    .sub_v(sub_v && img && !estop), .sub_seq(c_data[15:0]), .tag(tag), .sub_ok(sub_ok), .sub_full(sub_full), .sub_fresh(sub_fresh),
    .eng_mark(e_mark), .eng_done(e_done), .eng_late(e_late), .eng_rx_v(e_rx_v), .eng_code(e_code), .eng_rx(e_rx),
    .eng_pin(e_pin), .eng_oe(e_oe), .revoke(revoke), .cause(cause), .own(own_n), .safe_pin(safe_pin), .safe_oe(safe_oe),
    .pin(pin), .oe(oe), .moved(moved), .ack_v(ack_v), .ack_i(c_idx[LN-1:0]), .ack_seq(c_data[15:0]), .ack_ok(ack_ok),
    .rd_i(rd_i), .rd_head(rd_head), .rd_data(rd_data), .states(states), .wp(wp), .last(last), .run(run));
`ifdef FORMAL_CHIP
`include "ctx_props.vh"
`endif
  wire _unused = &{1'b0, cfg[39:32], cfg_s[63:48], cfg_s[39:0], c_data[31:21], 1'b0};
endmodule
