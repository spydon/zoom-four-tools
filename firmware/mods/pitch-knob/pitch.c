/*
 * The OUTPUT screen's first knob as a pitch control: the glue between the firmware and the shifter in
 * shift.c.
 *
 * Three hooks. output_knob() runs in the UI task when a knob is turned on the OUTPUT screen: the first
 * knob's steps become semitones instead of a change of Lo. The screen's drawing code fetches the Lo value
 * and shows it less 50: it gets the semitones plus 50 (the picture of "Lo" next to it becomes "Pit" by a
 * patch in mod.toml). And the audio interrupt fetches audio_context()
 * before each effect slot: before the first one, the block in audio_buffer is the input, the same in
 * left and right, and that is what gets shifted.
 */
#include "zoom.h"
#include "shift.h"

_Static_assert(PITCH_RANGE >= 1 && PITCH_RANGE <= SHIFT_RANGE, "PITCH_RANGE is 1 to 24");

void stock_output_knob(struct ui_event *ev);
void *stock_audio_context(void);

static struct shift shifter;
static volatile int semitones; /* written by the UI task, read by the audio interrupt */

void pitch_output_knob(struct ui_event *ev)
{
    if (ev->code != EV_KNOB) {
        stock_output_knob(ev);
    } else {
        int to = semitones + ev->value;

        if (to > PITCH_RANGE)
            to = PITCH_RANGE;
        if (to < -PITCH_RANGE)
            to = -PITCH_RANGE;
        semitones = to;
    }
}

int pitch_output_value(void)
{
    return 50 + semitones;
}

void *pitch_audio_context(void *slot)
{
    if (slot == (void *)effect_slots) {
        int i;

        shift_block(&shifter, audio_buffer, AUDIO_FRAMES, semitones);
        for (i = 0; i < AUDIO_FRAMES; i++)
            audio_buffer[AUDIO_FRAMES + i] = audio_buffer[i];
    }
    return stock_audio_context();
}
