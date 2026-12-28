// Whole-chip properties: random host commands and a free engine. The SPI port and
// the engine are replaced by free inputs, which can only make the proof harder.
`default_nettype none
module axm_host (input wire clk, rst, sck_a, mosi_a, csn_a, output wire miso, output wire cmd_v, bad_v, output wire [63:0] cmd, input wire [63:0] rsp);
  (* anyseq *) wire a, b; (* anyseq *) wire [63:0] c; assign miso = 0; assign cmd_v = a; assign bad_v = b && !a; assign cmd = c;
endmodule
module axm_engine (input wire clk, run, output wire [5:0] pc_o, input wire [15:0] mem_q, input wire [6:0] len, input wire [15:0] period,
  input wire [7:0] own, safe_pin, safe_oe, input wire [11:0] in, output wire [4:0] tx_i, input wire [7:0] tx_q, input wire [4:0] tx_n,
  output wire [7:0] pin, oe, output wire mark, done, late, rx_v, trap, foul, output wire [3:0] code, output wire [7:0] rx);
  (* anyseq *) wire [43:0] f; assign {pc_o, tx_i, pin, oe, mark, done, late, rx_v, trap, foul, code} = f; (* anyseq *) wire [7:0] r; assign rx = r;
endmodule
