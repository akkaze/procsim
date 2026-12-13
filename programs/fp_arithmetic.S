    .section .text
    .globl _start
_start:
    la t0, floats
    flw f1, 0(t0)
    flw f2, 4(t0)
    fadd.s f3, f1, f2
    fmadd.s f4, f1, f2, f3
    fsw f4, 8(t0)
    flw f5, 8(t0)
    fcvt.w.s a0, f5
    frflags a1
    frcsr a2
    add a3, a2, x0
    ebreak

    .section .data
    .align 2
floats:
    .word 0x3fc00000
    .word 0x40100000
    .word 0
