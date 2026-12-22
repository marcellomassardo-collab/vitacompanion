/* The panel alone, off and on. scePowerRequestDisplayOff() is the power
 * button: the shell locks the console and stops the running app, so a game
 * shown on a PC would no longer answer. Here only the OLED or LCD goes dark
 * and everything else stays as it was. */
#include "panel.h"

#include <psp2kern/kernel/threadmgr.h>
#include <psp2kern/types.h>
#include <stdint.h>
#include <taihen.h>

#define OLED_BUSY ((int)0x803F0A05)
#define RETRIES 100
#define LOOK_AGAIN 60 /* rounds between two looks at a panel that should be dark */

int module_get_export_func(SceUID pid, const char *modname,
    uint32_t libnid, uint32_t funcnid, uintptr_t *func);

enum { PANEL_ON, PANEL_OFF, PANEL_GET, PANEL_SET, PANEL_FUNCTIONS };

static uintptr_t panel[PANEL_FUNCTIONS];
static int panel_state; /* 0 not looked up yet, 1 OLED, 2 LCD, -1 neither */
static int brightness = 32768; /* (of 65536, until the real one is read) */
static int is_off;
static int tries;
static int dark_reading; /* what the panel answers once it is off */
static int rounds;
static volatile int want_off;
static volatile int asked; /* a new request: look at the panel, not at what we remember */

static int find(const char *module, uint32_t library, const uint32_t *nids,
    uintptr_t *out)
{
    int i;

    for (i = 0; i < PANEL_FUNCTIONS; ++i)
        if (module_get_export_func(KERNEL_PID, module, library, nids[i],
                &out[i]) < 0 || !out[i])
            return 0;
    return 1;
}

static void look_up(void)
{
    static const uint32_t oled[] = {
        0x4C7836C7, 0xBC84602E, 0x43EF811A, 0xF9624C47};
    static const uint32_t lcd[] = {
        0x5F4124AB, 0x1A0A7519, 0x3A6D6AC3, 0x581D3A87};

    if (find("SceOled", 0x60C7478A, oled, panel))
        panel_state = 1;
    else if (find("SceLcd", 0xFA916D71, lcd, panel))
        panel_state = 2;
    else
        panel_state = -1; /* PS TV */
}

void vitacompanion_panel_request(int on)
{
    tries = 0;
    want_off = !on;
    asked = 1;
}

int vitacompanion_panel_wanted_off(void)
{
    return want_off;
}

void vitacompanion_panel_update(void)
{
    int result;

    /* The system lights the panel by itself (an app starts, the lock screen
     * opens): remembering "off" would then make every later "off" do nothing. */
    if (is_off && want_off && panel_state > 0
        && (asked || ++rounds >= LOOK_AGAIN))
    {
        rounds = 0;
        if (asked || ((int (*)(void))panel[PANEL_GET])() != dark_reading)
        {
            is_off = 0;
            tries = 0;
        }
    }
    asked = 0;

    if (want_off == is_off || tries >= RETRIES)
        return;
    if (!panel_state)
        look_up();
    if (panel_state < 0)
        return;

    ++tries;
    if (want_off)
    {
        const int level = ((int (*)(void))panel[PANEL_GET])();

        if (level > 0) /* (0 = dark already: that is not the level to go back to) */
            brightness = level;
        if (level <= 0 || ((int (*)(void))panel[PANEL_OFF])() >= 0)
        {
            is_off = 1;
            rounds = 0;
            dark_reading = ((int (*)(void))panel[PANEL_GET])();
        }
        return;
    }

    /* The OLED comes back by itself when its brightness is set. */
    if (panel_state == 2 && tries == 1)
        ((int (*)(void))panel[PANEL_ON])();
    result = ((int (*)(int))panel[PANEL_SET])(brightness);
    if (result != OLED_BUSY) /* (still turning off: next round) */
        is_off = 0;
}
