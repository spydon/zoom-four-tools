/*
 * What mod code can use of the stock Zoom FOUR series firmware: A1 FOUR 1.01 and the G1, G1X, B1 and
 * B1X FOUR 2.00. The code behind every name here is the same in both, instruction for instruction; only
 * the addresses differ. Those are in the base folder, and the build passes the right ones to the linker.
 * Everything here was read out of the disassembly, and the names are descriptions, not Zoom's.
 * Run on a pedal so far (A1 FOUR, 2026-12-15): check_preset hooked, flash_read, read_model_strap
 * and model_flags used, by the a1-model mod on the 2.00 program; get_ui_event hooked, ui_mode,
 * ui_screen, output_knob, the audio context stub, audio_buffer and effect_slots used, by pitch-knob
 * on 1.01. The rest has not run from a mod.
 *
 * Rules for mod code:
 *  - It runs inside the firmware's tasks, on their stacks (2 KB for most, 16 KB for the main task).
 *    Keep locals small and do not block.
 *  - Do not use B14 or B15. The build compiles with -msdata=none so that the compiler never does.
 *  - Variables are zero or their initial value at every power-on: the bootloader loads the mod area
 *    afresh each time. Nothing is saved.
 */
#ifndef ZOOM_H
#define ZOOM_H

/* ---- input events ----------------------------------------------------------------------------
 *
 * Keys, footswitches and knobs become event codes in one mailbox (g_Mail_Event). Every screen gets
 * its input by calling get_ui_event(), which waits for the next code and fills in a struct ui_event.
 */

struct ui_event {
    int code;  /* EV_... */
    int prev;  /* code of the event before this one */
    int value; /* knob: steps turned since the last event, signed; key: 1 pressed, 0 released;
                  numbered key: 0..4 */
    int extra; /* 0 for every code looked at so far */
};

enum {
    /* 0..4 come from the 16 ms scan task's second input routine (0x11807718), which times presses.
       Most likely the two footswitches; not mapped. */
    EV_KEY = 5,     /* 5 + 2*n: panel key n (0..9) went down, 6 + 2*n: it came up.
                       get_ui_event() turns 11, 13, 15, 17, 19 (keys 3..7) into value 0..4 and drops
                       their key-up codes: these should be the five numbered keys. Which n is which
                       key, and whether "down" is really the press, is still to be found on a pedal. */
    EV_KNOB = 25,   /* 25 + n: knob n (0..3) was turned; value = steps */
    EV_REPEAT = 29, /* 29 + n: panel key n is being held (every 50 ms after a delay) */
    EV_NONE = 42,   /* nothing: the wait timed out, or the event was dropped */
    /* 39, 40, 41, 43 and 44 also exist (43 is posted by the scan task's plug detection, 44 from
       the MIDI side); not mapped. */
};

#define WAIT_FOREVER (-1)

/* Waits up to `timeout` system ticks for the next event and describes it in *ev.
   Called from nine places: the main loop of the main task and the loops of the modal screens. */
void get_ui_event(struct ui_event *ev, int timeout);

/* Puts an event code in the mailbox. Blocks while the mailbox is full, so not for interrupt code. */
void post_event(int code);

/* The raw wait: the next event code, or EV_NONE after `timeout` ticks. */
int wait_event(int timeout);

/* ---- knobs -----------------------------------------------------------------------------------
 *
 * The four parameter knobs are rotary encoders. An interrupt routine (knob_decode) follows each
 * encoder's two pins and calls knob_add(n, +1 or -1) for every step. The scan task looks at
 * knob_take(n, 0) every 16 ms and calls knob_post(n) when it is not zero; get_ui_event() then
 * fetches the steps with knob_take(n, 1), which also clears them.
 */
extern int knob_delta[4];

void knob_add(int knob, int steps);
int knob_take(int knob, int clear);
void knob_post(int knob);
void knob_clear_all(void);

