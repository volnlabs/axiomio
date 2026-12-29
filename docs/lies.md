# Broken programs that say "done"

Question: when a program is wrong but reports success, how often does the host notice? The answer is 90% from the pin count alone, and every time when programs must be approved first.

`python3 experiments/run_lies.py` breaks four programs in every way listed below, one change at a time. It runs each on the simulated chip with several payloads and scores the check. A device model, sharing no code with the chip or the check, decodes the wires and decides whether the job was really done.

- Flip each bit of each instruction
- Replace each instruction with `end`
- Delete each instruction
- Swap each neighbouring pair

The fingerprint is **not** used here, because it would flag every changed program. This measures the case where the wrong program is the one that was approved.

| Program | Broken versions | Runs | Reported success, but wrong | Caught by "count is zero" | **Caught by the check** |
|---|---|---|---|---|---|
| SPI | 281 | 1,686 | 415 | 12 | **388 (93%)** |
| I2C write | 657 | 3,942 | 250 | 24 | **244 (98%)** |
| UART transmit | 224 | 1,344 | 274 | 40 | **212 (77%)** |
| I2C read | 1,204 | 3,612 | 537 | 15 | **488 (91%)** |
| **Total** | **2,366** | **10,584** | **1,476** | **91 (6%)** | **1,332 (90%)** |

- **Unbroken programs:** no false alarms, on all 21 program and payload pairs.
- **Broken programs that still did the job:** 606 of 6,304 such runs (10%) were flagged, for example for a late edge. The cost is an unnecessary device check.
- **The other runs** were stopped by the chip (1,893) or reported a problem themselves (911). Neither gets a "do not resend".

## With approval

`host/approve.py` tries a program on 3 or 4 short payloads before trusting it. The experiment applies it to every broken program, and counts what happens on the payloads above, which approval never uses.

| Program | Broken versions approved | Wrong runs believed, pin count alone | **Wrong runs believed, with approval** | Right runs sent to a device check |
|---|---|---|---|---|
| SPI | 119 of 281 | 27 | **0** | 250 of 964 |
| I2C write | 322 of 657 | 6 | **0** | 587 of 2,519 |
| UART transmit | 95 of 224 | 62 | **0** | 190 of 760 |
| I2C read | 596 of 1,204 | 49 | **0** | 273 of 2,061 |
| **Total** | **1,132 of 2,366** | **144** | **0 of 1,476** | **1,300 of 6,304** |

- The approved versions are those whose change did no harm in these runs, such as a different delay or an unused bit.
- **Zero is not a guarantee.** The same device models judge approval and the experiment. A fault they tolerate, such as a slightly wrong bit rate, passes both.
- The price is more device checks for broken programs that happened to work. The unbroken programs are all approved.

## The two protocols added later

The same test on the WS2812 and 1-Wire programs (`run_lies.py lies_late`, results in `lies_late.json`). Their device models also check timing, so a program with a bad pulse width counts as wrong here.

| Program | Broken versions | Runs | Reported success, but wrong | Caught by the pin count | **Believed, with approval** | Right runs sent to a device check |
|---|---|---|---|---|---|---|
| WS2812 | 243 | 1,215 | 403 | 254 (63%) | **0** | 56 of 486 |
| 1-Wire READ ROM | 773 | 2,319 | 633 | 419 (66%) | **0** | 96 of 1,035 |
| **Total** | **1,016** | **3,534** | **1,036** | **673 (65%)** | **0** | **152 of 1,521** |

The pin count is weaker here because both protocols send the same number of pulses whatever the data says. This is where approval matters most. The unbroken programs passed on all 8 program and payload pairs.

## What the pin count alone let through

144 runs of the first four programs. They are the blind spots listed in [receipt.md](receipt.md): wrong timing, wrong data with the same number of changes, and bad sampling of received data. UART is weakest because its count depends least on how many bits were sent: a byte of zeros makes two changes however long it is. Of the 358 programs that lied at least once, 25 were never caught on any payload tried.

`experiments/results/lies.json` lists every miss.

## Limits

- The errors are mechanical, single changes. Mistakes in AI-written programs may be distributed differently.
- The device models are simple and tolerant of timing, so some slow or rough programs count as right.
- The expected counts were worked out from the protocols by the same team that wrote the programs.
- Simulation only.
