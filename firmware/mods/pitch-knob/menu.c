/*
 * The knob menu: hold SETTING on a playing screen or while editing an effect, and the display shows what
 * each of the four knobs sets on the OUTPUT screen. Turning a knob gives it the next function. SETTING
 * again, or any other key or footswitch, closes the menu.
 *
 * All of it happens inside get_ui_event(), where the main loop waits for its next event. A press of
 * SETTING is kept back until the key comes up again or has been down for HOLD_MS: released in time, the
 * press and then the release go on to the firmware, which opens its SETTING menu as always. Held, the
 * menu here takes the events until it closes, and the firmware sees neither the press nor the release.
 * Events that are not for the menu are kept and handed on afterwards, in order.
 *
 * While the menu shows, this task holds the semaphore that the firmware's drawing code takes, so nothing
 * else draws; afterwards the firmware is asked to draw its whole screen again.
 */
#include "zoom.h"
#include "knobs.h"

#define KEPT 8

void stock_get_ui_event(struct ui_event *ev, int timeout);

extern unsigned char knob_function[KNOBS];

static struct ui_event kept[KEPT]; /* events to hand on at the next calls */
static unsigned kept_first, kept_count;
static int release_is_ours; /* SETTING is down and the firmware has not seen the press */
static unsigned char screen[SCREEN_BYTES];

static void keep(const struct ui_event *ev)
{
    kept[(kept_first + kept_count++) % KEPT] = *ev;
}

static void show(int selected)
{
    int key;

    menu_picture(screen, knob_function, selected);
    ui_activity(0); /* as for every event the firmware handles: the display is in use */
    lcd_picture(0, 0, 0, SCREEN_WIDTH, SCREEN_HEIGHT, screen);
    key = GateMutex_enter(g_GateMutex_SPI);
    lcd_send(0);
    GateMutex_leave(g_GateMutex_SPI, key);
}

static void menu(void)
{
    int selected = -1, changed = 1;

    Semaphore_pend(g_Semaphore_LCDUpdate, WAIT_FOREVER);
    for (;;) {
        struct ui_event ev;
        unsigned knob;

        if (changed)
            show(selected);
        changed = 0;
        stock_get_ui_event(&ev, WAIT_FOREVER);
        knob = ev.code - EV_KNOB;
        if (knob < KNOBS) {
            int function = (knob_function[knob] + ev.value) % KNOB_FUNCTIONS;

            knob_function[knob] = function < 0 ? function + KNOB_FUNCTIONS : function;
            selected = knob;
            changed = 1;
        } else if (ev.code == EV_SETTING + 1) {
            release_is_ours = 0; /* the key that opened the menu came up */
        } else if (ev.code == EV_SETTING) {
            release_is_ours = 1;
            break;
        } else if (ev.code != EV_NONE) {
            keep(&ev);
            if (ev.code < EV_KNOB || kept_count == KEPT) /* a key or a footswitch: that is for the firmware */
                break;
        }
    }
    Semaphore_post(g_Semaphore_LCDUpdate);
    ui_refresh(1);
}

static void nothing(struct ui_event *ev)
{
    ev->code = EV_NONE;
    ev->value = 0;
    ev->extra = 0;
}

void knobs_get_ui_event(struct ui_event *ev, int timeout)
{
    unsigned long caller = (unsigned long)__builtin_return_address(0);
    unsigned start;

    if (kept_count) {
        *ev = kept[kept_first];
        kept_first = (kept_first + 1) % KEPT;
        kept_count--;
        return;
    }
    stock_get_ui_event(ev, timeout);
    if (ev->code == EV_SETTING + 1 && release_is_ours) {
        release_is_ours = 0;
        nothing(ev);
        return;
    }
    /* only for the main loop, and only where the release of SETTING opens the SETTING menu */
    if (ev->code != EV_SETTING || caller < (unsigned long)main_loop || caller >= (unsigned long)task_MainApp
        || ui_mode() != 0 || ui_screen() > 2)
        return;
    start = Clock_getTicks();
    for (;;) {
        int left = HOLD_MS - (int)(Clock_getTicks() - start);
        struct ui_event next;

        if (left <= 0)
            break;
        stock_get_ui_event(&next, left);
        if (next.code == EV_NONE)
            continue;
        keep(&next);
        if (next.code < EV_TIMER || kept_count == KEPT) /* released, or another key, footswitch or knob: */
            return;                                     /* the press goes on now, the rest at the next calls */
    }
    release_is_ours = 1;
    menu();
    nothing(ev);
}
