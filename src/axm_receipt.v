// AxiomIO receipt unit: the trusted half of one execution context.
// It owns the pin registers, decides whether a transaction may start, and keeps
// one receipt per transaction until the host acknowledges it.
// Everything arriving on an eng_* input is a CLAIM by untrusted firmware.
`default_nettype none
module axm_receipt #(parameter N = 4, LN = 2, DW = 64) (
    input  wire          clk, rst,
    // admission
    input  wire          sub_v,
    input  wire [15:0]   sub_seq,
    input  wire [15:0]   tag,             // fingerprint of the active program image
    output wire          sub_ok, sub_full, sub_fresh,
    // firmware claims
    input  wire          eng_mark, eng_done, eng_late, eng_rx_v,
    input  wire [3:0]    eng_code,
    input  wire [7:0]    eng_rx,
    input  wire [7:0]    eng_pin, eng_oe,
    // enforcement
    input  wire          revoke,
    input  wire [3:0]    cause,
    input  wire [7:0]    own, safe_pin, safe_oe,
    output reg  [7:0]    pin, oe,
    output wire          moved,
    // host view
    input  wire          ack_v,
    input  wire [LN-1:0] ack_i,
    input  wire [15:0]   ack_seq,
    output wire          ack_ok,
    input  wire [LN-1:0] rd_i,
    output wire [63:0]   rd_head,         // state, flags, sequence, tag, pin changes
    output wire [DW-1:0] rd_data,
    output wire [3*N-1:0] states,
    output reg  [LN-1:0] wp,
    output reg  [15:0]   last,
    output reg           run
);
  localparam [2:0] EMPTY = 3'd0, RUN = 3'd1, DONE = 3'd2, NOTEX = 3'd3, UNC = 3'd4;

  reg [2:0]    st [0:N-1];
  reg          mk [0:N-1];
  reg          lt [0:N-1];
  reg [3:0]    cd [0:N-1];
  reg [3:0]    nr [0:N-1];
  reg [15:0]   sq [0:N-1];
  reg [15:0]   tg [0:N-1];
  reg [15:0]   ec [0:N-1];
  reg [DW-1:0] dt [0:N-1];

  // Only the next number starts, so a repeated request is refused for good.
  // Numbers stop at 65535 instead of wrapping.
  assign sub_fresh = (sub_seq == last + 16'd1) && !(&last);
  // A full journal refuses work. It never forgets an unread receipt.
  assign sub_full  = (st[wp] != EMPTY);
  assign sub_ok    = sub_v && !run && !revoke && sub_fresh && !sub_full;

  // Pin register. Firmware reaches it only while its transaction is live, and
  // only on pins its image owns.
  wire       live = run && !revoke;
  wire [7:0] npin = live ? eng_pin : safe_pin;
  wire [7:0] noe  = (live ? eng_oe : safe_oe) & own;
  // Observed here, at the register, not reported by firmware.
  assign moved = live && ({npin & noe, noe} != {pin & oe, oe});

  assign ack_ok  = ack_v && (st[ack_i] > RUN) && (sq[ack_i] == ack_seq);
  assign rd_head = {st[rd_i], mk[rd_i], lt[rd_i], cd[rd_i], nr[rd_i], 3'b000, sq[rd_i], tg[rd_i], ec[rd_i]};
  assign rd_data = dt[rd_i];
  genvar g;
  generate for (g = 0; g < N; g = g + 1) begin : g_st assign states[3*g +: 3] = st[g]; end endgenerate

  integer i;
  always @(posedge clk) begin
    if (rst) begin
      last <= 16'd0; run <= 1'b0; wp <= {LN{1'b0}}; pin <= 8'd0; oe <= 8'd0;
      for (i = 0; i < N; i = i + 1) begin
        st[i] <= EMPTY; mk[i] <= 1'b0; lt[i] <= 1'b0; cd[i] <= 4'd0; nr[i] <= 4'd0;
        sq[i] <= 16'd0; tg[i] <= 16'd0; ec[i] <= 16'd0; dt[i] <= {DW{1'b0}};
      end
    end else begin
      pin <= npin; oe <= noe;
      if (ack_ok) st[ack_i] <= EMPTY;
      if (sub_ok) begin
        run <= 1'b1; last <= sub_seq;
        st[wp] <= RUN; mk[wp] <= 1'b0; lt[wp] <= 1'b0; cd[wp] <= 4'd0; nr[wp] <= 4'd0;
        sq[wp] <= sub_seq; tg[wp] <= tag; ec[wp] <= 16'd0; dt[wp] <= {DW{1'b0}};
      end
      if (run) begin
        if (moved && !(&ec[wp])) ec[wp] <= ec[wp] + 16'd1;
        if (live && eng_mark) mk[wp] <= 1'b1;
        if (live && eng_late) lt[wp] <= 1'b1;
        if (live && eng_rx_v) begin
          dt[wp] <= {dt[wp][DW-9:0], eng_rx};
          if (!(&nr[wp])) nr[wp] <= nr[wp] + 4'd1;
        end
        if (eng_done) begin
          run <= 1'b0; wp <= wp + 1'b1; st[wp] <= DONE; cd[wp] <= eng_code;
        end else if (revoke) begin
          run <= 1'b0; wp <= wp + 1'b1; cd[wp] <= cause;
          st[wp] <= (ec[wp] == 16'd0) ? NOTEX : UNC;
        end
      end
    end
  end
`ifdef FORMAL_RCPT
`include "receipt_props.vh"
`endif
endmodule
