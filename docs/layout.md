# Layout

The official Tiny Tapeout flow (`ttihp27a`, LibreLane 3.1.0) builds the chip on IHP CMOS5L in 8x4 tiles. It was run on GitHub and again on our own machine. Both gave the same netlist and the same numbers.

| | |
|---|---|
| Layout against circuit (LVS) | match, 0 differences |
| Tiny Tapeout precheck, including KLayout design rules | 10 of 10 pass |
| Magic design rules, full rule set | 0 errors |
| Router errors, antenna violations | 0, 0 (67 antenna diodes added) |
| Clock target | 40 MHz (25 ns) |
| Worst setup slack, slow, typical and fast corners | +9.47 ns |
| Worst hold slack, same corners | +0.11 ns |
| Standard cells, without fill | 50,903, or 0.821 mm2 |
| Area used | 68% of the core |
| Estimated power | 21 mW, from default activity, not from a real workload |
| Gate-level tests on the final netlist | 22 of 22 pass, without wire delays |

## Known and accepted

- **Slow edges:** 59 pins exceed the library's slew limit in the slow corner, the worst by 26%.
- **Overloaded outputs:** 12 exceed the capacitance limit, the worst by 40%. Another 26 nets exceed the fanout limit.
- These did not fail the flow, and the timing slack is large. Delays for those cells are extrapolated beyond the library tables, so they are less certain.
- Program memory is made of flip-flops. It fits, so there is no SRAM macro to connect.

## Running the flow yourself

- Magic's design-rule check took 1 hour on GitHub and 1 hour 42 minutes here, without showing progress.
- **Give it enough memory.** When our machine ran out, Magic was killed and the flow still reported 0 errors from an empty report. A real pass has `DRC Checking DONE` in `magic-drc.log` and a `COUNT` line in `drc.magic.rpt`.
- The full gate-level test set takes most of a day in one run, and GitHub stops jobs after 6 hours. `make GATES=yes` therefore runs four tests by default. See `test/Makefile`.

The scripts in `layout/` are from an earlier trial with plain OpenROAD, and are kept as a record.
