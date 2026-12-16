# IPC 上限微基准：每轮 31 条指令，同时压满整数 ALU、Load、FP 和向量单元。
# 4 个整数单元 / alu_latency=2 只能提供 2 IPC，因此必须混入其它执行单元；
# 循环体全部使用独立寄存器，避免数据相关，分支只占 1/31。
    .section .text
    .globl _start
_start:
    la a0, buf
    li t6, 1000
    vsetivli t4, 4, e32, m1, ta, ma
loop:
    addi t6, t6, -1        # 计数器放在循环体开头，尽早解除分支的操作数依赖
    lw x5, 0(a0)           # 7 条独立 Load，全部命中 L1D
    lw x6, 4(a0)
    lw x7, 8(a0)
    lw x8, 12(a0)
    lw x5, 16(a0)
    lw x6, 20(a0)
    lw x7, 24(a0)
    addi x11, x0, 1        # 17 条独立 ALU，目的寄存器在 4 个 Bank 间轮转
    addi x12, x0, 2
    addi x13, x0, 3
    addi x14, x0, 4
    addi x15, x0, 5
    addi x16, x0, 6
    addi x17, x0, 7
    addi x18, x0, 8
    addi x19, x0, 9
    addi x20, x0, 10
    addi x21, x0, 11
    addi x22, x0, 12
    addi x23, x0, 13
    addi x24, x0, 14
    addi x25, x0, 15
    addi x26, x0, 16
    addi x11, x0, 17
    fadd.s f1, f0, f0      # 2 条独立 FP
    fadd.s f2, f0, f0
    vadd.vv v4, v1, v2     # 3 条独立向量 ALU
    vadd.vv v5, v1, v2
    vadd.vv v6, v1, v2
    bne t6, x0, loop
    ebreak

    .section .data
    .align 2
buf:
    .word 1, 2, 3, 4, 5, 6, 7, 8
    .word 9, 10, 11, 12, 13, 14, 15, 16
