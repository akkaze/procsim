PYTHON ?= python3
PROGRAMS := $(patsubst %.S,%.elf,$(wildcard programs/*.S))


default: install

install:
	$(PYTHON) -m pip install -r requirements.txt

accel:
	cargo build --release --manifest-path rust/Cargo.toml
	cp rust/target/release/lib_procsim_accel.so procsim/isa/_procsim_accel.so

programs: $(PROGRAMS)

programs/%.elf: programs/%.S
	$(PYTHON) -m rv_asm $< -o $@

.PHONY: default install accel programs
