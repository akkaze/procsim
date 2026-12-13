    .section .text
    .globl _start
_start:
    li t0, 10
    li t1, 0
    li t2, 1
    li t3, 0
loop:
    add t4, t1, t2
    mv t1, t2
    mv t2, t4
    addi t3, t3, 1
    blt t3, t0, loop
    mv a0, t2
    ebreak
