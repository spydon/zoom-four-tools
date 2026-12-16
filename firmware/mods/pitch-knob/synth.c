/*
 * The parts of a synthesizer that fit around a guitar: see synth.h. All of it is multiplying, adding and
 * comparing: no division and no library, so that it is cheap in the audio interrupt.
 */
#include "synth.h"

#define RATE 44100.0f

static inline float size_of(float x)
{
    return x < 0.0f ? -x : x;
}

static inline int within(int value, int low, int high)
{
    return value < low ? low : value > high ? high : value;
}

/* A limit that bends: x - x^3/3 up to 1, and 2/3 from there on. Small signals pass as they are. */
static inline float soften(float x)
{
    if (x > 1.0f)
        return 2.0f / 3.0f;
    if (x < -1.0f)
        return -2.0f / 3.0f;
    return x - x * x * x * (1.0f / 3.0f);
}

/* ---------------------------------------------------------------- sub oscillator */

#define SUB_LOW 0.0418f      /* a low-pass at 300 Hz, twice: the fundamental of a note is what is left */
#define SUB_LET_GO 0.9992f   /* the swing is forgotten in 30 ms, */
#define SUB_FADE 0.99977f    /* the loudness in 100 ms */
#define SUB_QUIET 0.002f     /* below this nothing is played */
#define SUB_ROUND 0.133f     /* the square's edges are rounded: a low-pass at 1 kHz */

void sub_block(struct sub *s, const float *played, float *samples, int frames, int level)
{
    float gain = (float)within(level, 0, 100) * (1.0f / 200.0f);
    int i;

    if (level <= 0)
        return;
    for (i = 0; i < frames; i++) {
        float in = played[i];
        float size = size_of(in);
        float low, edge, target;

        s->low1 += SUB_LOW * (in - s->low1);
        s->low2 += SUB_LOW * (s->low1 - s->low2);
        low = s->low2;
        s->peak = size_of(low) > s->peak ? size_of(low) : s->peak * SUB_LET_GO;
        s->loud = size > s->loud ? s->loud + 0.01f * (size - s->loud) : s->loud * SUB_FADE;

        /* once up through 0.4 of the swing and once down through it is one period: a ripple does not count */
        edge = 0.4f * s->peak;
        if (low > edge) {
            if (s->armed) {
                s->high ^= 1;
                s->armed = 0;
            }
        } else if (low < -edge) {
            s->armed = 1;
        }
        target = s->loud < SUB_QUIET ? 0.0f : s->high ? s->loud : -s->loud;
        s->out += SUB_ROUND * (target - s->out);
        samples[i] += gain * s->out;
    }
}

/* ---------------------------------------------------------------- drive and wave folder */

void drive_block(float *samples, int frames, int amount)
{
    float gain, level;
    int i;

    if (amount <= 0)
        return;
    amount = within(amount, 0, 100);
    gain = (1.0f + 0.39f * (float)amount) * (1.0f / SYNTH_LOUD);
    level = (1.0f - 0.005f * (float)amount) * SYNTH_LOUD; /* less, as it gets louder by being squashed */
    for (i = 0; i < frames; i++)
        samples[i] = level * soften(gain * samples[i]);
}

void fold_block(float *samples, int frames, int amount)
{
    float gain;
    int i;

    if (amount <= 0)
        return;
    gain = (1.0f + 0.15f * (float)within(amount, 0, 100)) * (0.25f / SYNTH_LOUD);
    for (i = 0; i < frames; i++) {
        /* a triangle with a period of 4: up to 1 it is the signal itself, then it comes back down */
        float turn = gain * samples[i] + 0.25f;

        turn -= (float)(int)turn;
        if (turn < 0.0f)
            turn += 1.0f;
        samples[i] = SYNTH_LOUD * soften(1.0f - 4.0f * size_of(turn - 0.5f)); /* the corners rounded */
    }
}

/* ---------------------------------------------------------------- chorus */

#define CHORUS_NEAR (0.009f * RATE)
#define CHORUS_FAR (0.015f * RATE)
#define CHORUS_SWING (0.003f * RATE)
#define CHORUS_STEP (0.7f / RATE) /* 0.7 Hz: the copies are up to 15 cents off */

/* what the shifter put out `delay` samples before the sample it wrote at `at`, between two by a line */
static inline float heard(const struct shift *s, unsigned at, float delay)
{
    int whole = (int)delay;
    float part = delay - (float)whole;
    unsigned i = (at - (unsigned)whole) & (SHIFT_ECHO - 1);
    float newer = s->echo[i];
    float older = s->echo[(i - 1) & (SHIFT_ECHO - 1)];

    return newer + part * (older - newer);
}

/* -1..1 for a phase of 0..1 */
static inline float triangle(float phase)
{
    return phase < 0.5f ? 4.0f * phase - 1.0f : 3.0f - 4.0f * phase;
}