/* The ten panel keys as bits 0..9, as the scan task reads them. */
void read_switches(unsigned *bits);

/* ---- pins and flash --------------------------------------------------------------------------
 *
 * A pin number is 16 * bank + bit: 61 is GP3[13]. The README lists the pins the firmware uses.
 */
int gpio_read(int pin);              /* 0 or 1; -1 for a pin outside 0..127 */
void gpio_write(int pin, int level); /* sets the pin for a nonzero level, clears it for 0 */
int read_key(int n);                 /* panel key n = 0..6: bits 3..9 of read_switches() */
int read_footswitch(int n);          /* n = 0 or 1; 0 while pressed */

/* ---- audio ------------------------------------------------------------------------------------
 *
 * The audio interrupt handles 16 samples at a time, as floats: it reads the input, runs the five
 * effect slots and the stage behind them over audio_buffer, and writes the output. Before each slot
 * it fetches audio_context() through a far-call stub (audio_context_stub), and a hook on that stub
 * is how a mod gets to run inside the interrupt: its replacement receives the slot's entry, so
 * `slot == effect_slots` means "before the first effect", when audio_buffer holds the input, the
 * same in left and right. Full scale is 1.0. Code there runs 2756 times a second and must be short.
 */
#define AUDIO_FRAMES 16
#define AUDIO_RATE 44100

extern float audio_buffer[2 * AUDIO_FRAMES]; /* left, then right */
extern char effect_slots[];                  /* 20 bytes each */
void *audio_context(void);

/* ---- screens -----------------------------------------------------------------------------------
 *
 * Seen on an A1: while an effect is edited, ui_mode() and ui_screen() are both 0; on the main screen
 * ui_mode() is not 0. Not mapped further.
 */

int ui_mode(void);
int ui_screen(void); /* 0..7: which screen the main loop gives events to in mode 0 */

/* ---- the OUTPUT screen ---------------------------------------------------------------------------
 *
 * Turning a knob on the main screen opens it: Lo, MID, Hi, MVOL, one for each knob. A turn while it
 * shows goes to output_knob(), which changes parameter `ev->code - EV_KNOB`; then the screen is drawn
 * again. The drawing code fetches the four values through four far-call stubs (output_lo_value_stub,
 * output_mid_value_stub, output_hi_value_stub are the first three) and shows Lo, MID and Hi as
 * value - 50. The names on the screen are pictures (output_lo_label, ...), not the names in
 * output_params.
 */
struct ui_param {
    int number;
    int unknown1[2];
    const char *name;
    int unknown2[2];
    int max;
    int unknown3;
    int (*get)(void);
    void (*set)(int value);
    int unknown4;
};

extern struct ui_param output_params[4];
void output_knob(struct ui_event *ev);

/* ---- model ------------------------------------------------------------------------------------
 *
 * At start-up check_preset() reads the model's name from the preset region (flash 0x32004) and
 * compares it with the names the program knows. It returns 0 and sets model_flags, or -1 for a
 * name it does not know ("Preset Error!"), or -2 when the name's X does not fit the pedal
 * ("Model different.").
 */
int check_preset(void);
int read_model_strap(void);  /* 1 on a pedal with an expression pedal (the X models) */
extern int model_flags[2];   /* {1 on a bass model, 1 on an X model} */

/* Reads the serial flash; offsets as in the flash layout (0x28000 presets, 0x33000 main program).
   Takes the SPI lock, so only from a task. What the return value means is not established. */
int flash_read(unsigned offset, void *to, unsigned size);

/* ---- SYS/BIOS and C runtime ------------------------------------------------------------------ */

void Task_sleep(unsigned ticks); /* the scan tasks sleep 16 and 50: one tick should be 1 ms */
unsigned Clock_getTicks(void);
void *memset(void *to, int value, unsigned size);
void *memcpy(void *to, const void *from, unsigned size);

#endif
