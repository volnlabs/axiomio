// Properties of the receipt unit, for ANY firmware: every eng_* input is free.
  reg init = 0; reg [1:0] starts = 0; reg fmoved = 0;
  (* anyconst *) reg [15:0] fs; (* anyconst *) reg [LN-1:0] fi;
  always @(posedge clk) begin
    init <= 1'b1;
    if (rst) begin starts <= 0; fmoved <= 0; end
    else begin
      if (sub_ok && sub_seq == fs && starts != 2'd3) starts <= starts + 1;
      if (sub_ok) fmoved <= 0; else if (moved) fmoved <= 1;
    end
  end
  always @* assume (rst == !init);
  wire [2:0] sf = st[fi];
  always @* if (init) begin
    P1_never_twice: assert (starts <= 1);
    if (starts != 0) H1: assert (last >= fs);
    if (run) H2: assert (st[wp] == RUN && fmoved == (ec[wp] != 0));
    if (!run) H3: assert (sf != RUN);
    if (run && sf == RUN) H4: assert (fi == wp);
    // "not executed" means the pin register saw no change
    if (sf == NOTEX) P2_honest: assert (ec[fi] == 0);
    H7: assert (sf <= UNC);
  end
  wire [31+16+16+16+DW-1:0] whole = {st[fi], mk[fi], lt[fi], cd[fi], nr[fi], 18'd0, sq[fi], tg[fi], ec[fi], dt[fi]};
  reg [31+16+16+16+DW-1:0] pw; reg pv = 0, pr = 0; reg [7:0] psp, pso, pown;
  reg px = 0; reg [15:0] pec;
  always @(posedge clk) begin
    pw <= whole; pv <= init && !rst && sf > RUN && !(ack_ok && ack_i == fi);
    pr <= init && !rst && revoke; psp <= safe_pin; pso <= safe_oe & own; pown <= own;
    px <= init && !rst && run && revoke && !eng_done; pec <= ec[wp];
  end
  reg [LN-1:0] pwp; always @(posedge clk) pwp <= wp;
  always @* begin
    if (pv) P3_kept: assert (whole == pw);
    if (pr) P4_revoked: assert (!run && pin == psp && oe == pso);
    // a cut-off transaction is reported uncertain whenever any pin moved
    if (px) P5_no_false_comfort: assert (st[pwp] == (pec == 0 ? NOTEX : UNC));
  end
  reg pi = 0; always @(posedge clk) pi <= init && !rst;
  always @* if (pi) P6_owned_pins_only: assert ((oe & ~pown) == 0);
