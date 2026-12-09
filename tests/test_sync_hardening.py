import argparse
import importlib.util
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT_PATH = REPO_ROOT / "multi-repo-sync.py"


def load_sync_module():
    """Load multi-repo-sync.py by path without mutating sys.modules globally."""
    spec = importlib.util.spec_from_file_location("multi_repo_sync_hardening_sut", SCRIPT_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def init_git_repo(repo_dir: Path) -> str:
    """Create an isolated git repository with an initial commit and return its HEAD hash."""
    repo_dir.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init"], cwd=repo_dir, check=True, capture_output=True, text=True)
    subprocess.run(
        ["git", "config", "user.name", "Test User"],
        cwd=repo_dir,
        check=True,
        capture_output=True,
        text=True,
    )
    subprocess.run(
        ["git", "config", "user.email", "test@example.com"],
        cwd=repo_dir,
        check=True,
        capture_output=True,
        text=True,
    )
    (repo_dir / "README.md").write_text("init\n", encoding="utf-8")
    subprocess.run(["git", "add", "README.md"], cwd=repo_dir, check=True, capture_output=True, text=True)
    subprocess.run(["git", "commit", "-m", "initial commit"], cwd=repo_dir, check=True, capture_output=True, text=True)
    head = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=repo_dir,
        check=True,
        capture_output=True,
        text=True,
    )
    return head.stdout.strip()


def git_stdout(repo_dir: Path, *args: str) -> str:
    """Run a read-only git command in a temp repo and return stripped stdout."""
    res = subprocess.run(
        ["git", *args],
        cwd=repo_dir,
        check=True,
        capture_output=True,
        text=True,
    )
    return res.stdout.strip()


class TestOptionSafeAutoSkip:
    def test_cmd_override_pytest_k_filter_not_falsely_skipped(self, tmp_path):
        mod = load_sync_module()
        repo_dir = tmp_path / "repo_no_tests_dir"
        repo_dir.mkdir()
        (repo_dir / "sample_case.py").write_text("def test_foo():\n    assert True\n", encoding="utf-8")

        cmd = f'"{sys.executable}" -m pytest -k test_foo sample_case.py -q'
        status, detail = mod.run_repo_tests("repo_a", str(repo_dir), command_override=cmd)

        assert status == "PASSED"
        assert detail is None

    def test_cmd_override_pytest_m_marker_not_falsely_skipped(self, tmp_path):
        mod = load_sync_module()
        repo_dir = tmp_path / "repo_no_tests_dir"
        repo_dir.mkdir()
        (repo_dir / "sample_case.py").write_text(
            "import pytest\n\n@pytest.mark.test_unit\ndef test_one():\n    assert True\n",
            encoding="utf-8",
        )

        cmd = (
            f'"{sys.executable}" -m pytest -m test_unit '
            "-W ignore::pytest.PytestUnknownMarkWarning sample_case.py -q"
        )
        status, detail = mod.run_repo_tests("repo_a", str(repo_dir), command_override=cmd)

        assert status == "PASSED"
        assert detail is None

    def test_cmd_override_quoted_k_expression_not_falsely_skipped(self, tmp_path):
        mod = load_sync_module()
        repo_dir = tmp_path / "repo_no_tests_dir"
        repo_dir.mkdir()
        (repo_dir / "sample_case.py").write_text("def test_foo():\n    assert True\n", encoding="utf-8")

        cmd = f'"{sys.executable}" -m pytest -k "test_foo or test_bar" sample_case.py -q'
        status, detail = mod.run_repo_tests("repo_a", str(repo_dir), command_override=cmd)

        assert status == "PASSED"
        assert detail is None

    def test_cmd_test_failing_k_filter_exits_nonzero_instead_of_skipping(self, tmp_path, monkeypatch, capsys):
        mod = load_sync_module()
        repo_dir = tmp_path / "repo_no_tests_dir"
        repo_dir.mkdir()
        (repo_dir / "sample_case.py").write_text("def test_foo():\n    assert False\n", encoding="utf-8")

        monkeypatch.setattr(mod, "REPOS", {"repo_a": str(repo_dir)})
        monkeypatch.setattr(mod, "REPO_TEST_COMMANDS", {})

        args = argparse.Namespace(
            command="test",
            repo="repo_a",
            stop_on_failure=False,
            cmd=f'"{sys.executable}" -m pytest -k test_foo sample_case.py -q',
            skip_test=None,
        )

        with pytest.raises(SystemExit) as exc:
            mod.cmd_test(args)

        out = capsys.readouterr().out
        assert exc.value.code == 1
        assert "SKIPPED (no tests dir)" not in out

    def test_default_command_still_skips_when_tests_dir_missing(self, tmp_path, monkeypatch):
        mod = load_sync_module()
        repo_dir = tmp_path / "repo_without_tests"
        repo_dir.mkdir()
        monkeypatch.setattr(mod, "REPO_TEST_COMMANDS", {})

        status, detail = mod.run_repo_tests("repo_a", str(repo_dir))

        assert status == "SKIPPED"
        assert detail == "no tests dir"


