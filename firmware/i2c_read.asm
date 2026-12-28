; I2C register read with repeated START. SCL=p0 SDA=p1, both open drain.
; Payload: address (W), register, address (R). Reads COUNT+1 bytes into the receipt.
; Ends with code 1 if a byte is not acknowledged.
.define Q 100                   ; clocks per quarter bit, 100 kHz at 40 MHz
.define COUNT 1
.period Q
.own p0,p1
.safe p0=z p1=z
        timer full
        ld y, 1
        wait p0, 1
        wait p1, 1              ; never start on a bus someone still holds
start:  set@ p1, 0
        set@ p0, 0
next:   pull osr
        ld x, 7
bits:   out@ p1, od, msb
        set@ p0, z
        wait p0, 1
        timer full
        sync
        set@ p0, 0
        jmp x--, bits
        set@ p1, z
        set@ p0, z
        wait p0, 1
        timer full
        in@ p1
        set@ p0, 0
        jmp b, nack
        jmp txe, read           ; address (R) was acknowledged
        jmp y--, next
        set@ p1, z              ; repeated START
        set@ p0, z
        wait p0, 1
        timer full
        jmp start
read:   ld y, COUNT
        mark                    ; from here the device may discard what it sends
rbyte:  ld x, 7
rbit:   set@ p0, z
        wait p0, 1
        timer full
        in@ p1, msb
        set@ p0, 0
        jmp x--, rbit
        push
        jmp y--, ack
        set@ p0, z              ; no acknowledge after the last byte
        wait p0, 1
        timer full
        sync
        set@ p0, 0
stop:   set@ p1, 0
        set@ p0, z
        wait p0, 1
        timer full
        set@ p1, z
        sync
        jmp y--, bad
        end
bad:    end 1
ack:    set@ p1, 0
        set@ p0, z
        wait p0, 1
        timer full
        sync
        set@ p0, 0
        set@ p1, z
        jmp rbyte
nack:   ld y, 1
        jmp stop
