/*
 * What mod code can use of the stock Zoom FOUR series firmware: A1 FOUR 1.01 and the G1, G1X, B1 and
 * B1X FOUR 2.00. The code behind every name here is the same in both, instruction for instruction; only
 * the addresses differ. Those are in the base folder, and the build passes the right ones to the linker.
 * Everything here was read out of the disassembly, and the names are descriptions, not Zoom's.
 * Run on a pedal so far (A1 FOUR, 2026-12-15): check_preset hooked, flash_read, read_model_strap
 * and model_flags used, by the a1-model mod on the 2.00 program; get_ui_event, output_knob,
 * output_draw and the audio context stub hooked, and the screens, the display, the OUTPUT screen, the
 * audio names, Clock_getTicks, the semaphore and the gate used, by pitch-knob on 1.01 (2026-12-16).
 * The rest has not run from a mod.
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
                  numbered key: 0..4, pressed or released */
    int extra; /* 0 for every code looked at so far */
};

enum {
    /* 0..4 come from the 16 ms scan task's second input routine (0x11807718), which times presses.
       Most likely the two footswitches; not mapped. */
    EV_KEY = 5,      /* 5 + 2*n: panel key n (0..9) went down, 6 + 2*n: it came up. Keys 3..7 are the
                        five numbered keys. By what the screens do with them: 1 switches between the
                        two playing screens, 8 and 9 open two screens of their own (RHYTHM and LOOPER,
                        by elimination). */
    EV_SETTING = 5,  /* key 0, the SETTING key: where its release (6) opens the SETTING menu, and that
                        menu closes on the next release */
    EV_KNOB = 25,    /* 25 + n: knob n (0..3) was turned; value = steps */
    EV_TIMER = 29,   /* 29 + n: the firmware's timer n (0..9) ran out. 2 and 3 repeat (1 s, then faster)
                        and belong to the footswitches; 5 is started by a press of SETTING (1 s). */
    EV_NONE = 42,    /* nothing: the wait timed out, or the event was dropped */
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
 * The main task runs main_loop (the code up to task_MainApp): get_ui_event(), then, if ui_mode() is 0,
 * the handler of screen ui_screen(). Screen 0 is effect editing (seen on an A1), 1 and 2 are the two
 * playing screens (from either, a knob opens the OUTPUT screen), 4 and 7 show a menu, the SETTING menu
 * among them, 5 and 6 are opened by keys 9 and 8. What a mode other than 0 is, is not known.
 */

extern const char main_loop[], task_MainApp[];
int ui_mode(void);
int ui_screen(void); /* 0..7 */

/* With bit 0 set: asks the UpdateUI task to draw the whole screen again. */
void ui_refresh(int whole);

/* The main loop's handler calls this with 0 before it handles an event and with 1 afterwards. With 0 it
   notes the time: on battery power lcd_send() replaces the screen by a picture 3 s after the last note. */
void ui_activity(int after);

/* ---- the display --------------------------------------------------------------------------------
 *
 * 128 x 32 dots. The firmware draws into a buffer of 512 bytes, a byte for every column of 8 dots with
 * bit 0 on top, four rows of 128; the drawing routines note which rows changed, and lcd_send() sends
 * those to the display. All drawing is done by the UpdateUI task or the main task, and whoever draws
 * holds g_Semaphore_LCDUpdate; lcd_send() is called with g_GateMutex_SPI entered. Layer 0 is the
 * screen. The firmware's own text routine has capitals, digits and a few signs only.
 */
extern void *g_Semaphore_LCDUpdate, *g_GateMutex_SPI;

/* A picture in the buffer's format (rows of `width` bytes, 8 dots each), put at x, y: it replaces what was
   there. Any size up to the whole screen. */
void lcd_picture(int layer, int x, int y, int width, int height, const unsigned char *bits);
void lcd_fill(int layer, int x, int y, int width, int height, int how); /* how = 2 as the OUTPUT screen clears */
void lcd_text_centered(int layer, const char *text, int row, int x, int how); /* row of 8 dots, 0..3; how = 1 */
void lcd_title(int zero, const char *text);                                  /* the bar on top of a screen */
void lcd_send(int zero);

/* One of 21 pictures of a knob, 14 x 14 dots: the one for `value` between min and max, where `centre`
   gets picture number `centre_picture` of 0..20. With curve = 1 the picture comes from a table made for
   the master volume instead. */
void knob_picture(int layer, int x, int y, int value, int min, int max, int centre, int centre_picture, int curve);

/* ---- the OUTPUT screen ---------------------------------------------------------------------------
 *
 * Turning a knob on a playing screen opens it: Lo, MID, Hi, MVOL, one for each knob. A turn while it
 * shows goes to output_knob(), which changes parameter `ev->code - EV_KNOB`; then the UpdateUI task
 * draws the screen again with output_draw(layer): the four values as text (Lo, MID and Hi less 50),
 * the title, the four names and the four knobs. The drawing code fetches the values through four
 * far-call stubs (output_lo_value_stub, output_mid_value_stub, output_hi_value_stub are the first
 * three). The names on the screen are pictures of 6 rows (output_lo_label, ...: 9, 12 and 7 columns),
 * not the names in output_params.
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
extern const unsigned char output_lo_label[9], output_mid_label[12], output_hi_label[7];
void output_knob(struct ui_event *ev);
void output_draw(int layer);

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
int Semaphore_pend(void *semaphore, int timeout); /* WAIT_FOREVER, or ticks */
void Semaphore_post(void *semaphore);
int GateMutex_enter(void *gate);            /* returns the key that GateMutex_leave wants back */
void GateMutex_leave(void *gate, int key);
void *memset(void *to, int value, unsigned size);
void *memcpy(void *to, const void *from, unsigned size);

#endif
