// vsnprintf for a plugin linked without a C library (-nostdlib): the kernel library's own one
#include <psp2/kernel/clib.h>
#include <stdarg.h>
#include <stddef.h>

/* (plugin.c; GCC only sometimes turns it into something else) */
__attribute__((weak)) char *strcat(char *s, const char *more)
{
    char *end = s;

    while (*end)
        ++end;
    while ((*end++ = *more++))
        ;
    return s;
}

int vsnprintf(char *s, size_t n, const char *format, va_list arguments)
{
    return sceClibVsnprintf(s, n, format, arguments);
}
