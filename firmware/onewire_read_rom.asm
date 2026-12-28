; 1-Wire reset, presence check, one command byte, then read bytes. DQ = p0, open drain.
; Added after the RTL freeze. Payload: the command (0x33 for READ ROM), then one filler byte
; per byte to read: the payload length doubles as the byte counter.
; Ends with code 1 if no device answers the reset.
.period 200                     ; 5 us
.own p0
.safe p0=z
        wait p0, 1
        timer full
        set@ p0, 0              ; reset: 500 us low
        ld x, 99
rst:    sync
        jmp x--, rst
        set@ p0, z
        ld x, 12                ; sample presence about 70 us later
pre:    sync
        jmp x--, pre
        in p0
        jmp b, none
        ld x, 90
rec:    sync
        jmp x--, rec
        mark
        pull osr
        ld x, 7
wbit:   set@ p0, 0              ; write slot: 5 us low, then the data bit
        out@ p0, od
        ld y, 10
whold:  sync
        jmp y--, whold
        set@ p0, z
        sync
        jmp x--, wbit
rbyte:  pull osr
        ld x, 7
rbit:   set@ p0, 0              ; read slot: just over 1 us low, sample 10 us after the start
        dly 45
        set p0, z
        sync
        in@ p0
        ld y, 10
rhold:  sync
        jmp y--, rhold
        jmp x--, rbit
        push
        jmp !txe, rbyte
        end
none:   end 1
