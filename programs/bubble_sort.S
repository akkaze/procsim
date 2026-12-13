    .section .text
    .globl _start
_start:
    la t0, array
    li t1, 8
    addi t2, t1, -1
outer:
    li t3, 0
inner:
    slli t4, t3, 2
    add t4, t0, t4
    lw t5, 0(t4)
    lw t6, 4(t4)
    bge t6, t5, next
    sw t6, 0(t4)
    sw t5, 4(t4)
next:
    addi t3, t3, 1
    blt t3, t2, inner
    addi t2, t2, -1
    bnez t2, outer
    lw a0, 0(t0)
    lw a1, 28(t0)
    ebreak

    .data
    .align 2
array:
    .word 5, 3, 9, 1, 7, 2, 8, 4
