/*
 * The OUTPUT screen's first three knobs as a pitch shifter with feedback and a ring modulator: the glue
 * between the firmware and shift.c and ring.c.
 *
 * output_knob() runs in the UI task when a knob is turned on the OUTPUT screen: the first three knobs'
 * steps go to the settings here instead of Lo, MID and Hi. The screen's drawing code fetches those three
 * values and shows each less 50: it gets the settings plus 50 (the pictures of the names next to them
 * are changed by patches in mod.toml). And the audio interrupt fetches audio_context() before each effect
 * slot: before the first one, the block in audio_buffer is the input, the same in left and right, and that
 * is what gets worked on.
 */
#include "zoom.h"
#include "shift.h"
#include "ring.h"

_Static_assert(PITCH_RANGE >= 1 && PITCH_RANGE <= SHIFT_RANGE, "PITCH_RANGE is 1 to 24");

void stock_output_knob(struct ui_event *ev);
void *stock_audio_context(void);

static struct shift shifter;
static struct ring ringer;

/* written by the UI task, read by the audio interrupt */
static volatile int semitones; /* -PITCH_RANGE..PITCH_RANGE */
static volatile int feedback;  /* -50..50 */
static volatile int ring;      /* -50..50 */

static int turned(int value, int steps, int limit)
{
    value += steps;
    if (value > limit)
        value = limit;
    if (value < -limit)
        value = -limit;
    return value;
}

void pitch_output_knob(struct ui_event *ev)
{
    if (ev->code == EV_KNOB)
        semitones = turned(semitones, ev->value, PITCH_RANGE);
    else if (ev->code == EV_KNOB + 1)
        feedback = turned(feedback, ev->value, SHIFT_FEEDBACK);
    else if (ev->code == EV_KNOB + 2)
        ring = turned(ring, ev->value, RING_RANGE);
    else
        stock_output_knob(ev);
}

int pitch_output_value(void)
{
    return 50 + semitones;
}

int feedback_output_value(void)
{
    return 50 + feedback;
}

int ring_output_value(void)
{
    return 50 + ring;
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
