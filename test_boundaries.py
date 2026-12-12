import unittest
import stat
from types import SimpleNamespace
from unittest.mock import patch

from lab.observe import checked_namespace, checked_socket
from live import call


class LabBoundaries(unittest.TestCase):
    def test_namespace(self):
        self.assertEqual(checked_namespace("vs-h-123"), "vs-h-123")
        for value in ["vs-h-0", "vs-h-1 extra", "vs-h-1\n", "vs-h-1٢"]:
            with self.assertRaises(ValueError):
                checked_namespace(value)

    def test_unexpected_socket(self):
        for value in ["-h", "/tmp/other.ctl", "/tmp/tmp.1234567890/cloud.ctl"]:
            with self.assertRaises(ValueError):
                checked_socket(value)

    @patch("lab.observe.tempfile.gettempdir", return_value="/run")
    @patch("lab.observe.Path.lstat")
    def test_private_runtime(self, lstat, tempdir):
        path = "/run/tmp.ABCDef1234/hospital.ctl"
        for owner, mode in [(1, 0o700), (0, 0o777), (0, 0o755)]:
            lstat.return_value = SimpleNamespace(st_uid=owner, st_mode=stat.S_IFDIR | mode)
            with self.assertRaises(ValueError):
                checked_socket(path)
        lstat.side_effect = [SimpleNamespace(st_uid=0, st_mode=stat.S_IFDIR | 0o700),
                             SimpleNamespace(st_mode=stat.S_IFSOCK)]
        self.assertEqual(checked_socket(path), path)

    @patch("live.HTTPConnection")
    def test_only_lab_services(self, connection):
        for url in ["http://127.0.0.1:9999/diagnose", "http://example.invalid/"]:
            with self.assertRaises(ValueError):
                call(url)
        connection.assert_not_called()

    @patch("live.HTTPConnection")
    def test_no_redirect(self, connection):
        client = connection.return_value
        client.getresponse.return_value.status = 302
        with self.assertRaises(RuntimeError):
            call("http://127.0.0.1:8000/diagnose", b"{}")
        client.request.assert_called_once()
        client.close.assert_called_once()

class ExportTests(unittest.TestCase):
    def test_local_json(self):
        from monitoring import read_export
        from pathlib import Path
        self.assertIsInstance(read_export(Path("runbooks.json")), list)

    def test_outside_or_invalid(self):
        from monitoring import read_export
        from pathlib import Path
        for path in [Path("../state.json"), Path("runbooks.json").resolve(), Path("app.py")]:
            with self.assertRaises(ValueError):
                read_export(path)
