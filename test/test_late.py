# SPDX-License-Identifier: Apache-2.0
"""Protocols added after the RTL freeze (git tag rtl-freeze): firmware only, no hardware change."""
import cocotb
from cocotb.triggers import RisingEdge
from test import Bench, Axiom, boot, image
US = 40

@cocotb.test()
async def ws2812(dut):
    b, h = await boot(dut); await h.load(0, image("ws2812")); hi = []; lo = []
    async def probe():
        n = p = 0
        while True:
            await RisingEdge(dut.clk); w = b.w & 1
            if w != p:
                (hi if p else lo).append(n); n = 0; p = w
            n += 1
    cocotb.start_soon(probe())
    s, q = await h.submit(0, bytes([0x12, 0xF0, 0x55, 0x00, 0xFF, 0x81])); r = await h.wait(0, q)
    bits = [int(n > 22) for n in hi]                       # 0.55 us splits a short pulse from a long one
    got = bytes(int("".join(map(str, bits[i:i + 8])), 2) for i in range(0, len(bits), 8))
    assert got == bytes([0x12, 0xF0, 0x55, 0x00, 0xFF, 0x81]) and r.state == "done" and not r.late, (got, r)
    ns = [n * 25 for n in hi]
    # commonly published WS2812B windows: short pulse 220-380 ns, long pulse 580-1000 ns
    assert all(220 <= n <= 380 or 580 <= n <= 1000 for n in ns), sorted(set(ns))

class Rom:
    """1-Wire device that answers reset and READ ROM."""
    def __init__(self, b, rom): self.b, self.rom, self.cmd = b, rom, None; cocotb.start_soon(self.run())
    async def run(self):
        d = self.b.drive; p = 1; low = 0; t = 0; release = None; pull = None; bits = []; out = None; sample = None
        while True:
            await RisingEdge(self.b.d.clk); t += 1
            w = self.b.w & 1; master = self.b.e & 1
            if pull == t: d[0] = 0; pull = None
            if release == t: d.pop(0, None); release = None
            if sample == t:
                bits.append(w); sample = None
                if len(bits) == 8: self.cmd = sum(v << i for i, v in enumerate(bits)); out = 0 if self.cmd == 0x33 else None
            if p and not w and master:
                low = t
                if out is not None and out < 64:
                    if not self.rom[out // 8] >> (out % 8) & 1: d[0] = 0; release = t + 30 * US
                    out += 1
                elif len(bits) < 8: sample = t + 30 * US
            if not p and w and t - low > 480 * US: pull, release, bits, out, sample, low = t + 30 * US, t + 150 * US, [], None, None, t
            p = w

@cocotb.test()
async def onewire_read_rom(dut):
    b, h = await boot(dut); rom = bytes([0x28, 0xFF, 0x64, 0x1E, 0x81, 0x16, 0x03, 0x9C]); dev = Rom(b, rom)
    await h.load(0, image("onewire_read_rom"))
    s, q = await h.submit(0, b"\x33" + bytes(8)); r = await h.wait(0, q)
    assert dev.cmd == 0x33 and r.data == rom and r.code == 0 and not r.late, (hex(dev.cmd or 0), r)

@cocotb.test()
async def onewire_nobody_home(dut):
    b, h = await boot(dut); await h.load(0, image("onewire_read_rom"))
    s, q = await h.submit(0, b"\x33" + bytes(8)); r = await h.wait(0, q)
    assert r.state == "done" and r.code == 1 and not r.marked, r
