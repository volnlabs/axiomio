"""AxiomIO assembler. One instruction per line; see docs/isa.md.

Directives set the image configuration:
  .period N     clocks per tick           .watchdog N   limit in units of 256 clocks
  .own a,b      pins this image may drive  .safe p=0|1|z ...  idle and revoked state of each owned pin
"""
import re, sys

PINS = {**{f"p{i}": i for i in range(8)}, **{f"i{i}": 4 + i for i in range(4, 8)}}
CONDS = {"always": 0, "x--": 1, "y--": 2, "b": 3, "!b": 4, "txe": 5, "!txe": 6, "par": 7}
DEST = {"x": 0, "y": 1, "osr": 2}

def crc16_words(words):
    c = 0xFFFF
    for w in words:
        for k in range(15, -1, -1):
            c = ((c << 1) & 0xFFFF) ^ (0x1021 if ((c >> 15) ^ (w >> k)) & 1 else 0)
    return c

class Image:
    def __init__(self, cfg, code, listing):
        self.cfg, self.code, self.listing = cfg, code, listing
        self.words = cfg + code
        self.tag = crc16_words(self.words)

def assemble(src, defines=None):
    sym = {k: str(v) for k, v in (defines or {}).items()}
    cfg = dict(period=1, watchdog=65535, own=0, safe_pin=0, safe_oe=0)
    lines, labels = [], {}
    for no, raw in enumerate(src.splitlines(), 1):
        s = raw.split(";")[0].strip()
        if not s: continue
        s = re.sub(r"\b[A-Z_][A-Z0-9_]*\b", lambda m: sym.get(m.group(0), m.group(0)), s)
        if s.startswith(".define"):
            _, k, v = s.split(None, 2); sym.setdefault(k, v); continue
        if s.startswith("."):
            k, _, v = s[1:].partition(" ")
            if k == "period": cfg["period"] = int(eval(v, {}))
            elif k == "watchdog": cfg["watchdog"] = int(eval(v, {}))
            elif k == "own":
                for p in v.split(","): cfg["own"] |= 1 << PINS[sym.get(p.strip().upper(), p.strip())]
            elif k == "safe":
                for t in v.replace(",", " ").split():
                    p, lv = t.split("=")
                    if lv != "z": cfg["safe_oe"] |= 1 << PINS[p]; cfg["safe_pin"] |= int(lv) << PINS[p]
            else: raise ValueError(f"line {no}: unknown directive {s}")
            continue
        m = re.match(r"(\w+):\s*(.*)", s)
        if m:
            labels[m.group(1)] = len(lines); s = m.group(2)
            if not s: continue
        lines.append((no, s))
    if not 1 <= cfg["period"] <= 65536: raise ValueError("period out of range")
    if len(lines) > 64: raise ValueError(f"{len(lines)} instructions, 64 fit")
    code, listing = [], []
    for a, (no, s) in enumerate(lines):
        try: w = encode(s, labels)
        except Exception as e: raise ValueError(f"line {no}: {s!r}: {e}") from None
        code.append(w); listing.append(f"{a:02d} {w:04x}  {s}")
    words = [cfg["period"] - 1, cfg["safe_oe"] << 8 | cfg["safe_pin"], cfg["own"] << 8, cfg["watchdog"] & 0xFFFF]
    return Image(words, code, listing)

def encode(s, labels):
    d = 0
    m = re.search(r"\[(\d+)\]\s*$", s)
    if m: d = int(m.group(1)); s = s[:m.start()].strip()
    t = 0
    f = s.replace(",", " ").split()
    op = f[0].lower()
    if op.endswith("@"): t, op = 1, op[:-1]           # "set@" waits for the next tick
    a = [x.lower() for x in f[1:]]
    if op not in ("dly",) and d > 31: raise ValueError("delay above 31")
    if t and op not in ("set", "out", "in", "sync"): raise ValueError("cannot wait for a tick")
    def outpin(p):
        if PINS[p] > 7 or p[0] != "p": raise ValueError("not an output pin")
        return PINS[p]
    if op == "set":
        oe, v = {"0": (1, 0), "1": (1, 1), "z": (0, 0)}[a[1]]
        return 1 << 12 | t << 11 | outpin(a[0]) << 8 | oe << 7 | v << 6 | d
    if op == "out":
        return 2 << 12 | t << 11 | outpin(a[0]) << 8 | ("od" in a) << 7 | ("msb" in a) << 6 | ("par" in a) << 5 | d
    if op == "in": return 3 << 12 | t << 11 | inpin(a[0]) << 7 | ("msb" in a) << 6 | d
    if op == "wait": return 4 << 12 | inpin(a[0]) << 7 | int(a[1]) << 6 | d
    if op == "jmp":
        c, l = (a[0], f[2]) if len(a) == 2 else ("always", f[1])
        c = CONDS[c] if c in CONDS else 8 + outpin(c)
        return 5 << 12 | c << 8 | labels[l]
    if op == "ld": return 6 << 12 | DEST[a[0]] << 10 | (int(a[1], 0) & 255)
    if op == "pull": return 7 << 12 | DEST[a[0]] << 10
    if op == "push": return 8 << 12
    if op == "timer": return 9 << 12 | {"full": 0, "half": 1}[a[0]] << 5 | d
    if op == "sync": return 9 << 12 | 2 << 5 | d
    if op == "mark": return 10 << 12
    if op == "end": return 11 << 12 | (int(a[0], 0) if a else 0)
    if op == "par": return 12 << 12 | int(a[0]) << 5
    if op == "dly": return 13 << 12 | int(a[0], 0)
    raise ValueError("unknown instruction")

def inpin(p): return PINS[p] if p[0] == "p" else int(p[1]) + 4

if __name__ == "__main__":
    img = assemble(open(sys.argv[1]).read())
    print("\n".join(img.listing)); print(f"{len(img.code)} instructions, fingerprint {img.tag:04x}")
