//! Hot-path RV32IMV instruction decoder exposed through PyO3.

use pyo3::prelude::*;

#[pymodule]
fn _procsim_accel(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_class::<Decoded>()?;
    module.add_function(wrap_pyfunction!(decode, module)?)?;
    Ok(())
}

#[pyfunction]
fn decode(word: u32) -> Decoded {
    rv_decode(word)
}

/// One decoded RV32IM/RV32F/RVV instruction word.
///
/// Fields that do not apply to an encoding use ``Option`` instead of a
/// sentinel value, so consumers never interpret magic numbers.
#[pyclass(get_all, frozen)]
#[derive(Clone)]
pub struct Decoded {
    pub op: Option<i32>,
    pub rd: Option<i32>,
    pub rs1: Option<i32>,
    pub rs2: Option<i32>,
    pub rs3: Option<i32>,
    pub imm: i32,
    pub vtype: Option<i32>,
    pub error: Option<i32>,
}

pub const ERR_NONE: i32 = 0;
pub const ERR_COMPRESSED: i32 = 1;
pub const ERR_UNSUPPORTED_VECTOR: i32 = 2;
pub const ERR_MASKED_VECTOR: i32 = 3;
pub const ERR_VECTOR_LOAD_ENCODING: i32 = 4;
pub const ERR_MASKED_VECTOR_LOAD: i32 = 5;
pub const ERR_VECTOR_STORE_ENCODING: i32 = 6;
pub const ERR_MASKED_VECTOR_STORE: i32 = 7;
pub const ERR_ILLEGAL: i32 = 8;
pub const ERR_FP_ENCODING: i32 = 9;

pub const LUI: i32 = 0;
pub const AUIPC: i32 = 1;
pub const JAL: i32 = 2;
pub const JALR: i32 = 3;
pub const BEQ: i32 = 4;
pub const BNE: i32 = 5;
pub const BLT: i32 = 6;
pub const BGE: i32 = 7;
pub const BLTU: i32 = 8;
pub const BGEU: i32 = 9;
pub const LB: i32 = 10;
pub const LH: i32 = 11;
pub const LW: i32 = 12;
pub const LBU: i32 = 13;
pub const LHU: i32 = 14;
pub const SB: i32 = 15;
pub const SH: i32 = 16;
pub const SW: i32 = 17;
pub const ADDI: i32 = 18;
pub const SLTI: i32 = 19;
pub const SLTIU: i32 = 20;
pub const XORI: i32 = 21;
pub const ORI: i32 = 22;
pub const ANDI: i32 = 23;
pub const SLLI: i32 = 24;
pub const SRLI: i32 = 25;
pub const SRAI: i32 = 26;
pub const ADD: i32 = 27;
pub const SUB: i32 = 28;
pub const SLL: i32 = 29;
pub const SLT: i32 = 30;
pub const SLTU: i32 = 31;
pub const XOR: i32 = 32;
pub const SRL: i32 = 33;
pub const SRA: i32 = 34;
pub const OR: i32 = 35;
pub const AND: i32 = 36;
pub const MUL: i32 = 37;
pub const MULH: i32 = 38;
pub const MULHSU: i32 = 39;
pub const MULHU: i32 = 40;
pub const DIV: i32 = 41;
pub const DIVU: i32 = 42;
pub const REM: i32 = 43;
pub const REMU: i32 = 44;
pub const FENCE: i32 = 45;
pub const ECALL: i32 = 46;
pub const EBREAK: i32 = 47;
pub const VSETVLI: i32 = 48;
pub const VSETIVLI: i32 = 49;
pub const VSETVL: i32 = 50;
pub const VADD_VV: i32 = 51;
pub const VADD_VX: i32 = 52;
pub const VADD_VI: i32 = 53;
pub const VSUB_VV: i32 = 54;
pub const VSUB_VX: i32 = 55;
pub const VSUB_VI: i32 = 56;
pub const VMUL_VV: i32 = 57;
pub const VMUL_VX: i32 = 58;
pub const VMV_V_I: i32 = 59;
pub const VMV_V_X: i32 = 60;
pub const VLE32_V: i32 = 61;
pub const VSE32_V: i32 = 62;
pub const FLW: i32 = 63;
pub const FSW: i32 = 64;
pub const FADD_S: i32 = 65;
pub const FSUB_S: i32 = 66;
pub const FMUL_S: i32 = 67;
pub const FDIV_S: i32 = 68;
pub const FSQRT_S: i32 = 69;
pub const FSGNJ_S: i32 = 70;
pub const FSGNJN_S: i32 = 71;
pub const FSGNJX_S: i32 = 72;
pub const FMIN_S: i32 = 73;
pub const FMAX_S: i32 = 74;
pub const FEQ_S: i32 = 75;
pub const FLT_S: i32 = 76;
pub const FLE_S: i32 = 77;
pub const FCLASS_S: i32 = 78;
pub const FCVT_W_S: i32 = 79;
pub const FCVT_WU_S: i32 = 80;
pub const FCVT_S_W: i32 = 81;
pub const FCVT_S_WU: i32 = 82;
pub const FMV_X_W: i32 = 83;
pub const FMV_W_X: i32 = 84;
pub const FMADD_S: i32 = 85;
pub const FMSUB_S: i32 = 86;
pub const FNMADD_S: i32 = 87;
pub const FNMSUB_S: i32 = 88;
pub const FRCSR: i32 = 89;
pub const FSCSR: i32 = 90;
pub const FRRM: i32 = 91;
pub const FSRM: i32 = 92;
pub const FRFLAGS: i32 = 93;
pub const FSFLAGS: i32 = 94;
pub const FSRMI: i32 = 95;
pub const FSFLAGSI: i32 = 96;

