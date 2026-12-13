    .section .text
    .globl _start
_start:
    la a0, a
    la a1, b
    la a4, out
    vsetivli t0, 4, e32, m1, ta, ma
    vle32.v v1, (a0)
    vle32.v v2, (a1)
    vadd.vv v3, v1, v2
    vse32.v v3, (a4)

    lw a0, 0(a4)
    lw t1, 4(a4)
    add a0, a0, t1
    lw t1, 8(a4)
    add a0, a0, t1
    lw t1, 12(a4)
    add a0, a0, t1
    ebreak

    .section .data
    .align 2
a:
    .word 1, 2, 3, 4
b:
    .word 10, 20, 30, 40
out:
    .word 0, 0, 0, 0
