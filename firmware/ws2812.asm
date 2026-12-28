; WS2812 (NeoPixel) LED chain, added after the RTL freeze. DATA = p0.
; Payload: 3 bytes per LED, green first. Timing at 40 MHz: 1.125 us per bit.
.period 15                      ; 0.375 us, a third of a bit
.own p0
.safe p0=0
        timer full
        mark
next:   pull osr
        ld x, 7
bits:   set@ p0, 1              ; always high for the first third
        out@ p0, msb            ; the data decides the middle third
        set@ p0, 0              ; always low for the last third
        jmp x--, bits
        jmp !txe, next
        ld y, 9                 ; latch: more than 50 us low
gap:    dly 250
        jmp y--, gap
        end
