#!/usr/bin/env python3
"""Linux port of Zoom's "EFX Updater" firmware updater for the Four series (G1/G1X FOUR and siblings).

Zoom ships the updater only for Windows and macOS. This script replays what the macOS updater does, over ALSA
raw MIDI, using Zoom's own macOS package as its input: the flash procedure, the accepted device ids, the image
names and their MD5 sums are read from the updater's executable, and the images from its ``Resources`` folder.
Nothing of Zoom's is bundled here.

It also adds two things the official updater does not have, for pedals without a published updater (A1 FOUR):
``backup`` reads the pedal's internal flash to a file, and ``restore`` writes such a backup back.

Standard library only. See README.md for the protocol and the caveats; ``update`` and ``restore`` write the
pedal's flash and can leave it unable to start.
"""

from __future__ import annotations

import argparse
import glob
import hashlib
import os
import re
import select
import struct
import sys
import tempfile
import time
import zipfile
import zlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional, Sequence

# ------------------------------------------------------------------ protocol constants

ZOOM = 0x52
CMD_REPLY = 0x00  # F0 52 00 <dev> 00 <status> F7
CMD_CAN_UPDATE = 0x01
CMD_FLASH_WRITE = 0x02
CMD_DONE_UPDATE = 0x04
CMD_FLASH_ERASE = 0x0A
CMD_FILE = 0x60
FILE_DATA = 0x04  # F0 52 00 <dev> 60 04 <sub> ...
FILE_DIRECT_READ = 0x30

IDENTITY_REQUEST = bytes([0xF0, 0x7E, 0x00, 0x06, 0x01, 0xF7])

WRITE_CHUNK = 0x1000  # the updater writes 4096 bytes per message
WRITE_TIMEOUT = 15.0  # seconds, as the updater
ERASE_TIMEOUT = 90.0
REPLY_TIMEOUT = 5.0
MAX_ERRORS = 5  # the updater gives up when more than five replies in a row report an error

OP_ERASE, OP_WRITE = 0, 1
NO_IMAGE = 0xFF

# Where the bootloader keeps its version: the updater reads these four bytes from the pedal and rewrites the
# bootloader only when they differ from the same bytes of its own bootloader image.
BOOT_VERSION_ADDR = 0x27FFC
BOOT_VERSION_SIZE = 4

# The id every updater of the family accepts next to its own model. Assumed to be what a pedal without a valid
# main program reports.
GENERIC_ID = bytes([0x6E, 0x00, 0x0B, 0x00])

MODELS = {
    0x0B: "Four series (no model)",
    0x0C: "G1 FOUR",
    0x0D: "G1X FOUR",
    0x0E: "B1 FOUR",
    0x0F: "B1X FOUR",
    0x10: "GCE-3",
    0x11: "A1 FOUR",
    0x12: "A1X FOUR",
}

# Internal flash layout, as the G1 FOUR / G1X FOUR v2.00 updaters use it. ``backup`` checks it against what it
# read; ``restore`` refuses a backup that does not fit it.
FLASH_SIZE = 0xC0000
BOOT = (0x00000, 0x28000)
PRESET = (0x28000, 0x0B000)
MAIN = (0x33000, 0x8C000)
MAIN_INFO = (0xBF000, 0x01000)
MAIN_INFO_VERSION = 0xFE0  # offset inside MAIN_INFO of the version, ASCII like "2.00"
MAIN_INFO_MARK = 0xFF0
MAIN_INFO_MARK_TEXT = b"Zoom Corporation"
IMAGE_MAGIC = b"TIPA"  # both the bootloader and the main program start with it
# Where a flash image says which model it is: the 4-byte id the pedal reports, then the name it displays.
# Seen in the A1 FOUR backup and in the Preset.bin of the G1, G1X, B1 and B1X FOUR v2.00 packages.
MODEL_ID_ADDR = PRESET[0] + 0xA000


class UpdaterError(Exception):
    """Anything that stops the tool: a bad package, a missing pedal, an unexpected or missing reply."""


# ------------------------------------------------------------------ encoding


def pack7(data: bytes) -> bytes:
    """8-bit to 7-bit: for each group of up to 7 bytes, one byte with their top bits (first byte in bit 6)."""
    out = bytearray()
    for i in range(0, len(data), 7):
        group = data[i:i + 7]
        tops = 0
        for j, byte in enumerate(group):
            if byte & 0x80:
                tops |= 0x40 >> j
        out.append(tops)
        out.extend(b & 0x7F for b in group)
    return bytes(out)


def packed_size(n: int) -> int:
    return n + (n + 6) // 7


def unpack7(packed: bytes) -> bytes:
    out = bytearray()
    for i in range(0, len(packed), 8):
        group = packed[i:i + 8]
        for j, byte in enumerate(group[1:]):
            out.append(byte | (0x80 if group[0] & (0x40 >> j) else 0))
    return bytes(out)


def enc32(value: int) -> bytes:
    """A 32-bit value as five 7-bit bytes, little endian."""
    return bytes((value >> (7 * i)) & 0x7F for i in range(5))


def dec32(raw: bytes) -> int:
    return sum(b << (7 * i) for i, b in enumerate(raw[:5])) & 0xFFFFFFFF


def checksum(data: bytes) -> int:
    """The pedal's CRC: CRC-32 without the final inversion."""
    return zlib.crc32(data) ^ 0xFFFFFFFF


