; UART transmit, 8N1, LSB first. Payload: the bytes to send. TX = p0.
.define DIV 347                 ; 40 MHz / 115200
.period DIV
.own p0
.safe p0=1
        timer full
next:   pull osr
        ld x, 7
        set@ p0, 1              ; idle or stop bit
        mark
        set@ p0, 0              ; start bit
bits:   out@ p0
        jmp x--, bits
        jmp !txe, next
        set@ p0, 1              ; last stop bit
        sync
        end
