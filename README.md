# AxiomIO

**A programmable I/O chip that tells the truth about interrupted commands.**

An entry for the [Jane Street protocol emulator ASIC competition](https://blog.janestreet.com/protocol-emulator-asic-competition/), on IHP 130 nm CMOS5L through Tiny Tapeout. By VolnLabs.

A robot's computer sends "move 10 cm" and crashes. A backup takes over. Did the command go out? Send it again and the robot may move twice. Don't, and it may never move.

A chip that runs replaceable programs makes this harder. The program may be new, untested, or written by an AI, so its own word is not enough. AxiomIO splits every transaction in two:

- **Untrusted:** a small program that drives the pins. It can speak any protocol that fits, including ones invented after the chip was made.
- **Trusted:** fixed logic at the pin registers that counts what really happened and writes a receipt.

Load any protocol you like, even a buggy one, and the receipt is still true.

**New here? Read the [write-up](docs/writeup.md).** It tells the whole story in about ten minutes.

| Receipt | What the hardware saw | What to do |
|---|---|---|
| done | the program reported the end | compare the pin count with the expected one, then do not resend |
| not executed | no pin changed | safe to resend |
| uncertain | stopped after pins had moved | check the device first |

## Results

| | |
|---|---|
| Interrupted at every clock | 76,792 crash points in 4 protocols, with a backup recovering each time. No wrong receipt, and no job lost or done twice ([experiment](docs/experiment.md)) |
| Proved for runs of any length | Receipts are honest and are kept, no number starts twice, a replaced host stays out, contexts never share a pin ([verification](docs/verification.md)) |
| Broken on purpose | 8 of 8 weakened versions are caught |
| Programs that wrongly say "done" | The pin count alone caught 90% of 1,476 such runs, from 2,366 broken programs. With programs tried in simulation before they are trusted, none got through, nor any of 1,036 more from the two protocols added later. No false alarms on the unbroken ones ([experiment](docs/lies.md)) |
| Protocols | UART transmit and receive, SPI, I2C write and read. **Added after the RTL freeze with no hardware change:** WS2812 and 1-Wire |
| Layout | The official Tiny Tapeout flow passes: LVS, design rules and precheck are clean. 8x4 tiles, 68% full, 40 MHz met at three corners with 9.4 ns to spare ([details](docs/layout.md)) |
| Gate level | All 22 pin-level tests also pass on the final netlist, without wire delays |

Everything here is simulation, proof and layout analysis. Nothing has run on an FPGA or in silicon yet.

## What is new, and what is not

Refusing repeated commands, counting bytes, watchdogs, safe program swaps and fencing off an old host all exist already, some of them in other entries. We looked for a chip that combines them into a truthful, hardware-observed outcome for a cut-off transaction on programmable pins, and did not find one. That is a limited search, not a claim to be first.

The fencing rule comes from our earlier paper, "When the Shield Is Not the Actuator", which bounds how long a replaced AI controller can keep affecting a motor. This chip covers the other half: what its last command did. Closest related work: shadow drivers (Swift et al., OSDI 2004), EaseIO, and WADJET (arXiv:2611.33406).

## Try it

```sh
sudo apt-get install iverilog verilator
pip install -r test/requirements.txt yowasp-yosys z3-solver
make -C test                        # pin-level tests, about three minutes
./formal/run.sh                     # proofs and broken versions, about two minutes
./experiments/run_crash.sh 97       # quick crash sweep
./experiments/run_crash.sh 1        # every clock
python3 experiments/run_lies.py     # programs that wrongly say done, about a minute
python3 host/axasm.py firmware/spi_mode0.asm
python3 host/approve.py spi_mode0 firmware/spi_mode0.asm HALF=40   # approve a program and its settings
```

## Where things are

| Path | Contents |
|---|---|
| `src/axm_receipt.v` | the trusted part: admission, pin registers, receipts |
| `src/axm_engine.v` | the untrusted protocol engine |
| `src/axm_ctx.v` | one context: two program banks, engine, watchdog, receipts |
| `src/axm_host.v`, `src/project.v` | SPI port, takeover, top level |
| `firmware/`, `host/` | programs, assembler and Python host library |
| `host/contracts.py` | checks a "done" receipt against the protocol |
| `host/approve.py`, `host/approved.json` | tries a program in simulation before its "done" is trusted |
| `host/takeover_log.py` | shared log that reveals a chip reset |
| `docs/` | [write-up](docs/writeup.md), [receipt specification](docs/receipt.md), [instructions](docs/isa.md), [host interface](docs/host.md), [verification](docs/verification.md), [experiment](docs/experiment.md), [layout](docs/layout.md) |

## Use of AI

Claude (Anthropic) wrote most of the RTL, tools, firmware, proofs and documentation in this repository under VolnLabs' direction. Results come from the scripts here, which can be rerun.

Apache-2.0.
