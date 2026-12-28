; I2C controller write with clock stretching. SCL=p0 SDA=p1, both open drain.
; Payload: address byte (R/W=0), then data. Ends with code 1 if a byte is not acknowledged.
.define Q 100                   ; clocks per quarter bit, 100 kHz at 40 MHz
.period Q
.own p0,p1
.safe p0=z p1=z
        timer full
        wait p0, 1
        wait p1, 1              ; never start on a bus someone still holds
        set@ p1, 0              ; START
        set@ p0, 0
next:   pull osr
        ld x, 7
bits:   out@ p1, od, msb
        set@ p0, z
        wait p0, 1              ; the device may stretch the clock
        timer full
        sync
        set@ p0, 0
        jmp x--, bits
        set@ p1, z              ; release SDA for the acknowledge bit
        set@ p0, z
        wait p0, 1
        timer full
        in@ p1
        set@ p0, 0
        jmp b, nack
        mark
        jmp !txe, next
        ld y, 0
stop:   set@ p1, 0
        set@ p0, z
        wait p0, 1
        timer full
        set@ p1, z              ; STOP
        sync
        jmp y--, bad
        end
bad:    end 1
nack:   ld y, 1
        jmp stop
