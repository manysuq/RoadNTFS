ifneq ($(KERNELRELEASE),)
obj-m := rust_ntfs.o
rust_ntfs-y := vfs.o parser.o
else
KDIR ?= /lib/modules/$(shell uname -r)/build
RUSTC ?= /usr/bin/rustc
.PHONY: all clean test bench rw-test journal-test resident-test create-test readstress resize-test nameedit-test diredit-test moveedit-test index-create-test index-resize-test index-name-test index-deep-test index-promote-test index-split-test index-dir-test index-crossleaf-test mft-init-test ea-test ea-split-test wof-test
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
mft-init-test:
	python3 scripts/mft-init-test.py
ea-test:
	python3 scripts/ea-test.py
ea-split-test:
	python3 scripts/ea-split-test.py
wof-test:
	python3 scripts/wof-test.py
endif

.PHONY: wof-large-test
wof-large-test:
	python3 scripts/wof-large-test.py

.PHONY: wof-lzx-test
wof-lzx-test:
	python3 scripts/wof-lzx-test.py --wimlib "$(WIMLIB)"

.PHONY: wof-listed-test
wof-listed-test:
	python3 scripts/wof-listed-test.py

.PHONY: wof-xpress-oracle-test wof-geometry-test wof-extra-ads-test wof-frag-many-test wof-bench wof-bench-varied
wof-xpress-oracle-test:
	python3 scripts/wof-xpress-oracle-test.py --wimlib "$(WIMLIB)"

wof-geometry-test:
	python3 scripts/wof-geometry-test.py

wof-extra-ads-test:
	python3 scripts/wof-extra-ads-test.py

wof-frag-many-test:
	python3 scripts/wof-frag-many-test.py

wof-bench:
	python3 scripts/wof-bench.py --wimlib "$(WIMLIB)"

wof-bench-varied:
	python3 scripts/wof-bench-varied.py --wimlib "$(WIMLIB)"
