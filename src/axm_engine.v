// AxiomIO protocol engine: the UNTRUSTED half of one execution context.
// Two clocks per instruction, plus explicit delays and waits. See docs/isa.md.
`default_nettype none
module axm_engine (
    input  wire        clk,
    input  wire        run,              // low holds the engine in its start state
    output wire [5:0]  pc_o,
    input  wire [15:0] mem_q,
    input  wire [6:0]  len,              // instructions in the active image
    input  wire [15:0] period,
    input  wire [7:0]  own, safe_pin, safe_oe,
    input  wire [11:0] in,               // synchronised inputs: {ui[7:4], uio[7:0]}
    output reg  [4:0]  tx_i,
    input  wire [7:0]  tx_q,
    input  wire [4:0]  tx_n,
    output reg  [7:0]  pin, oe,
    output wire        mark, done, late, rx_v, trap, foul,
    output wire [3:0]  code,
    output wire [7:0]  rx
);
  localparam [3:0] SET=4'd1, OUT=4'd2, INP=4'd3, WAITP=4'd4, JMP=4'd5, LD=4'd6, PULL=4'd7,
                   PUSH=4'd8, TIMER=4'd9, MARK=4'd10, END=4'd11, PAR=4'd12, DLY=4'd13;
  reg [6:0]  pc;
  reg [15:0] ir;
  reg        ex;                         // 0 fetch, 1 execute
  reg [7:0]  dly, x, y, osr, isr;
  reg        b, par;
  reg [15:0] tcnt;
  reg        tpend;
  assign pc_o = pc[5:0];

  wire [3:0] op   = ir[15:12];
  wire       act  = run && ex && (dly == 8'd0);
  wire       fet  = run && !ex && (dly == 8'd0);
  wire       tick = (tcnt == 16'd0);
  wire [2:0] pn   = ir[10:8];
  wire       outs = (op == SET) || (op == OUT);
  wire       bad  = outs && !own[pn];    // touching a pin this image does not own
  wire       alig = ((op == SET || op == OUT || op == INP) && ir[11]) || (op == TIMER && ir[6:5] == 2'd2);
  wire       tick_ok = !alig || tick || tpend;
  wire [15:0] inx = {4'd0, in};
  wire       pv   = inx[ir[10:7]];
  wire       wait_ok = (op != WAITP) || (pv == ir[6]);
  wire       txe  = (tx_i >= tx_n);
  wire       ill  = (op == 4'd0) || (op > DLY) || (op == PULL && txe);
  wire       go   = act && tick_ok && wait_ok;

  assign trap = (fet && (pc >= len)) || (act && ill);
  assign foul = act && bad;
  assign mark = go && (op == MARK);
  assign done = go && (op == END);
  assign code = ir[3:0];
  assign rx_v = go && (op == PUSH);
  assign rx   = isr;
  // The tick had already passed when this instruction arrived: an edge is late.
  assign late = go && alig && tpend;

  reg jt;
  always @* begin
    case (ir[11:8])
      4'd0: jt = 1'b1;
      4'd1: jt = (x != 8'd0);
      4'd2: jt = (y != 8'd0);
      4'd3: jt = b;
      4'd4: jt = !b;
      4'd5: jt = txe;
      4'd6: jt = !txe;
      4'd7: jt = par;
      default: jt = in[{1'b0, ir[10:8]}];
    endcase
  end
  wire       obit = ir[5] ? par : (ir[6] ? osr[7] : osr[0]);
  wire [7:0] pmask = 8'd1 << pn;

  always @(posedge clk) begin
    if (!run) begin
      pc <= 7'd0; ex <= 1'b0; dly <= 8'd0; ir <= 16'd0;
      x <= 8'd0; y <= 8'd0; osr <= 8'd0; isr <= 8'd0; b <= 1'b0; par <= 1'b0;
      tcnt <= 16'd0; tpend <= 1'b0; tx_i <= 5'd0;
      pin <= safe_pin; oe <= safe_oe;    // start exactly where the idle pins are
    end else begin
      tcnt <= tick ? period : tcnt - 16'd1;   // period register holds clocks-1
      if (tick) tpend <= 1'b1;
      if (dly != 8'd0) dly <= dly - 8'd1;
      else if (!ex) begin ir <= mem_q; ex <= 1'b1; end
      else if (go) begin
        ex <= 1'b0; pc <= pc + 7'd1;
        if (alig) tpend <= 1'b0;
        case (op)
          SET: begin
            if (!bad) begin pin <= ir[6] ? (pin | pmask) : (pin & ~pmask); oe <= ir[7] ? (oe | pmask) : (oe & ~pmask); end
            dly <= {3'd0, ir[4:0]};
          end
          OUT: begin
            if (!bad) begin
              if (ir[7]) begin pin <= pin & ~pmask; oe <= obit ? (oe & ~pmask) : (oe | pmask); end  // open drain
              else begin pin <= obit ? (pin | pmask) : (pin & ~pmask); oe <= oe | pmask; end
            end
            if (!ir[5]) begin osr <= ir[6] ? {osr[6:0], 1'b0} : {1'b0, osr[7:1]}; par <= par ^ obit; end
            dly <= {3'd0, ir[4:0]};
          end
          INP: begin
            b <= pv; par <= par ^ pv;
            isr <= ir[6] ? {isr[6:0], pv} : {pv, isr[7:1]};
            dly <= {3'd0, ir[4:0]};
          end
          WAITP: dly <= {3'd0, ir[4:0]};
          JMP: begin
            if (jt) pc <= {1'b0, ir[5:0]};
            if (ir[11:8] == 4'd1 && jt) x <= x - 8'd1;
            if (ir[11:8] == 4'd2 && jt) y <= y - 8'd1;
          end
          LD: case (ir[11:10]) 2'd0: x <= ir[7:0]; 2'd1: y <= ir[7:0]; default: osr <= ir[7:0]; endcase
          PULL: begin
            case (ir[11:10]) 2'd0: x <= tx_q; 2'd1: y <= tx_q; default: osr <= tx_q; endcase
            tx_i <= tx_i + 5'd1;
          end
          TIMER: begin
            if (!ir[6]) begin tcnt <= ir[5] ? {1'b0, period[15:1]} : period; tpend <= 1'b0; end
            dly <= {3'd0, ir[4:0]};
          end
          PAR: par <= ir[5];
          DLY: dly <= ir[7:0];
          default: ;
        endcase
      end
    end
  end
  wire _unused = &{1'b0, inx[15:12], 1'b0};
endmodule