class TestCommitFailureAbort:
    def test_cmd_commit_returns_true_on_clean_and_successful_commit(self, tmp_path, monkeypatch):
        mod = load_sync_module()
        repo_a = tmp_path / "repo_a"
        init_git_repo(repo_a)

        monkeypatch.setattr(mod, "REPOS", {"repo_a": str(repo_a)})
        monkeypatch.setattr(mod, "get_zid", lambda: "20261208000001")
        monkeypatch.setattr(mod.time, "sleep", lambda _secs: None)

        args = argparse.Namespace(command="commit", message="{zid} test", log_file=None, log_format="code")
        assert mod.cmd_commit(args) is True

        (repo_a / "work.txt").write_text("hello\n", encoding="utf-8")
        assert mod.cmd_commit(args) is True
        assert git_stdout(repo_a, "status", "--porcelain") == ""

    def test_cmd_commit_returns_false_when_stage_fails(self, tmp_path, monkeypatch):
        mod = load_sync_module()
        repo_a = tmp_path / "repo_a"
        init_git_repo(repo_a)
        (repo_a / "work.txt").write_text("dirty\n", encoding="utf-8")

        lock_file = repo_a / ".git" / "index.lock"
        lock_file.write_text("locked", encoding="utf-8")
        try:
            monkeypatch.setattr(mod, "REPOS", {"repo_a": str(repo_a)})
            monkeypatch.setattr(mod, "get_zid", lambda: "20261208000002")
            monkeypatch.setattr(mod.time, "sleep", lambda _secs: None)

            args = argparse.Namespace(command="commit", message="{zid} test", log_file=None, log_format="code")
            assert mod.cmd_commit(args) is False
        finally:
            lock_file.unlink(missing_ok=True)

    def test_cmd_sync_aborts_before_tagging_when_commit_fails(self, tmp_path, monkeypatch, capsys):
        mod = load_sync_module()
        repo_a = tmp_path / "repo_a"
        repo_b = tmp_path / "repo_b"
        init_git_repo(repo_a)
        init_git_repo(repo_b)

        (repo_a / "work_a.txt").write_text("dirty a\n", encoding="utf-8")
        (repo_b / "work_b.txt").write_text("dirty b\n", encoding="utf-8")

        lock_file = repo_a / ".git" / "index.lock"
        lock_file.write_text("locked", encoding="utf-8")
        log_path = tmp_path / "sync.md"
        zids = iter(["20261208000011", "20261208000012", "20261208000013"])
        try:
            monkeypatch.setattr(mod, "REPOS", {"repo_a": str(repo_a), "repo_b": str(repo_b)})
            monkeypatch.setattr(mod, "get_zid", lambda: next(zids))
            monkeypatch.setattr(mod.time, "sleep", lambda _secs: None)

            args = argparse.Namespace(
                command="sync",
                name="snap-abort",
                force=True,
                message="{zid} test",
                log_file=[str(log_path)],
                push=False,
                test=False,
                log_format="code",
                skip_test=None,
            )

            with pytest.raises(SystemExit) as exc:
                mod.cmd_sync(args)

            out = capsys.readouterr().out
            assert exc.value.code == 1
            assert "Commit phase failed. Aborting tag phase." in out
            assert git_stdout(repo_a, "tag", "--list", "snap-abort") == ""
            assert git_stdout(repo_b, "tag", "--list", "snap-abort") == ""
            assert not log_path.exists()
            assert args.log_file == [str(log_path)]
        finally:
            lock_file.unlink(missing_ok=True)


