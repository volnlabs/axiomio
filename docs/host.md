# Host interface

SPI mode 0, 10-byte frames, most significant bit first. Keep SCK at clk/16 or slower (clk/8 is the simulated limit).

| Byte | Request | Reply (to the previous command) |
|---|---|---|
| 0 | command | command in the high 4 bits, status in the low 4 |
| 1-2 | epoch | current epoch |
| 3 | address | address |
| 4-7 | data | data |
| 8-9 | CRC-16 (0x1021, start 0xFFFF) | CRC-16 |

A damaged or short frame does nothing. `NOP` does not change the reply, so a damaged reply can be read again. No command has a second effect if it is repeated.

| Code | Command | Address | Data |
|---|---|---|---|
| 0 | NOP | | |
| 1 | READ | see below | |
| 2 | TAKEOVER | | owner id. The epoch field must match the current epoch |
| 3 | LOAD_BEGIN | context | |
| 4 | LOAD_WORD | context + index | 16-bit word, in order |
| 5 | COMMIT | context | expected CRC |
| 6 | WRITE_PAYLOAD | context + word 0-3 | 4 bytes, first byte lowest |
| 7 | SUBMIT | context | length << 16 + sequence number |
| 8 | ACK | context + slot | sequence number |
| 9 | REVOKE | context | sequence number |

"Context" is bit 7 of the address. Every command that changes something needs the current epoch.

Status: 0 OK, 1 damaged frame, 2 fenced (old epoch), 3 busy, 4 stale number, 5 journal full, 6 image refused, 7 bad argument or no image, 8 load out of order, 9 epochs used up.

| Read address | Value |
|---|---|
| 0x00 | `AXM1` |
| 0x01 | owner, epoch |
| 0x02 + context | running, image present, next slot, 4 receipt states, last sequence number |
| 0x03 + context | image fingerprint, length, load position |
| 0x04 + context | owned pins |
| 0x40 + context + 4 x slot | state (3), marked, late, code or cause (4), bytes received (4), 0 (3), sequence number (16) |
| +1 | image fingerprint, pin changes |
| +2, +3 | last 8 bytes received |

## Recovery, in this order

[receipt.md](receipt.md) defines what each answer means. `Axiom.outcome()` does step 2 and the checks on "done" for you.

1. **Take over.** Until you do, a late command from the old host can change what you read. Log the takeover first. If the log does not connect the job to the current owner and epoch, the chip may have been reset: treat the job as uncertain.
2. **Read the receipt** for the job's number.
3. **Free the bus** if the receipt is uncertain and the protocol needs it (`firmware/i2c_recover.asm`).
4. **Check the device**, only after step 3. Freeing an I2C bus can complete a half-finished write. The crash experiment caught us doing these two in the wrong order.
5. **Resend or not**, then acknowledge the receipt.
