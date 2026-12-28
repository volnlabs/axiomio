#!/bin/sh
# Proves the guarantees, then checks that broken versions of the chip fail.
# Needs yosys + yosys-smtbmc + z3 (pip install yowasp-yosys z3-solver also works).
cd "$(dirname "$0")/.."; Y=$(command -v yosys || command -v yowasp-yosys); S=$(command -v yosys-smtbmc || command -v yowasp-yosys-smtbmc); mkdir -p build
one() { # name srcdir top depth k
  if [ "$3" = axm_receipt ]; then R="read_verilog -formal -DFORMAL_RCPT -Iformal $2/axm_receipt.v"; else R="read_verilog -formal -DFORMAL_CHIP -Iformal $2/project.v $2/axm_ctx.v $2/axm_receipt.v formal/chip_props.v; chparam -set AW 3 axm_ctx"; fi
  $Y -q -p "$R; prep -top $3; memory_map; flatten; async2sync; dffunmap; opt_clean; write_smt2 -wires build/$1.smt2" || return 2
  b=$($S -s z3 -t $4 build/$1.smt2 | grep -E 'Assert failed|PASSED|FAILED' | sed 's/^## *[0-9:]* *//' | tr '\n' ' ')
  i=; [ -n "$5" ] && i=$($S -s z3 -i -t $5 build/$1.smt2 | grep -E 'successful|Status' | sed 's/^## *[0-9:]* *//' | tr '\n' ' ')
  echo "$1 | $b| $i"; }
one receipt src axm_receipt 8 3
one chip src tt_um_volnlabs_axiomio 22 3
echo "reachable | $($S -s z3 -c -t 26 build/chip.smt2 | grep -E 'Reached|Unreached' | sed 's/.*statement //' | tr '\n' ' ')"
mut() { rm -rf build/m; cp -r src build/m; sed -i "$4" build/m/$3; cmp -s build/m/$3 src/$3 && echo "$1: MUTATION DID NOT APPLY"; one "$1" build/m $2 ${5:-9}; }
mut broken_repeat_check   axm_receipt axm_receipt.v 's/sub_fresh = .*;/sub_fresh = 1;/'
mut broken_verdict        axm_receipt axm_receipt.v 's/(ec\[wp\] == 16.d0) ? NOTEX : UNC/NOTEX/'
mut broken_full_journal   axm_receipt axm_receipt.v 's/sub_full  = .*;/sub_full = 0;/' 14
mut broken_revocation     axm_receipt axm_receipt.v 's/live = run \&\& !revoke/live = run/'
mut broken_ownership      axm_receipt axm_receipt.v 's/(live ? eng_oe : safe_oe) \& own/(live ? eng_oe : safe_oe)/'
mut broken_fence          tt_um_volnlabs_axiomio project.v 's/mut = cmd_v \&\& cur/mut = cmd_v/' 16
mut broken_pin_overlap    tt_um_volnlabs_axiomio axm_ctx.v 's/ \&\& ((own_s \& other_own) == 8.d0)//' 24
mut broken_swap_while_run tt_um_volnlabs_axiomio axm_ctx.v 's/com_v \&\& !run/com_v/' 24
