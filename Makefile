# CocoCode: BASIC written to order, for a CoCo with FujiNet
#   make                          the runner for the PC and cococode.dsk for the CoCo
#   make HOST=192.168.1.50:8643   the PC's address, built into the disk (default: this PC's)
#   make test                     everything that needs no model
CMOC ?= cmoc
DECB ?= decb
HOST ?= $(strip $(shell cat host.txt 2>/dev/null || (ip -4 -o route get 1.1.1.1 2>/dev/null | sed -n 's/.* src \([0-9.]*\).*/\1:8643/p')))
H := coco/hirestxt

all: build/cocorun server/examples.txt cococode.dsk

build/cocofuji: test/cocofuji.c server/coco_core.c
	mkdir -p build && gcc -O2 -w -o $@ test/cocofuji.c

build/cocorun: server/cocorun.c server/coco_core.c
	mkdir -p build && gcc -O2 -w -o $@ server/cocorun.c

server/examples.txt: train/more_programs.txt train/build_examples.py | build/cocorun
	python3 train/build_examples.py

build/config.h: FORCE
	@mkdir -p build; echo '#define BRIDGE_HOST "$(HOST)"' > $@.tmp; cmp -s $@.tmp $@ && rm $@.tmp || mv $@.tmp $@

$(H)/libhirestxt.a:
	$(MAKE) -C $(H) libhirestxt.a

build/cococode.bin: coco/src/cococode.c coco/src/fujinet.h build/config.h $(H)/libhirestxt.a
	$(CMOC) --coco -O2 -I coco/src -I $(H) -I build --org=2800 --limit=7A00 -o $@ coco/src/cococode.c -L $(H) -lhirestxt -L coco/lib -lfujinet-coco

# the client with a mark where the PC's address goes; app/disk.py puts it in
build/template.bin: coco/src/cococode.c coco/src/fujinet.h $(H)/libhirestxt.a
	mkdir -p build/t; echo '#define BRIDGE_HOST "@COCOCODE-HOST-GOES-HERE-AND-IS-40-LONG@"' > build/t/config.h
	$(CMOC) --coco -O2 -I coco/src -I $(H) -I build/t --org=2800 --limit=7A00 -o $@ coco/src/cococode.c -L $(H) -lhirestxt -L coco/lib -lfujinet-coco

cococode.dsk: build/cococode.bin coco/autoexec.bas
	rm -f $@; $(DECB) dskini $@
	$(DECB) copy -2 -b build/cococode.bin $@,COCOCODE.BIN
	$(DECB) copy -0 -a -t coco/autoexec.bas $@,AUTOEXEC.BAS
	$(DECB) copy -0 -a -t coco/autoexec.bas $@,COCOCODE.BAS
	@echo "The CoCo will look for the PC at $(HOST)"

build/cocorun-static: server/cocorun.c server/coco_core.c
	mkdir -p build && gcc -O2 -w -static -o $@ server/cocorun.c

# one file that installs CocoCode on a Linux PC
installer: all build/template.bin build/cocorun-static
	python3 pack/build.py

test: installer build/cocofuji
	python3 test/test_install.py & i=$$!; python3 test/test_window.py; w=$$?; wait $$i && exit $$w
	python3 test/test_disk.py & d=$$!; python3 test/test_tnfs.py && wait $$d
	python3 test/test_basic.py & a=$$!; python3 test/test_knowledge.py & b=$$!; python3 test/test_coco.py & c=$$!; wait $$a && wait $$b && wait $$c

FORCE:
.PHONY: all test installer FORCE
