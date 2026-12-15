/* A pitch shifter with feedback for one channel, a block at a time. Nothing in it depends on the
   firmware. Samples are floats with full scale at 1. */
#ifndef SHIFT_H
#define SHIFT_H

#define SHIFT_LINE 4096      /* samples kept for the shifter: a power of two, more than the window */
#define SHIFT_WINDOW 2048    /* length of a splice: 46 ms at 44.1 kHz */
#define SHIFT_RANGE 24       /* semitones, up and down: two octaves */
#define SHIFT_ECHO 8192      /* samples from one repeat to the next: a power of two, 186 ms */
#define SHIFT_FEEDBACK 50    /* feedback is set in steps: -50..50 */

struct shift {
    float line[SHIFT_LINE];  /* what goes into the shifter: the input and the feedback */
    float echo[SHIFT_ECHO];  /* what came out of it */
    unsigned at;             /* where the next sample goes in line */
    unsigned echo_at;        /* and in echo */
    float phase;             /* 0..1: how far the first tap is through its window */
};

/* Shifts `frames` samples in place by `semitones` (-24..24) and adds what came out 186 ms ago to the
   shifter's input, times `feedback` / 51 (-50..50; negative: upside down): repeats, each one shifted
   once more. Call it for every block, also with 0 and 0: it then only records the signal. */
void shift_block(struct shift *s, float *samples, int frames, int semitones, int feedback);

#endif