class TestTagPushFailureGating:
    def test_cmd_tag_push_failure_skips_log_and_exits_nonzero(self, tmp_path, monkeypatch):
        mod = load_sync_module()
        repo_a = tmp_path / "repo_a"
        init_git_repo(repo_a)
        log_path = tmp_path / "multi-repo-sync.md"

        monkeypatch.setattr(mod, "REPOS", {"repo_a": str(repo_a)})
        monkeypatch.setattr(mod, "get_zid", lambda: "20261208000021")

        args = argparse.Namespace(
            command="tag",
            name="snap-push-fail",
            force=True,
            message="{zid} tag",
            log_file=[str(log_path)],
            push=True,
            log_format="code",
        )

        with pytest.raises(SystemExit) as exc:
            mod.cmd_tag(args)

        assert exc.value.code == 1
        assert not log_path.exists()

    def test_cmd_tag_push_success_with_bare_remote_logs_and_succeeds(self, tmp_path, monkeypatch):
        mod = load_sync_module()
        bare_remote = tmp_path / "remote.git"
        subprocess.run(["git", "init", "--bare", str(bare_remote)], check=True, capture_output=True, text=True)

        repo_a = tmp_path / "repo_a"
        init_git_repo(repo_a)
        subprocess.run(
            ["git", "remote", "add", "origin", str(bare_remote)],
            cwd=repo_a,
            check=True,
            capture_output=True,
            text=True,
        )
        log_path = tmp_path / "multi-repo-sync.md"

        monkeypatch.setattr(mod, "REPOS", {"repo_a": str(repo_a)})
        monkeypatch.setattr(mod, "get_zid", lambda: "20261208000022")

        args = argparse.Namespace(
            command="tag",
            name="snap-push-ok",
            force=True,
            message="{zid} tag",
            log_file=[str(log_path)],
            push=True,
            log_format="code",
        )

        mod.cmd_tag(args)

        assert git_stdout(bare_remote, "tag", "--list", "snap-push-ok") == "snap-push-ok"
        assert log_path.exists()
        assert "snap-push-ok" in log_path.read_text(encoding="utf-8")


