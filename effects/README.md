# Effects

Effects (`.zd2`) for the Zoom A1 FOUR: 163 in all. They are Zoom's, so the files are not in git; `SHA256SUMS`
identifies them. An effect is the program that makes a sound; a patch in
`../patches/` is a chain of effects with their settings, and only works if every effect it uses is installed.

Files are named `<NAME>_<version>.zd2` (`COMP_130.zd2` is version 1.30). Inside each file, the header starts with
`ZDLF`, the version is at byte 0x59, the display name at 0x64 and the category at 0x6F.

**On pedal** marks the 82 effects that were installed on the pedal on 2026-12-05 (copied from the
pedal itself). The other 81 came from an effect library and are not installed. The library
also had `AllZDL7_2.lst` and `ModelVersion7_2.lst`.

| Category               | Effects | On pedal |
| ---------------------- | ------- | -------- |
| Acoustic guitar models | 15      | 15       |
| Dynamics               | 16      | 5        |
| Filter                 | 44      | 25       |
| Drive                  | 3       | 3        |
| Amp                    | 2       | 2        |
| Cabinet                | 2       | 2        |
| Modulation             | 41      | 19       |
| SFX                    | 9       | 0        |
| Delay                  | 18      | 5        |
| Reverb                 | 13      | 6        |

## Acoustic guitar models

| Name      | Version | On pedal | File               |
| --------- | ------- | -------- | ------------------ |
| 12Strings | 1.00    | yes      | `MDL_12ST_100.zd2` |
| 314ce     | 1.00    | yes      | `MDL_314_100.zd2`  |
| Adamas    | 1.00    | yes      | `MDL_ADMS_100.zd2` |
| D-18      | 1.00    | yes      | `MDL_D18_100.zd2`  |
| D-28      | 1.00    | yes      | `MDL_D28_100.zd2`  |
| HumBird   | 1.00    | yes      | `MDL_HB_100.zd2`   |
| J-45      | 1.00    | yes      | `MDL_J45_100.zd2`  |
| LG-2      | 1.00    | yes      | `MDL_LG2_100.zd2`  |
| LL66      | 1.00    | yes      | `MDL_LL66_100.zd2` |
| Nylon     | 1.00    | yes      | `MDL_NYLN_100.zd2` |
| OO-21     | 1.00    | yes      | `MDL_OO21_100.zd2` |
| OOO-18    | 1.00    | yes      | `MDL_O318_100.zd2` |
| Resonator | 1.00    | yes      | `MDL_RESO_100.zd2` |
| SJ-200    | 1.00    | yes      | `MDL_SJ20_100.zd2` |
| UprightBa | 1.00    | yes      | `MDL_UPBS_100.zd2` |

## Dynamics

| Name      | Version | On pedal | File               |
| --------- | ------- | -------- | ------------------ |
| 160 Comp  | 1.40    |          | `160_COMP_140.zd2` |
| Adv.NR    | 1.00    | yes      | `ADVNR_100.zd2`    |
| BlackOpt  | 1.40    |          | `BLACKOPT_140.zd2` |
| Comp      | 1.30    | yes      | `COMP_130.zd2`     |
| DualComp  | 1.30    |          | `DUAL_CMP_130.zd2` |
| DYN Comp  | 1.40    |          | `DCOMP_140.zd2`    |
| Glam Comp | 1.30    |          | `GLAMCOMP_130.zd2` |
| GrayComp  | 1.40    |          | `GRAYCOMP_140.zd2` |
| LMT-76    | 1.50    |          | `LMT1176_150.zd2`  |
| MB Comp   | 1.40    |          | `MB_COMP_140.zd2`  |
| MuteSW    | 1.40    |          | `MUTESW_140.zd2`   |
| NoiseGate | 1.40    |          | `N_GATE_140.zd2`   |
| OptComp   | 1.40    | yes      | `OPTCOMP_140.zd2`  |
| RackComp  | 1.30    | yes      | `RACKCOMP_130.zd2` |
| SlowATTCK | 1.50    |          | `SLWATK_150.zd2`   |
| ZNR       | 1.40    | yes      | `ZNR_140.zd2`      |

