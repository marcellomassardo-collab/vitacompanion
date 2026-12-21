// vsnprintf for a plugin linked without a C library (-nostdlib): the kernel library's own one
#include <psp2/kernel/clib.h>
#include <stdarg.h>
#include <stddef.h>

int vsnprintf(char *s, size_t n, const char *format, va_list arguments)
{
    return sceClibVsnprintf(s, n, format, arguments);
}
