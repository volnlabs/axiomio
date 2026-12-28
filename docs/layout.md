# Layout check

This is a local trial with OpenROAD 0.0.1 (the PyPI package), the IHP CMOS5L cells and Tiny Tapeout's 8x4 floorplan. **It is not the official result.** The submission needs the Tiny Tapeout GitHub flow, which also does LVS, antenna repair, fill and precheck.

| | |
|---|---|
| Standard cells after synthesis | 32,582, or 0.580 mm2 |
| Area after placement, clock tree and hold buffers | 0.745 mm2, 62% of the core |
| Clock target | 40 MHz (25 ns) |
| Worst setup slack, slow, typical and fast corners, extracted wires | +8.52 ns |
| Worst hold slack, same corners | +0.11 ns |
| Fastest register-to-register clock reported | 75 MHz |
| Router design-rule violations | 0 |

Open points for the official run:

- 19 nets broke antenna rules. This trial did not insert antenna diodes; the official flow does.
- Clock leaf buffers exceed the advisory fanout limit (18 against 8). No slew or capacitance limit was exceeded.
- LVS, KLayout DRC and precheck have not been run.
- Program memory is made of flip-flops, about half the cell area. It fits, so there is no SRAM macro to connect.

The scripts are in `layout/`. They expect the PDK files under `build/pdk` and are kept as a record, not as a supported flow.