## Filter

| Name      | Version | On pedal | File               |
| --------- | ------- | -------- | ------------------ |
| A-Filter  | 1.40    |          | `A_FILTER_140.zd2` |
| A.Vn GEQ  | 1.00    | yes      | `EQ_AVN_100.zd2`   |
| AG PU SEL | 1.00    | yes      | `AG_PUSL_100.zd2`  |
| Anti FB   | 1.00    | yes      | `ANTI_FB_100.zd2`  |
| AutoWah   | 1.30    | yes      | `AUTOWAH_130.zd2`  |
| BaDePiezo | 1.00    | yes      | `DPZ_BA_100.zd2`   |
| Baggs EQ  | 1.01    | yes      | `BAGGSEQ_101.zd2`  |
| Bass Cry  | 1.40    |          | `BA_CRY_140.zd2`   |
| BassA-Wah | 1.30    | yes      | `B_ATWAH_130.zd2`  |
| BassGEQ   | 1.10    | yes      | `BA_GEQ1U_110.zd2` |
| BassPEQ   | 1.40    |          | `BA_PEQ_140.zd2`   |
| Bone EQ   | 1.01    | yes      | `BONE_EQ_101.zd2`  |
| Cry       | 1.40    |          | `CRY_140.zd2`      |
| E.Vn GEQ  | 1.00    | yes      | `EQ_EVN_100.zd2`   |
| EnvFilter | 1.30    |          | `ENV_FLTR_130.zd2` |
| Exciter   | 1.40    | yes      | `EXCITER_140.zd2`  |
| Fish EQ   | 1.00    | yes      | `FISH_EQ_100.zd2`  |
| Gt GEQ    | 1.20    |          | `GT_GEQ1U_120.zd2` |
| Gt GEQ 7  | 1.10    | yes      | `GTGEQ71U_110.zd2` |
| High EQ   | 1.30    |          | `HIGH_EQ_130.zd2`  |
| Hm A.Wah  | 1.00    | yes      | `AWAH_HM_100.zd2`  |
| Hm Bullet | 1.00    | yes      | `B_MIC_100.zd2`    |
| Hm GEQ    | 1.00    | yes      | `EQ_HARM_100.zd2`  |
| Hm Preamp | 1.00    | yes      | `HARM_PRE_100.zd2` |
| LFO FLTR  | 1.40    |          | `LFO_FLTR_140.zd2` |
| Low EQ    | 1.40    |          | `LOW_EQ_140.zd2`   |
| LowPassFL | 1.40    |          | `LOWPASSF_140.zd2` |
| ParaEQ    | 1.40    |          | `PARAEQ_140.zd2`   |
| ParaEQx2  | 1.00    | yes      | `PARAEQ2_100.zd2`  |
| Resonance | 1.40    |          | `RESONANC_140.zd2` |
| RndmFLTR  | 1.40    |          | `RNDMFLTR_140.zd2` |
| Sax A.Wah | 1.00    | yes      | `AWAH_SAX_100.zd2` |
| Sax GEQ   | 1.00    | yes      | `EQ_SAX_100.zd2`   |
| SaxAtkFlt | 1.00    | yes      | `ATK_FLT_100.zd2`  |
| SeqFLTR   | 1.50    |          | `SEQFLTR_150.zd2`  |
| Splitter  | 1.40    |          | `SPLITTER_140.zd2` |
| St Ba GEQ | 1.10    |          | `STBGEQ1U_110.zd2` |
| St Gt GEQ | 1.20    |          | `STGTGE1U_120.zd2` |
| Step      | 1.40    |          | `STEP_140.zd2`     |
| Tp A.Wah  | 1.00    | yes      | `AWAH_TP_100.zd2`  |
| Tp GEQ    | 1.00    | yes      | `EQ_TP_100.zd2`    |
| Vn A.Wah  | 1.00    | yes      | `AWAH_VN_100.zd2`  |
| VnDePiezo | 1.00    | yes      | `PZPREVN_100.zd2`  |
| Z Tron    | 1.30    |          | `Z_TRON_130.zd2`   |

