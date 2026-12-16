"""Tests for tools/zfw.py: python3 -m unittest (in this folder).

Three groups: pure ones, ones that need a stock firmware, and ones that also need the cross toolchain.
The stock firmwares are the A1 FOUR backup in ../zoom-four-updater/backups and Zoom's G1/B1 updater
packages in ../zoom-four-updater/downloads ("make packages" fetches them); every test that reads one is run
for each base and skipped where its firmware is missing.
"""

import cmath
import ctypes
import math
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
import zfw  # noqa: E402

sys.path.insert(0, str(zfw.UPDATER_DIR))

A1 = zfw.BACKUPS_DIR / "a1four-1.01.bin"
PACKAGES = {model: zfw.UPDATER_DIR / "downloads" / f"{model.replace(' ', '_')}_v2.00_Mac_E.zip"
            for model in ("G1 FOUR", "G1X FOUR", "B1 FOUR", "B1X FOUR")}
G1 = PACKAGES["G1 FOUR"]
HAVE_TOOLS = zfw.tool("gcc") is not None and zfw.tool("objdump") is not None
need_tools = unittest.skipUnless(HAVE_TOOLS, "no tic6x toolchain")


def sample_ais() -> bytes:
    return zfw.build_ais([
        zfw.Cmd(zfw.OP_SEQ_READ),
        zfw.Cmd(zfw.OP_FUNCTION, (0x00020005, 0x11, 0x22)),
        zfw.Cmd(zfw.OP_LOAD, (0xC0001000, 5), b"hello"),
        zfw.Cmd(zfw.OP_LOAD, (0xC0002000, 8), b"12345678"),
        zfw.Cmd(zfw.OP_JUMP_CLOSE, (0xC0001000,)),
    ])


class AisTest(unittest.TestCase):
    def test_round_trip(self):
        image = sample_ais()
        cmds, size = zfw.parse_ais(image + b"\xff" * 64)
        self.assertEqual(size, len(image))
        self.assertEqual(zfw.build_ais(cmds), image)
        self.assertEqual([c.op for c in cmds], [zfw.OP_SEQ_READ, zfw.OP_FUNCTION, zfw.OP_LOAD, zfw.OP_LOAD,
                                                zfw.OP_JUMP_CLOSE])
        self.assertEqual(cmds[2].data, b"hello")

    def test_sections_are_padded_to_words(self):
        image = sample_ais()
        at = image.index(b"hello")
        self.assertEqual(image[at:at + 8], b"hello\0\0\0")

    def test_rejects_garbage(self):
        with self.assertRaises(zfw.FwError):
            zfw.parse_ais(b"\xff" * 64)
        with self.assertRaises(zfw.FwError):
            zfw.parse_ais(struct.pack("<II", zfw.AIS_MAGIC, 0x12345678))
        with self.assertRaises(zfw.FwError):  # a section longer than the file
            zfw.parse_ais(struct.pack("<IIII", zfw.AIS_MAGIC, zfw.OP_LOAD, 0xC0000000, 100) + b"abc")

    def test_bootloader_view_matches(self):
        sections, entry = zfw.bootloader_view(sample_ais() + b"\xff" * 32)
        self.assertEqual(sections, [(0xC0001000, b"hello"), (0xC0002000, b"12345678")])
        self.assertEqual(entry, 0xC0001000)

    def test_bootloader_view_sees_what_ais_rules_hide(self):
        # An operand that equals the load command: the bootloader takes it for a command.
        image = zfw.build_ais([zfw.Cmd(zfw.OP_FUNCTION, (0x00010005, zfw.OP_JUMP_CLOSE)),
                               zfw.Cmd(zfw.OP_LOAD, (0xC0001000, 4), b"abcd"),
                               zfw.Cmd(zfw.OP_JUMP_CLOSE, (0xC0001000,))])
        sections, _entry = zfw.bootloader_view(image)
        self.assertEqual(sections, [])


class EncodingTest(unittest.TestCase):
    def test_rle(self):
        self.assertEqual(zfw.rle_decode(bytes([0x41, 1, 2, 3, 0x41, 0, 0, 0])), bytes([1, 2, 3]))
        self.assertEqual(zfw.rle_decode(bytes([0x41, 9, 0x41, 7, 0, 0x41, 0, 0, 0])), bytes([9]) + bytes(7))
        self.assertEqual(zfw.rle_decode(bytes([0x41, 0x41, 2, 0x41, 0, 0, 0])), b"AA")
        self.assertEqual(zfw.rle_decode(bytes([1, 1, 0, 0x09, 0x40, 0, 1, 0, 0, 0])), bytes(0x940))

    def test_callp_matches_the_firmware(self):
        # get_ui_event begins with: c0154ccc: 10362010  callp .S1 0xc016fdc0,a3
        self.assertEqual(zfw.callp_a3(0xC0154CCC, 0xC016FDC0), 0x10362010)
        self.assertEqual(zfw.decode_callp(0xC0154CCC, 0x10362010), (0xC016FDC0, "a3"))
        # 11809d30: 10033812  callp .S2 0x1180b6e0,b3
        self.assertEqual(zfw.decode_callp(0x11809D30, 0x10033812), (0x1180B6E0, "b3"))
        self.assertIsNone(zfw.decode_callp(0xC0154CD0, 0x0013EA5A))

    def test_callp_backwards_and_range(self):
        word = zfw.callp_a3(0xC01E4000, 0xC0154CC0)
        self.assertEqual(zfw.decode_callp(0xC01E4000, word), (0xC0154CC0, "a3"))
        with self.assertRaises(zfw.FwError):
            zfw.callp_a3(0x1180AFC0, 0xC01E4000)  # internal RAM to SDRAM
        with self.assertRaises(zfw.FwError):
            zfw.callp_a3(0xC0154CCC, 0xC01E4002)

    def test_constants_match_the_firmware(self):
        # the far-call stub at 0x1180b6c0: 0fc2602a mvk -31552,b31; 0fe00b6a mvkh; b31 = 0xc01684c0
        self.assertEqual(zfw.mvk(31, True, 0xC01684C0), (0x0FC2602A, 0x0FE00B6A))
        # c016b798/c016b7a4: [!a0] mvk 21824,a3 / mvkh: without the condition 01aaa028, 01e00b68
        self.assertEqual(zfw.mvk(3, False, 0xC0165540), (0x01AAA028, 0x01E00B68))

    def test_parse_address(self):
        symbols = {"f": 0x1000}
        self.assertEqual(zfw.parse_address(0x20, symbols), 0x20)
        self.assertEqual(zfw.parse_address("0x20", symbols), 0x20)
        self.assertEqual(zfw.parse_address("f", symbols), 0x1000)
        self.assertEqual(zfw.parse_address("f+0x10", symbols), 0x1010)
        self.assertEqual(zfw.parse_address("f - 4", symbols), 0xFFC)
        for bad in ("g", "", "f+", "0x10 0x20"):
            with self.assertRaises(zfw.FwError):
                zfw.parse_address(bad, symbols)

    def test_elf_round_trip(self):
        sections = [zfw.Section(0xC0001000, bytearray(b"\1\2\3\4" * 8), ".text", "code"),
                    zfw.Section(0xC0002000, bytearray(b"data"), ".const", "data")]
        found, symbols = zfw.read_elf(zfw.write_elf(sections, 0xC0001000, {"start": 0xC0001000, "far": 0x11800000}))
        self.assertEqual([(n, a, s) for n, a, s, _ in found], [(".text", 0xC0001000, 32), (".const", 0xC0002000, 4)])
        self.assertEqual(symbols, {"start": 0xC0001000, "far": 0x11800000})


class Stock:
    """Shared set-up for the tests that read a stock firmware; mixed into one TestCase for each."""

    path: Path
    listing_cache = None

    @classmethod
    def setUpClass(cls):
        if not cls.path.exists():
            raise unittest.SkipTest(f"no stock firmware at {cls.path}")
        cls.stock = zfw.Stock.load(cls.path)
        cls.base, cls.dump = cls.stock.base, cls.stock.image
        cls.tmp = tempfile.TemporaryDirectory(prefix="zfw-test-")
        cls.work = Path(cls.tmp.name)
        cls.listing_cache = None

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def listing(self) -> list[zfw.Insn]:
        """The stock main program, disassembled once for the class."""
        cls = type(self)
        if cls.listing_cache is None:
            fw = self.firmware()
            elf = self.work / "listing.elf"
            elf.write_bytes(zfw.write_elf(fw.sections, fw.entry, {}))
            cls.listing_cache = zfw.disassemble(elf)
        return cls.listing_cache

    def section(self, name: str) -> zfw.Section:
        return next(section for section in self.firmware().sections if section.name == name)

    def firmware(self) -> zfw.Firmware:
        return zfw.Firmware(self.base, self.base.region(self.dump, "main"))

    def mod(self, name: str, toml: str, **sources: str) -> zfw.Mod:
        folder = self.work / "mods" / name
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "mod.toml").write_text(toml)
        for file, text in sources.items():
            (folder / file.replace("_", ".")).write_text(text)
        return zfw.Mod.load(str(folder))

    def build(self, *mods: zfw.Mod) -> zfw.Build:
        return zfw.build(self.base, self.dump, mods, self.work / "build")


