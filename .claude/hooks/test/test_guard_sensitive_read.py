import json
import os
import subprocess
import tempfile
import unittest

HOOK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "script", "guard-sensitive-read.py")


class GuardSensitiveReadTest(unittest.TestCase):
    def run_hook(self, tool, **tool_input):
        env = {"PATH": os.environ["PATH"]}
        payload = {"tool_name": tool, "tool_input": tool_input}
        return subprocess.run(["python3", HOOK], input=json.dumps(payload), capture_output=True, text=True, env=env).returncode

    def test_read_under_env_dir_blocked(self):
        self.assertEqual(self.run_hook("Read", file_path="/w/code/tst/.env/prod/clickhouse"), 2)

    def test_read_env_file_blocked(self):
        self.assertEqual(self.run_hook("Read", file_path="/w/code/tst/ticket-service/.env"), 2)

    def test_read_lookalikes_allowed(self):
        for path in ("/w/code/tst/env.md", "/w/code/tst/.env.example", "/w/.envrc/x"):
            with self.subTest(path=path):
                self.assertEqual(self.run_hook("Read", file_path=path), 0)

    def test_read_symlink_into_env_dir_blocked(self):
        with tempfile.TemporaryDirectory() as tmp:
            real = os.path.join(tmp, "proj", ".env", "prod")
            os.makedirs(real)
            open(os.path.join(real, "clickhouse"), "w").close()
            link = os.path.join(tmp, "link")
            os.symlink(os.path.join(real, "clickhouse"), link)
            dirlink = os.path.join(tmp, "dirlink")
            os.symlink(os.path.join(tmp, "proj", ".env"), dirlink)
            self.assertEqual(self.run_hook("Read", file_path=link), 2)
            self.assertEqual(self.run_hook("Read", file_path=os.path.join(dirlink, "prod", "clickhouse")), 2)

    def test_grep_under_env_dir_blocked(self):
        self.assertEqual(self.run_hook("Grep", pattern="CH_", path="/w/code/tst/.env/prod"), 2)
        self.assertEqual(self.run_hook("Grep", pattern="CH_", path="/w/code/tst/.env"), 2)
        self.assertEqual(self.run_hook("Grep", pattern="CH_", path="/w/code/tst/.env/prod/clickhouse"), 2)

    def test_grep_env_glob_blocked(self):
        self.assertEqual(self.run_hook("Grep", pattern="CH_", path="/w/code/tst", glob="**/.env/**"), 2)
        self.assertEqual(self.run_hook("Grep", pattern="CH_", path="/w/code/tst", glob=".env/*/clickhouse"), 2)

    def test_grep_normal_allowed(self):
        self.assertEqual(self.run_hook("Grep", pattern="CH_", path="/w/code/tst/src", glob="*.ts"), 0)
        self.assertEqual(self.run_hook("Grep", pattern="CH_"), 0)

    def test_bash_reading_env_path_blocked(self):
        for cmd in (
            "cat /w/.env/prod/clickhouse",
            "head -n1 /w/.env/prod/clickhouse",
            "cp -r /w/.env/ /tmp/x",
            "tar czf /tmp/x.tgz /w/.env/",
            "ln -s /w/.env/prod/clickhouse /tmp/l",
            "cat .env/prod/clickhouse",
            "grep -E '^CH_URL=' /w/.env/prod/clickhouse",
            "grep -E '^CH_URL=' /w/.env/prod/clickhouse | cat",
            "grep -E '^CH_URL=' /w/.env/prod/clickhouse | cut -d= -f2- | tee /tmp/o",
        ):
            with self.subTest(cmd=cmd):
                self.assertEqual(self.run_hook("Bash", command=cmd), 2)

    def test_bash_recipe_with_substitution_in_path_blocked(self):
        for cmd in (
            "grep -E '^K=' /w/.env/`id`/x | cut -d= -f2-",
            "grep -E '^K=' /w/.env/$(id)/x | cut -d= -f2-",
            "grep -E '^K=' /w/`id`.env/x | cut -d= -f2-",
            ". /w/.env/`id`/x",
        ):
            with self.subTest(cmd=cmd):
                self.assertEqual(self.run_hook("Bash", command=cmd), 2)

    def test_bash_documented_recipes_allowed(self):
        for cmd in (
            "grep -E '^CH_URL=' /w/.env/prod/clickhouse | cut -d= -f2-",
            "U=$(grep -E '^PORTAINER_USER=' /w/.env/prod/portainer | cut -d= -f2-)",
            "set -a; . /w/.env/staging/postgres; set +a",
            ". /w/.env/staging/postgres",
            "U=$(grep -E '^PORTAINER_USER=' \"$root/.env/$env/portainer\" | cut -d= -f2-)",
            "URL=$(grep -E '^CH_URL=' \"$root/.env/$env/clickhouse\" | cut -d= -f2-)",
            "env-init.sh -p tst demo",
            "chq demo \"select 1\"",
            "chq -p tst demo \"select 1\"",
        ):
            with self.subTest(cmd=cmd):
                self.assertEqual(self.run_hook("Bash", command=cmd), 0)


if __name__ == "__main__":
    unittest.main()