## Drive

| Name     | Version | On pedal | File               |
| -------- | ------- | -------- | ------------------ |
| RC Boost | 1.40    | yes      | `RCBOOST_140.zd2`  |
| TS Drive | 1.30    | yes      | `TS_DRIVE_130.zd2` |
| Vn DIST  | 1.00    | yes      | `DIST_VN_100.zd2`  |

## Amp

| Name     | Version | On pedal | File               |
| -------- | ------- | -------- | ------------------ |
| FD B-MAN | 1.10    | yes      | `FDBMAN1U_110.zd2` |
| FD DLXR  | 1.10    | yes      | `FDDLXR1U_110.zd2` |

## Cabinet

| Name      | Version | On pedal | File               |
| --------- | ------- | -------- | ------------------ |
| FD-B4x10  | 1.30    | yes      | `FDB4X10_130.zd2`  |
| FD-DX1x12 | 1.30    | yes      | `FDDX1X12_130.zd2` |

## Modulation

| Name      | Version | On pedal | File               |
| --------- | ------- | -------- | ------------------ |
| AG Chorus | 1.00    | yes      | `AC_TRCHO_100.zd2` |
| AG Detune | 1.00    | yes      | `ACDETUNE_100.zd2` |
| AnalogCho | 1.40    |          | `ANA234CH_140.zd2` |
| Ba Detune | 1.30    | yes      | `B_DETUNE_130.zd2` |
| Ba Octave | 1.40    |          | `B_OCTAVE_140.zd2` |
| BaMnPitch | 1.40    |          | `B_PITCH_140.zd2`  |
| BassPhase | 1.40    |          | `BASS_PHA_140.zd2` |
| BassStCho | 1.40    |          | `B_ST_CHO_140.zd2` |
| BaVinFLNG | 1.40    |          | `B_VFLNG_140.zd2`  |
| BendCho   | 1.40    |          | `BENDCHO_140.zd2`  |
| Chorus    | 1.40    | yes      | `CHORUS_140.zd2`   |
| CloneCho  | 1.40    |          | `CLONECHO_140.zd2` |
| CoronaTri | 1.10    |          | `CRNTRI3S_110.zd2` |
| Detune    | 1.40    |          | `DETUNE_140.zd2`   |
| DualPitch | 1.00    | yes      | `DUALPIT_100.zd2`  |
| Duo Phase | 1.20    |          | `DUOPHA1U_120.zd2` |
| Ensemble  | 1.00    | yes      | `ENSEMBLE_100.zd2` |
| EnvPhaser | 1.00    | yes      | `ENVPHA_100.zd2`   |
| Hm Chorus | 1.00    | yes      | `CHOHM_100.zd2`    |
| HPS       | 1.50    |          | `HPS_150.zd2`      |
| MonoPitch | 1.40    |          | `MONOPITC_140.zd2` |
| Octave    | 1.40    |          | `OCTAVE_140.zd2`   |
| Phaser    | 1.40    | yes      | `PHASER_140.zd2`   |
| PitchSHFT | 1.40    | yes      | `PITCHSHF_140.zd2` |
| PolyOctDw | 1.00    | yes      | `POCT_DWN_100.zd2` |
| PolyOctUp | 1.00    | yes      | `POCT_UP_100.zd2`  |
| RingMod   | 1.40    |          | `RINGMOD_140.zd2`  |
| RndPhaser | 1.00    | yes      | `RNDMPHA_100.zd2`  |
| Sax Growl | 1.00    | yes      | `GROWL_100.zd2`    |
| SaxChorus | 1.00    | yes      | `CHOSAX_100.zd2`   |
| Slicer    | 1.40    |          | `SLICER_140.zd2`   |
| StereoCho | 1.40    |          | `STEREOCH_140.zd2` |
| StonePha  | 1.50    |          | `STONEPHA_150.zd2` |
| SuperCho  | 1.70    |          | `SUPERCHO_170.zd2` |
| TheVibe   | 1.50    |          | `THEVIBE_150.zd2`  |
| Tp Chorus | 1.00    | yes      | `CHOTP_100.zd2`    |
| Tremolo   | 1.40    | yes      | `TREMOLO_140.zd2`  |
| Vibrato   | 1.40    |          | `VIBRATO_140.zd2`  |
| VinFLNGR  | 1.30    | yes      | `VINFLNGR_130.zd2` |
| Vn Chorus | 1.00    | yes      | `CHOVN_100.zd2`    |
| WarpPhase | 1.40    |          | `WRPPHASE_140.zd2` |

