  reg init = 0; always @(posedge clk) init <= 1;
  reg [2:0] rc = 0; always @(posedge clk) if (!(&rc)) rc <= rc + 1;
  always @* if (rc < 3) assume (!rst_n); else assume (rst_n);
  wire live = (rc == 7);
  // a host that held some epoch, and has been replaced since
  (* anyseq *) wire pick; reg hs = 0, hx = 0; reg [15:0] he;
  always @(posedge clk) if (rst) begin hs <= 0; hx <= 0; end
    else if (!hs && pick) begin hs <= 1; he <= epoch; hx <= take_ok; end else if (hs && take_ok) hx <= 1;
  reg [15:0] ptag [0:1]; reg [1:0] prun = 0; reg pl = 0; reg stale = 0;
  reg [13:0] plp;
  always @(posedge clk) begin
    ptag[0] <= tag[0]; ptag[1] <= tag[1]; prun <= run; pl <= live && !rst;
    stale <= live && cmd_v && hs && hx && cep == he && op != READ && op != NOP;
    plp <= {lp[1], lp[0]};
  end
  always @* if (init && !rst) begin
    if (hs) H6: assert (hx ? he < epoch : he == epoch);
    Q1_one_owner: assert ((own[0] & own[1]) == 0);
    Q2_no_fight: assert ((oe[0] & oe[1]) == 0);
    H8: assert ((oe[0] & ~own[0]) == 0 && (oe[1] & ~own[1]) == 0);
  end
  always @* if (pl && !rst) begin
    // a replaced host starts nothing and loads nothing, ever
    if (stale) Q3_fenced: assert ((run & ~prun) == 0 && {lp[1], lp[0]} == plp && {tag[1], tag[0]} == {ptag[1], ptag[0]});
  end
  // Reachability: the states the proof talks about really occur.
  always @* if (init && !rst) begin
    C1: cover (img[0] && img[1]); C2: cover (run[0] && run[1]); C3: cover (stale && op == LDW); C4: cover (pl && prun[0] && lp[0] != 0);
  end