class BaseTests(Stock):
    def test_base_is_the_backup(self):
        result = self.build()
        self.assertEqual(result.image, self.dump)

    def test_boot_images_rebuild_exactly(self):
        for name in ("main", "boot"):
            region = self.base.region(self.dump, name)
            cmds, size = zfw.parse_ais(region)
            self.assertEqual(zfw.build_ais(cmds), region[:size])
            self.assertEqual(size, self.base.stock[f"{name}_size"])

    def test_bootloader_would_load_every_section(self):
        fw = self.firmware()
        loaded, entry = zfw.bootloader_view(self.base.region(self.dump, "main"))
        self.assertEqual(loaded, [(s.address, bytes(s.data)) for s in fw.sections])
        self.assertEqual(entry, self.base.symbols["_c_int00"])

    def test_every_section_is_described(self):
        fw = self.firmware()
        self.assertEqual({s.address for s in fw.sections}, set(self.base.section_info))

    def test_a_wrong_backup_is_refused(self):
        with self.assertRaises(zfw.FwError):
            zfw.check_dump(self.base, self.dump[:-1])
        start = self.base.regions["main"][0]
        damaged = bytearray(self.dump)
        damaged[start + 0x100] ^= 1
        with self.assertRaises(zfw.FwError):
            zfw.check_dump(self.base, bytes(damaged))
        unmarked = bytearray(self.dump)
        unmarked[-16:] = b"\xff" * 16
        with self.assertRaises(zfw.FwError):
            zfw.check_dump(self.base, bytes(unmarked))

    def test_init_table(self):
        fw = self.firmware()
        records = zfw.cinit_records(fw)
        self.assertEqual(len(records), 38)
        self.assertTrue(any(run_at == 0xC0000000 and data is None for run_at, _size, data in records))
        # no variable area reaches into the mod area or into a loaded section
        area, size = self.base.mod_area
        for run_at, length, _data in records:
            self.assertFalse(run_at < area + size and area < run_at + length)
            for section in fw.sections:
                self.assertFalse(run_at < section.end and section.address < run_at + length, hex(run_at))

    def test_task_symbols_match_the_task_objects(self):
        fw = self.firmware()
        variables = {run_at: data for run_at, _size, data in zfw.cinit_records(fw) if data is not None}
        table = self.base.symbols["task_objects"]
        data = variables[table]
        const = self.section(".const")
        tasks = [name for name in self.base.symbols if name.startswith("task_") and name != "task_objects"]
        self.assertIn(len(tasks), (14, 15))
        for number in range(len(tasks)):
            words = struct.unpack_from("<18I", data, number * 0x48)
            at = words[17] - const.address
            name = bytes(const.data[at:const.data.index(0, at)]).decode()
            self.assertTrue(name.startswith("g_Task_"), name)
            self.assertEqual(words[10], self.base.symbols["task_" + name[len("g_Task_"):]], name)

    def test_mod_area_is_untouched_by_the_stock_image(self):
        fw = self.firmware()
        area, size = self.base.mod_area
        for section in fw.sections:
            self.assertFalse(section.address < area + size and area < section.end)
        # and no word of the data, loaded or unpacked at start, is an address inside it
        blocks = [bytes(s.data) for s in fw.sections if s.kind == "data"]
        blocks += [data for _run, _size, data in zfw.cinit_records(fw) if data is not None]
        for block in blocks:
            for (word,) in struct.iter_unpack("<I", block[:len(block) & ~3]):
                self.assertFalse(area <= word < area + size, hex(word))

    def test_patch(self):
        mod = self.mod("patch", 'description = "x"\n[[patch]]\naddress = "get_ui_event+4"\n'
                                'expect = "5aea1300"\nbytes = "5aea1301"\n')
        result = self.build(mod)
        changed = [i for i in range(len(self.dump)) if self.dump[i] != result.image[i]]
        address = self.base.symbols["get_ui_event"] + 7
        text = self.section(".text")
        main = self.base.region(self.dump, "main")
        offset = self.base.regions["main"][0] + main.index(bytes(text.data)) + address - text.address
        self.assertEqual(changed, [offset])
        lines = zfw.describe_image(self.base, self.dump, result.image)
        self.assertTrue(any(f"1 bytes changed at 0x{address:08x}" in line for line in lines), lines)

    def test_patch_refuses_unexpected_bytes(self):
        mod = self.mod("badpatch", 'description = "x"\n[[patch]]\naddress = "get_ui_event"\n'
                                   'expect = "00000000"\nbytes = "11111111"\n')
        with self.assertRaisesRegex(zfw.FwError, "expects 00000000"):
            self.build(mod)

    def test_overlapping_patches_are_refused(self):
        one = ('description = "x"\n[[patch]]\naddress = "get_ui_event+4"\nexpect = "5aea1300"\n'
               'bytes = "5aea1301"\n')
        two = 'description = "x"\n[[patch]]\naddress = "get_ui_event+6"\nexpect = "1300"\nbytes = "1301"\n'
        with self.assertRaisesRegex(zfw.FwError, "overlaps"):
            self.build(self.mod("one", one), self.mod("two", two))

    def test_patch_outside_the_image_is_refused(self):
        mod = self.mod("far", f'description = "x"\n[[patch]]\naddress = {self.base.mod_area[0]}\n'
                              'expect = "00"\nbytes = "01"\n')
        with self.assertRaisesRegex(zfw.FwError, "not inside a loaded section"):
            self.build(mod)

    def test_mod_file_is_checked(self):
        with self.assertRaisesRegex(zfw.FwError, "unknown keys"):
            self.mod("typo", 'description = "x"\nsource = ["a.c"]\n')
        with self.assertRaisesRegex(zfw.FwError, "does not exist"):
            self.mod("nofile", 'description = "x"\nsources = ["a.c"]\n')
        with self.assertRaisesRegex(zfw.FwError, "hook"):
            self.mod("badhook", 'description = "x"\n[[hook]]\nfunction = "get_ui_event"\n')
        with self.assertRaises(zfw.FwError):
            zfw.Mod.load("no-such-mod")

    def test_too_large_a_main_program_is_refused(self):
        with self.assertRaisesRegex(zfw.FwError, "room"):
            zfw.compose_flash(self.base, self.dump, bytes(self.base.regions["main"][1] + 4))


KINDS_C = """
#include "zoom.h"
void stock_get_ui_event(struct ui_event *ev, int timeout);
void stock_knob_post(int knob);
int stock_knob_take(int knob, int clear);
void my_get_ui_event(struct ui_event *ev, int timeout) { stock_get_ui_event(ev, timeout); }
void my_knob_post(int knob) { stock_knob_post(3 - knob); }
int my_knob_take(int knob, int clear) { return -stock_knob_take(knob, clear); }
"""

KINDS_TOML = """
description = "one hook of each kind"
sources = ["k.c"]
[[hook]]
function = "get_ui_event"
replacement = "my_get_ui_event"
original = "stock_get_ui_event"
[[hook]]
function = "knob_post"
replacement = "my_knob_post"
original = "stock_knob_post"
[[hook]]
function = "knob_take"
replacement = "my_knob_take"
original = "stock_knob_take"
"""


