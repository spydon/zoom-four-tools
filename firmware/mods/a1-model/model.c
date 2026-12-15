/*
 * Makes the 2.00 program's start-up check accept the A1 models.
 *
 * The stock check runs first. Only when it does not know the name, this looks at it again: an A1 gets the
 * flags of a G1 (guitar), an A1X those of a G1X, under the same condition the stock check applies, that the
 * name's X agrees with the pedal's strap pin.
 */
#include "zoom.h"

#define MODEL_NAME 0x32004 /* in the flash: 16 bytes, zero padded */

int stock_check_preset(void);

static int same(const char *name, const char *model)
{
    while (*model && *name == *model) {
        name++;
        model++;
    }
    return *name == *model;
}

int a1_check_preset(void)
{
    char name[16];
    int result = stock_check_preset();
    int x;

    if (result != -1)
        return result;
    flash_read(MODEL_NAME, name, sizeof name);
    name[sizeof name - 1] = 0;
    if (same(name, "A1 FOUR"))
        x = 0;
    else if (same(name, "A1X FOUR"))
        x = 1;
    else
        return -1;
    if (read_model_strap() != x)
        return -2;
    model_flags[0] = 0;
    model_flags[1] = x;
    return 0;
}
