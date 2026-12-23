/* The battery kept at a limit instead of full, with the system's own switches.
 * There are two: one for a charger, one for the slow charge from a PC's USB port,
 * which the first leaves alone. Without the second the console takes nothing from
 * the PC and lives on its battery (measured: +180 mA before, -370 mA after), so on
 * a PC the level moves between the limit and RESTART_BELOW under it. */
#include "charge.h"

#include <vitacompanion_kernel.h>

#include <psp2kern/kernel/threadmgr.h>
#include <psp2kern/types.h>

#include <stdint.h>
#include <taihen.h>

#define LOOK_AGAIN_US (20ull * 1000 * 1000)
#define RESTART_BELOW 5 /* percent under the limit: no on and off at every point */

int module_get_export_func(SceUID pid, const char *modname,
    uint32_t libnid, uint32_t funcnid, uintptr_t *func);

enum { FORBID, PERMIT, USB_DISABLE, USB_ENABLE, PERCENT, CHARGING, ONLINE, VOLT, ELEC, TEMP, CYCLES, FUNCTIONS };

static uintptr_t power[FUNCTIONS];
static int found; /* 0 not looked up yet, 1 all there, -1 not on this system */
static volatile int limit;
static volatile int asked;
/* Charging stopped here. The system counts these requests: one FORBID, then one
 * PERMIT, never two of a kind. */
static volatile int held;
static int usb_off; /* the slow charge stopped here */
static SceUInt64 last_look;

static int look_up(void)
{
    static const uint32_t nids[] = {
        0x166922EC, 0xDD3D4DAC, 0x90285886, 0x733F973B, 0x2085D15D, 0x1E490401, 0x87440F5E,
        0x483CE86B, 0x862AE1A6, 0x28E12023, 0x008A54B9};
    int i;

    if (!found)
    {
        found = 1;
        for (i = 0; i < FUNCTIONS; ++i)
            if (module_get_export_func(KERNEL_PID, "ScePower", 0x1590166F,
                    nids[i], &power[i]) < 0 || !power[i])
                found = -1;
    }
    return found > 0;
}

static int call(int function)
{
    return ((int (*)(void))power[function])();
}

void vitacompanion_charge_set_limit(int percent)
{
    limit = percent;
    asked = 1;
}

int vitacompanion_charge_get(int what)
{
    static const uint8_t function[] = {
        [VITACOMPANION_CHARGE_PERCENT] = PERCENT,
        [VITACOMPANION_CHARGE_CHARGING] = CHARGING,
        [VITACOMPANION_CHARGE_ONLINE] = ONLINE,
        [VITACOMPANION_CHARGE_MILLIVOLT] = VOLT,
        [VITACOMPANION_CHARGE_MILLIAMPERE] = ELEC,
        [VITACOMPANION_CHARGE_TEMPERATURE] = TEMP,
        [VITACOMPANION_CHARGE_CYCLES] = CYCLES};

    if (what == VITACOMPANION_CHARGE_LIMIT)
        return limit;
    if (what == VITACOMPANION_CHARGE_HELD)
        return held;
    if (what < 0 || what >= (int)sizeof(function) || !look_up())
        return -1;
    if (function[what] == ELEC) /* (the only one with its answer in a pointer) */
    {
        int current = 0;

        return ((int (*)(int *))power[ELEC])(&current) < 0 ? 0 : current; /* (below zero: the battery is giving) */
    }
    return call(function[what]);
}

static void release(void)
{
    if (call(PERMIT) >= 0)
        held = 0;
    if (usb_off && call(USB_ENABLE) >= 0)
        usb_off = 0;
}

void vitacompanion_charge_update(void)
{
    const SceUInt64 now = ksceKernelGetSystemTimeWide();
    int percent;
    int restart;

    if ((!limit && !held) || (!asked && now - last_look < LOOK_AGAIN_US))
        return;
    restart = asked ? limit - 1 : limit - RESTART_BELOW;
    asked = 0;
    last_look = now;
    if (!look_up())
        return;

    percent = call(PERCENT);
    if (percent < 0 || percent > 100)
        return;
    if (held && (!limit || percent <= restart))
        release();
    else if (!held && limit && percent >= limit && call(FORBID) >= 0)
        held = 1;

    if (held && !call(ONLINE)) /* (no charger. Not counted, and the system may turn it on again) */
        usb_off = call(USB_DISABLE) >= 0;
    else if (usb_off && call(USB_ENABLE) >= 0)
        usb_off = 0;
}

void vitacompanion_charge_end(void)
{
    limit = 0;
    if (held)
        release();
}