class ModTests(Stock):
    def assert_only_these_changed(self, result: zfw.Build, expected: set[int]):
        stock = {s.address: bytes(s.data) for s in self.firmware().sections}
        changed = set()
        for section in result.firmware.sections:
            if section.address in stock:
                before = stock[section.address]
                self.assertEqual(len(before), len(section.data))
                changed |= {section.address + i for i in range(len(before)) if before[i] != section.data[i]}
        self.assertTrue(changed <= expected, sorted(map(hex, changed - expected)))
        self.assertTrue(changed)

    def test_noop_only_adds_a_section(self):
        result = self.build(zfw.Mod.load("noop"))
        stock = self.firmware()
        self.assertEqual([bytes(s.data) for s in result.firmware.sections[:len(stock.sections)]],
                         [bytes(s.data) for s in stock.sections])
        added = result.firmware.sections[len(stock.sections):]
        self.assertEqual([s.address for s in added], [self.base.mod_area[0]])
        self.assertIn(b"zoom-four-tools mod area", bytes(added[0].data))
        loaded, entry = zfw.bootloader_view(self.base.region(result.image, "main"))
        self.assertEqual(len(loaded), len(stock.sections) + 1)
        self.assertEqual(entry, stock.entry)

    def test_knob_remap(self):
        result = self.build(zfw.Mod.load("knob-remap"))
        entry = self.base.symbols["get_ui_event"]
        self.assert_only_these_changed(result, set(range(entry, entry + 4)))
        target, register = zfw.decode_callp(entry, result.firmware.u32(entry))
        self.assertEqual((target, register), (result.mod_symbols["remapped_get_ui_event"], "a3"))
        area = self.base.mod_area[0]
        self.assertEqual(result.mod_symbols["stock_get_ui_event"], area)
        # the trampoline: A3 = the instruction after the entry, then on to what the entry used to call
        words = struct.unpack("<6I", result.firmware.read(area, 24))
        self.assertEqual(words[:2], zfw.mvk(3, False, entry + 4))
        self.assertEqual(words[2:4], zfw.mvk(31, True, self.base.symbols["__c6xabi_push_rts"]))
        self.assertEqual(words[4:], (zfw.B_B31, zfw.NOP5))
        # the configured tables made it into the image
        blob = bytes(result.firmware.sections[-1].data)
        self.assertIn(bytes([4, 3, 2, 1]), blob)

    def test_pitch_knob(self):
        """Three function hooks and one on a far-call stub: only the entries and the stub's constant change."""
        result = self.build(zfw.Mod.load("pitch-knob"))
        symbols = self.base.symbols
        functions = {"get_ui_event": "knobs_get_ui_event", "output_knob": "knobs_output_knob",
                     "output_draw": "knobs_output_draw"}
        stub = symbols["audio_context_stub"]
        expected = set(range(stub, stub + 8))
        for name in functions:
            expected |= set(range(symbols[name], symbols[name] + 4))
        self.assert_only_these_changed(result, expected)
        self.assertEqual({hook.name: hook.kind for hook in result.hooks},
                         dict.fromkeys(functions, "a") | {"audio_context_stub": "s"})
        for name, replacement in functions.items():
            target, register = zfw.decode_callp(symbols[name], result.firmware.u32(symbols[name]))
            self.assertEqual((target, register), (result.mod_symbols[replacement], "a3"), name)
        words = struct.unpack("<4I", result.firmware.read(stub, 16))
        self.assertEqual(words[:2], zfw.mvk(31, True, result.mod_symbols["pitch_audio_context"]))
        self.assertEqual(words[2:], (zfw.B_B31, zfw.NOP5))
        self.assertEqual(result.mod_symbols["stock_audio_context"], symbols["audio_context"])
        # a trampoline for each hooked function, then the code
        area = self.base.mod_area[0]
        trampolines = {result.mod_symbols["stock_get_ui_event"], result.mod_symbols["stock_output_knob"]}
        self.assertTrue(trampolines < {area + n * zfw.TRAMPOLINE_SIZE for n in range(3)}, trampolines)
        self.assertEqual(min(address for name, address in result.mod_symbols.items()
                             if name.startswith(("knobs_", "pitch_", "shift_", "ring_", "menu_", "screen_", "sub_",
                                                 "drive_", "fold_", "chorus_", "crush_", "filter_"))),
                         area + 3 * zfw.TRAMPOLINE_SIZE)
        # the knobs start as Pit, Fbk, RM, Vol: the mod's initial values are loaded with it
        at = result.mod_symbols["knob_function"]
        self.assertEqual(result.firmware.read(at, 4), bytes([3, 4, 5, 6]))

    def test_output_screen(self):
        """What pitch-knob relies on: the parameters are Lo, MID, Hi, MVOL, and the stubs lead to their getters."""
        fw = self.firmware()
        data = {run: data for run, size, data in zfw.cinit_records(fw) if data is not None}
        table = self.base.symbols["output_params"]
        run = next(run for run, block in data.items() if run <= table < run + len(block))
        params = [struct.unpack_from("<11I", data[run], table - run + 44 * n) for n in range(4)]
        self.assertEqual([p[0] for p in params], [0, 1, 2, 3])
        names = [bytes(fw.read(p[3], 5)).split(b"\0")[0] for p in params]
        self.assertEqual(names, [b"Lo", b"MID", b"Hi", b"MVOL"])
        self.assertEqual([p[6] for p in params], [100, 100, 100, 120])
        for number, name in enumerate(("lo", "mid", "hi")):
            stub = self.base.symbols[f"output_{name}_value_stub"]
            self.assertEqual(struct.unpack("<2I", fw.read(stub, 8)), zfw.mvk(31, True, params[number][8]), name)
        self.assertEqual(struct.unpack("<2I", fw.read(self.base.symbols["audio_context_stub"], 8)),
                         zfw.mvk(31, True, self.base.symbols["audio_context"]))

    def test_output_screen_drawing(self):
        """What pitch-knob draws the OUTPUT screen with is what the firmware draws it with, in this order."""
        symbols = self.base.symbols
        names = {symbols[name]: name for name in ("lcd_fill", "lcd_text_centered", "lcd_title", "lcd_picture",
                                                  "knob_picture")}
        start = symbols["output_draw"]
        body = [insn for insn in self.listing() if start <= insn.address < start + 0x240]
        self.assertEqual(body[0].address, start)
        calls = [names[address] for insn, kind, address in zfw.scan(body)
                 if kind == "branch" and insn.mnemonic == "callp" and address in names]
        self.assertEqual(calls, ["lcd_fill"] + ["lcd_text_centered"] * 4 + ["lcd_title"] + ["lcd_picture"] * 4
                         + ["knob_picture"] * 4)
        text = "\n".join(insn.plain for insn in body)
        for x in (29, 57, 86, 114):  # where the four names go, on line 25
            self.assertRegex(text, rf"mvk \.S2 {x},b4")
        self.assertEqual(text.count("mvk .S1 25,a6"), 4)
        # the names' pictures
        fw = self.firmware()
        self.assertEqual(fw.read(symbols["output_lo_label"], 9), bytes.fromhex("3f2020200018242418"))
        self.assertEqual(fw.read(symbols["output_mid_label"], 12), bytes.fromhex("3f020c023f003a001824243f"))
        self.assertEqual(fw.read(symbols["output_hi_label"], 7), bytes.fromhex("3f0404043f003a"))

    def test_screen_redraw(self):
        """What the knob menu relies on to draw and to hand the screen back."""
        insns, symbols = self.listing(), self.base.symbols
        dp = symbols["__TI_STATIC_BASE"]
        # ui_refresh is short: it posts to the UpdateUI task when bit 0 is set
        start = symbols["ui_refresh"]
        text = [insn.plain for insn in insns if start <= insn.address < start + 0x1c]
        self.assertTrue(any("extu .S1 a4,31,31" in line for line in text), text)
        # lcd_send is called between GateMutex_enter and GateMutex_leave on the SPI gate, by the UpdateUI code
        gate = symbols["g_GateMutex_SPI"] - dp
        enters = [address for address, what in zfw.references(insns, symbols["GateMutex_enter"]) if what == "call"]
        sends = [address for address, what in zfw.references(insns, symbols["lcd_send"]) if what == "call"]
        leaves = [address for address, what in zfw.references(insns, symbols["GateMutex_leave"]) if what == "call"]
        framed = [send for send in sends if any(0 < send - enter <= 0x20 for enter in enters)
                  and any(0 < leave - send <= 0x20 for leave in leaves)]
        self.assertTrue(framed, list(map(hex, sends)))
        loads = [insn.plain for insn in insns if any(0 < send - insn.address <= 0x24 for send in framed)]
        self.assertTrue(any(f"*+b14({gate})" in line for line in loads), loads)
        # the drawing semaphore is taken by output_knob's caller around the redraw
        semaphore = symbols["g_Semaphore_LCDUpdate"] - dp
        self.assertGreater(sum(f"*+b14({semaphore})" in insn.plain for insn in insns), 50)
        # the main loop is the code right before the main task's entry, and calls get_ui_event
        calls = [a for a, what in zfw.references(insns, symbols["get_ui_event"]) if what == "call"]
        self.assertEqual(sum(symbols["main_loop"] <= call < symbols["task_MainApp"] for call in calls), 1)
        self.assertLess(symbols["task_MainApp"] - symbols["main_loop"], 0x80)

    def test_each_kind_of_entry(self):
        result = self.build(self.mod("kinds", KINDS_TOML, k_c=KINDS_C))
        kinds = {hook.name: hook for hook in result.hooks}
        self.assertEqual({name: hook.kind for name, hook in kinds.items()},
                         {"get_ui_event": "a", "knob_post": "b", "knob_take": "c"})
        take = kinds["knob_take"]
        header_at = (take.address & ~0x1F) + 28
        expected = set(range(header_at, header_at + 4))
        for hook in result.hooks:
            expected |= set(range(hook.address, hook.address + 4))
        self.assert_only_these_changed(result, expected)
        # kind b: the displaced instruction opens the trampoline, the jump goes behind it
        post = kinds["knob_post"]
        words = struct.unpack("<5I", result.firmware.read(post.trampoline, 20))
        self.assertEqual(words[0], struct.unpack("<I", post.stock)[0])
        self.assertEqual(words[1:3], zfw.mvk(31, True, post.address + 4))
        # kind c: the word no longer counts as a compact pair, and the pair moved with its header bits
        index = (take.address & 0x1F) // 4
        stock_header = self.firmware().u32(header_at)
        new_header = result.firmware.u32(header_at)
        self.assertEqual(stock_header >> (21 + index) & 1, 1)
        self.assertEqual(new_header >> (21 + index) & 1, 0)
        self.assertEqual(new_header | 1 << (21 + index) | 3 << (2 * index), stock_header | 3 << (2 * index))
        packet = struct.unpack("<8I", result.firmware.read(take.trampoline, 32))
        self.assertEqual(packet[0], struct.unpack("<I", take.stock)[0])
        self.assertEqual(packet[7] >> 28, 0xE)
        self.assertEqual(packet[7] >> 21 & 0x7F, 1)
        self.assertEqual(packet[7] >> 14 & 0x7F, stock_header >> 14 & 0x7F)
        self.assertEqual(take.resume, take.address + 4)

    def hook_mod(self, name: str, function: str, source: str = "void f(void) {}\n") -> zfw.Mod:
        toml = (f'description = "x"\nsources = ["k.c"]\n[[hook]]\nfunction = {function}\n'
                'replacement = "f"\n')
        return self.mod(name, toml, k_c=source)

    def test_hooks_that_cannot_work_are_refused(self):
        text = self.section(".text")
        # a function that is only "bnop b3,5": the first one at the start of a fetch packet
        only_returns = next(insn.address for insn in self.listing()
                            if insn.plain == "bnop .S2 b3,5" and insn.address % 32 == 0 and insn.address > text.address)
        cases = {
            "far": ('"post_event"', "cannot be reached"),        # in internal RAM, 2.8 GB from the mod area
            "data": ('"task_objects"', "not inside a loaded|not in a code section"),
            "const": (str(self.section(".const").address), "not in a code section"),
            "odd": ('"get_ui_event+2"', "not word aligned"),
            "branch": (str(only_returns), "cannot be moved"),
            "nosym": ('"no_such_function"', "unknown symbol"),
        }
        for name, (function, message) in cases.items():
            with self.subTest(name), self.assertRaisesRegex(zfw.FwError, message):
                self.build(self.hook_mod(name, function))

    def test_missing_replacement(self):
        toml = 'description = "x"\n[[hook]]\nfunction = "get_ui_event"\nreplacement = "nowhere"\n'
        with self.assertRaisesRegex(zfw.FwError, "no function nowhere"):
            self.build(self.mod("norepl", toml))

    def test_two_mods_cannot_hook_one_function(self):
        with self.assertRaisesRegex(zfw.FwError, "both hook"):
            self.build(self.hook_mod("first", '"get_ui_event"'),
                       self.hook_mod("second", '"get_ui_event"', "void g(void) {}\n"))

    def test_compile_errors_are_reported(self):
        with self.assertRaisesRegex(zfw.FwError, "compiling"):
            self.build(self.hook_mod("broken", '"get_ui_event"', "this is not C\n"))
        with self.assertRaisesRegex(zfw.FwError, "linking"):
            self.build(self.hook_mod("undefined", '"get_ui_event"',
                                     "void missing(void);\nvoid f(void) { missing(); }\n"))

    def test_data_page_pointer_is_never_used(self):
        # Mod variables must be reached by address: B14 belongs to the firmware.
        source = "int counter;\nint table[4] = {1, 2, 3, 4};\nvoid f(void) { counter += table[counter & 3]; }\n"
        self.build(self.hook_mod("dp", '"get_ui_event"', source))
        elf = self.work / "build" / "mod.elf"
        text = zfw.run([zfw.need_tool("objdump"), "-d", str(elf)], "disassembling")
        self.assertNotIn("b14", text)

    def test_variables_are_loaded_as_zero(self):
        source = "static int big[64];\nint f(int i) { return big[i & 63]++; }\n"
        result = self.build(self.hook_mod("bss", '"get_ui_event"', source))
        blob = result.firmware.sections[-1].data
        self.assertGreaterEqual(len(blob), zfw.TRAMPOLINE_SIZE + 256)
        self.assertEqual(bytes(blob[-256:]), bytes(256))

    def test_mod_area_overflow(self):
        source = "char huge[70000] = {1};\nvoid f(void) {}\n"
        with self.assertRaisesRegex(zfw.FwError, "linking"):
            self.build(self.hook_mod("huge", '"get_ui_event"', source))

    def test_references(self):
        insns = self.listing()
        symbols = self.base.symbols
        calls = [a for a, what in zfw.references(insns, symbols["get_ui_event"]) if what == "call"]
        self.assertEqual(len(calls), 9)
        # the main loop sits right before the main task's entry
        self.assertTrue(any(0 < symbols["task_MainApp"] - call < 0x80 for call in calls), list(map(hex, calls)))
        takes = [what for _address, what in zfw.references(insns, symbols["knob_take"])]
        self.assertTrue(any(what.startswith("call via the stub at 0x118") for what in takes), takes)
        uses = zfw.references(insns, symbols["knob_delta"])
        self.assertTrue(any(what == "constant in a4" and symbols["knob_clear_all"] <= address < symbols["knob_take"]
                            for address, what in uses), uses)

    def test_no_code_refers_to_the_mod_area(self):
        fw = self.firmware()
        low = fw.sections[-1].end  # everything between the end of the stock image and the effect slots
        high = self.base.mod_area[0] + self.base.mod_area[1]
        inside = [(hex(insn.address), kind, hex(address)) for insn, kind, address in zfw.scan(self.listing())
                  if low < address < high]
        self.assertEqual(inside, [])

    def test_a_mod_can_be_limited_to_bases(self):
        other = next(file.stem for file in sorted(zfw.BASE_DIR.glob("*.toml")) if file.stem != self.base.id)
        self.build(self.mod("mine", f'description = "x"\nbases = ["{self.base.id}"]\n'))
        with self.assertRaisesRegex(zfw.FwError, "is written for"):
            self.build(self.mod("theirs", f'description = "x"\nbases = ["{other}"]\n'))
        with self.assertRaisesRegex(zfw.FwError, "does not have"):
            self.mod("nobase", 'description = "x"\nbases = ["g9-9.99"]\n')


