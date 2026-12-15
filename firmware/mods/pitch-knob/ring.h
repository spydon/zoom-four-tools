/* A ring modulator for one channel, a block at a time. Nothing in it depends on the firmware. */
#ifndef RING_H
#define RING_H

#define RING_RANGE 50 /* settings: -50..50 */

struct ring {
    float phase; /* -1..1: one period of the carrier */
};

/* Multiplies `frames` samples in place by a carrier. `setting` 1..50 is a sine from 1 Hz to 2 kHz, each
   step 17 % higher; -1..-50 the same frequencies as a square wave; 0 leaves the samples alone. */
void ring_block(struct ring *r, float *samples, int frames, int setting);

#endif
