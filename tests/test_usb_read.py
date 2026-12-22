"""vitaCompanionKernelUsbRead against a controller that completes requests at chosen moments."""
import os
import pathlib
import re
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SOURCE = pathlib.Path(os.environ.get("USB_SOURCE", ROOT / "kernel" / "usb.c"))

HARNESS = r"""
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#define BUFFER_SIZE 65536
#define EVENT_RX 1
#define ERROR_NOT_CONNECTED -100
#define ERROR_TIMEOUT -101
#define ERROR_BUSY -102
#define ENTER_SYSCALL(s) ((void)(s = 0))
#define EXIT_SYSCALL(s) ((void)(s))
#define SCE_UDCD_DEVICE_REQUEST_ATTR_PHYCONT 1
typedef struct Request { void *endpoint, *data; int attributes, size, transmitted, returnCode;
    void (*onComplete)(struct Request *); } SceUdcdDeviceRequest;
static void *endpoint_out;
static unsigned char memory[BUFFER_SIZE], *rx_buffer = memory;
static int active = 1, event, posts, lent;
static int io_mutex, event_flag;
static volatile int rx_posted;
static int rx_unread;
static unsigned int rx_posted_size;
static SceUdcdDeviceRequest rx_request;
static const char *while_waiting; /* arrives during the next wait */
static int is_connected(void) { return 1; }
static int lend_check(void) { return lent ? ERROR_BUSY : 0; }
static void ksceKernelLockMutex(int m, int n, void *t) { (void)m; (void)n; (void)t; }
static void ksceKernelUnlockMutex(int m, int n) { (void)m; (void)n; }
static void ksceKernelClearEventFlag(int f, unsigned bits) { (void)f; event &= (int)bits; }
static int ksceKernelCopyToUser(void *d, const void *s, int n) { memcpy(d, s, n); return 0; }
static void rx_complete(SceUdcdDeviceRequest *r) { (void)r; rx_posted = 0; event |= EVENT_RX; }
static int ksceUdcdReqRecv(SceUdcdDeviceRequest *r) { (void)r; posts++; return 0; }
static void ksceUdcdReqCancelAll(void *e) { (void)e;
    if (rx_posted) { rx_request.returnCode = -3; rx_request.onComplete(&rx_request); } }
static void arrives(const char *text)
{
    if (!rx_posted) { printf("no request queued\n"); return; }
    rx_request.transmitted = (int)strlen(text) + 1;
    memcpy(rx_request.data, text, rx_request.transmitted);
    rx_request.returnCode = 0;
    rx_request.onComplete(&rx_request);
}
static int wait_event(unsigned bit, unsigned timeout)
{
    (void)timeout;
    if (while_waiting) { const char *t = while_waiting; while_waiting = 0; arrives(t); }
    if (!(event & (int)bit)) return -1;
    event &= ~(int)bit;
    return 0;
}
"""

MAIN = r"""
static void read_print(unsigned size)
{
    char out[BUFFER_SIZE] = "";
    int r = vitaCompanionKernelUsbRead(out, size, 1000);
    printf("%d %s\n", r, r > 0 ? out : "-");
}
int main(void)
{
    while_waiting = "one";
    read_print(512);
    read_print(512);           /* nothing: times out, stays queued */
    arrives("two");            /* between two reads */
    read_print(512);
    read_print(512);
    while_waiting = "three";
    read_print(512);
    read_print(512);
    arrives("four");           /* taken by a reader that asks for more */
    read_print(65536);
    read_print(512);
    while_waiting = "five";    /* a queued read of another size: cancelled, queued again */
    read_print(512);
    lent = 1;
    read_print(512);
    lent = 0;
    event |= EVENT_RX;         /* late event of an earlier request */
    read_print(512);
    arrives("six");
    read_print(512);
    return 0;
}
"""

EXPECTED = ["4 one", "-101 -", "4 two", "-101 -", "6 three", "-101 -", "5 four", "-101 -", "5 five", "-102 -",
            "-101 -", "4 six"]


class UsbReadTests(unittest.TestCase):
    def test_what_arrives_between_two_reads_is_not_lost(self):
        source = SOURCE.read_text(encoding="utf-8")
        function = re.search(r"^int vitaCompanionKernelUsbRead\(.*?^}\n", source, re.M | re.S).group(0)
        with tempfile.TemporaryDirectory() as tmp:
            c = pathlib.Path(tmp) / "read.c"
            exe = pathlib.Path(tmp) / "read.exe"
            c.write_text(HARNESS + function + MAIN, encoding="utf-8")
            subprocess.run([os.environ.get("CC", "cc"), "-Wall", "-Wno-unused", str(c), "-o", str(exe)], check=True)
            out = subprocess.run([str(exe)], capture_output=True, text=True, check=True).stdout.splitlines()
        self.assertEqual(EXPECTED, out)


if __name__ == "__main__":
    unittest.main()
