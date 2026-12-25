ifneq ($(KERNELRELEASE),)
obj-m := rust_ntfs.o
rust_ntfs-y := vfs.o parser.o
else
KDIR ?= /lib/modules/$(shell uname -r)/build
RUSTC ?= /usr/bin/rustc
.PHONY: all clean test bench
all:
	$(MAKE) -C $(KDIR) M=$(CURDIR) RUSTC=$(RUSTC) modules
clean:
	$(MAKE) -C $(KDIR) M=$(CURDIR) RUSTC=$(RUSTC) clean
test:
	scripts/test-vm.sh
bench:
	scripts/bench-vm.sh
endif
