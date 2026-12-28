// AxiomIO host port: SPI mode 0, 10-byte frames, CRC-16 in both directions.
// Request  {op, epoch[15:0], addr, data[31:0], crc}
// Reply    {op|status, epoch[15:0], addr, data[31:0], crc} of the PREVIOUS command.
// SCK must be no faster than clk/8. A damaged or short frame does nothing.
`default_nettype none
module axm_host (
    input  wire        clk, rst,
    input  wire        sck_a, mosi_a, csn_a,
    output reg         miso,
    output reg         cmd_v,            // one clock, frame intact
    output reg         bad_v,            // one clock, frame damaged
    output wire [63:0] cmd,
    input  wire [63:0] rsp
);
  reg [2:0] sck, csn; reg [1:0] mosi;
  always @(posedge clk)
    if (rst) begin sck <= 3'd0; csn <= 3'b111; mosi <= 2'd0; end
    else begin sck <= {sck[1:0], sck_a}; csn <= {csn[1:0], csn_a}; mosi <= {mosi[0], mosi_a}; end
  wire rise = !sck[2] && sck[1], fall = sck[2] && !sck[1];
  wire sel = !csn[1], start = csn[2] && !csn[1], stop = !csn[2] && csn[1];

  function [15:0] nx(input [15:0] c, input d);
    nx = {c[14:0], 1'b0} ^ ((c[15] ^ d) ? 16'h1021 : 16'h0000);
  endfunction
  reg [79:0] sh; reg [6:0] cnt; reg [15:0] rc;
  assign cmd = sh[79:16];
  always @(posedge clk) begin
    cmd_v <= 1'b0; bad_v <= 1'b0;
    if (rst) begin sh <= 80'd0; cnt <= 7'd0; rc <= 16'hFFFF; end
    else if (start) begin cnt <= 7'd0; rc <= 16'hFFFF; end
    else if (stop) begin
      if (cnt == 7'd80 && rc == 16'd0) cmd_v <= 1'b1; else if (cnt != 7'd0) bad_v <= 1'b1;
    end else if (sel && rise) begin
      sh <= {sh[78:0], mosi[1]}; rc <= nx(rc, mosi[1]);
      if (!(&cnt)) cnt <= cnt + 7'd1;
    end
  end

  reg [63:0] tx; reg [15:0] tc; reg [6:0] tn;
  always @(posedge clk) begin
    if (rst) begin tx <= 64'd0; tc <= 16'hFFFF; tn <= 7'd0; miso <= 1'b0; end
    else if (start) begin
      miso <= rsp[63]; tx <= {rsp[62:0], 1'b0}; tc <= nx(16'hFFFF, rsp[63]); tn <= 7'd1;
    end else if (sel && fall) begin
      if (tn < 7'd64) begin miso <= tx[63]; tx <= {tx[62:0], 1'b0}; tc <= nx(tc, tx[63]); tn <= tn + 7'd1; end
      else begin miso <= tc[15]; tc <= {tc[14:0], 1'b0}; end
    end
  end
endmodule
