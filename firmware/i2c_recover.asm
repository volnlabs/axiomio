; I2C bus recovery after an uncertain receipt. SCL=p0 SDA=p1.
; Clocks only until the device lets go of SDA, then START and STOP to reset it.
; Clocking further could shift a stray 0xFF into a half-written device.
; Ends with code 1 if SDA is still held after 9 clocks.
.define Q 100
.period Q
.own p0,p1
.safe p0=z p1=z
        timer full
        ld x, 9
try:    set@ p0, z
        wait p0, 1
        timer full
        in@ p1
        jmp b, free
        set@ p0, 0
        jmp x--, try
        end 1
free:   set@ p1, 0
        sync
        set@ p1, z
        sync
        end