def hexs(data: bytes, limit: int = 32) -> str:
    text = data[:limit].hex(" ")
    return text + (" ..." if len(data) > limit else "")


# ------------------------------------------------------------------ messages


def msg_can_update(dev: int) -> bytes:
    return bytes([0xF0, ZOOM, 0x00, dev, CMD_CAN_UPDATE, 0xF7])


def msg_done_update(dev: int) -> bytes:
    return bytes([0xF0, ZOOM, 0x00, dev, CMD_DONE_UPDATE, 0xF7])


def msg_flash_erase(dev: int, addr: int, size: int) -> bytes:
    return bytes([0xF0, ZOOM, 0x00, dev, CMD_FLASH_ERASE]) + enc32(addr) + enc32(size) + b"\xF7"


def msg_flash_write(dev: int, addr: int, data: bytes) -> bytes:
    if not 0 < len(data) < 0x4000:
        raise ValueError("a write block is 1 to 16383 bytes")
    head = bytes([0xF0, ZOOM, 0x00, dev, CMD_FLASH_WRITE]) + enc32(addr)
    size = bytes([len(data) & 0x7F, (len(data) >> 7) & 0x7F])
    return head + size + pack7(data) + enc32(checksum(data)) + b"\xF7"


def msg_direct_read(dev: int, addr: int, size: int) -> bytes:
    return bytes([0xF0, ZOOM, 0x00, dev, CMD_FILE, FILE_DIRECT_READ]) + enc32(addr) + enc32(size) + b"\xF7"


def parse_identity(message: bytes) -> Optional[tuple[bytes, str]]:
    """(4-byte device id, version text) from an identity reply, or None when it is not one from Zoom."""
    if len(message) < 15 or message[0] != 0xF0 or message[1] != 0x7E or message[3:6] != bytes([0x06, 0x02, ZOOM]):
        return None
    return bytes(message[6:10]), message[10:14].decode("ascii", "replace")


def parse_status(message: bytes, dev: int) -> Optional[int]:
    """The status byte of a plain reply (0 = done), or None when the message is something else."""
    if len(message) == 7 and message[:5] == bytes([0xF0, ZOOM, 0x00, dev, CMD_REPLY]):
        return message[5]
    return None


def parse_direct_read(message: bytes, dev: int) -> Optional[bytes]:
    """The bytes of a direct-read reply; None when it is another message. Raises on a damaged reply."""
    if message[:7] != bytes([0xF0, ZOOM, 0x00, dev, CMD_FILE, FILE_DATA, FILE_DIRECT_READ]):
        return None
    body = message[6:-1]  # from the sub-command on, without F7
    if len(body) < 10:
        raise UpdaterError(f"short read reply: {hexs(message)}")
    count = body[3] | (body[4] << 7)
    packed = body[5:5 + packed_size(count)]
    trailer = body[5 + packed_size(count):]
    if len(packed) != packed_size(count) or len(trailer) != 5:
        raise UpdaterError(f"read reply of {len(message)} bytes does not hold the {count} bytes it announces")
    data = unpack7(packed)
    if dec32(trailer) != checksum(data):
        raise UpdaterError("read reply fails its checksum")
    return data


def model_name(device_id: bytes) -> str:
    if len(device_id) == 4 and device_id[0] == 0x6E:
        return MODELS.get(device_id[2], f"unknown model 0x{device_id[2]:02X}")
    return "unknown device"


# ------------------------------------------------------------------ the updater package


@dataclass(frozen=True)
class Step:
    op: int  # OP_ERASE or OP_WRITE
    addr: int
    size: int  # for a write, 0 means "the whole image"
    image: int  # index into the package's images, NO_IMAGE for an erase

    @property
    def is_bootloader(self) -> bool:
        return self.addr == 0  # the updater's own test: steps at address 0 run only when the bootloader differs


@dataclass
class Package:
    """What one of Zoom's macOS updaters would do: its procedure, the ids it accepts and its images."""

    name: str
    steps: list[Step]
    device_ids: list[bytes]
    images: list[tuple[str, bytes]]  # (name, content), in the updater's order
    port_name: str = "ZOOM G SERIES"
    notes: list[str] = field(default_factory=list)

    def image(self, index: int) -> bytes:
        return self.images[index][1]

    def data_for(self, step: Step) -> bytes:
        data = self.image(step.image)
        return data if step.size == 0 else data[:step.size]

    @property
    def version(self) -> Optional[str]:
        for name, data in self.images:
            if name.upper() == "MAIN_INFO" and len(data) >= MAIN_INFO_VERSION + 4:
                text = data[MAIN_INFO_VERSION:MAIN_INFO_VERSION + 4]
                if re.fullmatch(rb"[0-9]\.[0-9]{2}", text):
                    return text.decode()
        return None

    @property
    def boot_image(self) -> Optional[bytes]:
        for step in self.steps:
            if step.op == OP_WRITE and step.is_bootloader:
                return self.data_for(step)
        return None

    def boot_version(self) -> Optional[bytes]:
        image = self.boot_image
        if image is None or len(image) < BOOT_VERSION_ADDR + BOOT_VERSION_SIZE:
            return None
        return image[BOOT_VERSION_ADDR:BOOT_VERSION_ADDR + BOOT_VERSION_SIZE]


