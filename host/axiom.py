"""AxiomIO host library. `xfer` sends 10 bytes over SPI mode 0 and returns the 10 bytes read."""
import secrets
from dataclasses import dataclass

NOP, READ, TAKE, LDB, LDW, COM, TXW, SUB, ACK, REV = range(10)
STATUS = ["OK", "BADFRAME", "FENCED", "BUSY", "STALE", "FULL", "BADIMG", "BADARG", "ORDER", "NOEPOCH"]
STATES = ["empty", "running", "done", "not executed", "uncertain"]
CAUSES = ["host", "watchdog", "illegal program", "foreign pin"]

def crc16(bs):
    c = 0xFFFF
    for b in bs:
        for k in range(7, -1, -1):
            c = ((c << 1) & 0xFFFF) ^ (0x1021 if ((c >> 15) ^ (b >> k)) & 1 else 0)
    return c

class AxiomError(Exception): pass

@dataclass
class Receipt:
    slot: int; state: str; marked: bool; late: bool; code: int; seq: int; tag: int; changes: int; data: bytes; nrx: int
    @property
    def cause(self): return CAUSES[self.code] if self.state in ("not executed", "uncertain") else None
    @property
    def advice(self):
        """From the state alone. For a "done" receipt prefer contracts.check, which also weighs the evidence."""
        return {"done": "do not resend", "not executed": "safe to resend", "uncertain": "check the device first"}.get(self.state, "wait")

