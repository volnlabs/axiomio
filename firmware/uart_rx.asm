; UART receive one byte, 8N1. RX = p1. Ends with code 1 on a framing error.
.define DIV 347
.period DIV
        wait p1, 1
        wait p1, 0              ; start edge
        timer half
        sync                    ; middle of the start bit
        ld x, 7
bits:   in@ p1
        jmp x--, bits
        push
        in@ p1                  ; stop bit
        jmp b, good
        end 1
good:   end
