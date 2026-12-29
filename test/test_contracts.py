# SPDX-License-Identifier: Apache-2.0
"""The host-side check against the real chip: right for honest programs, and it catches ones that lie."""
import json, random, tempfile
import cocotb
from cocotb.triggers import ClockCycles
from test import ROOT, Axiom, I2cDev, SpiDev, boot, image      # also puts host/ on the path
import contracts as C
from axasm import assemble
from axiom import TAKE
from takeover_log import TakeoverLog
from test_late import Rom

async def go(b, h, img, contract, payload, ctx=0):
    s, q = await h.submit(ctx, payload); assert s == "OK", s
    r = await h.wait(ctx, q); v = C.check(r, C.Job(q, payload, contract, img.tag), approved={img.tag})
    assert await h.ack(ctx, r) == "OK"
    return r, v

@cocotb.test()
async def honest_programs_pass(dut):
    b, h = await boot(dut); rnd = random.Random(1)
    for name, d, con, sizes in (("uart_tx", dict(div=30), C.uart_tx, (1, 3)), ("spi_mode0", dict(half=16), C.spi_mode0, (1, 5, 16)),
                                ("ws2812", {}, C.ws2812, (3,))):
        img = image(name, **d); await h.load(0, img)
        for n in sizes:
            for p in (bytes(n), b"\xFF" * n, rnd.randbytes(n)):
                r, v = await go(b, h, img, con, p); assert v.finding == "supported" and v.action == C.DONT, (name, p, r, v)
    dev = I2cDev(b, stretch=30); img = image("i2c_write", q=20); await h.load(0, img)
    for p in (b"\xA0\x05", b"\xA0\x05\x77\x88", b"\xA0\x05\xFF\x00\x5A"):
        r, v = await go(b, h, img, C.i2c_write, p); assert r.code == 0 and v.finding == "supported" and v.action == C.DONT, (p, r, v)
    r, v = await go(b, h, img, C.i2c_write, b"\x42\x00\x11")                  # nobody at this address
    assert r.code == 1 and v.finding == "supported" and v.action == C.LOOK, (r, v)
    for n in (1, 3):
        img = image("i2c_read", q=20, count=n - 1); await h.load(0, img)
        r, v = await go(b, h, img, C.i2c_read(n), b"\xA0\x05\xA1"); assert r.code == 0 and v.action == C.DONT, (r, v)
    r, v = await go(b, h, img, C.i2c_read(3), b"\x42\x05\x43"); assert r.code == 1 and v.finding == "supported", (r, v)
    img = image("i2c_recover", q=20); await h.load(0, img)
    r, v = await go(b, h, img, C.i2c_recover, b""); assert v.action == C.DONT, (r, v)

@cocotb.test()
async def honest_onewire(dut):
    b, h = await boot(dut); img = image("onewire_read_rom"); await h.load(0, img)
    r, v = await go(b, h, img, C.onewire_read_rom, b"\x33" + bytes(8))        # nobody answers
    assert r.code == 1 and v.finding == "supported" and v.action == C.LOOK, (r, v)
    Rom(b, bytes([0x28, 0xFF, 0x64, 0x1E, 0x81, 0x16, 0x03, 0x9C]))
    r, v = await go(b, h, img, C.onewire_read_rom, b"\x33" + bytes(8)); assert r.code == 0 and v.action == C.DONT, (r, v)

