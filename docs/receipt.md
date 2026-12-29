# The AxiomIO receipt, version 1

A receipt is the chip's record of what one transaction did to the wires. This page defines what a host may rely on. For the byte layout of the port, see [host.md](host.md).

"Must" marks a rule. If a host breaks one, the guarantees no longer hold.

## Terms

- **Context:** one half of the chip. Each has its own program, pins and four receipt slots.
- **Transaction:** one accepted SUBMIT, from acceptance until it finishes or is stopped.
- **Pin change:** a clock on which an owned pin's drive state changes at the output register: high, low or released. The engine changes at most one pin per clock.
- **Epoch:** a number that goes up at each takeover. Only the host holding the current epoch can change anything.

## What each outcome means

| Outcome | What the chip guarantees | What the host does |
|---|---|---|
| **running** | The transaction has not ended. Its fields may still change | Wait. The watchdog ends every transaction |
| **not executed** | It was stopped and no owned pin changed | Safe to send again |
| **uncertain** | It was stopped after at least one pin change | Free the bus if needed, then check the device |
| **done** | The program reached its end instruction. **The chip does not claim the job was right** | Run the checks below |

If the program ends on the same clock as a stop, the result is "done".

Two more answers come from the last accepted number, not from a receipt:

| Case | Meaning | What the host does |
|---|---|---|
| Last number is lower than the job's | The chip never accepted it, **unless the chip was reset** | Safe to send, after the reset check below |
| Last number is equal or higher, and no receipt | A host has already acknowledged it | Do not resend |

## Who vouches for each field

| Field | Vouched for by | Notes |
|---|---|---|
| Outcome, sequence number, program fingerprint | Hardware | |
| Pin changes | Hardware | Stops at 65,535, which then means "at least" |
| Cause of a stop | Hardware | Host or stop pin, watchdog, illegal program, or foreign pin |
| Late | Hardware | A timed instruction arrived after its tick, so an edge or a sample was off schedule |
| Marked | Program's word | The program says it passed its point of no return |
| Result code | Program's word | 0 means no problem reported |
| Received bytes and their count | Program's word | Last 8 bytes. The count stops at 15 |

## What the pin count leaves out

- **The return to idle.** When a transaction ends or is stopped, its pins go to their declared safe state. That move is not counted.
- **Moves between transactions.** Installing a program can change idle pins, and no receipt records it. Give both programs the same safe state on shared pins if a device would notice.
- **Everything beyond the pin.** The chip does not know whether the device received or acted on the signal.

## How long a receipt lasts

- A finished receipt does not change until the current host acknowledges it by slot **and** number.
- With all four slots full, the chip refuses new work. It never overwrites a receipt.
- A takeover does not stop a running transaction or erase receipts.
- Reset or power loss erases everything, including the last accepted number.

## Rules for the host

1. The host must save the job where the backup can read it **before** submitting: number, payload, expected fingerprint, and its own owner number and epoch. `Axiom.job()` builds this record.
2. A backup must take over **before** it reads anything. Until then, a late command can change the answer.
3. Every host must use a new random owner number for each takeover, and must write the takeover to a shared log **before** making it (`host/takeover_log.py`). If the log does not lead from the job's owner and epoch to the current ones, or shows that someone found the chip at epoch 0 since then, the chip may have been reset and the job is uncertain. See "Noticing a reset".
4. A host must act on a receipt before acknowledging it. Afterwards the evidence is gone.
5. After "uncertain", the host must free the bus before checking the device. Freeing an I2C bus can complete a half-finished write.
6. Sequence numbers and epochs both stop at 65,535. Starting again needs a reset, with no job outstanding.

`Axiom.outcome()` in `host/axiom.py` applies rule 3 and the checks below, and returns one action.

### Noticing a reset

A reset returns the chip to owner 0, epoch 0. The epoch alone does not reveal it, because later takeovers raise it again. Before this rule was added, two takeovers after a reset were enough for a finished job to be reported as safe to send.

