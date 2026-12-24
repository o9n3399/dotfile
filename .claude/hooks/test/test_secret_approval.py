import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "script"))

import secret_approval


class SecretApprovalTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        patch = mock.patch.object(secret_approval, "ROOT", os.path.join(temp.name, "state"))
        patch.start()
        self.addCleanup(patch.stop)

    def entries(self):
        return [os.path.join(d, n) for d, _, names in os.walk(secret_approval.ROOT) for n in names]

    def test_promote_moves_pending_to_approved(self):
        secret_approval.add_pending("s", "t", ["/w/.env"])
        self.assertFalse(secret_approval.is_approved("s", "/w/.env"))
        secret_approval.promote("s", "t")
        self.assertTrue(secret_approval.is_approved("s", "/w/.env"))
        self.assertEqual([os.path.basename(e).split("-")[0] for e in self.entries()], ["approved"])

    def test_files_are_private(self):
        secret_approval.add_pending("s", "t", ["/w/.env"])
        entry = self.entries()[0]
        self.assertEqual(os.stat(entry).st_mode & 0o777, 0o600)
        self.assertEqual(os.stat(os.path.dirname(entry)).st_mode & 0o777, 0o700)
        self.assertEqual(os.stat(secret_approval.ROOT).st_mode & 0o777, 0o700)

    def test_invalid_ids_are_ignored(self):
        for session_id, tool_use_id in ((None, "t"), ("s", None), ("", "t"), (1, "t")):
            with self.subTest(session_id=session_id, tool_use_id=tool_use_id):
                secret_approval.add_pending(session_id, tool_use_id, ["/w/.env"])
                secret_approval.promote(session_id, tool_use_id)
        self.assertEqual(self.entries(), [])

    def test_corrupt_approval_is_not_approved(self):
        secret_approval.add_pending("s", "t", ["/w/.env"])
        secret_approval.promote("s", "t")
        with open(self.entries()[0], "w") as f:
            f.write('"/w/other"')
        self.assertFalse(secret_approval.is_approved("s", "/w/.env"))

    def test_unwritable_root_does_not_crash(self):
        with open(secret_approval.ROOT, "w"):
            pass
        secret_approval.add_pending("s", "t", ["/w/.env"])
        secret_approval.promote("s", "t")
        secret_approval.end_session("s")
        self.assertFalse(secret_approval.is_approved("s", "/w/.env"))


if __name__ == "__main__":
    unittest.main()
