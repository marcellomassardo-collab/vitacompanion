"""Runs vitaCompanionKernelUsbRead against a fake USB controller."""
import os
import pathlib
import re
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SOURCE = pathlib.Path(os.environ.get("USB_SOURCE", ROOT / "kernel" / "usb.c"))
USER_SOURCE = ROOT / "src" / "usb.c"
FUNCTIONS = ("is_connected", "vitacompanion_usb_connection_lost", "detach",
             "rx_complete", "wait_event", "cancel_receive", "keep_received",
             "receive", "vitaCompanionKernelUsbRead")

HARNESS = r"""
#include <assert.h>
#define EMPTY_READS_MAX 100
static unsigned long long last_heard;
#define ksceKernelGetSystemTimeWide() 1ull
#define VITACOMPANION_USB_ERROR_TIMEOUT ERROR_TIMEOUT
#define sceKernelDelayThread(us) ((void)(us))
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define BUFFER_SIZE 65536
#define PACKET_SIZE 512
#define EP_OUT 0
#define EP_IN 1
#define EVENT_RX 1
#define EVENT_TX 2
#define ERROR_NOT_CONNECTED -100
#define ERROR_TIMEOUT -101
#define ERROR_BUSY -102
#define SCE_EVENT_WAITOR 0
#define SCE_EVENT_WAITCLEAR_PAT 0
#define SCE_UDCD_DEVICE_REQUEST_ATTR_PHYCONT 1
#define ENTER_SYSCALL(state) ((void)(state = 0))
#define EXIT_SYSCALL(state) ((void)(state))

typedef uint32_t SceUInt32;
typedef int SceUdcdEndpoint;
typedef struct SceUdcdDeviceRequest {
    SceUdcdEndpoint *endpoint;
    void *data;
    unsigned int attributes;
    int size;
    void (*onComplete)(struct SceUdcdDeviceRequest *req);
    int transmitted;
    int returnCode;
} SceUdcdDeviceRequest;

static SceUdcdEndpoint endpoints[2];
static SceUdcdEndpoint *endpoint_out = &endpoints[EP_OUT];
static unsigned char memory[BUFFER_SIZE];
static unsigned char *rx_buffer = memory;
static int event_flag;
static int io_mutex;
static int lent;
static int locked;
static int slow_cancel; /* the controller keeps a cancelled request */
static int active = 1;
static volatile int connected = 1;
static int shared;
static int link_up = 1;
static int (*shared_connected)(void);
volatile int usb_input_lost;

static unsigned int events;
static SceUdcdDeviceRequest *queued;
static int posts;
static void (*while_waiting)(void);
static void (*after_wait)(void); /* during the wait after the next one */
static void (*after_timeout)(void);
static void (*before_cancel)(void);

static int lend_check(void) { return lent ? ERROR_BUSY : 0; }
static void ksceKernelLockMutex(int mutex, int count, void *timeout)
{
    (void)count;
    (void)timeout;
    assert(mutex == 0 && !locked);
    locked = 1;
}
static void ksceKernelUnlockMutex(int mutex, int count)
{
    (void)count;
    assert(mutex == 0 && locked);
    locked = 0;
}
static void run_once(void (**hook)(void))
{
    void (*action)(void) = *hook;

    *hook = NULL;
    if (action)
        action();
}

static void ksceKernelSetEventFlag(int flag, unsigned int bits)
{
    (void)flag;
    events |= bits;
}
static void ksceKernelClearEventFlag(int flag, unsigned int bits)
{
    (void)flag;
    events &= bits;
}
static int ksceKernelWaitEventFlag(int flag, unsigned int bits, int mode,
    unsigned int *out, SceUInt32 *timeout)
{
    (void)flag;
    (void)mode;
    (void)out;
    (void)timeout;
    if (!(events & bits))
        run_once(&while_waiting);
    if (!(events & bits))
    {
        run_once(&after_timeout);
        return -1;
    }
    events &= ~bits;
    if (after_wait)
        while_waiting = after_wait;
    after_wait = NULL;
    return 0;
}
static int ksceKernelCopyToUser(void *to, const void *from, int size)
{
    memcpy(to, from, size);
    return 0;
}
static void complete(int code, int size)
{
    SceUdcdDeviceRequest *request = queued;

    queued = NULL;
    request->returnCode = code;
    request->transmitted = size;
    request->onComplete(request);
}
static int ksceUdcdReqRecv(SceUdcdDeviceRequest *request)
{
    assert(!queued);
    queued = request;
    posts++;
    return 0;
}
static int ksceUdcdReqCancelAll(SceUdcdEndpoint *endpoint)
{
    if (endpoint != &endpoints[EP_OUT])
        return 0;
    run_once(&before_cancel);
    if (queued && !slow_cancel)
        complete(-2, 0);
    return 0;
}
"""

