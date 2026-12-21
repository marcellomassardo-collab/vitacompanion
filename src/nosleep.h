#pragma once

#include <stdbool.h>

int nosleep_start(void);
void nosleep_end(void);
void nosleep_set_enabled(bool enabled);
bool nosleep_is_enabled(void);
/* auto: awake for 10 minutes after the PC last used the link (the default) */
void nosleep_set_auto(void);
bool nosleep_is_auto(void);
/* the PC used the link: a command, a USB request */
void nosleep_activity(void);
