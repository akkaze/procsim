    .section .text
    .globl _start
_start:
    li t0, 1
    li t1, 2
    li t2, 3
    li t3, 4
    li t4, 5
    li t5, 6
    li s0, 0
    addi s1, t0, 10
    addi s2, t1, 20
    addi s3, t2, 30
    addi s4, t3, 40
    addi s5, t4, 50
    addi s6, t5, 60
    add s0, s1, s2
    add s0, s0, s3
    add s0, s0, s4
    add s0, s0, s5
    add s0, s0, s6
    li s7, 10
    add s0, s0, s7
    addi s0, s0, 12
    mv a0, s0
    ebreak