fn sign_extend(value: u32, width: u32) -> i32 {
    let shift = 32 - width;
    ((value << shift) as i32) >> shift
}

fn empty() -> Decoded {
    Decoded {
        op: None,
        rd: None,
        rs1: None,
        rs2: None,
        rs3: None,
        imm: 0,
        vtype: None,
        error: None,
    }
}

fn rv_decode(word: u32) -> Decoded {
    let mut decoded = empty();
    if word & 0x3 != 0x3 {
        decoded.error = Some(ERR_COMPRESSED);
        return decoded;
    }

    let opcode = word & 0x7f;
    let rd = ((word >> 7) & 31) as i32;
    let funct3 = (word >> 12) & 7;
    let rs1 = ((word >> 15) & 31) as i32;
    let rs2 = ((word >> 20) & 31) as i32;
    let funct7 = (word >> 25) & 0x7f;

    if opcode == 0x37 {
        decoded.op = Some(LUI);
        decoded.rd = Some(rd);
        decoded.imm = (word & 0xfffff000) as i32;
        return decoded;
    }
    if opcode == 0x17 {
        decoded.op = Some(AUIPC);
        decoded.rd = Some(rd);
        decoded.imm = (word & 0xfffff000) as i32;
        return decoded;
    }
    if opcode == 0x6f {
        let immediate = (((word >> 31) & 1) << 20)
            | (((word >> 12) & 0xff) << 12)
            | (((word >> 20) & 1) << 11)
            | (((word >> 21) & 0x3ff) << 1);
        decoded.op = Some(JAL);
        decoded.rd = Some(rd);
        decoded.imm = sign_extend(immediate, 21);
        return decoded;
    }
    if opcode == 0x67 && funct3 == 0 {
        decoded.op = Some(JALR);
        decoded.rd = Some(rd);
        decoded.rs1 = Some(rs1);
        decoded.imm = sign_extend(word >> 20, 12);
        return decoded;
    }
    if opcode == 0x63 {
        let operation = match funct3 {
            0 => Some(BEQ),
            1 => Some(BNE),
            4 => Some(BLT),
            5 => Some(BGE),
            6 => Some(BLTU),
            7 => Some(BGEU),
            _ => None,
        };
        if let Some(operation) = operation {
            let immediate = (((word >> 31) & 1) << 12)
                | (((word >> 7) & 1) << 11)
                | (((word >> 25) & 0x3f) << 5)
                | (((word >> 8) & 0xf) << 1);
            decoded.op = Some(operation);
            decoded.rs1 = Some(rs1);
            decoded.rs2 = Some(rs2);
            decoded.imm = sign_extend(immediate, 13);
            return decoded;
        }
    }
    if opcode == 0x03 {
        let operation = match funct3 {
            0 => Some(LB),
            1 => Some(LH),
            2 => Some(LW),
            4 => Some(LBU),
            5 => Some(LHU),
            _ => None,
        };
        if let Some(operation) = operation {
            decoded.op = Some(operation);
            decoded.rd = Some(rd);
            decoded.rs1 = Some(rs1);
            decoded.imm = sign_extend(word >> 20, 12);
            return decoded;
        }
    }
    if opcode == 0x23 {
        let operation = match funct3 {
            0 => Some(SB),
            1 => Some(SH),
            2 => Some(SW),
            _ => None,
        };
        if let Some(operation) = operation {
            let immediate = ((word >> 25) << 5) | ((word >> 7) & 31);
            decoded.op = Some(operation);
            decoded.rs1 = Some(rs1);
            decoded.rs2 = Some(rs2);
            decoded.imm = sign_extend(immediate, 12);
            return decoded;
        }
    }
    if opcode == 0x13 {
        let mut operation: Option<i32> = None;
        let mut value = sign_extend(word >> 20, 12);
        match funct3 {
            0 => operation = Some(ADDI),
            2 => operation = Some(SLTI),
            3 => operation = Some(SLTIU),
            4 => operation = Some(XORI),
            6 => operation = Some(ORI),
            7 => operation = Some(ANDI),
            1 => {
                if funct7 == 0 {
                    operation = Some(SLLI);
                    value = rs2;
                }
            }
            5 => {
                if funct7 == 0 {
                    operation = Some(SRLI);
                    value = rs2;
                } else if funct7 == 0x20 {
                    operation = Some(SRAI);
                    value = rs2;
                }
            }
            _ => {}
        }
        if let Some(operation) = operation {
            decoded.op = Some(operation);
            decoded.rd = Some(rd);
            decoded.rs1 = Some(rs1);
            decoded.imm = value;
            return decoded;
        }
    }
    if opcode == 0x33 {
        let operation = if funct7 == 1 {
            match funct3 {
                0 => Some(MUL),
                1 => Some(MULH),
                2 => Some(MULHSU),
                3 => Some(MULHU),
                4 => Some(DIV),
                5 => Some(DIVU),
                6 => Some(REM),
                7 => Some(REMU),
                _ => None,
            }
        } else {
            match (funct3, funct7) {
                (0, 0) => Some(ADD),
                (0, 0x20) => Some(SUB),
                (1, 0) => Some(SLL),
                (2, 0) => Some(SLT),
                (3, 0) => Some(SLTU),
                (4, 0) => Some(XOR),
                (5, 0) => Some(SRL),
                (5, 0x20) => Some(SRA),
                (6, 0) => Some(OR),
                (7, 0) => Some(AND),
                _ => None,
            }
        };
        if let Some(operation) = operation {
            decoded.op = Some(operation);
            decoded.rd = Some(rd);
            decoded.rs1 = Some(rs1);
            decoded.rs2 = Some(rs2);
            return decoded;
        }
    }
    if opcode == 0x07 && funct3 == 2 {
        decoded.op = Some(FLW);
        decoded.rd = Some(rd);
        decoded.rs1 = Some(rs1);
        decoded.imm = sign_extend(word >> 20, 12);
        return decoded;
    }
    if opcode == 0x27 && funct3 == 2 {
        let immediate = ((word >> 25) << 5) | ((word >> 7) & 31);
        decoded.op = Some(FSW);
        decoded.rs1 = Some(rs1);
        decoded.rs2 = Some(rs2);
        decoded.imm = sign_extend(immediate, 12);
        return decoded;
    }
    if opcode == 0x43 || opcode == 0x47 || opcode == 0x4b || opcode == 0x4f {
        return decode_fp_fused(word, opcode, rd, rs1, rs2, funct3, decoded);
    }
    if opcode == 0x53 {
        return decode_fp_alu(rd, rs1, rs2, funct3, funct7, decoded);
    }
    if opcode == 0x73 {
        let csr = word >> 20;
        if (csr == 0x001 || csr == 0x002 || csr == 0x003) && funct3 != 0 {
            return decode_fp_csr(word, rd, rs1, funct3, decoded);
        }
    }
    if opcode == 0x57 {
        if funct3 == 7 {
            if funct7 == 0x40 {
                decoded.op = Some(VSETVL);
                decoded.rd = Some(rd);
                decoded.rs1 = Some(rs1);
                decoded.rs2 = Some(rs2);
                return decoded;
            }
            if word >> 30 == 3 {
                decoded.op = Some(VSETIVLI);
                decoded.rd = Some(rd);
                decoded.imm = ((word >> 15) & 0x1f) as i32;
                decoded.vtype = Some(((word >> 20) & 0x3ff) as i32);
                return decoded;
            }
            decoded.op = Some(VSETVLI);
            decoded.rd = Some(rd);
            decoded.rs1 = Some(rs1);
            decoded.vtype = Some(((word >> 20) & 0x7ff) as i32);
            return decoded;
        }
        return decode_vector_alu(word, rd, rs1, rs2, funct3, decoded);
    }
    if opcode == 0x07 && funct3 == 6 {
        if (word >> 29) & 0x7 != 0 || (word >> 28) & 1 != 0 || (word >> 26) & 0x3 != 0 {
            decoded.error = Some(ERR_VECTOR_LOAD_ENCODING);
            return decoded;
        }
        if (word >> 25) & 1 == 0 {
            decoded.error = Some(ERR_MASKED_VECTOR_LOAD);
            return decoded;
        }
        decoded.op = Some(VLE32_V);
        decoded.rd = Some(rd);
        decoded.rs1 = Some(rs1);
        return decoded;
    }
    if opcode == 0x27 && funct3 == 6 {
        if (word >> 29) & 0x7 != 0 || (word >> 28) & 1 != 0 || (word >> 26) & 0x3 != 0 {
            decoded.error = Some(ERR_VECTOR_STORE_ENCODING);
            return decoded;
        }
        if (word >> 25) & 1 == 0 {
            decoded.error = Some(ERR_MASKED_VECTOR_STORE);
            return decoded;
        }
        decoded.op = Some(VSE32_V);
        decoded.rs1 = Some(rs1);
        decoded.rs2 = Some(rd);
        return decoded;
    }
    if opcode == 0x0f && funct3 == 0 {
        decoded.op = Some(FENCE);
        return decoded;
    }
    if word == 0x00000073 {
        decoded.op = Some(ECALL);
        return decoded;
    }
    if word == 0x00100073 {
        decoded.op = Some(EBREAK);
        return decoded;
    }
    decoded.error = Some(ERR_ILLEGAL);
    decoded
}