class A1BaseTest(BaseTests, unittest.TestCase):
    path = A1


class G1BaseTest(BaseTests, unittest.TestCase):
    path = G1


@need_tools
class A1ModTest(ModTests, unittest.TestCase):
    path = A1


@need_tools
class G1ModTest(ModTests, unittest.TestCase):
    path = G1


class OtherProgramTest(Stock, unittest.TestCase):
    """Another model's main program for a pedal (zfw.py --program): the 2.00 program for the A1."""

    path = A1

    @classmethod
    def setUpClass(cls):
        if not G1.exists():
            raise unittest.SkipTest(f"no stock firmware at {G1}")
        super().setUpClass()
        cls.a1, cls.g1 = cls.stock, zfw.Stock.load(G1)
        cls.stock = zfw.Stock.load(A1, program=G1)
        cls.base, cls.dump = cls.stock.base, cls.stock.image

    def test_only_the_program_is_the_other_models(self):
        self.assertEqual((self.stock.model, self.stock.version, self.stock.label), ("A1 FOUR", "2.00", "a1four-2.00"))
        self.assertEqual(self.base.id, self.g1.base.id)
        for region, source in (("boot", self.a1), ("preset", self.a1), ("main", self.g1), ("main_info", self.g1)):
            with self.subTest(region):
                self.assertEqual(self.base.region(self.dump, region), self.base.region(source.image, region))
        self.assertEqual(self.build().image, self.dump)

    def test_both_images_must_be_stock(self):
        changed = bytearray(self.g1.image)
        changed[self.base.regions["main"][0] + 0x100] ^= 1
        for name, image in (("pedal", self.a1.image), ("program", bytes(changed))):
            (self.work / name).write_bytes(image)
        with self.assertRaisesRegex(zfw.FwError, "no base describes"):
            zfw.Stock.load(self.work / "pedal", program=self.work / "program")
        with self.assertRaisesRegex(zfw.FwError, "no base describes"):
            zfw.Stock.load(self.work / "program", program=self.work / "pedal")

    @need_tools
    def test_a1_model(self):
        mod = zfw.Mod.load("a1-model")
        result = self.build(mod)
        entry = self.base.symbols["check_preset"]
        before, after = self.firmware(), result.firmware
        for old, new in zip(before.sections, after.sections):
            changed = {old.address + i for i in range(len(old.data)) if old.data[i] != new.data[i]}
            self.assertTrue(changed <= set(range(entry, entry + 4)), old.name)
        self.assertEqual(zfw.decode_callp(entry, after.u32(entry)), (result.mod_symbols["a1_check_preset"], "a3"))
        blob = bytes(after.sections[-1].data)
        self.assertIn(b"A1 FOUR\0", blob)
        self.assertIn(b"A1X FOUR\0", blob)
        for region in ("boot", "preset", "main_info"):
            self.assertEqual(self.base.region(result.image, region), self.base.region(self.dump, region))
        with self.assertRaisesRegex(zfw.FwError, "is written for"):  # the A1's own program knows its name
            zfw.build(self.a1.base, self.a1.image, [mod], self.work / "a1")


