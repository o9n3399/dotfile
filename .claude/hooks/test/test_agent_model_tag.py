import json
import os
import subprocess
import tempfile
import unittest

HOOK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "script", "agent-model-tag.py")


class AgentModelTagTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name
        self.home = os.path.join(self.tmp, "home")
        self.proj = os.path.join(self.tmp, "proj")
        os.makedirs(self.home)
        os.makedirs(self.proj)

    def run_hook(self, tool_input, tool_name="Agent", env_extra=None, raw=None):
        env = {"PATH": os.environ["PATH"], "HOME": self.home, **(env_extra or {})}
        if raw is None:
            raw = json.dumps({"tool_name": tool_name, "cwd": self.proj, "tool_input": tool_input})
        proc = subprocess.run(["python3", HOOK], input=raw, capture_output=True, text=True, env=env)
        return proc.returncode, proc.stdout

    def write(self, path, text):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write(text)

    def agent(self, base, name, body):
        self.write(os.path.join(base, "agents", name + ".md"), body)

    def proj_agent(self, name, body):
        self.agent(os.path.join(self.proj, ".claude"), name, body)

    def user_agent(self, name, body):
        self.agent(os.path.join(self.home, ".claude"), name, body)

    def tag(self, expected, desc="Find auth", **kw):
        env_extra = kw.pop("env_extra", None)
        code, out = self.run_hook({"description": desc, "prompt": "p", **kw}, env_extra=env_extra)
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["hookSpecificOutput"]["updatedInput"]["description"], f"[{expected}] {desc}")

    def unchanged(self, tool_input, **kw):
        code, out = self.run_hook(tool_input, **kw)
        self.assertEqual((code, out), (0, ""))

    def plugin(self, entries, files):
        self.write(
            os.path.join(self.home, ".claude", "plugins", "installed_plugins.json"),
            json.dumps({"version": 2, "plugins": entries}),
        )
        for rel, text in files.items():
            self.write(os.path.join(self.tmp, rel), text)

    def test_explicit_model(self):
        for model, short in (("sonnet", "sonnet"), ("claude-opus-5-5", "opus"), ("claude-sonnet-5-5", "sonnet")):
            with self.subTest(model=model):
                self.tag(short, model=model)

    def test_tool_model_beats_frontmatter(self):
        self.proj_agent("coder", "---\nname: coder\nmodel: opus\n---\n")
        self.tag("haiku·coder", model="haiku", subagent_type="coder")

    def test_project_frontmatter(self):
        self.proj_agent("coder", "---\nname: coder\nmodel: haiku\n---\n")
        self.tag("haiku*·coder", subagent_type="coder")

    def test_project_beats_user(self):
        self.proj_agent("coder", "---\nmodel: haiku\n---\n")
        self.user_agent("coder", "---\nmodel: opus\n---\n")
        self.tag("haiku*·coder", subagent_type="coder")

    def test_user_only(self):
        self.user_agent("planner", "---\nmodel: opus\n---\n")
        self.tag("opus*·planner", subagent_type="planner")

    def test_quoted_model(self):
        self.user_agent("planner", '---\nmodel: "sonnet"\n---\n')
        self.tag("sonnet*·planner", subagent_type="planner")

    def test_env_when_frontmatter_has_no_model(self):
        self.proj_agent("coder", "---\nname: coder\n---\n")
        self.tag("haiku*·coder", subagent_type="coder", env_extra={"CLAUDE_CODE_SUBAGENT_MODEL": "claude-haiku-5-5"})

    def test_inherit_frontmatter_beats_env(self):
        self.proj_agent("coder", "---\nmodel: inherit\n---\n")
        self.tag("inherit·coder", subagent_type="coder", env_extra={"CLAUDE_CODE_SUBAGENT_MODEL": "haiku"})

    def test_model_after_closing_delimiter_ignored(self):
        self.proj_agent("coder", "---\nname: coder\n---\nmodel: opus\n")
        self.tag("inherit·coder", subagent_type="coder")

    def test_nothing_set(self):
        self.tag("inherit·Explore", subagent_type="Explore")

    def test_plugin_agent(self):
        self.plugin(
            {"demo@mk": [{"scope": "user", "installPath": os.path.join(self.tmp, "plug")}]},
            {"plug/agents/rev.md": "---\nmodel: sonnet\n---\n"},
        )
        self.tag("sonnet*·rev", subagent_type="demo:rev")
        self.tag("inherit·missing", subagent_type="demo:missing")
        self.tag("inherit·rev", subagent_type="nope:rev")

    def test_plugin_project_path_preferred(self):
        self.plugin(
            {
                "demo@mk": [
                    {"scope": "user", "installPath": os.path.join(self.tmp, "a")},
                    {"scope": "project", "projectPath": self.proj, "installPath": os.path.join(self.tmp, "b")},
                ]
            },
            {"a/agents/rev.md": "---\nmodel: opus\n---\n", "b/agents/rev.md": "---\nmodel: haiku\n---\n"},
        )
        self.tag("haiku*·rev", subagent_type="demo:rev")

    def test_output_shape(self):
        tool_input = {
            "description": "Find auth",
            "prompt": "p",
            "subagent_type": "coder",
            "run_in_background": True,
            "foo": 1,
            "model": "opus",
        }
        code, out = self.run_hook(tool_input)
        self.assertEqual(code, 0)
        hso = json.loads(out)["hookSpecificOutput"]
        self.assertEqual(hso["hookEventName"], "PreToolUse")
        self.assertEqual(hso["permissionDecision"], "allow")
        self.assertEqual(hso["updatedInput"], {**tool_input, "description": "[opus·coder] Find auth"})

    def test_unchanged_cases(self):
        base = {"prompt": "p"}
        for tool_input in (
            {**base, "description": "[opus] Find auth"},
            base,
            {**base, "description": ""},
            {**base, "description": 123},
        ):
            with self.subTest(tool_input=tool_input):
                self.unchanged(tool_input)
        self.unchanged({**base, "description": "x"}, tool_name="Bash")
        self.unchanged({}, raw="not json")
        self.unchanged({}, raw="")

    def test_effort_and_isolation(self):
        self.tag("opus/high ⎇wt·coder", model="opus", effort="high", isolation="worktree", subagent_type="coder")
        self.tag("opus ☁remote", model="opus", isolation="remote")
        self.tag("opus", model="opus", effort="High!", isolation="other")
        self.tag("opus", model="opus", effort="")

    def test_general_purpose_has_no_type(self):
        self.tag("sonnet", model="sonnet", subagent_type="general-purpose")

    def test_env_source_without_type(self):
        self.tag("haiku*", env_extra={"CLAUDE_CODE_SUBAGENT_MODEL": "haiku"})

    def test_type_truncated_and_sanitized(self):
        self.tag("inherit·" + "a" * 24, subagent_type="a" * 40)
        self.tag("inherit·test-runner", subagent_type="plug:test-runner")

    def test_description_decodes_glyphs(self):
        code, out = self.run_hook({"description": "d", "prompt": "p", "model": "opus", "isolation": "worktree"})
        self.assertIn("⎇wt", json.loads(out)["hookSpecificOutput"]["updatedInput"]["description"])

    def test_model_value_sanitized(self):
        self.tag("xyz", model="x] [y\nz")
        self.tag("inherit", model="]] [[")
        self.tag("b" * 24, model="b" * 40)
        self.tag("xyz*", env_extra={"CLAUDE_CODE_SUBAGENT_MODEL": "x] [y\nz"})

    def test_unhashable_isolation_still_tagged(self):
        self.tag("opus", model="opus", isolation=["worktree"])

    def test_idempotent(self):
        _, out = self.run_hook({"description": "Find auth", "prompt": "p", "model": "opus"})
        self.unchanged(json.loads(out)["hookSpecificOutput"]["updatedInput"])

    def test_traversal_ignored(self):
        self.write(os.path.join(self.proj, "evil.md"), "---\nmodel: opus\n---\n")
        self.tag("inherit·....evil", subagent_type="../../evil")

    def test_non_utf8_agent_file_falls_back(self):
        path = os.path.join(self.proj, ".claude", "agents", "coder.md")
        os.makedirs(os.path.dirname(path))
        with open(path, "wb") as f:
            f.write(b"---\nmodel: opus\n\xff\xfe\n---\n")
        self.tag("haiku*·coder", subagent_type="coder", env_extra={"CLAUDE_CODE_SUBAGENT_MODEL": "haiku"})

    def test_trailing_newline_type_rejected(self):
        self.proj_agent("coder\n", "---\nmodel: opus\n---\n")
        self.tag("inherit·coder", subagent_type="coder\n")

    def test_malformed_plugin_registry(self):
        self.write(os.path.join(self.home, ".claude", "plugins", "installed_plugins.json"), "not json")
        self.tag("inherit·rev", subagent_type="demo:rev")


if __name__ == "__main__":
    unittest.main()
