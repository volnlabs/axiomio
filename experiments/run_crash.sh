#!/bin/sh
# usage: run_crash.sh [step]   step 1 tries every clock
set -e
cd "$(dirname "$0")"; STEP=${1:-1}; OUT=${2:-results}; SRC=${SRC:-../src}; mkdir -p build $OUT
verilator --cc --exe --build -O3 -Wno-fatal -Wno-lint -CFLAGS "-O2" --Mdir build/obj -I$SRC $SRC/project.v $SRC/axm_*.v "$PWD/crash.cpp" --top-module tt_um_volnlabs_axiomio >build/verilate.log 2>&1
python3 - <<'P'
import sys; sys.path.insert(0,'../host')
from axasm import assemble
for n,f,k in ((0,'spi_mode0',dict(HALF=8)),(1,'i2c_write',dict(Q=10)),(2,'uart_tx',dict(DIV=40)),(3,'i2c_read',dict(Q=10,COUNT=0)),(4,'i2c_recover',dict(Q=10))):
    im=assemble(open(f'../firmware/{f}.asm').read(),k); w=im.words; w[3]=60   # watchdog: 60*256 clocks
    open(f'build/{n}.hex','w').write('\n'.join('%04x'%w for w in w))
P
rc=0
for p in 0:spi 1:i2c_write 2:uart 3:i2c_read_once; do for m in 0:host_dies 1:cut_off; do
  echo "$p $m"; done; done | xargs -P 2 -n 2 sh -c 'P=$1; M=$2; ./build/obj/Vtt_um_volnlabs_axiomio ${P%%:*} build/${P%%:*}.hex ${M%%:*} '"$STEP"' > '"$OUT"'/${P#*:}-${M#*:}.txt || echo "FAILED $P $M"' _
for f in $OUT/*.txt; do echo "== $(basename $f .txt)"; cat $f; done
