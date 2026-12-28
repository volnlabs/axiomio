# SPDX-License-Identifier: Apache-2.0
"""Pin-level tests. Only package pins are used, so the same file runs on the gate-level netlist."""
import sys, pathlib
ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "host"))
import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, RisingEdge
from axasm import assemble
from axiom import Axiom, SUB, TXW, LDW, crc16

def image(name, **d): return assemble((ROOT / "firmware" / f"{name}.asm").read_text(), {k.upper(): v for k, v in d.items()})

class Bench:
    def __init__(self, dut):
        self.d, self.ui, self.drive, self.pull = dut, 0b100, {}, 0xFF
        self.log, self.trace = [], None
    async def start(self):
        cocotb.start_soon(Clock(self.d.clk, 25, unit="ns").start())
        self.d.ena.value = 1; self.d.ui_in.value = self.ui; self.d.uio_in.value = 0xFF; self.d.rst_n.value = 0
        await ClockCycles(self.d.clk, 10); self.d.rst_n.value = 1; await ClockCycles(self.d.clk, 10)
        cocotb.start_soon(self.board())
    async def board(self):
        """Wires with pull-ups. self.drive maps pin -> level driven by a device (0 or 1)."""
        while True:
            await RisingEdge(self.d.clk)
            o, e = int(self.d.uio_out.value), int(self.d.uio_oe.value)
            w = (o & e) | (self.pull & ~e & 0xFF)
            for p, v in self.drive.items():
                if v == 0: w &= ~(1 << p)
                elif v == 1 and not e >> p & 1: w |= 1 << p
            self.w, self.o, self.e = w, o, e
            self.d.uio_in.value = w
            if self.trace is not None: self.trace.append((w, o & e, e))
    def bit(self, i, v): self.ui = self.ui & ~(1 << i) | v << i; self.d.ui_in.value = self.ui
    async def xfer(self, out):
        c, rx = self.d.clk, 0
        self.bit(2, 0); await ClockCycles(c, 8)
        for k in range(8 * len(out)):
            self.bit(1, out[k // 8] >> (7 - k % 8) & 1); await ClockCycles(c, 4)
            rx = rx << 1 | (int(self.d.uo_out.value) & 1)
            self.bit(0, 1); await ClockCycles(c, 4); self.bit(0, 0)
        await ClockCycles(c, 4); self.bit(2, 1); await ClockCycles(c, 10)
        return rx.to_bytes(len(out), "big")

async def boot(dut):
    b = Bench(dut); await b.start(); h = Axiom(b.xfer, owner=0xA); await h.takeover(); return b, h

class SpiDev:
    """Shift register device: returns the bitwise inverse of the previous byte, counts whole frames."""
    def __init__(self, b, sck=0, mosi=1, miso=2, cs=3): self.b, self.p, self.frames = b, (sck, mosi, miso, cs), []; cocotb.start_soon(self.run())
    async def run(self):
        sck, mosi, miso, cs = self.p; ps, pc, bits = 0, 1, []; out = 0x3C
        while True:
            await RisingEdge(self.b.d.clk)
            w = getattr(self.b, "w", 0xFF); s, c = w >> sck & 1, w >> cs & 1
            if pc and not c: bits, out = [], 0x3C
            if not c:
                if s and not ps:
                    bits.append(w >> mosi & 1)
                    if len(bits) % 8 == 0: out = ~int("".join(map(str, bits[-8:])), 2) & 255
                self.b.drive[miso] = out >> (7 - (len(bits) if not s else len(bits) - 1) % 8) & 1
            if c and not pc and len(bits) % 8 == 0:
                self.frames.append(bytes(int("".join(map(str, bits[i:i + 8])), 2) for i in range(0, len(bits), 8)))
            ps, pc = s, c

class I2cDev:
    """Register device at `addr` with optional clock stretching. Reading register 0 clears it."""
    def __init__(self, b, addr=0x50, scl=0, sda=1, stretch=0):
        self.b, self.addr, self.scl, self.sda, self.st = b, addr, scl, sda, stretch
        self.regs = {i: (0x11 * i + 7) & 255 for i in range(256)}; self.writes = []; self.stops = 0
        cocotb.start_soon(self.run())
    async def run(self):
        pc = pd = 1; n = 0; sh = 0; phase = "idle"; ptr = 0; hold = 0; tx = None
        dr = self.b.drive
        while True:
            await RisingEdge(self.b.d.clk)
            w = getattr(self.b, "w", 0xFF); c, d = w >> self.scl & 1, w >> self.sda & 1
            if hold:
                hold -= 1
                if not hold: dr.pop(self.scl, None)
            if c and pc and pd and not d: phase, n, sh = "addr", 0, 0; dr.pop(self.sda, None)
            elif c and pc and not pd and d: phase = "idle"; self.stops += 1; dr.pop(self.sda, None)
            elif c and not pc and phase != "idle":
                if n < 8 and phase != "send": sh = sh << 1 | d
                if n == 8 and phase == "send" and d: phase = "done"
                n += 1
            elif not c and pc and phase != "idle":
                dr.pop(self.sda, None)
                if n == 8 and phase in ("addr", "reg", "data"):
                    if phase == "addr" and sh >> 1 != self.addr: phase = "idle"
                    else:
                        dr[self.sda] = 0
                        if self.st: dr[self.scl] = 0; hold = self.st
                elif n == 9:
                    n = 0
                    if phase == "addr": phase = "send" if sh & 1 else "reg"
                    elif phase == "reg": ptr, phase = sh, "data"
                    elif phase == "data": self.regs[ptr] = sh; self.writes.append((ptr, sh)); ptr += 1
                    if phase == "send": tx = self.regs[ptr & 255]; self.regs[ptr & 255] = 0 if ptr == 0 else tx; ptr += 1
                    sh = 0
                if phase == "send" and n < 8 and not tx >> (7 - n) & 1: dr[self.sda] = 0
            pc, pd = c, d

def changes(tr, own):
    """Independent count of what a transaction did to the pins."""
    n = 0; prev = None
    for _, o, e in tr:
        cur = (o & own, e & own)
        if prev is not None and cur != prev: n += 1
        prev = cur
    return n

@cocotb.test()
async def host_link(dut):
    b, h = await boot(dut)
    assert await h.read(0) == 0x41584D31
    f = bytearray(h.frame(TXW, 0, 0x12345678)); f[5] ^= 4                    # one damaged bit
    await b.xfer(bytes(f)); r = await b.xfer(h.frame(0))
    assert r[0] & 15 == 1
    await b.xfer(h.frame(TXW, 0, 1)[:7])                                      # a frame cut short
    r = await b.xfer(h.frame(0)); assert r[0] & 15 == 1
    assert (await h.cmd(SUB, 0, 1))[0] == "BADARG"                            # no program yet

@cocotb.test()
async def uart_both_ways(dut):
    b, h = await boot(dut)
    await h.load(0, image("uart_tx", div=40)); await h.load(1, image("uart_rx", div=40))
    b.drive.clear()
    async def loop():
        while True:
            await RisingEdge(dut.clk); b.drive[1] = b.w & 1                   # p0 wired to p1
    cocotb.start_soon(loop())
    s, q = await h.submit(1); assert s == "OK"
    s, q = await h.submit(0, b"\xA5"); assert s == "OK"
    r = await h.wait(1, 1); assert r.state == "done" and r.code == 0 and r.data == b"\xA5", r
    r = await h.wait(0, 1); assert r.state == "done" and not r.late and r.marked, r

@cocotb.test()
async def spi_full_duplex(dut):
    b, h = await boot(dut); dev = SpiDev(b)
    img = image("spi_mode0"); await h.load(0, img)
    await ClockCycles(dut.clk, 10); b.trace = []
    s, q = await h.submit(0, b"\x9F\x12\x34"); r = await h.wait(0, q)
    assert dev.frames == [b"\x9F\x12\x34"], dev.frames
    assert r.data == bytes([0x3C, 0x60, 0xED]) and r.state == "done" and r.tag == img.tag and not r.late, r
    assert (await h.cmd(SUB, 0, 3 << 16 | q))[0] == "STALE"                   # the same request again
    assert await h.ack(0, r) == "OK" and await h.receipts(0) == []
    assert (await h.cmd(SUB, 0, 3 << 16 | q))[0] == "STALE"                   # still refused after the receipt is gone
    assert len(dev.frames) == 1

@cocotb.test()
async def i2c_write_read(dut):
    b, h = await boot(dut); dev = I2cDev(b, stretch=60)
    await h.load(0, image("i2c_write", q=20))
    s, q = await h.submit(0, b"\xA0\x05\x77\x88"); r = await h.wait(0, q)
    assert dev.writes == [(5, 0x77), (6, 0x88)] and r.state == "done" and r.code == 0 and dev.stops == 1, (r, dev.writes)
    s, q = await h.submit(0, b"\x42\x00"); r = await h.wait(0, q); assert r.code == 1 and dev.stops == 2, r
    await h.load(0, image("i2c_read", q=20))
    s, q = await h.submit(0, b"\xA0\x05\xA1"); r = await h.wait(0, q)
    assert r.data == b"\x77\x88" and r.code == 0 and dev.stops == 3, (r, dev.stops)

@cocotb.test()
async def read_once_data_survives_host(dut):
    """The device erases what it sends. The first host dies; the backup still gets the data."""
    b, h = await boot(dut); dev = I2cDev(b); await h.load(0, image("i2c_read", q=20, count=0))
    dev.regs[0] = 0xE7
    await h.submit(0, b"\xA0\x00\xA1"); del h
    k = Axiom(b.xfer, owner=0xB); await k.takeover(); r = await k.wait(0, 1)
    assert dev.regs[0] == 0 and r.data == b"\xE7" and r.advice == "do not resend", r

@cocotb.test()
async def fencing_and_takeover(dut):
    b, h = await boot(dut); await h.load(0, image("spi_mode0")); dev = SpiDev(b)
    k = Axiom(b.xfer, owner=0xB); await k.takeover()
    assert (await h.submit_raw(0))[0] == "FENCED" if hasattr(h, "submit_raw") else (await h.cmd(SUB, 0, 1 << 16 | 1))[0] == "FENCED"
    for op, a in ((LDW, 0), (TXW, 0)): assert (await h.cmd(op, a, 1))[0] == "FENCED"
    s, _, e = await h.cmd(2, 0, 0xA); assert s == "FENCED" and e == k.epoch   # an old epoch cannot take over either
    s, q = await k.submit(0, b"\x55"); r = await k.wait(0, q); assert r.state == "done" and len(dev.frames) == 1

@cocotb.test()
async def hung_firmware(dut):
    b, h = await boot(dut)
    stuck = assemble(".own p0\n.safe p0=1\n.watchdog 2\n set p0, 0\n wait p5, 0\n end")
    quiet = assemble(".own p0\n.safe p0=1\n.watchdog 2\n wait p5, 0\n set p0, 0\n end")
    foreign = assemble(".own p0\n.safe p0=1\n set p3, 0\n end")
    runaway = assemble(".own p0\n.safe p0=1\n ld x, 1")
    for i, (img, st, cause) in enumerate([(stuck, "uncertain", "watchdog"), (quiet, "not executed", "watchdog"),
                                          (foreign, "not executed", "foreign pin"), (runaway, "not executed", "illegal program")]):
        await h.load(0, img); s, q = await h.submit(0); r = await h.wait(0, q)
        assert (r.state, r.cause, r.changes) == (st, cause, 1 if st == "uncertain" else 0), r
        assert b.e & 1 and b.o & 1                                            # back in the declared safe state
    assert (await h.submit(0))[0] == "FULL"                                   # four unread receipts: no room, nothing lost
    await h.ack(0, (await h.receipts(0))[0]); assert (await h.submit(0))[0] == "OK"

@cocotb.test()
async def image_rules(dut):
    b, h = await boot(dut); a, u = image("spi_mode0"), image("uart_tx", div=40)
    await h.load(0, a)
    try: await h.load(1, u); assert False
    except Exception as e: assert "BADIMG" in str(e)                          # p0 belongs to context 0
    bad = image("uart_rx"); bad.tag ^= 1
    try: await h.load(1, bad); assert False
    except Exception as e: assert "BADIMG" in str(e)
    await h.load(1, assemble(u_src().replace("p0", "p6")))                    # moved to a free pin
    b.trace = []
    s, _ = await h.submit(1, b"\x00\xFF\x55"); assert s == "OK"
    await h.load(0, image("i2c_write"))                                       # replace context 0 while context 1 transmits
    r = await h.wait(1, 1); assert r.state == "done" and not r.late, r

def u_src(): return (ROOT / "firmware" / "uart_tx.asm").read_text().replace("347", "400")