class _MachO:
    """Just enough of a 64-bit little-endian Mach-O to read constants by symbol name."""

    def __init__(self, data: bytes) -> None:
        if data[:4] != b"\xcf\xfa\xed\xfe":
            raise UpdaterError("the updater executable is not a 64-bit Mach-O file")
        self.data = data
        self.sections: list[tuple[int, int, int]] = []  # (address, size, file offset)
        self.symbols: dict[str, int] = {}
        count = struct.unpack_from("<I", data, 16)[0]
        offset = 32
        for _ in range(count):
            command, size = struct.unpack_from("<II", data, offset)
            if size < 8:
                raise UpdaterError("damaged Mach-O load command")
            if command == 0x19:  # LC_SEGMENT_64
                sections = struct.unpack_from("<I", data, offset + 64)[0]
                for i in range(sections):
                    at = offset + 72 + 80 * i
                    address, length, file_offset = struct.unpack_from("<QQI", data, at + 32)
                    kind = struct.unpack_from("<I", data, at + 64)[0] & 0xFF
                    if kind != 1 and file_offset:  # 1 = zero fill: not in the file
                        self.sections.append((address, length, file_offset))
            elif command == 0x02:  # LC_SYMTAB
                symoff, nsyms, stroff, strsize = struct.unpack_from("<4I", data, offset + 8)
                for i in range(nsyms):
                    strx, _type, _sect, _desc, value = struct.unpack_from("<IBBHQ", data, symoff + 16 * i)
                    end = data.find(b"\0", stroff + strx, stroff + strsize)
                    if end > 0 and value:
                        self.symbols.setdefault(data[stroff + strx:end].decode("latin1"), value)
            offset += size

    def address(self, symbol: str) -> int:
        try:
            return self.symbols[symbol]
        except KeyError:
            raise UpdaterError(f"the updater executable has no {symbol}: not an EFX Updater of this kind") from None

    def room(self, symbol: str) -> int:
        """Bytes from a symbol to the next one."""
        start = self.address(symbol)
        later = [value for value in self.symbols.values() if value > start]
        return (min(later) - start) if later else 0

    def read(self, address: int, size: int) -> bytes:
        for start, length, file_offset in self.sections:
            if start <= address and address + size <= start + length:
                at = file_offset + address - start
                return self.data[at:at + size]
        raise UpdaterError(f"address 0x{address:x} is not in the updater executable")

    def cstring(self, address: int, limit: int = 256) -> str:
        for start, length, file_offset in self.sections:
            if start <= address < start + length:
                at = file_offset + address - start
                end = self.data.find(b"\0", at, at + limit)
                if end < 0:
                    break
                return self.data[at:end].decode("latin1")
        raise UpdaterError(f"no text at 0x{address:x} in the updater executable")

    def cfstring(self, address: int) -> str:
        """The text of a constant NSString: {isa, flags, characters, length}."""
        return self.cstring(struct.unpack("<Q", self.read(address + 16, 8))[0])


def _find_app(root: Path) -> Path:
    apps = sorted(p for p in root.rglob("*.app") if "__MACOSX" not in p.parts and (p / "Contents" / "MacOS").is_dir())
    if root.suffix == ".app" and (root / "Contents" / "MacOS").is_dir():
        apps = [root]
    if len(apps) != 1:
        raise UpdaterError(f"expected one updater .app under {root}, found {len(apps)}")
    return apps[0]


def _extract_zip(path: Path, target: Path) -> None:
    """Unpack a zip without trusting its member names."""
    with zipfile.ZipFile(path) as archive:
        total = 0
        for info in archive.infolist():
            name = Path(info.filename)
            if info.is_dir() or name.is_absolute() or ".." in name.parts or "__MACOSX" in name.parts:
                continue
            total += info.file_size
            if total > 200_000_000:
                raise UpdaterError("the zip is larger than an updater package can be")
            out = target / name
            out.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(info) as src, open(out, "wb") as dst:
                dst.write(src.read())


def load_package(path: str | os.PathLike) -> Package:
    """Read Zoom's macOS updater: a ``..._Mac_E.zip``, the folder it unpacks to, or the ``.app`` itself."""
    source = Path(path)
    if not source.exists():
        raise UpdaterError(f"no such file or folder: {source}")
    if source.is_file():
        if not zipfile.is_zipfile(source):
            raise UpdaterError(f"{source} is not a zip; give the macOS updater zip, its folder or its .app")
        with tempfile.TemporaryDirectory(prefix="zoom-updater-") as tmp:
            _extract_zip(source, Path(tmp))
            return _load_app(_find_app(Path(tmp)))
    return _load_app(_find_app(source))