class Axiom:
    """One host. Create a second object on the same link to model a backup.

    log: the TakeoverLog shared by all hosts. Without it, only the host that sent a job can judge it.
    owner: leave it out. Each takeover then uses a new random owner, which the reset check relies on."""
    def __init__(self, xfer, owner=None, log=None):
        self.xfer, self.fixed, self.log = xfer, owner, log
        self.owner, self.epoch, self.sent = owner or 0, 0, set()

    def frame(self, op, addr=0, data=0, epoch=None):
        e = self.epoch if epoch is None else epoch
        b = bytes([op]) + e.to_bytes(2, "big") + bytes([addr]) + (data & 0xFFFFFFFF).to_bytes(4, "big")
        return b + crc16(b).to_bytes(2, "big")

    async def cmd(self, op, addr=0, data=0, epoch=None):
        """Send a command, then fetch its reply. Safe to repeat: no command acts twice."""
        for _ in range(4):
            await self.xfer(self.frame(op, addr, data, epoch))
            for _ in range(4):
                r = await self.xfer(self.frame(NOP))
                if crc16(r) == 0: break
            else: continue
            if r[0] & 15 == 1: continue                                     # request arrived damaged
            if r[0] >> 4 != op or r[3] != addr: continue
            return STATUS[r[0] & 15], int.from_bytes(r[4:8], "big"), int.from_bytes(r[1:3], "big")
        raise AxiomError("no valid reply")

    async def must(self, *a, **k):
        s, d, _ = await self.cmd(*a, **k)
        if s != "OK": raise AxiomError(f"{a}: {s}")
        return d
    async def read(self, addr): return await self.must(READ, addr)

    async def takeover(self):
        """Become the only host. Do this BEFORE reading receipts, or a late command can make them stale."""
        self.owner = self.fixed or 1 + secrets.randbelow(0xFFFF)
        for _ in range(8):
            v = await self.read(1)
            if self.log is not None and v & 0xFFFF != 0xFFFF:                   # before the takeover, never after
                self.log.append((v >> 16, v & 0xFFFF), (self.owner, (v & 0xFFFF) + 1))
            s, _, e = await self.cmd(TAKE, 0, self.owner, epoch=v & 0xFFFF)
            v2 = await self.read(1)
            if v2 >> 16 == self.owner and v2 & 0xFFFF == (v + 1) & 0xFFFF:
                self.epoch = v2 & 0xFFFF; self.sent.clear(); return self.epoch
            if s == "NOEPOCH": break
        raise AxiomError("takeover failed")

    async def load(self, ctx, img):
        c = ctx << 7
        await self.must(LDB, c)
        i = 0
        while i < len(img.words):
            s, ptr, _ = await self.cmd(LDW, c | i, img.words[i])
            if s == "OK": i += 1
            elif s == "ORDER" and ptr == i + 1: i += 1                      # our earlier copy got through
            else: raise AxiomError(f"load: {s}")
        s, _, _ = await self.cmd(COM, c, img.tag)
        if s != "OK":                                                       # the first copy may have worked
            if (await self.read(c | 3)) >> 16 != img.tag: raise AxiomError(f"commit: {s}")

    async def status(self, ctx):
        v = await self.read(ctx << 7 | 2)
        return dict(run=bool(v >> 31), image=bool(v >> 30 & 1), wp=v >> 28 & 3,
                    states=[STATES[v >> (16 + 3 * i) & 7] for i in range(4)], last=v & 0xFFFF)

    async def submit(self, ctx, payload=b"", seq=None):
        c = ctx << 7
        if seq is None: seq = (await self.status(ctx))["last"] + 1
        pad = payload + bytes(-len(payload) % 4)
        for o in range(0, len(pad), 4): await self.must(TXW, c | o // 4, int.from_bytes(pad[o:o + 4], "little"))
        self.sent.add((ctx, seq))
        s, _, _ = await self.cmd(SUB, c, len(payload) << 16 | seq)
        return s, seq

    async def receipt(self, ctx, slot):
        a = ctx << 7 | 0x40 | slot << 2
        h, l, d1, d0 = [await self.read(a + k) for k in range(4)]
        n = h >> 19 & 15
        return Receipt(slot, STATES[h >> 29], bool(h >> 28 & 1), bool(h >> 27 & 1), h >> 23 & 15, h & 0xFFFF, l >> 16, l & 0xFFFF,
                       (d1 << 32 | d0).to_bytes(8, "big")[8 - min(n, 8):], n)

    async def receipts(self, ctx):
        st = (await self.status(ctx))["states"]
        return [await self.receipt(ctx, i) for i, s in enumerate(st) if s != "empty"]
    async def ack(self, ctx, r): return (await self.cmd(ACK, ctx << 7 | r.slot, r.seq))[0]
    async def revoke(self, ctx, seq): return (await self.cmd(REV, ctx << 7, seq))[0]

    def job(self, seq, payload, contract=None, tag=None):
        """The record to save where a backup can read it, BEFORE submit()."""
        from contracts import Job
        return Job(seq, payload, contract, tag, self.epoch, self.owner)

    def _same_chip_life(self, ctx, job):
        """True only if the chip cannot have been reset since `job` was sent."""
        start, now = (job.owner, job.epoch), (self.owner, self.epoch)
        if not job.owner or not job.epoch: return False
        if self.log is not None: return self.log.unbroken(start, now)
        return start == now and (ctx, job.seq) in self.sent

    async def outcome(self, ctx, job, approved=None):
        """What became of `job`? Call it after takeover(). Returns a contracts.Verdict.
        approved: fingerprints to trust, by default those in host/approved.json."""
        from contracts import Verdict, check, SEND, DONT, LOOK
        if await self.read(1) != (self.owner << 16 | self.epoch):
            return Verdict("n/a", LOOK, ["this host is not in charge, or the chip was reset"])
        # A reset restarts the counters, so an old job would look "never accepted".
        if not self._same_chip_life(ctx, job):
            return Verdict("n/a", LOOK, ["the chip may have been reset since this job was sent"])
        st = await self.status(ctx)
        rs = await self.receipts(ctx)
        # The answers above are only worth something if the chip was not reset while we were asking.
        if await self.read(1) != (self.owner << 16 | self.epoch) or not self._same_chip_life(ctx, job):
            return Verdict("n/a", LOOK, ["the chip was reset or taken over during the check"])
        if st["last"] < job.seq: return Verdict("n/a", SEND, ["never accepted"])
        for r in rs:
            if r.seq == job.seq: return check(r, job, approved)
        # Accepted, but its receipt has been acknowledged: some host has already dealt with it.
        return Verdict("n/a", DONT, ["already acknowledged"])

    async def wait(self, ctx, seq, tries=2000):
        for _ in range(tries):
            if not (await self.status(ctx))["run"]:
                for r in await self.receipts(ctx):
                    if r.seq == seq: return r
                raise AxiomError("receipt missing")
        raise AxiomError("still running")
