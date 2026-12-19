import json
import os
import re
import subprocess
import tempfile
import unittest

HOOK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "script", "guard-git.py")
GIT = ["git", "-c", "user.name=t", "-c", "user.email=t@t"]


class GuardGitTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root = os.path.realpath(cls.tmp.name)
        cls.repo = os.path.join(cls.root, "repo")
        cls.wt = os.path.join(cls.root, "wt")
        cls.feat = os.path.join(cls.root, "feat")
        subprocess.run(["git", "init", "-q", "-b", "main", cls.repo], check=True)
        subprocess.run([*GIT, "-C", cls.repo, "commit", "-q", "--allow-empty", "-m", "init"], check=True)
        subprocess.run(["git", "-C", cls.repo, "worktree", "add", "-q", "--detach", cls.wt], check=True)
        subprocess.run(["git", "-C", cls.repo, "worktree", "add", "-q", "-b", "feat", cls.feat], check=True)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def run_hook(self, command, cwd=None, send_cwd=True):
        env = {"PATH": os.environ["PATH"], "HOME": self.root}
        payload = {"tool_input": {"command": command}}
        if send_cwd:
            payload["cwd"] = cwd or self.repo
        return subprocess.run(
            ["python3", "-I", HOOK],
            input=json.dumps(payload),
            capture_output=True, text=True, env=env, cwd=self.repo,
        )

    def test_a_assigned_var_path(self):
        cmd = f"W={self.wt}; R={self.repo}; git -C $W rev-parse origin/main; git -C $W push origin HEAD:main 2>&1"
        self.assertEqual(self.run_hook(cmd).returncode, 0)

    def test_b_cd_then_push_blocked(self):
        r = self.run_hook(f"cd {self.wt} && git push origin HEAD:main")
        self.assertEqual(r.returncode, 2)
        self.assertIn("literal", r.stderr)

    def test_c_tilde_path(self):
        self.assertEqual(self.run_hook("git -C ~/wt push origin HEAD:main").returncode, 0)

    def test_d_relative_cd_blocked(self):
        r = self.run_hook("cd wt && git push origin HEAD:main", cwd=self.root)
        self.assertEqual(r.returncode, 2)
        self.assertIn("literal", r.stderr)

    def test_e_unresolved_var_blocks(self):
        r = self.run_hook('git -C "$W" push origin HEAD:main')
        self.assertEqual(r.returncode, 2)
        self.assertIn("literal", r.stderr)

    def test_f_commit_via_var_on_main(self):
        r = self.run_hook(f'R={self.repo}; git -C "$R" commit -m "chore(x): y"')
        self.assertEqual(r.returncode, 2)
        self.assertIn("committing on main/master", r.stderr)

    def test_g_literal_worktree_push(self):
        self.assertEqual(self.run_hook(f"git -C {self.wt} push origin HEAD:main").returncode, 0)

    def test_h_push_from_main_blocked(self):
        self.assertEqual(self.run_hook("git push origin HEAD:main").returncode, 2)

    def test_i_push_main_by_name_blocked(self):
        self.assertEqual(self.run_hook(f"git -C {self.wt} push origin main").returncode, 2)

    def test_j_reassigned_after_push_blocked(self):
        cmd = f"W={self.wt}; git -C $W push origin HEAD:main; W={self.repo}"
        self.assertEqual(self.run_hook(cmd).returncode, 2)

    def test_k_comment_assignment_blocked(self):
        cmd = f"# W={self.wt}\ngit -C $W push origin HEAD:main"
        self.assertEqual(self.run_hook(cmd).returncode, 2)

    def test_l_prefix_assignment_blocked(self):
        cmd = f"W={self.wt} git -C $W push origin HEAD:main"
        self.assertEqual(self.run_hook(cmd).returncode, 2)

    def test_m_two_cds_blocked(self):
        cmd = f"cd {self.repo} && cd {self.wt} && git push origin HEAD:main"
        self.assertEqual(self.run_hook(cmd).returncode, 2)

    def test_n_cd_dash_blocked(self):
        self.assertEqual(self.run_hook(f"cd {self.wt} && cd - && git push origin HEAD:main").returncode, 2)

    def test_o_subshell_cd_blocked(self):
        self.assertEqual(self.run_hook(f"(cd {self.wt}) && git push origin HEAD:main").returncode, 2)

    def test_p_second_push_does_not_borrow_worktree(self):
        cmd = f"git -C {self.wt} push origin HEAD:main; git push origin HEAD:main"
        self.assertEqual(self.run_hook(cmd).returncode, 2)

    def test_q_echoed_assignment_blocked(self):
        cmd = f"echo W={self.wt}; git -C $W push origin HEAD:main"
        self.assertEqual(self.run_hook(cmd).returncode, 2)

    def test_r_quoted_hash_does_not_hide_push(self):
        cmd = f'git -C {self.wt} commit -m "fix #1" && git push origin HEAD:main'
        self.assertEqual(self.run_hook(cmd).returncode, 2)

    def test_s_no_cwd_commit_on_main_blocked(self):
        r = self.run_hook('git commit -m "chore(x): y"', send_cwd=False)
        self.assertEqual(r.returncode, 2)
        self.assertIn("committing on main/master", r.stderr)

    def test_t_two_cds_unresolved_push_blocked(self):
        r = self.run_hook("cd . ; cd . ; git push")
        self.assertEqual(r.returncode, 2)
        self.assertIn("literal", r.stderr)

    def test_u_cd_dash_unresolved_push_blocked(self):
        self.assertEqual(self.run_hook("cd - ; git push").returncode, 2)

    def test_v_two_cds_unresolved_commit_blocked(self):
        r = self.run_hook('cd . ; cd . ; git commit -m "chore(x): y"')
        self.assertEqual(r.returncode, 2)
        self.assertIn("literal", r.stderr)

    def test_w_config_option_before_verb(self):
        self.assertEqual(self.run_hook("git -c push.default=current push origin main").returncode, 2)

    def test_x_repeated_dash_c(self):
        self.assertEqual(self.run_hook("git -C . -C . push origin main").returncode, 2)

    def test_y_no_pager_before_verb(self):
        self.assertEqual(self.run_hook("git --no-pager push origin main").returncode, 2)

    def test_z_git_dir_option_unresolved(self):
        self.assertEqual(self.run_hook(f"git --git-dir={self.repo}/.git push origin HEAD:main", cwd=self.wt).returncode, 2)

    def test_za_refs_heads_main_from_feature(self):
        self.assertEqual(self.run_hook("git push origin HEAD:refs/heads/main", cwd=self.feat).returncode, 2)

    def test_zb_quoted_refspec_from_feature(self):
        self.assertEqual(self.run_hook("git push origin 'HEAD:main'", cwd=self.feat).returncode, 2)

    def test_zc_split_quote_main_from_feature(self):
        self.assertEqual(self.run_hook('git push origin ma"in"', cwd=self.feat).returncode, 2)

    def test_zd_git_dir_env_from_worktree(self):
        self.assertEqual(self.run_hook(f"GIT_DIR={self.repo}/.git git push origin HEAD:main", cwd=self.wt).returncode, 2)

    def test_ze_pushd_from_worktree(self):
        self.assertEqual(self.run_hook(f"pushd {self.repo}; git push origin HEAD:main", cwd=self.wt).returncode, 2)

    def test_zf_stash_push_allowed(self):
        self.assertEqual(self.run_hook("git stash push -u", cwd=self.feat).returncode, 0)

    def test_zg_no_pager_main_push_blocked(self):
        self.assertEqual(self.run_hook(f"git --no-pager -C {self.wt} push origin HEAD:main").returncode, 2)

    def test_zh_alias_style_push_word_blocked(self):
        self.assertEqual(self.run_hook("git -c alias.p=push p origin main; git remote push", cwd=self.feat).returncode, 2)

    def test_zi_switch_before_push_blocked(self):
        self.assertEqual(self.run_hook("git switch main ; git push origin HEAD", cwd=self.feat).returncode, 2)

    def test_zj_push_config_override_blocked(self):
        self.assertEqual(self.run_hook("git -c remote.origin.push=HEAD:main push", cwd=self.feat).returncode, 2)

    def test_zk_heads_main_blocked(self):
        self.assertEqual(self.run_hook("git push origin heads/main", cwd=self.feat).returncode, 2)

    def test_zl_dst_heads_main_blocked(self):
        self.assertEqual(self.run_hook("git push origin HEAD:heads/main", cwd=self.feat).returncode, 2)

    def test_zm_variable_verb_blocked(self):
        self.assertEqual(self.run_hook("v=push; git $v origin main", cwd=self.feat).returncode, 2)

    def test_zn_ansi_c_quoted_verb_blocked(self):
        self.assertEqual(self.run_hook("git $'\\x70ush' origin main", cwd=self.feat).returncode, 2)

    def test_zo_variable_ref_blocked(self):
        self.assertEqual(self.run_hook("b=main; git push origin $b", cwd=self.feat).returncode, 2)

    def test_zp_brace_expansion_blocked(self):
        self.assertEqual(self.run_hook("git push origin HEAD:{main,x}", cwd=self.feat).returncode, 2)

    def test_zq_eval_blocked(self):
        self.assertEqual(self.run_hook("eval 'git push origin main'", cwd=self.feat).returncode, 2)

    def test_zr_shell_dash_c_blocked(self):
        self.assertEqual(self.run_hook("sh -c 'git push origin main'", cwd=self.feat).returncode, 2)

    def test_zs_checkout_before_commit_blocked(self):
        self.assertEqual(self.run_hook('git checkout main && git commit -m "chore(x): y"', cwd=self.feat).returncode, 2)

    def test_zt_non_main_push_allowed(self):
        self.assertEqual(self.run_hook("git push origin develop", cwd=self.feat).returncode, 0)

    def test_zu_commit_on_feature_allowed(self):
        self.assertEqual(self.run_hook('git commit -m "chore(x): y"', cwd=self.feat).returncode, 0)

    def test_zv_upstream_rev_parse_allowed(self):
        self.assertEqual(self.run_hook(f"git -C {self.repo} rev-parse --abbrev-ref @{{u}}").returncode, 0)

    def test_zw_upstream_rev_list_allowed(self):
        self.assertEqual(self.run_hook(f"git -C {self.repo} rev-list --count HEAD...@{{u}}").returncode, 0)

    def test_zx_upstream_log_allowed(self):
        self.assertEqual(self.run_hook(f"git -C {self.repo} log @{{u}}..HEAD --oneline").returncode, 0)

    def test_zy_cherry_pick_no_commit_allowed(self):
        self.assertEqual(self.run_hook(f"git -C {self.wt} cherry-pick --no-commit abc1234").returncode, 0)

    def test_zz_merge_no_commit_allowed(self):
        self.assertEqual(self.run_hook(f"git -C {self.wt} merge --no-ff --no-commit origin/develop").returncode, 0)

    def test_zza_remote_get_url_push_allowed(self):
        self.assertEqual(self.run_hook("git remote get-url --push origin").returncode, 0)

    def test_zzb_read_only_with_config_allowed(self):
        self.assertEqual(self.run_hook("git -c core.pager=cat log --oneline", cwd=self.feat).returncode, 0)

    def test_zzc_dev_pick_push_line_allowed(self):
        doc = open(os.path.join(os.path.dirname(HOOK), "..", "..", "commands", "dev-pick.md")).read()
        m = re.search(r"`(git -C <literal absolute worktree path> push origin HEAD:main)`", doc)
        self.assertIsNotNone(m)
        line = m.group(1).replace("<literal absolute worktree path>", self.wt)
        self.assertEqual(self.run_hook(line).returncode, 0)

    def test_zzd_git_config_env_blocked(self):
        cmd = "GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=remote.origin.push GIT_CONFIG_VALUE_0=HEAD:main git push origin"
        self.assertEqual(self.run_hook(cmd, cwd=self.feat).returncode, 2)

    def test_zze_config_env_alias_push_blocked(self):
        self.assertEqual(self.run_hook("E=push git --config-env=alias.p=E p origin main", cwd=self.feat).returncode, 2)

    def test_zzf_exported_config_env_alias_blocked(self):
        cmd = "export E=push; git --config-env=alias.p=E p origin main"
        self.assertEqual(self.run_hook(cmd, cwd=self.feat).returncode, 2)

    def test_zzg_config_env_alias_commit_on_main_blocked(self):
        self.assertEqual(self.run_hook("E=commit git --config-env=alias.k=E k -m x").returncode, 2)

    def test_zzh_editor_override_cherry_pick_continue_allowed(self):
        cmd = f"git -C {self.wt} -c core.editor=true cherry-pick --continue"
        self.assertEqual(self.run_hook(cmd).returncode, 0)

    def test_zzi_editor_override_rebase_continue_allowed(self):
        self.assertEqual(self.run_hook(f"git -C {self.wt} -c core.editor=/bin/true rebase --continue").returncode, 0)

    def test_zzj_git_editor_env_continue_allowed(self):
        self.assertEqual(self.run_hook(f"GIT_EDITOR=true git -C {self.wt} cherry-pick --continue").returncode, 0)

    def test_zzk_editor_override_without_continue_blocked(self):
        self.assertEqual(self.run_hook(f"git -C {self.wt} -c core.editor=true cherry-pick abc1234").returncode, 2)

    def test_zzl_editor_override_with_command_blocked(self):
        cmd = f"git -C {self.wt} -c 'core.editor=sh x' cherry-pick --continue"
        self.assertEqual(self.run_hook(cmd).returncode, 2)

    def test_zzm_other_key_with_continue_blocked(self):
        self.assertEqual(self.run_hook(f"git -C {self.wt} -c alias.x=y cherry-pick --continue").returncode, 2)

    def test_zzn_config_alias_write_blocked(self):
        cmd = f"git -C {self.repo} config alias.pp '!git push origin HEAD:main'"
        self.assertEqual(self.run_hook(cmd).returncode, 2)

    def test_zzo_config_mirror_write_blocked(self):
        self.assertEqual(self.run_hook("git config remote.origin.mirror true").returncode, 2)

    def test_zzp_unknown_verb_blocked(self):
        self.assertEqual(self.run_hook(f"git -C {self.wt} pp").returncode, 2)

    def test_zzq_config_add_push_refspec_blocked(self):
        self.assertEqual(self.run_hook("git config --add remote.origin.push HEAD:main").returncode, 2)

    def test_zzr_config_unset_push_default_blocked(self):
        self.assertEqual(self.run_hook("git config --unset push.default").returncode, 2)

    def test_zzs_config_include_blocked(self):
        self.assertEqual(self.run_hook("git config include.path ../x").returncode, 2)

    def test_zzt_config_get_allowed(self):
        self.assertEqual(self.run_hook("git config --get user.name").returncode, 0)

    def test_zzu_config_list_allowed(self):
        self.assertEqual(self.run_hook("git config --get-regexp alias").returncode, 0)

    def test_zzv_config_other_key_write_allowed(self):
        self.assertEqual(self.run_hook("git config user.email t@t").returncode, 0)


if __name__ == "__main__":
    unittest.main()
