#!/usr/bin/env python3
"""Break each program in every single-word way tried here, run it on the simulated chip, and score the host-side check."""
import json, pathlib, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
HERE = pathlib.Path(__file__).resolve().parent; ROOT = HERE.parent; B = HERE / "build"; B.mkdir(exist_ok=True)
sys.path.insert(0, str(ROOT / "host"))
import contracts as C
from axasm import assemble
from axiom import Receipt, STATES
TOP = "Vtt_um_volnlabs_axiomio"
CASES = [("spi", 0, "spi_mode0", dict(HALF=16), C.spi_mode0, ["a55a", "3412", "00ff", "c69301", "7e", "9f3b20d4"]),
         ("i2c_write", 1, "i2c_write", dict(Q=20), C.i2c_write, ["a00577", "a00500", "a005ff", "a0123456", "a08001", "a0e1c35a"]),
         ("uart", 2, "uart_tx", dict(DIV=40), C.uart_tx, ["33", "a5", "00", "ff", "12b7", "c04d99"]),
         ("i2c_read", 3, "i2c_read", dict(Q=20, COUNT=1), C.i2c_read(2), ["a000a1", "a005a1", "a0ffa1"])]

def mutants(img):
    """Original first, then every one-bit change, every instruction replaced by end, deleted, or swapped with the next."""
    n = len(img.code); out = [("original", img.code)]
    out += [("bit flip", [w ^ (1 << b if i == j else 0) for j, w in enumerate(img.code)]) for i in range(n) for b in range(16)]
    out += [("early end", img.code[:i] + [0xB000] + img.code[i + 1:]) for i in range(n)]
    def fix(w, i):                                        # keep jump targets pointing at the same instruction
        return w - 1 if w >> 12 == 5 and (w & 63) > i else w
    out += [("deleted", [fix(w, i) for j, w in enumerate(img.code) if j != i]) for i in range(n)]
    out += [("swapped", img.code[:i] + [img.code[i + 1], img.code[i]] + img.code[i + 2:]) for i in range(n - 1)]
    seen, u = set(), []
    for k, c in out:
        if tuple(c) not in seen: seen.add(tuple(c)); u.append((k, c))
    return u

def run(case):
    name, proto, fw, defs, con, pays = case
    img = assemble((ROOT / "firmware" / f"{fw}.asm").read_text(), defs); img.cfg[3] = 100
    ms = mutants(img); f = B / f"lies_{name}.txt"
    f.write_text("\n".join("".join(f"{w:04x}" for w in img.cfg + c) for _, c in ms) + "\n")
    out = subprocess.run([str(B / "lies" / TOP), str(proto), str(f), *pays], capture_output=True, text=True)
    assert out.returncode == 0, (name, out.stdout[-200:], out.stderr)
    rows = [list(map(int, l.split())) for l in out.stdout.splitlines()]
    assert len(rows) == len(ms) * len(pays), (name, len(rows), len(ms))
    t = dict(programs=len(ms) - 1, runs=0, not_done=0, reported_problem=0, right=0, false_alarm=0, lies=0, zero=0, caught=0, original_ok=0)
    missed, liars, slipped = [], set(), {}
    for i, k, st, code, mk, late, ch, nrx, right in rows:
        p = bytes.fromhex(pays[k])
        v = C.check(Receipt(0, STATES[st], bool(mk), bool(late), code, 1, 0, ch, b"", nrx), C.Job(1, p, con))
        if i == 0: t["original_ok"] += right and v.action == C.DONT; continue
        t["runs"] += 1
        if STATES[st] != "done": t["not_done"] += 1
        elif code: t["reported_problem"] += 1; assert v.action == C.LOOK
        elif right: t["right"] += 1; t["false_alarm"] += v.action != C.DONT
        else:
            t["lies"] += 1; t["zero"] += ch == 0; liars.add(i)
            if v.action != C.DONT: t["caught"] += 1
            else: slipped.setdefault(i, []).append(pays[k])
    assert t["original_ok"] == len(pays), (name, t)
    t["lying_programs"] = len(liars); t["programs_never_caught"] = len([i for i in slipped if len(slipped[i]) == sum(1 for r in rows if r[0] == i and r[2] == 2 and not r[3] and not r[8])])
    t["missed"] = [dict(kind=ms[i][0], at=next((j for j, (x, y) in enumerate(zip(ms[i][1], img.code)) if x != y), None), was=img.listing[next((j for j, (x, y) in enumerate(zip(ms[i][1], img.code)) if x != y), 0)], payloads=s) for i, s in slipped.items()]
    return name, t

if __name__ == "__main__":
    src = ROOT / "src"
    subprocess.run(["verilator", "--cc", "--exe", "--build", "-O3", "-Wno-fatal", "-Wno-lint", "-CFLAGS", "-O2", "--Mdir", str(B / "lies"), f"-I{src}", str(src / "project.v"),
                    *map(str, sorted(src.glob("axm_*.v"))), str(HERE / "lies.cpp"), "--top-module", "tt_um_volnlabs_axiomio"], check=True, stdout=subprocess.DEVNULL)
    with ThreadPoolExecutor(2) as ex: res = dict(ex.map(run, CASES))
    (HERE / "results").mkdir(exist_ok=True); (HERE / "results" / "lies.json").write_text(json.dumps(res, indent=1))
    keys = ["programs", "runs", "not_done", "reported_problem", "right", "false_alarm", "lies", "zero", "caught", "lying_programs", "programs_never_caught"]
    print("case", *keys, sep="\t")
    for n, t in res.items(): print(n, *(t[k] for k in keys), sep="\t")
    print("total", *(sum(t[k] for t in res.values()) for k in keys), sep="\t")