@cocotb.test()
async def liars_are_caught(dut):
    """Programs that report success without doing the job."""
    b, h = await boot(dut); dev = SpiDev(b); p = b"\xA5\x5A"
    src = open(ROOT / "firmware" / "spi_mode0.asm").read()
    own = ".own p0,p1,p3\n.safe p0=0 p1=0 p3=1\n"
    for why, s in (("does nothing", own + " end"), ("only selects the device", own + " set p3, 0\n set p3, 1\n end"),
                   ("stops after one byte", src.replace("jmp !txe, next", "jmp always, fin").replace("        sync\n", "fin:    sync\n"))):
        dev.frames.clear(); img = assemble(s); await h.load(0, img)
        r, v = await go(b, h, img, C.spi_mode0, p)
        assert r.state == "done" and r.code == 0 and dev.frames != [p], (why, r)
        assert v.finding == "contradicted" and v.action == C.LOOK, (why, v)
    # The limit: least significant bit first is wrong, but moves the pins just as often for this payload.
    dev.frames.clear(); img = assemble(src.replace("out p1, msb", "out p1")); await h.load(0, img)
    r, v = await go(b, h, img, C.spi_mode0, b"\x34"); assert dev.frames == [b"\x2C"], dev.frames
    assert v.finding == "supported", v                                        # fooled: the count alone cannot see this
    ok = image("spi_mode0"); v2 = C.check(r, C.Job(r.seq, b"\x34", C.spi_mode0, ok.tag))
    assert v2.finding == "contradicted", v2                                   # the fingerprint tells them apart
    v3 = C.check(r, C.Job(r.seq, b"\x34", C.spi_mode0, img.tag)); assert v3.finding == "unapproved" and v3.action == C.LOOK, v3
    v4 = C.check(r, C.Job(r.seq, b"\x34", C.spi_mode0)); assert v4.finding == "unapproved" and v4.action == C.LOOK, v4

@cocotb.test()
async def approvals_are_current(dut):
    """Every listed fingerprint still belongs to its program. If this fails, run host/approve.py --recheck."""
    known = json.loads((ROOT / "host" / "approved.json").read_text()); assert {e["protocol"] for e in known.values()} >= {"spi_mode0", "i2c_write", "i2c_read", "uart_tx", "ws2812", "onewire_read_rom"}
    for tag, e in known.items():
        assert f"{assemble((ROOT / e['program']).read_text(), e['settings']).tag:04x}" == tag, e

async def host(b, log, **k):
    h = Axiom(b.xfer, log=log, **k); await h.takeover(); return h

async def reset(dut):
    dut.rst_n.value = 0; await ClockCycles(dut.clk, 10); dut.rst_n.value = 1; await ClockCycles(dut.clk, 10)

async def one_job(dut, log, **k):
    """A host sends one SPI job and it finishes."""
    b, _ = await boot(dut); dev = SpiDev(b); h = await host(b, log, **k); img = image("spi_mode0"); await h.load(0, img)
    j = h.job(1, b"\x12\x34", C.spi_mode0, img.tag); await h.submit(0, j.payload, seq=1); await h.wait(0, 1); assert dev.frames == [j.payload]
    return b, h, j

@cocotb.test()
async def backup_asks_what_happened(dut):
    log = TakeoverLog(); b, h, j1 = await one_job(dut, log); j2 = h.job(2, j1.payload, C.spi_mode0, j1.tag)
    v = await h.outcome(0, j1); assert v.action == C.DONT, v                  # the first host may ask too
    k = await host(b, log); assert k.owner != h.owner; r = await k.wait(0, 1)
    v = await k.outcome(0, j1); assert v.action == C.DONT and v.finding == "supported", v
    v = await k.outcome(0, j2); assert v.action == C.SEND and v.reasons == ["never accepted"], v
    v = await k.outcome(0, j1, approved=()); assert v.action == C.LOOK and v.finding == "unapproved", v
    await k.ack(0, r); v = await k.outcome(0, j1); assert v.action == C.DONT and v.reasons == ["already acknowledged"], v
    v = await h.outcome(0, j1); assert v.action == C.LOOK, v                  # the replaced host gets no answer to act on
    for _ in range(3): k = await host(b, log)
    v = await k.outcome(0, j2); assert v.action == C.SEND, v                  # many takeovers without a reset are fine
    n = await host(b, None); v = await n.outcome(0, j2); assert v.action == C.LOOK, v     # no log, no promise
    k = await host(b, log); v = await k.outcome(0, j2); assert v.action == C.LOOK, v      # an unlogged takeover breaks the chain

@cocotb.test()
async def reset_is_not_never_accepted(dut):
    """Power loss erases the receipts. The job ran, so "safe to send" would be a lie, however many takeovers follow."""
    log = TakeoverLog(); b, h, job = await one_job(dut, log)
    await reset(dut); v = await h.outcome(0, job); assert v.action == C.LOOK, v           # the same host
    for n in (1, 2, 3, 5):
        await reset(dut)
        for _ in range(n): k = await host(b, log)
        assert k.epoch == n and (await k.status(0))["last"] == 0
        v = await k.outcome(0, job); assert v.action == C.LOOK, (n, v)

