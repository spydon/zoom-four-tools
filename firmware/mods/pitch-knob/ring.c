/*
 * Ring modulation: the signal times an oscillator, which leaves the sum and the difference of the two
 * frequencies and neither of them. Slow, it is a tremolo; fast, it turns notes into bells and robots.
 */
#include "ring.h"

/* 2 * f / 44100 for f = 2000^(n/49) Hz, n = 0..49: how much the phase moves per sample. */
static const float rate[RING_RANGE] = {
    4.535147392e-05f, 5.296138883e-05f, 6.184823699e-05f, 7.222628604e-05f, 8.434575743e-05f,
    9.849885945e-05f, 1.150268325e-04f, 1.343281767e-04f, 1.568682599e-04f, 1.831905380e-04f,
    2.139296581e-04f, 2.498267603e-04f, 2.917473469e-04f, 3.407021502e-04f, 3.978715021e-04f,
    4.646337926e-04f, 5.425987035e-04f, 6.336460192e-04f, 7.399709492e-04f, 8.641370560e-04f,
    1.009138065e-03f, 1.178470043e-03f, 1.376215695e-03f, 1.607142794e-03f, 1.876819143e-03f,
    2.191746812e-03f, 2.559518911e-03f, 2.989002662e-03f, 3.490553195e-03f, 4.076263217e-03f,
    4.760254574e-03f, 5.559018741e-03f, 6.491814435e-03f, 7.581131962e-03f, 8.853235472e-03f,
    1.033879620e-02f, 1.207363197e-02f, 1.409957080e-02f, 1.646545938e-02f, 1.922834080e-02f,
    2.245482992e-02f, 2.622271948e-02f, 3.062285572e-02f, 3.576132877e-02f, 4.176203052e-02f,
    4.876964176e-02f, 5.695312053e-02f, 6.650977577e-02f, 7.767002461e-02f, 9.070294785e-02f,
};

void ring_block(struct ring *r, float *samples, int frames, int setting)
{
    float phase = r->phase;
    float step;
    int square = setting < 0;
    int i;

    if (setting == 0)
        return;
    if (square)
        setting = -setting;
    if (setting > RING_RANGE)
        setting = RING_RANGE;
    step = rate[setting - 1];

    for (i = 0; i < frames; i++) {
        float carrier;

        if (square) {
            carrier = phase < 0.0f ? -1.0f : 1.0f;
        } else {
            /* a sine from two parabolas, then bent to within a thousandth of the real one */
            float size = phase < 0.0f ? -phase : phase;
            float rough = 4.0f * phase * (1.0f - size);

            carrier = rough + 0.225f * (rough * (rough < 0.0f ? -rough : rough) - rough);
        }
        samples[i] *= carrier;
        phase += step;
        if (phase >= 1.0f)
            phase -= 2.0f;
    }
    r->phase = phase;
}
