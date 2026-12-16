/*
 * What the four knobs of the OUTPUT screen can set, and the picture of the menu that chooses it.
 * screen.c has no firmware in it, so that the tests can run it on the computer.
 */
#ifndef KNOBS_H
#define KNOBS_H

enum {
    KNOB_LO,  /* the firmware's own four: the output equaliser ... */
    KNOB_MID,
    KNOB_HI,
    KNOB_PIT, /* the mod's: pitch shifter, */
    KNOB_FBK, /* its feedback, */
    KNOB_RM,  /* ring modulator */
    KNOB_VOL, /* ... and the master volume */
    KNOB_SUB, /* the mod's again, in the order the signal passes them (Pit, Fbk and RM are after Fld and Cho): */
    KNOB_DRV, /* sub oscillator, drive, */
    KNOB_FLD, /* wave folder, */
    KNOB_CHO, /* chorus, */
    KNOB_BIT, /* bit crusher, */
    KNOB_DEC, /* sample rate reducer, */
    KNOB_CUT, /* and a filter: cutoff, */
    KNOB_RES, /* resonance, */
    KNOB_ENV, /* how far the loudness moves the cutoff */
    KNOB_LFO, /* and how fast an LFO does */
    KNOB_FUNCTIONS
};

#define KNOBS 4

/* The display: a byte for every column of 8 dots, bit 0 on top; the rows of 8 follow each other. */
#define SCREEN_WIDTH 128
#define SCREEN_HEIGHT 32
#define SCREEN_BYTES (SCREEN_WIDTH * SCREEN_HEIGHT / 8)

/* x of the middle of each knob's column on the OUTPUT screen, and so in the menu */
#define KNOB_X { 21, 49, 78, 106 }

void screen_clear(unsigned char *screen);
int screen_text_width(const char *text);
void screen_text(unsigned char *screen, int x, int y, const char *text); /* 5 x 7 dots a letter */
void screen_invert(unsigned char *screen, int x, int y, int width, int height);

/* The menu: what each knob sets, side by side; `selected` (0..3, or -1 for none) is the knob that was
   turned last, shown inverted and with the full name of what it sets. */
void menu_picture(unsigned char *screen, const unsigned char function[KNOBS], int selected);

#endif
