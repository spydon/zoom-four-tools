# Patches

Patches (`.zptc`) for the Zoom A1 FOUR (50 patch slots). A patch is a chain of effects with their settings; the
effects themselves are listed in `../effects/`. Zoom's factory patches are not in git.

Each patch file is named `<slot>-<name>.zptc`. The name is the one stored inside the file (10 characters at byte
0x1A, after the `PTCF` header). Spaces became `_`, and characters that don't belong in a filename were dropped
(`Vn N'sWah` → `Vn_NsWah`). Empty slots have no file. Two sets share the folder, so a slot number can occur twice:
what the pedal held on 2026-12-15 and what it held on 2026-12-05.

## On the pedal, 2026-12-15

The 50 slots as read from the pedal's flash (`../backup/pedal-20261215/`, see `../firmware/README.md` for where
patches are stored). The 41 patches that had no file here were added from that read: the patch as the pedal stores
it, zero padded to 760 bytes. Nine were here already under the same name; their files keep the slot number of
2026-12-05 and are the version sent to the pedal then (Volcano has been edited on the pedal since).

| Slot | Name       | File                  |
| ---- | ---------- | --------------------- |
| 001  | DeepBowl   | `047-DeepBowl.zptc`   |
| 002  | DeepNoHit  | `002-DeepNoHit.zptc`  |
| 003  | DeepNoHitA | `049-DeepNoHitA.zptc` |
| 004  | DeepNoHitB | `004-DeepNoHitB.zptc` |
| 005  | DeepCompC  | `050-DeepCompC.zptc`  |
| 006  | DeepCompD  | `006-DeepCompD.zptc`  |
| 007  | DeepGateF  | `007-DeepGateF.zptc`  |
| 008  | DeepGateG  | `035-DeepGateG.zptc`  |
| 009  | DeepGateG2 | `009-DeepGateG2.zptc` |
| 010  | SingBowl   | `048-SingBowl.zptc`   |
| 011  | DeepSlow25 | `011-DeepSlow25.zptc` |
| 012  | DeepSlow45 | `012-DeepSlow45.zptc` |
| 013  | DeepSea    | `013-DeepSea.zptc`    |
| 014  | RevSwell   | `014-RevSwell.zptc`   |
| 015  | MonkChoir  | `015-MonkChoir.zptc`  |
| 016  | Shimmer    | `016-Shimmer.zptc`    |
| 017  | RingBells  | `017-RingBells.zptc`  |
| 018  | EndlessDrn | `018-EndlessDrn.zptc` |
| 019  | SynthBowl  | `019-SynthBowl.zptc`  |
| 020  | SliceBowl  | `020-SliceBowl.zptc`  |
| 021  | Forest     | `021-Forest.zptc`     |
| 022  | Cave       | `022-Cave.zptc`       |
| 023  | Space      | `023-Space.zptc`      |
| 024  | Ocean      | `024-Ocean.zptc`      |
| 025  | Cathedral  | `025-Cathedral.zptc`  |
| 026  | Canyon     | `026-Canyon.zptc`     |
| 027  | Rainfall   | `027-Rainfall.zptc`   |
| 028  | Glacier    | `028-Glacier.zptc`    |
| 029  | Mountain   | `029-Mountain.zptc`   |
| 030  | Volcano    | `030-Volcano.zptc`    |
| 031  | PsyGate    | `031-PsyGate.zptc`    |
| 032  | DottedDly  | `032-DottedDly.zptc`  |
| 033  | SeqWah     | `033-SeqWah.zptc`     |
| 034  | Spiral     | `034-Spiral.zptc`     |
| 035  | AcidBowl   | `035-AcidBowl.zptc`   |
| 036  | Wormhole   | `036-Wormhole.zptc`   |
| 037  | AmbPad     | `037-AmbPad.zptc`     |
| 038  | OmDrone    | `038-OmDrone.zptc`    |
| 039  | Glitch     | `039-Glitch.zptc`     |
| 040  | Psybient   | `040-Psybient.zptc`   |
| 041  | Wonky      | `041-Wonky.zptc`      |
| 042  | HP Natural | `042-HP_Natural.zptc` |
| 043  | Phaser     | `043-Phaser.zptc`     |
| 044  | HP Shimmer | `044-HP_Shimmer.zptc` |
| 045  | Tp Cosmic  | (factory)             |
| 046  | HP Echo    | `046-HP_Echo.zptc`    |
| 047  | HP Pad     | `047-HP_Pad.zptc`     |
| 048  | HP Dreamy  | `048-HP_Dreamy.zptc`  |
| 049  | HP Deep    | `049-HP_Deep.zptc`    |
| 050  | HP Reverse | `050-HP_Reverse.zptc` |

## Earlier, 2026-12-05

The newest version of each slot as of 2026-12-05 at 22:19. Slots 011, 012, 014–020 and 046 were empty; the 29
slots not listed held factory patches.

| Slot | Name       | File                  |
| ---- | ---------- | --------------------- |
| 013  | SingTalk   | `013-SingTalk.zptc`   |
| 030  | Volcano    | `030-Volcano.zptc`    |
| 035  | DeepGateG  | `035-DeepGateG.zptc`  |
| 041  | Wonky      | `041-Wonky.zptc`      |
| 042  | Chorus     | `042-Chorus.zptc`     |
| 043  | Phaser     | `043-Phaser.zptc`     |
| 044  | Pre-amp    | `044-Pre-amp.zptc`    |
| 047  | DeepBowl   | `047-DeepBowl.zptc`   |
| 048  | SingBowl   | `048-SingBowl.zptc`   |
| 049  | DeepNoHitA | `049-DeepNoHitA.zptc` |
| 050  | DeepCompC  | `050-DeepCompC.zptc`  |

## Backups

None of this is in git.

`../backup/pedal-20261215/` has the pedal's flash behind the firmware as read on 2026-12-15
(`flash-0c0000-400000.bin`: settings, patches, file system) and every patch record found in it (`patches/*.ptcf`,
superseded ones included).

`../backup/pedal-20261205/` keeps what exists nowhere else from the pedal on 2026-12-05.

| Path           | Contents                                                                                                                                                                                                                                                             |
| -------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `patches/`     | Patches no longer in their slot: AG Aerial, AG SlowTR, AG 12 Str, AG Delay, AG HardCMP, AG 80s Cho, AG Radio, AG Phase, AG DlyVerb, AG Looper (011–020), EVn Dist (030), an earlier SingTalk (013), DeepCompD and DeepGateF (035), DeepNoHit (049), DeepNoHitB (050) |
| `drums/`       | The 37 drum samples (`.raw`) the rhythm function plays                                                                                                                                                                                                               |
| `FLST_SEQ.ZT2` | The effect list as it was on the pedal                                                                                                                                                                                                                               |
| `GUARDZDL.ZT2` | A list of effect names, probably effects the pedal blocks (unconfirmed)                                                                                                                                                                                              |
| `G_OUT_EQ.BDL` | Probably an output EQ, not decoded                                                                                                                                                                                                                                   |
