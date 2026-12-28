// One transaction, one program version: program, pins and settings are frozen while it runs.
  (* anyconst *) reg [AW-1:0] fa;
  wire [15:0] fw = act ? mem1[fa] : mem0[fa];
  reg fi = 0, frun = 0; reg [15:0] ftag, fpw; reg [6:0] flen; reg [63:0] fcfg;
  always @(posedge clk) begin fi <= !rst; frun <= run && !rst; ftag <= tag; fpw <= fw; flen <= len; fcfg <= cfg; end
  always @* if (fi && frun && !rst) Q4_one_version: assert (tag == ftag && fw == fpw && len == flen && cfg == fcfg);
  always @* if (fi && !rst) H9: assert (!run || img);
