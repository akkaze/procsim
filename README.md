# procsim

[简体中文](README.zh.md)

![procsim live performance dashboard](assets/demo.gif)

*Live six-panel dashboard — throughput, front-end supply, ROB occupancy, branch
accuracy, cache hit rate and bottleneck breakdown. Recorded with
`python -m procsim --no-console-output --plot-gif assets/demo.gif programs/ipc_peak.S`.*

## Usage

procsim executes statically linked RV32IM/RV32F/RVV ELF executables. Assembly
sources live in `programs/` and are built with the `pyrvasm` package.
Instructions and data are loaded into a single byte-addressed main memory;
`ebreak` terminates the simulation.

```sh
make programs
python -m procsim programs/fib.elf
# or assemble and run the .S directly; the temporary ELF is deleted afterwards
python -m procsim programs/fib.S
# restrict the ISA for one run; FP instructions are then rejected as illegal
python -m procsim programs/fp_arithmetic.S --isa rv32im
```

Each run also writes the decoded instruction listing to `<elf>.disasm`; when
running a `.S` source directly, the listing is written next to it as
`<source>.disasm` and the generated ELF lives only in a temporary directory. Rebuild
the examples with the pure-Python `pyrvasm` assembler:

```sh
make programs
# or assemble one file directly
python -m rv_asm programs/fib.S -o programs/fib.elf
```

The assembler supports labels, `.text`/`.data`, `.word`, `.align`, absolute
`la`, `li`, `mv`, `j`, `bnez`/`beqz`, the RV32IM base instruction set, RV32F,
and the implemented RVV subset. It writes ELF32 directly, so no GNU or LLVM
toolchain is required.

## Layout

```text
procsim/
├── cli/          command-line entry point, simulation loop, report
├── config/       configuration-set loading
├── core/         clock, pipeline stage, logging, register primitives
├── isa/          Opcode enum, RV32IM/RV32F/RVV decoding, semantics, FP state
├── frontend/     fetch and decode stages
├── backend/      ROB, reservation station, LSQ, integer/vector/FP units
│   └── instructions/
│       ├── scalar/   scalar ALU, branch, jump, halt and floating instructions
│       ├── memory/   scalar load/store instructions
│       └── vector/   vector ALU and load/store instructions
├── branch/       static and dynamic branch predictors
├── cpu/          GPR/vector/FP register files, caches, processor assembly
├── soc/          system clock, AXI port, main memory, timed path
├── memory/       sparse memory, timed memory, AXI4 port, Ramulator2
└── program/      ELF loading and disassembly export
```

Decoded instructions and execution backends use the typed `Opcode` enum for
dispatch. Mnemonic strings are confined to assembler parsing and disassembly;
backend instruction implementations are categorized under `scalar/`, `memory/`,
and `vector/`.

The SoC owns the clock, AXI port, main memory, and timed memory path; the CPU
owns only its register file, pipeline, and L1I/L1D caches. The L1 caches live
under `cpu/cache/`, inside the CPU and before AXI.

Component frequencies and parameters, including CPU-local L1I/L1D caches, are
grouped under `configs/default/cpu/`, `configs/default/bus/`, and
`configs/default/mem/`. Pass `--config` to select a different configuration set.
Reported cycles and IPC always use the CPU clock.

`cpu/cpu.yaml` also sets the enabled ISA string, `isa: rv32imfv` by default.
The letters follow Spike's canonical order and select the I, M, F, and V groups;
an instruction from a disabled group fails decoding with
`instruction requires the F extension, but the configured ISA is rv32im`.
`--isa rv32imf` overrides the configured string for a single run. Only the
implemented groups are accepted, so strings such as `rv32imafdc` are rejected
at startup instead of silently ignoring A/D/C.

