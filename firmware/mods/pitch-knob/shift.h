/* A pitch shifter for one channel, a block at a time. Nothing in it depends on the firmware. */
#ifndef SHIFT_H
#define SHIFT_H

#define SHIFT_LINE 4096      /* samples kept: a power of two, more than the window */
#define SHIFT_WINDOW 2048    /* length of a splice: 46 ms at 44.1 kHz */
#define SHIFT_RANGE 24       /* semitones, up and down: two octaves */

struct shift {
    float line[SHIFT_LINE];
    unsigned at;   /* where the next sample goes */
    float phase;   /* 0..1: how far the first tap is through its window */
};

/* Shifts `frames` samples in place by `semitones` (-24..24). Call it for every block, also with 0
   semitones: it then only records the signal, so that a later shift starts from real sound. */
void shift_block(struct shift *s, float *samples, int frames, int semitones);

#endif