class TestAtomicSyncLogRewrite:
    def _seed_existing_log(self, log_path: Path) -> str:
        content = (
            "# Multi-Repo Sync History\n\n"
            "## Table of Contents\n"
            "- [Release snap-1 (2026-12-08 00:00:00)](#release-snap-1-2026-12-08-000000)\n\n"
            "## Release snap-1 (2026-12-08 00:00:00)\n\n"
            "```text\nREPOSITORY STATUS\nrepo_a     clean\n```\n\n"
            "[Return to Top](#table-of-contents)\n\n"
        )
        log_path.write_text(content, encoding="utf-8")
        return content

    def test_log_tag_to_file_preserves_original_on_replace_error(self, tmp_path, monkeypatch, capsys):
        mod = load_sync_module()
        repo_a = tmp_path / "repo_a"
        init_git_repo(repo_a)
        log_path = tmp_path / "multi-repo-sync.md"
        original_content = self._seed_existing_log(log_path)

        def failing_replace(_src, _dst):
            raise PermissionError("locked by editor")

        monkeypatch.setattr(mod, "REPOS", {"repo_a": str(repo_a)})
        monkeypatch.setattr(mod.os, "replace", failing_replace)

        result = mod.log_tag_to_file("snap-2", str(log_path), log_format="code")
        out = capsys.readouterr().out

        assert result is False
        assert log_path.read_text(encoding="utf-8") == original_content
        assert list(tmp_path.glob("*.tmp")) == []
        assert "Failed to write sync log" in out

    def test_log_tag_to_file_preserves_original_on_mid_write_io_error(self, tmp_path, monkeypatch, capsys):
        mod = load_sync_module()
        repo_a = tmp_path / "repo_a"
        init_git_repo(repo_a)
        log_path = tmp_path / "multi-repo-sync.md"
        original_content = self._seed_existing_log(log_path)

        real_named_tmp = tempfile.NamedTemporaryFile

        class _FailingWriteProxy:
            def __init__(self, inner):
                self._inner = inner
                self.name = inner.name

            def write(self, _data):
                self._inner.write("# partial")
                raise OSError("simulated disk full")

            def flush(self):
                return self._inner.flush()

            def fileno(self):
                return self._inner.fileno()

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc_val, exc_tb):
                return self._inner.__exit__(exc_type, exc_val, exc_tb)

        def failing_named_tmp(*args, **kwargs):
            return _FailingWriteProxy(real_named_tmp(*args, **kwargs))

        monkeypatch.setattr(mod, "REPOS", {"repo_a": str(repo_a)})
        monkeypatch.setattr(tempfile, "NamedTemporaryFile", failing_named_tmp)

        result = mod.log_tag_to_file("snap-2", str(log_path), log_format="code")
        out = capsys.readouterr().out

        assert result is False
        assert log_path.read_text(encoding="utf-8") == original_content
        assert list(tmp_path.glob("*.tmp")) == []
        assert "Failed to write sync log" in out

    def test_log_tag_to_file_atomic_rewrite_preserves_previous_release_and_cleans_tmp(self, tmp_path, monkeypatch):
        mod = load_sync_module()
        repo_a = tmp_path / "repo_a"
        init_git_repo(repo_a)
        log_path = tmp_path / "multi-repo-sync.md"

        monkeypatch.setattr(mod, "REPOS", {"repo_a": str(repo_a)})

        assert mod.log_tag_to_file("snap-1", str(log_path), log_format="code") is True
        assert mod.log_tag_to_file("snap-2", str(log_path), log_format="code") is True

        text = log_path.read_text(encoding="utf-8")
        assert "## Release snap-1" in text
        assert "## Release snap-2" in text
        assert "- [Release snap-1" in text
        assert "- [Release snap-2" in text
        assert list(tmp_path.glob("*.tmp")) == []

    def test_cmd_tag_exits_nonzero_when_log_write_fails(self, tmp_path, monkeypatch, capsys):
        mod = load_sync_module()
        repo_a = tmp_path / "repo_a"
        init_git_repo(repo_a)
        log_path = tmp_path / "multi-repo-sync.md"
        original_content = self._seed_existing_log(log_path)

        def failing_replace(_src, _dst):
            raise PermissionError("locked by editor")

        monkeypatch.setattr(mod, "REPOS", {"repo_a": str(repo_a)})
        monkeypatch.setattr(mod, "get_zid", lambda: "20261209200001")
        monkeypatch.setattr(mod.os, "replace", failing_replace)

        args = argparse.Namespace(
            command="tag",
            name="snap-log-fail",
            force=True,
            message="{zid} tag",
            log_file=[str(log_path)],
            push=False,
            log_format="code",
        )

        with pytest.raises(SystemExit) as exc:
            mod.cmd_tag(args)

        out = capsys.readouterr().out
        assert exc.value.code == 1
        assert log_path.read_text(encoding="utf-8") == original_content
        assert list(tmp_path.glob("*.tmp")) == []
        assert "Failed to write sync log" in out

    def test_cmd_sync_exits_nonzero_when_log_write_fails(self, tmp_path, monkeypatch, capsys):
        mod = load_sync_module()
        repo_a = tmp_path / "repo_a"
        init_git_repo(repo_a)
        log_path = tmp_path / "multi-repo-sync.md"
        original_content = self._seed_existing_log(log_path)

        def failing_replace(_src, _dst):
            raise PermissionError("locked by editor")

        monkeypatch.setattr(mod, "REPOS", {"repo_a": str(repo_a)})
        monkeypatch.setattr(mod, "get_zid", lambda: "20261209200002")
        monkeypatch.setattr(mod.os, "replace", failing_replace)
        monkeypatch.setattr(mod.time, "sleep", lambda _secs: None)

        args = argparse.Namespace(
            command="sync",
            name="snap-sync-log-fail",
            force=True,
            message="{zid} sync",
            log_file=[str(log_path)],
            push=False,
            test=False,
            log_format="code",
            skip_test=None,
        )

        with pytest.raises(SystemExit) as exc:
            mod.cmd_sync(args)

        out = capsys.readouterr().out
        assert exc.value.code == 1
        assert log_path.read_text(encoding="utf-8") == original_content
        assert list(tmp_path.glob("*.tmp")) == []
        assert "Failed to write sync log" in out