def _load_app(app: Path) -> Package:
    executables = [p for p in (app / "Contents" / "MacOS").iterdir() if p.is_file()]
    if len(executables) != 1:
        raise UpdaterError(f"expected one executable in {app.name}/Contents/MacOS")
    binary = _MachO(executables[0].read_bytes())

    count = binary.room("_RomProcedure") // 16
    if not 1 <= count <= 64:
        raise UpdaterError("cannot tell how long the updater's flash procedure is")
    steps = [Step(*struct.unpack("<4I", binary.read(binary.address("_RomProcedure") + 16 * i, 16)))
             for i in range(count)]

    ids: list[bytes] = []
    for i in range(min(binary.room("_kTargetDeviceIDs") // 4, 16)):
        raw = binary.read(binary.address("_kTargetDeviceIDs") + 4 * i, 4)
        if raw == b"\0\0\0\0" or raw[0] != 0x6E:
            break
        ids.append(raw)
    if not ids:
        raise UpdaterError("the updater names no target device")

    names: list[str] = []
    sums: list[str] = []
    slots = min(binary.room("_BinName") // 8, 16)
    for i in range(slots):
        name_ref = struct.unpack("<Q", binary.read(binary.address("_BinName") + 8 * i, 8))[0]
        sum_ref = struct.unpack("<Q", binary.read(binary.address("_MD5Tbl") + 8 * i, 8))[0]
        if not name_ref or not sum_ref:
            break
        names.append(binary.cfstring(name_ref))
        sums.append(binary.cfstring(sum_ref).lower())

    images: list[tuple[str, bytes]] = []
    resources = app / "Contents" / "Resources"
    for name, expected in zip(names, sums):
        if not re.fullmatch(r"[A-Za-z0-9_]{1,32}", name):
            raise UpdaterError(f"unexpected image name in the updater: {name!r}")
        file = resources / f"{name}.bin"
        if not file.is_file():
            raise UpdaterError(f"the package lacks {name}.bin")
        data = file.read_bytes()
        if hashlib.md5(data).hexdigest() != expected:
            raise UpdaterError(f"{name}.bin does not match the MD5 the updater expects: the package is damaged")
        images.append((name, data))

    port_name = "ZOOM G SERIES"
    try:
        port_name = binary.cfstring(struct.unpack("<Q", binary.read(binary.address("_kTargetDevice"), 8))[0])
    except UpdaterError:
        pass

    package = Package(app.name.removesuffix(".app"), steps, ids, images, port_name)
    check_package(package)
    return package


def check_package(package: Package) -> None:
    """Refuse a procedure this tool does not understand, before anything is sent to a pedal."""
    erased: list[tuple[int, int]] = []
    for number, step in enumerate(package.steps, 1):
        where = f"step {number}"
        if step.op == OP_ERASE:
            if step.size == 0 or step.addr + step.size > 0x1000000 or step.addr % 0x1000 or step.size % 0x1000:
                raise UpdaterError(f"{where}: unexpected erase range 0x{step.addr:x}+0x{step.size:x}")
            erased.append((step.addr, step.addr + step.size))
        elif step.op == OP_WRITE:
            if step.image >= len(package.images):
                raise UpdaterError(f"{where}: writes an image the package does not have")
            data = package.data_for(step)
            if not data or (step.size and len(data) != step.size):
                raise UpdaterError(f"{where}: {package.images[step.image][0]}.bin is shorter than the step writes")
            end = step.addr + len(data)
            if not any(start <= step.addr and end <= stop for start, stop in erased):
                raise UpdaterError(f"{where}: writes 0x{step.addr:x}..0x{end:x} without erasing it first")
        else:
            raise UpdaterError(f"{where}: unknown operation {step.op}")
    used = {step.image for step in package.steps if step.op == OP_WRITE}
    for index, (name, _data) in enumerate(package.images):
        if index not in used:
            package.notes.append(f"{name}.bin is in the package but the updater never writes it")
    if package.boot_image is not None and package.boot_version() is None:
        raise UpdaterError("the bootloader image is too short to hold its version")


# ------------------------------------------------------------------ MIDI transport


class RawMidi:
    """An ALSA raw MIDI device (``/dev/snd/midiC<card>D<device>``) as a SysEx pipe."""

    def __init__(self, path: str) -> None:
        self.path = path
        try:
            self.fd = os.open(path, os.O_RDWR | os.O_NONBLOCK)
        except OSError as exc:
            hint = " (is another program using the pedal, or are you missing the 'audio' group?)"
            raise UpdaterError(f"cannot open {path}: {exc.strerror}{hint}") from exc
        self.buffer = bytearray()

    def close(self) -> None:
        if self.fd >= 0:
            os.close(self.fd)
            self.fd = -1

    def flush_input(self) -> None:
        self.buffer.clear()
        while select.select([self.fd], [], [], 0.05)[0]:
            if not os.read(self.fd, 4096):
                break

    def send(self, message: bytes) -> None:
        view = memoryview(message)
        deadline = time.monotonic() + 30
        while view:
            if not select.select([], [self.fd], [], max(0.0, deadline - time.monotonic()))[1]:
                raise UpdaterError("the MIDI port does not accept data")
            try:
                view = view[os.write(self.fd, view):]
            except BlockingIOError:
                continue
            except OSError as exc:
                raise UpdaterError(f"writing to {self.path} failed: {exc.strerror} (pedal unplugged?)") from exc

    def receive(self, timeout: float) -> Optional[bytes]:
        """The next complete SysEx message, or None when the time is up."""
        deadline = time.monotonic() + timeout
        while True:
            message = self._take()
            if message is not None:
                return message
            left = deadline - time.monotonic()
            if left <= 0 or not select.select([self.fd], [], [], left)[0]:
                return None
            try:
                chunk = os.read(self.fd, 65536)
            except BlockingIOError:
                continue
            except OSError as exc:
                raise UpdaterError(f"reading from {self.path} failed: {exc.strerror} (pedal unplugged?)") from exc
            if not chunk:
                raise UpdaterError(f"{self.path} closed (pedal unplugged?)")
            self.buffer.extend(b for b in chunk if b < 0xF8)  # drop real-time bytes

    def _take(self) -> Optional[bytes]:
        start = self.buffer.find(0xF0)
        if start < 0:
            self.buffer.clear()
            return None
        del self.buffer[:start]
        end = self.buffer.find(0xF7)
        if end < 0:
            return None
        message = bytes(self.buffer[:end + 1])
        del self.buffer[:end + 1]
        return message


def find_ports() -> list[tuple[str, str]]:
    """(device path, card name) of every raw MIDI port of a Zoom USB device."""
    found = []
    try:
        cards = Path("/proc/asound/cards").read_text()
    except OSError:
        return found
    for number, name in re.findall(r"^\s*(\d+)\s+\[[^\]]*\]\s*:\s*\S+\s+-\s+(.*)$", cards, re.M):
        usb_id = ""
        try:
            usb_id = Path(f"/proc/asound/card{number}/usbid").read_text().strip()
        except OSError:
            pass
        if usb_id.startswith("1686:") or "ZOOM" in name.upper():
            for device in sorted(glob.glob(f"/dev/snd/midiC{number}D*")):
                found.append((device, name.strip()))
    return found


def open_port(port: Optional[str]) -> RawMidi:
    if port:
        return RawMidi(port)
    ports = find_ports()
    if not ports:
        raise UpdaterError("no Zoom pedal found; connect it by USB, or name the port with --port /dev/snd/midiC?D?")
    if len(ports) > 1:
        listing = ", ".join(f"{path} ({name})" for path, name in ports)
        raise UpdaterError(f"more than one Zoom device: {listing}; choose one with --port")
    return RawMidi(ports[0][0])


# ------------------------------------------------------------------ talking to the pedal


class Pedal:
    def __init__(self, transport, log: Callable[[str], None] = print) -> None:
        self.io = transport
        self.log = log
        self.device_id = b""
        self.version = ""

    @property
    def dev(self) -> int:
        return self.device_id[0]

    def _ask(self, message: bytes, parse: Callable[[bytes], object], timeout: float, what: str):
        self.io.flush_input()
        self.io.send(message)
        deadline = time.monotonic() + timeout
        while True:
            left = deadline - time.monotonic()
            reply = self.io.receive(left) if left > 0 else None
            if reply is None:
                raise UpdaterError(f"no answer to {what} within {timeout:g} s")
            parsed = parse(reply)
            if parsed is not None:
                return parsed
            # anything else (a knob turned, another program's traffic) is not ours

    def identify(self) -> tuple[bytes, str]:
        self.device_id, self.version = self._ask(IDENTITY_REQUEST, parse_identity, REPLY_TIMEOUT, "the identity request")
        return self.device_id, self.version

    def _command(self, message: bytes, timeout: float, what: str) -> int:
        return self._ask(message, lambda m: parse_status(m, self.dev), timeout, what)

    def can_update(self) -> bool:
        return self._command(msg_can_update(self.dev), REPLY_TIMEOUT, "the update request") == 0

    def done_update(self) -> None:
        status = self._command(msg_done_update(self.dev), REPLY_TIMEOUT, "the end-of-update message")
        if status != 0:
            raise UpdaterError(f"the pedal answered the end-of-update message with error {status}")

    def read(self, addr: int, size: int) -> bytes:
        data = self._ask(msg_direct_read(self.dev, addr, size), lambda m: self._read_reply(m), REPLY_TIMEOUT,
                         f"reading 0x{addr:05x}")
        if len(data) != size:
            raise UpdaterError(f"asked for {size} bytes at 0x{addr:05x}, got {len(data)}")
        return data

    def _read_reply(self, message: bytes) -> Optional[bytes]:
        data = parse_direct_read(message, self.dev)
        if data is None and message[:5] == bytes([0xF0, ZOOM, 0x00, self.dev, CMD_FILE]):
            raise UpdaterError(f"the pedal refused the read: {hexs(message)}")
        if data is None and parse_status(message, self.dev) not in (None, 0):
            raise UpdaterError(f"the pedal refused the read: {hexs(message)}")
        return data

    def _retrying(self, message: bytes, timeout: float, what: str) -> None:
        """Send until the pedal reports success, as the updater does: an error reply is retried, silence is not."""
        errors = 0
        while True:
            status = self._command(message, timeout, what)
            if status == 0:
                return
            errors += 1
            if errors > MAX_ERRORS:
                raise UpdaterError(f"{what}: the pedal reported error {status} {errors} times in a row")
            self.log(f"  {what}: error {status}, trying again ({errors}/{MAX_ERRORS})")

    def erase(self, addr: int, size: int) -> None:
        self._retrying(msg_flash_erase(self.dev, addr, size), ERASE_TIMEOUT, f"erasing 0x{addr:05x}")

    def write(self, addr: int, data: bytes, progress: Callable[[int, int], None] = lambda done, total: None) -> None:
        for offset in range(0, len(data), WRITE_CHUNK):
            block = data[offset:offset + WRITE_CHUNK]
            self._retrying(msg_flash_write(self.dev, addr + offset, block), WRITE_TIMEOUT,
                           f"writing 0x{addr + offset:05x}")
            progress(offset + len(block), len(data))


def _progress(label: str) -> Callable[[int, int], None]:
    tty = sys.stdout.isatty()
    last = [-1]

    def show(done: int, total: int) -> None:
        percent = done * 100 // total
        if tty:
            print(f"\r  {label} {percent:3d} %", end="\n" if done >= total else "", flush=True)
        elif percent // 10 != last[0] // 10 or done >= total:
            print(f"  {label} {percent:3d} %", flush=True)
        last[0] = percent

    return show


def describe_step(package: Package, step: Step) -> str:
    if step.op == OP_ERASE:
        text = f"erase 0x{step.addr:05x}..0x{step.addr + step.size:05x}"
    else:
        data = package.data_for(step)
        text = f"write 0x{step.addr:05x}..0x{step.addr + len(data):05x} from {package.images[step.image][0]}.bin"
    return text + ("  [bootloader: only when its version differs]" if step.is_bootloader else "")


def run_procedure(pedal: Pedal, package: Package, with_bootloader: bool) -> None:
    """The updater's main loop: every step in order; the bootloader steps only when asked."""
    steps = [s for s in package.steps if with_bootloader or not s.is_bootloader]
    for number, step in enumerate(steps, 1):
        pedal.log(f"[{number}/{len(steps)}] {describe_step(package, step).split('  [')[0]}")
        if step.op == OP_ERASE:
            pedal.erase(step.addr, step.size)
        else:
            pedal.write(step.addr, package.data_for(step), _progress("written"))


def verify_procedure(pedal: Pedal, package: Package, with_bootloader: bool, chunk: int = 256) -> None:
    """Read back everything the procedure wrote and compare. Raises before the pedal is told the update is done."""
    steps = [s for s in package.steps if s.op == OP_WRITE and (with_bootloader or not s.is_bootloader)]
    total = sum(len(package.data_for(s)) for s in steps)
    done = 0
    show = _progress("verified")
    for step in steps:
        data = package.data_for(step)
        for offset in range(0, len(data), chunk):
            expected = data[offset:offset + chunk]
            if pedal.read(step.addr + offset, len(expected)) != expected:
                raise UpdaterError(f"verification failed at 0x{step.addr + offset:05x}: the flash does not hold "
                                   "what was written")
            done += len(expected)
            show(done, total)


# ------------------------------------------------------------------ commands


def confirm(question: str, word: str, assume_yes: bool) -> None:
    if assume_yes:
        return
    if not sys.stdin.isatty():
        raise UpdaterError("this needs a confirmation; run it in a terminal or pass --yes")
    if input(f"{question}\nType {word} to go on: ").strip() != word:
        raise UpdaterError("cancelled; nothing was written")


def enter_update_mode(pedal: Pedal) -> None:
    device_id, version = pedal.identify()
    pedal.log(f"Pedal: {model_name(device_id)} (id {device_id.hex(' ')}), reports version {version!r}")
    if not pedal.can_update():
        raise UpdaterError(
            "the pedal is not in firmware update mode. Unplug it, hold both footswitches (or what the pedal's "
            "update guide says) while plugging the USB cable in, until it shows FIRMWARE UPDATE, and run this again")


def cmd_inspect(args) -> int:
    package = load_package(args.package)
    print(f"{package.name}")
    print(f"  firmware version : {package.version or 'unknown'}")
    boot = package.boot_version()
    print(f"  bootloader       : {boot.decode('ascii', 'replace') if boot else 'not in the package'}")
    print("  accepts          : " + ", ".join(f"{model_name(i)} ({i.hex(' ')})" for i in package.device_ids))
    print("  images (MD5 checked against the updater's table):")
    for name, data in package.images:
        print(f"    {name + '.bin':<14} {len(data):>8} bytes  {hashlib.md5(data).hexdigest()}")
    print("  procedure:")
    for number, step in enumerate(package.steps, 1):
        print(f"    {number}. {describe_step(package, step)}")
    for note in package.notes:
        print(f"  note: {note}")
    return 0


def cmd_info(args) -> int:
    pedal = Pedal(open_port(args.port))
    try:
        device_id, version = pedal.identify()
        print(f"Port   : {pedal.io.path}")
        print(f"Model  : {model_name(device_id)} (id {device_id.hex(' ')})")
        print(f"Version: {version}")
        if args.update_mode:
            ready = pedal.can_update()
            print(f"Update mode: {'yes' if ready else 'no'}")
            if ready:
                boot = pedal.read(BOOT_VERSION_ADDR, BOOT_VERSION_SIZE)
                print(f"Bootloader : {boot.decode('ascii', 'replace')!r} ({boot.hex(' ')})")
    finally:
        pedal.io.close()
    return 0


def cmd_update(args) -> int:
    package = load_package(args.package)
    print(f"Package: {package.name}, firmware {package.version or '?'}")
    if args.dry_run:
        messages = 0
        for number, step in enumerate(package.steps, 1):
            count = 1 if step.op == OP_ERASE else -(-len(package.data_for(step)) // WRITE_CHUNK)
            messages += count
            print(f"  {number}. {describe_step(package, step)}  ({count} message{'s' if count != 1 else ''})")
        print(f"Dry run: {messages} messages would be sent; no MIDI port was opened.")
        return 0

    pedal = Pedal(open_port(args.port))
    writing = False
    try:
        enter_update_mode(pedal)
        targets = ", ".join(model_name(i) for i in package.device_ids if i != GENERIC_ID)
        if pedal.device_id not in package.device_ids:
            raise UpdaterError(f"this package is for {targets}; the connected pedal is a "
                               f"{model_name(pedal.device_id)}. Nothing was written")
        model_known = pedal.device_id != GENERIC_ID
        if not model_known:
            print(f"The pedal does not say which model it is. This package is for: {targets}.")

        with_bootloader = False
        boot = package.boot_version()
        if boot is not None:
            current = pedal.read(BOOT_VERSION_ADDR, BOOT_VERSION_SIZE)
            differs = current != boot
            print(f"Bootloader on the pedal: {current.decode('ascii', 'replace')!r}; "
                  f"in the package: {boot.decode('ascii', 'replace')!r}")
            if differs and args.skip_bootloader:
                print("The bootloader differs, but --skip-bootloader keeps the pedal's own.")
            with_bootloader = differs and not args.skip_bootloader

        print("About to rewrite the pedal's firmware" + (" AND ITS BOOTLOADER" if with_bootloader else "") + ".")
        if with_bootloader:
            print("If rewriting the bootloader is interrupted, the pedal cannot be recovered over USB.")
        confirm(f"Target: {targets}. Do not unplug the pedal until this finishes.", "UPDATE", args.yes)
        started = time.monotonic()
        writing = True
        run_procedure(pedal, package, with_bootloader)
        if not args.no_verify:
            verify_procedure(pedal, package, with_bootloader)
        pedal.done_update()
        print(f"Update complete in {time.monotonic() - started:.0f} s. Unplug the pedal and power it on again.")
    except UpdaterError:
        if writing:
            print("The update did not finish. Keep the pedal in update mode (or enter it again) and rerun the "
                  "command; do not expect it to start normally before an update completes.", file=sys.stderr)
        raise
    finally:
        pedal.io.close()
    return 0


def check_backup(image: bytes) -> list[str]:
    """Why a flash dump does not look like the layout this tool knows; empty when it does."""
    problems = []
    if len(image) != FLASH_SIZE:
        return [f"it is {len(image)} bytes, a full backup is {FLASH_SIZE}"]
    if image[BOOT[0]:BOOT[0] + 4] != IMAGE_MAGIC:
        problems.append("no bootloader image at 0x00000")
    if image[MAIN[0]:MAIN[0] + 4] != IMAGE_MAGIC:
        problems.append("no main program at 0x33000")
    info = image[MAIN_INFO[0]:MAIN_INFO[0] + MAIN_INFO[1]]
    if info[MAIN_INFO_MARK:MAIN_INFO_MARK + 16] != MAIN_INFO_MARK_TEXT:
        problems.append("no validity mark at 0xBFFF0")
    if not re.fullmatch(rb"[0-9]\.[0-9]{2}", info[MAIN_INFO_VERSION:MAIN_INFO_VERSION + 4]):
        problems.append("no version at 0xBFFE0")
    return problems


def cmd_backup(args) -> int:
    out = Path(args.output)
    if out.exists() and not args.force:
        raise UpdaterError(f"{out} exists; choose another name or pass --force")
    if not 1 <= args.chunk <= 8192:
        raise UpdaterError("--chunk is 1 to 8192 bytes")
    start, size = args.start, args.size
    pedal = Pedal(open_port(args.port))
    try:
        enter_update_mode(pedal)
        show = _progress("read")
        image = bytearray()
        while len(image) < size:
            count = min(args.chunk, size - len(image))
            image += pedal.read(start + len(image), count)
            show(len(image), size)
        if not args.no_verify:
            print("Reading again to compare...")
            again = bytearray()
            show = _progress("verified")
            while len(again) < size:
                count = min(args.chunk, size - len(again))
                again += pedal.read(start + len(again), count)
                show(len(again), size)
            if again != image:
                raise UpdaterError("the two reads differ; the backup was not saved")
    finally:
        pedal.io.close()
    out.write_bytes(image)
    print(f"Saved {len(image)} bytes to {out} (sha256 {hashlib.sha256(image).hexdigest()[:16]}...)")
    if start == 0 and size == FLASH_SIZE:
        problems = check_backup(bytes(image))
        if problems:
            print("This does NOT look like the flash layout this tool knows: " + "; ".join(problems))
            print("Keep the file, but 'restore' will refuse it.")
        else:
            info = image[MAIN_INFO[0]:]
            print(f"Layout check passed: bootloader, main program and firmware "
                  f"{info[MAIN_INFO_VERSION:MAIN_INFO_VERSION + 4].decode()} found where expected.")
    return 0


def backup_package(image: bytes, name: str) -> Package:
    """A procedure that rewrites everything but the bootloader from a full flash dump."""
    problems = check_backup(image)
    if problems:
        raise UpdaterError("not a usable backup: " + "; ".join(problems))

    def region(span: tuple[int, int]) -> bytes:
        return image[span[0]:span[0] + span[1]]

    main = region(MAIN).rstrip(b"\xff")
    main += b"\xff" * (-len(main) % WRITE_CHUNK)  # whole blocks; what follows stays erased
    images = [("Main", main), ("MAIN_INFO", region(MAIN_INFO)), ("Preset", region(PRESET))]
    steps = [
        Step(OP_ERASE, MAIN_INFO[0], MAIN_INFO[1], NO_IMAGE),  # first: the pedal stays in update mode if this fails
        Step(OP_ERASE, PRESET[0], PRESET[1], NO_IMAGE),
        Step(OP_WRITE, PRESET[0], PRESET[1], 2),
        Step(OP_ERASE, MAIN[0], MAIN[1], NO_IMAGE),
        Step(OP_WRITE, MAIN[0], 0, 0),
        Step(OP_WRITE, MAIN_INFO[0], MAIN_INFO[1], 1),  # last: marks the main program valid
    ]
    package = Package(name, steps, [], images)
    check_package(package)
    return package


def image_model(image: bytes) -> Optional[bytes]:
    """The device id a flash image carries, or None when it has none where the known images have theirs."""
    raw = bytes(image[MODEL_ID_ADDR:MODEL_ID_ADDR + 4])
    return raw if len(raw) == 4 and raw[0] == GENERIC_ID[0] and raw[1] == 0 and raw[3] == 0 else None


def cmd_restore(args) -> int:
    image = Path(args.backup).read_bytes()
    package = backup_package(image, Path(args.backup).name)
    target = image_model(image)
    print(f"Backup: {package.name}, firmware {package.version}"
          + (f", {model_name(target)}" if target else ", model not stated"))
    for number, step in enumerate(package.steps, 1):
        print(f"  {number}. {describe_step(package, step)}")
    if args.dry_run:
        print("Dry run: no MIDI port was opened.")
        return 0
    pedal = Pedal(open_port(args.port))
    writing = False
    try:
        enter_update_mode(pedal)
        current = pedal.read(BOOT_VERSION_ADDR, BOOT_VERSION_SIZE)
        saved = image[BOOT_VERSION_ADDR:BOOT_VERSION_ADDR + BOOT_VERSION_SIZE]
        if current != saved:
            raise UpdaterError(f"the pedal's bootloader is {current!r}, the backup was taken with {saved!r}: "
                               "this backup is from another pedal or bootloader. Nothing was written")
        # The image brings its model's identity and factory patches along, and the A1's main program is not
        # the G1's and B1's: writing another model's image is refused unless asked for.
        if target is not None and pedal.device_id not in (target, GENERIC_ID):
            if not args.any_model:
                raise UpdaterError(f"this image is for a {model_name(target)}; the connected pedal is a "
                                   f"{model_name(pedal.device_id)}. Nothing was written (--any-model overrides)")
            print(f"--any-model: writing a {model_name(target)} image to a {model_name(pedal.device_id)}.")
        elif pedal.device_id == GENERIC_ID and target is not None:
            print(f"The pedal does not say which model it is. This image is for a {model_name(target)}.")
        print("About to rewrite the pedal's presets and main program from the backup (the bootloader is kept).")
        print("This is NOT something Zoom's updater does and it has not been tested by Zoom or on your model.")
        confirm("Do not unplug the pedal until this finishes.", "RESTORE", args.yes)
        started = time.monotonic()
        writing = True
        run_procedure(pedal, package, with_bootloader=False)
        if not args.no_verify:
            verify_procedure(pedal, package, with_bootloader=False)
        pedal.done_update()
        print(f"Restore complete in {time.monotonic() - started:.0f} s. Unplug the pedal and power it on again.")
    except UpdaterError:
        if writing:
            print("The restore did not finish. Keep the pedal in update mode (or enter it again) and rerun the "
                  "command; do not expect it to start normally before a restore completes.", file=sys.stderr)
        raise
    finally:
        pedal.io.close()
    return 0


def _number(text: str) -> int:
    return int(text, 0)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Firmware updater for Zoom Four-series pedals on Linux.")
    sub = parser.add_subparsers(dest="command", required=True)

    def with_port(p):
        p.add_argument("--port", help="raw MIDI device, e.g. /dev/snd/midiC2D0 (default: the only Zoom device)")

    p = sub.add_parser("inspect", help="show what an official macOS updater package would do (no pedal needed)")
    p.add_argument("package", help="Zoom's ..._Mac_E.zip, its unpacked folder or the .app")
    p.set_defaults(run=cmd_inspect)

    p = sub.add_parser("info", help="ask the pedal who it is (safe in any mode)")
    with_port(p)
    p.add_argument("--update-mode", action="store_true",
                   help="also ask whether it is in update mode and, if so, read the bootloader version")
    p.set_defaults(run=cmd_info)

    p = sub.add_parser("update", help="write an official package to the pedal")
    p.add_argument("package", help="Zoom's ..._Mac_E.zip, its unpacked folder or the .app")
    with_port(p)
    p.add_argument("--dry-run", action="store_true", help="show the plan; open no port, send nothing")
    p.add_argument("--skip-bootloader", action="store_true",
                   help="never rewrite the bootloader, even when the package has another version")
    p.add_argument("--yes", action="store_true", help="do not ask for confirmation")
    p.add_argument("--no-verify", action="store_true", help="do not read the flash back before finishing")
    p.set_defaults(run=cmd_update)

    p = sub.add_parser("backup", help="read the pedal's internal flash to a file (read only; update mode)")
    p.add_argument("output")
    with_port(p)
    p.add_argument("--start", type=_number, default=0)
    p.add_argument("--size", type=_number, default=FLASH_SIZE)
    p.add_argument("--chunk", type=_number, default=256, help="bytes per request (default 256)")
    p.add_argument("--no-verify", action="store_true", help="read once instead of twice")
    p.add_argument("--force", action="store_true", help="overwrite the output file")
    p.set_defaults(run=cmd_backup)

    p = sub.add_parser("restore", help="write a full backup back, bootloader excepted (experimental)")
    p.add_argument("backup")
    with_port(p)
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--yes", action="store_true")
    p.add_argument("--no-verify", action="store_true", help="do not read the flash back before finishing")
    p.add_argument("--any-model", action="store_true",
                   help="write the image even when it is for another model than the connected pedal")
    p.set_defaults(run=cmd_restore)
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.run(args)
    except UpdaterError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\ninterrupted", file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())
