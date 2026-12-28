#ifndef FILE_THREAD_H
#define FILE_THREAD_H

/* The priority of every thread that opens, lists or writes files.
 *
 * These threads share the shell's core with threads of a lower priority, some
 * of other plugins. When one of those is interrupted in the middle of a file
 * operation it keeps the file system's lock, and the system's code waits for
 * that lock without sleeping: a thread that runs before it waits for ever, the
 * owner never gets to run again, and the whole shell stops. So ours never run
 * before anybody else. The same priority is not enough either, equals do not take
 * turns: this is the lowest a program may ask for. */
#define FILE_THREAD_PRIORITY 0xBF

#endif