fn decode_fp_fused(
    word: u32,
    opcode: u32,
    rd: i32,
    rs1: i32,
    rs2: i32,
    funct3: u32,
    mut decoded: Decoded,
) -> Decoded {
    if (word >> 25) & 0x3 != 0 || (funct3 != 0 && funct3 != 7) {
        decoded.error = Some(ERR_FP_ENCODING);
        return decoded;
    }
    decoded.op = Some(match opcode {
        0x43 => FMADD_S,
        0x47 => FMSUB_S,
        0x4b => FNMSUB_S,
        _ => FNMADD_S,
    });
    decoded.rd = Some(rd);
    decoded.rs1 = Some(rs1);
    decoded.rs2 = Some(rs2);
    decoded.rs3 = Some(((word >> 27) & 0x1f) as i32);
    decoded
}

fn decode_fp_alu(
    rd: i32,
    rs1: i32,
    rs2: i32,
    funct3: u32,
    funct7: u32,
    mut decoded: Decoded,
) -> Decoded {
    let arithmetic = match funct7 {
        0x00 => Some(FADD_S),
        0x04 => Some(FSUB_S),
        0x08 => Some(FMUL_S),
        0x0c => Some(FDIV_S),
        _ => None,
    };
    if let Some(operation) = arithmetic {
        if funct3 != 0 && funct3 != 7 {
            decoded.error = Some(ERR_FP_ENCODING);
            return decoded;
        }
        decoded.op = Some(operation);
        decoded.rd = Some(rd);
        decoded.rs1 = Some(rs1);
        decoded.rs2 = Some(rs2);
        return decoded;
    }
    if funct7 == 0x2c && rs2 == 0 && (funct3 == 0 || funct3 == 7) {
        decoded.op = Some(FSQRT_S);
        decoded.rd = Some(rd);
        decoded.rs1 = Some(rs1);
        return decoded;
    }
    if funct7 == 0x10 && funct3 <= 2 {
        decoded.op = Some(match funct3 {
            0 => FSGNJ_S,
            1 => FSGNJN_S,
            _ => FSGNJX_S,
        });
        decoded.rd = Some(rd);
        decoded.rs1 = Some(rs1);
        decoded.rs2 = Some(rs2);
        return decoded;
    }
    if funct7 == 0x14 && funct3 <= 1 {
        decoded.op = Some(if funct3 == 0 { FMIN_S } else { FMAX_S });
        decoded.rd = Some(rd);
        decoded.rs1 = Some(rs1);
        decoded.rs2 = Some(rs2);
        return decoded;
    }
    if funct7 == 0x50 && funct3 <= 2 {
        decoded.op = Some(match funct3 {
            0 => FLE_S,
            1 => FLT_S,
            _ => FEQ_S,
        });
        decoded.rd = Some(rd);
        decoded.rs1 = Some(rs1);
        decoded.rs2 = Some(rs2);
        return decoded;
    }
    if (funct7 == 0x60 || funct7 == 0x68) && rs2 <= 1 {
        if funct3 != 0 && funct3 != 7 {
            decoded.error = Some(ERR_FP_ENCODING);
            return decoded;
        }
        decoded.op = Some(match (funct7, rs2) {
            (0x60, 0) => FCVT_W_S,
            (0x60, _) => FCVT_WU_S,
            (_, 0) => FCVT_S_W,
            _ => FCVT_S_WU,
        });
        decoded.rd = Some(rd);
        decoded.rs1 = Some(rs1);
        return decoded;
    }
    if funct7 == 0x70 && rs2 == 0 {
        if funct3 == 0 {
            decoded.op = Some(FMV_X_W);
            decoded.rd = Some(rd);
            decoded.rs1 = Some(rs1);
            return decoded;
        }
        if funct3 == 1 {
            decoded.op = Some(FCLASS_S);
            decoded.rd = Some(rd);
            decoded.rs1 = Some(rs1);
            return decoded;
        }
    }
    if funct7 == 0x78 && rs2 == 0 && funct3 == 0 {
        decoded.op = Some(FMV_W_X);
        decoded.rd = Some(rd);
        decoded.rs1 = Some(rs1);
        return decoded;
    }
    decoded.error = Some(ERR_FP_ENCODING);
    decoded
}