`cpu/pipeline.yaml` centralizes pipeline depth: `pipeline_depth` (number of
stages) and `stage_latency` (cycles per stage), plus
ALU, branch, jump, load/store, vector, and FP latencies
(`fp_div_latency`/`fp_sqrt_latency` for long-latency operations). Defaults match
the historical hard-coded delays, so timing changes only when the file changes.
L1I hit latency stays in `l1i.yaml`, and AXI/DRAM latency stays in the memory
configuration. The final report prints the active depths on its
`Pipeline Depth` line.

`bus/axi.yaml` sets `max_burst_beats` (16 by default, with an AXI4 range of
1–256). Cache-line read fills use critical-word-first WRAP bursts; dirty
writebacks use INCR, split at the configured beat limit and 4 KiB boundaries.
With the default 64-bit data bus, a 32 B cache line transfers as four beats.
Each L1 has four MSHRs, allowing different-line misses in parallel, same-line
merge, hit-under-miss, and early load completion when its required beats arrive.
Independent AXI requests are not merged. Final statistics report MSHR occupancy,
WRAP bursts, and DRAM transactions saved by bursting.

`register_file.yaml` configures the GPR banks and their per-bank read/write
ports. The default is four banks with two read ports and one write port each.
Register indices are mapped modulo the bank count. Dispatch reads are atomic:
an instruction remains in Decode and retries if any required bank is full. ROB
commit retains its head when the destination bank has no free write port. The
PC has an independent path and does not consume GPR ports. Final statistics
report read/write requests, accepted and denied requests, and bank conflicts.

## Out-of-order execution

The existing Tomasulo pipeline integrates the following mechanisms:

- The ROB register-alias table tracks register producers, while reservation
  stations wait for tagged operands and preserve in-order architectural commit.
- Configurable integer, branch, vector, and FP execution units act as parallel
  lanes. Static and BHT predictors steer fetch; mispredictions flush later work.
- Speculative loads may execute before older stores. Stores cannot modify
  memory until non-speculative. Byte-range overlap checks cover scalar and RVV
  accesses, including partially overlapping and initially unknown addresses.
- If an older store overlaps a completed younger speculative load, the ROB
  restarts fetch at that load and selectively discards only it and its younger
  instructions. Older ROB, execution, LSQ, and vector-configuration state is
  retained. Cancelled in-flight cache requests are drained without publishing
  results.
- L1 hit/miss, writeback, AXI burst, and Ramulator2 states determine dynamic
  memory completion latency rather than using a fixed memory delay.

Final statistics include speculative memory-order violations and the number of
integer/branch/vector/FP execution lanes. Replayed instructions are never
committed before replay, so they do not inflate the committed-instruction count.

## Debug logging