- The log must be as durable as the saved jobs, and every host must see every entry at once. An entry that is missing or delayed can hide a reset if owner numbers are also reused.
- A host that takes over without logging breaks the chain. Old jobs then become uncertain, never safe to send.
- Without a log, only the host that sent a job, and still holds the same epoch, gets an answer.
- If two hosts race for the first takeover after power-up, the winner's jobs may be called uncertain without need.

## Checking "done"

Two checks apply, and both must pass before "do not resend".

### 1. Was the program approved?

`host/approve.py` runs a program on the simulated chip with a few short payloads, against device models that decode the wires. For I2C it also tries an address where no device answers. If every run is right, the fingerprint goes into `host/approved.json`. A "done" from any other program, or for a job that does not name its program, means "check the device".

- The fingerprint covers the settings, so each bit rate is approved separately.
- It works for SPI, I2C write, I2C read of 2 bytes, UART transmit, WS2812, and 1-Wire READ ROM. UART receive and I2C recovery have no device model yet, so by default their "done" means "check the device". A host that has tested one in another way can pass its own list to `outcome()`.
- The fingerprint is a CRC-16. It catches mix-ups, not forgery.
- The WS2812 and 1-Wire models check every pulse and gap against commonly published limits, at 40 MHz. The other models are tolerant of timing.
- The device models are simple. Approval is evidence, not proof that a real device agrees. For example, the WS2812 model accepts a 50 us latch, and some newer LEDs need 280 us of quiet before the next frame.

### 2. Does the pin count fit?

"Done" is the program's word, and the program may be wrong. The count is the hardware's. So the host works out, **from the protocol and the payload alone**, how many pin changes a correct job makes, and compares.

`host/contracts.py` does this for UART, SPI, I2C, WS2812 and 1-Wire. It never looks at the program, so a wrong program cannot supply its own alibi.

| Finding | When | Action |
|---|---|---|
| supported | Count, byte count and fingerprint match, and nothing was late | Do not resend |
| supported, with a problem code | The evidence fits a failure the program reported, such as no acknowledge | Check the device |
| contradicted | Anything above does not match | Check the device |
| unchecked | No contract, or the job only listens | No contract: check the device. Listening only: do not resend |
| unapproved | The program is not on the approved list, or the job does not name it | Check the device |

The checks can only make the host more careful. They never turn "done" into "send again".

### What the pin count cannot see

Approval exists because of these.

- **Wrong data with the same number of changes.** SPI sending `0x34` in reverse bit order sends `0x2C`, with the same count. A 1-Wire slot is one low pulse whatever the bit, so there the count says nothing about the data.
- **Wrong timing.** The late flag covers missed ticks, not a wrong bit rate.
- **Wrong received data.** A program that samples badly still moves the clock correctly.
- **An unusual but correct program.** One that makes extra harmless edges is flagged. That costs a device check, never a wrong resend.

How often it helps, measured on 2,366 broken programs: [lies.md](lies.md).

## How each promise is backed

| Promise | Backing |
|---|---|
| "Not executed" exactly when a stopped transaction has a zero count | Proved for any program (P2, P5) |
| No number starts twice, and finished receipts are kept | Proved (P1, P3) |
| A stopped program lets go of its pins within a clock | Proved (P4) |
| A replaced host changes nothing, and the program is fixed while running | Proved (Q3, Q4), with the SPI port abstracted and program memory shrunk |
| The exact count is right | Matched an independent pin monitor at 76,792 crash points. Not proved beyond zero or non-zero |
| Uncounted moves, takeover during a job, reset detection | Pin-level tests (`test/test_contracts.py`), including resets during a takeover and during the check |
| Only approved programs are believed | The same tests, and the broken-program experiment ([lies.md](lies.md)) |

None of this has been tried on an FPGA or in silicon.
