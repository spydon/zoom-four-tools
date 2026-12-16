/*
 * A pitch shifter with feedback and a ring modulator that are always there, and the choice of what each
 * knob of the OUTPUT screen sets: the glue between the firmware and shift.c and ring.c.
 *
 * output_knob() runs in the UI task when a knob is turned on the OUTPUT screen: the steps go to what the
 * knob was given in the menu (menu.c), one of the firmware's own four parameters or one of the three
 * settings here. And the audio interrupt fetches audio_context() before each effect slot: before the first
 * one, the block in audio_buffer is the input, the same in left and right, and that is what gets worked on.
 */
#include "zoom.h"
#include "knobs.h"
#include "shift.h"
#include "ring.h"

_Static_assert(PITCH_RANGE >= 1 && PITCH_RANGE <= SHIFT_RANGE, "PITCH_RANGE is 1 to 24");

void stock_output_knob(struct ui_event *ev);
void *stock_audio_context(void);

/* What each knob sets. Like every variable of a mod, this is back to its first value at power-on. */
unsigned char knob_function[KNOBS] = { KNOB_PIT, KNOB_FBK, KNOB_RM, KNOB_VOL };

static struct shift shifter;
static struct ring ringer;

/* written by the UI task, read by the audio interrupt */
static volatile int semitones; /* -PITCH_RANGE..PITCH_RANGE */
static volatile int feedback;  /* -50..50 */
static volatile int ring;      /* -50..50 */

/* the firmware's parameter (its number in output_params) behind a function, or -1 for the mod's own */
static int parameter(int function)
{
    switch (function) {
    case KNOB_LO:
        return 0;
    case KNOB_MID:
        return 1;
    case KNOB_HI:
        return 2;
    case KNOB_VOL:
        return 3;
    }
    return -1;
}

static int turned(int value, int steps, int limit)
{
    value += steps;
    if (value > limit)
        value = limit;
    if (value < -limit)
        value = -limit;
    return value;
}

void knobs_output_knob(struct ui_event *ev)
{
    unsigned knob = ev->code - EV_KNOB;
    struct ui_event as = *ev;

    if (knob >= KNOBS) {
        stock_output_knob(ev);
        return;
    }
    switch (knob_function[knob]) {
    case KNOB_PIT:
        semitones = turned(semitones, ev->value, PITCH_RANGE);
        break;
    case KNOB_FBK:
        feedback = turned(feedback, ev->value, SHIFT_FEEDBACK);
        break;
    case KNOB_RM:
        ring = turned(ring, ev->value, RING_RANGE);
        break;
    default: /* the firmware's own: it goes by the knob's number */
        as.code = EV_KNOB + parameter(knob_function[knob]);
        stock_output_knob(&as);
    }
}

/* The number the OUTPUT screen shows: -50..50, Pit in semitones, Vol 0..120. */
int knob_value(int function)
{
    switch (function) {
    case KNOB_PIT:
        return semitones;
    case KNOB_FBK:
        return feedback;
    case KNOB_RM:
        return ring;
    case KNOB_VOL:
        return output_params[3].get();
    }
    return output_params[parameter(function)].get() - 50;
}

/* Where the knob in the picture points: 0..100 with 50 in the middle; Vol 0..120. */
int knob_dial(int function)
{
    if (function == KNOB_VOL)
        return knob_value(function);
    if (function == KNOB_PIT)
        return 50 + semitones * 50 / PITCH_RANGE;
    return 50 + knob_value(function);
}

void *pitch_audio_context(void *slot)
{
    if (slot == (void *)effect_slots) {
        int i;

        shift_block(&shifter, audio_buffer, AUDIO_FRAMES, semitones, feedback);
        ring_block(&ringer, audio_buffer, AUDIO_FRAMES, ring);
        for (i = 0; i < AUDIO_FRAMES; i++)
            audio_buffer[AUDIO_FRAMES + i] = audio_buffer[i];
    }
    return stock_audio_context();
}
