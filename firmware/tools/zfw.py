#!/usr/bin/env python3
"""Build custom firmware for the Zoom FOUR series (A1, G1, G1X, B1, B1X FOUR) from the stock firmware:
a backup of the pedal's own flash, or one of Zoom's updater packages.

The pedal's main program is a TI AIS boot image: a list of sections that the bootloader copies into RAM
before it jumps to the entry point. This tool takes that image apart, lets mods change it (byte patches,
function hooks, new code compiled from C or assembly and loaded as one more section) and puts it back
together as a flash image that ``zoom_four_updater.py restore`` can write.

With no mods the result is byte for byte the stock image: that is the base firmware. What the tool knows
about a stock main program (addresses, names, free RAM) is in base/*.toml; the one that fits is found by
the program's hash, so the same mods build for every model whose firmware has a base.

Python 3.11+, standard library only. Hooks and compiled code need the tic6x-none-elf toolchain
(tools/build-toolchain.sh). See ../README.md.
"""

from __future__ import annotations

import argparse
import hashlib
import re
import shlex
import shutil
import struct
import subprocess
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Optional, Sequence

HERE = Path(__file__).resolve().parent.parent  # firmware/
BASE_DIR = HERE / "base"
UPDATER_DIR = HERE.parent / "zoom-four-updater"
BACKUPS_DIR = UPDATER_DIR / "backups"
DEFAULT_BUILD = HERE / "build"
MODS_DIR = HERE / "mods"
SDK_DIR = HERE / "sdk"
TARGET = "tic6x-none-elf"

MAIN_INFO_VERSION = 0xFE0
MAIN_INFO_MARK = 0xFF0
MAIN_INFO_MARK_TEXT = b"Zoom Corporation"

FLASH_SIZE = 0xC0000
# The pedal's identity is data: at this offset of the preset region every image has 6E 00 <model> 00 (the
# id the pedal reports over MIDI) and after it the model's name as the display shows it.
MODEL_ID = 0xA000
MODELS = {0x0C: "G1 FOUR", 0x0D: "G1X FOUR", 0x0E: "B1 FOUR", 0x0F: "B1X FOUR", 0x10: "GCE-3", 0x11: "A1 FOUR",
          0x12: "A1X FOUR"}


class FwError(Exception):
    """Anything that stops a build: a wrong backup, a bad mod, a patch that does not fit."""


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# ------------------------------------------------------------------ AIS boot images

AIS_MAGIC = 0x41504954  # "TIPA" in the file
OP_LOAD = 0x58535901
OP_JUMP = 0x58535905
OP_JUMP_CLOSE = 0x58535906
OP_FILL = 0x5853590A
OP_FUNCTION = 0x5853590D
OP_SEQ_READ = 0x58535963
OP_NAMES = {OP_LOAD: "load", OP_JUMP: "jump", OP_JUMP_CLOSE: "jump+close", OP_FILL: "fill",
            OP_FUNCTION: "function", OP_SEQ_READ: "sequential read"}


@dataclass
class Cmd:
    """One AIS command. ``args`` are its 32-bit operands; a load also has ``data``."""

    op: int
    args: tuple[int, ...] = ()
    data: bytes = b""

    @property
    def address(self) -> int:
        return self.args[0]


def parse_ais(image: bytes) -> tuple[list[Cmd], int]:
    """The commands of an AIS image and the number of bytes they take. Stops after jump+close."""
    if len(image) < 8 or struct.unpack_from("<I", image)[0] != AIS_MAGIC:
        raise FwError("not a boot image: it does not start with TIPA")
    cmds: list[Cmd] = []
    at = 4

    def words(count: int) -> tuple[int, ...]:
        nonlocal at
        if at + 4 * count > len(image):
            raise FwError(f"boot image ends inside a command at 0x{at:x}")
        out = struct.unpack_from(f"<{count}I", image, at)
        at += 4 * count
        return out

    while True:
        (op,) = words(1)
        if op == OP_LOAD:
            address, size = words(2)
            if at + size > len(image):
                raise FwError(f"section 0x{address:08x} runs past the end of the boot image")
            cmds.append(Cmd(op, (address, size), bytes(image[at:at + size])))
            at += (size + 3) & ~3
        elif op == OP_FUNCTION:
            (head,) = words(1)
            cmds.append(Cmd(op, (head,) + words(head >> 16)))
        elif op == OP_FILL:
            cmds.append(Cmd(op, words(4)))
        elif op in (OP_JUMP, OP_JUMP_CLOSE):
            cmds.append(Cmd(op, words(1)))
            if op == OP_JUMP_CLOSE:
                return cmds, at
        elif op == OP_SEQ_READ:
            cmds.append(Cmd(op))
        else:
            raise FwError(f"unknown boot image command 0x{op:08x} at 0x{at - 4:x}")


def build_ais(cmds: Sequence[Cmd]) -> bytes:
    out = bytearray(struct.pack("<I", AIS_MAGIC))
    for cmd in cmds:
        out += struct.pack("<I", cmd.op)
        if cmd.op == OP_LOAD:
            out += struct.pack("<II", cmd.address, len(cmd.data)) + cmd.data + b"\0" * (-len(cmd.data) % 4)
        else:
            out += struct.pack(f"<{len(cmd.args)}I", *cmd.args)
    return bytes(out)


