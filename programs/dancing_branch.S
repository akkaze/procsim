    .section .text
    .globl _start
_start:
    li t0, 0
    li t1, 64
    li a0, 0
loop:
    andi t2, t0, 3
    beq t2, zero, case_zero
    addi t2, t2, -1
    beq t2, zero, case_one
    addi t2, t2, -1
    beq t2, zero, case_two
    addi a0, a0, 7
    j next
case_zero:
    addi a0, a0, 1
    j next
case_one:
    addi a0, a0, 3
    j next
case_two:
    addi a0, a0, 5
next:
    addi t0, t0, 1
    blt t0, t1, loop
    ebreak
