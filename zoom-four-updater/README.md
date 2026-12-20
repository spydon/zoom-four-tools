# Zoom A1 Four / G1 Four firmware

Two things live here: `zoom_four_updater.py`, a Linux port of Zoom's firmware updater for the Four series, and
research notes on what is publicly known about the firmware (compiled 2026-12-15).

## Status

- **Tested on one A1 FOUR (bootloader 1.00, firmware 1.01), 2026-12-15:** identity, the update-mode query, a full
  `backup` (read twice, identical), a write and an erase of one unused 4 KB block, and a complete `restore` of the
  pedal's own backup with read-back verification. Erasing 4 KB left the neighbouring blocks untouched. Also a
  `restore` of a modified image (`../firmware`'s `noop`), which the pedal then ran.
- **`update` with an official package has not been run on hardware** (no G1 FOUR here), and the bootloader has
  never been rewritten. `update` uses the same erase and write messages that `restore` proved, on the same
  bootloader image the A1 carries.
- The protocol was read out of Zoom's macOS updater; the tests (`python3 -m unittest`) run against a simulated
  bootloader.
- **There is no firmware to install on an A1 FOUR.** Zoom has not published an updater for it; 1.01 is both what
  the pedal reports and what Zoom's channel lists as current. For the A1 the tool offers `backup` and `restore`.
- Zoom's update guide forbids reverse engineering the software. Nothing of Zoom's is redistributed here:
  the script reads the package you download from Zoom, and `backups/` holds only the checksum of the A1's 1.01.

## zoom_four_updater.py

Python 3, standard library only. It talks to the pedal through ALSA raw MIDI (`/dev/snd/midiC?D?`; you need to be
in the `audio` group or have an ACL on the device). Close Guitar Lab, ToneLib and any other program using the
pedal first.

| Command              | What it does                                                                              | Writes to the pedal |
| -------------------- | ----------------------------------------------------------------------------------------- | ------------------- |
| `inspect PACKAGE`    | Shows what an official package would do: images, MD5 check, accepted models, flash steps. | No, no pedal needed |
| `info`               | Sends the standard MIDI identity request and prints model and version.                    | No                  |
| `info --update-mode` | Also asks whether the pedal is in update mode and reads the bootloader version.           | No                  |
| `update PACKAGE`     | Runs the official procedure. `--dry-run` only prints the plan.                            | **Yes**             |
| `backup FILE`        | Reads the 768 KB internal flash twice, compares, saves it and checks the layout.          | No                  |
| `restore FILE`       | Writes a full backup back, bootloader excepted. Not something Zoom's updater does.        | **Yes**             |

`PACKAGE` is Zoom's **macOS** updater (`..._Mac_E.zip`, the folder it unpacks to, or the `.app`): unlike the
Windows `.exe`, it keeps the images as separate files. The v2.00 zips are on Zoom's support pages for the
[G1/G1X FOUR](https://zoomcorp.com/en/us/multi-effects/guitar-effects/g1-four-g1x-four/g1g1x-four/) and the
[B1/B1X FOUR](https://zoomcorp.com/en/us/multi-effects/bass-effects/b1-four-b1x-four/b1b1x-four-support/);
`make -C ../firmware packages` fetches the four into `downloads/` (not in git), where the tests look for them.
The Windows `.exe` embeds the same images byte for byte.

Updating a G1 FOUR:

1. Unplug the pedal. Hold both footswitches while plugging the USB cable in; the display shows FIRMWARE UPDATE.
2. `./zoom_four_updater.py info --update-mode` should say `Update mode: yes`.
3. `./zoom_four_updater.py update downloads/G1_FOUR_v2.00_Mac_E.zip`, type `UPDATE` when asked.
4. Wait for "Update complete", then unplug and power on.

If it stops midway, the main program is left marked invalid (see "validity mark" below): enter update mode again
with the footswitches and rerun. The exception is the bootloader: it is rewritten only when the package's version differs from the pedal's
(as Zoom's updater does), and an interruption there cannot be repaired over USB. `--skip-bootloader` never touches
it.

On an A1 FOUR, the useful first step is read-only: enter update mode, run `info --update-mode`, then
`backup a1four-1.01.bin`. On the A1 FOUR tested, the layout matches the G1's, the bootloader is byte for byte the
G1 package's `ROM.bin`, and the pedal reports its own model id (`6E 00 11 00`) in update mode too, with the
bootloader's version (`1.00`) in place of the firmware's. Do not install a G1 package on an A1: the tool refuses
by model id, but a pedal that reports the family's generic id cannot be told apart, and the tool then relies on
your confirmation.

`restore` writes the preset region too, and that region carries the model: at `0x32000` every image has the id
the pedal reports and the name it shows (`6E 00 0C 00` `G1 IV`, `6E 00 11 00` `A1 FOUR`). `restore` therefore
refuses an image whose id is not the connected pedal's; `--any-model` overrides, and a pedal reporting the generic
id is asked for confirmation only. `../firmware` builds such images, for any of the five models. The main
program checks that name at start-up ("Preset Error!" if it does not know it; the 2.00 program does not know
the A1's) and against a hardware pin that tells X models from the others: see `../firmware/README.md`.

`update` and `restore` read back everything they wrote before telling the pedal the update is done
(`--no-verify` skips it). Reads of 256 and 512 bytes work on the A1; a 1024-byte read got no answer.

## The update protocol

Read from the G1 FOUR and G1X FOUR v2.00 macOS updaters (`EFX Updater`, Objective-C, with symbols). All messages
are SysEx, shown without `F0`/`F7`. Numbers are 7-bit groups, little endian; data is 7-bit packed and checksummed
as in the patch and file protocol (zoom-zt2).

| Message                                               | Meaning                                    | Reply                                                    |
| ----------------------------------------------------- | ------------------------------------------ | -------------------------------------------------------- |
| `7E 00 06 01`                                         | identity request                           | `7E 00 06 02 52 <id 4> <version 4 ASCII>`                |
| `52 00 6E 01`                                         | can update?                                | `52 00 6E 00 <status>`, 0 = in update mode               |
| `52 00 6E 60 30 <addr 5> <size 5>`                    | read flash                                 | `52 00 6E 60 04 30 .. .. <size 2> <packed data> <CRC 5>` |
| `52 00 6E 0A <addr 5> <size 5>`                       | erase (timeout 90 s)                       | `52 00 6E 00 <status>`                                   |
| `52 00 6E 02 <addr 5> <size 2> <packed data> <CRC 5>` | write, 4096 bytes at a time (timeout 15 s) | `52 00 6E 00 <status>`                                   |
| `52 00 6E 04`                                         | update done                                | `52 00 6E 00 <status>`                                   |

The updater's sequence: identity (the id must be the model's or `6E 00 0B 00`, which every updater accepts), can
update, read 4 bytes at `0x27FFC` and compare them with the bootloader image, then a fixed table of steps, then
update done. A non-zero status is retried; more than five in a row, or no reply, aborts.

| Step         | Range              | Image                                                    |
| ------------ | ------------------ | -------------------------------------------------------- |
| erase        | `0xBF000..0xC0000` | (validity mark)                                          |
| erase, write | `0x28000..0x33000` | `Preset.bin`                                             |
| erase, write | `0x00000..0x28000` | `ROM.bin`, the bootloader: only when its version differs |
| erase, write | `0x33000..0xBF000` | `Main.bin`, the main program                             |
| write        | `0xBF000..0xC0000` | `MAIN_INFO.bin`                                          |

- **Validity mark.** `MAIN_INFO.bin` is all `FF` except the version (`2.00` at `0xFE0`) and `Zoom Corporation` at
  `0xFF0`. It is erased first and written last, so an interrupted update leaves the main program marked invalid.
  The A1 FOUR's bootloader (the same image as the G1's) was disassembled on 2026-12-15, see `../firmware/README.md`:
  started without the mark it shows "System Error." and stops. It does not enter update mode by itself; update mode
  is chosen from the footswitches alone, before the main program is looked at, so it stays reachable.
- **Erase granularity** is 4 KB or finer (observed on the A1 FOUR).
- **No signature.** The updater checks its own images against MD5 sums compiled into it, and each block carries a
  CRC-32. Nothing cryptographic is sent to the pedal. When starting the main program the bootloader checks the validity mark
  and nothing else (no checksum, no signature); whether its write command checks more than the CRC is unknown.
- **G1, G1X, B1 and B1X share** the bootloader, the main program and `MAIN_INFO.bin` (the same files in the four
  v2.00 packages); only `Preset.bin`, `FS.bin` and the accepted model id differ. `Preset.bin` is where the model
  is stated: logo, id and name, factory patches.
- **`FS.bin`** (3 MB, the file system with the effects) is in the package and MD5-checked, but no step writes it.
  This fits the report below that editing the effect list in an updater changed nothing. On the A1 tested it
  sits at flash `0x102000..0x400000`, behind the pedal's settings and patches (`0xC0000..0x102000`): the flash is
  4 MB, and the bootloader's read, erase and write messages reach all of it (one empty block there was written
  and erased again). `backup` and `restore` handle the first 768 KB only.
- Both images start with `TIPA` and contain TI SYS/BIOS strings; the bootloader's version is its last 4 bytes.

# Research notes: what's publicly known

Compiled 2026-12-15 from public sources. Nothing in this part has been tested on hardware.

## Summary

- No custom firmware exists for the A1 Four or G1 Four.
- No native Linux firmware updater exists from Zoom or, before the script above, from the community.
- Community work on Four-series pedals covers **effects and patches only**. Nobody has
  published work on the main firmware program or the pedal's CPU/DSP.
- No public source mentions signing or encryption; the updater itself shows none (see above).

## Community projects

| Project                                                                                         | What it does                                                                                                                                              | Four-series status                                                                                             |
| ----------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------- |
| [mungewell/zoom-zt2](https://github.com/mungewell/zoom-zt2)                                     | Python scripts to install and remove effects (`.ZD2`) over MIDI SysEx. Works on Linux.                                                                    | Tested on G1 Four. Expected to work on G1X/B1/B1X Four. A1 Four is only mentioned for its 3000 ms delay limit. |
| [Barsik-Barbosik/Zoom-Firmware-Editor](https://github.com/Barsik-Barbosik/Zoom-Firmware-Editor) | Java tool that edits the file table inside Zoom's Windows updaters (add, remove or swap effects, replace drum samples). Doesn't change the firmware code. | G1/G1X/B1/B1X Four listed with an asterisk because of `GUARDZDL.ZT2`. A1 Four not listed.                      |
| [shooking/ZoomPedalFun](https://github.com/shooking/ZoomPedalFun)                               | Collection of links to Zoom MIDI docs, editors and related research.                                                                                      | General                                                                                                        |
| [ZD2 ELF Dissection (wiki)](https://github.com/mungewell/zoom-zt2/wiki/ZD2-ELF-Dissection)      | Documentation of the ZD2 effect file format.                                                                                                              | Applies to ZD2-format pedals                                                                                   |
| ToneLib-Zoom                                                                                    | Patch editor and backup tool with a native Linux build ([forum thread](https://tonelib.net/forums/posts/25970)).                                          | Works with B1 Four and G1 Four                                                                                 |
| [repeat98/ZoomMultistompZDL](https://github.com/repeat98/ZoomMultistompZDL)                     | Builds effects without Zoom's SDK.                                                                                                                        | MultiStomp (ZDL) only, not compatible with the Four series                                                     |

ZDL-format pedals (MultiStomp) and ZD2-format pedals (Four series and later) can't use
each other's effects.

## Known findings

### Modified updater images
In [Firmware Editor issue #14](https://github.com/Barsik-Barbosik/Zoom-Firmware-Editor/issues/14),
someone edited `FLST_SEQ.ZT2` (the effect list) in the G1 Four v1.10 image and
flashed it. The flash was reported as "download OK", but the added effects did
not appear. The thread's eventual "SUCCESS" came from uploading effects over MIDI,
not from the modified updater. The zoom-zt2 README also says repacking effects into
the firmware installer "proved unsuccessful on the G1Four."

### Checksums
Effect uploads over MIDI include checksums. Users have hit "checksum error"
messages. No source mentions cryptographic signatures, encryption or compression of
the firmware.

### `GUARDZDL.ZT2`
A file that only Four-series firmware contains. Maintainers concluded it is
most likely a list of old effect names that are blocked on the G1/B1 Four
([issue #6](https://github.com/Barsik-Barbosik/Zoom-Firmware-Editor/issues/6)).
That's an inference, not confirmed.

### Hardware
One G1 Four teardown comment in issue #14 identifies a Macronix MX25L3273E 32 Mbit
SPI flash chip. It was speculated to store which effects are installed. The main
CPU/DSP has not been publicly documented; what the firmware itself shows (a TI C674x DSP, its peripherals
and pins) is in `../firmware/README.md`.

### Newer Four-series pedals
[zoom-zt2 issue #64](https://github.com/mungewell/zoom-zt2/issues/64) covers the
G2 Four and B2 Four. People there documented the file types (`.ZD2`, `.ZIC`, `.ZIR`, `.BDL`,
`.raw`, `FLST_SEQ.ZT2`) and advised not to add or remove effect files until
`FLST_SEQ.ZT2` is understood.

## Risks

- **Bricking:** In issue #14, someone ran the updater on Linux (not native), the
  update failed and the pedal wouldn't boot. Re-running the updater on Windows fixed it.
- **Effects disappearing:** Filling the effect memory made effects vanish. A
  factory reset and re-installing firmware and effects with Guitar Lab fixed it.
- **License:** Zoom's firmware update guides for other products forbid altering or
  reverse engineering the software.

## Updating firmware from a Linux machine

Zoom offers the firmware and Guitar Lab only for Windows and macOS. The proven options:

1. A Windows virtual machine (VirtualBox, or QEMU/virt-manager) with the pedal's USB
   device passed through, running the official updater.
2. A Windows PC or Mac.

Don't flash through Wine (see Risks). `zoom_four_updater.py` is the native alternative; see [Status](#status) for
what has been tested.

For effects and patches, Linux-native tools already exist: zoom-zt2 and ToneLib-Zoom.

## Sources

- https://github.com/mungewell/zoom-zt2
- https://github.com/mungewell/zoom-zt2/issues/64
- https://github.com/mungewell/zoom-zt2/wiki/ZD2-ELF-Dissection
- https://github.com/Barsik-Barbosik/Zoom-Firmware-Editor
- https://github.com/Barsik-Barbosik/Zoom-Firmware-Editor/issues/6
- https://github.com/Barsik-Barbosik/Zoom-Firmware-Editor/issues/14
- https://github.com/shooking/ZoomPedalFun
- https://github.com/repeat98/ZoomMultistompZDL
- https://tonelib.net/forums/posts/25970
- https://zoomcorp.com/en/us/multi-effects/guitar-effects/g1-four-g1x-four/g1g1x-four/