MAIN = r"""
static void arrive(const char *text, int size)
{
    assert(queued); /* or the host would be told to wait */
    assert(size <= queued->size);
    memset(queued->data, 0, size);
    strcpy(queued->data, text);
    complete(0, size);
}
static void block(void) { arrive("block", 512); }
static void first_part(void) { arrive("first", 384); }
static void second_part(void) { arrive("second", 128); }
static void overlapping(void)
{
    arrive("second", 512);
    strcpy((char *)rx_buffer + 128, "next");
}
static void empty(void) { complete(0, 0); }
static void failure(void) { complete(-3, 0); }
static void attach(void) { connected = 1; }
static void unplug(void) { detach(NULL); }
static void replug(void) { detach(NULL); attach(); }
static int is_link_up(void) { return link_up; }

static char out[BUFFER_SIZE];

static int read_usb(unsigned int size)
{
    memset(out, 0, sizeof(out));
    return vitaCompanionKernelUsbRead(out, size, 1000);
}
static void expect(unsigned int size, int result, const char *text)
{
    int got = read_usb(size);

    if (got != result || strcmp(out, text))
    {
        printf("expected %d '%s', got %d '%s'\n", result, text, got, out);
        exit(1);
    }
}
#define BLOCK() expect(512, 512, "block")
#define NOTHING() expect(512, ERROR_TIMEOUT, "")

int main(void)
{
SCENARIO
    return 0;
}
"""


def function(source, name):
    return re.search(r"^(?:static )?\w+ %s\([^;{]*\)\n\{.*?^\}" % name, source,
                     re.M | re.S).group(0)


def extract(source):
    """The receive state and the functions under test, as they are."""
    parts = [m.group(0) for m in re.finditer(
        r"^static [^()*\n]*\brx_\w+;", source, re.M)]
    parts += [function(source, name) for name in FUNCTIONS]
    return "\n".join(parts)


