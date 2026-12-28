## How it works

AxiomIO runs small protocol programs on its pins. Two contexts run side by side, each with its own program, pins and timing. A new program is loaded over SPI while the old one keeps working, and takes over between transactions.

Every transaction leaves a receipt. A fixed part of the chip, which programs cannot influence, watches the pin registers and counts changes. If a transaction is cut short by a crash, a stop or a stuck program, the receipt says whether anything left the chip:

- **done:** do not send again
- **not executed:** no pin changed, so sending again is safe
- **uncertain:** pins had moved, so check the device first

A backup host takes over with one command. From then on the chip refuses the old host, then the backup reads the receipts and finishes the job.

Instructions are described in [isa.md](isa.md) and the host interface in [host.md](host.md).

## How to test

1. Tie `ui[3]` low. Clock the chip at 40 MHz and pulse reset.
2. Connect an SPI host in mode 0 to `ui[0]` (SCK), `ui[1]` (MOSI), `ui[2]` (CS_N) and `uo[0]` (MISO).
3. Read address 0. The answer is `AXM1`.
4. With the Python library in `host/`: take over, load `firmware/uart_tx.asm`, submit `b"hi"`, and watch `uio[0]` at 115200 baud.
5. To see recovery, stop the host during a transfer, connect a second one, take over and read the receipt.

If the demo board's own controller also provides the clock, use a separate SPI host for step 5. Crashing the board controller could stop the chip's clock.

## External hardware

An SPI host. I2C and 1-Wire need pull-up resistors. A logic analyser helps.
