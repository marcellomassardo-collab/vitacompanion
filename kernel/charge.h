#pragma once

/* Run by the input thread: stops and starts the charging as the limit asks. */
void vitacompanion_charge_update(void);

/* The limit in percent, 0 for none (any context). */
void vitacompanion_charge_set_limit(int percent);

/* One value of enum vitacompanion_charge_value. */
int vitacompanion_charge_get(int what);

/* Lets the battery charge again (the plugin is stopping). */
void vitacompanion_charge_end(void);
