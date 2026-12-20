# Zoom FOUR tools

Firmware tools, custom firmware and patches for the Zoom FOUR series: A1, G1, G1X, B1 and B1X FOUR.

| Folder                                              | What                                                                                       |
| --------------------------------------------------- | ------------------------------------------------------------------------------------------ |
| [`zoom-four-updater/`](zoom-four-updater/README.md) | Back up, restore and update the pedal's firmware from Linux; the update protocol           |
| [`firmware/`](firmware/README.md)                   | Build modified firmware from mods written in C; what is known about the firmware's insides |
| [`patches/`](patches/README.md)                     | Patches for the A1 FOUR                                                                    |
| [`effects/`](effects/README.md)                     | List of the A1 FOUR's effects with checksums                                               |

**Tested on one A1 FOUR only**; nothing here has touched a G1 or B1 yet. Flashing can leave a pedal unusable: make
a `backup` first, and do it at your own risk.

## Start

Needs Linux and Python 3.11+. Back up the pedal (it is also the input for building firmware):

```sh
cd zoom-four-updater
./zoom_four_updater.py --help
```

Then see [`firmware/README.md`](firmware/README.md#build) for building and flashing a mod.

## Zoom's files

Zoom's firmware and effects are not included. The tools read a backup of your own pedal or the updaters that
`make -C firmware packages` downloads from Zoom. `SHA256SUMS` in `effects/` and `zoom-four-updater/backups/` identify
the files this was made with.

Not affiliated with Zoom. The code, notes and patches here are under the [MIT licence](LICENSE).