## SFX

| Name     | Version | On pedal | File               |
| -------- | ------- | -------- | ------------------ |
| AutoPan  | 1.40    |          | `AUTOPAN_140.zd2`  |
| Bomber   | 1.70    |          | `BOMBER_170.zd2`   |
| Defret   | 1.40    |          | `DEFRET_140.zd2`   |
| HotSpice | 1.30    |          | `HOTSPICE_130.zd2` |
| LoopRoll | 1.10    |          | `LPROLL3S_110.zd2` |
| PH+Dist  | 1.40    |          | `PH_DIST_140.zd2`  |
| StdSyn   | 1.30    |          | `STDSYN_130.zd2`   |
| SynTlk   | 1.30    |          | `SYNTLK_130.zd2`   |
| Z-Syn    | 1.10    |          | `Z_SYN_1U_110.zd2` |

## Delay

| Name      | Version | On pedal | File               |
| --------- | ------- | -------- | ------------------ |
| A-Pan DLY | 1.20    |          | `APANDL3S_120.zd2` |
| Ac TpEcho | 1.00    | yes      | `AC_TPECH_100.zd2` |
| AnalogDly | 1.10    | yes      | `ANDLY_3S_110.zd2` |
| Delay     | 1.10    | yes      | `DELAY_3S_110.zd2` |
| Dual DLY  | 1.20    |          | `DUALDL3S_120.zd2` |
| FilterDly | 1.40    |          | `FLTRDLY_140.zd2`  |
| ICE Delay | 1.10    |          | `ICEDLY3S_110.zd2` |
| ModDelay  | 1.40    |          | `MODDELAY_140.zd2` |
| P-P Delay | 1.10    | yes      | `PPDLY_3S_110.zd2` |
| PercusDly | 1.00    | yes      | `PERCDLY_100.zd2`  |
| PhaseDly  | 1.20    |          | `PHASDL1U_120.zd2` |
| Pitch DLY | 1.10    |          | `PTCHDL3S_110.zd2` |
| ReverseDL | 1.10    |          | `RVRSDL3S_110.zd2` |
| SlapBackD | 1.10    |          | `SLPBKD3S_110.zd2` |
| SlwAtkDly | 1.10    |          | `SLATDL3S_110.zd2` |
| SoftEcho  | 1.10    |          | `SOFTEC3S_110.zd2` |
| TapeEcho  | 1.50    |          | `TAPEECHO_150.zd2` |
| TapeEcho3 | 1.20    |          | `TPEC3_3S_120.zd2` |

## Reverb

| Name      | Version | On pedal | File               |
| --------- | ------- | -------- | ------------------ |
| Air       | 1.50    |          | `AIR_150.zd2`      |
| Chamber   | 1.40    |          | `CHAMBER_140.zd2`  |
| Church    | 1.40    |          | `CHURCH_140.zd2`   |
| DryPlate  | 1.00    | yes      | `DRYPLATE_100.zd2` |
| EarlyRef  | 1.30    | yes      | `EARLYREF_130.zd2` |
| FD Spring | 1.40    |          | `FDSPRING_140.zd2` |
| GateRev   | 1.40    |          | `GATE_REV_140.zd2` |
| Hall      | 1.40    | yes      | `HALL_140.zd2`     |
| HD Hall   | 1.50    |          | `HD_HALL_150.zd2`  |
| ModReverb | 1.00    | yes      | `MOD_REV_100.zd2`  |
| Plate     | 1.40    | yes      | `PLATEREV_140.zd2` |
| Room      | 1.40    | yes      | `ROOM_140.zd2`     |
| Spring    | 1.50    |          | `SPRING_150.zd2`   |
