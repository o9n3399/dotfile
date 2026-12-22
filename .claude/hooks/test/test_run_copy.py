import fcntl
import json
import os
import shutil
import subprocess
import tempfile
import unittest

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "skills", "test-detect", "script", "run-copy.sh")
SECRET = "s3cr3t-container-value"

DOCKER = r"""#!/usr/bin/env bash
printf '%s\n' "$*" >> "$REC/docker-argv"
[ "$1" = exec ] || exit 1
shift
while :; do
  case $1 in
    -i) shift ;;
    -u) shift 2 ;;
    -w) dir=$2; shift 2 ;;
    *) break ;;
  esac
done
[ "$1" = box ] || { echo "Error: No such container: $1" >&2; exit 1; }
shift
cd "$dir" && exec env -i PATH="$PATH" REC="$REC" CONTAINER_SECRET="${CONTAINER_SECRET}" SET_URL=x "$@"
"""

JEST = r"""#!/usr/bin/env bash
{ pwd; printf '%s\n' "$@"; } > "$REC/jest-args"
echo "$CONTAINER_SECRET"
[ ! -f "$REC/jest-daemon" ] || sleep 5 >/dev/null 2>&1 &
[ ! -f "$REC/jest-hang" ] || sleep 30
for a; do
  case $a in --outputFile=*) [ ! -f "$REC/fixture.json" ] || cp "$REC/fixture.json" "${a#*=}" ;; esac
done
exit "$(cat "$REC/jest-exit")"
"""

ESLINT = r"""#!/usr/bin/env bash
printf '%s\n' "$@" > "$REC/eslint-args"
[ -f "$REC/tsc-calls" ] || : > "$REC/eslint-first"
[ ! -f "$REC/eslint-hang" ] || sleep 30
exit "$(cat "$REC/eslint-exit" 2>/dev/null || echo 0)"
"""

TSC = r"""#!/usr/bin/env bash
echo run >> "$REC/tsc-calls"
printf '%s\n' "$@" > "$REC/tsc-args"
[ ! -f "$REC/tsc-hang" ] || sleep 30
exit "$(cat "$REC/tsc-exit")"
"""

NPM = r"""#!/usr/bin/env bash
echo "$*" >> "$REC/npm-calls"
[ ! -f "$REC/npm-fail" ] || exit 1
[ ! -f "$REC/npm-hang" ] || sleep 30
mkdir -p node_modules/.bin && cp "$REC/tool/"* node_modules/.bin/
"""


def put(path, text, mode=0o644):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)
    os.chmod(path, mode)


def read(path):
    with open(path) as f:
        return f.read()


def lockfile(entries):
    return json.dumps({"lockfileVersion": 3, "packages": {"": {}, **entries}})


def package(version, **extra):
    return {"version": version, **extra}


BUSYBOX_TIMEOUT = r"""#!/usr/bin/env bash
[ "$1" = -k ] && shift 2
secs=$1
shift
"$@" &
pid=$!
(sleep "$secs" && kill -TERM $pid) >/dev/null 2>&1 &
wait $pid
"""


def snapshot(root):
    tree = {}
    for base, dirs, files in os.walk(root):
        for name in dirs + files:
            path = os.path.join(base, name)
            if os.path.islink(path):
                tree[path] = os.readlink(path)
            else:
                tree[path] = None if os.path.isdir(path) else read(path)
    return tree


