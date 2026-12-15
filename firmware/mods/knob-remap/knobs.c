/*
 * Changes which knob does what, without touching what the screens do with a knob.
 *
 * get_ui_event() reports a turned knob as code EV_KNOB + n with the number of steps in `value`.
 * This version lets the stock function do its work, then rewrites the knob number and the steps.
 */
#include "zoom.h"

void stock_get_ui_event(struct ui_event *ev, int timeout);

static const signed char order[4] = { KNOB_ORDER };
static const signed char scale[4] = { KNOB_SCALE };

_Static_assert(sizeof((int[]){ KNOB_ORDER }) == 4 * sizeof(int), "KNOB_ORDER needs four entries");
_Static_assert(sizeof((int[]){ KNOB_SCALE }) == 4 * sizeof(int), "KNOB_SCALE needs four entries");

void remapped_get_ui_event(struct ui_event *ev, int timeout)
{
    stock_get_ui_event(ev, timeout);

    if (ev->code >= EV_KNOB && ev->code < EV_KNOB + 4) {
        int knob = ev->code - EV_KNOB;
        int to = order[knob] - 1;

        if (to < 0 || to > 3)
            to = knob;
        ev->code = EV_KNOB + to;
        ev->value *= scale[knob];
        if (ev->value == 0)
            ev->code = EV_NONE; /* as the stock function does when a knob has not moved */
    }
}