fn decode_fp_csr(
    word: u32,
    rd: i32,
    rs1: i32,
    funct3: u32,
    mut decoded: Decoded,
) -> Decoded {
    let csr = word >> 20;
    if funct3 == 2 && rs1 == 0 {
        decoded.op = Some(match csr {
            0x001 => FRFLAGS,
            0x002 => FRRM,
            _ => FRCSR,
        });
        decoded.rd = Some(rd);
        return decoded;
    }
    if funct3 == 1 {
        decoded.op = Some(match csr {
            0x001 => FSFLAGS,
            0x002 => FSRM,
            _ => FSCSR,
        });
        decoded.rd = Some(rd);
        decoded.rs1 = Some(rs1);
        return decoded;
    }
    if funct3 == 5 && csr != 0x003 {
        decoded.op = Some(if csr == 0x001 { FSFLAGSI } else { FSRMI });
        decoded.rd = Some(rd);
        decoded.imm = rs1;
        return decoded;
    }
    decoded.error = Some(ERR_FP_ENCODING);
    decoded
}

fn decode_vector_alu(
    word: u32,
    rd: i32,
    rs1: i32,
    rs2: i32,
    funct3: u32,
    mut decoded: Decoded,
) -> Decoded {
    let funct6 = (word >> 26) & 0x3f;
    if (word >> 25) & 1 == 0 {
        decoded.error = Some(ERR_MASKED_VECTOR);
        return decoded;
    }
    let operation = match (funct3, funct6) {
        (0, 0x00) => VADD_VV,
        (0, 0x02) => VSUB_VV,
        (2, 0x25) => VMUL_VV,
        (3, 0x00) => VADD_VI,
        (3, 0x02) => VSUB_VI,
        (4, 0x00) => VADD_VX,
        (4, 0x02) => VSUB_VX,
        (6, 0x25) => VMUL_VX,
        (3, 0x17) => VMV_V_I,
        (4, 0x17) => VMV_V_X,
        _ => {
            decoded.error = Some(ERR_UNSUPPORTED_VECTOR);
            return decoded;
        }
    };
    decoded.op = Some(operation);
    if operation == VMV_V_I {
        decoded.rd = Some(rd);
        decoded.imm = sign_extend((rs1 & 31) as u32, 5);
    } else if operation == VMV_V_X {
        decoded.rd = Some(rd);
        decoded.rs1 = Some(rs1);
    } else if operation == VADD_VI || operation == VSUB_VI {
        decoded.rd = Some(rd);
        decoded.rs2 = Some(rs2);
        decoded.imm = sign_extend((rs1 & 31) as u32, 5);
    } else {
        decoded.rd = Some(rd);
        decoded.rs1 = Some(rs1);
        decoded.rs2 = Some(rs2);
    }
    decoded
}