@unittest.skipUnless(shutil.which("cc"), "no C compiler for this computer")
class PitchKnobSoundTest(unittest.TestCase):
    """The pitch-knob mod's signal processing, compiled for this computer and fed the firmware's blocks."""

    RATE, FRAMES, ECHO = 44100, 16, 8192
    SPECTRUM = 16384

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="zfw-test-")
        mod = zfw.MODS_DIR / "pitch-knob"
        library = Path(cls.tmp.name) / "sound.so"
        subprocess.run(["cc", "-O2", "-shared", "-fPIC", "-o", str(library), str(mod / "shift.c"), str(mod / "ring.c"),
                        str(mod / "synth.c")], check=True)
        cls.lib = ctypes.CDLL(str(library))
        cls.shift_size = 4096 * 4 + cls.ECHO * 4 + 12

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def blocks(self, signal: list[float], work) -> list[float]:
        out = []
        for start in range(0, len(signal) - self.FRAMES + 1, self.FRAMES):
            block = (ctypes.c_float * self.FRAMES)(*signal[start:start + self.FRAMES])
            work(block)
            out += list(block)
        return out

    def run_shifter(self, signal: list[float], semitones: int, feedback: int = 0) -> list[float]:
        state = ctypes.create_string_buffer(self.shift_size)
        return self.blocks(signal, lambda block: self.lib.shift_block(state, block, self.FRAMES, semitones, feedback))

    def run_ring(self, signal: list[float], setting: int) -> list[float]:
        state = ctypes.create_string_buffer(4)
        return self.blocks(signal, lambda block: self.lib.ring_block(state, block, self.FRAMES, setting))

    def sine(self, hertz: float, seconds: float = 1.0, level: float = 1.0) -> list[float]:
        return [level * math.sin(2 * math.pi * hertz * n / self.RATE) for n in range(int(seconds * self.RATE))]

    def spectrum(self, signal: list[float]) -> list[float]:
        """Levels of the end of the signal, every RATE / SPECTRUM = 2.7 Hz; a full-scale sine reads 1."""
        size = self.SPECTRUM
        tail = signal[-size:]
        data = [complex(v * (0.5 - 0.5 * math.cos(2 * math.pi * n / size))) for n, v in enumerate(tail)]
        bits = size.bit_length() - 1
        data = [data[int(format(n, f"0{bits}b")[::-1], 2)] for n in range(size)]
        span = 2
        while span <= size:
            turn = cmath.exp(-2j * math.pi / span)
            for start in range(0, size, span):
                factor = 1
                for n in range(start, start + span // 2):
                    low, high = data[n], data[n + span // 2] * factor
                    data[n], data[n + span // 2] = low + high, low - high
                    factor *= turn
            span *= 2
        return [abs(value) * 4 / size for value in data[:size // 2]]

    def pitch(self, signal: list[float]) -> float:
        """The strongest frequency in the end of the signal, in hertz."""
        levels = self.spectrum(signal)
        return max(range(1, len(levels)), key=levels.__getitem__) * self.RATE / self.SPECTRUM

    def tone(self, signal: list[float], hertz: float) -> float:
        """How much of exactly this frequency the end of the signal holds; a full-scale sine reads 1."""
        size = self.SPECTRUM
        turn = cmath.exp(-2j * math.pi * hertz / self.RATE)
        total, factor = 0j, 1 + 0j
        for n, value in enumerate(signal[-size:]):
            total += value * (0.5 - 0.5 * math.cos(2 * math.pi * n / size)) * factor
            factor *= turn
        return abs(total) * 4 / size

    def level(self, signal: list[float]) -> float:
        return math.sqrt(sum(v * v for v in signal) / len(signal))

    def test_zero_changes_nothing(self):
        signal = self.sine(440.0, 0.2)
        same = [ctypes.c_float(v).value for v in signal[:len(signal) // 16 * 16]]
        self.assertEqual(self.run_shifter(signal, 0), same)
        self.assertEqual(self.run_ring(signal, 0), same)

    def test_each_interval(self):
        signal = self.sine(330.0)
        self.assertAlmostEqual(self.pitch(signal), 330.0, delta=3)
        for semitones in (-24, -12, -7, -1, 1, 5, 12, 24):
            with self.subTest(semitones):
                out = self.run_shifter(signal, semitones)
                ratio = 2 ** (semitones / 12)
                # A sine comes out as lines one splice rate apart around the new pitch (the splices do not
                # meet in phase): the strongest one is at most that far from it.
                splices = abs(1 - ratio) * self.RATE / 2048
                self.assertAlmostEqual(self.pitch(out), 330.0 * ratio, delta=splices + 3)
                self.assertLess(max(abs(v) for v in out), 1.05)
                self.assertGreater(self.level(out[len(out) // 2:]), 0.45)  # a sine's is 0.707: splices cost some

    def test_a_tone_that_fits_the_window_comes_out_pure(self):
        """16 periods in a window, 8 between the two taps: all splices meet in phase, the pitch is exact."""
        hertz = 16 * self.RATE / 2048
        for semitones in (-24, -12, 7, 12, 24):
            with self.subTest(semitones):
                out = self.run_shifter(self.sine(hertz), semitones)
                self.assertAlmostEqual(self.pitch(out), hertz * 2 ** (semitones / 12), delta=3)
                self.assertAlmostEqual(self.level(out[len(out) // 2:]), 0.707, delta=0.02)

    def test_out_of_range_is_limited(self):
        signal = self.sine(330.0, 0.5)
        self.assertEqual(self.run_shifter(signal, 40), self.run_shifter(signal, 24))
        self.assertEqual(self.run_shifter(signal, -40), self.run_shifter(signal, -24))
        self.assertEqual(self.run_shifter(signal, 3, 90), self.run_shifter(signal, 3, 50))
        self.assertEqual(self.run_ring(signal, 90), self.run_ring(signal, 50))
        self.assertEqual(self.run_ring(signal, -90), self.run_ring(signal, -50))

    def test_feedback_repeats(self):
        """A short quiet burst comes back every 8192 samples, each time times feedback / 51."""
        burst = self.sine(1000.0, 0.02, 0.01)
        signal = burst + [0.0] * (4 * self.ECHO)
        size = len(burst) // 16 * 16
        for feedback in (25, -25):
            with self.subTest(feedback):
                out = self.run_shifter(signal, 0, feedback)
                self.assertEqual(out[:size], [ctypes.c_float(v).value for v in burst[:size]])
                for repeat in (1, 2, 3):
                    start = repeat * self.ECHO
                    for n in (5, 100, 333):
                        self.assertAlmostEqual(out[start + n], burst[n] * (feedback / 51) ** repeat, delta=1e-6)
                self.assertEqual(max(abs(v) for v in out[len(burst):self.ECHO]), 0.0)

    def test_each_repeat_is_shifted_once_more(self):
        hertz = 16 * self.RATE / 2048
        signal = self.sine(hertz, 0.15, 0.1) + [0.0] * (3 * self.ECHO)
        out = self.run_shifter(signal, 12, 40)
        for repeat in (0, 1, 2):
            start = repeat * self.ECHO
            part = out[start + 2048:start + 2048 + 4096]  # past the first splice, inside the note
            crossings = sum(1 for a, b in zip(part, part[1:]) if a < 0 <= b)
            now = hertz * 2 ** (repeat + 1)
            self.assertAlmostEqual(crossings * self.RATE / len(part), now, delta=now * 0.05)

    def test_feedback_stays_within_limits(self):
        """Full feedback, a full-scale input that never stops: what comes back is under 2/3 of full scale."""
        for semitones, feedback in ((0, 50), (0, -50), (12, 50), (-5, 50)):
            with self.subTest(semitones=semitones, feedback=feedback):
                out = self.run_shifter(self.sine(self.RATE / 256, 3.0), semitones, feedback)
                self.assertLess(max(abs(v) for v in out), 1.0 + 2 / 3 * 50 / 51 + 0.06)
                self.assertFalse(any(math.isnan(v) for v in out))

    def test_ring_modulator(self):
        """1 kHz times the carrier: the sum and the difference, and no 1 kHz."""
        signal = self.sine(1000.0)
        for setting in (30, 40, 48):  # not 50: that is 2 kHz, whose difference is 1 kHz again
            with self.subTest(setting):
                carrier = 2000 ** ((setting - 1) / 49)
                out = self.run_ring(signal, setting)
                self.assertAlmostEqual(self.tone(out, 1000 + carrier), 0.5, delta=0.01)
                self.assertAlmostEqual(self.tone(out, abs(1000 - carrier)), 0.5, delta=0.01)
                self.assertLess(self.tone(out, 1000.0), 0.005)
                # the carrier is a sine to within a thousandth or two: next to nothing at three times it
                self.assertLess(self.tone(out, 1000 + 3 * carrier), 0.005)

    def test_ring_modulator_square(self):
        out = self.run_ring([0.25] * self.RATE, -30)
        self.assertEqual(set(out), {0.25, -0.25})
        flips = sum(1 for a, b in zip(out, out[1:]) if a != b)
        self.assertAlmostEqual(flips / 2, 2000 ** (29 / 49), delta=1)

    def test_ring_modulator_slow_is_a_tremolo(self):
        out = self.run_ring([0.5] * (2 * self.RATE), 1)  # 1 Hz
        self.assertAlmostEqual(max(out), 0.5, delta=0.001)
        self.assertAlmostEqual(min(out), -0.5, delta=0.001)
        self.assertEqual(sum(1 for a, b in zip(out, out[1:]) if a < 0 <= b), 2)

    # ---- the synthesizer's parts (synth.c); LOUD is the level they take for a loud note

    LOUD = 0.25

    def run_synth(self, signal: list[float], name: str, *settings: int) -> list[float]:
        state = ctypes.create_string_buffer(64)
        work = getattr(self.lib, name + "_block")
        if name in ("drive", "fold"):
            return self.blocks(signal, lambda block: work(block, self.FRAMES, *settings))
        if name == "sub":
            return self.blocks(signal, lambda block: work(state, (ctypes.c_float * self.FRAMES)(*block), block,
                                                          self.FRAMES, *settings))
        if name == "chorus":
            shifter = ctypes.create_string_buffer(self.shift_size)

            def both(block):
                self.lib.shift_block(shifter, block, self.FRAMES, 0, 0)
                work(state, shifter, block, self.FRAMES, *settings)
            return self.blocks(signal, both)
        return self.blocks(signal, lambda block: work(state, block, self.FRAMES, *settings))

    def decibels(self, out: list[float], hertz: float, level: float) -> float:
        return 20 * math.log10(max(self.tone(out, hertz), 1e-9) / level)

    def test_synth_off_changes_nothing(self):
        signal = self.sine(440.0, 0.2, 0.9)
        same = [ctypes.c_float(v).value for v in signal[:len(signal) // 16 * 16]]
        for name, settings in (("sub", (0,)), ("drive", (0,)), ("fold", (0,)), ("chorus", (0,)), ("crush", (0, 0)),
                               ("filter", (100, 0, 0, 0)), ("filter", (100, 100, 0, 0))):
            with self.subTest(name):
                self.assertEqual(self.run_synth(signal, name, *settings), same)

    def test_sub_oscillator(self):
        """A note with strong overtones gets a square wave an octave below it, and silence gets nothing."""
        for hertz in (82.4, 196.0, 440.0):
            with self.subTest(hertz):
                note = [0.1 * (math.sin(turn := 2 * math.pi * hertz * n / self.RATE) + 1.5 * math.sin(2 * turn + 1)
                               + 0.5 * math.sin(3 * turn + 2)) for n in range(self.RATE)]
                out = self.run_synth(note, "sub", 100)
                peak = max(abs(v) for v in note)
                # a square of half the note's peak, its edges rounded: 4 / pi of that at the octave below
                self.assertAlmostEqual(self.tone(out, hertz / 2), 0.5 * peak * 4 / math.pi, delta=0.25 * peak)
                self.assertAlmostEqual(self.tone(out, hertz), 0.1, delta=0.01)       # the note is still there
                self.assertLess(self.tone(out, hertz / 4), 0.005)                    # one octave, not two
                self.assertAlmostEqual(self.tone(self.run_synth(note, "sub", 50), hertz / 2),
                                       self.tone(out, hertz / 2) / 2, delta=0.01)
        self.assertEqual(set(self.run_synth([0.0] * 4096, "sub", 100)), {0.0})
        hiss = [0.001 * math.sin(n) for n in range(self.RATE)]
        self.assertLess(self.level([a - b for a, b in zip(self.run_synth(hiss, "sub", 100), hiss)]), 1e-5)

    def test_drive(self):
        quiet = self.run_synth(self.sine(220.0, 0.5, 0.001), "drive", 100)
        self.assertAlmostEqual(self.tone(quiet, 220.0), 0.001 * 40 * 0.5, delta=0.0005)  # 40 times, at half the level
        for amount in (1, 30, 100):
            with self.subTest(amount):
                out = self.run_synth(self.sine(220.0, 0.5), "drive", amount)
                limit = self.LOUD * 2 / 3 * (1 - 0.005 * amount)
                self.assertAlmostEqual(max(abs(v) for v in out), limit, delta=1e-6)
                self.assertGreater(self.tone(out, 660.0), 0.2 * limit)   # squashed: odd overtones,
                self.assertLess(self.tone(out, 440.0), 0.001)            # and no even ones

    def test_wave_folder(self):
        # under the level where it folds, it only amplifies (and rounds)
        small = self.run_synth(self.sine(220.0, 0.5, 0.01), "fold", 20)
        self.assertAlmostEqual(self.tone(small, 220.0), 0.01 * 4, delta=0.001)
        crossings = []
        for amount in (0, 10, 40, 100):
            out = self.run_synth(self.sine(220.0, 0.5, 0.25), "fold", amount)
            if amount:
                self.assertAlmostEqual(max(abs(v) for v in out), self.LOUD * 2 / 3, delta=0.002)
            crossings.append(sum(1 for a, b in zip(out, out[1:]) if a < 0 <= b))
        self.assertEqual(crossings, sorted(crossings))        # the more, the more often it turns back
        self.assertAlmostEqual(crossings[0], 110, delta=1)
        self.assertGreater(crossings[-1], 5 * crossings[0])
        self.assertFalse(any(math.isnan(v) for v in self.run_synth(self.sine(50.0, 0.2), "fold", 100)))

    def test_chorus(self):
        """A click comes out again twice, 6 to 12 and 12 to 18 ms later, each 0.6 of it at full amount."""
        for amount in (100, 50):
            click = [0.0] * 4096
            click[100] = 0.5
            out = self.run_synth(click, "chorus", amount)
            self.assertEqual(out[100], 0.5)
            near = out[100 + int(0.006 * self.RATE):100 + int(0.012 * self.RATE) + 2]
            far = out[100 + int(0.012 * self.RATE) + 2:100 + int(0.018 * self.RATE) + 2]
            # (not exactly: the delays move while the click passes)
            self.assertAlmostEqual(sum(near), 0.5 * 0.006 * amount, delta=0.01)
            self.assertAlmostEqual(sum(far), 0.5 * 0.006 * amount, delta=0.01)
            self.assertEqual([v for v in out[101:100 + int(0.006 * self.RATE)] if v], [])
        # the copies move: a steady tone gets louder and quieter
        out = self.run_synth(self.sine(440.0, 2.0, 0.2), "chorus", 100)[self.RATE // 2:]
        levels = [self.level(out[at:at + 441]) for at in range(0, len(out) - 441, 441)]
        self.assertGreater(max(levels), 2 * min(levels))

    def test_bit_crusher(self):
        signal = self.sine(220.0, 0.2, 0.2)
        counts = []
        for bits in (1, 6, 11, 16):
            step = self.LOUD / 256 * 2 ** (bits / 2)
            out = self.run_synth(signal, "crush", bits, 0)
            self.assertTrue(all(abs(v / step - round(v / step)) < 1e-3 for v in out), bits)
            self.assertLessEqual(max(abs(a - b) for a, b in zip(out, signal)), step / 2 + 1e-6)
            counts.append(len(set(out)))
        self.assertEqual(counts, sorted(counts, reverse=True))
        self.assertEqual(counts[-1], 3)  # at the end: nothing, or a loud note's level up or down

    def test_sample_rate_reducer(self):
        signal = self.sine(220.0, 0.5, 0.2)
        for rate in (1, 8, 24, 50):
            out = self.run_synth(signal, "crush", 0, rate)
            fresh = sum(1 for a, b in zip(out, out[1:]) if a != b)
            self.assertAlmostEqual(fresh / 0.5, self.RATE * 2 ** (-rate / 8), delta=0.02 * self.RATE * 2 ** (-rate / 8) + 4)
            self.assertTrue(set(out) <= {ctypes.c_float(v).value for v in signal} | {0.0})  # kept, not changed

    def test_filter(self):
        """A low-pass of 12 dB an octave from 30 Hz to 10 kHz; the resonance is a peak at the cutoff."""
        for cutoff in (0, 40, 80):
            with self.subTest(cutoff=cutoff):
                hertz = 30 * 2 ** (cutoff * 0.085)
                for times, expect in ((0.25, 0.0), (1, -3.0), (4, -24.0)):
                    out = self.run_synth(self.sine(hertz * times, 1.0, 0.1), "filter", cutoff, 0, 0, 0)
                    self.assertAlmostEqual(self.decibels(out, hertz * times, 0.1), expect, delta=0.8)
        hertz = 30 * 2 ** (50 * 0.085)
        peaks = [self.decibels(self.run_synth(self.sine(hertz, 1.0, 0.01), "filter", 50, resonance, 0, 0), hertz, 0.01)
                 for resonance in (0, 50, 75, 100)]
        self.assertEqual(peaks, sorted(peaks))
        self.assertAlmostEqual(peaks[-1], 20.0, delta=1.0)
        below = self.run_synth(self.sine(hertz / 8, 1.0, 0.01), "filter", 50, 100, 0, 0)
        self.assertAlmostEqual(self.decibels(below, hertz / 8, 0.01), -8.0, delta=0.5)  # less of the rest

    def test_filter_envelope(self):
        """The louder the input, the further the cutoff moves: up, or with a negative setting down."""
        hertz = 30 * 2 ** (80 * 0.085)  # where the cutoff is at 80

        def passed(cutoff: int, envelope: int, level: float) -> float:
            return self.decibels(self.run_synth(self.sine(hertz, 1.0, level), "filter", cutoff, 0, envelope, 0), hertz, level)
        self.assertLess(passed(40, 50, 0.002), -40)       # quiet: the filter stays shut
        self.assertGreater(passed(40, 50, 0.25), -1.5)    # loud: wide open
        self.assertLess(passed(40, 10, 0.25), -15)        # a fifth of the way: 20 steps of the cutoff
        self.assertGreater(passed(40, 10, 0.25), passed(40, 0, 0.25) + 10)
        self.assertGreater(passed(100, -50, 0.002), -1.5) # and the other way round
        self.assertLess(passed(100, -50, 0.25), -40)

    def test_filter_lfo(self):
        hertz = 30 * 2 ** (50 * 0.085)
        signal = self.sine(4 * hertz, 4.0, 0.1)

        def levels(lfo: int) -> list[float]:
            out = self.run_synth(signal, "filter", 50, 0, 0, lfo)
            return [self.level(out[at:at + 441]) for at in range(self.RATE // 2, len(out) - 441, 441)]
        steady = levels(0)
        self.assertLess(max(steady) / min(steady), 1.01)
        for lfo, cycles in ((23, 0.1 * 200 ** (22 / 49)), (36, 0.1 * 200 ** (35 / 49))):
            with self.subTest(lfo):
                moving = levels(lfo)
                self.assertGreater(max(moving) / min(moving), 20)  # two octaves each way: from -48 dB to 0
                middle = math.sqrt(max(moving) * min(moving))
                rises = sum(1 for a, b in zip(moving, moving[1:]) if a < middle <= b)
                self.assertAlmostEqual(rises / 3.5, cycles, delta=0.15 * cycles + 0.3)
        # negative: the same rate, but a random place that is kept until the next one
        held = levels(-36)
        self.assertGreater(max(held) / min(held), 5)
        jumps = sum(1 for a, b in zip(held, held[1:]) if abs(math.log(b / a)) > 0.05)
        self.assertLess(jumps, len(held) / 2)

    def test_filter_stays_within_limits(self):
        """Full-scale noise, everything moving, at any setting: nothing above full scale, nothing unsteady."""
        noise = [((n * 1103515245 + 12345) * (n + 7) >> 9) % 2001 / 1000 - 1 for n in range(self.RATE // 4)]
        for cutoff in (0, 35, 70, 99, 100):
            for resonance in (0, 100):
                for envelope, lfo in ((0, 0), (50, 50), (-50, -50)):
                    out = self.run_synth(noise, "filter", cutoff, resonance, envelope, lfo)
                    self.assertFalse(any(math.isnan(v) for v in out))
                    self.assertLessEqual(max(abs(v) for v in out), 1.0, (cutoff, resonance, envelope, lfo))


class KnobMenuTest(unittest.TestCase):
    """The picture of pitch-knob's menu, drawn by the mod's own code compiled for this computer."""

    WIDTH, HEIGHT = 128, 32
    MIDDLE = (21, 49, 78, 106)
    SHORT = ("Lo", "Mid", "Hi", "Pit", "Fbk", "RM", "Vol", "Sub", "Drv", "Fld", "Cho", "Bit", "Dec", "Cut", "Res",
             "Env", "LFO")

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="zfw-test-")
        library = Path(cls.tmp.name) / "screen.so"
        subprocess.run(["cc", "-O2", "-shared", "-fPIC", "-o", str(library),
                        str(zfw.MODS_DIR / "pitch-knob" / "screen.c")], check=True)
        cls.lib = ctypes.CDLL(str(library))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def rows(self, screen) -> list[str]:
        """The display's bytes (a byte a column of 8 dots, bit 0 on top, four rows of 128) as lines of dots."""
        return ["".join(".#"[screen[y // 8 * self.WIDTH + x] >> y % 8 & 1] for x in range(self.WIDTH))
                for y in range(self.HEIGHT)]

    def text(self, text: str, x: int = 0, y: int = 0) -> list[str]:
        screen = (ctypes.c_ubyte * 512)()
        self.lib.screen_text(screen, x, y, text.encode())
        return self.rows(screen)

    def menu(self, functions, selected: int) -> list[str]:
        screen = (ctypes.c_ubyte * 512)(*([0xAA] * 512))  # whatever was there is gone
        self.lib.menu_picture(screen, (ctypes.c_ubyte * 4)(*functions), selected)
        return self.rows(screen)

    def test_letters(self):
        rows = self.text("Ag1")
        self.assertEqual([row[:5] for row in rows[:7]], [".###.", "#...#", "#...#", "#...#", "#####", "#...#", "#...#"])
        self.assertTrue(all(set(row) == {"."} for row in rows[7:]))
        self.assertEqual(self.lib.screen_text_width(b"Ag1"), 17)
        # every letter has dots, and no two look alike
        letters = {chr(code): tuple(row[:5] for row in self.text(chr(code))[:7]) for code in range(33, 127)}
        self.assertTrue(all("#" in "".join(picture) for picture in letters.values()))
        self.assertEqual(len(set(letters.values())), len(letters))

    def test_text_anywhere(self):
        at_top = self.text("Mid", 3, 0)
        for y in (1, 5, 8, 13, 25):
            self.assertEqual(self.text("Mid", 3, y), ["." * self.WIDTH] * y + at_top[:self.HEIGHT - y], y)
        # what does not fit is cut off, not wrapped
        self.assertEqual(self.text("Mid", 3, 28)[28:], at_top[:4])
        self.assertEqual([row[-3:] for row in self.text("M", 125, 0)], [row[:3] for row in self.text("M")])
        self.assertEqual(self.text("M", 130, 40), ["." * self.WIDTH] * self.HEIGHT)

    def test_menu(self):
        for selected in (-1, 0, 1, 2, 3):
            for functions in ([3, 4, 5, 6], [0, 1, 2, 6], [6, 6, 6, 6], [1, 1, 5, 0], [7, 8, 9, 10], [11, 12, 13, 14],
                              [15, 16, 12, 7]):
                rows = self.menu(functions, selected)
                # the title bar, and room around everything else
                self.assertTrue(all(row[0] == row[-1] == "#" for row in rows[:9]))
                self.assertEqual(rows[9], "." * self.WIDTH)
                self.assertTrue(all(row[0] == row[-1] == "." for row in rows[9:]), (functions, selected))
                self.assertEqual(rows[30:], ["." * self.WIDTH] * 2)
                for knob, function in enumerate(functions):
                    name = self.SHORT[function]
                    x = self.MIDDLE[knob] - (6 * len(name) - 1) // 2
                    want = [row[x:x + 6 * len(name)] for row in self.text(name, x, 12)[12:19]]
                    got = [row[x:x + 6 * len(name)] for row in rows[12:19]]
                    if knob == selected:  # shown inverted, in a box
                        got = ["".join(".#"[dot == "."] for dot in row) for row in got]
                        self.assertEqual({row[self.MIDDLE[knob] - 12:self.MIDDLE[knob] + 13] for row in rows[10:12]},
                                         {"#" * 25})
                    self.assertEqual(got, want, (functions, selected, knob))

    def test_menu_names_what_the_turned_knob_sets(self):
        bottoms = set()
        for function in range(len(self.SHORT)):
            rows = self.menu([function, 3, 3, 3], 0)
            self.assertTrue(all(row[0] == row[-1] == "." for row in rows[9:]), function)  # the name fits
            bottom = tuple(rows[22:31])
            self.assertIn("#", "".join(bottom))
            self.assertEqual(tuple(self.menu([3, 3, function, 3], 2)[22:31]), bottom)  # whichever knob it is
            bottoms.add(bottom)
        self.assertEqual(len(bottoms), len(self.SHORT))
        # the title names the knob
        titles = {tuple(self.menu([3, 4, 5, 6], selected)[:9]) for selected in (-1, 0, 1, 2, 3)}
        self.assertEqual(len(titles), 5)


class FamilyTest(unittest.TestCase):
    """What holds across the models."""

    def stocks(self) -> dict[str, zfw.Stock]:
        found = {model: zfw.Stock.load(path) for model, path in {"A1 FOUR": A1, **PACKAGES}.items() if path.exists()}
        if not found:
            self.skipTest("no stock firmware")
        return found

    def test_each_image_says_which_model_it_is(self):
        for model, stock in self.stocks().items():
            with self.subTest(model):
                self.assertEqual(stock.model, model)
                self.assertIn(model, stock.base.models)
                self.assertEqual(stock.version, stock.base.version)
                self.assertEqual(stock.label, model.replace(" ", "").lower() + "-" + stock.base.version)
                at = stock.base.regions["preset"][0] + zfw.MODEL_ID
                names = {"A1 FOUR": b"A1 FOUR"}  # the others show "G1 IV", "B1X IV" and so on
                self.assertTrue(stock.image[at + 4:].startswith(names.get(model, model[:-5].encode() + b" IV")))

    def test_one_main_program_and_one_bootloader(self):
        stocks = self.stocks()
        boots = {stock.base.region(stock.image, "boot") for stock in stocks.values()}
        self.assertEqual(len(boots), 1)  # A1 from a pedal, the others from Zoom's packages: the same bootloader
        mains = {model: stock.base.region(stock.image, "main") for model, stock in stocks.items()}
        self.assertEqual(len({main for model, main in mains.items() if model != "A1 FOUR"} or {b""}), 1)
        for model, stock in stocks.items():
            self.assertEqual(stock.base.id, "a1four-1.01" if model == "A1 FOUR" else "g1b1four-2.00", model)

    def test_package_image_is_what_the_updater_writes(self):
        if not G1.exists():
            self.skipTest("no G1 FOUR package")
        import zoom_four_updater as updater
        package = updater.load_package(G1)
        image = zfw.read_image(G1)
        files = dict(package.images)
        self.assertEqual(image[:0x28000], files["ROM"])
        self.assertEqual(image[0x28000:0x33000], files["Preset"])
        self.assertEqual(image[0x33000:0x33000 + len(files["Main"])], files["Main"])
        self.assertEqual(image[0x33000 + len(files["Main"]):0xBF000].strip(b"\xff"), b"")
        self.assertEqual(image[0xBF000:], files["MAIN_INFO"])
        self.assertEqual(updater.check_backup(image), [])

    def test_unknown_firmware_is_refused(self):
        stock = next(iter(self.stocks().values()))
        changed = bytearray(stock.image)
        changed[stock.base.regions["main"][0] + 0x100] ^= 1
        with self.assertRaisesRegex(zfw.FwError, "no base describes this firmware"):
            zfw.find_base(bytes(changed))
        with self.assertRaisesRegex(zfw.FwError, "neither"):
            zfw.read_image(Path(__file__))
        with self.assertRaisesRegex(zfw.FwError, "no such file"):
            zfw.read_image("no-such-file.bin")

    def test_a_given_base_must_fit(self):
        stocks = self.stocks()
        if "A1 FOUR" not in stocks or "G1 FOUR" not in stocks:
            self.skipTest("needs both firmwares")
        with self.assertRaisesRegex(zfw.FwError, "does not fit"):
            zfw.find_base(stocks["A1 FOUR"].image, zfw.BASE_DIR / "g1b1four-2.00.toml")

    def test_both_programs_use_the_same_pins(self):
        """The pin numbers in the README's table: what each build passes to gpio_read and gpio_write.
        (read_key picks its pin in another register: 24, 26, 37, 38, 86 and 0 are not seen this way.)"""
        reads = {2, 3, 4, 5, 6, 27, 55, 56, 57, 58, 59, 61, 65, 66, 67, 68, 78, 93}
        writes = {1, 18, 20, 21, 25, 28, 29, 30, 39, 42, 48, 50, 56, 64, 77, 83, 84, 90, 91, 92}
        if not zfw.tool("objdump"):
            self.skipTest("no objdump")
        with tempfile.TemporaryDirectory(prefix="zfw-test-") as tmp:
            for model, stock in self.stocks().items():
                if model not in ("A1 FOUR", "G1 FOUR"):
                    continue
                fw = zfw.Firmware(stock.base, stock.base.region(stock.image, "main"))
                elf = Path(tmp) / "pins.elf"
                elf.write_bytes(zfw.write_elf(fw.sections, fw.entry, {}))
                insns = zfw.disassemble(elf)
                at = {insn.address: number for number, insn in enumerate(insns)}
                for name, expected in (("gpio_read", reads), ("gpio_write", writes)):
                    pins = set()
                    for site, what in zfw.references(insns, stock.base.symbols[name]):
                        if what.startswith("call"):  # the pin is loaded right next to the call
                            near = insns[at[site] - 2:at[site] + 3]
                            pins |= {int(m.group(1)) for insn in near
                                     if (m := re.search(r"mvk \.\w+ (\d+),a4$", insn.plain))
                                     and int(m.group(1)) < 128}
                    with self.subTest(f"{model} {name}"):
                        self.assertEqual(pins, expected)

    def test_bases_name_the_same_things(self):
        bases = {base.id: base for base in zfw.known_bases()}
        a1, g1 = bases["a1four-1.01"], bases["g1b1four-2.00"]
        self.assertEqual(set(a1.symbols) - set(g1.symbols), {"task_AntiFeedbackScan"})
        self.assertEqual(set(g1.symbols) - set(a1.symbols), set())
        self.assertEqual(a1.regions, g1.regions)
        self.assertEqual(a1.stock["boot_sha256"], g1.stock["boot_sha256"])
        # everything the SDK header declares exists in both
        header = (zfw.SDK_DIR / "zoom.h").read_text()
        for name in ("get_ui_event", "post_event", "wait_event", "knob_delta", "knob_add", "knob_take", "knob_post",
                     "knob_clear_all", "read_switches", "gpio_read", "gpio_write", "read_key", "read_footswitch",
                     "flash_read", "Task_sleep", "Clock_getTicks", "memset", "memcpy"):
            self.assertIn(name, header)
            self.assertIn(name, a1.symbols)
            self.assertIn(name, g1.symbols)

    @need_tools
    def test_porting_one_base_gives_the_other(self):
        stocks = self.stocks()
        if "A1 FOUR" not in stocks or "G1 FOUR" not in stocks:
            self.skipTest("needs both firmwares")
        with tempfile.TemporaryDirectory(prefix="zfw-test-") as tmp:
            for old, new in (("A1 FOUR", "G1 FOUR"), ("G1 FOUR", "A1 FOUR")):
                with self.subTest(f"{old} to {new}"):
                    draft, text = zfw.port(stocks[old], stocks[new].image, Path(tmp) / old.replace(" ", ""))
                    known = stocks[new].base
                    self.assertEqual(draft.symbols, {name: address for name, address in known.symbols.items()
                                                     if name in stocks[old].base.symbols})
                    self.assertEqual(draft.cinit, known.cinit)
                    self.assertEqual(draft.stock, known.stock)
                    self.assertEqual({a: i["kind"] for a, i in draft.section_info.items()},
                                     {a: i["kind"] for a, i in known.section_info.items()})
                    self.assertNotIn("# NOTE", text)
                    parsed = tomllib.loads(text)
                    self.assertEqual(parsed["symbols"], draft.symbols)
                    self.assertEqual(parsed["models"], [new])


if __name__ == "__main__":
    unittest.main()
