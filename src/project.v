/*
 * AxiomIO: a programmable I/O chip that tells the truth about interrupted commands
 * Copyright (c) 2026 VolnLabs
 * SPDX-License-Identifier: Apache-2.0
 */
`default_nettype none
module tt_um_volnlabs_axiomio (
    input  wire [7:0] ui_in,
    output wire [7:0] uo_out,
    input  wire [7:0] uio_in,
    output wire [7:0] uio_out,
    output wire [7:0] uio_oe,
    input  wire       ena,
    input  wire       clk,
    input  wire       rst_n
);
  localparam [3:0] OK=0, BADFRAME=1, FENCED=2, BUSY=3, STALE=4, FULL=5, BADIMG=6, BADARG=7, ORDER=8, NOEPOCH=9;
  localparam [7:0] NOP=0, READ=1, TAKE=2, LDB=3, LDW=4, COM=5, TXW=6, SUB=7, ACK=8, REV=9;

  // Reset asserts at once and releases on a clock edge.
  reg [1:0] rs;
`ifdef FORMAL_CHIP
  always @(posedge clk)
`else
  always @(posedge clk or negedge rst_n)
`endif
    if (!rst_n) rs <= 2'b11; else rs <= {rs[0], 1'b0};
  wire rst = rs[1];
  reg [11:0] s0, s1; reg [1:0] es;
  always @(posedge clk) if (rst) begin s0 <= 12'd0; s1 <= 12'd0; es <= 2'd0; end
    else begin s0 <= {ui_in[7:4], uio_in}; s1 <= s0; es <= {es[0], ui_in[3]}; end

  // ---- host port -----------------------------------------------------------
  wire cmd_v, bad_v; wire [63:0] cmd; reg [63:0] rsp;
  axm_host u_host (.clk(clk), .rst(rst), .sck_a(ui_in[0]), .mosi_a(ui_in[1]), .csn_a(ui_in[2]), .miso(uo_out[0]),
    .cmd_v(cmd_v), .bad_v(bad_v), .cmd(cmd), .rsp(rsp));
  wire [7:0]  op = cmd[63:56], addr = cmd[39:32];
  wire [15:0] cep = cmd[55:40];
  wire [31:0] data = cmd[31:0];

  // ---- who is in charge ----------------------------------------------------
  // Takeover is compare-and-swap: of two backups naming the same epoch, one wins.
  // Epochs stop at 65535 instead of wrapping, so a replaced host stays out.
  reg [15:0] epoch, owner;
  wire cur     = (cep == epoch);
  wire take_ok = cmd_v && op == TAKE && cur && !(&epoch);
  always @(posedge clk) if (rst) begin epoch <= 16'd0; owner <= 16'd0; end
    else if (take_ok) begin epoch <= epoch + 16'd1; owner <= data[15:0]; end

  wire mut = cmd_v && cur;               // every state-changing command is fenced
  wire cx  = addr[7];
  wire [1:0] cs = {cx, !cx};

  wire [1:0] ldw_ok, com_ok, com_busy, sub_ok, sub_full, sub_fresh, ack_ok, rev_ok, moved, run, img;
  wire [7:0] own [0:1], pin [0:1], oe [0:1];
  wire [6:0] lp [0:1], len [0:1];
  wire [15:0] tag [0:1], last [0:1];
  wire [1:0] wp [0:1];
  wire [11:0] sts [0:1];
  wire [63:0] rh [0:1], rd [0:1];
  genvar g;
  generate for (g = 0; g < 2; g = g + 1) begin : g_ctx
    axm_ctx u_ctx (.clk(clk), .rst(rst), .in(s1), .other_own(own[1-g]),
      .ldb_v(mut && op == LDB && cs[g]), .ldw_v(mut && op == LDW && cs[g]), .com_v(mut && op == COM && cs[g]),
      .txw_v(mut && op == TXW && cs[g]), .sub_v(mut && op == SUB && cs[g]), .ack_v(mut && op == ACK && cs[g]),
      .rev_v(mut && op == REV && cs[g]), .estop(es[1]), .txclr(take_ok),
      .c_idx(addr[6:0]), .c_data(data),
      .ldw_ok(ldw_ok[g]), .com_ok(com_ok[g]), .com_busy(com_busy[g]), .sub_ok(sub_ok[g]), .sub_full(sub_full[g]),
      .sub_fresh(sub_fresh[g]), .ack_ok(ack_ok[g]), .rev_ok(rev_ok[g]),
      .own(own[g]), .pin(pin[g]), .oe(oe[g]), .moved(moved[g]), .run(run[g]), .has_img(img[g]),
      .ld_ptr(lp[g]), .len(len[g]), .tag(tag[g]), .last(last[g]), .wp(wp[g]), .states(sts[g]),
      .rd_i(addr[3:2]), .rd_head(rh[g]), .rd_data(rd[g]));
  end endgenerate

  // ---- read map: bit 7 selects the context ---------------------------------
  reg [31:0] rv;
  always @* begin
    casez (addr[6:0])
      7'h00: rv = 32'h41584D31;                                                  // "AXM1"
      7'h01: rv = {owner, epoch};
      7'h02: rv = {run[cx], img[cx], wp[cx], sts[cx], last[cx]};
      7'h03: rv = {tag[cx], 1'b0, len[cx], 1'b0, lp[cx]};
      7'h04: rv = {24'd0, own[cx]};
      7'b100_??00: rv = rh[cx][63:32];
      7'b100_??01: rv = rh[cx][31:0];
      7'b100_??10: rv = rd[cx][63:32];
      7'b100_??11: rv = rd[cx][31:0];
      default: rv = 32'd0;
    endcase
  end

  reg [3:0] sc; reg [31:0] rdv;
  always @* begin
    sc = OK; rdv = 32'd0;
    case (op)
      READ: rdv = rv;
      TAKE: sc = !cur ? FENCED : (&epoch) ? NOEPOCH : OK;
      LDB, LDW, COM, TXW, SUB, ACK, REV:
        if (!cur) sc = FENCED;
        else case (op)
          LDW: begin sc = ldw_ok[cx] ? OK : ORDER; rdv = {25'd0, lp[cx]}; end
          COM: sc = com_busy[cx] ? BUSY : com_ok[cx] ? OK : BADIMG;
          TXW: sc = run[cx] ? BUSY : OK;
          SUB: sc = !img[cx] ? BADARG : run[cx] ? BUSY : !sub_fresh[cx] ? STALE : sub_full[cx] ? FULL : sub_ok[cx] ? OK : BUSY;
          ACK: sc = ack_ok[cx] ? OK : STALE;
          REV: sc = rev_ok[cx] ? OK : STALE;
          default: sc = OK;
        endcase
      default: sc = BADARG;
    endcase
  end
  // NOP leaves the reply alone, so a damaged reply can simply be read again.
  always @(posedge clk)
    if (rst) rsp <= 64'd0;
    else if (cmd_v && op != NOP) rsp <= {op[3:0], sc, take_ok ? epoch + 16'd1 : epoch, addr, rdv};
    else if (bad_v) rsp <= {4'hF, BADFRAME, epoch, 40'd0};

  // ---- pins: ownership is disjoint, so OR is a selection -------------------
  assign uio_oe  = oe[0] | oe[1];
  assign uio_out = (pin[0] & oe[0]) | (pin[1] & oe[1]);
  wire [7:0] any = {sts[1][11], sts[1][8], sts[1][5], sts[1][2], sts[0][11], sts[0][8], sts[0][5], sts[0][2]};
  assign uo_out[7:1] = {2'b00, moved, run[1], run[0], |any};      // uo[1]: an uncertain receipt is waiting
  wire _unused = &{ena, 1'b0};
`ifdef FORMAL_CHIP
`include "chip_top.vh"
`endif
endmodule
