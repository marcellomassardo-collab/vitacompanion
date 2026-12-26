#include "nosleep.h"

#include "log.h"

#include <vitacompanion_kernel.h>

#include <psp2/kernel/processmgr.h>
#include <psp2/kernel/threadmgr.h>
#include <stdbool.h>

extern volatile int run;

static SceUID nosleep_thid = -1;
static SceUID nosleep_mtx = -1;
static volatile bool nosleep_enabled = true;
static volatile bool nosleep_locked = false;
/* auto (the default): awake only for NOSLEEP_AUTO_US after the PC last used the link (a command or a USB request),
 * so a Vita left on the cable still goes to standby: 5 hours with a lit lock screen otherwise (the OLED) */
#define NOSLEEP_AUTO_US (10ull * 60 * 1000 * 1000)
static volatile bool nosleep_auto = true;
static volatile SceUInt64 nosleep_last_use;

void nosleep_activity(void)
{
    nosleep_last_use = sceKernelGetSystemTimeWide();
}

static bool nosleep_wanted(void)
{
    if (!nosleep_enabled)
        return false;
    if (!nosleep_auto)
        return true;
    /* on the PC's cable: always (the kernel module darkens the panel after 10 minutes without a button or a touch) */
    if (vitaCompanionKernelUsbState() & VITACOMPANION_USB_CONNECTED)
        return true;
    return nosleep_last_use && sceKernelGetSystemTimeWide() - nosleep_last_use < NOSLEEP_AUTO_US;
}

/* The link goes away for up to twenty seconds when a program on the PC takes the video or the Vita has just started.
 * The system's timer turned the display off in that gap, and the lock screen came up over the program. */
#define NOSLEEP_CABLE_GAP_US (60ull * 1000 * 1000)

static bool nosleep_on_cable(void)
{
    static SceUInt64 last;
    static bool seen;

    if (vitaCompanionKernelUsbState() & VITACOMPANION_USB_CONNECTED)
    {
        seen = true;
        last = sceKernelGetSystemTimeWide();
        return true;
    }
    return seen && sceKernelGetSystemTimeWide() - last < NOSLEEP_CABLE_GAP_US;
}

static void nosleep_lock(void)
{
    if (nosleep_mtx >= 0)
        sceKernelLockMutex(nosleep_mtx, 1, NULL);

    if (!nosleep_locked)
    {
        int ret = sceKernelPowerLock(SCE_KERNEL_POWER_TICK_DISABLE_AUTO_SUSPEND);
        LOG("sceKernelPowerLock: 0x%08X\n", ret);

        if (ret >= 0)
            nosleep_locked = true;
    }

    if (nosleep_mtx >= 0)
        sceKernelUnlockMutex(nosleep_mtx, 1);
}

static void nosleep_unlock(void)
{
    if (nosleep_mtx >= 0)
        sceKernelLockMutex(nosleep_mtx, 1, NULL);

    if (nosleep_locked)
    {
        int ret = sceKernelPowerUnlock(SCE_KERNEL_POWER_TICK_DISABLE_AUTO_SUSPEND);
        LOG("sceKernelPowerUnlock: 0x%08X\n", ret);

        if (ret >= 0)
            nosleep_locked = false;
    }

    if (nosleep_mtx >= 0)
        sceKernelUnlockMutex(nosleep_mtx, 1);
}

static int nosleep_thread(unsigned int args, void *argp)
{
    (void)args;
    (void)argp;

    while (run)
    {
        if (nosleep_wanted())
        {
            nosleep_lock();
            sceKernelPowerTick(SCE_KERNEL_POWER_TICK_DISABLE_AUTO_SUSPEND);
            /* The system's own timer turns the display off even so, and the app and the video for the PC stop with it.
             * Held on the cable only: there the kernel module darkens the panel by itself when nobody touches the Vita. */
            if (nosleep_on_cable())
                sceKernelPowerTick(SCE_KERNEL_POWER_TICK_DISABLE_OLED_OFF);
        }
        else
        {
            nosleep_unlock();
        }

        sceKernelDelayThread(1000 * 1000);
    }

    nosleep_unlock();
    sceKernelExitDeleteThread(0);
    return 0;
}

int nosleep_start(void)
{
    int result;

    if (nosleep_thid >= 0)
        return -1;

    nosleep_enabled = true;
    nosleep_auto = true;
    nosleep_mtx = sceKernelCreateMutex(
        "vitacompanion_nosleep_mutex", 0, 0, NULL);
    if (nosleep_mtx < 0)
        return nosleep_mtx;

    nosleep_thid = sceKernelCreateThread("vitacompanion_nosleep_thread", nosleep_thread, 0x40, 0x10000, 0, 0, NULL);
    if (nosleep_thid < 0)
    {
        result = nosleep_thid;
        sceKernelDeleteMutex(nosleep_mtx);
        nosleep_mtx = -1;
        return result;
    }

    result = sceKernelStartThread(nosleep_thid, 0, NULL);
    if (result < 0)
    {
        sceKernelDeleteThread(nosleep_thid);
        sceKernelDeleteMutex(nosleep_mtx);
        nosleep_thid = -1;
        nosleep_mtx = -1;
        return result;
    }

    return 0;
}

void nosleep_end(void)
{
    nosleep_set_enabled(false);

    if (nosleep_thid >= 0)
    {
        sceKernelWaitThreadEnd(nosleep_thid, NULL, NULL);
        nosleep_thid = -1;
    }

    if (nosleep_mtx >= 0)
    {
        sceKernelDeleteMutex(nosleep_mtx);
        nosleep_mtx = -1;
    }
}

void nosleep_set_enabled(bool enabled)
{
    nosleep_enabled = enabled;
    nosleep_auto = false;

    if (enabled)
    {
        nosleep_lock();
        sceKernelPowerTick(SCE_KERNEL_POWER_TICK_DISABLE_AUTO_SUSPEND);
    }
    else
    {
        nosleep_unlock();
    }
}

bool nosleep_is_enabled(void)
{
    return nosleep_enabled;
}

void nosleep_set_auto(void)
{
    nosleep_auto = true;
    nosleep_enabled = true;
    nosleep_activity();
}

bool nosleep_is_auto(void)
{
    return nosleep_auto && nosleep_enabled;
}
