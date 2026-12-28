import sys, faulthandler
from openroad import Design, Tech
t = Tech(); d = Design(t); d.evalTclString(f"set period {sys.argv[1]}")
for f in sys.argv[2:]:
    buf = ""
    for line in open(f):
        buf += line
        if buf.count("{") != buf.count("}") or buf.count("[") != buf.count("]"): continue
        c = buf.strip(); buf = ""
        if not c or c[0] == "#": continue
        print(">", c[:150], flush=True); r = d.evalTclString(c)
        if r: print(r, flush=True)
