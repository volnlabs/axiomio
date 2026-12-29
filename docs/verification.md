# Verification

## Proved, for runs of any length

`formal/run.sh`, by induction with SMT solving. Firmware is replaced by free inputs, so these hold for any program, including a malicious one.

| Name | Guarantee |
|---|---|
| P1 | A sequence number never starts twice |
| P2, P5 | A stopped transaction is "not executed" exactly when its pin-change count is zero, and otherwise "uncertain" |
| P3 | A finished receipt does not change until it is acknowledged |
| P4 | One clock after a stop, the pins are in their declared safe state and nothing runs |
| P6 | A context never drives a pin its image does not own |
| Q1, Q2 | Two contexts never own or drive the same pin |
| Q3 | A replaced host starts nothing and loads nothing, ever |
| Q4 | Program, pins and settings cannot change while a transaction runs |

The chip-level proof replaces the SPI port with arbitrary commands and shrinks program memory from 64 to 8 words.

**Broken on purpose.** Eight versions, each with one rule removed, all fail: repeat check, verdict, full journal, stop, ownership, fence, pin overlap, swap while running. The script also checks that the interesting states can be reached. That check mattered: an early version of the chip proof passed only because a stray assumption held the chip in reset.

## Tested

- 22 pin-level tests (`test/`) on the RTL. The 8 main ones also pass on the synthesised gates, without wire delays.
- The crash experiment: 76,792 crash points (`docs/experiment.md`).
- The broken-program experiment: 2,366 programs. The pin count caught 90% of false "done" reports, and with approval none got through (`docs/lies.md`).

## Flaws these checks found in our own design

| Flaw | Found by |
|---|---|
| Takeover counter wrapped after 16 takeovers and let a replaced host back in | asking the wrap-around question from our earlier paper, then the solver |
| Receipt unit would accept a new command in the same clock as a stop | proof P4 |
| A context drove a pin for one clock after giving it up in a swap | induction on Q2 |
| I2C firmware could start on a bus the device was still holding, and write twice | crash experiment |
| Recovery checked the device before freeing the bus | crash experiment |
| After a chip reset, a backup would read an old job as "never accepted" and send it again | writing the receipt spec |
| After a reset and two takeovers, a finished job was reported as safe to send | testing the limit the receipt spec had written down |
| A host stalled in mid-takeover could finish it after a reset, and miss the reset | designing the takeover log |
| Chip proof was vacuous | broken versions that should have failed, but passed |

## Not proved or not done

- The engine's instruction behaviour and the firmware are tested, not proved.
- "Done" is the firmware's word. The host weighs it against the pin count (`host/contracts.py`) and believes only programs tried in simulation (`host/approve.py`). Neither is proof.
- The chip sees its own pins, not what a device did.
- Reset or power loss erases the receipts.
- Nothing has run on an FPGA or in silicon.
