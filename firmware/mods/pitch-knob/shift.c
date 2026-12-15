/*
 * Pitch shifting with a delay line: two taps read the recorded signal at another speed than it was
 * written, so each one's delay grows or shrinks steadily. When a tap's delay has crossed the window it
 * jumps back to the other end; the two taps are half a window apart and cross-faded, so that a tap is
 * silent at the moment it jumps. Cheap (two interpolated reads a sample) and without a transform.
 */
#include "shift.h"

/* (1 - 2^(n/12)) / SHIFT_WINDOW for n = -24..24: how much the phase moves per sample. */
static const float rate[2 * SHIFT_RANGE + 1] = {
    3.662109375e-04f, 3.589522590e-04f, 3.512619570e-04f, 3.431143658e-04f, 3.344822937e-04f,
    3.253369319e-04f, 3.156477585e-04f, 3.053824369e-04f, 2.945067075e-04f, 2.829842736e-04f,
    2.707766801e-04f, 2.578431854e-04f, 2.441406250e-04f, 2.296232680e-04f, 2.142426640e-04f,
    1.979474817e-04f, 1.806833374e-04f, 1.623926137e-04f, 1.430142670e-04f, 1.224836238e-04f,
    1.007321650e-04f, 7.768729724e-05f, 5.327211028e-05f, 2.740512076e-05f, 0.000000000e+00f,
    -2.903471404e-05f, -5.979592203e-05f, -9.238628662e-05f, -1.269145751e-04f, -1.634960225e-04f,
    -2.022527160e-04f, -2.433140024e-04f, -2.868169199e-04f, -3.329066555e-04f, -3.817370294e-04f,
    -4.334710085e-04f, -4.882812500e-04f, -5.463506781e-04f, -6.078730941e-04f, -6.730538232e-04f,
    -7.421104003e-04f, -8.152732951e-04f, -8.927866820e-04f, -9.749092548e-04f, -1.061915090e-03f,
    -1.154094561e-03f, -1.251755309e-03f, -1.355223267e-03f, -1.464843750e-03f,
};

/* The signal `delay` samples before the one just written, between two samples by a straight line. */
static inline float tap(const struct shift *s, float delay)
{
    int whole = (int)delay;
    float part = delay - (float)whole;
    unsigned i = (s->at - (unsigned)whole) & (SHIFT_LINE - 1);
    float newer = s->line[i];
    float older = s->line[(i - 1) & (SHIFT_LINE - 1)];

    return newer + part * (older - newer);
}

/* What comes back is kept under 2/3 of full scale, bent and not cut: the repeats can pile up without
   end, but not without limit. Small signals pass as they are. */
static inline float soften(float x)
{
    if (x > 1.0f)
        return 2.0f / 3.0f;
    if (x < -1.0f)
        return -2.0f / 3.0f;
    return x - x * x * x * (1.0f / 3.0f);
}

void shift_block(struct shift *s, float *samples, int frames, int semitones, int feedback)
{
    float step, back;
    int i;

    if (semitones < -SHIFT_RANGE)
        semitones = -SHIFT_RANGE;
    if (semitones > SHIFT_RANGE)
        semitones = SHIFT_RANGE;
    if (feedback < -SHIFT_FEEDBACK)
        feedback = -SHIFT_FEEDBACK;
    if (feedback > SHIFT_FEEDBACK)
        feedback = SHIFT_FEEDBACK;
    step = rate[semitones + SHIFT_RANGE];
    back = (float)feedback * (1.0f / (SHIFT_FEEDBACK + 1));

    for (i = 0; i < frames; i++) {
        float in = samples[i];
        float out;

        if (feedback != 0)
            in += back * soften(s->echo[s->echo_at]);
        s->line[s->at] = in;
        out = in;
        if (semitones != 0) {
            float first = s->phase;
            float second = first < 0.5f ? first + 0.5f : first - 0.5f;
            float gain = first < 0.5f ? 2.0f * first : 2.0f - 2.0f * first; /* 0 at both ends */

            out = gain * tap(s, first * SHIFT_WINDOW) + (1.0f - gain) * tap(s, second * SHIFT_WINDOW);
            first += step;
            if (first >= 1.0f)
                first -= 1.0f;
            else if (first < 0.0f)
                first += 1.0f;
            s->phase = first;
        }
        s->echo[s->echo_at] = out;
        s->echo_at = (s->echo_at + 1) & (SHIFT_ECHO - 1);
        s->at = (s->at + 1) & (SHIFT_LINE - 1);
        samples[i] = out;
    }
}