Pass `--debug` to enable structured [structlog](https://www.structlog.org/) debug
logs on stderr. Without this flag, debug events are filtered and normal console
and statistics output is unchanged.

```sh
python -m procsim programs/fib.elf --no-console-output --debug
```

Events include CPU cycle and clock-edge time, plus component-specific fields such
as PC, instruction string, ROB tag, register/bank, execution unit, memory UID,
and cache address. Fetch, Decode, ROB, ReservationStation, execution units,
BroadcastBus, LSQ, RegisterFile, L1 Cache, AXI, and Ramulator2 emit events for transfers, stalls,
port conflicts, execution, forwarding, branch resolution, cache hits/misses,
burst data beats, DRAM chunk retries, and commits. Use shell redirection such as `2>debug.log` to save the logs.

## Instructions

The processor implements RV32IM with the standard `x0`–`x31` register file,
byte addressing, and 32-bit wrapping. `x0` is hardwired to zero and writes to it
are discarded.

| Group        | Instructions                                              | Execution Cycles |
|:------------:| --------------------------------------------------------- |:----------------:|
| ALU          | add, sub, sll, slt, sltu, xor, srl, sra, or, and            | 2                |
| ALU immediate| addi, slti, sltiu, xori, ori, andi, slli, srli, srai        | 2                |
| Upper        | lui, auipc                                                 | 2                |
| Multiply     | mul, mulh, mulhsu, mulhu                                   | 2                |
| Divide       | div, divu, rem, remu                                       | 2                |
| Load         | lb, lh, lw, lbu, lhu                                       | 4 + L1D (+ AXI/DRAM miss) |
| Store        | sb, sh, sw                                                 | 4 + L1D (+ AXI/DRAM miss) |
| Branch       | beq, bne, blt, bge, bltu, bgeu                             | 2                |
| Jump         | jal                                                        | 1 (fetch redirect) |
| Jump register| jalr                                                       | 1 + ROB redirect |
| System       | fence, ecall, ebreak                                       | N/A              |

`ecall` and `ebreak` both terminate the simulation.

## Floating-point extension

RV32F single-precision arithmetic uses [`arpfloat`](https://pypi.org/project/arpfloat/)
as the IEEE 754 oracle. Values move through the pipeline as 32-bit bit patterns
and live in a dedicated `FpRegisterFile` (`f0`–`f31`) with its own banks, ports,
clock, and statistics, mirroring the vector register file.

| Group        | Instructions                                                | Execution Cycles |
|:------------:| ----------------------------------------------------------- |:----------------:|
| Load/store   | `flw`, `fsw`                                                 | 4 + L1D (+ AXI/DRAM miss) |
| Arithmetic   | `fadd.s`, `fsub.s`, `fmul.s`, `fdiv.s`, `fsqrt.s`            | 4 (div 10, sqrt 14) |
| Sign/min/max | `fsgnj.s`, `fsgnjn.s`, `fsgnjx.s`, `fmin.s`, `fmax.s`        | 4                |
| Fused        | `fmadd.s`, `fmsub.s`, `fnmadd.s`, `fnmsub.s`                 | 4                |
| Compare      | `feq.s`, `flt.s`, `fle.s`                                    | 4                |
| Convert      | `fcvt.w.s`, `fcvt.wu.s`, `fcvt.s.w`, `fcvt.s.wu`, `fmv.x.w`, `fmv.w.x`, `fclass.s` | 4 |
| CSR          | `frcsr`, `fscsr`, `frrm`, `fsrm`, `frflags`, `fsflags`, `fsrmi`, `fsflagsi` | commit-time |

Rounding is fixed to round-to-nearest, ties-to-even. Encodings with an `rm`
field other than 0 (RNE) or 7 (dynamic) are rejected at decode. `fcsr` is
architectural: `fflags` (NV/DZ/OF/UF/NX) and `frm` live in the ROB, FP
exception flags ride along with each result and accumulate only when that
instruction commits, and the `fr*`/`fs*` CSR instructions execute in program
order at commit. NaN results are canonicalized to `0x7fc00000`; `fcvt.w*.s`
saturates and sets NV for NaN and out-of-range values.
See `programs/fp_arithmetic.S` for a complete example.

```sh
python -m procsim programs/fp_arithmetic.S
```

## Vector extension

The first RVV phase implements the integer `e32, m1` subset with VLEN=128
(four 32-bit lanes per vector register):

| Group       | Instructions                                      |
|:-----------:| ------------------------------------------------- |
| Configuration | `vsetvli`, `vsetivli`, `vsetvl`                  |
| Unit-stride | `vle32.v`, `vse32.v`                              |
| Integer ALU | `vadd`, `vsub`, `vmul` with `.vv`, `.vx`, `.vi` (no `vmul.vi`) |
| Move        | `vmv.v.i`, `vmv.v.x`                              |

Only unmasked operations are supported. Vector registers are `v0`–`v31` in a
dedicated `VectorRegisterFile` composed of independent `VectorRegister` objects;
their banks, ports, clock, and statistics are separate from the scalar file.
Backend vector instructions share the `Vector` base class, which carries `vl`
and is the `VectorUnit` reservation-station capability. Vector ALU operations
execute in a `VectorUnit`, while vector loads and stores go through the existing
LSQ and L1D path. See `programs/vector_add.S` for a
complete example.

```sh
python -m procsim programs/vector_add.S
```
