# Patches

Patches (`.zptc`) for the Zoom A1 FOUR (50 patch slots). A patch is a chain of effects with their settings; the
effects themselves are in `../effects/`.

Each patch file is named `<slot>-<name>.zptc`. The name is the one stored inside the file (10 characters at byte
0x1A, after the `PTCF` header). Spaces became `_`, and characters that don't belong in a filename were dropped
(`Vn N'sWah` → `Vn_NsWah`). Empty slots have no file.

## Patches

The newest version of each slot, as of 2026-12-05 at 22:19. Slots 011, 012, 014–020 and 046 are empty.

| Slot | Name       | File                  |
| ---- | ---------- | --------------------- |
| 001  | AG D-28    | `001-AG_D-28.zptc`    |
| 002  | AG J-45    | `002-AG_J-45.zptc`    |
| 003  | AG ECunplg | `003-AG_ECunplg.zptc` |
| 004  | AG Blues   | `004-AG_Blues.zptc`   |
| 005  | AG Country | `005-AG_Country.zptc` |
| 006  | AG S-Jumbo | `006-AG_S-Jumbo.zptc` |
| 007  | AG Vintage | `007-AG_Vintage.zptc` |
| 008  | AG Singer  | `008-AG_Singer.zptc`  |
| 009  | AG NYLON   | `009-AG_NYLON.zptc`   |
| 010  | AG Reso    | `010-AG_Reso.zptc`    |
| 013  | SingTalk   | `013-SingTalk.zptc`   |
| 021  | Hm Juke    | `021-Hm_Juke.zptc`    |
| 022  | Hm FuncHrp | `022-Hm_FuncHrp.zptc` |
| 023  | Hm StevieW | `023-Hm_StevieW.zptc` |
| 024  | Hm Vintage | `024-Hm_Vintage.zptc` |
| 025  | Hm Modern  | `025-Hm_Modern.zptc`  |
| 026  | Vn LiveJam | `026-Vn_LiveJam.zptc` |
| 027  | Vn Orchest | `027-Vn_Orchest.zptc` |
| 028  | Vn N'sWah  | `028-Vn_NsWah.zptc`   |
| 029  | EVn Acoust | `029-EVn_Acoust.zptc` |
| 030  | Volcano    | `030-Volcano.zptc`    |
| 031  | Tp B.Bros  | `031-Tp_B.Bros.zptc`  |
| 032  | Tp T.Brass | `032-Tp_T.Brass.zptc` |
| 033  | Tp Breath  | `033-Tp_Breath.zptc`  |
| 034  | Tp Gagaku  | `034-Tp_Gagaku.zptc`  |
| 035  | DeepGateG  | `035-DeepGateG.zptc`  |
| 036  | Sax San-B  | `036-Sax_San-B.zptc`  |
| 037  | Sax forAll | `037-Sax_forAll.zptc` |
| 038  | Sax Glowl  | `038-Sax_Glowl.zptc`  |
| 039  | Sax MyLady | `039-Sax_MyLady.zptc` |
| 040  | Sax WF Wah | `040-Sax_WF_Wah.zptc` |
| 041  | Wonky      | `041-Wonky.zptc`      |
| 042  | Chorus     | `042-Chorus.zptc`     |
| 043  | Phaser     | `043-Phaser.zptc`     |
| 044  | Pre-amp    | `044-Pre-amp.zptc`    |
| 045  | Tp Cosmic  | `045-Tp_Cosmic.zptc`  |
| 047  | DeepBowl   | `047-DeepBowl.zptc`   |
| 048  | SingBowl   | `048-SingBowl.zptc`   |
| 049  | DeepNoHitA | `049-DeepNoHitA.zptc` |
| 050  | DeepCompC  | `050-DeepCompC.zptc`  |

## Backups

`../backup/pedal-20261205/` keeps what exists nowhere else from the pedal on 2026-12-05. The top-level `.gitignore`
excludes `../backup/`.

| Path           | Contents                                                                                                                                                                                                                                                             |
| -------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `patches/`     | Patches no longer in their slot: AG Aerial, AG SlowTR, AG 12 Str, AG Delay, AG HardCMP, AG 80s Cho, AG Radio, AG Phase, AG DlyVerb, AG Looper (011–020), EVn Dist (030), an earlier SingTalk (013), DeepCompD and DeepGateF (035), DeepNoHit (049), DeepNoHitB (050) |
| `drums/`       | The 37 drum samples (`.raw`) the rhythm function plays                                                                                                                                                                                                               |
| `FLST_SEQ.ZT2` | The effect list as it was on the pedal                                                                                                                                                                                                                               |
| `GUARDZDL.ZT2` | A list of effect names, probably effects the pedal blocks (unconfirmed)                                                                                                                                                                                              |
| `G_OUT_EQ.BDL` | Probably an output EQ, not decoded                                                                                                                                                                                                                                   |
