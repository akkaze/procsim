PYTHON ?= python3
PROGRAMS := $(patsubst %.S,%.elf,$(wildcard programs/*.S))


default: install

install:
	$(PYTHON) -m pip install -r requirements.txt

mypyc:
	$(PYTHON) setup.py build_ext --inplace

clean-mypyc:
	find procsim -name '*.so' -delete
	rm -f *__mypyc*.so

programs: $(PROGRAMS)

programs/%.elf: programs/%.S
	$(PYTHON) -m rv_asm $< -o $@

.PHONY: default install mypyc clean-mypyc programs