@unittest.skipUnless(shutil.which("node") and shutil.which("flock"), "needs node and flock")
class RunCopyTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = os.path.realpath(self.tmp.name)
        self.rec = os.path.join(root, "rec")
        self.bin = os.path.join(root, "bin")
        self.live = os.path.join(root, "live repo")
        self.source = os.path.join(root, "work tree")
        self.base = os.path.join(root, "run copy")
        self.logs = os.path.join(root, "log")
        self.work = os.path.join(self.base, "box")
        self.src = os.path.join(self.work, "src")
        self.outputs = []
        self.env = {}

        put(os.path.join(self.bin, "docker"), DOCKER, 0o755)
        put(os.path.join(self.bin, "npm"), NPM, 0o755)
        for name, body in (("jest", JEST), ("tsc", TSC), ("eslint", ESLINT)):
            put(os.path.join(self.live, "node_modules", ".bin", name), body, 0o755)
            put(os.path.join(self.rec, "tool", name), body, 0o755)
        for repo in (self.live, self.source):
            put(os.path.join(repo, "package.json"), "{}")
            put(os.path.join(repo, "package-lock.json"), lockfile({"node_modules/a": package("1.0.0")}))
        self.installed({"node_modules/a": package("1.0.0")})
        put(os.path.join(self.rec, "tsc-exit"), "0")
        self.fixture([])
        self.before = snapshot(self.live)

    def tearDown(self):
        for out in self.outputs:
            self.assertNotIn(SECRET, out)
        self.assertEqual(snapshot(self.live), self.before)
        self.tmp.cleanup()

    def fixture(self, suites, jest_exit=0):
        put(os.path.join(self.rec, "jest-exit"), str(jest_exit))
        failed = sum(s["status"] == "failed" for s in suites)
        data = {
            "numFailedTestSuites": failed,
            "numPassedTestSuites": len(suites) - failed,
            "numTotalTestSuites": len(suites),
            "numFailedTests": 0,
            "numPassedTests": 3,
            "numPendingTests": 0,
            "numTotalTests": 3,
            "startTime": 0,
            "testResults": suites,
        }
        put(os.path.join(self.rec, "fixture.json"), json.dumps(data))

    def suite(self, message, assertions=()):
        return {
            "name": os.path.join(self.src, "a.spec.ts"),
            "status": "failed",
            "message": message,
            "assertionResults": list(assertions),
        }

    def run_script(self, *args, container="box"):
        env = {
            "PATH": os.pathsep.join([self.bin, os.environ["PATH"]]),
            "REC": self.rec,
            "CONTAINER_SECRET": SECRET,
            "RUN_COPY_BASE": self.base,
            **self.env,
        }
        cmd = ["bash", SCRIPT, "-c", container, "-s", self.source, "-l", self.logs, "-d", self.live, *args]
        r = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=60)
        self.outputs += [r.stdout, r.stderr]
        return r

    def assert_result(self, r, code, result):
        self.assertEqual(r.returncode, code, r.stdout + r.stderr)
        self.assertIn(f"RESULT={result}\n", r.stdout)

    def jest_args(self):
        return read(os.path.join(self.rec, "jest-args")).splitlines()

    def calls(self, name):
        path = os.path.join(self.rec, f"{name}-calls")
        return read(path).splitlines() if os.path.exists(path) else []

    def log_path(self, r):
        return r.stdout.rsplit("log: ", 1)[1].strip()

    def installed(self, entries):
        put(os.path.join(self.live, "node_modules", ".package-lock.json"), lockfile(entries))
        self.before = snapshot(self.live)

    def change_lock(self, version="2.0.0"):
        self.write_lock({"node_modules/a": package(version)})

    def write_lock(self, entries):
        put(os.path.join(self.source, "package-lock.json"), lockfile(entries))

    def test_unchanged_lock_uses_live_modules(self):
        r = self.run_script("-w", "2")
        self.assert_result(r, 0, "PASS")
        self.assertIn("typecheck: EXIT=0", r.stdout)
        self.assertIn("jest: EXIT=0", r.stdout)
        self.assertIn("node_modules: live", r.stdout)
        self.assertIn("Tests: 0 failed, 0 skipped, 3 passed, 3 total", r.stdout)
        self.assertTrue(os.path.isfile(self.log_path(r)))
        self.assertRegex(os.path.basename(self.log_path(r)), r"^box-work tree-\d+\.log$")
        self.assertEqual(self.calls("npm"), [])
        self.assertEqual(os.readlink(os.path.join(self.src, "node_modules")), os.path.join(self.live, "node_modules"))
        self.assertEqual(self.jest_args()[0], self.src)
        self.assertIn("--maxWorkers=2", self.jest_args())

    def test_default_workers(self):
        self.assert_result(self.run_script(), 0, "PASS")
        cores = int(subprocess.check_output(["nproc"]))
        self.assertIn(f"--maxWorkers={max(cores - 1, 1)}", self.jest_args())

    def test_failures_report_fail_and_run_both_stages(self):
        put(os.path.join(self.rec, "tsc-exit"), "2")
        self.fixture([self.suite("boom", [{"status": "failed"}])], 1)
        r = self.run_script()
        self.assert_result(r, 1, "FAIL")
        self.assertIn("typecheck: EXIT=2", r.stdout)
        self.assertIn("jest: EXIT=1", r.stdout)
        self.assertIn("FAIL a.spec.ts", r.stdout)

    def test_stage_selection(self):
        r = self.run_script("-S", "typecheck")
        self.assert_result(r, 0, "PASS")
        self.assertFalse(os.path.exists(os.path.join(self.rec, "jest-args")))
        self.assertNotIn("jest:", r.stdout)
        self.assert_result(self.run_script("-S", "test"), 0, "PASS")
        self.assertEqual(len(self.calls("tsc")), 1)

    def test_jest_args_pass_unchanged_and_cache_is_stable(self):
        self.assert_result(self.run_script("--", "src/a b.spec.ts"), 0, "PASS")
        first = self.jest_args()
        self.assertEqual(first[-1], "src/a b.spec.ts")
        self.assert_result(self.run_script("--", "src/a b.spec.ts"), 0, "PASS")
        self.assertEqual(self.jest_args(), first)
        self.assertIn(f"--cacheDirectory={os.path.join(self.work, 'cache')}", first)

    def test_copy_skips_generated_and_links_env(self):
        for path in (".git/HEAD", "node_modules/x", "lib/node_modules/x", "dist/x", "lib/dist/x", "lib/a.ts"):
            put(os.path.join(self.source, path), "x")
        put(os.path.join(self.live, ".env"), f"KEY={SECRET}")
        self.before = snapshot(self.live)
        self.assert_result(self.run_script(), 0, "PASS")
        for path in (".git", "dist", "lib/node_modules"):
            self.assertFalse(os.path.exists(os.path.join(self.src, path)), path)
        self.assertTrue(os.path.islink(os.path.join(self.src, "node_modules")))
        for path in ("lib/dist/x", "lib/a.ts"):
            self.assertTrue(os.path.exists(os.path.join(self.src, path)), path)
        self.assertEqual(os.readlink(os.path.join(self.src, ".env")), os.path.join(self.live, ".env"))

    def test_bad_args_and_unknown_container(self):
        for args in (("-w", "0"), ("-w", "x"), ("-S", "lint"), ("-z",)):
            with self.subTest(args):
                self.assert_result(self.run_script(*args), 2, "SETUP_ERROR")
        self.assertFalse(os.path.exists(self.work))
        self.assert_result(self.run_script(container="nope"), 2, "SETUP_ERROR")
        os.remove(os.path.join(self.source, "package-lock.json"))
        self.assert_result(self.run_script(), 2, "SETUP_ERROR")

    def test_changed_lock_installs_once(self):
        self.change_lock()
        r = self.run_script()
        self.assert_result(r, 0, "PASS")
        self.assertIn("node_modules: installed", r.stdout)
        r = self.run_script()
        self.assert_result(r, 0, "PASS")
        self.assertIn("node_modules: reused", r.stdout)
        self.assertEqual(len(self.calls("npm")), 1)
        self.assertTrue(self.calls("npm")[0].startswith("ci --ignore-scripts"))
        self.change_lock("3.0.0")
        self.assert_result(self.run_script(), 0, "PASS")
        self.assertEqual(len(self.calls("npm")), 2)

    def test_failed_install_is_retried(self):
        self.change_lock()
        put(os.path.join(self.rec, "npm-fail"), "")
        self.assert_result(self.run_script(), 2, "SETUP_ERROR")
        os.remove(os.path.join(self.rec, "npm-fail"))
        self.assert_result(self.run_script(), 0, "PASS")
        self.assertEqual(len(self.calls("npm")), 2)

    def test_switching_to_install_keeps_live_modules(self):
        marker = os.path.join(self.live, "node_modules", "marker")
        put(marker, "keep")
        self.before = snapshot(self.live)
        self.assert_result(self.run_script(), 0, "PASS")
        self.change_lock()
        self.assert_result(self.run_script(), 0, "PASS")
        self.assertEqual(read(marker), "keep")

    def test_held_lock_changes_nothing(self):
        sentinel = os.path.join(self.src, "sentinel")
        put(sentinel, "old")
        with open(os.path.join(self.work, "lock"), "w") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            self.assert_result(self.run_script(), 4, "LOCKED")
        self.assertEqual(read(sentinel), "old")

    def assert_env_missing(self, message):
        self.fixture([self.suite(message)], 1)
        r = self.run_script()
        self.assert_result(r, 3, "ENV_MISSING")
        self.assertIn("LOAD_FAILED a.spec.ts (missing env: FOO_URL)", r.stdout)

    def test_env_not_set(self):
        self.assert_env_missing("Test suite failed to run\n\n    \x1b[31mFOO_URL is not set\x1b[39m")

    def test_env_joi_required(self):
        self.assert_env_missing('Config validation error: "FOO_URL" is required')

    def test_env_missing_variable_form(self):
        self.assert_env_missing("Missing required environment variable: FOO_URL")

    def test_other_failures_are_not_env_missing(self):
        cases = [
            self.suite("FOO_URL is not set", [{"status": "failed"}]),
            self.suite("SET_URL is not set"),
            self.suite("Cannot find module './x' from 'a.spec.ts'"),
            self.suite("ReferenceError: FOO_URL is not defined"),
            self.suite("a.spec.ts:3:7 - error TS2741: Property 'ACTIVE' is missing in type '{}' but required in type 'Flags'."),
            self.suite("Property 'ACTIVE' is missing in type '{}' but required in type 'Flags'."),
            self.suite("Type 'Flags' FOO_URL is missing the following properties from type 'Env': a, b"),
            self.suite("error TS2304: FOO_URL is required"),
            self.suite("TypeError: x\n\n  > 12 | // FOO_URL is not set\n       |    ^\n    at FOO_URL is not set (a.ts:1:1)"),
        ]
        for case in cases:
            with self.subTest(case["message"]):
                self.fixture([case], 1)
                r = self.run_script()
                self.assert_result(r, 1, "FAIL")
                self.assertNotIn("missing env", r.stdout)

    def assert_timeout(self, hang, stage, env=None):
        put(os.path.join(self.rec, hang), "")
        self.env = {"RUN_COPY_TIMEOUT": "2", **(env or {})}
        r = self.run_script()
        self.assert_result(r, 2, "SETUP_ERROR")
        self.assertIn(f"timeout: {stage}", r.stdout)
        os.remove(os.path.join(self.rec, hang))
        self.env = {}
        self.assert_result(self.run_script(), 0, "PASS")

    def test_hung_typecheck_times_out(self):
        self.assert_timeout("tsc-hang", "typecheck")

    def test_hung_jest_times_out(self):
        self.assert_timeout("jest-hang", "jest")

    def test_hung_install_times_out(self):
        self.change_lock()
        self.assert_timeout("npm-hang", "npm ci")
        self.assertEqual(len(self.calls("npm")), 2)

    def test_busybox_timeout_status_is_a_timeout(self):
        busybox = os.path.join(os.path.dirname(self.rec), "busybox")
        put(os.path.join(busybox, "timeout"), BUSYBOX_TIMEOUT, 0o755)
        path = os.pathsep.join([busybox, self.bin, os.environ["PATH"]])
        for hang, stage in (("tsc-hang", "typecheck"), ("jest-hang", "jest")):
            with self.subTest(stage):
                self.assert_timeout(hang, stage, {"PATH": path})

    def tsc_project(self):
        args = read(os.path.join(self.rec, "tsc-args")).splitlines()
        return args[args.index("-p") + 1]

    def assert_project(self, name, *args):
        r = self.run_script(*args)
        self.assert_result(r, 0, "PASS")
        self.assertIn(f"typecheck: EXIT=0 ({name})\n", r.stdout)
        self.assertEqual(self.tsc_project(), name)

    def test_typecheck_defaults_to_the_build_config(self):
        self.assert_project("tsconfig.json")
        put(os.path.join(self.source, "tsconfig.build.json"), "{}")
        self.assert_project("tsconfig.build.json")

    def test_typecheck_project_can_be_overridden(self):
        put(os.path.join(self.source, "tsconfig.build.json"), "{}")
        put(os.path.join(self.source, "cfg/ts app.json"), "{}")
        self.assert_project("cfg/ts app.json", "-p", "cfg/ts app.json")

    def test_unknown_typecheck_project_is_setup_error(self):
        for name in ("nope.json", os.path.join(self.live, "package.json")):
            with self.subTest(name):
                r = self.run_script("-p", name)
                self.assert_result(r, 2, "SETUP_ERROR")
                self.assertIn(name, r.stdout)
                self.assertEqual(self.calls("tsc"), [])

    def test_timeout_keeps_the_collected_exit_codes(self):
        put(os.path.join(self.rec, "eslint-exit"), "1")
        put(os.path.join(self.rec, "tsc-exit"), "2")
        put(os.path.join(self.rec, "jest-hang"), "")
        self.env = {"RUN_COPY_TIMEOUT": "2"}
        r = self.run_script(*self.lint_files("c.ts"))
        self.assert_result(r, 2, "SETUP_ERROR")
        self.assertIn("lint: EXIT=1\ntypecheck: EXIT=2 (tsconfig.json)\ntimeout: jest\n", r.stdout)

    def test_another_build_of_an_omittable_package_is_stale(self):
        cases = {
            "devOptional": ({"devOptional": True}, {}),
            "optional": ({"optional": True}, {}),
            "os": ({"os": ["nope"]}, {}),
            "integrity": ({"integrity": "sha-new"}, {"integrity": "sha-old"}),
            "resolved": ({"resolved": "git+x#new"}, {"resolved": "git+x#old"}),
        }
        for name, (wanted, live) in cases.items():
            with self.subTest(name):
                version = "1.0.0" if name in ("integrity", "resolved") else "2.0.0"
                self.write_lock({"node_modules/a": package(version, **wanted)})
                self.installed({"node_modules/a": package("1.0.0", **live)})
                r = self.run_script()
                self.assert_result(r, 0, "PASS")
                self.assertIn("live install is stale: 1 packages differ: a 1.0.0 != " + version, r.stdout)

    def test_same_integrity_from_another_registry_is_linked(self):
        self.write_lock({"node_modules/a": package("1.0.0", integrity="sha", resolved="https://x/a")})
        self.installed({"node_modules/a": package("1.0.0", integrity="sha", resolved="https://y/a")})
        r = self.run_script()
        self.assertIn("node_modules: live\n", r.stdout)

    def assert_stale(self, difference):
        r = self.run_script()
        self.assert_result(r, 0, "PASS")
        self.assertIn(f"node_modules: installed (live install is stale: {difference})\n", r.stdout)
        self.assertEqual(len(self.calls("npm")), 1)

    def test_stale_live_install_is_not_linked(self):
        self.installed({"node_modules/a": package("0.9.0")})
        self.assert_stale("1 packages differ: a 0.9.0 != 1.0.0")
        r = self.run_script()
        self.assertIn("node_modules: reused (live install is stale: 1 packages differ", r.stdout)

    def test_stale_report_names_at_most_three(self):
        self.write_lock({f"node_modules/{name}": package("1.0.0") for name in ("a", "b", "c", "d", "@s/e")})
        self.assert_stale("4 packages differ: b missing != 1.0.0, c missing != 1.0.0, d missing != 1.0.0")

    def test_missing_hidden_lockfile_installs(self):
        os.remove(os.path.join(self.live, "node_modules", ".package-lock.json"))
        self.before = snapshot(self.live)
        self.assert_stale("no .package-lock.json")

    def test_matching_install_is_linked_despite_another_lockfile(self):
        put(os.path.join(self.live, "package-lock.json"), "other")
        self.before = snapshot(self.live)
        r = self.run_script()
        self.assertIn("node_modules: live\n", r.stdout)

    def test_entries_npm_omits_are_not_stale(self):
        self.write_lock(
            {
                "node_modules/a": package("1.0.0"),
                "node_modules/opt": package("1.0.0", optional=True),
                "node_modules/devopt": package("1.0.0", devOptional=True),
                "node_modules/os": package("1.0.0", os=["nope"]),
                "node_modules/notos": package("1.0.0", os=["!linux", "!darwin"]),
                "node_modules/cpu": package("1.0.0", cpu=["nope"]),
            }
        )
        r = self.run_script()
        self.assert_result(r, 0, "PASS")
        self.assertIn("node_modules: live\n", r.stdout)

    def test_leftover_child_does_not_keep_the_lock(self):
        put(os.path.join(self.rec, "jest-daemon"), "")
        self.assert_result(self.run_script(), 0, "PASS")
        self.assert_result(self.run_script(), 0, "PASS")

    def test_linked_dependency_is_unsupported(self):
        self.write_lock({"node_modules/lib": {"resolved": "../lib", "link": True}})
        r = self.run_script()
        self.assert_result(r, 2, "SETUP_ERROR")
        self.assertFalse(os.path.exists(self.work))

    def test_dangling_env_link_is_replaced(self):
        put(os.path.join(self.live, ".env"), "KEY=1")
        self.before = snapshot(self.live)
        os.symlink("missing", os.path.join(self.source, ".env"))
        self.assert_result(self.run_script(), 0, "PASS")
        self.assertEqual(os.readlink(os.path.join(self.src, ".env")), os.path.join(self.live, ".env"))

    def test_runs_keep_separate_logs(self):
        first, second = self.run_script(), self.run_script()
        self.assertNotEqual(self.log_path(first), self.log_path(second))
        self.assertTrue(os.path.isfile(self.log_path(first)))

    def test_missing_binary_is_setup_error(self):
        for name in ("tsc", "jest"):
            with self.subTest(name):
                path = os.path.join(self.live, "node_modules", ".bin", name)
                os.rename(path, path + ".off")
                self.before = snapshot(self.live)
                r = self.run_script()
                self.assert_result(r, 2, "SETUP_ERROR")
                self.assertIn(f"missing node_modules/.bin/{name}", r.stdout)
                os.rename(path + ".off", path)
                self.before = snapshot(self.live)

    def lint_files(self, *names):
        for name in names:
            put(os.path.join(self.source, name), "x")
        return [arg for name in names for arg in ("-f", name)]

    def eslint_args(self):
        path = os.path.join(self.rec, "eslint-args")
        return read(path).splitlines() if os.path.exists(path) else None

    def test_lint_checks_only_the_given_files_first(self):
        r = self.run_script(*self.lint_files("src/a b.ts", "c.ts"), "--", "x.spec.ts")
        self.assert_result(r, 0, "PASS")
        self.assertIn("lint: EXIT=0", r.stdout)
        self.assertEqual(self.eslint_args(), ["--", "src/a b.ts", "c.ts"])
        self.assertTrue(os.path.exists(os.path.join(self.rec, "eslint-first")))
        self.assertEqual(self.jest_args()[-1], "x.spec.ts")
        self.assertNotIn("c.ts", self.jest_args())

    def test_without_files_lint_is_not_run(self):
        r = self.run_script()
        self.assert_result(r, 0, "PASS")
        self.assertIn("lint: not run", r.stdout)
        self.assertIsNone(self.eslint_args())

    def test_lint_failure_fails_and_later_stages_run(self):
        put(os.path.join(self.rec, "eslint-exit"), "1")
        r = self.run_script(*self.lint_files("c.ts"))
        self.assert_result(r, 1, "FAIL")
        self.assertIn("lint: EXIT=1", r.stdout)
        self.assertIn("typecheck: EXIT=0", r.stdout)
        self.assertIn("jest: EXIT=0", r.stdout)

    def test_lint_stage_runs_alone(self):
        r = self.run_script("-S", "lint", *self.lint_files("c.ts"))
        self.assert_result(r, 0, "PASS")
        self.assertIn("lint: EXIT=0", r.stdout)
        self.assertEqual(self.calls("tsc"), [])
        self.assertFalse(os.path.exists(os.path.join(self.rec, "jest-args")))
        self.assert_result(self.run_script("-S", "lint"), 2, "SETUP_ERROR")

    def test_other_stages_skip_lint(self):
        r = self.run_script("-S", "typecheck", *self.lint_files("c.ts"))
        self.assert_result(r, 0, "PASS")
        self.assertIn("lint: not run", r.stdout)
        self.assertIsNone(self.eslint_args())

    def test_unknown_lint_file_is_setup_error(self):
        for name in ("nope.ts", os.path.join(self.live, "package.json")):
            with self.subTest(name):
                r = self.run_script("-f", name)
                self.assert_result(r, 2, "SETUP_ERROR")
                self.assertIn(name, r.stdout)
                self.assertIsNone(self.eslint_args())

    def test_missing_eslint_is_setup_error(self):
        os.remove(os.path.join(self.live, "node_modules", ".bin", "eslint"))
        self.before = snapshot(self.live)
        r = self.run_script(*self.lint_files("c.ts"))
        self.assert_result(r, 2, "SETUP_ERROR")
        self.assertIn("missing node_modules/.bin/eslint", r.stdout)

    def test_hung_lint_times_out(self):
        put(os.path.join(self.rec, "eslint-hang"), "")
        self.env = {"RUN_COPY_TIMEOUT": "2"}
        r = self.run_script(*self.lint_files("c.ts"))
        self.assert_result(r, 2, "SETUP_ERROR")
        self.assertIn("timeout: lint", r.stdout)

    def test_no_json_is_setup_error(self):
        self.assert_result(self.run_script(), 0, "PASS")
        os.remove(os.path.join(self.rec, "fixture.json"))
        self.assert_result(self.run_script(), 2, "SETUP_ERROR")


if __name__ == "__main__":
    unittest.main()
