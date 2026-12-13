    .section .text
    .globl _start
_start:
    la t0, array_a
    la t1, array_b
    li t2, 0
    li t3, 8
    li a0, 0
loop:
    lw t4, 0(t0)
    lw t5, 0(t1)
    mul t4, t4, t5
    add a0, a0, t4
    addi t0, t0, 4
    addi t1, t1, 4
    addi t2, t2, 1
    blt t2, t3, loop
    rem t6, a0, t3
    ebreak

    .data
    .align 2
array_a:
    .word 1, 2, 3, 4, 5, 6, 7, 8
array_b:
    .word 1, 2, 3, 4, 5, 6, 7, 8
