# Programs and instructions

A program image is 4 configuration words and up to 64 instructions of 16 bits. The CRC-16 of the whole image is its fingerprint, and every receipt carries it.

Most instructions take 2 clocks plus any delay. `wait` and `@` instructions also take as long as they have to wait. There are no hidden stalls, so timing can be read from the listing.

## Directives

| Directive | Meaning |
|---|---|
| `.period N` | Clocks per tick, 1 to 65536 |
| `.watchdog N` | Stop the transaction after about N x 256 clocks. Default is the maximum, about 0.42 s at 40 MHz |
| `.own p0,p3` | Pins this image may drive. Two contexts can never own the same pin |
| `.safe p0=z p3=1` | Level of each owned pin when idle or stopped: `0`, `1`, or `z` (released) |
| `.define NAME v` | Constant. The assembler can override it |

## Instructions

`@` after `set`, `out`, `in` means "on the next tick". `[n]` adds n clocks, up to 31.

| Instruction | Action |
|---|---|
| `set p, 0\|1\|z` | Drive a pin or release it |
| `out p [,od] [,msb] [,par]` | Shift one bit out. `od` is open drain, `par` sends the parity bit |
| `in p [,msb]` | Sample one bit into the input shifter and into `b` |
| `wait p, 0\|1` | Wait for a level. The watchdog bounds it |
| `timer full\|half` | Restart the tick timer |
| `sync` | Wait for the next tick |
| `jmp [cond,] label` | `x--`, `y--` (jump if not zero, then decrement), `b`, `!b`, `txe`, `!txe`, `par`, `p0`..`p7` |
| `ld x\|y\|osr, n` | Load a constant |
| `pull x\|y\|osr` | Take the next payload byte. Taking one too many stops the program |
| `push` | Append the input shifter to the receipt |
| `mark` | Record that the point of no return has passed |
| `par 0\|1` | Preset parity |
| `dly n` | Wait n clocks, up to 255 |
| `end [code]` | Finish, with a result code from 0 to 15 |

Inputs are `p0`..`p7` and `i4`..`i7`. They pass through two flip-flops, so a program sees a pin about 2 clocks late.

An illegal instruction, running off the end, or touching a pin the image does not own stops the transaction and is recorded as the cause. If an `@` instruction arrives after its tick has already passed, the receipt's `late` flag is set: the edge was sent, but not on time.
