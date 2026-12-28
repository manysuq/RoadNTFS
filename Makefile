ifneq ($(KERNELRELEASE),)
obj-m := rust_ntfs.o
rust_ntfs-y := vfs.o parser.o
else
KDIR ?= /lib/modules/$(shell uname -r)/build
RUSTC ?= /usr/bin/rustc
.PHONY: all clean test bench rw-test journal-test resident-test create-test readstress resize-test nameedit-test diredit-test moveedit-test index-create-test index-resize-test index-name-test index-deep-test index-promote-test index-split-test index-dir-test index-crossleaf-test index-separator-test index-deepgrow-test
all:
	$(MAKE) -C $(KDIR) M=$(CURDIR) RUSTC=$(RUSTC) modules
clean:
	$(MAKE) -C $(KDIR) M=$(CURDIR) RUSTC=$(RUSTC) clean
test:
	scripts/test-vm.sh
bench:
	scripts/bench-vm.sh
rw-test:
	scripts/rw-test.sh
journal-test:
	python3 scripts/journal-test.py
resident-test:
	python3 scripts/resident-test.py
create-test:
	python3 scripts/create-test.py
resize-test:
	python3 scripts/resize-test.py
readstress:
	python3 scripts/readstress.py
nameedit-test:
	python3 scripts/nameedit-test.py
diredit-test:
	python3 scripts/diredit-test.py
moveedit-test:
	python3 scripts/moveedit-test.py
index-create-test:
	python3 scripts/index-create-test.py
index-resize-test:
	python3 scripts/index-resize-test.py
index-name-test:
	python3 scripts/index-name-test.py
index-deep-test:
	python3 scripts/index-deep-test.py
index-promote-test:
	python3 scripts/index-promote-test.py
index-split-test:
	python3 scripts/index-split-test.py
index-dir-test:
	python3 scripts/index-dir-test.py
	python3 scripts/index-dir-grow-test.py
index-crossleaf-test:
	python3 scripts/index-crossleaf-test.py
	python3 scripts/index-crossleaf-boundary-test.py
index-separator-test:
	python3 scripts/index-separator-test.py
index-deepgrow-test:
	python3 scripts/index-deepgrow-test.py
	python3 scripts/index-deepgrow-mass-test.py
endif

# Isolated test module; default "all" remains the original module. These
# targets never load a module, mount a volume or address a device.
ifeq ($(KERNELRELEASE),)
V4_LAB_DIR ?= $(CURDIR)/build/roadntfs-v4
.PHONY: v4-lab-source v4-lab-module
v4-lab-source:
	python3 "$(CURDIR)/research/native-f-source/stage.py" --out "$(V4_LAB_DIR)"
v4-lab-module: v4-lab-source
	$(MAKE) -C "$(KDIR)" M="$(abspath $(V4_LAB_DIR))" RUSTC="$(RUSTC)" $(if $(PAHOLE),PAHOLE="$(PAHOLE)",) modules
endif

ifeq ($(KERNELRELEASE),)
V4_CERT_DIR ?= $(CURDIR)/build/roadntfs-v4-cert
.PHONY: v4-cert-source v4-cert-module
v4-cert-source:
	python3 "$(CURDIR)/research/native-owner-cert/stage.py" --out "$(V4_CERT_DIR)"
v4-cert-module: v4-cert-source
	$(MAKE) -C "$(KDIR)" M="$(abspath $(V4_CERT_DIR))" RUSTC="$(RUSTC)" $(if $(PAHOLE),PAHOLE="$(PAHOLE)",) modules
endif

ifeq ($(KERNELRELEASE),)
V4_ELIDE_DIR ?= $(CURDIR)/build/roadntfs-v4-elide
.PHONY: v4-elide-source v4-elide-module
v4-elide-source:
	python3 "$(CURDIR)/research/native-home-elision/stage.py" --out "$(V4_ELIDE_DIR)"
v4-elide-module: v4-elide-source
	$(MAKE) -C "$(KDIR)" M="$(abspath $(V4_ELIDE_DIR))" RUSTC="$(RUSTC)" $(if $(PAHOLE),PAHOLE="$(PAHOLE)",) modules
endif
