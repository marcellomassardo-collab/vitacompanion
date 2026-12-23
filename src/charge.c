#include "charge.h"

#include "command_limits.h"

#include <vitacompanion_kernel.h>

#include <psp2/io/fcntl.h>

#include <stdint.h>
#include <stdio.h>
#include <string.h>

#define LIMIT_FILE "ur0:tai/vitacompanion_charge.txt"
#define LIMIT_MIN 50
#define LIMIT_MAX 95

/* 50..95, or 0 */
static int parse_limit(const char *text)
{
    int value;

    if (text[0] < '0' || text[0] > '9' || text[1] < '0' || text[1] > '9'
        || (text[2] && text[2] != '\n' && text[2] != '\r'))
        return 0;
    value = (text[0] - '0') * 10 + text[1] - '0';
    return value >= LIMIT_MIN && value <= LIMIT_MAX ? value : 0;
}

void charge_start(void)
{
    char text[4] = {0};
    const SceUID file = sceIoOpen(LIMIT_FILE, SCE_O_RDONLY, 0);

    if (file < 0)
        return;
    if (sceIoRead(file, text, sizeof(text) - 1) >= 2)
        vitaCompanionKernelSetChargeLimit(parse_limit(text));
    sceIoClose(file);
}

static int save(const char *text)
{
    const SceUID file = sceIoOpen(LIMIT_FILE, SCE_O_WRONLY | SCE_O_CREAT | SCE_O_TRUNC, 0666);
    int result;

    if (file < 0)
        return file;
    result = sceIoWrite(file, text, 2);
    sceIoClose(file);
    return result == 2 ? 0 : -1;
}

static void status(char *res_msg)
{
#define GET(what) vitaCompanionKernelGetCharge(VITACOMPANION_CHARGE_##what)
    const int limit = GET(LIMIT);
    char limit_text[24] = "no limit";

    if (limit)
        snprintf(limit_text, sizeof(limit_text), "limit %d%%", limit);
    snprintf(res_msg, CMD_RESPONSE_MAX,
        "Battery %d%%, %s, %s, %s%s; %d mV, %d mA, %d.%02d C, %d cycles.\n",
        GET(PERCENT), GET(ONLINE) > 0 ? "on the cable" : "off the cable",
        GET(CHARGING) > 0 ? "charging" : "not charging", limit_text,
        GET(HELD) ? " (charging held)" : "", GET(MILLIVOLT),
        (int16_t)GET(MILLIAMPERE), /* (a syscall loses a bit of a negative answer) */
        GET(TEMPERATURE) / 100, GET(TEMPERATURE) % 100, GET(CYCLES));
}

void cmd_charge(char **arg_list, size_t arg_count, char *res_msg)
{
    const char *action = arg_list[1];
    const int limit = parse_limit(action);

    (void)arg_count;
    if (limit)
    {
        vitaCompanionKernelSetChargeLimit(limit);
        snprintf(res_msg, CMD_RESPONSE_MAX, "Charging stops at %d%%%s.\n", limit,
            save(action) < 0 ? " until the next boot (could not save it)" : "");
    }
    else if (!strcmp(action, "full"))
    {
        vitaCompanionKernelSetChargeLimit(0);
        sceIoRemove(LIMIT_FILE);
        strcpy(res_msg, "Charging to 100%.\n");
    }
    else if (!strcmp(action, "status"))
        status(res_msg);
    else
        strcpy(res_msg, "Error: param should be a limit from 50 to 95, 'full' or 'status'\n");
}