class UsbReadTests(unittest.TestCase):
    def run_scenario(self, scenario):
        code = HARNESS + extract(SOURCE.read_text(encoding="utf-8")) + \
            function(USER_SOURCE.read_text(encoding="utf-8"),
                     "receive_data") + MAIN.replace("SCENARIO", scenario)
        with tempfile.TemporaryDirectory() as directory:
            source = pathlib.Path(directory) / "read.c"
            program = pathlib.Path(directory) / "read"
            source.write_text(code, encoding="utf-8")
            subprocess.run([os.environ.get("CC", "cc"), "-std=gnu99", "-Wall",
                            "-Wno-unused", str(source), "-o", str(program)],
                           check=True)
            result = subprocess.run([str(program)], capture_output=True,
                                    text=True)
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)

    def test_data_during_a_read(self):
        self.run_scenario("while_waiting = block; BLOCK(); NOTHING();")

    def test_timed_out_request_stays_queued(self):
        self.run_scenario("""
            NOTHING(); NOTHING(); assert(posts == 1);
            while_waiting = block; BLOCK(); assert(posts == 1);""")

    def test_data_between_two_reads(self):
        self.run_scenario("""
            NOTHING(); block(); BLOCK(); assert(posts == 1); NOTHING();""")

    def test_data_just_after_the_timeout(self):
        self.run_scenario("after_timeout = block; NOTHING(); BLOCK();")

    def test_data_between_reads_of_different_sizes(self):
        self.run_scenario("""
            NOTHING(); block(); expect(65536, 512, "block");
            expect(65536, ERROR_TIMEOUT, "");
            while_waiting = block; BLOCK();""")

    def test_data_just_before_the_cancel(self):
        self.run_scenario("""
            NOTHING(); before_cancel = block;
            expect(65536, 512, "block");""")

    def test_data_that_does_not_fit_is_kept(self):
        self.run_scenario("""
            expect(65536, ERROR_TIMEOUT, ""); arrive("long", 1024);
            expect(512, 512, "long"); expect(512, 512, "");
            NOTHING(); while_waiting = block; BLOCK();""")

    def test_request_cut_into_packets(self):
        """macOS sends 512 bytes as a packet of 384 and one of 128."""
        self.run_scenario("""
            while_waiting = first_part; after_wait = second_part;
            assert(receive_data(out, 512, 1000) == 0);
            assert(!strcmp(out, "first") && !strcmp(out + 384, "second"));
            NOTHING();""")

    def test_packet_with_the_start_of_the_next_request(self):
        self.run_scenario("""
            while_waiting = first_part; after_wait = overlapping;
            assert(receive_data(out, 512, 1000) == 0);
            assert(!strcmp(out, "first") && !strcmp(out + 384, "second"));
            expect(512, 384, "next"); NOTHING();""")

    def test_kept_data_from_before_a_replug_is_dropped(self):
        self.run_scenario("""
            expect(65536, ERROR_TIMEOUT, ""); arrive("long", 1024);
            expect(512, 512, "long"); replug(); NOTHING();""")

    def test_empty_packet_and_failure_between_two_reads(self):
        self.run_scenario("""
            NOTHING(); empty(); expect(512, 0, "");
            NOTHING(); failure(); expect(512, -3, "");
            while_waiting = block; BLOCK();""")

    def test_data_from_before_a_replug_is_dropped(self):
        self.run_scenario("""
            NOTHING(); block(); replug(); NOTHING();
            while_waiting = block; BLOCK();""")

    def test_unplugged_while_waiting(self):
        self.run_scenario("""
            while_waiting = unplug; expect(512, ERROR_NOT_CONNECTED, "");
            expect(512, ERROR_NOT_CONNECTED, "");
            attach(); while_waiting = block; BLOCK();""")

    def test_replugged_while_waiting(self):
        self.run_scenario("""
            while_waiting = replug; expect(512, ERROR_NOT_CONNECTED, "");
            NOTHING(); while_waiting = block; BLOCK();""")

    def test_data_from_before_a_replug_with_vitastream(self):
        self.run_scenario("""
            shared = 1; shared_connected = is_link_up;
            NOTHING(); block();
            link_up = 0; vitacompanion_usb_connection_lost(); link_up = 1;
            NOTHING(); while_waiting = block; BLOCK();""")

    def test_lent_line(self):
        self.run_scenario("""
            NOTHING(); lent = 1; expect(512, ERROR_BUSY, ""); block();
            expect(512, ERROR_BUSY, ""); lent = 0; BLOCK();""")

    def test_late_event_of_an_earlier_request(self):
        self.run_scenario("""
            NOTHING(); events |= EVENT_RX; NOTHING(); block(); BLOCK();""")

    def test_request_the_controller_keeps_is_not_reused(self):
        self.run_scenario("""
            NOTHING(); slow_cancel = 1;
            expect(65536, ERROR_TIMEOUT, ""); assert(posts == 1);
            slow_cancel = 0; expect(65536, ERROR_TIMEOUT, "");
            assert(posts == 2); while_waiting = block;
            expect(65536, 512, "block");""")

    def test_request_kept_through_a_replug_is_dropped_later(self):
        self.run_scenario("""
            NOTHING(); slow_cancel = 1; replug();
            expect(512, ERROR_NOT_CONNECTED, ""); assert(posts == 1);
            block(); slow_cancel = 0; NOTHING(); assert(posts == 2);
            while_waiting = block; BLOCK();""")


def build_and_run(code, *extra):
    with tempfile.TemporaryDirectory() as directory:
        source = pathlib.Path(directory) / "command.c"
        program = pathlib.Path(directory) / "command.exe"
        source.write_text(code, encoding="utf-8")
        subprocess.run([os.environ.get("CC", "cc"), "-std=gnu99", "-Wall",
                        "-I", str(ROOT / "src"), "-I", str(ROOT / "include"),
                        str(source), *map(str, extra), "-o", str(program)],
                       check=True)
        subprocess.run([str(program)], check=True, timeout=20)


