#pragma once

/* Run by the input thread: turns the panel off or back on as last asked. */
void vitacompanion_panel_update(void);
/* Asks for it (any context). */
void vitacompanion_panel_request(int on);
/* 1 when the panel was last asked to be off */
int vitacompanion_panel_wanted_off(void);