class TestRunGitResilience:
    def test_run_git_decodes_non_utf8_bytes_with_replacement(self, tmp_path):
        mod = load_sync_module()
        repo_dir = tmp_path / "repo_bin"
        init_git_repo(repo_dir)
        (repo_dir / "bad.bin").write_bytes(b"prefix \xff\xfe\x80 suffix\n")
        subprocess.run(["git", "add", "bad.bin"], cwd=repo_dir, check=True, capture_output=True, text=True)
        subprocess.run(["git", "commit", "-m", "add binary"], cwd=repo_dir, check=True, capture_output=True, text=True)

        out, err = mod.run_git(str(repo_dir), ["cat-file", "-p", "HEAD:bad.bin"])

        assert out is not None
        assert "prefix" in out
        assert "\ufffd" in out
        assert "suffix" in out
        assert err == ""

    def test_run_git_missing_git_returns_structured_error(self, tmp_path, monkeypatch):
        mod = load_sync_module()

        def raise_missing(*_args, **_kwargs):
            raise FileNotFoundError("git")

        monkeypatch.setattr(mod.subprocess, "run", raise_missing)

        out, err = mod.run_git(str(tmp_path), ["status"])

        assert out is None
        assert "git" in err.lower()
        assert "not found" in err.lower()


class TestSkipTestMixedAndPositional:
    @pytest.mark.parametrize("subcommand", ["test", "sync"])
    @pytest.mark.parametrize("flags", [["-s", "repo_a", "-s"], ["-s", "-s", "repo_a"]])
    def test_mixed_explicit_and_bare_skip_merges_header_defaults(self, subcommand, flags):
        mod = load_sync_module()
        known = {"repo_a": r"U:\voothi\20260101000001-a", "repo_b": r"U:\voothi\20260101000002-b"}

        args = mod.build_parser().parse_args([subcommand, *flags])
        assert getattr(args, "skip_test_use_defaults", False) is True

        skip_repos, reason = mod.resolve_skip_test_repos(
            args.skip_test,
            ["repo_b"],
            known,
            include_defaults=args.skip_test_use_defaults,
        )
        assert skip_repos == frozenset({"repo_a", "repo_b"})
        assert "SYNC_SKIP_TEST_REPOS" in reason

    def test_mixed_explicit_and_bare_skip_fails_fast_when_defaults_empty(self, tmp_path, monkeypatch):
        mod = load_sync_module()
        known = {"repo_a": r"U:\voothi\20260101000001-a"}

        with pytest.raises(ValueError, match="SYNC_SKIP_TEST_REPOS is empty"):
            mod.resolve_skip_test_repos(["repo_a"], [], known, include_defaults=True)

        res = subprocess.run(
            [sys.executable, str(SCRIPT_PATH), "test", "-r", "multi-repo-sync", "-s", "multi-repo-sync", "-s"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        assert res.returncode == 1
        assert "SYNC_SKIP_TEST_REPOS is empty" in res.stdout

        repo_a = tmp_path / "repo_a"
        head_a = init_git_repo(repo_a)
        (repo_a / "work.txt").write_text("pending\n", encoding="utf-8")
        monkeypatch.setattr(mod, "REPOS", {"repo_a": str(repo_a)})
        monkeypatch.setattr(mod, "SYNC_SKIP_TEST_REPOS", [])

        args = argparse.Namespace(
            command="sync",
            name="snap-never",
            force=True,
            message="{zid} test",
            log_file=None,
            push=False,
            test=False,
            log_format="code",
            skip_test=["repo_a"],
            skip_test_use_defaults=True,
        )
        with pytest.raises(SystemExit) as exc:
            mod.cmd_sync(args)

        assert exc.value.code == 1
        assert git_stdout(repo_a, "rev-parse", "HEAD") == head_a
        assert git_stdout(repo_a, "tag", "--list") == ""

    def test_sync_positional_name_ordering_with_skip_test(self):
        mod = load_sync_module()
        parser = mod.build_parser()

        args_before = parser.parse_args(["sync", "snap-1", "-s", "a", "b"])
        assert args_before.name == "snap-1"
        assert args_before.skip_test == ["a", "b"]

        args_double_dash = parser.parse_args(["sync", "-s", "a", "b", "--", "snap-1"])
        assert args_double_dash.name == "snap-1"
        assert args_double_dash.skip_test == ["a", "b"]

        args_bare_double_dash = parser.parse_args(["sync", "-s", "--", "snap-1"])
        assert args_bare_double_dash.name == "snap-1"
        assert args_bare_double_dash.skip_test == []
        assert getattr(args_bare_double_dash, "skip_test_use_defaults", False) is True

        args_greedy = parser.parse_args(["sync", "-s", "a", "snap-1"])
        assert args_greedy.name is None
        assert args_greedy.skip_test == ["a", "snap-1"]
        with pytest.raises(ValueError, match="snap-1"):
            mod.resolve_skip_test_repos(args_greedy.skip_test, [], {"a": r"U:\voothi\20260101000001-a"})

    def test_sync_help_documents_positional_name_ordering_with_skip_test(self):
        res = subprocess.run(
            [sys.executable, str(SCRIPT_PATH), "sync", "--help"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        assert res.returncode == 0
        assert "--" in res.stdout
        assert "before -s" in res.stdout


class TestTagStatusErrorGating:
    @pytest.mark.parametrize("force", [False, True])
    def test_cmd_tag_aborts_nonzero_on_git_status_error_even_with_force(
        self, tmp_path, monkeypatch, capsys, force
    ):
        mod = load_sync_module()
        repo_a = tmp_path / "repo_a"
        init_git_repo(repo_a)
        log_path = tmp_path / "multi-repo-sync.md"

        calls = []

        def fake_run_git(repo_path, git_args, timeout=mod.GIT_TIMEOUT):
            calls.append(list(git_args))
            if git_args[:2] == ["status", "--porcelain"]:
                return None, "command timed out after 60s"
            raise AssertionError(f"Unexpected git call after status error: {git_args}")

        monkeypatch.setattr(mod, "REPOS", {"repo_a": str(repo_a)})
        monkeypatch.setattr(mod, "get_zid", lambda: "20261209200003")
        monkeypatch.setattr(mod, "run_git", fake_run_git)

        args = argparse.Namespace(
            command="tag",
            name="snap-status-err",
            force=force,
            message="{zid} tag",
            log_file=[str(log_path)],
            push=False,
            log_format="code",
        )

        with pytest.raises(SystemExit) as exc:
            mod.cmd_tag(args)

        out = capsys.readouterr().out
        assert exc.value.code == 1
        assert "Aborting tag: one or more repositories failed git status check." in out
        assert calls == [["status", "--porcelain"]]
        assert git_stdout(repo_a, "tag", "--list") == ""
        assert not log_path.exists()


class TestMainCwdAndLogPath:
    def test_main_resolves_relative_log_file_against_caller_cwd_and_restores_cwd(
        self, tmp_path, monkeypatch
    ):
        mod = load_sync_module()
        caller_dir = tmp_path / "caller"
        target_cwd = tmp_path / "target_cwd"
        repo_a = tmp_path / "repo_a"
        caller_dir.mkdir()
        target_cwd.mkdir()
        init_git_repo(repo_a)

        monkeypatch.chdir(caller_dir)
        monkeypatch.setattr(mod, "REPOS", {"repo_a": str(repo_a)})
        monkeypatch.setattr(mod, "get_zid", lambda: "20261209200010")

        mod.main(["-C", str(target_cwd), "tag", "snap-cwd", "--no-push", "-f", "-l", "./custom-sync.md"])

        assert Path.cwd() == caller_dir
        caller_log = caller_dir / "custom-sync.md"
        assert caller_log.exists()
        assert "snap-cwd" in caller_log.read_text(encoding="utf-8")
        assert not (target_cwd / "custom-sync.md").exists()

    def test_main_preserves_trailing_slash_for_relative_log_dir(self, tmp_path, monkeypatch):
        mod = load_sync_module()
        caller_dir = tmp_path / "caller"
        target_cwd = tmp_path / "target_cwd"
        repo_a = tmp_path / "repo_a"
        caller_dir.mkdir()
        target_cwd.mkdir()
        init_git_repo(repo_a)

        monkeypatch.chdir(caller_dir)
        monkeypatch.setattr(mod, "REPOS", {"repo_a": str(repo_a)})
        monkeypatch.setattr(mod, "get_zid", lambda: "20261209200011")

        mod.main(["-C", str(target_cwd), "tag", "snap-dir", "--no-push", "-f", "-l", "./logs.dir/"])

        assert Path.cwd() == caller_dir
        caller_log = caller_dir / "logs.dir" / "multi-repo-sync.md"
        assert caller_log.exists()
        assert "snap-dir" in caller_log.read_text(encoding="utf-8")
        assert not (target_cwd / "logs.dir").exists()

    def test_main_restores_cwd_on_nonzero_exit(self, tmp_path, monkeypatch):
        mod = load_sync_module()
        caller_dir = tmp_path / "caller"
        target_cwd = tmp_path / "target_cwd"
        repo_a = tmp_path / "repo_a"
        caller_dir.mkdir()
        target_cwd.mkdir()
        init_git_repo(repo_a)

        monkeypatch.chdir(caller_dir)
        monkeypatch.setattr(mod, "REPOS", {"repo_a": str(repo_a)})
        monkeypatch.setattr(mod, "get_zid", lambda: "20261209200012")

        with pytest.raises(SystemExit) as exc:
            mod.main(["-C", str(target_cwd), "tag", "foo..bar", "--no-push", "-f"])

        assert exc.value.code == 1
        assert Path.cwd() == caller_dir


class TestTagNameValidation:
    @pytest.mark.parametrize(
        "valid_name",
        [
            "20261209200801",
            "20261209200801-snapshot-desk",
            "v1.2.3",
            "release/v1.0_rc1",
            "foo.locker",
        ],
    )
    def test_validate_tag_name_accepts_valid_refs(self, valid_name):
        mod = load_sync_module()
        assert mod._validate_tag_name(valid_name) == valid_name

    @pytest.mark.parametrize(
        "invalid_name",
        [
            "",
            "@",
            "foo..bar",
            "bad name",
            "bad\tname",
            "@{1}",
            "{unmatched}",
            "foo{bar",
            "foo}bar",
            ".leading",
            "trailing.",
            "/leading",
            "trailing/",
            "a//b",
            "dir/.hidden",
            "snap.lock",
            "dir.lock/tag",
            "-flag",
            "a~1",
            "a^2",
            "a:b",
            "a?b",
            "a*b",
            "a[0]",
            r"a\b",
        ],
    )
    def test_validate_tag_name_rejects_invalid_refs(self, invalid_name):
        mod = load_sync_module()
        with pytest.raises(ValueError):
            mod._validate_tag_name(invalid_name)

    @pytest.mark.parametrize(
        "bad_tag",
        ["foo..bar", "bad name", "@{1}", "{unmatched}", "snap.lock", "foo{bar", "{{escaped}}"],
    )
    def test_cmd_tag_rejects_invalid_tag_names_before_any_git_call(
        self, tmp_path, monkeypatch, capsys, bad_tag
    ):
        mod = load_sync_module()
        repo_a = tmp_path / "repo_a"
        init_git_repo(repo_a)
        log_path = tmp_path / "multi-repo-sync.md"
        run_git_calls = []

        def spy_run_git(*args, **kwargs):
            run_git_calls.append((args, kwargs))
            return "", ""

        monkeypatch.setattr(mod, "REPOS", {"repo_a": str(repo_a)})
        monkeypatch.setattr(mod, "get_zid", lambda: "20261209200020")
        monkeypatch.setattr(mod, "run_git", spy_run_git)

        args = argparse.Namespace(
            command="tag",
            name=bad_tag,
            force=True,
            message="{zid} tag",
            log_file=[str(log_path)],
            push=False,
            log_format="code",
        )

        with pytest.raises(SystemExit) as exc:
            mod.cmd_tag(args)

        out = capsys.readouterr().out
        assert exc.value.code == 1
        assert "sync: Error -" in out
        assert run_git_calls == []
        assert git_stdout(repo_a, "tag", "--list") == ""
        assert not log_path.exists()

    def test_cmd_tag_rejects_malformed_message_placeholder_before_any_git_call(
        self, tmp_path, monkeypatch, capsys
    ):
        mod = load_sync_module()
        repo_a = tmp_path / "repo_a"
        init_git_repo(repo_a)
        log_path = tmp_path / "multi-repo-sync.md"
        run_git_calls = []

        def spy_run_git(*args, **kwargs):
            run_git_calls.append((args, kwargs))
            return "", ""

        monkeypatch.setattr(mod, "REPOS", {"repo_a": str(repo_a)})
        monkeypatch.setattr(mod, "get_zid", lambda: "20261209200021")
        monkeypatch.setattr(mod, "run_git", spy_run_git)

        args = argparse.Namespace(
            command="tag",
            name="snap-ok",
            force=True,
            message="Release {unknown}",
            log_file=[str(log_path)],
            push=False,
            log_format="code",
        )

        with pytest.raises(SystemExit) as exc:
            mod.cmd_tag(args)

        out = capsys.readouterr().out
        assert exc.value.code == 1
        assert "sync: Error -" in out
        assert run_git_calls == []
        assert git_stdout(repo_a, "tag", "--list") == ""
        assert not log_path.exists()
