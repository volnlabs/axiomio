; SPI controller, mode 0, MSB first, full duplex. SCK=p0 MOSI=p1 MISO=p2 CS=p3.
; Payload: bytes to send. Receipt data: bytes received.
.define HALF 20                 ; clocks per half bit, 1 MHz at 40 MHz
.period HALF
.own p0,p1,p3
.safe p0=0 p1=0 p3=1
        timer full
        set@ p3, 0
        mark
next:   pull osr
        ld x, 7
bits:   out p1, msb             ; data changes while the clock is low
        set@ p0, 1
        in p2, msb
        set@ p0, 0
        jmp x--, bits
        push
        jmp !txe, next
        sync
        set@ p3, 1
        end