void chorus_block(struct chorus *c, const struct shift *s, float *samples, int frames, int amount)
{
    float phase = c->phase;
    float mix = (float)within(amount, 0, 100) * 0.006f;
    unsigned at = s->echo_at - (unsigned)frames; /* where this block's first sample went */
    int i;

    if (amount <= 0)
        return;
    for (i = 0; i < frames; i++) {
        float other = phase < 0.75f ? phase + 0.25f : phase - 0.75f;

        samples[i] += mix * (heard(s, at + i, CHORUS_NEAR + CHORUS_SWING * triangle(phase))
                             + heard(s, at + i, CHORUS_FAR + CHORUS_SWING * triangle(other)));
        phase += CHORUS_STEP;
        if (phase >= 1.0f)
            phase -= 1.0f;
    }
    c->phase = phase;
}

/* ---------------------------------------------------------------- bit crusher */

void crush_block(struct crush *c, float *samples, int frames, int bits, int rate)
{
    float step = SYNTH_LOUD / 256.0f, steps = 256.0f / SYNTH_LOUD, pace = 1.0f;
    int i;

    if (bits <= 0 && rate <= 0)
        return;
    for (i = within(bits, 0, SYNTH_CRUSH); i > 0; i--) {
        step *= 1.414213562f;
        steps *= 0.707106781f;
    }
    for (i = within(rate, 0, SYNTH_RATE); i > 0; i--)
        pace *= 0.917004043f; /* 2^(-1/8) */
    for (i = 0; i < frames; i++) {
        float in = samples[i];

        if (rate > 0) {
            c->phase += pace;
            if (c->phase >= 1.0f) {
                c->phase -= 1.0f;
                c->held = in;
            }
            in = c->held;
        }
        if (bits > 0)
            in = step * (float)(int)(in * steps + (in < 0.0f ? -0.5f : 0.5f));
        samples[i] = in;
    }
}

/* ---------------------------------------------------------------- filter */

#define FILTER_OCTAVES 8.5f                       /* from the lowest cutoff to the highest */
#define FILTER_LOWEST (3.14159265f * 30.0f / (2.0f * RATE)) /* 30 Hz, as an angle a pass: it runs twice a sample */
#define FILTER_SWING 24.0f                        /* how far the LFO moves the cutoff: two octaves */
#define LFO_SLOWEST (0.1f / RATE)

void filter_block(struct filter *f, float *samples, int frames, int cutoff, int resonance, int envelope, int lfo)
{
    float low = f->low, band = f->band, loud = f->loud;
    float place, octave, part, turn, damp, drive;
    int whole, i;

    cutoff = within(cutoff, 0, FILTER_OPEN);
    resonance = within(resonance, 0, 100);
    envelope = within(envelope, -50, 50);
    lfo = within(lfo, -50, 50);
    if (cutoff == FILTER_OPEN && envelope == 0 && lfo == 0)
        return;

    /* where the cutoff is for this block, in the knob's steps */
    place = (float)cutoff;
    if (lfo != 0) {
        float step = LFO_SLOWEST * (float)frames;

        for (i = lfo < 0 ? -lfo : lfo; i > 1; i--)
            step *= 1.114189f; /* 200^(1/49) */
        f->phase += step;
        if (f->phase >= 1.0f) {
            f->phase -= 1.0f;
            f->random = f->random * 1664525u + 1013904223u;
            f->held = (float)(int)(f->random >> 16) * (1.0f / 32768.0f) - 1.0f;
        }
        if (lfo > 0) { /* a sine from two parabolas */
            float at = 2.0f * f->phase - 1.0f;

            place += FILTER_SWING * 4.0f * at * (1.0f - size_of(at));
        } else {
            place += FILTER_SWING * f->held;
        }
    }
    if (envelope != 0)
        place += (float)(2 * envelope) * (loud > SYNTH_LOUD ? 1.0f : loud * (1.0f / SYNTH_LOUD));
    if (place < 0.0f)
        place = 0.0f;
    if (place > (float)FILTER_OPEN)
        place = (float)FILTER_OPEN;

    /* 2 sin(pi f / (2 * 44100)), with f = 30 Hz * 2^octave */
    octave = place * (FILTER_OCTAVES / (float)FILTER_OPEN);
    whole = (int)octave;
    part = octave - (float)whole;
    turn = FILTER_LOWEST * (float)(1 << whole) * (1.0f + part * (0.6565f + 0.3435f * part));
    turn = 2.0f * turn - turn * turn * turn * (1.0f / 3.0f);
    part = 1.0f - (float)resonance * 0.01f;
    damp = 0.04f + 1.374f * part * part;      /* 1 / Q, for a Q from 0.7 to 25 */
    drive = 1.0f - 0.006f * (float)resonance; /* the more peak, the less goes in */

    for (i = 0; i < frames; i++) {
        float in = samples[i];
        float size = size_of(in);

        loud += (size > loud ? 0.01f : 0.0003f) * (size - loud); /* up in 2 ms, down in 75 */
        in *= drive;
        /* a state variable filter, run twice a sample so that it stays steady up to 10 kHz */
        low += turn * band;
        band += turn * (in - low - damp * band);
        low += turn * band;
        band += turn * (in - low - damp * band);
        /* what the resonance builds up stops here */
        if (band > 1.0f)
            band = 1.0f;
        if (band < -1.0f)
            band = -1.0f;
        if (low > 1.0f)
            low = 1.0f;
        if (low < -1.0f)
            low = -1.0f;
        samples[i] = low;
    }
    f->low = low;
    f->band = band;
    f->loud = loud;
}
