"""Tests for zoom_four_updater against a simulated bootloader. Run: python3 -m unittest -v

The simulator implements the protocol as read from Zoom's macOS updater; it is not evidence of how a real pedal
behaves. The package tests need Zoom's zip in downloads/ and are skipped without it.
"""

import io
import unittest
from contextlib import redirect_stdout
from pathlib import Path

import zoom_four_updater as z

HERE = Path(__file__).parent
G1_ZIP = HERE / "downloads" / "G1_FOUR_v2.00_Mac_E.zip"
G1X_ZIP = HERE / "downloads" / "G1X_FOUR_v2.00_Mac_E.zip"


class FakePedal:
    """A bootloader in update mode: a flash array and the five commands, with optional faults."""

    def __init__(self, device_id=bytes([0x6E, 0, 0x0C, 0]), version="1.10", update_mode=True, flash=None):
        self.device_id, self.version, self.update_mode = device_id, version, update_mode
        self.flash = bytearray(flash) if flash is not None else bytearray(b"\xA5" * z.FLASH_SIZE)
        self.queue, self.sent, self.log = [], [], []
        self.fail_writes = 0  # answer this many writes with an error status
        self.silent_after = None  # stop answering after this many messages
        self.done = False
        self.path = "fake"

    def close(self): pass
    def flush_input(self): self.queue.clear()
    def receive(self, timeout): return self.queue.pop(0) if self.queue else None

    def _status(self, code): self.queue.append(bytes([0xF0, 0x52, 0, 0x6E, 0, code, 0xF7]))

    def send(self, m):
        self.sent.append(m)
        if self.silent_after is not None and len(self.sent) > self.silent_after:
            return
        self.queue.append(bytes([0xF0, 0x52, 0, 0x6E, 0x64, 0x01, 0xF7]))  # unrelated traffic to be ignored
        if m == z.IDENTITY_REQUEST:
            self.queue.append(bytes([0xF0, 0x7E, 0, 6, 2, 0x52]) + self.device_id + self.version.encode() + b"\xF7")
        elif m[4] == z.CMD_CAN_UPDATE:
            self._status(0 if self.update_mode else 1)
        elif m[4] == z.CMD_DONE_UPDATE:
            self.done = True
            self._status(0)
        elif m[4] == z.CMD_FLASH_ERASE:
            assert len(m) == 16
            addr, size = z.dec32(m[5:10]), z.dec32(m[10:15])
            self.flash[addr:addr + size] = b"\xFF" * size
            self.log.append(("erase", addr, size))
            self._status(0)
        elif m[4] == z.CMD_FLASH_WRITE:
            addr, size = z.dec32(m[5:10]), m[10] | (m[11] << 7)
            data = z.unpack7(m[12:-6])
            assert len(data) == size and z.dec32(m[-6:-1]) == z.checksum(data)
            if self.fail_writes:
                self.fail_writes -= 1
                return self._status(3)
            assert all(b == 0xFF for b in self.flash[addr:addr + size]), "write to flash that was not erased"
            self.flash[addr:addr + size] = data
            self.log.append(("write", addr, size))
            self._status(0)
        elif m[4] == z.CMD_FILE and m[5] == z.FILE_DIRECT_READ:
            addr, size = z.dec32(m[6:11]), z.dec32(m[11:16])
            data = bytes(self.flash[addr:addr + size])
            self.queue.append(bytes([0xF0, 0x52, 0, 0x6E, 0x60, 0x04, 0x30, 0, 0, size & 0x7F, size >> 7])
                              + z.pack7(data) + z.enc32(z.checksum(data)) + b"\xF7")


def quiet(pedal_io):
    return z.Pedal(pedal_io, log=lambda text: None)