class UsbCommandTests(unittest.TestCase):
    def test_longest_response_fits(self):
        """cmd_handle writes up to CMD_RES_MAX bytes, whoever calls it."""
        user = USER_SOURCE.read_text(encoding="utf-8")
        job = user[user.index("typedef struct\n{\n    SceUID thread;"):]
        job = job[:job.index("} command_job;") + len("} command_job;")]
        size = [line for line in user.splitlines()
                if line.startswith("#define CMD_RESPONSE_SIZE")]
        build_and_run(r"""
#include <assert.h>
#include <string.h>
#include "cmd.h"
#include "cmd_definitions.h"
#include "command_limits.h"
#define BLOCK_SIZE 512
typedef int SceUID;
""" + "\n".join(size) + "\n" + job + r"""
static struct { command_job job; unsigned char guard[CMD_RES_MAX]; } memory;
void nosleep_activity(void) {}
static void long_response(char **args, size_t count, char *response)
{
    (void)args; (void)count;
    memset(response, 'x', CMD_RESPONSE_MAX - 1);
    response[CMD_RESPONSE_MAX - 1] = 0;
}
const cmd_definition *cmd_get_definition(char *name)
{
    static const cmd_definition definition = {
        .name = "long", .executor = long_response};
    return strcmp(name, "long") ? NULL : &definition;
}
int main(void)
{
    unsigned int i;
    strcpy(memory.job.command, "long; long");
    memset(memory.guard, 0xA5, sizeof(memory.guard));
    cmd_handle(memory.job.command, strlen(memory.job.command),
        memory.job.response);
    for (i = 0; i < sizeof(memory.guard); ++i)
        if (memory.guard[i] != 0xA5) return 1;
    return strlen(memory.job.response) == CMD_RES_MAX - 1 ? 0 : 2;
}
""", ROOT / "src" / "cmd_dispatch.c", ROOT / "src" / "parser.c")

    def test_empty_reads_end(self):
        """Empty packets for ever: the thread pauses, then gives up."""
        build_and_run(r"""
#include <string.h>
#define EMPTY_READS_MAX 100
#define VITACOMPANION_USB_ERROR_TIMEOUT -7
static int reads, pauses, empty_first;
static int vitaCompanionKernelUsbRead(void *p, unsigned int n, unsigned int t)
{
    (void)t;
    if (++reads > 100000) return -99;
    if (reads <= empty_first) return 0;
    memset(p, 'a', n > 7 ? 7 : n);
    return n > 7 ? 7 : n;
}
static int sceKernelDelayThread(int us) { (void)us; pauses++; return 0; }
""" + function(USER_SOURCE.read_text(encoding="utf-8"), "receive_data") + r"""
int main(void)
{
    char data[512];
    empty_first = 1 << 30;
    if (receive_data(data, 512, 1) != -7 || pauses != 100) return 1;
    reads = pauses = 0; empty_first = 5;
    if (receive_data(data, 512, 1) != 0 || pauses != 5) return 2;
    return data[511] == 'a' ? 0 : 3;
}
""")


class UsbSendTests(unittest.TestCase):
    def test_every_piece_ends_with_a_short_packet(self):
        """macOS shows nothing to programs before a short packet."""
        code = r"""
#include <assert.h>
#include <string.h>
#define BLOCK_SIZE 512
static unsigned char stream[8192];
static unsigned int sent, last;
static int send_all(const void *data, unsigned int size)
{
    if (size)
    {
        memcpy(stream + sent, data, size);
        sent += size;
        last = size;
    }
    return 0;
}
""" + function(USER_SOURCE.read_text(encoding="utf-8"), "send_piece") + r"""
int main(void)
{
    static const unsigned int sizes[] = {1, 511, 512, 513, 5119, 5120};
    unsigned char data[5120];
    unsigned int i;

    for (i = 0; i < sizeof(data); ++i)
        data[i] = i * 7 + i / 256;
    for (i = 0; i < sizeof(sizes) / sizeof(sizes[0]); ++i)
    {
        sent = last = 0;
        assert(send_piece(data, sizes[i]) == 0);
        assert(sent == sizes[i] && !memcmp(stream, data, sent));
        assert(last % BLOCK_SIZE != 0);
    }
    return 0;
}
"""
        with tempfile.TemporaryDirectory() as directory:
            source = pathlib.Path(directory) / "send.c"
            program = pathlib.Path(directory) / "send"
            source.write_text(code, encoding="utf-8")
            subprocess.run([os.environ.get("CC", "cc"), "-std=gnu99", "-Wall",
                            str(source), "-o", str(program)], check=True)
            subprocess.run([str(program)], check=True)


