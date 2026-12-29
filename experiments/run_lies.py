#!/usr/bin/env python3
"""Break each program in every single-word way tried here, run it on the simulated chip, and score the host-side check
and the approval step."""
import json, pathlib, sys
from concurrent.futures import ThreadPoolExecutor
HERE = pathlib.Path(__file__).resolve().parent; ROOT = HERE.parent; B = HERE / "build"; B.mkdir(exist_ok=True)
sys.path.insert(0, str(ROOT / "host"))
import approve as A
import contracts as C
from axasm import assemble
CASES = [("spi", 0, "spi_mode0", dict(HALF=16), C.spi_mode0, ["a55a", "3412", "00ff", "c69301", "7e", "9f3b20d4"]),
         ("i2c_write", 1, "i2c_write", dict(Q=20), C.i2c_write, ["a00577", "a00500", "a005ff", "a0123456", "a08001", "a0e1c35a"]),
         ("uart", 2, "uart_tx", dict(DIV=40), C.uart_tx, ["33", "a5", "00", "ff", "12b7", "c04d99"]),
         ("i2c_read", 3, "i2c_read", dict(Q=20, COUNT=1), C.i2c_read(2), ["a000a1", "a005a1", "a0ffa1"])]
# Protocols added after the RTL freeze. Kept apart, so that the figures for the first four stay comparable.
LATE = [("ws2812", 4, "ws2812", {}, C.ws2812, ["000000", "ffffff", "a5c37e", "0180fe102040", "55aa33cc0ff0996681"]),
        ("onewire", 5, "onewire_read_rom", {}, C.onewire_read_rom, ["3300000000000000ff", "33a55ac33c0ff09661", "3301807f"])]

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
    img = assemble((ROOT / "firmware" / f"{fw}.asm").read_text(), defs); img.cfg[3] = 1200 if name == "onewire" else 100
    ms = mutants(img); vectors = A.PROTOCOLS[fw][2]; allp = pays + [p for p, _ in vectors]
    assert not {p for p, _ in vectors} & set(pays)          # approval is judged on payloads it did not use
    n = 10 if name == "onewire" else 4; parts = [range(q, len(ms), n) for q in range(n)]; res = {}
    with ThreadPoolExecutor(n) as ex:
        for ids, r in zip(parts, ex.map(lambda ids: A.simulate(SIM, proto, [img.cfg + ms[i][1] for i in ids], allp), parts)):
            res.update({(ids[j], k): v for (j, k), v in r.items()})
    ok = {i for i in range(len(ms)) if not any(A.fault(*res[i, len(pays) + k], p, w, con) for k, (p, w) in enumerate(vectors))}
    assert 0 in ok, name
    t = dict(programs=len(ms) - 1, runs=0, not_done=0, reported_problem=0, right=0, false_alarm=0, lies=0, zero=0, caught=0, original_ok=0,
             programs_approved=len(ok) - 1, lies_if_approved=0, right_not_approved=0)
    liars, slipped, wrong = set(), {}, {}
    for i in range(len(ms)):
        for k, pay in enumerate(pays):
            r, right = res[i, k]; v = C.evidence(r, C.Job(1, bytes.fromhex(pay), con))
            if i == 0: t["original_ok"] += right and v.action == C.DONT; continue
            t["runs"] += 1
            if r.state != "done": t["not_done"] += 1
            elif r.code: t["reported_problem"] += 1; assert v.action == C.LOOK
            elif right: t["right"] += 1; t["false_alarm"] += v.action != C.DONT; t["right_not_approved"] += v.action != C.DONT or i not in ok
            else:
                t["lies"] += 1; t["zero"] += r.changes == 0; liars.add(i); wrong[i] = wrong.get(i, 0) + 1
                if v.action != C.DONT: t["caught"] += 1
                else: slipped.setdefault(i, []).append(pay); t["lies_if_approved"] += i in ok
    assert t["original_ok"] == len(pays), (name, t)
    t["lying_programs"] = len(liars); t["programs_never_caught"] = sum(len(p) == wrong[i] for i, p in slipped.items())
    def first(i): return next((j for j, (x, y) in enumerate(zip(ms[i][1], img.code)) if x != y), None)
    t["missed"] = [dict(kind=ms[i][0], at=first(i), was=img.listing[first(i) or 0], payloads=p) for i, p in slipped.items()]
    return name, t

if __name__ == "__main__":
    SIM = A.build()
    (HERE / "results").mkdir(exist_ok=True)
    for file, cases in (("lies", CASES), ("lies_late", LATE)):
        if sys.argv[1:] and file not in sys.argv[1:]: continue
        with ThreadPoolExecutor(3) as ex: res = dict(ex.map(run, cases))
        (HERE / "results" / f"{file}.json").write_text(json.dumps(res, indent=1))
        keys = [k for k in next(iter(res.values())) if k != "missed"]
        print("case", *keys, sep="\t")
        for n, t in res.items(): print(n, *(t[k] for k in keys), sep="\t")
        print("total", *(sum(t[k] for t in res.values()) for k in keys), sep="\t")