class Encoding(unittest.TestCase):
    def test_pack7_round_trip(self):
        for n in (0, 1, 6, 7, 8, 13, 14, 4096):
            data = bytes((i * 37 + 200) & 0xFF for i in range(n))
            packed = z.pack7(data)
            self.assertEqual(len(packed), z.packed_size(n))
            self.assertTrue(all(b < 0x80 for b in packed))
            self.assertEqual(z.unpack7(packed), data)

    def test_pack7_top_bits(self):
        self.assertEqual(z.pack7(bytes([0x80, 0x01, 0xFF])), bytes([0x50, 0x00, 0x01, 0x7F]))

    def test_messages(self):
        self.assertEqual(z.msg_can_update(0x6E).hex(), "f052006e01f7")
        self.assertEqual(z.msg_done_update(0x6E).hex(), "f052006e04f7")
        self.assertEqual(z.msg_flash_erase(0x6E, 0xBF000, 0x1000).hex(), "f052006e0a" "00602f0000" "0020000000" "f7")
        self.assertEqual(z.msg_direct_read(0x6E, 0x27FFC, 4).hex(), "f052006e6030" "7c7f090000" "0400000000" "f7")
        write = z.msg_flash_write(0x6E, 0x28000, b"\xFF" * 4096)
        self.assertEqual(write[:12].hex(), "f052006e02" "00000a0000" "0020")
        self.assertEqual(len(write), 12 + z.packed_size(4096) + 5 + 1)
        self.assertEqual(z.dec32(write[-6:-1]), z.checksum(b"\xFF" * 4096))

    def test_checksum_is_crc32_without_final_inversion(self):
        self.assertEqual(z.checksum(b"123456789"), 0xCBF43926 ^ 0xFFFFFFFF)


@unittest.skipUnless(G1_ZIP.exists(), "Zoom's G1 FOUR macOS updater zip is not in downloads/")
class OfficialPackage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.package = z.load_package(G1_ZIP)

    def test_what_the_package_says(self):
        p = self.package
        self.assertEqual(p.version, "2.00")
        self.assertEqual(p.boot_version(), b"1.00")
        self.assertEqual(p.device_ids, [bytes([0x6E, 0, 0x0B, 0]), bytes([0x6E, 0, 0x0C, 0])])
        self.assertEqual([n for n, _ in p.images], ["Main", "MAIN_INFO", "FS", "Preset", "ROM"])
        self.assertEqual([(s.op, s.addr, s.size, s.image) for s in p.steps], [
            (0, 0xBF000, 0x1000, 0xFF), (0, 0x28000, 0xB000, 0xFF), (1, 0x28000, 0xB000, 3),
            (0, 0, 0x28000, 0xFF), (1, 0, 0x28000, 4), (0, 0x33000, 0x8C000, 0xFF),
            (1, 0x33000, 0, 0), (1, 0xBF000, 0x1000, 1)])

    def expected_flash(self, before, with_boot):
        p, flash = self.package, bytearray(before)
        flash[0x28000:0xC0000] = b"\xFF" * (0xC0000 - 0x28000)
        if with_boot:
            flash[0:0x28000] = p.image(4)
        flash[0x28000:0x33000] = p.image(3)
        flash[0x33000:0x33000 + len(p.image(0))] = p.image(0)
        flash[0xBF000:0xC0000] = p.image(1)
        return flash

    def test_update_keeps_a_matching_bootloader(self):
        fake = FakePedal()
        fake.flash[0:0x28000] = self.package.image(4)
        before = bytes(fake.flash)
        with redirect_stdout(io.StringIO()):
            pedal = quiet(fake)
            z.enter_update_mode(pedal)
            differs = pedal.read(z.BOOT_VERSION_ADDR, 4) != self.package.boot_version()
            z.run_procedure(pedal, self.package, differs)
            pedal.done_update()
        self.assertFalse(differs)
        self.assertEqual(fake.flash, self.expected_flash(before, with_boot=False))
        self.assertFalse(any(addr < 0x28000 for _op, addr, _size in fake.log))
        self.assertEqual(fake.log[0], ("erase", 0xBF000, 0x1000))  # validity mark goes first...
        self.assertEqual(fake.log[-1], ("write", 0xBF000, 0x1000))  # ...and comes back last
        self.assertTrue(fake.done)

    def test_update_rewrites_another_bootloader(self):
        fake = FakePedal()
        before = bytes(fake.flash)
        with redirect_stdout(io.StringIO()):
            pedal = quiet(fake)
            pedal.identify()
            z.run_procedure(pedal, self.package, True)
        self.assertEqual(fake.flash, self.expected_flash(before, with_boot=True))

    def test_error_replies_are_retried_then_fatal(self):
        fake = FakePedal()
        fake.fail_writes = 3
        with redirect_stdout(io.StringIO()):
            pedal = quiet(fake)
            pedal.identify()
            z.run_procedure(pedal, self.package, False)
        self.assertEqual(fake.flash[0x28000:0x33000], self.package.image(3))
        fake = FakePedal()
        fake.fail_writes = 99
        pedal = quiet(fake)
        pedal.identify()
        with redirect_stdout(io.StringIO()), self.assertRaisesRegex(z.UpdaterError, "error 3"):
            z.run_procedure(pedal, self.package, False)

    def test_silence_stops_the_update(self):
        fake = FakePedal()
        fake.silent_after = 4
        pedal = quiet(fake)
        pedal.identify()
        z.WRITE_TIMEOUT, saved = 0.01, z.WRITE_TIMEOUT
        try:
            with redirect_stdout(io.StringIO()), self.assertRaisesRegex(z.UpdaterError, "no answer"):
                z.run_procedure(pedal, self.package, False)
        finally:
            z.WRITE_TIMEOUT = saved

    def test_cli_refuses_wrong_model_and_normal_mode(self):
        for fake, message in ((FakePedal(device_id=bytes([0x6E, 0, 0x11, 0])), "A1 FOUR"),
                              (FakePedal(update_mode=False), "not in firmware update mode")):
            z.open_port, saved = (lambda port, fake=fake: fake), z.open_port
            try:
                args = z.build_parser().parse_args(["update", str(G1_ZIP), "--yes"])
                with redirect_stdout(io.StringIO()), self.assertRaisesRegex(z.UpdaterError, message):
                    args.run(args)
            finally:
                z.open_port = saved
            self.assertEqual(fake.log, [])  # nothing erased, nothing written

    def test_cli_update(self):
        fake = FakePedal()
        fake.flash[0:0x28000] = self.package.image(4)
        z.open_port, saved = (lambda port: fake), z.open_port
        try:
            args = z.build_parser().parse_args(["update", str(G1_ZIP), "--yes"])
            with redirect_stdout(io.StringIO()) as out:
                self.assertEqual(args.run(args), 0)
        finally:
            z.open_port = saved
        self.assertIn("Update complete", out.getvalue())
        self.assertTrue(fake.done)

    @unittest.skipUnless(G1X_ZIP.exists(), "no G1X FOUR zip")
    def test_g1x_package(self):
        p = z.load_package(G1X_ZIP)
        self.assertEqual(p.device_ids[1], bytes([0x6E, 0, 0x0D, 0]))
        self.assertEqual(p.steps, self.package.steps)
        self.assertEqual(p.image(0), self.package.image(0))  # same main program, other presets

    def test_damaged_image_is_refused(self):
        import shutil, tempfile, zipfile
        with tempfile.TemporaryDirectory() as tmp:
            with zipfile.ZipFile(G1_ZIP) as archive:
                archive.extractall(tmp)
            target = next(Path(tmp).rglob("Preset.bin"))
            data = bytearray(target.read_bytes())
            data[100] ^= 1
            target.write_bytes(data)
            with self.assertRaisesRegex(z.UpdaterError, "MD5"):
                z.load_package(tmp)