class UsbBufferTests(unittest.TestCase):
    def test_allocation_and_send_limit(self):
        kernel = SOURCE.read_text(encoding="utf-8")
        user = USER_SOURCE.read_text(encoding="utf-8")
        code = r"""
#include <assert.h>
#include <stdint.h>
#include <string.h>
#include <vitacompanion_kernel.h>

#define BUFFER_SIZE VITACOMPANION_USB_MAX_TRANSFER
#define SCE_KERNEL_ALLOC_MEMBLOCK_ATTR_PHYCONT 1
#define SCE_KERNEL_ALLOC_MEMBLOCK_ATTR_HAS_ALIGNMENT 2
#define WRITE_TIMEOUT_US 1000
typedef int SceUID;
typedef struct { unsigned int size, attr, alignment; }
    SceKernelAllocMemBlockKernelOpt;

static SceUID rx_uid = -1, tx_uid = -1;
static unsigned char *rx_buffer, *tx_buffer;
static unsigned char blocks[2][BUFFER_SIZE];
static unsigned int sizes[2];
static int calls, live, fail_alloc = -1, fail_base = -1;

static int ksceKernelAllocMemBlock(const char *name, unsigned int type,
    unsigned int size, SceKernelAllocMemBlockKernelOpt *opt)
{
    int index = calls++;

    (void)name;
    assert(type == 0x10208006 && opt->alignment == 0x1000 && opt->attr == 3);
    if (index == fail_alloc)
        return -5;
    sizes[index] = size;
    live++;
    return index; /* 0 is a valid UID here */
}
static int ksceKernelGetMemBlockBase(SceUID uid, void **base)
{
    if (uid == fail_base)
        return -6;
    *base = blocks[uid];
    return 0;
}
static int ksceKernelFreeMemBlock(SceUID uid)
{
    assert(uid >= 0);
    live--;
    return 0;
}

static unsigned char sent[3 * VITACOMPANION_USB_MAX_SEND];
static unsigned int total;
int vitaCompanionKernelUsbWrite(const void *data, unsigned int size,
    unsigned int timeout_us)
{
    (void)timeout_us;
    assert(size > 0 && size <= VITACOMPANION_USB_MAX_SEND);
    memcpy(sent + total, data, size);
    total += size;
    return size;
}
""" + "\n".join(function(kernel, name) for name in (
            "alloc_buffer", "free_buffers", "alloc_buffers")) + \
            function(user, "send_all") + r"""
static void fails(int alloc, int base, int error)
{
    calls = 0;
    fail_alloc = alloc;
    fail_base = base;
    assert(alloc_buffers() == error);
    assert(live == 0 && rx_uid == -1 && tx_uid == -1);
}
int main(void)
{
    static unsigned char data[2 * VITACOMPANION_USB_MAX_SEND + 1];
    unsigned int i;

    fails(0, -1, -5);
    fails(1, -1, -5);
    fails(-1, 0, -6);
    fails(-1, 1, -6);

    calls = 0;
    fail_base = -1;
    assert(alloc_buffers() == 0 && alloc_buffers() == 0);
    assert(calls == 2 && live == 2);
    assert(rx_buffer == blocks[0] && tx_buffer == blocks[1]);
    assert(sizes[0] == BUFFER_SIZE && sizes[1] == VITACOMPANION_USB_MAX_SEND);
    free_buffers();
    free_buffers();
    assert(live == 0);

    for (i = 0; i < sizeof(data); ++i)
        data[i] = i * 7 + i / 256;
    assert(send_all(data, sizeof(data)) == 0);
    assert(total == sizeof(data) && !memcmp(sent, data, total));
    return 0;
}
"""
        with tempfile.TemporaryDirectory() as directory:
            source = pathlib.Path(directory) / "buffers.c"
            program = pathlib.Path(directory) / "buffers"
            source.write_text(code, encoding="utf-8")
            subprocess.run([os.environ.get("CC", "cc"), "-std=gnu99", "-Wall",
                            "-I", str(ROOT / "include"), str(source),
                            "-o", str(program)], check=True)
            subprocess.run([str(program)], check=True)

    def test_kernel_refuses_more_than_the_send_buffer(self):
        write = function(SOURCE.read_text(encoding="utf-8"),
                         "vitaCompanionKernelUsbWrite")
        self.assertIn("size > VITACOMPANION_USB_MAX_SEND", write)


if __name__ == "__main__":
    unittest.main()
