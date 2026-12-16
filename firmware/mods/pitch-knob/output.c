/*
 * The OUTPUT screen, drawn for what the knobs set now. This takes the place of the firmware's routine and
 * draws the same things with the same firmware routines, in the same order: the four values, the title,
 * the four names (pictures, 6 dots high) and the four knobs.
 */
#include "zoom.h"
#include "knobs.h"

extern unsigned char knob_function[KNOBS];
int knob_value(int function);
int knob_dial(int function);

/* a byte a column, bit 0 on top; at most 12 columns fit between two knobs */
static const unsigned char pit[] = { 0x3f, 0x09, 0x06, 0x00, 0x3a, 0x00, 0x04, 0x3f, 0x24 };
static const unsigned char fbk[] = { 0x3f, 0x05, 0x01, 0x00, 0x3f, 0x24, 0x18, 0x00, 0x3f, 0x08, 0x34 };
static const unsigned char rm[] = { 0x3f, 0x09, 0x36, 0x00, 0x3f, 0x06, 0x3f };
static const unsigned char vol[] = { 0x07, 0x18, 0x20, 0x18, 0x07, 0x00, 0x18, 0x24, 0x24, 0x18, 0x00, 0x3f };
static const unsigned char sub[] = { 0x26, 0x25, 0x19, 0x00, 0x1c, 0x20, 0x3c, 0x00, 0x3f, 0x24, 0x18 };
static const unsigned char drv[] = { 0x3f, 0x21, 0x1e, 0x00, 0x3c, 0x08, 0x04, 0x00, 0x1c, 0x20, 0x1c };
static const unsigned char fld[] = { 0x3f, 0x05, 0x01, 0x00, 0x3f, 0x00, 0x18, 0x24, 0x3f };
static const unsigned char cho[] = { 0x1e, 0x21, 0x21, 0x00, 0x3f, 0x04, 0x38, 0x00, 0x18, 0x24, 0x18 };
static const unsigned char bit[] = { 0x3f, 0x25, 0x1a, 0x00, 0x3a, 0x00, 0x04, 0x3f, 0x24 };
static const unsigned char dec[] = { 0x3f, 0x21, 0x1e, 0x00, 0x18, 0x2c, 0x2c, 0x28, 0x00, 0x18, 0x24, 0x24 };
static const unsigned char cut[] = { 0x1e, 0x21, 0x21, 0x00, 0x1c, 0x20, 0x3c, 0x00, 0x04, 0x3f, 0x24 };
static const unsigned char res[] = { 0x3f, 0x09, 0x36, 0x00, 0x18, 0x2c, 0x2c, 0x28, 0x00, 0x28, 0x3c, 0x14 };
static const unsigned char env[] = { 0x3f, 0x25, 0x21, 0x00, 0x3c, 0x04, 0x38, 0x00, 0x1c, 0x20, 0x1c };
static const unsigned char lfo[] = { 0x3f, 0x20, 0x20, 0x00, 0x3f, 0x05, 0x01, 0x00, 0x1e, 0x21, 0x1e };

_Static_assert(sizeof vol <= 12 && sizeof dec <= 12 && sizeof res <= 12, "a name is at most 12 columns");

static const struct {
    const unsigned char *bits;
    int width;
} name[KNOB_FUNCTIONS] = {
    [KNOB_LO] = { output_lo_label, 9 },   [KNOB_MID] = { output_mid_label, 12 }, [KNOB_HI] = { output_hi_label, 7 },
    [KNOB_PIT] = { pit, sizeof pit },     [KNOB_FBK] = { fbk, sizeof fbk },      [KNOB_RM] = { rm, sizeof rm },
    [KNOB_VOL] = { vol, sizeof vol },     [KNOB_SUB] = { sub, sizeof sub },      [KNOB_DRV] = { drv, sizeof drv },
    [KNOB_FLD] = { fld, sizeof fld },     [KNOB_CHO] = { cho, sizeof cho },      [KNOB_BIT] = { bit, sizeof bit },
    [KNOB_DEC] = { dec, sizeof dec },     [KNOB_CUT] = { cut, sizeof cut },      [KNOB_RES] = { res, sizeof res },
    [KNOB_ENV] = { env, sizeof env },     [KNOB_LFO] = { lfo, sizeof lfo },
};

/* -999..999 as text */
static void number(char *text, int value)
{
    if (value < 0) {
        *text++ = '-';
        value = -value;
    }
    if (value >= 100)
        *text++ = '0' + value / 100 % 10;
    if (value >= 10)
        *text++ = '0' + value / 10 % 10;
    *text++ = '0' + value % 10;
    *text = 0;
}

void knobs_output_draw(int layer)
{
    static const unsigned char middle[KNOBS] = KNOB_X;
    char text[8];
    int knob;

    lcd_fill(layer, 0, 0, SCREEN_WIDTH, SCREEN_HEIGHT, 2);
    for (knob = 0; knob < KNOBS; knob++) {
        number(text, knob_value(knob_function[knob]));
        lcd_text_centered(layer, text, 1, middle[knob], 1);
    }
    lcd_title(0, "OUTPUT");
    for (knob = 0; knob < KNOBS; knob++) {
        int function = knob_function[knob];

        lcd_picture(layer, middle[knob] + 8, 25, name[function].width, 6, name[function].bits);
    }
    for (knob = 0; knob < KNOBS; knob++) {
        int function = knob_function[knob];

        if (function == KNOB_VOL) /* as the firmware draws MVOL: 100 is the marked place, on its own scale */
            knob_picture(layer, middle[knob] - 7, 16, knob_dial(function), 0, 120, 100, 16, 1);
        else /* as it draws the equaliser's: from one end to the other */
            knob_picture(layer, middle[knob] - 7, 16, knob_dial(function), 0, 100, 50, 10, 0);
    }
}
