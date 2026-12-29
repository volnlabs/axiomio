# AxiomIO: a protocol chip that tells the truth about interrupted commands

*By VolnLabs, for the Jane Street protocol emulator ASIC competition. About ten minutes to read. Every number here comes from a script or a report in this repository.*

## The problem

A robot's computer sends "move 10 cm" over a serial wire and crashes. A backup computer takes over. Did the command go out?

- If the backup sends it again, the robot may move twice.
- If it does not, the robot may never move.

We tried both on a simulated chip, interrupting jobs at 76,792 different moments. **Always resending did the job twice 86% of the time. Never resending lost it 14% of the time.**

A protocol emulator makes the question harder. Its programs are replaceable. Today's may be new, untested or written by an AI, so when a program says "done", that is only its opinion.

## The idea

AxiomIO splits every job between two parts that do not trust each other.

```mermaid
flowchart LR
  H[Host] -- job --> R
  subgraph Context
    E["Engine (not trusted)<br/>runs your program"] -- wants to move pins --> R["Receipt unit (trusted)<br/>owns the pin registers"]
  end
  R -- pins --> D[Device]
  R -- receipt --> H
```

- **The engine** runs a small program that speaks the protocol. It may do anything, including lie.
- **The receipt unit** is fixed logic, 106 lines of Verilog. It holds the only registers that drive the pins, so it sees every change a job makes. It counts them and writes a receipt that the program cannot edit.

If a job is cut short, the receipt answers the backup's question from what happened at the pins:

| Receipt | What the hardware saw | What the backup does |
|---|---|---|
| not executed | the job was stopped and no pin had changed | send it again, safely |
| uncertain | the job was stopped after a pin had changed | check the device first |
| done | the program reached its end | check the evidence, then do not resend |

"Uncertain" is a real answer. When the chip cannot know, it says so instead of guessing.

## The chip

Two contexts run side by side. Each has its own engine, pins, timing, watchdog, four receipts and room for two programs of up to 64 instructions. A new program can load while the old one works, and takes over between jobs.

- **Eight two-way pins**, shared out by ownership. Two contexts can never own the same pin.
- **Two clocks per instruction**, and no hidden stalls. At 40 MHz a program can change a pin every 50 ns.
- **A timer in every engine.** An instruction marked `@` waits for the next tick. If it arrives too late, the receipt says so.
- **Takeover in one command.** Each host holds a number, the epoch. A takeover raises it, and from then on the chip ignores the old host.

Details: [instructions](isa.md), [host interface](host.md), [receipt specification](receipt.md).

## Can it speak a protocol it was not designed for?

Yes. We froze the Verilog (git tag `rtl-freeze`) after UART, SPI and I2C. **Then we added WS2812 and 1-Wire as programs only.** The Verilog has not changed since.

| Program | Instructions | |
|---|---|---|
| UART transmit, receive | 12, 12 | |
| SPI mode 0, both directions | 15 | |
| I2C write, read | 35, 64 | with clock stretching; read uses a repeated start |
| I2C bus recovery | 15 | frees a bus left stuck by a crash |
| WS2812 LEDs | 13 | added after the freeze |
| 1-Wire READ ROM | 41 | added after the freeze |

This is the heart of the WS2812 program. A tick is a third of a bit:

```
bits:   set@ p0, 1        ; always high for the first third
        out@ p0, msb      ; the data decides the middle third
        set@ p0, 0        ; always low for the last third
        jmp x--, bits
```

I2C read fills the program memory exactly, so 64 instructions is a real limit.

## Three ideas behind it

### 1. Evidence taken at the pins

The chip never asks the program what it did. "Not executed" means the pin registers did not change, and that holds for **any** program. We proved it with the engine replaced by arbitrary inputs, which covers malicious programs too.

