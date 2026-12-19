import os
import stat
import subprocess
import tempfile
import unittest

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "script", "env-init.sh")
TOOLS = {
    "clickhouse": ["CH_URL", "CH_USER", "CH_PASSWORD", "CH_DATABASE"],
    "portainer": ["PORTAINER_URL", "PORTAINER_ENDPOINT_ID", "PORTAINER_USER", "PORTAINER_PASSWORD"],
    "postgres": ["PGHOST", "PGPORT", "PGUSER", "PGPASSWORD", "PGDATABASE"],
    "mongo": ["MONGO_HOST", "MONGO_PORT", "MONGO_USER", "MONGO_PASSWORD", "MONGO_DATABASE"],
    "web": ["WEB_URL", "WEB_USER", "WEB_PASSWORD"],
}


class EnvInitTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = os.path.realpath(self.tmp.name)
        self.proj = os.path.join(self.home, "code", "tst")
        os.makedirs(os.path.join(self.proj, "svc"))

    def tearDown(self):
        self.tmp.cleanup()

    def run_script(self, *args, cwd=None):
        env = {"PATH": os.environ["PATH"], "HOME": self.home}
        return subprocess.run(["bash", SCRIPT, *args], capture_output=True, text=True, env=env, cwd=cwd or self.home)

    def mode(self, path):
        return stat.S_IMODE(os.stat(path).st_mode)

    def test_creates_placeholders_with_modes(self):
        r = self.run_script("-p", "tst", "demo")
        self.assertEqual(r.returncode, 0, r.stderr)
        base = os.path.join(self.proj, ".env")
        self.assertEqual(self.mode(base), 0o700)
        self.assertEqual(self.mode(os.path.join(base, "demo")), 0o700)
        printed = sorted(r.stdout.split())
        self.assertEqual(printed, sorted(os.path.join(base, "demo", t) for t in TOOLS))
        for tool, keys in TOOLS.items():
            path = os.path.join(base, "demo", tool)
            self.assertEqual(self.mode(path), 0o600)
            with open(path) as f:
                self.assertEqual(f.read().splitlines(), [f"{k}=" for k in keys])

    def test_never_overwrites_existing_file(self):
        self.run_script("-p", "tst", "demo")
        path = os.path.join(self.proj, ".env", "demo", "web")
        with open(path, "w") as f:
            f.write("WEB_URL=x\n")
        r = self.run_script("-p", "tst", "demo")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout, "")
        with open(path) as f:
            self.assertEqual(f.read(), "WEB_URL=x\n")

    def test_single_tool_and_walk_up(self):
        self.run_script("-p", "tst", "demo", "web")
        r = self.run_script("uat", "postgres", cwd=os.path.join(self.proj, "svc"))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.split(), [os.path.join(self.proj, ".env", "uat", "postgres")])

    def test_errors(self):
        self.assertEqual(self.run_script("demo").returncode, 2)
        self.assertEqual(self.run_script("-p", "../x", "demo").returncode, 2)
        self.assertEqual(self.run_script("-p", "missing", "demo").returncode, 2)
        self.assertEqual(self.run_script("-p", "tst", "demo", "bogus").returncode, 2)
        self.assertEqual(self.run_script("-p", "tst", "Bad").returncode, 2)


if __name__ == "__main__":
    unittest.main()
