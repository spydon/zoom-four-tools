/* What a synthesizer has around its oscillators, for one channel, a block at a time: a sub oscillator, a
   drive, a wave folder, a chorus, a bit crusher and a filter. Nothing in it depends on the firmware.
   Samples are floats with full scale at 1. Every routine leaves the samples alone at its setting for off. */
#ifndef SYNTH_H
#define SYNTH_H

#include "shift.h"

#define SYNTH_LOUD 0.25f /* a loud note: where the drive clips, the folder folds and the filter is wide open */
#define SYNTH_CRUSH 16   /* settings of the bit crusher */
#define SYNTH_RATE 50    /* and of the sample rate reducer */
#define FILTER_OPEN 100  /* cutoff: 0..100, and at 100 there is no filter */

struct sub {
    float low1, low2; /* the played signal without its overtones */
    float peak;       /* how far that swings */
    float loud;       /* how loud the played signal is */
    float out;
    int armed, high;  /* the divider: it turns over at every second swing */
};

struct chorus {
    float phase; /* 0..1 */
};

struct crush {
    float phase, held;
};

struct filter {
    float low, band;
    float loud;      /* how loud the input is */
    float phase;     /* of the LFO, 0..1 */
    float held;      /* -1..1: the number drawn for this turn of the LFO */
    unsigned random;
};

/* Adds a square wave an octave below what `played` holds, as loud as that: level 1..100, 0 for none. */
void sub_block(struct sub *s, const float *played, float *samples, int frames, int level);

/* Amplifies up to 40 times (amount 1..100) what a soft limit then holds at a loud note's level. */
void drive_block(float *samples, int frames, int amount);

/* Amplifies up to 16 times (amount 1..100) and folds back what goes over a loud note's level. */
void fold_block(float *samples, int frames, int amount);

/* Adds two copies of what came out of the shifter 9 and 15 ms ago, their delays swinging by 3 ms:
   amount 1..100 is how loud. Needs shift_block() to have been called for this block. */
void chorus_block(struct chorus *c, const struct shift *s, float *samples, int frames, int amount);

/* Rounds the samples to steps (bits 1..SYNTH_CRUSH: each one 1.41 times coarser, up to a loud note's level)
   and keeps one in every so many (rate 1..SYNTH_RATE: each one 9 % fewer, down to 580 a second). */
void crush_block(struct crush *c, float *samples, int frames, int bits, int rate);

/* A low-pass filter of 12 dB an octave. cutoff 0..99: 30 Hz to 10 kHz; resonance 0..100: a peak at the
   cutoff of up to 25 times, and less of everything below it; envelope -50..50: how far a loud input moves
   the cutoff, up or down; lfo 1..50: a sine of 0.1 to 20 Hz moves it by two octaves each way, -1..-50: a
   new random place at that rate. What the resonance builds up stops at full scale. */
void filter_block(struct filter *f, float *samples, int frames, int cutoff, int resonance, int envelope, int lfo);

#endif
