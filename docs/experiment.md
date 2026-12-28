# The crash experiment

`experiments/run_crash.sh` simulates the chip through its pins (Verilator). For each protocol it runs one job, then repeats it with an interruption at **every single clock**:

- **host_dies:** the first host stops at clock t, possibly halfway through a frame. A backup takes over. Later the dead host wakes up and tries to continue.
- **cut_off:** the stop pin ends the transaction at clock t. A backup recovers.

A separate monitor counts changes on the package pins, and a device model counts completed effects. A point is wrong if the receipt disagrees with the monitor, the revived host gets anything through, or the job does not end up done exactly once.

| Case | Crash points | Wrong | Always resend: duplicated / lost | Never resend: lost | Following the receipt |
|---|---|---|---|---|---|
| i2c_read_once-cut_off | 10,592 | 0 | 9,205 / 138 | 1,315 | 8,920 right, 1,672 flagged |
| i2c_read_once-host_dies | 10,592 | 0 | 8,623 / 0 | 1,969 | 10,592 right |
| i2c_write-cut_off | 9,268 | 0 | 7,999 / 138 | 1,269 | 9,268 right |
| i2c_write-host_dies | 9,268 | 0 | 7,299 / 0 | 1,969 | 9,268 right |
| spi-cut_off | 9,268 | 0 | 9,005 / 0 | 263 | 9,268 right |
| spi-host_dies | 9,268 | 0 | 7,299 / 0 | 1,969 | 9,268 right |
| uart-cut_off | 9,268 | 0 | 9,181 / 0 | 87 | 9,268 right |
| uart-host_dies | 9,268 | 0 | 7,299 / 0 | 1,969 | 9,268 right |

Duplicated and lost are what a backup gets if it ignores the receipt and always resends, or never does.

**A fairer comparison.** A chip that only recognises repeated messages, as some other entries do, also handles every host_dies case, because the message was either accepted or not. It has no answer in the cut_off cases. Assuming an accepted command took effect would lose the job in about 2,900 of those 38,396 cases. That gap is what the receipt adds.

**Flagged** means the receipt was uncertain and the device erases data when read, so no automatic choice is safe. The chip says so instead of guessing.

**Limits.** The devices are simple models. Bit rates are raised to keep runs short. Recovery from an uncertain receipt assumes the backup can ask the device whether the job took effect.