@cocotb.test()
async def reset_with_fixed_owners(dut):
    """Owner and epoch repeat exactly after the reset. The logged fresh start still gives it away."""
    log = TakeoverLog(); b, h, job = await one_job(dut, log, owner=0xC); await reset(dut)
    while True:
        k = await host(b, log, owner=0xC)
        if k.epoch == job.epoch: break
    assert (k.owner, k.epoch) == (job.owner, job.epoch)
    v = await k.outcome(0, job); assert v.action == C.LOOK, v
    v = await h.outcome(0, job); assert v.action == C.LOOK, v                 # the first host cannot tell from the chip either

@cocotb.test()
async def reset_during_a_takeover(dut):
    """A host reads the epoch and stalls. The chip is reset and taken over up to that same epoch, then the host goes on."""
    log = TakeoverLog(); b, h, job = await one_job(dut, log); k = Axiom(b.xfer, log=log); real = b.xfer; done = []
    async def stalled(f):
        if f[0] == TAKE and not done:
            done.append(1); await reset(dut)
            for _ in range(job.epoch): o = await host(b, log)
            assert o.epoch == job.epoch
        return await real(f)
    k.xfer = stalled; await k.takeover(); assert done and k.epoch == job.epoch + 1        # the chip let it through
    v = await k.outcome(0, job); assert v.action == C.LOOK, v

@cocotb.test()
async def reset_during_the_check(dut):
    """The chip is reset after the host has made sure that it is in charge."""
    log = TakeoverLog(); b, h, job = await one_job(dut, log); k = await host(b, log); real = k.read
    for others in (0, k.epoch):
        n = []
        async def read(a):
            n.append(a)
            if len(n) == 2:                                                   # the first read asked who is in charge
                await reset(dut)
                for _ in range(others): await host(b, log)
            return await real(a)
        k.read = read; v = await k.outcome(0, job); assert v.action == C.LOOK and len(n) > 2, v
        k.read = real; await reset(dut); log.mem.clear(); k = await host(b, log); real = k.read; img = image("spi_mode0"); await k.load(0, img)
        job = k.job(1, job.payload, C.spi_mode0, img.tag); await k.submit(0, job.payload, seq=1); await k.wait(0, 1)

@cocotb.test()
async def log_file(dut):
    with tempfile.TemporaryDirectory() as d:
        p = f"{d}/takeovers"; TakeoverLog(p).append((0, 0), (7, 1))
        with open(p, "a") as f: f.write("\n[[7, 1], [")                       # a host died while writing
        TakeoverLog(p).append((7, 1), (9, 2)); log = TakeoverLog(p)
        assert log.entries() == [((0, 0), (7, 1)), ((7, 1), (9, 2))]
        assert log.unbroken((7, 1), (9, 2)) and log.unbroken((7, 1), (7, 1)) and not log.unbroken((9, 2), (7, 1)) and not log.unbroken((8, 1), (9, 2))
        log.append((0, 0), (5, 1)); assert not log.unbroken((7, 1), (9, 2)) and log.unbroken((5, 1), (5, 1))

@cocotb.test()
async def spec_edges(dut):
    """Behaviour docs/receipt.md promises at the edges of a transaction."""
    b, h = await boot(dut)
    own = ".own p0\n.safe p0=1\n.watchdog 2\n"
    await h.load(0, assemble(own + " set p0, 0\n wait p5, 0\n end")); assert b.o & 1
    s, q = await h.submit(0); k = Axiom(b.xfer, owner=0xB); await k.takeover()
    r = await k.wait(0, q)                                                    # a takeover does not stop the job
    assert r.state == "uncertain" and r.cause == "watchdog"
    assert r.changes == 1 and b.o & 1                                         # p0 moved twice; the return to idle is not counted
    before = await k.receipts(0)
    await k.load(0, assemble(".own p0\n.safe p0=0\n end")); assert not b.o & 1  # a new image moved an idle pin
    assert await k.receipts(0) == before                                      # and no receipt mentions it