class BackupRestore(unittest.TestCase):
    def flash(self):
        image = bytearray(b"\xFF" * z.FLASH_SIZE)
        image[0:4] = image[0x33000:0x33004] = b"TIPA"
        image[4:0x100] = bytes(range(4, 0x100))
        image[0x27FFC:0x28000] = b"1.00"
        image[0x28000:0x28010] = b"presets-go-here!"
        image[0x33004:0x35000] = bytes(i * 7 & 0xFF for i in range(0x1FFC))
        image[0xBFFE0:0xBFFE4] = b"1.01"
        image[0xBFFF0:0xC0000] = b"Zoom Corporation"
        return image

    def run_cli(self, fake, argv):
        z.open_port, saved = (lambda port: fake), z.open_port
        try:
            args = z.build_parser().parse_args(argv)
            with redirect_stdout(io.StringIO()) as out:
                code = args.run(args)
        finally:
            z.open_port = saved
        return code, out.getvalue()

    def test_backup_then_restore(self):
        import tempfile
        original = self.flash()
        with tempfile.TemporaryDirectory() as tmp:
            file = str(Path(tmp) / "a1.bin")
            fake = FakePedal(device_id=bytes([0x6E, 0, 0x11, 0]), version="1.01", flash=original)
            code, out = self.run_cli(fake, ["backup", file, "--chunk", "4096"])
            self.assertEqual(code, 0)
            self.assertIn("Layout check passed", out)
            self.assertEqual(Path(file).read_bytes(), original)
            self.assertEqual(fake.log, [])  # a backup writes nothing

            damaged = bytearray(original)
            damaged[0x28000:0xC0000] = b"\x00" * (0xC0000 - 0x28000)
            fake = FakePedal(device_id=bytes([0x6E, 0, 0x0B, 0]), flash=damaged)
            code, out = self.run_cli(fake, ["restore", file, "--yes"])
            self.assertEqual(code, 0)
            self.assertEqual(fake.flash, original)
            self.assertFalse(any(addr < 0x28000 for _op, addr, _size in fake.log))  # bootloader untouched

            other = FakePedal(flash=damaged)
            other.flash[0x27FFC:0x28000] = b"1.10"
            with self.assertRaisesRegex(z.UpdaterError, "another pedal or bootloader"):
                self.run_cli(other, ["restore", file, "--yes"])
            self.assertEqual(other.log, [])

    def test_restore_refuses_another_models_image(self):
        import tempfile
        image = self.flash()
        image[z.MODEL_ID_ADDR:z.MODEL_ID_ADDR + 9] = bytes([0x6E, 0, 0x0C, 0]) + b"G1 IV"
        self.assertEqual(z.image_model(bytes(image)), bytes([0x6E, 0, 0x0C, 0]))
        self.assertIsNone(z.image_model(bytes(self.flash())))
        blank = bytearray(image)
        blank[0x28000:0xC0000] = b"\x00" * (0xC0000 - 0x28000)
        with tempfile.TemporaryDirectory() as tmp:
            file = str(Path(tmp) / "g1.bin")
            Path(file).write_bytes(image)
            bass = FakePedal(device_id=bytes([0x6E, 0, 0x0E, 0]), flash=blank)
            with self.assertRaisesRegex(z.UpdaterError, "for a G1 FOUR; the connected pedal is a B1 FOUR"):
                self.run_cli(bass, ["restore", file, "--yes"])
            self.assertEqual(bass.log, [])
            code, out = self.run_cli(bass, ["restore", file, "--yes", "--any-model"])
            self.assertEqual((code, bass.flash), (0, image))
            self.assertIn("--any-model: writing a G1 FOUR image to a B1 FOUR", out)
            for device in (0x0C, 0x0B):  # the same model, and a pedal that does not know what it is
                fake = FakePedal(device_id=bytes([0x6E, 0, device, 0]), flash=blank)
                code, out = self.run_cli(fake, ["restore", file, "--yes"])
                self.assertEqual((code, fake.flash), (0, image))
            self.assertIn("does not say which model it is. This image is for a G1 FOUR", out)

    def test_verification_catches_a_bad_write(self):
        image = self.flash()
        package = z.backup_package(bytes(image), "x")
        fake = FakePedal(flash=image)
        pedal = quiet(fake)
        pedal.identify()
        with redirect_stdout(io.StringIO()):
            z.run_procedure(pedal, package, False)
            z.verify_procedure(pedal, package, False)
            fake.flash[0x34000] ^= 0x10
            with self.assertRaisesRegex(z.UpdaterError, "verification failed at 0x34000"):
                z.verify_procedure(pedal, package, False)

    def test_restore_refuses_what_is_not_a_backup(self):
        image = self.flash()
        image[0xBFFF0:0xC0000] = b"\xFF" * 16
        with self.assertRaisesRegex(z.UpdaterError, "validity mark"):
            z.backup_package(bytes(image), "x")
        with self.assertRaisesRegex(z.UpdaterError, "full backup"):
            z.backup_package(bytes(image[:1000]), "x")

    def test_damaged_read_reply(self):
        good = bytes([0xF0, 0x52, 0, 0x6E, 0x60, 4, 0x30, 0, 0, 4, 0]) + z.pack7(b"1.00") + z.enc32(z.checksum(b"1.00"))
        self.assertEqual(z.parse_direct_read(good + b"\xF7", 0x6E), b"1.00")
        bad = bytearray(good + b"\xF7")
        bad[12] ^= 1
        with self.assertRaisesRegex(z.UpdaterError, "checksum"):
            z.parse_direct_read(bytes(bad), 0x6E)


if __name__ == "__main__":
    unittest.main()
