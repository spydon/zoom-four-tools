# Custom firmware for the Zoom FOUR series

Builds modified firmware for the A1, G1, G1X, B1 and B1X FOUR: the stock main program is taken apart,
rebuilt byte for byte, and changed by mods (byte patches, function hooks, new C code). A mod is written
once and builds for every model. Nothing of Zoom's is here: the firmware comes from a backup of your pedal
or from Zoom's updater; this folder holds addresses, hashes, tools and mod sources.

## Status (2026-12-16)

- The base firmware builds identical to stock (same SHA-256) for all five models.
- **On an A1 FOUR, `noop` was flashed and the pedal ran as before.** So the bootloader loads a main program
  with an extra section, the mod area is usable RAM, and build and `restore` work there.
- **The 2.00 program ran on that A1** with the `a1-model` mod ([Another model's program](#build)): reported
  to work fine. So hooks work on a pedal (this one starts with `callp __c6xabi_push_rts`), the 2.00 base is
  right where the mod uses it (`check_preset`, `flash_read`, `read_model_strap`, `model_flags`, mod area),
  and 2.00 runs on A1 hardware. In the pedal's own data it only appended selected-patch records; no patch
  was rewritten. The pedal is back on stock 1.01, because 2.00 has no anti-feedback.
- **`pitch-knob` works on that A1**: a pitch shifter, its feedback and a ring modulator for every patch,
  and a menu (hold SETTING) that gives each knob of the OUTPUT screen one of seven things to set. So the
  audio path is as [Audio](#audio) says, code can run in the audio interrupt (with 57 KB of the mod area
  in use), hooks on far-call stubs work, key 0 is SETTING, and a mod can draw: its own pictures and with
  the firmware's routines ([Display](#display)). (A first version took event 25 where `ui_mode()` and
  `ui_screen()` are 0: that is the effect edit screen, and the first knob went dead there. A later one
  patched the screen's pictures of the names, which worked too.) Anti-feedback works as before with it.
- **Written to that A1, not yet confirmed:** the ten synthesizer functions `pitch-knob` got after that
  (sub oscillator, drive, wave folder, chorus, bit crusher, sample rate reducer, and a filter's cutoff,
  resonance, envelope and LFO; 61 KB of the mod area), so neither how much time they take in the audio
  interrupt nor whether the level they take for a loud note fits a guitar.
- `knob-remap` and the kinds of hook that move instructions have not run on a pedal. **Nothing has touched
  a G1 or B1.**
- Everything below was read from the images, no board was opened. "Inferred" marks what was not seen
  directly.

## Models

| Model                 | Stock firmware | Base                      | Stock image from                                |
| --------------------- | -------------- | ------------------------- | ----------------------------------------------- |
| A1 FOUR               | 1.01           | `base/a1four-1.01.toml`   | a backup of a pedal (Zoom publishes no updater) |
| G1, G1X, B1, B1X FOUR | 2.00           | `base/g1b1four-2.00.toml` | Zoom's v2.00 updaters                           |

- One bootloader (1.00) and one flash layout for all five: the A1's is byte for byte the updaters' `ROM.bin`.
- One main program for G1/G1X/B1/B1X (`Main.bin` is the same file in the four updaters). The A1's is another
  build of the same code: 119421 of its 122933 instructions are in 2.00 too, at other addresses.
- The model is data in the preset region; the hardware only tells X from non-X ([Model check](#model-check)).
- A base describes a main program and is found by its SHA-256. An A1X FOUR, or a G1/B1 on older firmware,
  works only if its program is one of the two; otherwise see [Another version](#another-firmware-version).

## Build

```sh
make                      # base firmware from the only backup in ../zoom-four-updater/backups
make STOCK=file           # ...or from this stock image: a 768 KB backup or one of Zoom's macOS updater zips
make packages             # fetch Zoom's four v2.00 zips into ../zoom-four-updater/downloads
make toolchain            # once, ~10 min: binutils 2.43.1 + GCC 14.2 for tic6x-none-elf, into toolchain/
make MODS=knob-remap      # a mod; MODS="a b" combines several
make disasm               # main.dis: the whole main program, annotated
make test
```

Output is `build/<model>-<version>/<name>.bin`, a full flash image for that model; it differs from stock
only in the main program region. Builds start from stock; an image that already has mods is refused.
A backup of your own pedal (`zoom_four_updater.py backup`) is the better input: it is also your way back.

**Another model's program.** `--program FILE` (`make PROGRAM=file`) builds with the main program and version
block of another stock firmware; bootloader and preset region (identity, factory patches) stay those of
`--stock`. Zoom has no 2.00 for the A1; this builds one, with the mod that makes 2.00 accept the A1's name.
Against 1.01 it adds the looper's pre/post position and a changed RHYTHM screen, and lacks anti-feedback,
which in the A1 program is some 35 functions of its own (scan task, signal code, calls from the screens):

```sh
make PROGRAM=../zoom-four-updater/downloads/G1_FOUR_v2.00_Mac_E.zip MODS=a1-model   # build/a1four-2.00/a1-model.bin
```

Each build is checked: the stock image must match a base (hashes of bootloader and main program); with no
mods the result must equal stock; the result is re-read the way the bootloader reads it and must give
exactly the intended sections and entry; bootloader, presets and version block must be unchanged; patches
must find the bytes they expect and may not overlap; every hook is verified by disassembling the result.

## Flash and recover

```sh
cd ../zoom-four-updater
./zoom_four_updater.py info --update-mode      # must say "Update mode: yes"
./zoom_four_updater.py restore ../firmware/build/a1four-1.01/noop.bin
```

- Update mode: hold both footswitches while plugging in USB.
- `restore` writes presets, main program and version block, never the bootloader, and verifies by reading
  back. It refuses an image for another model than the pedal reports (`--any-model` overrides).
- Recovery: the bootloader chooses update mode from the switches before it reads the main program, so a
  broken main program cannot block it. Enter update mode and restore the stock image.
- `tools/zfw.py check IMAGE` shows what an image changes and which model it is for.
- Order of tests on a pedal: `noop` (done on the A1), then `knob-remap` as shipped: the four knobs act
  mirrored, which shows that hooks work and that the knob path below is right.
- `pitch-knob`: turn a knob on a playing screen; the OUTPUT screen shows `Pit`, `Fbk`, `RM` and `Vol`, and
  the knobs set them. Hold SETTING for 0.6 s: the knob menu shows what each knob sets, turning a knob gives
  it the next of 17 things (what they do: `mods/pitch-knob/mod.toml`), SETTING or any key closes it. A
  short press of SETTING must still open the SETTING menu. Listen for crackling with a full patch and
  several of the mod's functions on: that would be the audio interrupt running out of time.

## Mods

A mod is a folder in `mods/` with a `mod.toml`; `mods/knob-remap` is the example to copy.

```toml
description = "Reorder, reverse or rescale the four parameter knobs"
sources = ["knobs.c"]            # .c, .s or .S (GNU as, TI mnemonics), compiled into the mod area
bases = ["a1four-1.01"]          # optional: refuse other bases
[defines]                        # optional: -DNAME=value
KNOB_ORDER = "4, 3, 2, 1"
[[hook]]                         # run mod code in place of a firmware function
function = "get_ui_event"        # symbol from the base, or address
replacement = "remapped_get_ui_event"
original = "stock_get_ui_event"  # optional: name under which the mod calls the original
[[patch]]                        # change bytes (hex, same length)
address = "get_ui_event+4"       # symbol, address or symbol+offset (RAM address)
expect = "5aea1300"              # what stock has there
bytes = "5aea1301"
```

- **Portability.** Both bases use the same names, and everything in `sdk/zoom.h` is the same code in both
  builds, so a mod that goes by names builds for all models. Raw addresses need `bases`.
- **C code** is built with `-march=c674x -O2 -msdata=none -mlong-calls` and linked at the mod area with the
  base's symbols and libgcc. It may not use B14 (the firmware's data pointer; a test checks) and runs on
  the caller's stack (16 KB in the main task, 2 KB in most). Variables are reset at every power-on. To call
  a function not yet named, add its address to `[symbols]` of each base (`zfw.py port` finds it in the
  other build) and declare it.
- **Hooks.** The function's first instruction becomes `callp replacement,a3`, which leaves the return
  address (B3) and arguments alone: the replacement is a C function with the original's signature. The
  displaced instructions go to a 64-byte trampoline in the mod area that jumps back; that is `original`.

  | Function entry                                       | Example              | Moved to the trampoline                                         |
  | ---------------------------------------------------- | -------------------- | --------------------------------------------------------------- |
  | `callp __c6xabi_push_rts,a3` (most larger functions) | `get_ui_event`       | nothing: it sets A3 and jumps to the callee                     |
  | 32-bit instructions                                  | `knob_post`          | the first instruction or parallel group                         |
  | a pair of 16-bit instructions                        | `knob_take`          | the pair; the fetch packet header then marks the word as 32-bit |
  | a far-call stub, not a function                      | `audio_context_stub` | nothing, and no trampoline: see below                           |

  Not hookable: functions over 4 MB from the mod area (all of internal RAM, `0x118xxxxx`: `post_event`,
  `knob_add`, `gpio_read`), entries that start with a branch or PC-relative instruction, entries other code
  jumps into, functions that loop to their first instruction. Hook a caller or patch instead.

  Code in internal RAM reaches the SDRAM through far-call stubs, and a stub can be hooked: its constant
  becomes the replacement's address, `original` is the function it led to, and only the callers that use
  this stub are redirected (`zfw.py refs FUNCTION` lists stubs and their users). This is how mod code gets
  into the audio interrupt, and how to change one caller's view of a function.

## Hardware

Register names follow the C6747/OMAP-L137 memory map, which the code fits (base addresses, GPIO register
offsets); the exact chip is not identified.

- **CPU:** TI C674x floating-point DSP running SYS/BIOS, platform `primus` (the C6745/C6747/OMAP-L137
  family). Its ROM loads the bootloader from the flash; the bootloader loads the main program; all code
  runs from RAM.
- **RAM:** L2 256 KB at `0x11800000`, L1D 32 KB at `0x11F00000`, SDRAM at `0xC0000000`: 8 MB (inferred from
  the controller settings below), seen again at `0xC8000000`.
- **Flash:** serial NOR on SPI0, 50 MHz, commands `05`, `06`, `D8` seen; the driver works in 4 KB sectors.
  4 MB (read on the A1: addresses repeat from `0x400000`; one G1 FOUR teardown reports a Macronix
  MX25L3273E). See [Flash layout](#flash-layout).
- **Audio:** 44.1 kHz (inferred from buffer sizes: 529200 = 3 s × 44100 × 4 bytes).

| Peripheral (base)                                                 | Use                                                                                                                                   |
| ----------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------- |
| SPI0 (`0x01C41000`)                                               | device 0, 2 MHz: the display (inferred: command bytes with pin 92 low, data with it high, pin 91 as chip select). Device 1: the flash |
| SPI1 (`0x01E12000`)                                               | device 4, 1 MHz, chip select pin 90: a 10-bit value is read, so an A/D converter (inferred: battery, expression pedal)                |
| I2C0 (`0x01C22000`)                                               | used; for what is unknown (inferred: audio codec)                                                                                     |
| McASP0, McASP1 (`0x01D00000`, `0x01D04000`), EDMA3 (`0x01C00000`) | audio in and out (inferred)                                                                                                           |
| USB0 (`0x01E00000`)                                               | USB MIDI; device strings `ZOOM G Series`, `ZOOM Corporation`                                                                          |
| GPIO (`0x01E26000`)                                               | below                                                                                                                                 |
| Timer64 0, 1 (`0x01C20000`, `0x01C21000`)                         | RTOS clock, 1 ms tick                                                                                                                 |
| eHRPWM0..2 (`0x01F00000`..)                                       | addresses present in the data; use unknown                                                                                            |

GPIO pins, numbered `16 × bank + bit` as `gpio_read`/`gpio_write` take them (61 is GP3[13]); the same in
both builds (a test compares):

| Pins                                                          | Dir | What                                                                                                       |
| ------------------------------------------------------------- | --- | ---------------------------------------------------------------------------------------------------------- |
| 3, 5                                                          | in  | footswitch 0, 1; 0 = pressed                                                                               |
| 4, 2, 6, 27, 24, 26, 37, 38, 86, 0                            | in  | panel keys: bits 0..9 of `read_switches`, in this order; 0 = pressed (inferred from the bootloader's test) |
| 65+66, 67+68, 59+58, 57+55                                    | in  | the two phases of four encoders, in the order `knob_decode` reads them                                     |
| 61                                                            | in  | model strap: 1 on X models (expression pedal)                                                              |
| 56, 78, 93                                                    | in  | unknown (56 is also written)                                                                               |
| 90, 91, 92                                                    | out | SPI lines, see above                                                                                       |
| 1, 18, 20, 21, 25, 28, 29, 30, 39, 42, 48, 50, 64, 77, 83, 84 | out | unknown: LEDs and control lines                                                                            |

## Flash layout

| Flash                | Content                                                                                                                                                                                                                                                                                                                                                                                                     |
| -------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `0x00000..0x28000`   | bootloader (AIS image, 126900 bytes); its version `1.00` in the last 4 bytes                                                                                                                                                                                                                                                                                                                                |
| `0x28000..0x33000`   | preset region, next table                                                                                                                                                                                                                                                                                                                                                                                   |
| `0x33000..0xBF000`   | main program (AIS image), `FF` behind it                                                                                                                                                                                                                                                                                                                                                                    |
| `0xBF000..0xC0000`   | version (`1.01`, `2.00`) at `+0xFE0`, `Zoom Corporation` at `+0xFF0`, else `FF`                                                                                                                                                                                                                                                                                                                             |
| `0xC0000..0x102000`  | the pedal's own data ("E2P emulation"), as read from the A1. `0xC0000`: an index of 24-byte entries from `+0x24` (`7FFFFFFF`, id, flash address, `BFFFFFFF`, `DFFFFFFF`, 0), appended; the newest entry of an id counts. Ids 0..49: patch slot 1..50, a 736-byte `PTCF` chunk; 50: 20 bytes of settings; 51: the selected patch, 4 bytes. The records are written downward from `0xE1000`; the rest is `FF` |
| `0x102000..0x400000` | file system, the size of the updaters' `FS.bin` (which no update step writes): starts `55 AA 00 01`; 4 KB blocks with a 6-byte header (two block numbers, length) and up to 4090 bytes of a file: effects (`ZDLF`), drum samples, `.BDL`, `.ZT2`                                                                                                                                                            |

The bootloader's read, erase and write messages reach the whole 4 MB (on the A1: all of it read, one empty
block at `0xC5000` written and erased again). `zoom_four_updater.py backup` and `restore` cover the first
768 KB only; a main program may rewrite what is behind it, so read that too before an experiment.

| Preset region | Content                                                                                      |
| ------------- | -------------------------------------------------------------------------------------------- |
| `+0x0000`     | 512 bytes, start-up logo (inferred)                                                          |
| `+0x0200`     | 50 factory patches of 736 bytes: `PTCF` chunks with name, description, effect settings       |
| `+0xA000`     | model id as reported over MIDI, `6E 00 xx 00`: `0C` G1, `0D` G1X, `0E` B1, `0F` B1X, `11` A1 |
| `+0xA004`     | model name, 16 bytes: `G1 IV`, `G1X IV`, `B1 IV`, `B1X IV`, `A1 FOUR`                        |
| `+0xAFFC`     | version `1.00`                                                                               |

An **AIS image** (TI's boot format, magic `TIPA`) is a list of commands: `58535901` load section (address,
size, bytes), `5853590A` fill, `5853590D` call a ROM function, `58535963` sequential read, `58535906` jump
and close (entry point). Both images begin with ROM function 5 (`0x12000202, 0x000501F9, 3`) and function 2
(`0x1C620, 0x109129C8, 0x30080005, 0x768`). The second set reads as SDRAM controller registers (16-bit,
CAS 3, 4 banks, 8 column bits: 8 MB); the first should be the PLL and clock setup (inferred; the function
numbers were not looked up in TI's bootloader document).

## Bootloader

Loads at `0xC01F4000..0xC022E614` (10 sections), entry `0xC020AB60`; tasks `Task_BootMain`,
`g_Task_VersionUpdateMIDI`. Switches and display are on the same pins as in the main program.

- **Update mode or main program** (`0xC020A4D0`): update mode if both footswitches are down and none of the
  ten panel keys is; the main program is not looked at. Screens: `FIRMWARE UPDATE`, `Ready for firmware
  update!`, `Now Erasing...`, `Now Writing...`, `Keep Connect To PC`, `Complete!`, `Please Restart`, `An
  error occurred. Please retry.` The MIDI protocol is in `../zoom-four-updater/README.md`.
- **Starting the main program** (`0xC022BA40`): the 16 bytes at flash `0xBFFF0` must be `Zoom
  Corporation`, else `System Error.` Then it walks the image from `0x33000` word by word and acts on load,
  fill and jump+close; other words are skipped. Reaching `0xBF000` without a jump gives `Invalid MAIN
  binary.` **No checksum, no signature.** `zfw.py` re-reads every build with this same walk.

## Main program

Addresses in the text are the A1's; all named code is in both builds, and `base/*.toml` has both addresses.

|                             | A1 FOUR 1.01               | G1/G1X/B1/B1X FOUR 2.00    |
| --------------------------- | -------------------------- | -------------------------- |
| size, free flash behind it  | 497252, 76188              | 493412, 80028              |
| entry `_c_int00`            | `0xC016B760`               | `0xC0169A20`               |
| loaded image in the SDRAM   | `0xC011BDD0..0xC0188B08`   | `0xC011ADC0..0xC0187024`   |
| strings (`.const`)          | `0xC0171560`               | `0xC016F780`               |
| init table `.cinit`         | `0xC01889D8..0xC0188B08`   | `0xC0186EF4..0xC0187024`   |
| data page (B14)             | `0xC0186600`               | `0xC0184E00`               |
| start-up stack              | `0x118163C0..0x118193C0`   | `0x118134A8..0x118164A8`   |
| `get_ui_event`, main loop   | `0xC0154CCC`, `0xC01351E0` | `0xC015350C`, `0xC0134DB8` |
| `knob_decode`               | `0x11815A20`               | `0x11818540`               |
| tasks; model names accepted | 15; six                    | 14; four (no A1 names)     |

Eleven loaded sections: time-critical code and constants in internal RAM (`0x11800400..`: audio, input
scan, events, pin and SPI helpers), then in the SDRAM `.text` (application and SYS/BIOS), `.const` (strings,
fonts, tables), jump tables, interrupt vectors and `.cinit`. `zfw.py info --memory` lists them and the RAM.

### RAM

`.cinit` holds the C runtime's init table (TI EABI, 38 records: each zeroes a variable area or unpacks
run-length data into it). With the sections it gives the whole RAM map; in the SDRAM:

| Range                    | Use                                                                               |
| ------------------------ | --------------------------------------------------------------------------------- |
| `0xC0000000..0xC011BDD0` | zeroed variables, task stacks among them (`MainApp`: `0xC00DC800`)                |
| `0xC011BDD0..0xC0188B08` | the loaded image and initialised variables                                        |
| `0xC0188B08..0xC01F4000` | **nothing** (439 KB); the **mod area** is its top 64 KB, `0xC01E4000..0xC01F4000` |
| `0xC01F4000..0xC0226000` | five areas of 40 KB: one per effect slot (inferred)                               |
| `0xC0226000..0xC04ABFF0` | five areas of 529200 bytes: delay memory per slot (inferred)                      |
| `0xC04ABFF0..0xC079B8F0` | two buffers, 2822400 and 256000 bytes                                             |
| `0xC07B5000..0xC07F9000` | buffers used through the second mapping (`0xC87B5000`)                            |

The 2.00 map is the same from `0xC01F4000` up and the image ends 6884 bytes earlier, so the mod area is the
same RAM. Nothing loads, initialises or refers to the gap (tests check code and data of both builds), the
bootloader's own RAM is above it, and on the A1 the `noop` test confirmed it. Not ruled out on a G1/B1: code
that computes an address there at run time. Mod code is one extra load section before the jump command:
64-byte trampolines first, then the compiled code.

### Tasks and RTOS objects

SYS/BIOS static objects. A Task object is `0x48` bytes (`+0x08` priority, `+0x1C` stack size, `+0x20`
stack, `+0x28` function, `+0x44` name) in the table `task_objects`; entry points are `task_*` in the bases.

| Task (`g_Task_...`)                                                                                                                     | Stack | What                                                              |
| --------------------------------------------------------------------------------------------------------------------------------------- | ----- | ----------------------------------------------------------------- |
| `MainApp`                                                                                                                               | 16 KB | priority 3. The UI loop: `get_ui_event`, then the screen handlers |
| `MIDI`                                                                                                                                  | 16 KB | priority 14. USB MIDI                                             |
| `SwitchNrmlSpdRead`                                                                                                                     | 2 KB  | every 16 ms: keys, footswitches, knobs, plug detection            |
| `RepeatEventHandler`                                                                                                                    | 2 KB  | every 50 ms: counts ten timers down, posts `29 + n` for timer *n* |
| `PreLoad`                                                                                                                               | 16 KB | by name                                                           |
| `UpdateUI`, `DataStore`                                                                                                                 | 8 KB  | by name                                                           |
| `QFuncService`, `TunerService`, `PopUpTimeCounter`, `RhythmService`, `LooperUI`, `AD`, `BatteryManagement`; A1 only: `AntiFeedbackScan` | 2 KB  | by name                                                           |

All but `MainApp` and `MIDI` are created inactive (priority -1) and started by the program.

Other objects: mailboxes `g_Mail_Event`, `g_Mail_Looper`, A1 only `g_Mail_AntiFB`; events `g_Event_` +
`AD`, `DataStore`, `LooperUI`, `MIDIDataReady`, `PreLoad`, `QFuncService`, `RhythmService`, `UpdateUI`;
software interrupts `g_Swi_AudioProcess`, `g_Swi_EDMA`, `g_Swi_UsbInterrupt`; `Hwi_EDMA`,
`Clock_1msHandler`; `g_GateMutex_SPI` (held around every SPI transfer); semaphores `g_Semaphore_` +
`E2PEmulation`, `EDMA`, `FFS`, `FileSearch`, `FxEdit`, `LCDUpdate`, `MIDI`, `PcAsync`, `PopUpTimer`,
`RepeatEvent`, `SetI2C0`, `SyncI2C0`, `SetSPI`, `SyncTxSPI0`, `SyncRxSPI0`, `SyncTxSPI1`, `SyncRxSPI1`.

### Audio

- `audio_swi` (`g_Swi_AudioProcess`, priority 15, in internal RAM) handles one block: **16 samples as
  floats**, in `audio_buffer` (`float[32]`: left, then right; L1D RAM). Full scale is 1.0: the input stage
  multiplies the converter's 32-bit numbers by 2^-31. 44.1 kHz by Zoom's specifications, so 2756 blocks a
  second.
- A block, in order: input stages; A1 only: anti-feedback; a stage that scales the 16 input samples by a
  gain and copies them to the right half (**the signal is mono until the first effect**); the five effect
  slots; the stage behind them; output gains; output; `knob_decode`.
- For slot *n* = 0..4 it calls `effect_slot(n)` (the slot's 20-byte entry in `effect_slots`),
  `audio_context()` (a table of buffer pointers and functions, the same for every slot), then the slot's
  function from a table with (entry, context). The slots are skipped while the word at DP+404 is set.
  An effect's audio function (the first one in its `.ZD2`, e.g. `Fx_DYN_SlowATTCK`) takes the block from
  the context's second word, which is `audio_buffer`, and its own data from the entry's words 1 to 3.
- Both calls go through far-call stubs. A hook on `audio_context_stub` runs before each slot with the
  slot's entry as argument: `pitch-knob` works on `audio_buffer` when that is `effect_slots` itself (a
  pitch shifter from a delay line with two cross-faded taps, its output fed back 186 ms later, a ring
  modulator, and around them a synthesizer's wave shapers and filter: `shift.c`, `ring.c`, `synth.c`,
  tested on the computer). Its delay lines take 48 KB of the mod area. The code only multiplies, adds and
  compares floats: nothing from a library runs in the interrupt.
  Other code calls `audio_context` directly or through another stub and is not affected.
- Not known: the context table's fields, the slot entry's fields, how much time a block has left.

### Input: keys, knobs, events

- The 16 ms task reads the keys (`read_switches`) and posts, for each changed bit *n*, event `5 + 2n` (key
  down) or `6 + 2n` (up); a second routine of it times presses and posts events 0..4.
- Knobs are rotary encoders. `knob_decode` (interrupt side) follows the pins and calls `knob_add(n, ±1)`,
  which adds to `knob_delta[n]`. The 16 ms task calls `knob_take(n, 0)` and, if not zero, `knob_post(n)`:
  event `25 + n`.
- Ten timers (32 bytes each from `0x11812DA8`: one-shot or repeating, times in ms) are started and stopped
  by the screens and counted down by the 50 ms task, which posts `29 + n` when timer *n* runs out.
- Events are numbers in the mailbox `g_Mail_Event` (`post_event`). **Every screen gets its input from
  `get_ui_event(ev, timeout)`**, called from nine places (the main loop and the screens that take over
  input). It fills `{code, previous code, value, extra}`; for a knob, `value = knob_take(n, 1)` (read and
  clear), and a zero value becomes event 42.

| Code               | Meaning                                                                                      | `value`       |
| ------------------ | -------------------------------------------------------------------------------------------- | ------------- |
| 0..4               | timed presses, most likely the footswitches (inferred)                                       | by code       |
| 5, 6               | key 0, **SETTING**: down, up (confirmed on the A1)                                           | 1 down, 0 up  |
| 7..10, 21..24      | keys 1, 2, 8, 9: odd = down. 1 switches between the playing screens; 8, 9 open screens 6, 5  | 1 down, 0 up  |
| 11..20             | keys 3..7, the five numbered keys: odd = down                                                | 0..4          |
| 25..28             | knob 0..3 turned                                                                             | steps, signed |
| 29..38             | timer 0..9 ran out. 2, 3: footswitch held (1 s, then faster); 5: 1 s after SETTING went down | 0 or 1        |
| 39, 40, 41, 43, 44 | not mapped (43: plug detection, 44: from MIDI)                                               |               |
| 42                 | nothing: timeout or dropped                                                                  | 0             |

Where to change what a knob does: hook `get_ui_event` (sees every event before any screen: renumber,
rescale, swallow, invent; what `knob-remap` does), `knob_take` (the step count for everyone) or `knob_post`
(the event). What a screen does with an event is in the handlers the main loop (`main_loop`) calls next:
if `ui_mode()` is 0, the handler of screen `ui_screen()` (a table of eight), then code for all screens;
else one handler that knows only knobs and events 9, 36 and 43 (what that mode is, is not known).

| Screen | What                                                                                                  |
| ------ | ----------------------------------------------------------------------------------------------------- |
| 0      | effect editing (seen on the A1), and the screen at power-on                                           |
| 1, 2   | the playing screens: a knob opens OUTPUT, key 1 changes to the other one (inferred: MEMORY and STOMP) |
| 4, 7   | a menu object draws and handles keys: the SETTING menu on 4, opened where key 0 comes up on 0, 1 or 2 |
| 5, 6   | opened by keys 9 and 8 (inferred: LOOPER and RHYTHM)                                                  |
| 3      | not mapped                                                                                            |

**The OUTPUT screen** (Lo, MID, Hi, MVOL) opens when a knob is turned on a playing screen. A turn while it
shows goes to `output_knob(ev)`: knob *n* changes parameter *n* through a getter and a setter in internal
RAM, limited to 0..100 (MVOL 120); then `output_draw(layer)` draws it again: the four values as text (Lo,
MID and Hi less 50), the title, the four names and the four knobs. `output_params` describes the four
(44 bytes each: number, name at +12, maximum at +24, getter at +32, setter at +36). The names on the screen
are pictures of 6 rows, not text (renaming a parameter in `output_params` changed nothing):
`output_lo_label`, `output_mid_label` and `output_hi_label` are 9, 12 and 7 columns. `pitch-knob` replaces
both routines: each knob sets what the knob menu gave it, one of the firmware's four or one of its own
thirteen, and the screen shows those, drawn with the firmware's routines.

### Display

128 × 32 dots. `pitch-knob` draws its knob menu and the OUTPUT screen this way, on the A1.

- The firmware draws into a buffer at `0x11800000`: 512 bytes, a byte for every column of 8 dots with bit 0
  on top, four rows of 128. Drawing routines take a layer (0, the screen) and note the rows they changed in
  a byte; `lcd_send(0)` sends those rows (through `lcd_command`, `lcd_data`).
- Routines the OUTPUT screen uses, named in the bases: `lcd_fill`, `lcd_picture` (any picture in the
  buffer's format, at any place; the firmware draws its whole-screen pictures with it too),
  `lcd_text_centered` (capitals, digits and a few signs, on a row of 8 dots), `lcd_title` (the bar on top),
  `knob_picture` (21 pictures of a knob, 14 × 14).
- The `UpdateUI` task draws: it waits for bits in `g_Event_UpdateUI`, takes `g_Semaphore_LCDUpdate`, draws
  the screen (one routine per screen) and the pop-ups such as OUTPUT, and sends it inside `g_GateMutex_SPI`.
  The main task takes the same semaphore where it draws. `ui_refresh(1)` asks for the whole screen again.
- On battery power `lcd_send` shows a picture of its own 3 s after the last `ui_activity(0)`, which the
  main loop's handler calls for every event (inferred: display saving). The knob menu, which calls
  `ui_activity(0)` before it draws, stays on the display past that time (seen on the A1).
- A mod that wants the display to itself (the knob menu): take the semaphore, make a 512-byte picture
  (`pitch-knob/screen.c` has a 5 × 7 font; tested on the computer), `lcd_picture`, `lcd_send`, and at the
  end give the semaphore back and call `ui_refresh(1)`.

### Model check

At start `check_preset` reads the first `0xA014` bytes of the preset region and compares the model name
with the names it knows: the A1 program knows six (`A1 FOUR`, `A1X FOUR` and the four `IV` names), 2.00
only the four `IV` names. The name sets `model_flags` = {bass, X}. An unknown name gives `Preset Error!`;
a name whose X does not match strap pin 61 gives `Preset Error!` `Model different.` So the preset region
makes the model, within what the program and the strap accept: by this check (untried) a G1 would run as
a B1 but not as a G1X, and the 2.00 program refuses A1 presets. That the bootloader takes its MIDI id from `+0xA000` is inferred (one
bootloader, yet each model reports its own id).

### Files, effects, service screens

- **File system** on the flash: `ffs_init`, `ffs_format`, `ffs_inforead`, `f_open`, `f_write`,
  `f_findfirst` and others are named in error texts. Files the program names: `FLST_SEQ.ZT2`,
  `GUARDZDL.ZT2`, `G_OUT_EQ.BDL`, `B_OUT_EQ.BDL`, `BYPASS.ZD2`, drum samples (`*.raw`) and a list of some
  60 effect files (`MS800.ZD2`, `DELAY.ZD2`, ...) whose purpose is unknown. Settings are stored through
  an "E2P emulation" layer (by the semaphore's name).
- **Effects** (`.ZD2`, see `../effects/`) are loaded at run time by TI's dynamic loader (its `DLE_*` error
  names are in the image); the five 40 KB areas should be where.
- **Flash access:** `flash_read(offset, buf, size)`; the version screen reads `0x27FFC`, `0x32FFC` and
  `0xBFFE0` with it. The erase/write routine follows it (`0xC0146EC8`).
- **Service screens** exist by their texts; how to open them is unknown: `VERSION` (bootloader, preset and
  system versions, and a `CheckSum` computed on request around `0xC0141BEC`: a modified program will show
  another value), `ALL INITIALIZE`, `PEDAL CALIBRATION`, `BATTERY`, `CONTRAST`, `PWR/LCD`.

## Studying further

```sh
tools/zfw.py [--stock FILE] info --memory     # sections and RAM map
tools/zfw.py disasm get_ui_event [-n BYTES]   # annotated listing from a symbol or address
tools/zfw.py refs knob_take                   # who calls, branches to or loads an address
tools/zfw.py unpack                           # regions, sections, main.elf and boot.elf for other tools
```

Listings add names from the base, the targets behind the linker's far-call stubs (`mvk/mvkh b31; b b31`)
and the value of each `mvk`/`mvkh` constant. Strings are in `.const` and loaded as such constants, so
`refs` finds a string's users. Globals near B14 appear as `*+b14(offset)`. `|| nop 5` after instructions in
some packets is an `objdump` artifact. Name a function by adding it to `[symbols]`.

### Another firmware version

```sh
tools/zfw.py --stock KNOWN port NEW -o base/<name>.toml    # each: a backup or an updater zip
```

`port` pairs the instructions two builds share (runs unique in both are the anchors) and carries sections,
init table and symbols over, each with its evidence ("same code, and 9 references to it"); it checks the
mod area and marks what it could not find. Read the draft before use (`[[ram]]`, unnamed sections,
`models`). `g1b1four-2.00.toml` was made this way; a test ports each base to the other's firmware and
expects exactly the other base. Add a test class for a new base at the end of `test_zfw.py`.

## Not known yet

The chip's part number, codec and display controller; what the unidentified pins and I2C0 connect to;
which physical knob is which number, and which knob direction is positive; keys 1, 2, 8 and 9 for
certain, what events 0..4 and 39..41 are, screen 3 and the mode other than 0; how the expression pedal's
value gets from the A/D converter to a parameter; how the service screens open; the file system's directory format; whether the patch readers check which
model a patch is for (the patch header's fifth word: 16 G1, 32 G1X, 64 B1, 128 B1X, 256 A1; 2.00 writes
it from `model_flags`).

## Files

| Path                                            | What                                                                                           |
| ----------------------------------------------- | ---------------------------------------------------------------------------------------------- |
| `base/*.toml`                                   | one per stock main program: layout, hashes, sections, RAM, mod area, symbols                   |
| `tools/zfw.py`                                  | the tool (Python 3.11+, standard library; reads updater zips through `../zoom-four-updater`)   |
| `tools/build-toolchain.sh`                      | builds the cross toolchain into `toolchain/`                                                   |
| `sdk/zoom.h`                                    | what mod code can call                                                                         |
| `mods/noop`, `mods/knob-remap`, `mods/a1-model` | example mods; `a1-model` lets the 2.00 program start on an A1 or A1X                           |
| `mods/pitch-knob`                               | pitch shift, ring modulator and synth functions for every patch; a menu gives the OUTPUT knobs |
| `test_zfw.py`                                   | tests, run for each base; skipped where a stock image or the toolchain is missing              |
| `build/`, `toolchain/`                          | generated, not in git                                                                          |
