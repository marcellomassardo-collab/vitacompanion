"""The threads that touch files must not run before anybody else (src/file_thread.h)."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
THREADS = {
    "src/cmd.c": ["vitacompanion_cmd_thread"],
    "src/usb.c": ["vitacompanion_usb_command", "vitacompanion_usb_thread"],
    "vendor/libftpvita/ftpvita.c": [
        "FTPVita_client_thread", "FTPVita_server_thread"],
}


class FileThreadTests(unittest.TestCase):
    def test_every_file_thread_has_the_lowest_priority(self):
        for name, threads in THREADS.items():
            source = (ROOT / name).read_text(encoding="utf-8")
            for thread in threads:
                call = re.search(
                    r'sceKernelCreateThread\("%s",\s*\w+,\s*(\w+)' % thread,
                    source)
                self.assertIsNotNone(call, thread)
                self.assertEqual(call.group(1), "FILE_THREAD_PRIORITY", thread)

    def test_it_is_the_lowest_a_program_may_ask_for(self):
        header = (ROOT / "src/file_thread.h").read_text(encoding="utf-8")
        self.assertIn("#define FILE_THREAD_PRIORITY 0xBF", header)


if __name__ == "__main__":
    unittest.main()
