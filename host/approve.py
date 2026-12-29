#!/usr/bin/env python3
"""Try a program on the simulated chip before trusting its "done".

  python3 host/approve.py spi_mode0 firmware/spi_mode0.asm HALF=20     approve one program (needs verilator)
  python3 host/approve.py --recheck                                    try every approved program again

A program that passes is listed by fingerprint in host/approved.json, and contracts.check() trusts no other.
The fingerprint covers the settings too, so each bit rate is approved separately.

It is a CRC-16: it catches mix-ups, not somebody forging a program to match. And a pass is evidence from simple
device models (experiments/lies.cpp), not proof. See docs/receipt.md.
"""
import json, os, pathlib, subprocess, sys, tempfile
HERE = pathlib.Path(__file__).resolve().parent; ROOT = HERE.parent; LIST = HERE / "approved.json"
sys.path.insert(0, str(HERE))
import contracts as C
from axasm import assemble
from axiom import Receipt, STATES

# Protocol: (device model, contract, [(payload, result code the program must report)]).
# The payloads mix lengths and bit patterns so that a shifted, reversed or shortened byte shows.
# Address 0x42 has no device, so an I2C program must notice the missing acknowledge.
# WS2812 and 1-Wire have fixed timing, so their models also check every pulse and gap, at 40 MHz.
PROTOCOLS = {
    "spi_mode0": (0, C.spi_mode0, [("a55a01", 0), ("3480ff", 0), ("c5", 0)]),
    "i2c_write": (1, C.i2c_write, [("a05501", 0), ("a03480c5", 0), ("420011", 1)]),
    "uart_tx": (2, C.uart_tx, [("55", 0), ("0f", 0), ("80c1", 0), ("a3005c", 0)]),
    "i2c_read": (3, C.i2c_read(2), [("a05aa1", 0), ("a0c3a1", 0), ("420543", 1)]),     # the model expects 2 bytes read
    "ws2812": (4, C.ws2812, [("00ff55", 0), ("12f0a5c38001", 0)]),
    # The filler bytes, inverted, are the ROM the device answers with. Without command 0x33 there is no device.
    "onewire_read_rom": (5, C.onewire_read_rom, [("33d7009be17ee9fc63", 0), ("3355aa0ff0", 0), ("0000", 1)]),
}

def build():
    """Compile the simulated chip and device models. Returns the program to run."""
    out, src = ROOT / "experiments" / "build" / "lies", ROOT / "src"; out.parent.mkdir(exist_ok=True)
    subprocess.run(["verilator", "--cc", "--exe", "--build", "-j", "4", "-O3", "-Wno-fatal", "-Wno-lint", "-CFLAGS", "-O2", "--Mdir", str(out),
                    f"-I{src}", str(src / "project.v"), *map(str, sorted(src.glob("axm_*.v"))), str(ROOT / "experiments" / "lies.cpp"),
                    "--top-module", "tt_um_volnlabs_axiomio"], check=True, stdout=subprocess.DEVNULL)
    return out / "Vtt_um_volnlabs_axiomio"

def simulate(sim, model, images, payloads, div=40):
    """Run every image (list of words) with every payload. Returns {(image, payload): (Receipt, device got the right thing)}."""
    with tempfile.NamedTemporaryFile("w", suffix=".txt") as f:
        f.write("\n".join("".join(f"{w:04x}" for w in im) for im in images) + "\n"); f.flush()
        p = subprocess.run([str(sim), str(model), f.name, *payloads], capture_output=True, text=True, env={**os.environ, "UART_DIV": str(div)})
    if p.returncode: raise RuntimeError(f"simulation failed: {p.stdout[-200:]} {p.stderr[-200:]}")
    out = {}
    for l in p.stdout.splitlines():
        i, k, st, code, mk, late, ch, nrx, right = map(int, l.split())
        out[i, k] = Receipt(0, STATES[st], bool(mk), bool(late), code, 1, 0, ch, b"", nrx), bool(right)
    if len(out) != len(images) * len(payloads): raise RuntimeError("simulation stopped early")
    return out

def fault(r, right, payload, want, contract):
    """Why this run rules the program out, or None."""
    if r.state != "done": return f"{payload}: ended as {r.state}, {r.cause}"
    if r.code != want: return f"{payload}: reported {r.code}, expected {want}"
    if not want and not right: return f"{payload}: said done, but the device did not get it right"
    v = C.evidence(r, C.Job(1, bytes.fromhex(payload), contract))
    return None if v.finding == "supported" else f"{payload}: {'; '.join(v.reasons)}"

def try_out(sim, protocol, img):
    model, contract, vectors = PROTOCOLS[protocol]
    res = simulate(sim, model, [img.words], [p for p, _ in vectors], div=img.cfg[0] + 1)
    return [f for k, (p, want) in enumerate(vectors) if (f := fault(*res[0, k], p, want, contract))]

def main(a):
    known = json.loads(LIST.read_text()) if LIST.exists() else {}
    if a == ["--recheck"]: todo = [(e["protocol"], e["program"], e["settings"], t) for t, e in known.items()]
    elif len(a) >= 2 and a[0] in PROTOCOLS: todo = [(a[0], os.path.relpath(a[1], ROOT), dict(x.split("=", 1) for x in a[2:]), None)]
    else: print(__doc__, "\nProtocols:", *PROTOCOLS); return 2
    sim, bad = build(), 0
    for proto, prog, sets, old in todo:
        img = assemble((ROOT / prog).read_text(), sets); tag = f"{img.tag:04x}"; faults = try_out(sim, proto, img)
        if old and old != tag: faults.insert(0, f"the program changed: it was {old}")
        if old: known.pop(old, None)
        if faults: bad += 1; known.pop(tag, None)
        else: known[tag] = dict(protocol=proto, program=prog, settings=sets)
        print(tag, prog, *(f"{k}={v}" for k, v in sets.items()), "REFUSED" if faults else "approved", *(f"\n    {f}" for f in faults))
    LIST.write_text(json.dumps(known, indent=1) + "\n")
    return bool(bad)

if __name__ == "__main__": sys.exit(main(sys.argv[1:]))
