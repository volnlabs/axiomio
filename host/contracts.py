"""Host-side check of a "done" receipt.

"Done" is the firmware's word. The pin-change count is the hardware's. A contract is a third opinion:
it says, from the PROTOCOL and the payload alone, how many times a correct program changes its pins.
It never looks at the program image, so a wrong program cannot supply its own alibi.

A match is evidence, not proof: see docs/receipt.md, "What the check cannot see".
"""
import functools, json, pathlib
from dataclasses import dataclass, field

class Wire:
    """Draws the ideal waveform and counts changes. A level that does not change is not counted."""
    def __init__(self, **idle): self.v, self.n = dict(idle), 0
    def __call__(self, pin, level):
        if self.v[pin] != level: self.v[pin] = level; self.n += 1

def _bits(byte, msb=True): return [byte >> (7 - i if msb else i) & 1 for i in range(8)]

# Each contract returns {result code: (allowed pin-change counts, bytes the receipt should hold)}.

def uart_tx(p):
    w = Wire(tx=1)
    for b in p:
        w("tx", 1); w("tx", 0)
        for v in _bits(b, msb=False): w("tx", v)
    w("tx", 1)
    return {0: ({w.n}, 0)}

def spi_mode0(p):
    w = Wire(sck=0, mosi=0, cs=1); w("cs", 0)
    for b in p:
        for v in _bits(b): w("mosi", v); w("sck", 1); w("sck", 0)
    w("cs", 1)
    return {0: ({w.n}, len(p))}

def _i2c_start(w): w("scl", "z"); w("sda", 0); w("scl", 0)
def _i2c_stop(w): w("sda", 0); w("scl", "z"); w("sda", "z")
def _i2c_send(w, b):
    for v in _bits(b): w("sda", "z" if v else 0); w("scl", "z"); w("scl", 0)
    w("sda", "z"); w("scl", "z"); w("scl", 0)

def i2c_write(p):
    refused = set()
    for k in range(1, len(p) + 1):                    # the device refuses byte k
        w = Wire(scl="z", sda="z"); _i2c_start(w)
        for b in p[:k]: _i2c_send(w, b)
        _i2c_stop(w); refused.add(w.n)
    return {0: ({w.n}, 0), 1: (refused, 0)}           # the last one is also the full transfer

def i2c_read(count):
    """count: bytes to read. Payload is address (W), register, address (R)."""
    def c(p):
        refused = set()
        w = Wire(scl="z", sda="z"); _i2c_start(w)
        for k, b in enumerate(p):
            if k == 2: _i2c_start(w)
            _i2c_send(w, b)
            q = Wire(**w.v); q.n = w.n; _i2c_stop(q); refused.add(q.n)
        for k in range(count):
            for _ in range(8): w("scl", "z"); w("scl", 0)
            if k < count - 1: w("sda", 0)             # acknowledge all but the last byte
            w("scl", "z"); w("scl", 0); w("sda", "z")
        _i2c_stop(w)
        return {0: ({w.n}, count), 1: (refused, 0)}
    return c

def i2c_recover(p): return {0: ({2 * k for k in range(1, 11)}, 0), 1: ({19}, 0)}

def ws2812(p):
    w = Wire(d=0)
    for b in p:
        for v in _bits(b): w("d", 1); w("d", v); w("d", 0)
    return {0: ({w.n}, 0)}

def onewire_read_rom(p):                              # every slot is one low pulse, whatever the bit
    return {0: ({2 * (1 + 8 * len(p))}, len(p) - 1), 1: ({2}, 0)}

def uart_rx(p): return {0: ({0}, 1), 1: ({0}, 1)}     # drives nothing, so the count is no evidence

@dataclass
class Job:
    """What the host meant to happen. Store it where the backup can read it BEFORE submitting."""
    seq: int
    payload: bytes
    contract: object = None
    tag: int = None                                   # fingerprint of the approved program image
    epoch: int = None                                 # epoch and owner the submitting host held. Together with
    owner: int = None                                 # the takeover log they reveal a chip reset

@dataclass
class Verdict:
    finding: str                                      # supported | contradicted | unchecked | unapproved | n/a
    action: str
    reasons: list = field(default_factory=list)

DONT, SEND, LOOK, WAIT = "do not resend", "safe to send", "check the device first", "wait"

@functools.cache
def approved_programs():
    """Fingerprints that passed host/approve.py."""
    f = pathlib.Path(__file__).with_name("approved.json")
    return frozenset(int(t, 16) for t in json.loads(f.read_text())) if f.exists() else frozenset()

def check(r, job, approved=None):
    """Turn a receipt into one action. Doubt always lowers a "done" to "check the device"; it never allows a resend.
    A "done" counts only from a program that was approved, and only if the job names that program."""
    v = evidence(r, job)
    if r.state != "done" or v.action != DONT: return v
    if job.tag is None: return Verdict("unapproved", LOOK, ["the job does not say which program it expected"])
    if job.tag not in (approved_programs() if approved is None else approved):
        return Verdict("unapproved", LOOK, [f"program {job.tag:04x} has not passed host/approve.py"])
    return v

def evidence(r, job):
    """The receipt against the protocol alone, without asking whether the program was approved. Use check()."""
    if r.state == "not executed": return Verdict("n/a", SEND, ["no owned pin changed"])
    if r.state == "uncertain": return Verdict("n/a", LOOK, [f"stopped after {r.changes} pin changes"])
    if r.state != "done": return Verdict("n/a", WAIT)
    bad = []
    if r.seq != job.seq: raise ValueError("receipt is for another job")
    if job.tag is not None and r.tag != job.tag: bad.append(f"ran program {r.tag:04x}, expected {job.tag:04x}")
    if r.late: bad.append("a signal was sent late")
    if job.contract is None:
        return Verdict("contradicted", LOOK, bad) if bad else Verdict("unchecked", LOOK, ["no contract: only the program says it finished"])
    allowed = job.contract(job.payload)
    if r.code not in allowed: bad.append(f"unknown result code {r.code}")
    else:
        counts, nrx = allowed[r.code]
        if r.changes == 0xFFFF: bad.append("pin-change counter is full")
        elif r.changes not in counts: bad.append(f"{r.changes} pin changes, expected {' or '.join(map(str, sorted(counts)))}")
        if r.nrx != min(nrx, 15): bad.append(f"{r.nrx} bytes received, expected {nrx}")
    if bad: return Verdict("contradicted", LOOK, bad)
    if r.code: return Verdict("unchecked" if r.changes == 0 else "supported", LOOK, [f"the program reported problem {r.code}"])
    if r.changes == 0: return Verdict("unchecked", DONT, ["input only: the count is no evidence"])
    return Verdict("supported", DONT, [f"{r.changes} pin changes, as expected"])
