/*
 * A pitch shifter, a ring modulator and the parts of a synthesizer that are always there, and the choice of
 * what each knob of the OUTPUT screen sets: the glue between the firmware and shift.c, ring.c and synth.c.
 *
 * output_knob() runs in the UI task when a knob is turned on the OUTPUT screen: the steps go to what the
 * knob was given in the menu (menu.c), one of the firmware's own four parameters or one of the settings
 * here. And the audio interrupt fetches audio_context() before each effect slot: before the first one, the
 * block in audio_buffer is the input, the same in left and right, and that is what gets worked on.
 */
#include "zoom.h"
#include "knobs.h"
#include "shift.h"
#include "ring.h"
#include "synth.h"

_Static_assert(PITCH_RANGE >= 1 && PITCH_RANGE <= SHIFT_RANGE, "PITCH_RANGE is 1 to 24");

void stock_output_knob(struct ui_event *ev);
void *stock_audio_context(void);

/* What each knob sets. Like every variable of a mod, this is back to its first value at power-on. */
unsigned char knob_function[KNOBS] = { KNOB_PIT, KNOB_FBK, KNOB_RM, KNOB_VOL };

/* The mod's settings: from, to, and what a step is on the dial's 0..100, times 256. */
#define RANGE(low, high) { low, high, 25600 / ((high) - (low)) }
static const struct {
    signed char low, high;
    unsigned short dial;
} range[KNOB_FUNCTIONS] = {
    [KNOB_PIT] = RANGE(-PITCH_RANGE, PITCH_RANGE),
    [KNOB_FBK] = RANGE(-SHIFT_FEEDBACK, SHIFT_FEEDBACK),
    [KNOB_RM] = RANGE(-RING_RANGE, RING_RANGE),
    [KNOB_SUB] = RANGE(0, 100),
    [KNOB_DRV] = RANGE(0, 100),
    [KNOB_FLD] = RANGE(0, 100),
    [KNOB_CHO] = RANGE(0, 100),
    [KNOB_BIT] = RANGE(0, SYNTH_CRUSH),
    [KNOB_DEC] = RANGE(0, SYNTH_RATE),
    [KNOB_CUT] = RANGE(0, FILTER_OPEN),
    [KNOB_RES] = RANGE(0, 100),
    [KNOB_ENV] = RANGE(-50, 50),
    [KNOB_LFO] = RANGE(-50, 50),
};

/* Written by the UI task, read by the audio interrupt. All start where they do nothing. */
static volatile int setting[KNOB_FUNCTIONS] = { [KNOB_CUT] = FILTER_OPEN };

static struct shift shifter;
static struct ring ringer;
static struct sub sub;
static struct chorus chorus;
static struct crush crush;
static struct filter filter;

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

void knobs_output_knob(struct ui_event *ev)
{
    unsigned knob = ev->code - EV_KNOB;
    struct ui_event as = *ev;
    int function, value;

    if (knob >= KNOBS) {
        stock_output_knob(ev);
        return;
    }
    function = knob_function[knob];
    if (parameter(function) >= 0) { /* the firmware's own: it goes by the knob's number */
        as.code = EV_KNOB + parameter(function);
        stock_output_knob(&as);
        return;
    }
    value = setting[function] + ev->value;
    if (value < range[function].low)
        value = range[function].low;
    if (value > range[function].high)
        value = range[function].high;
    setting[function] = value;
}

/* The number the OUTPUT screen shows: the equaliser's -50..50, Vol 0..120, the mod's as they are set. */
int knob_value(int function)
{
    int own = parameter(function);

    if (own < 0)
        return setting[function];
    return function == KNOB_VOL ? output_params[own].get() : output_params[own].get() - 50;
}

/* Where the knob in the picture points: 0..100 from one end to the other; Vol 0..120. */
int knob_dial(int function)
{
    int own = parameter(function);

    if (own >= 0)
        return output_params[own].get();
    return ((setting[function] - range[function].low) * range[function].dial + 128) >> 8;
}

void *pitch_audio_context(void *slot)
{
    if (slot == (void *)effect_slots) {
        float played[AUDIO_FRAMES];
        float *samples = audio_buffer;
        int i;

        for (i = 0; i < AUDIO_FRAMES; i++)
            played[i] = samples[i];
        drive_block(samples, AUDIO_FRAMES, setting[KNOB_DRV]);
        fold_block(samples, AUDIO_FRAMES, setting[KNOB_FLD]);
        sub_block(&sub, played, samples, AUDIO_FRAMES, setting[KNOB_SUB]);
        shift_block(&shifter, samples, AUDIO_FRAMES, setting[KNOB_PIT], setting[KNOB_FBK]);
        chorus_block(&chorus, &shifter, samples, AUDIO_FRAMES, setting[KNOB_CHO]);
        ring_block(&ringer, samples, AUDIO_FRAMES, setting[KNOB_RM]);
        crush_block(&crush, samples, AUDIO_FRAMES, setting[KNOB_BIT], setting[KNOB_DEC]);
        filter_block(&filter, samples, AUDIO_FRAMES, setting[KNOB_CUT], setting[KNOB_RES], setting[KNOB_ENV],
                     setting[KNOB_LFO]);
        for (i = 0; i < AUDIO_FRAMES; i++)
            samples[AUDIO_FRAMES + i] = samples[i];
    }
    return stock_audio_context();
}
