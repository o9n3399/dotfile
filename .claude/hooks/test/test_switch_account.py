import json
import os
import subprocess
import tempfile
import time
import unittest

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "script", "switch-account.sh")
ALPHA = "alpha@example.test"
BETA = "beta@example.test"


def oauth(name):
    return {
        "accessToken": f"tok-{name}-access",
        "refreshToken": f"ref-{name}",
        "expiresAt": (int(time.time()) + 3600) * 1000,
        "scopes": ["user:inference"],
    }


def write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump(data, f)


class SwitchAccountTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = os.path.realpath(self.tmp.name)
        self.home = os.path.join(self.root, "home")
        self.config = os.path.join(self.home, ".claude")
        self.store = os.path.join(self.config, "account")
        self.args_file = os.path.join(self.root, "claude-args")
        self.proj = os.path.join(self.root, "proj")
        self.deep = os.path.join(self.proj, "svc", "src")
        self.handoff = os.path.join(self.proj, ".dev-plan", "handoff.md")
        self.outputs = []

        write_json(os.path.join(self.config, ".credentials.json"), {"claudeAiOauth": oauth("alpha")})
        write_json(
            os.path.join(self.home, ".claude.json"),
            {"oauthAccount": {"accountUuid": "uuid-alpha", "emailAddress": ALPHA}},
        )
        for name, email in (("alpha", ALPHA), ("beta", BETA)):
            write_json(os.path.join(self.store, f"{email}.credentials.json"), oauth(name))
            write_json(
                os.path.join(self.store, f"{email}.profile.json"),
                {"accountUuid": f"uuid-{name}", "emailAddress": email},
            )
        with open(os.path.join(self.store, "current"), "w") as f:
            f.write(ALPHA + "\n")

        bindir = os.path.join(self.root, "bin")
        os.makedirs(bindir)
        fake = os.path.join(bindir, "claude")
        with open(fake, "w") as f:
            f.write('#!/usr/bin/env bash\n{ pwd; printf \'%s\\n\' "$@"; } > "$CLAUDE_ARGS_FILE"\n')
        os.chmod(fake, 0o755)

        os.makedirs(self.deep)
        os.makedirs(os.path.join(self.proj, ".git"))

    def tearDown(self):
        for out in self.outputs:
            self.assertNotIn("tok-", out)
            self.assertNotIn("ref-", out)
        self.tmp.cleanup()

    def make_handoff(self, path=None):
        path = path or self.handoff
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write("# handoff\n")

    def run_script(self, *args, cwd=None, with_claude=True):
        dirs = os.environ["PATH"].split(os.pathsep)
        if with_claude:
            dirs = [os.path.join(self.root, "bin")] + dirs
        else:
            dirs = [d for d in dirs if not os.access(os.path.join(d, "claude"), os.X_OK)]
        env = {
            "PATH": os.pathsep.join(dirs),
            "HOME": self.home,
            "CLAUDE_CONFIG_DIR": self.config,
            "CLAUDE_ARGS_FILE": self.args_file,
            "CLAUDE_OAUTH_TOKEN_URL": "http://127.0.0.1:9/",
        }
        r = subprocess.run(["bash", SCRIPT, *args], capture_output=True, text=True, env=env, cwd=cwd or self.deep)
        self.outputs += [r.stdout, r.stderr]
        return r

    def active_token(self):
        with open(os.path.join(self.config, ".credentials.json")) as f:
            return json.load(f)["claudeAiOauth"]["accessToken"]

    def claude_args(self):
        if not os.path.exists(self.args_file):
            return None
        with open(self.args_file) as f:
            return f.read().splitlines()

    def assert_exec(self, r, cwd, handoff):
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.claude_args(), [cwd, f"Read {handoff} and continue from its next step."])
        self.assertEqual(self.active_token(), "tok-beta-access")

    def test_no_flag_switches_and_prints_hint(self):
        self.make_handoff()
        r = self.run_script("--switch", BETA)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn(f"Switched: {ALPHA} -> {BETA}", r.stdout)
        self.assertIn("/handoff", r.stdout)
        self.assertIn("--handoff", r.stdout)
        self.assertIsNone(self.claude_args())
        self.assertEqual(self.active_token(), "tok-beta-access")

    def test_switch_handoff_execs_claude_from_deep_cwd(self):
        self.make_handoff()
        self.assert_exec(self.run_script("--switch", "--handoff", BETA), self.deep, self.handoff)

    def test_handoff_alone_switches_to_next_account(self):
        self.make_handoff()
        self.assert_exec(self.run_script("--handoff"), self.deep, self.handoff)

    def assert_handoff_args(self, *args):
        self.make_handoff()
        self.assert_exec(self.run_script(*args), self.deep, self.handoff)

    def test_long_flag_with_partial_email(self):
        self.assert_handoff_args("--handoff", "beta")

    def test_short_flag(self):
        self.assert_handoff_args("-H", "beta")

    def test_flag_last(self):
        self.assert_handoff_args("--switch", "beta", "--handoff")

    def test_git_only_root_names_expected_path(self):
        r = self.run_script("--switch", "--handoff", BETA)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("no handoff", r.stdout.lower())
        self.assertIn(self.handoff, r.stdout)
        self.assertIsNone(self.claude_args())

    def test_git_file_root_found(self):
        os.rmdir(os.path.join(self.proj, ".git"))
        with open(os.path.join(self.proj, ".git"), "w") as f:
            f.write("gitdir: elsewhere\n")
        self.make_handoff()
        self.assert_exec(self.run_script("--switch", "--handoff", BETA), self.deep, self.handoff)

    def test_missing_claude_fails_before_swap(self):
        self.make_handoff()
        r = self.run_script("--switch", "--handoff", BETA, with_claude=False)
        self.assertEqual(r.returncode, 1)
        self.assertIn("claude", r.stderr)
        self.assertEqual(self.active_token(), "tok-alpha-access")

    def test_path_with_spaces_is_one_argument(self):
        spaced = os.path.join(self.root, "my proj")
        deep = os.path.join(spaced, "svc")
        os.makedirs(os.path.join(spaced, ".git"))
        os.makedirs(deep)
        handoff = os.path.join(spaced, ".dev-plan", "handoff.md")
        self.make_handoff(handoff)
        self.assert_exec(self.run_script("--switch", "--handoff", BETA, cwd=deep), deep, handoff)

    def test_nearest_root_wins(self):
        self.make_handoff()
        inner = os.path.join(self.proj, "svc")
        os.makedirs(os.path.join(inner, ".git"))
        r = self.run_script("--switch", "--handoff", BETA)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("no handoff", r.stdout.lower())
        self.assertIsNone(self.claude_args())

    def test_no_marker_falls_back_to_cwd(self):
        bare = os.path.join(self.root, "bare")
        os.makedirs(bare)
        handoff = os.path.join(bare, ".dev-plan", "handoff.md")
        self.make_handoff(handoff)
        self.assert_exec(self.run_script("--switch", "--handoff", BETA, cwd=bare), bare, handoff)

    def test_no_marker_empty_dir_not_found(self):
        empty = os.path.join(self.root, "empty")
        os.makedirs(empty)
        r = self.run_script("--switch", "--handoff", BETA, cwd=empty)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("no handoff", r.stdout.lower())
        self.assertIsNone(self.claude_args())

    def test_absent_handoff_switches_and_hints(self):
        r = self.run_script("--switch", "--handoff", BETA)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("no handoff", r.stdout.lower())
        self.assertIn("claude -c", r.stdout)
        self.assertIsNone(self.claude_args())
        self.assertEqual(self.active_token(), "tok-beta-access")

    def test_already_active_does_not_launch(self):
        self.make_handoff()
        r = self.run_script("--switch", "--handoff", ALPHA)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Already on", r.stdout)
        self.assertIsNone(self.claude_args())

    def test_handoff_rejected_for_save_and_status(self):
        for flag in ("--save", "--status"):
            with self.subTest(flag=flag):
                r = self.run_script(flag, "--handoff")
                self.assertEqual(r.returncode, 1)
                self.assertIn("--handoff", r.stderr)

    def test_two_emails_still_rejected(self):
        r = self.run_script("--switch", "a", "b")
        self.assertEqual(r.returncode, 1)

    def test_help_mentions_handoff(self):
        r = self.run_script("--help")
        self.assertEqual(r.returncode, 0)
        self.assertIn("--handoff", r.stdout)


if __name__ == "__main__":
    unittest.main()
