#pragma once

#include <stdint.h>

#define VITACOMPANION_KERNEL_ABI_VERSION 4
#define VITACOMPANION_KERNEL_MODULE_NAME "vitacompanion_kernel"
/* This syscall lost its fifth, stack-passed argument on device. */
#define VITACOMPANION_TOUCH_ACTIVE_FLAG 0x100

int vitaCompanionKernelGetApiVersion(void);
int vitaCompanionKernelSetButtons(uint32_t buttons, int pressed);
int vitaCompanionKernelGetPlayer2(void);
int vitaCompanionKernelSetAnalog(int stick, int x, int y, int active);
int vitaCompanionKernelSetTouch(int port, int slot_and_active, int x, int y);
int vitaCompanionKernelReset(void);
int vitaCompanionKernelSetPanel(int on);

enum vitacompanion_charge_value
{
    VITACOMPANION_CHARGE_LIMIT,
    VITACOMPANION_CHARGE_HELD, /* 1 while the limit keeps the battery from charging */
    VITACOMPANION_CHARGE_PERCENT,
    VITACOMPANION_CHARGE_CHARGING,
    VITACOMPANION_CHARGE_ONLINE,
    VITACOMPANION_CHARGE_MILLIVOLT,
    VITACOMPANION_CHARGE_MILLIAMPERE,
    VITACOMPANION_CHARGE_TEMPERATURE, /* hundredths of a degree */
    VITACOMPANION_CHARGE_CYCLES
};

/* The percentage where charging stops, 0 for none. */
int vitaCompanionKernelSetChargeLimit(int percent);
int vitaCompanionKernelGetCharge(int what);
int vitaCompanionKernelRequestReboot(void);
int vitaCompanionKernelForceReboot(void);
int vitaCompanionKernelRecordStart(void);
int vitaCompanionKernelRecordStop(void *recording, uint32_t capacity);

#define VITACOMPANION_USB_MAX_TRANSFER (64 * 1024)
#define VITACOMPANION_USB_ACTIVE 1
#define VITACOMPANION_USB_CONNECTED 2
#define VITACOMPANION_USB_ERROR_NOT_CONNECTED ((int)0x80AA0001)
#define VITACOMPANION_USB_ERROR_TIMEOUT ((int)0x80AA0002)
#define VITACOMPANION_USB_ERROR_BUSY ((int)0x80AA0003) /* lent to an app */

int vitaCompanionKernelUsbStart(void);
int vitaCompanionKernelUsbStop(void);
int vitaCompanionKernelUsbState(void);
int vitaCompanionKernelUsbRead(void *buffer, unsigned int size,
    unsigned int timeout_us);
int vitaCompanionKernelUsbWrite(const void *buffer, unsigned int size,
    unsigned int timeout_us);
/* 1: this app borrows the line (the others get VITACOMPANION_USB_ERROR_BUSY); 0: gives it back. Kept while used
 * at least every 3 seconds. */
int vitaCompanionKernelUsbLend(int on);