def bootloader_view(image: bytes) -> tuple[list[tuple[int, bytes]], Optional[int]]:
    """What the pedal's own bootloader makes of a main program image: (sections it loads, entry point).

    The bootloader (0xC022BA40 in its own image) does not run a full AIS interpreter. It reads one word at a
    time and acts on three values only: load, fill and jump+close; every other word is skipped, operands of
    other commands included. A build is checked against this, not only against the AIS rules.
    """
    sections: list[tuple[int, bytes]] = []
    at = 0
    while at + 4 <= len(image):
        (word,) = struct.unpack_from("<I", image, at)
        at += 4
        if word == OP_LOAD:
            address, size = struct.unpack_from("<II", image, at)
            at += 8
            if at + size > len(image):
                raise FwError(f"the bootloader would read section 0x{address:08x} past the end of the image")
            sections.append((address, bytes(image[at:at + size])))
            at += (size + 3) & ~3
        elif word == OP_FILL:
            address, size, _kind, pattern = struct.unpack_from("<4I", image, at)
            at += 16
            sections.append((address, struct.pack("<I", pattern) * ((size + 3) // 4)))
        elif word == OP_JUMP_CLOSE:
            return sections, struct.unpack_from("<I", image, at)[0]
    return sections, None


# ------------------------------------------------------------------ the base: what is known about the stock image


@dataclass
class Base:
    id: str  # the file's name without ".toml"; what a mod's "bases" list names
    name: str
    version: str
    flash_size: int
    regions: dict[str, tuple[int, int]]
    stock: dict
    cinit: tuple[int, int]
    mod_area: tuple[int, int]
    section_info: dict[int, dict]
    symbols: dict[str, int]
    memory: list[dict] = field(default_factory=list)
    ram: list[dict] = field(default_factory=list)
    models: list[str] = field(default_factory=list)  # the models this main program was seen on

    @classmethod
    def load(cls, path: Path) -> "Base":
        try:
            raw = tomllib.loads(Path(path).read_text())
        except (OSError, tomllib.TOMLDecodeError) as exc:
            raise FwError(f"cannot read the base description {path}: {exc}") from exc
        flash = dict(raw["flash"])
        size = flash.pop("size")
        return cls(
            id=Path(path).stem, name=raw["name"], version=raw["version"], flash_size=size,
            models=list(raw.get("models", [])),
            regions={name: (span[0], span[1]) for name, span in flash.items()},
            stock=raw["stock"], cinit=(raw["cinit"]["start"], raw["cinit"]["end"]),
            mod_area=(raw["mod_area"]["address"], raw["mod_area"]["size"]),
            section_info={entry["address"]: entry for entry in raw.get("section", [])},
            symbols=dict(raw.get("symbols", {})),
            memory=list(raw.get("memory", [])), ram=list(raw.get("ram", [])),
        )

    def region(self, image: bytes, name: str) -> bytes:
        start, size = self.regions[name]
        return image[start:start + size]

    def kind(self, address: int) -> str:
        return self.section_info.get(address, {}).get("kind", "data")

    def section_name(self, address: int) -> str:
        if address == self.mod_area[0]:
            return ".mod"
        return self.section_info.get(address, {}).get("name", f".s{address:08x}")


def fits(base: Base, image: bytes) -> bool:
    """Whether the image's main program is the one the base describes."""
    size = base.stock["main_size"]
    return len(image) == base.flash_size and sha256(base.region(image, "main")[:size]) == base.stock["main_sha256"]


def check_dump(base: Base, dump: bytes) -> None:
    """Refuse a file that is not a full flash image of the firmware version the base describes."""
    if len(dump) != base.flash_size:
        raise FwError(f"the image is {len(dump)} bytes; a full flash image is {base.flash_size}")
    for name in ("main", "boot"):
        size = base.stock[f"{name}_size"]
        image = base.region(dump, name)
        if sha256(image[:size]) != base.stock[f"{name}_sha256"]:
            what = "main program" if name == "main" else "bootloader"
            raise FwError(f"the image's {what} is not that of {base.name}: this base does not fit it")
        if image[size:].strip(b"\xff") and name == "main":
            raise FwError("the image has data after the main program where the stock firmware has none")
    info = base.region(dump, "main_info")
    if info[MAIN_INFO_MARK:MAIN_INFO_MARK + 16] != MAIN_INFO_MARK_TEXT:
        raise FwError("the image has no 'Zoom Corporation' mark at the end: the bootloader would not start it")


# ------------------------------------------------------------------ the stock firmware to start from


def package_image(path: Path) -> bytes:
    """The flash as one of Zoom's updaters leaves it: its own procedure, run on an erased flash."""
    if str(UPDATER_DIR) not in sys.path:
        sys.path.insert(0, str(UPDATER_DIR))
    try:
        import zoom_four_updater as updater
    except ImportError as exc:
        raise FwError(f"reading an updater package needs {UPDATER_DIR / 'zoom_four_updater.py'}: {exc}") from exc
    try:
        package = updater.load_package(path)  # checks the images against the MD5 sums in the updater
    except updater.UpdaterError as exc:
        raise FwError(f"{path} is neither a {FLASH_SIZE}-byte flash backup nor an updater package: {exc}") from exc
    flash = bytearray(b"\xff" * FLASH_SIZE)
    for step in package.steps:
        data = package.data_for(step) if step.op == updater.OP_WRITE else b"\xff" * step.size
        if step.addr + len(data) > FLASH_SIZE:
            raise FwError(f"{package.name} writes outside the {FLASH_SIZE}-byte internal flash")
        flash[step.addr:step.addr + len(data)] = data
    return bytes(flash)


def read_image(path: str | Path) -> bytes:
    """A stock flash image from a backup file or from an updater package (zip, folder or .app)."""
    source = Path(path)
    if source.is_file() and source.stat().st_size == FLASH_SIZE:
        return source.read_bytes()
    if not source.exists():
        raise FwError(f"no such file or folder: {source}")
    return package_image(source)


def known_bases() -> list[Base]:
    return [Base.load(file) for file in sorted(BASE_DIR.glob("*.toml"))]


def find_base(image: bytes, path: Optional[str | Path] = None) -> Base:
    """The base that describes the image's main program; a given one must fit."""
    bases = [Base.load(path)] if path else known_bases()
    for base in bases:
        if path or fits(base, image):
            check_dump(base, image)
            return base
    model, version = identity(image, bases[0].regions if bases else None)
    raise FwError(f"no base describes this firmware ({model}, version {version}). Known: "
                  + "; ".join(f"{base.id} ({', '.join(base.models)})" for base in bases)
                  + ". 'zfw.py port' drafts a base for a new version from an existing one")


def identity(image: bytes, regions: Optional[dict] = None) -> tuple[str, str]:
    """(model, firmware version) as the image itself states them."""
    regions = regions or {"preset": (0x28000, 0xB000), "main_info": (0xBF000, 0x1000)}
    at = regions["preset"][0] + MODEL_ID
    raw = image[at:at + 4]
    if len(raw) == 4 and raw[0] == 0x6E and raw[1] == 0 and raw[3] == 0:
        model = MODELS.get(raw[2], f"model 0x{raw[2]:02X}")
    else:
        model = "unknown model"
    at = regions["main_info"][0] + MAIN_INFO_VERSION
    version = image[at:at + 4]
    return model, version.decode() if re.fullmatch(rb"[0-9]\.[0-9]{2}", version) else "?"


@dataclass
class Stock:
    """A stock flash image with the base that fits it."""

    image: bytes
    base: Base
    source: str

    @property
    def model(self) -> str:
        return identity(self.image, self.base.regions)[0]

    @property
    def version(self) -> str:
        return identity(self.image, self.base.regions)[1]

    @property
    def label(self) -> str:
        """Names the build folder: images for different models must not be mistaken for each other."""
        return re.sub(r"[^a-z0-9]+", "", self.model.lower()) + "-" + self.version

    @classmethod
    def load(cls, path: Optional[str | Path] = None, base: Optional[str | Path] = None,
             program: Optional[str | Path] = None) -> "Stock":
        """The stock image at path. With program, its main program and version block are replaced by those
        of that other stock image: bootloader and preset region, which make the model, stay the pedal's."""
        if path is None:
            found = sorted(BACKUPS_DIR.glob("*.bin")) if BACKUPS_DIR.is_dir() else []
            if len(found) != 1:
                raise FwError("say which stock firmware to start from: --stock FILE, a flash backup made with "
                              "'zoom_four_updater.py backup' or one of Zoom's macOS updater zips"
                              + (f" ({len(found)} backups in {BACKUPS_DIR})" if found else ""))
            path = found[0]
        image = read_image(path)
        if program is None:
            return cls(image, find_base(image, base), str(path))
        find_base(image)  # the pedal's own image must be a stock one too
        donor = read_image(program)
        regions = find_base(donor, base).regions
        mixed = bytearray(image)
        for name in ("main", "main_info"):
            start, size = regions[name]
            mixed[start:start + size] = donor[start:start + size]
        return cls(bytes(mixed), find_base(bytes(mixed), base), f"{path}, with the main program of {program}")


# ------------------------------------------------------------------ the main program as editable memory


@dataclass
class Section:
    address: int
    data: bytearray
    name: str = ""
    kind: str = "data"

    @property
    def end(self) -> int:
        return self.address + len(self.data)


class Firmware:
    """The main program: its AIS commands, with the loaded sections editable by RAM address."""

    def __init__(self, base: Base, ais: bytes) -> None:
        self.base = base
        self.cmds, self.stock_size = parse_ais(ais)
        self.sections: list[Section] = []
        for cmd in self.cmds:
            if cmd.op == OP_LOAD:
                section = Section(cmd.address, bytearray(cmd.data), base.section_name(cmd.address),
                                  base.kind(cmd.address))
                self.sections.append(section)
        self.added: list[Section] = []
        self.changes: list[tuple[int, int, str]] = []  # (address, size, why)

    @property
    def entry(self) -> int:
        return self.cmds[-1].address

    def find(self, address: int, size: int = 1) -> Section:
        for section in self.sections:
            if section.address <= address and address + size <= section.end:
                return section
        raise FwError(f"0x{address:08x}..0x{address + size:08x} is not inside a loaded section")

    def read(self, address: int, size: int) -> bytes:
        section = self.find(address, size)
        return bytes(section.data[address - section.address:address - section.address + size])

    def u32(self, address: int) -> int:
        return struct.unpack("<I", self.read(address, 4))[0]

    def check_unchanged(self, address: int, size: int, why: str) -> None:
        """Two changes to the same bytes are a conflict between mods, whatever the bytes are."""
        for start, length, other in self.changes:
            if start < address + size and address < start + length:
                raise FwError(f"{why} overlaps {other} at 0x{max(start, address):08x}")

    def write(self, address: int, data: bytes, why: str) -> None:
        section = self.find(address, len(data))
        self.check_unchanged(address, len(data), why)
        section.data[address - section.address:address - section.address + len(data)] = data
        self.changes.append((address, len(data), why))

    def add_section(self, address: int, data: bytes, name: str) -> None:
        for section in self.sections:
            if section.address < address + len(data) and address < section.end:
                raise FwError(f"new section {name} overlaps {section.name}")
        section = Section(address, bytearray(data), name, "code")
        self.sections.append(section)
        self.added.append(section)

    def to_ais(self) -> bytes:
        cmds: list[Cmd] = []
        loads = iter(self.sections)
        for cmd in self.cmds:
            if cmd.op == OP_LOAD:
                section = next(loads)
                cmds.append(Cmd(OP_LOAD, (section.address, len(section.data)), bytes(section.data)))
            elif cmd.op == OP_JUMP_CLOSE:
                for section in self.added:
                    cmds.append(Cmd(OP_LOAD, (section.address, len(section.data)), bytes(section.data)))
                cmds.append(cmd)
            else:
                cmds.append(cmd)
        return build_ais(cmds)


def compose_flash(base: Base, dump: bytes, main_ais: bytes) -> bytes:
    """The stock image with its main program region replaced."""
    start, size = base.regions["main"]
    if len(main_ais) > size:
        raise FwError(f"the main program is {len(main_ais)} bytes; the flash has room for {size}")
    out = bytearray(dump)
    out[start:start + size] = main_ais + b"\xff" * (size - len(main_ais))
    return bytes(out)


# ------------------------------------------------------------------ initialised data (TI EABI .cinit)


def rle_decode(data: bytes) -> bytes:
    """TI's run-length format: a delimiter byte, then literals; delimiter + count (+ byte) is a run."""
    delim = data[0]
    at = 1
    out = bytearray()
    while True:
        byte = data[at]
        at += 1
        if byte != delim:
            out.append(byte)
            continue
        count = data[at]
        at += 1
        if count == 0:
            count = (data[at] << 8) | data[at + 1]
            at += 2
            if count == 0:
                return bytes(out)
            byte = data[at]
            at += 1
        elif count < 4:
            byte = delim
        else:
            byte = data[at]
            at += 1
        out += bytes([byte]) * count


def cinit_records(fw: Firmware) -> list[tuple[int, int, Optional[bytes]]]:
    """(run address, size, initial bytes or None for zero fill) for every variable area the C runtime sets up."""
    start, end = fw.base.cinit
    section = fw.find(start, end - start)
    out = []
    for at in range(start, end, 8):
        load, run = fw.u32(at), fw.u32(at + 4)
        handler = fw.read(load, 1)[0]
        if handler == 0:
            out.append((run, fw.u32(load + 4), None))
        elif handler == 1:
            packed = bytes(section.data[load + 1 - section.address:])
            data = rle_decode(packed)
            out.append((run, len(data), data))
        else:
            raise FwError(f"unknown .cinit handler {handler} at 0x{load:08x}")
    return sorted(out)


# ------------------------------------------------------------------ ELF files (for objdump, and from the linker)

EM_TI_C6000 = 140
SHT_PROGBITS, SHT_SYMTAB, SHT_STRTAB, SHT_NOBITS = 1, 2, 3, 8
SHF_WRITE, SHF_ALLOC, SHF_EXEC = 1, 2, 4


def write_elf(sections: Sequence[Section], entry: int, symbols: dict[str, int]) -> bytes:
    """An ELF file holding the sections at their RAM addresses, so binutils can work on the firmware."""
    shstr = bytearray(b"\0")
    strtab = bytearray(b"\0")

    def name(table: bytearray, text: str) -> int:
        at = len(table)
        table.extend(text.encode() + b"\0")
        return at

    body = bytearray()
    headers = [struct.pack("<10I", *([0] * 10))]
    for section in sections:
        body += b"\0" * (-len(body) % 32)
        flags = SHF_ALLOC | (SHF_EXEC if section.kind == "code" else SHF_WRITE)
        headers.append(struct.pack("<10I", name(shstr, section.name), SHT_PROGBITS, flags, section.address,
                                   52 + len(body), len(section.data), 0, 0, 32, 0))
        body += section.data

    symtab = bytearray(struct.pack("<IIIBBH", 0, 0, 0, 0, 0, 0))
    for label, address in sorted(symbols.items(), key=lambda item: item[1]):
        index, kind = 0xFFF1, 0  # absolute, no type
        for number, section in enumerate(sections, 1):
            if section.address <= address < section.end:
                index, kind = number, (2 if section.kind == "code" else 1)
        symtab += struct.pack("<IIIBBH", name(strtab, label), address, 0, (1 << 4) | kind, 0, index)

    symtab_index = len(headers)
    body += b"\0" * (-len(body) % 4)
    headers.append(struct.pack("<10I", name(shstr, ".symtab"), SHT_SYMTAB, 0, 0, 52 + len(body), len(symtab),
                               symtab_index + 1, 1, 4, 16))
    body += symtab
    headers.append(struct.pack("<10I", name(shstr, ".strtab"), SHT_STRTAB, 0, 0, 52 + len(body), len(strtab),
                               0, 0, 1, 0))
    body += strtab
    shstr_name = name(shstr, ".shstrtab")
    headers.append(struct.pack("<10I", shstr_name, SHT_STRTAB, 0, 0, 52 + len(body), len(shstr), 0, 0, 1, 0))
    body += shstr
    body += b"\0" * (-len(body) % 4)

    ident = b"\x7fELF" + bytes([1, 1, 1, 64, 0]) + b"\0" * 7  # 32-bit, little endian, C6000 ELF ABI
    header = ident + struct.pack("<HHIIIIIHHHHHH", 2, EM_TI_C6000, 1, entry, 0, 52 + len(body), 0, 52, 0, 0, 40,
                                 len(headers), len(headers) - 1)
    return header + bytes(body) + b"".join(headers)


def read_elf(data: bytes) -> tuple[list[tuple[str, int, int, Optional[bytes]]], dict[str, int]]:
    """(allocated sections as (name, address, size, bytes or None for .bss), global symbols) of a linked ELF."""
    if data[:6] != b"\x7fELF\x01\x01":
        raise FwError("the linker's output is not a 32-bit little-endian ELF file")
    shoff, = struct.unpack_from("<I", data, 32)
    shentsize, shnum, shstrndx = struct.unpack_from("<HHH", data, 46)
    heads = [struct.unpack_from("<10I", data, shoff + i * shentsize) for i in range(shnum)]

    def text(table: tuple, offset: int) -> str:
        start = table[4] + offset
        return data[start:data.index(b"\0", start)].decode()

    sections = []
    symbols: dict[str, int] = {}
    for head in heads:
        name_at, kind, flags, address, offset, size, link = head[:7]
        if flags & SHF_ALLOC and size:
            content = None if kind == SHT_NOBITS else data[offset:offset + size]
            sections.append((text(heads[shstrndx], name_at), address, size, content))
        if kind == SHT_SYMTAB:
            for at in range(offset, offset + size, 16):
                sym_name, value, _size, info, _other, index = struct.unpack_from("<IIIBBH", data, at)
                if sym_name and index != 0 and info >> 4 in (1, 2) and info & 0xF in (0, 1, 2):
                    symbols[text(heads[link], sym_name)] = value
    return sections, symbols


# ------------------------------------------------------------------ the toolchain


def tool(name: str) -> Optional[str]:
    """Path of a cross tool: firmware/toolchain first, then PATH."""
    local = HERE / "toolchain" / "bin" / f"{TARGET}-{name}"
    if local.exists():
        return str(local)
    return shutil.which(f"{TARGET}-{name}")


def need_tool(name: str) -> str:
    path = tool(name)
    if path is None:
        raise FwError(f"{TARGET}-{name} not found: run tools/build-toolchain.sh first")
    return path


def run(command: Sequence[str], what: str) -> str:
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode != 0:
        raise FwError(f"{what} failed:\n  {shlex.join(map(str, command))}\n{result.stdout}{result.stderr}".rstrip())
    return result.stdout


@dataclass(frozen=True)
class Insn:
    address: int
    raw: str  # hex as objdump prints it: 8 digits, or 4 for a compact instruction
    text: str

    @property
    def size(self) -> int:
        return len(self.raw) // 2

    @property
    def is_header(self) -> bool:
        return self.text.startswith("<fetch packet header")

    @property
    def plain(self) -> str:
        """The instruction without what depends on its neighbours: the parallel bars and objdump's
        'nop' echo after a branch."""
        text = re.sub(r"\s*\|\| nop \d+$", "", self.text)
        return re.sub(r"^\|\| ", "", text)

    @property
    def mnemonic(self) -> str:
        return re.sub(r"^\[!?\w+\] ", "", self.plain).split(" ")[0]


_LINE = re.compile(r"^([0-9a-f]{8}):\t([0-9a-f]{4,8}) +\t(.*)$")


def disassemble(elf: Path, start: Optional[int] = None, stop: Optional[int] = None) -> list[Insn]:
    command = [need_tool("objdump"), "-d", "-z", str(elf)]
    if start is not None:
        # objdump must begin on a fetch packet to see which words hold compact instructions
        command += [f"--start-address=0x{start & ~0x1F:x}", f"--stop-address=0x{stop:x}"]
    out = []
    for line in run(command, "disassembling").splitlines():
        match = _LINE.match(line)
        if match:
            # with symbols in the file objdump writes "c0154ccc <name+0x10>"; keep the plain address
            text = re.sub(r"\b([0-9a-f]{8}) <[^>]*>", r"0x\1", match.group(3).strip())
            out.append(Insn(int(match.group(1), 16), match.group(2), text))
    return out


# ------------------------------------------------------------------ C6000 instruction helpers

NOP5 = 0x00008000
B_B31 = 0x007C0362  # b .S2 b31


def mvk(register: int, side_b: bool, value: int) -> tuple[int, int]:
    """The pair mvk/mvkh that loads a 32-bit constant: .S1 into A<register>, .S2 into B<register>."""
    low = (register << 23) | ((value & 0xFFFF) << 7) | 0x28 | (2 if side_b else 0)
    high = (register << 23) | (((value >> 16) & 0xFFFF) << 7) | 0x68 | (2 if side_b else 0)
    return low, high


def callp_a3(site: int, target: int) -> int:
    """callp .S1 target,a3: branch with the return address in A3 and no delay slots to fill."""
    offset = target - (site & ~0x1F)
    if target & 3 or not -(1 << 22) <= offset < (1 << 22):
        raise FwError(f"0x{target:08x} cannot be reached from 0x{site:08x} by a call (4 MB at most, word aligned)")
    return 0x10000010 | (((offset >> 2) & 0x1FFFFF) << 7)


def decode_callp(site: int, word: int) -> Optional[tuple[int, str]]:
    """(target, return register) when the word is an unconditional callp."""
    if word >> 28 != 1 or (word >> 2) & 0x1F != 4:
        return None
    offset = (word >> 7) & 0x1FFFFF
    if offset & 0x100000:
        offset -= 0x200000
    return (site & ~0x1F) + 4 * offset, "b3" if word & 2 else "a3"


def packet_header(fw: Firmware, address: int) -> Optional[int]:
    """The header of the 32-byte fetch packet an address is in, when the packet has one (it then may
    hold 16-bit compact instructions)."""
    word = fw.u32((address & ~0x1F) + 28)
    return word if word >> 28 == 0xE else None


# Instructions that cannot be moved to another address, or that end a straight run of code.
UNMOVABLE = {"b", "bnop", "bdec", "bpos", "call", "callp", "callnop", "ret", "retp", "addkpc", "sploop", "sploopd",
             "sploopw", "spkernel", "spkernelr", "spmask", "spmaskr", "swe", "swenr", "idle"}

TRAMPOLINE_SIZE = 64  # two fetch packets for each hooked function


@dataclass
class Hook:
    """A function of the firmware whose first instruction is replaced by a call to mod code."""

    name: str
    address: int
    replacement: str
    original: Optional[str]
    mod: str
    trampoline: int = 0
    kind: str = ""
    moved: list[Insn] = field(default_factory=list)
    resume: int = 0
    stock: bytes = b""
    target: int = 0  # kind s: where the stub went


def plan_hook(fw: Firmware, hook: Hook, listing: dict[int, Insn], all_insns: Iterable[Insn]) -> list[int]:
    """Decide how to take over a function's entry, and return the words of the trampoline that runs the
    original: the displaced instructions, then a jump back to the function behind them.

    A function is entered with its return address in B3 and A3 free, so the entry becomes
    ``callp .S1 replacement,a3``. That is one 32-bit word; three kinds of entry can make room for it:

    s  the address is not a function but one of the linker's far-call stubs (``mvk/mvkh b31; b b31``), which
       code in the internal RAM uses to reach a function in the SDRAM: the stub's constant becomes the
       replacement's address. Only the callers that go through this stub are redirected, no trampoline is
       needed, and the original is the function itself. This is the way to hook a call made by code that
       is too far from the mod area for a direct call, such as the audio interrupt;
    a  the function starts with a call that returns through A3 (``callp __c6xabi_push_rts,a3``): the
       trampoline repeats that call by other means;
    b  it starts with ordinary 32-bit instructions: they move to the trampoline;
    c  it starts with a pair of 16-bit compact instructions: they move too, and the fetch packet's header is
       changed to say the word is now a 32-bit instruction.
    """
    entry = hook.address
    if entry & 3:
        raise FwError(f"{hook.name}: 0x{entry:08x} is not word aligned; it cannot be hooked")
    if fw.find(entry, 4).kind != "code":
        raise FwError(f"{hook.name}: 0x{entry:08x} is not in a code section")
    index = (entry & 0x1F) // 4
    header = packet_header(fw, entry)
    if index == 7 and header is not None:
        raise FwError(f"{hook.name}: 0x{entry:08x} is a fetch packet header, not an instruction")
    word = fw.u32(entry)
    compact = header is not None and (header >> (21 + index)) & 1

    stub = far_stubs([listing[at] for at in (entry, entry + 4, entry + 8) if at in listing])
    if not compact and entry in stub:
        hook.kind, hook.resume, hook.moved, hook.target = "s", entry + 8, [], stub[entry]
        hook.stock = fw.read(entry, 8)
        return []
    if not compact and decode_callp(entry, word) is not None:
        target, register = decode_callp(entry, word)
        if register != "a3":
            raise FwError(f"{hook.name}: starts with a call that returns through B3; not a function entry")
        hook.kind, hook.resume, hook.moved = "a", entry + 4, []
        a3 = mvk(3, False, entry + 4)
        low, high = mvk(31, True, target)
        words = [a3[0], a3[1], low, high, B_B31, NOP5]
    else:
        if entry not in listing:
            raise FwError(f"{hook.name}: no instruction starts at 0x{entry:08x}")
        moved = [listing[entry]]
        if compact:
            hook.kind = "c"
            second = listing.get(entry + 2)
            if second is None or moved[0].size != 2 or second.size != 2:
                raise FwError(f"{hook.name}: cannot tell the compact instructions at 0x{entry:08x} apart")
            moved.append(second)
            if (header >> (2 * index + 1)) & 1:
                raise FwError(f"{hook.name}: the instruction at 0x{entry + 2:08x} runs in parallel with the next "
                              "one; this entry cannot be hooked")
            new_header = 0xE0000000 | (1 << 21) | (header & (0x7F << 14)) | ((header >> (2 * index)) & 1)
            body = [word]
        else:
            hook.kind = "b"
            while int(moved[-1].raw, 16) & 1:  # p bit: the next instruction runs in the same cycle
                following = listing.get(moved[-1].address + 4)
                if following is None or following.size != 4 or following.is_header or len(moved) == 3:
                    raise FwError(f"{hook.name}: the first instructions at 0x{entry:08x} form a parallel group "
                                  "that cannot be moved")
                moved.append(following)
            if any(insn.size != 4 for insn in moved):
                raise FwError(f"{hook.name}: unexpected instruction sizes at 0x{entry:08x}")
            body = [int(insn.raw, 16) for insn in moved]
        for insn in moved:
            if insn.is_header or insn.mnemonic in UNMOVABLE or insn.mnemonic.startswith(".") or "pce1" in insn.plain:
                raise FwError(f"{hook.name}: starts with '{insn.plain}' at 0x{insn.address:08x}, which cannot be "
                              "moved; hook the function's callers instead")
        hook.moved = moved
        hook.resume = moved[-1].address + moved[-1].size
        low, high = mvk(31, True, hook.resume)
        words = body + [low, high, B_B31, NOP5]
        if compact:
            words += [0] * (7 - len(words)) + [new_header]

    # Nothing else may jump into the instructions that moved away, and the function must not loop back to
    # its own first instruction: that jump would enter the replacement again.
    for insn in all_insns:
        if insn.mnemonic in UNMOVABLE:
            for target in map(lambda text: int(text, 16), re.findall(r"0x([0-9a-f]{8})", insn.plain)):
                if entry < target < hook.resume:
                    raise FwError(f"{hook.name}: 0x{insn.address:08x} branches to 0x{target:08x}, into the "
                                  "instructions the hook would move")
                if target == entry and not insn.mnemonic.startswith("call") and 0 < insn.address - entry < 0x2000:
                    raise FwError(f"{hook.name}: 0x{insn.address:08x} branches back to the entry; a function "
                                  "that loops to its first instruction cannot be hooked")

    hook.stock = fw.read(entry, 4)
    return words + [0] * (TRAMPOLINE_SIZE // 4 - len(words))


def apply_hook(fw: Firmware, hook: Hook, replacement: int) -> None:
    entry = hook.address
    if hook.kind == "s":
        fw.write(entry, struct.pack("<2I", *mvk(31, True, replacement)), f"hook {hook.name}")
        return
    fw.write(entry, struct.pack("<I", callp_a3(entry, replacement)), f"hook {hook.name}")
    if hook.kind == "c":
        index = (entry & 0x1F) // 4
        at = (entry & ~0x1F) + 28
        header = fw.u32(at) & ~(1 << (21 + index)) & ~(3 << (2 * index))
        section = fw.find(at, 4)
        section.data[at - section.address:at - section.address + 4] = struct.pack("<I", header)
        fw.changes.append((at, 4, f"hook {hook.name} (its fetch packet header)"))


def verify_hook(hook: Hook, replacement: int, listing: dict[int, Insn]) -> None:
    """Read the finished image back through the disassembler: the entry must call the replacement, and the
    trampoline must run the displaced instructions and return behind them."""

    def fail(why: str) -> FwError:
        return FwError(f"hook {hook.name}: the built image does not disassemble as intended ({why})")

    site = listing.get(hook.address)
    if hook.kind == "s":
        stub = far_stubs([listing[at] for at in range(hook.address, hook.address + 12, 4) if at in listing])
        if stub.get(hook.address) != replacement:
            raise fail(f"the stub reads '{site.text if site else 'nothing'}'")
        return
    if site is None or site.plain != f"callp .S1 0x{replacement:08x},a3":
        raise fail(f"entry reads '{site.text if site else 'nothing'}'")
    code = []
    at = hook.trampoline
    while len(code) < len(hook.moved) + (6 if hook.kind == "a" else 4) and at < hook.trampoline + TRAMPOLINE_SIZE:
        insn = listing.get(at)
        if insn is None:
            raise fail(f"no instruction at 0x{at:08x}")
        code.append(insn)
        at += insn.size
    for original, copy in zip(hook.moved, code):
        if original.plain != copy.plain or original.raw != copy.raw:
            raise fail(f"'{original.plain}' became '{copy.plain}'")
    tail = code[len(hook.moved):]

    def constant(first: Insn, second: Insn, register: str) -> int:
        low = re.fullmatch(rf"mvk \.S[12] (-?\d+),{register}", first.plain)
        high = re.fullmatch(rf"mvkh \.S[12] (-?\d+),{register}", second.plain)
        if not low or not high:
            raise fail(f"'{first.plain}' / '{second.plain}'")
        return (int(high.group(1)) & 0xFFFF0000) | (int(low.group(1)) & 0xFFFF)

    if hook.kind == "a":
        if constant(tail[0], tail[1], "a3") != hook.resume:
            raise fail("wrong return address")
        tail = tail[2:]
        expected = decode_callp(hook.address, struct.unpack("<I", hook.stock)[0])[0]
    else:
        expected = hook.resume
    if constant(tail[0], tail[1], "b31") != expected or tail[2].plain != "b .S2 b31" or tail[3].plain != "nop 5":
        raise fail("wrong jump back")


# ------------------------------------------------------------------ mods


def parse_address(text, symbols: dict[str, int]) -> int:
    """An address given as a number, a symbol, or symbol+offset."""
    if isinstance(text, int):
        return text
    match = re.fullmatch(r"\s*([A-Za-z_.$][\w.$]*)?\s*(?:([+-])?\s*(0[xX][0-9a-fA-F]+|\d+))?\s*", str(text))
    if not match or (match.group(1) is None and match.group(3) is None):
        raise FwError(f"cannot read the address {text!r}")
    value = 0
    if match.group(1):
        if match.group(1) not in symbols:
            raise FwError(f"unknown symbol {match.group(1)!r}")
        value = symbols[match.group(1)]
    if match.group(3):
        offset = int(match.group(3), 0)
        value += -offset if match.group(2) == "-" else offset
    return value


def hex_bytes(text: str, what: str) -> bytes:
    try:
        return bytes.fromhex(re.sub(r"[\s_]", "", text))
    except ValueError:
        raise FwError(f"{what}: not hex bytes: {text!r}") from None


@dataclass
class Mod:
    name: str
    path: Path
    description: str = ""
    sources: list[Path] = field(default_factory=list)
    cflags: list[str] = field(default_factory=list)
    defines: dict[str, object] = field(default_factory=dict)
    hooks: list[dict] = field(default_factory=list)
    patches: list[dict] = field(default_factory=list)
    bases: list[str] = field(default_factory=list)  # empty: any base that has the symbols the mod uses

    @classmethod
    def load(cls, spec: str) -> "Mod":
        path = Path(spec)
        if not path.is_dir():
            path = MODS_DIR / spec
        file = path / "mod.toml"
        if not file.is_file():
            raise FwError(f"no mod {spec!r}: expected {file}")
        try:
            raw = tomllib.loads(file.read_text())
        except tomllib.TOMLDecodeError as exc:
            raise FwError(f"{file}: {exc}") from exc
        known = {"description", "sources", "cflags", "defines", "hook", "patch", "bases"}
        if set(raw) - known:
            raise FwError(f"{file}: unknown keys {sorted(set(raw) - known)}")
        mod = cls(path.name, path, raw.get("description", ""), [path / s for s in raw.get("sources", [])],
                  list(raw.get("cflags", [])), dict(raw.get("defines", {})), list(raw.get("hook", [])),
                  list(raw.get("patch", [])), list(raw.get("bases", [])))
        unknown = set(mod.bases) - {file.stem for file in BASE_DIR.glob("*.toml")}
        if unknown:
            raise FwError(f"{file}: 'bases' names {sorted(unknown)}, which base/ does not have")
        for source in mod.sources:
            if not source.is_file():
                raise FwError(f"{file}: source {source.name} does not exist")
            if source.suffix not in (".c", ".s", ".S"):
                raise FwError(f"{file}: {source.name} is neither C (.c) nor assembly (.s, .S)")
        for hook in mod.hooks:
            if set(hook) - {"function", "replacement", "original"} or not {"function", "replacement"} <= set(hook):
                raise FwError(f"{file}: a [[hook]] has 'function', 'replacement' and optionally 'original'")
        for patch in mod.patches:
            if set(patch) - {"address", "expect", "bytes", "note"} or not {"address", "expect", "bytes"} <= set(patch):
                raise FwError(f"{file}: a [[patch]] has 'address', 'expect', 'bytes' and optionally 'note'")
        return mod


CFLAGS = ["-march=c674x", "-O2", "-ffreestanding", "-fno-common", "-Wall", "-Wextra", "-Werror",
          # The firmware owns B14, the data page pointer: mod code must reach its variables by address.
          "-msdata=none",
          # The firmware's functions are up to 2.8 GB away from the mod area (internal RAM vs SDRAM).
          "-mlong-calls"]

LINKER_SCRIPT = """\
OUTPUT_FORMAT("elf32-tic6x-le")
MEMORY {{ MOD (rwx) : ORIGIN = 0x{origin:08x}, LENGTH = 0x{length:x} }}
SECTIONS
{{
  .text : {{ *(.text .text.*) }} > MOD
  .const : {{ *(.const .const.* .rodata .rodata.* .switch .switch.*) }} > MOD
  .data : {{ *(.fardata .fardata.* .neardata .neardata.* .data .data.*) }} > MOD
  .bss (NOLOAD) : {{ *(.far .far.* .bss .bss.* COMMON) }} > MOD
  /DISCARD/ : {{ *(.comment) *(.note*) *(.c6xabi.*) *(.eh_frame*) }}
}}
{symbols}
"""


def compile_mods(mods: Sequence[Mod], origin: int, length: int, symbols: dict[str, int], work: Path,
                 ) -> tuple[bytes, dict[str, int]]:
    """Compile and link every mod's sources to run at ``origin``. Returns (bytes from origin on, symbols)."""
    objects = []
    gcc = need_tool("gcc")
    for mod in mods:
        for source in mod.sources:
            out = work / f"{mod.name}-{source.stem}.o"
            defines = [f"-D{key}={value}" for key, value in mod.defines.items()]
            run([gcc, *CFLAGS, f"-I{SDK_DIR}", f"-I{mod.path}", *defines, *mod.cflags, "-c", str(source),
                 "-o", str(out)], f"compiling {mod.name}/{source.name}")
            objects.append(str(out))
    if not objects:
        return b"", {}
    script = work / "mod.ld"
    provided = "\n".join(f"PROVIDE({name} = 0x{address:08x});" for name, address in sorted(symbols.items()))
    script.write_text(LINKER_SCRIPT.format(origin=origin, length=length, symbols=provided))
    elf = work / "mod.elf"
    run([gcc, "-nostdlib", "-nostartfiles", "-Wl,--no-warn-rwx-segments", f"-Wl,-T,{script}",
         "-Wl,--no-undefined", "-Wl,-e,0", f"-Wl,-Map,{work / 'mod.map'}", "-o", str(elf), *objects, "-lgcc"],
        "linking the mods")
    sections, linked = read_elf(elf.read_bytes())
    blob = bytearray()
    for name, address, size, content in sorted(sections, key=lambda item: item[1]):
        if address < origin or address + size > origin + length:
            raise FwError(f"the linker put {name} at 0x{address:08x}, outside the mod area")
        blob += b"\0" * (address - origin - len(blob))
        blob += content if content is not None else b"\0" * size
    return bytes(blob), linked


@dataclass
class Build:
    image: bytes
    firmware: Firmware
    hooks: list[Hook]
    mod_symbols: dict[str, int]
    mod_size: int
    notes: list[str]


def build(base: Base, dump: bytes, mods: Sequence[Mod], work: Path) -> Build:
    """The flash image of the stock firmware with the mods applied."""
    check_dump(base, dump)
    fw = Firmware(base, base.region(dump, "main"))
    notes: list[str] = []
    area, area_size = base.mod_area
    work.mkdir(parents=True, exist_ok=True)

    names = [mod.name for mod in mods]
    if len(set(names)) != len(names):
        raise FwError("the same mod is named twice")
    for mod in mods:
        if mod.bases and base.id not in mod.bases:
            raise FwError(f"mod {mod.name} is written for {', '.join(mod.bases)}; this firmware is {base.id}")

    hooks: list[Hook] = []
    for mod in mods:
        for raw in mod.hooks:
            address = parse_address(raw["function"], base.symbols)
            label = raw["function"] if isinstance(raw["function"], str) else f"0x{address:08x}"
            for other in hooks:
                if other.address == address:
                    raise FwError(f"mods {other.mod} and {mod.name} both hook {label}")
            hooks.append(Hook(label, address, raw["replacement"], raw.get("original"), mod.name))

    symbols = dict(base.symbols)
    stock_elf = work / "stock.elf"
    if hooks:
        stock_elf.write_bytes(write_elf(fw.sections, fw.entry, base.symbols))
        insns = disassemble(stock_elf)
        listing = {insn.address: insn for insn in insns}
        trampolines = bytearray()
        for number, hook in enumerate(hooks):
            hook.trampoline = area + len(trampolines)
            words = plan_hook(fw, hook, listing, insns)
            trampolines += struct.pack(f"<{len(words)}I", *words)
            for other in hooks[:number]:
                if other.address < hook.resume and hook.address < other.resume:
                    raise FwError(f"hooks {other.name} and {hook.name} need the same instructions")
            if hook.original:
                if hook.original in symbols:
                    raise FwError(f"hook {hook.name}: the name {hook.original} is already taken")
                symbols[hook.original] = hook.target if hook.kind == "s" else hook.trampoline
    else:
        trampolines = bytearray()

    origin = area + len(trampolines)
    code, linked = compile_mods(mods, origin, area_size - len(trampolines), symbols, work)
    symbols.update(linked)

    for hook in hooks:
        if hook.replacement not in symbols:
            raise FwError(f"hook {hook.name}: no function {hook.replacement} in the mods or the base")
        apply_hook(fw, hook, symbols[hook.replacement])

    for mod in mods:
        for raw in mod.patches:
            address = parse_address(raw["address"], symbols)
            expect = hex_bytes(raw["expect"], f"{mod.name}: expect")
            new = hex_bytes(raw["bytes"], f"{mod.name}: bytes")
            if len(expect) != len(new) or not new:
                raise FwError(f"{mod.name}: patch at 0x{address:08x}: 'expect' and 'bytes' differ in length")
            found = fw.read(address, len(expect))
            fw.check_unchanged(address, len(new), f"patch of {mod.name}")
            if found != expect:
                raise FwError(f"{mod.name}: patch at 0x{address:08x} expects {expect.hex()} but the firmware has "
                              f"{found.hex()}")
            fw.write(address, new, f"patch of {mod.name}")

    blob = bytes(trampolines) + code
    if blob:
        blob += b"\0" * (-len(blob) % 4)
        if len(blob) > area_size:
            raise FwError(f"the mods need {len(blob)} bytes; the mod area has {area_size}")
        fw.add_section(area, blob, ".mod")

    ais = fw.to_ais()
    image = compose_flash(base, dump, ais)

    # What the pedal will do with it, as its bootloader reads the image.
    loaded, entry = bootloader_view(base.region(image, "main"))
    wanted = [(section.address, bytes(section.data)) for section in fw.sections]
    if loaded != wanted or entry != fw.entry:
        raise FwError("the bootloader would not load the image as built; this is a bug in the tool")
    for name in ("boot", "preset", "main_info"):
        if base.region(image, name) != base.region(dump, name):
            raise FwError(f"the build changed the {name} region; this is a bug in the tool")
    if not mods and image != dump:
        raise FwError("the base firmware did not come out identical to the stock image; this is a bug in the tool")

    built_elf = work / "main.elf"  # the result at its RAM addresses, for objdump and for study
    built_elf.write_bytes(write_elf(fw.sections, fw.entry, symbols))
    if hooks:
        listing = {}
        for hook in hooks:
            for start, stop in ((hook.address, hook.address + 32), (hook.trampoline, hook.trampoline + 64)):
                listing.update((insn.address, insn) for insn in disassemble(built_elf, start, stop))
        for hook in hooks:
            verify_hook(hook, symbols[hook.replacement], listing)
        notes.append(f"{len(hooks)} hook{'s' if len(hooks) != 1 else ''} checked by disassembling the result")
    return Build(image, fw, hooks, linked, len(blob), notes)


# ------------------------------------------------------------------ looking at an image


def describe_image(base: Base, dump: bytes, image: bytes) -> list[str]:
    """How a flash image differs from the stock one, in terms of what the bootloader will load."""
    lines = []
    if len(image) != base.flash_size:
        raise FwError(f"the image is {len(image)} bytes; a flash image is {base.flash_size}")
    for name in ("boot", "preset", "main_info"):
        same = base.region(image, name) == base.region(dump, name)
        lines.append(f"{name + ' region':<18} {'same as stock' if same else 'DIFFERS from stock'}")
    cmds, size = parse_ais(base.region(image, "main"))
    if base.region(image, "main")[size:].strip(b"\xff"):
        raise FwError("the image has data after the main program's jump command")
    loaded, entry = bootloader_view(base.region(image, "main"))
    stock, stock_entry = bootloader_view(base.region(dump, "main"))
    lines.append(f"{'main program':<18} {size} bytes of {base.regions['main'][1]} "
                 f"({base.regions['main'][1] - size} free), entry 0x{entry:08x}"
                 + ("" if entry == stock_entry else "  ENTRY CHANGED"))
    stock_by_address = dict(stock)
    area, area_size = base.mod_area
    for address, data in loaded:
        label = f"  0x{address:08x} {len(data):>7} bytes  {base.section_name(address):<13}"
        if address not in stock_by_address:
            inside = area <= address and address + len(data) <= area + area_size
            lines.append(label + ("new, in the mod area" if inside else "new, OUTSIDE the mod area"))
        elif len(stock_by_address[address]) != len(data):
            lines.append(label + "SIZE CHANGED")
        else:
            before = stock_by_address[address]
            changed = [i for i in range(len(data)) if data[i] != before[i]]
            if changed:
                spans = []
                for i in changed:
                    if spans and i - spans[-1][1] <= 4:
                        spans[-1][1] = i
                    else:
                        spans.append([i, i])
                where = ", ".join(f"0x{address + a:08x}" + (f"..0x{address + b + 1:08x}" if b > a else "")
                                  for a, b in spans[:6])
                lines.append(label + f"{len(changed)} bytes changed at {where}" + (" ..." if len(spans) > 6 else ""))
            else:
                lines.append(label + "unchanged")
    missing = [address for address in stock_by_address if address not in dict(loaded)]
    for address in missing:
        lines.append(f"  0x{address:08x} MISSING")
    return lines


def memory_map(fw: Firmware) -> list[tuple[int, int, str]]:
    """(start, end, what) of every RAM range the stock main program is known to use."""
    out = [(section.address, section.end, f"loaded: {section.name}") for section in fw.sections]
    for run_at, size, data in cinit_records(fw):
        out.append((run_at, run_at + size, "variables, initialised" if data is not None else "variables, zeroed"))
    for entry in fw.base.ram:
        out.append((entry["start"], entry["end"], entry["what"]))
    area, size = fw.base.mod_area
    out.append((area, area + size, "mod area (unused by the stock firmware)"))
    return sorted(out)


def far_stubs(insns: Sequence[Insn]) -> dict[int, int]:
    """The linker's far-call stubs (``mvk/mvkh b31; b b31``): stub address -> where it goes."""
    stubs = {}
    for first, second, third in zip(insns, insns[1:], insns[2:]):
        low = re.fullmatch(r"mvk \.S2 (-?\d+),b31", first.plain)
        high = re.fullmatch(r"mvkh \.S2 (-?\d+),b31", second.plain)
        if low and high and third.plain == "b .S2 b31":
            stubs[first.address] = (int(high.group(1)) & 0xFFFF0000) | (int(low.group(1)) & 0xFFFF)
    return stubs


BRANCHES = ("b", "bnop", "callp", "call", "bdec", "bpos")


def scan(insns: Sequence[Insn]) -> Iterable[tuple[Insn, str, int]]:
    """What each instruction refers to: (instruction, "branch" or the register of a finished mvk/mvkh
    pair, address)."""
    pending: dict[str, tuple[int, int]] = {}
    for number, insn in enumerate(insns):
        text = insn.plain
        low = re.search(r"\bmvk \.\w+ (-?\d+),(\w+)$", text)
        high = re.search(r"\bmvkh \.\w+ (-?\d+),(\w+)$", text)
        if low:
            pending[low.group(2)] = (int(low.group(1)), number)
        elif high and high.group(2) in pending and number - pending[high.group(2)][1] < 24:
            yield insn, high.group(2), (int(high.group(1)) & 0xFFFF0000) | (pending[high.group(2)][0] & 0xFFFF)
        elif insn.mnemonic in BRANCHES:
            match = re.search(r"0x([0-9a-f]{8})", text)
            if match:
                yield insn, "branch", int(match.group(1), 16)


def references(insns: Sequence[Insn], target: int) -> list[tuple[int, str]]:
    """Where the code refers to an address: branches and calls (also through the linker's far-call stubs),
    and constants built by an mvk/mvkh pair."""
    stubs = far_stubs(insns)
    out = [(stub, "far-call stub") for stub, goes in stubs.items() if goes == target]
    for insn, kind, address in scan(insns):
        if kind == "branch":
            if stubs.get(address, address) == target:
                what = "call" if insn.mnemonic.startswith("call") else "branch"
                out.append((insn.address, what + (f" via the stub at 0x{address:08x}" if address != target else "")))
        elif address == target and insn.address - 4 not in stubs:
            out.append((insn.address, f"constant in {kind}"))
    return sorted(out)


def annotate(fw: Firmware, insns: Sequence[Insn], symbols: dict[str, int],
             start: int = 0, stop: int = 1 << 32) -> list[str]:
    """A listing with what objdump leaves out: symbol names, the targets behind far-call stubs, and the
    value of each mvk/mvkh constant in hex."""
    names: dict[int, str] = {}
    for name, address in symbols.items():
        names.setdefault(address, name)
    stubs = far_stubs(insns)
    notes: dict[int, str] = {}
    for insn, kind, address in scan(insns):
        goes = stubs.get(address, address) if kind == "branch" else address
        label = names.get(goes, "")
        if kind == "branch":
            if label or goes != address:
                notes[insn.address] = (label or f"0x{goes:08x}") + (" (far)" if goes != address else "")
        else:
            notes[insn.address] = f"{kind} = 0x{address:08x}" + (f" {label}" if label else "")
    starts = {section.address: section for section in fw.sections}
    lines = []
    for insn in insns:
        if not start <= insn.address < stop:
            continue
        if insn.address in starts:
            section = starts[insn.address]
            lines += ["", f"; section {section.name} 0x{section.address:08x}..0x{section.end:08x}"]
        if insn.address in names:
            lines += ["", f"{names[insn.address]}:"]
        note = notes.get(insn.address)
        lines.append(f"  {insn.address:08x}:  {insn.raw:>8}  {insn.text}" + (f"    ; {note}" if note else ""))
    return lines


# ------------------------------------------------------------------ carrying a base over to another build


def normalise(insns: Sequence[Insn]) -> tuple[list[Insn], list[str], list[Optional[tuple]]]:
    """The instructions without fetch packet headers; for each, its text with every address taken out
    (so that the same code at another place reads the same), and the address it mentions, if any:
    ("code", target) for a branch or call, ("data", value) for an mvk/mvkh constant, ("dp", offset) for
    an access through the data page pointer."""
    stubs = far_stubs(insns)
    body = [insn for insn in insns if not insn.is_header]
    keys = [insn.plain for insn in body]
    refs: list[Optional[tuple]] = [None] * len(body)
    pending: dict[str, tuple[int, int]] = {}
    for number, insn in enumerate(body):
        text = insn.plain
        low = re.search(r"\bmvk \.\w+ (-?\d+),(\w+)$", text)
        high = re.search(r"\bmvkh \.\w+ (-?\d+),(\w+)$", text)
        if low:
            pending[low.group(2)] = (int(low.group(1)), number)
        elif high:
            register = high.group(2)
            if register in pending and number - pending[register][1] < 24:
                value, first = pending.pop(register)
                keys[first] = re.sub(r"-?\d+,(\w+)$", r"LOW,\1", keys[first])
                refs[number] = ("data", (int(high.group(1)) & 0xFFFF0000) | (value & 0xFFFF))
            keys[number] = re.sub(r"-?\d+,(\w+)$", r"HIGH,\1", keys[number])
        target = re.search(r"0x([0-9a-f]{8})", text)
        if target:
            keys[number] = re.sub(r"0x[0-9a-f]{8}", "ADDRESS", keys[number])
            if insn.mnemonic in BRANCHES:
                goes = int(target.group(1), 16)
                refs[number] = ("code", stubs.get(goes, goes))
        offset = re.search(r"\*\+b14\((\d+)\)", text)
        if offset:
            keys[number] = keys[number].replace(offset.group(0), "*+b14(OFFSET)")
            refs[number] = ("dp", int(offset.group(1)))
    return body, keys, refs


def match_code(old: Sequence[Insn], new: Sequence[Insn], run: int = 8) -> tuple[dict[int, int], dict]:
    """Pair up the instructions that two builds of one program have in common.

    Runs of instructions that occur exactly once in each build are the anchors; a pairing grows from an
    anchor in both directions for as long as the instructions read the same. Returns the pairing as old
    address -> new address, and votes: for every address (or ("dp", offset)) that paired old instructions
    mention, a count of what their counterparts mention.

    A pairing can run a few instructions past the end of the code that is really shared (every function
    starts alike), so an address is only in the result if the three instructions after it pair up too."""
    old_body, old_keys, old_refs = normalise(old)
    new_body, new_keys, new_refs = normalise(new)

    def runs(keys: list[str]) -> dict[int, list[int]]:
        found: dict[int, list[int]] = {}
        for at in range(len(keys) - run + 1):
            found.setdefault(hash(tuple(keys[at:at + run])), []).append(at)
        return found

    new_runs = runs(new_keys)
    pairs: dict[int, int] = {}
    for key, places in runs(old_keys).items():
        others = new_runs.get(key, [])
        if len(places) != 1 or len(others) != 1 or places[0] in pairs:
            continue
        for step in (-1, 1):
            a, b = places[0] + (step > 0), others[0] + (step > 0)
            while 0 <= a < len(old_keys) and 0 <= b < len(new_keys) and old_keys[a] == new_keys[b] and a not in pairs:
                pairs[a] = b
                a, b = a + step, b + step
    code = {old_body[a].address: new_body[b].address for a, b in pairs.items()
            if all(pairs.get(a + step) == b + step for step in (1, 2, 3))}
    votes: dict = {}
    for a, b in pairs.items():
        was, now = old_refs[a], new_refs[b]
        if was and now and was[0] == now[0]:
            key = was if was[0] == "dp" else was[1]
            votes.setdefault(key, {}).setdefault(now[1], 0)
            votes[key][now[1]] += 1
    return code, votes


def carried(address: int, code: dict[int, int], votes: dict, pages: Optional[tuple[int, int]] = None
            ) -> tuple[Optional[int], str]:
    """Where an address of the old build is in the new one, and what says so."""
    by_code = code.get(address)
    counts = dict(votes.get(address, {}))
    if not counts and by_code is None and pages and 0 <= address - pages[0] < 0x8000:
        counts = {pages[1] + offset: n for offset, n in votes.get(("dp", address - pages[0]), {}).items()}
    ranked = sorted(counts.items(), key=lambda item: -item[1])
    if by_code is not None:
        if ranked and ranked[0][0] != by_code:
            return None, f"its code is at 0x{by_code:08x} but {ranked[0][1]} references go to 0x{ranked[0][0]:08x}"
        count = ranked[0][1] if ranked else 0
        return by_code, "same code" + (f", and {count} reference{'s' * (count != 1)} to it" if count else "")
    if not ranked:
        return None, "nothing refers to it in code that both builds share"
    if len(ranked) > 1 and ranked[0][1] < 2 * ranked[1][1]:
        return None, "references disagree: " + ", ".join(f"0x{a:08x} ({n})" for a, n in ranked[:3])
    return ranked[0][0], f"{ranked[0][1]} reference{'s' * (ranked[0][1] != 1)}"


def port(old: "Stock", image: bytes, work: Path) -> tuple[Base, str]:
    """Draft a base for another build of the main program: (the base, its TOML text)."""
    base = old.base
    work.mkdir(parents=True, exist_ok=True)
    main = base.region(image, "main")
    cmds, main_size = parse_ais(main)
    _boot, boot_size = parse_ais(base.region(image, "boot"))
    model, version = identity(image, base.regions)

    stock_fw = Firmware(base, base.region(old.image, "main"))
    (work / "from.elf").write_bytes(write_elf(stock_fw.sections, stock_fw.entry, {}))
    old_insns = disassemble(work / "from.elf")
    sections = [Section(cmd.address, bytearray(cmd.data), f".s{cmd.address:08x}", "code")
                for cmd in cmds if cmd.op == OP_LOAD]
    (work / "to.elf").write_bytes(write_elf(sections, cmds[-1].address, {}))
    new_insns = disassemble(work / "to.elf")  # data read as code pairs with nothing and does no harm
    code, votes = match_code(old_insns, new_insns)

    # Each new section is the old one that most of its instructions pair with; failing that, the old one it
    # shares most 16-byte pieces with.
    def pieces(data: bytes) -> set[bytes]:
        return {bytes(data[at:at + 16]) for at in range(0, len(data) - 15, 4)} - {bytes(16), b"\xff" * 16}

    cinit = tuple(carried(address, code, votes)[0] for address in base.cinit)
    section_info: dict[int, dict] = {}
    for section in sections:
        hits: dict[int, int] = {}
        for was, now in code.items():
            if section.address <= now < section.end:
                source = stock_fw.find(was).address
                hits[source] = hits.get(source, 0) + 1
        best = max(hits, key=hits.get, default=None)
        if best is None or hits[best] * 4 < len(section.data) * 0.3:  # under 30% of it paired, at 4 bytes each
            mine = pieces(section.data)
            share = {other.address: len(mine & pieces(other.data)) for other in stock_fw.sections}
            best = max(share, key=share.get)
            if share[best] * 5 < min(len(mine), len(pieces(stock_fw.find(best).data))):
                best = None
        if cinit[0] is not None and section.address <= cinit[0] < section.end:
            best = stock_fw.find(base.cinit[0]).address
        info = dict(base.section_info.get(best, {})) if best is not None else {"kind": "data"}
        if any(other.get("name") == info.get("name") for other in section_info.values()):
            info = {"kind": info["kind"]}  # two sections cannot both be the old one: name it by hand
        info["address"] = section.address
        info.setdefault("name", f".s{section.address:08x}")
        section_info[section.address] = info
        section.kind = info["kind"]

    pages = None
    if "__TI_STATIC_BASE" in base.symbols:
        page, _how = carried(base.symbols["__TI_STATIC_BASE"], code, votes)
        pages = (base.symbols["__TI_STATIC_BASE"], page) if page is not None else None
    symbols: dict[str, int] = {}
    remarks: dict[str, str] = {}
    old_stubs, new_stubs = far_stubs(old_insns), far_stubs(new_insns)
    for name, address in base.symbols.items():
        found, how = carried(address, code, votes, pages)
        if address in old_stubs:
            # Stubs all read alike, so pairing by code can pick a neighbour: go by where the stub leads, among
            # the stubs of the section that was the old one's.
            leads, _how = carried(old_stubs[address], code, votes, pages)
            was = base.section_info.get(stock_fw.find(address).address, {}).get("name")
            same = [stub for stub, target in new_stubs.items() if target == leads
                    and any(info.get("name") == was and info["address"] <= stub < info["address"] + len(section.data)
                            for section in sections for info in [section_info[section.address]]
                            if section.address <= stub < section.end)]
            found, how = (same[0], "the far-call stub to the same function") if len(same) == 1 else \
                (None, f"a far-call stub; {len(same)} lead to the same function in the section that was {was}")
        remarks[name] = how
        if found is not None:
            symbols[name] = found

    draft = Base(id=f"{re.sub(r'[^a-z0-9]+', '', model.lower())}-{version}", name=f"Zoom {model} {version}",
                 version=version, flash_size=base.flash_size, regions=base.regions,
                 stock={"main_size": main_size, "main_sha256": sha256(main[:main_size]), "boot_size": boot_size,
                        "boot_sha256": sha256(base.region(image, "boot")[:boot_size])},
                 cinit=cinit if None not in cinit else (0, 0), mod_area=base.mod_area, section_info=section_info,
                 symbols=symbols, memory=base.memory, ram=[], models=[model])

    problems = []
    area, area_size = base.mod_area
    used = [(section.address, section.end, section.name) for section in sections]
    if None in cinit:
        problems.append("the init table was not found: [cinit] must be filled in by hand, and whether the mod "
                        "area is free could not be checked")
    else:
        fw = Firmware(draft, main)
        try:
            used += [(run_at, run_at + size, "variables") for run_at, size, _data in cinit_records(fw)]
        except (FwError, IndexError, struct.error) as exc:
            problems.append(f"the init table at 0x{cinit[0]:08x} does not read as one: {exc}")
    for begin, stop, what in used:
        if begin < area + area_size and area < stop:
            problems.append(f"the mod area is not free here: {what} is at 0x{begin:08x}..0x{stop:08x}")
    in_code = [insn for insn in new_insns
               if any(section.kind == "code" and section.address <= insn.address < section.end for section in sections)]
    for insn, _kind, address in scan(in_code):
        if area <= address < area + area_size:
            problems.append(f"0x{insn.address:08x} refers to 0x{address:08x}, inside the mod area")
    lost = [name for name in base.symbols if name not in symbols]
    paired = sum(1 for insn in old_insns if insn.address in code)
    total = sum(1 for insn in old_insns if not insn.is_header)

    def table(heading: str, values: dict) -> list[str]:
        return [heading] + [f"{key} = {value}" for key, value in values.items()] + [""]

    def number(value: int, digits: int = 8) -> str:
        return f"0x{value:0{digits}X}"

    out = [f"# Draft of a base for {model} {version}, carried over from {base.id} by 'zfw.py port'.",
           f"# {paired} of {total} instructions of {base.id} are in this build too.",
           "# Before use: read the notes, check what is marked '?', and look at the [[ram]] entries.", ""]
    out += [f"# NOTE: {problem}" for problem in problems] + ([""] if problems else [])
    out += [f'name = "{draft.name}"', f'version = "{version}"', f'models = ["{model}"]', ""]
    out += table("[flash]", {"size": number(base.flash_size, 5), **{
        name: f"[{number(span[0], 5)}, {number(span[1], 5)}]" for name, span in base.regions.items()}})
    out += table("[stock]", {key: number(value, 5) if isinstance(value, int) else f'"{value}"'
                             for key, value in draft.stock.items()})
    out += table("[cinit]", {"start": number(draft.cinit[0]), "end": number(draft.cinit[1])})
    out += table("[mod_area]", {"address": number(area), "size": number(area_size, 5)})
    for block in base.memory:
        out += table("[[memory]]", {"name": f'"{block["name"]}"', "start": number(block["start"]),
                                    "end": number(block["end"])})
    for entry in base.ram:
        out += [f"# ? in {base.id}: 0x{entry['start']:08x}..0x{entry['end']:08x}, {entry['what']}"]
    out += [""] if base.ram else []
    for info in section_info.values():
        out += table("[[section]]", {key: number(info[key]) if key == "address" else f'"{info[key]}"'
                                     for key in ("address", "name", "kind", "note") if key in info})
    out += ["[symbols]"]
    width = max(len(name) for name in base.symbols) + 14
    for name in base.symbols:
        if name in symbols:
            out.append(f"{name} = {number(symbols[name])}".ljust(width) + f"# {remarks[name]}")
    out += [f"# ? {name}: {remarks[name]}" for name in lost]
    return draft, "\n".join(out) + "\n"


# ------------------------------------------------------------------ commands


def load_inputs(args) -> Stock:
    return Stock.load(args.stock, args.base, args.program)


def work_dir(args, stock: Stock) -> Path:
    return Path(args.build_dir) / stock.label


def cmd_info(args) -> int:
    stock = load_inputs(args)
    base, dump = stock.base, stock.image
    fw = Firmware(base, base.region(dump, "main"))
    print(f"{stock.model}, firmware {stock.version}, bootloader {base.region(dump, 'boot')[-4:].decode()}: "
          f"{stock.source}")
    print(f"  base: {base.id} ({base.name})")
    if stock.model not in base.models:
        print(f"  note: the base lists {', '.join(base.models)}; this main program was not seen on a "
              f"{stock.model} before")
    start, size = base.regions["main"]
    print(f"  main program: {fw.stock_size} bytes at flash 0x{start:05x}, {size - fw.stock_size} bytes free behind it")
    print(f"  entry point 0x{fw.entry:08x}")
    print("  boot image commands:")
    for cmd in fw.cmds:
        if cmd.op == OP_LOAD:
            info = base.section_info.get(cmd.address, {})
            print(f"    load  0x{cmd.address:08x}..0x{cmd.address + len(cmd.data):08x}  "
                  f"{info.get('name', ''):<13} {info.get('kind', ''):<5} {info.get('note', '')}".rstrip())
        else:
            print(f"    {OP_NAMES[cmd.op]:<5} " + " ".join(f"0x{arg:08x}" for arg in cmd.args))
    if args.memory:
        print("  RAM the main program uses (its sections, its C runtime init table, and what the base notes):")
        used = memory_map(fw)
        for block in base.memory:
            print(f"    {block['name']}, 0x{block['start']:08x}..0x{block['end']:08x}")
            at = block["start"]
            for begin, end, what in used:
                if not block["start"] <= begin < block["end"]:
                    continue
                if begin - at >= 16:
                    print(f"      0x{at:08x}..0x{begin:08x}  {begin - at:>8}  -")
                print(f"      0x{begin:08x}..0x{end:08x}  {end - begin:>8}  {what}")
                at = max(at, end)
            if block["end"] - at >= 16:
                print(f"      0x{at:08x}..0x{block['end']:08x}  {block['end'] - at:>8}  -")
    return 0


def cmd_unpack(args) -> int:
    stock = load_inputs(args)
    base, dump = stock.base, stock.image
    out = Path(args.output) if args.output else work_dir(args, stock) / "stock"
    out.mkdir(parents=True, exist_ok=True)
    for name in base.regions:
        (out / f"{name}.bin").write_bytes(base.region(dump, name))
    for name in ("main", "boot"):
        fw = Firmware(base, base.region(dump, name))
        sections = fw.sections
        if name == "boot":
            for section in sections:  # the bootloader's layout is not described: its first section is the code
                section.name, section.kind = f".s{section.address:08x}", "data"
            sections[0].kind = "code"
        folder = out / name
        folder.mkdir(exist_ok=True)
        for section in sections:
            (folder / f"{section.address:08x}{section.name}.bin").write_bytes(section.data)
        symbols = base.symbols if name == "main" else {"_c_int00": fw.entry}
        if name == "main":  # with the variables' initial values, so that tables and task objects can be read
            sections = sections + [Section(run_at, bytearray(data), f".init_{run_at:08x}", "data")
                                   for run_at, _size, data in cinit_records(fw) if data is not None]
        (out / f"{name}.elf").write_bytes(write_elf(sections, fw.entry, symbols))
    print(f"Unpacked to {out}: the flash regions, each loaded section, main.elf and boot.elf")
    return 0


def stock_listing(args) -> tuple[Stock, Firmware, list[Insn]]:
    stock = load_inputs(args)
    fw = Firmware(stock.base, stock.base.region(stock.image, "main"))
    folder = work_dir(args, stock)
    folder.mkdir(parents=True, exist_ok=True)
    elf = folder / "stock.elf"
    elf.write_bytes(write_elf(fw.sections, fw.entry, stock.base.symbols))
    return stock, fw, disassemble(elf)


def cmd_disasm(args) -> int:
    stock, fw, insns = stock_listing(args)
    symbols = stock.base.symbols
    if args.where is None:
        out = work_dir(args, stock) / "main.dis"
        out.write_text("\n".join(annotate(fw, insns, symbols)) + "\n")
        print(f"Wrote {out}")
        return 0
    start = parse_address(args.where, symbols)
    print("\n".join(annotate(fw, insns, symbols, start, start + args.bytes)).lstrip("\n"))
    return 0


def cmd_refs(args) -> int:
    stock, _fw, insns = stock_listing(args)
    target = parse_address(args.where, stock.base.symbols)
    found = references(insns, target)
    for address, what in found:
        print(f"  0x{address:08x}  {what}")
    if not found:
        print(f"Nothing in the code refers to 0x{target:08x} directly.")
    return 0


def cmd_build(args) -> int:
    stock = load_inputs(args)
    base, dump = stock.base, stock.image
    mods = [Mod.load(spec) for spec in args.mods]
    name = args.name or ("+".join(mod.name for mod in mods) if mods else "base")
    folder = work_dir(args, stock)
    result = build(base, dump, mods, folder / name)
    out = Path(args.output) if args.output else folder / f"{name}.bin"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(result.image)
    what = f"{stock.model}, firmware {stock.version}"
    if not mods:
        print(f"Base firmware for {what}: {out}")
        print(f"  identical to the stock image (sha256 {sha256(result.image)[:16]}...)")
        return 0
    print(f"Custom firmware for {what}: {out}")
    for mod in mods:
        print(f"  mod {mod.name}: {mod.description}")
    for hook in result.hooks:
        print(f"  hook {hook.name} (0x{hook.address:08x}) -> {hook.replacement}"
              + (f", original as {hook.original}" if hook.original else ""))
    if result.mod_size:
        print(f"  mod area: {result.mod_size} of {base.mod_area[1]} bytes used")
    for note in result.notes:
        print(f"  {note}")
    for line in describe_image(base, dump, result.image):
        print(f"  {line}")
    print(f"  sha256 {sha256(result.image)[:16]}...")
    print(f"For a {stock.model} only: the image carries that model's identity and factory patches.")
    print("Not tested on a pedal by this tool. Read 'Flash and recover' in the README before writing it.")
    return 0


def cmd_check(args) -> int:
    stock = load_inputs(args)
    try:
        image = Path(args.image).read_bytes()
    except OSError as exc:
        raise FwError(f"cannot read {args.image}: {exc.strerror}") from exc
    model, version = identity(image, stock.base.regions)
    print(f"{args.image}: {model}, firmware {version}; compared with {stock.source}")
    for line in describe_image(stock.base, stock.image, image):
        print(line)
    return 0


def cmd_port(args) -> int:
    stock = load_inputs(args)
    draft, text = port(stock, read_image(args.new), work_dir(args, stock) / "port")
    if args.output:
        Path(args.output).write_text(text)
        print(f"Wrote {args.output}: {len(draft.symbols)} of {len(stock.base.symbols)} symbols carried over "
              f"from {stock.base.id}")
    else:
        sys.stdout.write(text)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Build custom firmware for the Zoom FOUR series.")
    parser.add_argument("--stock", help="the stock firmware: a full flash backup of the pedal (768 KB), or one of "
                        "Zoom's macOS updater packages (default: the only backup in ../zoom-four-updater/backups)")
    parser.add_argument("--program", help="take the main program from this other stock firmware (same kinds of "
                        "file): another model's program for the pedal of --stock, which keeps its bootloader, "
                        "identity and factory patches")
    parser.add_argument("--base", help="description of the stock main program (default: the one in base/ that fits)")
    parser.add_argument("--build-dir", default=str(DEFAULT_BUILD))
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("info", help="say what the stock firmware is and what its main program consists of")
    p.add_argument("--memory", action="store_true", help="also show the RAM map")
    p.set_defaults(run=cmd_info)

    p = sub.add_parser("unpack", help="write the flash regions, the loaded sections and ELF files for study")
    p.add_argument("-o", "--output", help="folder (default: build/<model>-<version>/stock)")
    p.set_defaults(run=cmd_unpack)

    p = sub.add_parser("disasm", help="disassemble the main program, or a part of it")
    p.add_argument("where", nargs="?", help="address or symbol (default: everything, to main.dis in the build folder)")
    p.add_argument("-n", "--bytes", type=lambda text: int(text, 0), default=256)
    p.set_defaults(run=cmd_disasm)

    p = sub.add_parser("refs", help="list the code that calls, branches to or loads an address")
    p.add_argument("where", help="address or symbol")
    p.set_defaults(run=cmd_refs)

    p = sub.add_parser("build", help="build a flash image: the base firmware, or the base with mods")
    p.add_argument("mods", nargs="*", help="mod names (folders under mods/) or paths")
    p.add_argument("-o", "--output", help="output file (default: build/<model>-<version>/<name>.bin)")
    p.add_argument("--name", help="name of the build (default: the mods' names)")
    p.set_defaults(run=cmd_build)

    p = sub.add_parser("check", help="show how a flash image differs from the stock one")
    p.add_argument("image")
    p.set_defaults(run=cmd_check)

    p = sub.add_parser("port", help="draft a base for another firmware version by matching its code with --stock's")
    p.add_argument("new", help="the other stock firmware: a flash backup or an updater package")
    p.add_argument("-o", "--output", help="write the draft here (default: print it)")
    p.set_defaults(run=cmd_port)
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.run(args)
    except FwError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except BrokenPipeError:
        return 0


if __name__ == "__main__":
    sys.exit(main())
