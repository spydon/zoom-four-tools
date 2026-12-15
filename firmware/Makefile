# Custom firmware for the Zoom FOUR series (A1, G1, G1X, B1, B1X FOUR). See README.md.
#
#   make                    the base firmware: build/<model>-<version>/base.bin, identical to stock
#   make MODS=knob-remap    the base with mods applied: build/<model>-<version>/knob-remap.bin
#   make STOCK=file ...     which stock firmware: a flash backup of the pedal, or one of Zoom's updater zips
#                           (default: the only backup in ../zoom-four-updater/backups)
#   make PROGRAM=file ...   with the main program of that other stock firmware (see "Another model's program")
#   make toolchain          the cross compiler mods need (about ten minutes, once)
#   make packages           fetch Zoom's G1/G1X/B1/B1X FOUR v2.00 updaters into ../zoom-four-updater/downloads
#   make disasm             main.dis, the annotated disassembly of the stock main program
#   make test

STOCK ?=
MODS ?=
PROGRAM ?=
ZFW = python3 tools/zfw.py $(if $(STOCK),--stock $(STOCK)) $(if $(PROGRAM),--program $(PROGRAM))

DOWNLOADS = ../zoom-four-updater/downloads
ZOOM = https://zoomcorp.com/documents
PACKAGES = 57/G1_FOUR 56/G1X_FOUR 136/B1_FOUR 138/B1X_FOUR

.PHONY: all toolchain packages disasm unpack info test clean

all:
	$(ZFW) build $(MODS)

toolchain:
	tools/build-toolchain.sh

packages:
	mkdir -p $(DOWNLOADS)
	for p in $(PACKAGES); do \
		f=$(DOWNLOADS)/$${p#*/}_v2.00_Mac_E.zip; \
		test -f $$f || curl -fL -o $$f $(ZOOM)/$${p}_v2.00_Mac_E.zip || exit 1; \
	done

disasm:
	$(ZFW) disasm

unpack:
	$(ZFW) unpack

info:
	$(ZFW) info --memory

test:
	python3 -m unittest -v

clean:
	rm -rf build
