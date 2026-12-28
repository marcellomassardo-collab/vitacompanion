#pragma once

#include <psp2kern/types.h>

int vitacompanion_usb_init(void);
void vitacompanion_usb_term(void);

/* Is a PC on the cable? */
int vitacompanion_usb_connected(void);

/* The PC link dropped: what it sent and was not read yet is thrown away. */
void vitacompanion_usb_connection_lost(void);
/* when the PC last sent something (kernel system time) */
SceUInt64 vitacompanion_usb_last_heard(void);

/* Set when the PC link drops: the input thread lets go of every held button. */
extern volatile int usb_input_lost;
