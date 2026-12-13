    .section .text
    .globl _start
_start:
    la t0, array_a
    la t1, array_b
    la t2, array_c
    li t3, 0
    li t4, 32
loop:
    lw t5, 0(t0)
    lw t6, 0(t1)
    add t5, t5, t6
    sw t5, 0(t2)
    addi t0, t0, 4
    addi t1, t1, 4
    addi t2, t2, 4
    addi t3, t3, 4
    blt t3, t4, loop
    lw a0, -4(t2)
    ebreak

    .data
    .align 2
array_a:
    .word 0, 1, 2, 3, 4, 5, 6, 7
array_b:
    .word 0, 2, 4, 6, 8, 10, 12, 14
array_c:
    .word 0, 0, 0, 0, 0, 0, 0, 0