We looked for a chip that does this on programmable pins and did not find one. That was a limited search, not a claim to be first. The closest work is listed in the [README](../README.md#what-is-new-and-what-is-not).

### 2. Not believing "done"

A program can reach its end without doing the job. The host makes two checks before it believes one:

- **Does the pin count fit?** The host works out from the protocol and the payload how many pin changes a correct job makes, and compares that with the hardware's count. It never looks at the program, so a wrong program cannot supply its own alibi.
- **Was the program approved?** Each program is first tried in simulation against models that decode the wires. Only then is its fingerprint trusted.

We tested this by breaking our own programs in every way that changes one bit, removes one instruction, swaps two neighbours, or ends early:

| | Broken programs | Runs that said "done" but were wrong | Caught by the pin count | Believed, with approval |
|---|---|---|---|---|
| SPI, I2C, UART | 2,366 | 1,476 | 90% | **0** |
| WS2812, 1-Wire | 1,016 | 1,036 | 65% | **0** |

The second row shows why both checks exist. WS2812 and 1-Wire send the same number of pulses whatever the data is, so counting them says little. ([Experiment](lies.md))

### 3. Noticing that the chip forgot

A power loss erases the receipts. The chip then says it never saw the job, which looks just like "safe to send". The chip has no permanent memory to warn anyone with.

So the hosts keep a shared log. Each takeover is written down first, with a random owner number. If the log does not lead unbroken from the job to the present, the chip may have been reset and the job is uncertain. The log also covers a reset in the middle of a takeover.

This began as a sentence in our own specification, saying that several takeovers could hide a reset. When we tested that sentence, a finished job came back as "safe to send". ([Rules](receipt.md#noticing-a-reset))

## How we checked it

| Method | What it covers |
|---|---|
| **Proof** | Receipts are honest and kept, no job number starts twice, a replaced host stays out, contexts never share a pin. For runs of any length and any program |
| **Broken on purpose** | Eight versions of the chip, each with one rule removed. All eight fail the proofs, as they should |
| **Interrupted at every clock** | 76,792 crash points in four protocols, with a backup recovering each time. No wrong receipt, no job lost or done twice. In 1,672 of them the receipt asked for a person, because the device erases data when it is read |
| **Pin-level tests** | 22, on the Verilog and again on the final gates |
| **Official layout flow** | Circuit match, design rules and precheck all clean |

### What the checks caught

The mistakes taught us more than the passes. Four of them:

- **A proof that proved nothing.** An early version passed because a stray assumption held the chip in reset. We noticed when the deliberately broken versions passed too.
- **A counter that wrapped.** After 16 takeovers, a replaced host was let back in.
- **Recovery in the wrong order.** Freeing a stuck I2C bus can complete a half-finished write, so checking the device first gives the wrong answer. The crash experiment found it.
- **A layout check that never finished.** Our machine ran out of memory and killed the design-rule check. The flow read the empty report as "0 errors". We found it in the system log and ran the check again to the end.

The full list is in [verification.md](verification.md).

## The layout

The official Tiny Tapeout flow gave the same netlist on GitHub and on our machine: 8x4 tiles, 68% full, 40 MHz with 9.4 ns to spare in the slowest corner. Some signals exceed the library's advisory limits for slow edges and load. They are listed in [layout.md](layout.md).

## What we do not claim

- **Nothing has run on an FPGA or in silicon.** Everything here is simulation, proof and layout analysis.
- **The chip sees its own pins, not the device.** It cannot know whether a motor turned.
- **Approval is evidence, not proof.** The device models are simple. UART receive and I2C recovery have none yet, so their "done" still means "check the device".
- **The exact pin count is tested, not proved.** What is proved is whether it is zero, which decides between "not executed" and "uncertain".
- **The programs and the engine's instructions are tested, not proved.**

## Try it

```sh
sudo apt-get install iverilog verilator
pip install -r test/requirements.txt yowasp-yosys z3-solver
make -C test                        # 22 pin-level tests
./formal/run.sh                     # proofs, and the eight broken versions
./experiments/run_crash.sh 97       # a quick crash sweep; 1 instead of 97 tries every clock
python3 experiments/run_lies.py     # broken programs that say "done"
```

To add a protocol, write a program ([instructions](isa.md)), describe its ideal waveform in `host/contracts.py`, and give `host/approve.py` a device model to try it against.

## How AI was used

Claude (Anthropic) wrote most of the Verilog, tools, programs, proofs and documents here, under VolnLabs' direction. That is part of why the checks are built the way they are: broken versions that must fail, device models that share no code with the chip, and results that anyone can rerun.
