#pragma once

#include <stddef.h>

/* Takes the saved limit up again (at boot). */
void charge_start(void);
void cmd_charge(char **arg_list, size_t arg_count, char *res_msg);
