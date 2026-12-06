import argparse
import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT_PATH = REPO_ROOT / "multi-repo-sync.py"


def load_sync_module():
    """Load multi-repo-sync.py by path without mutating sys.modules globally."""
    spec = importlib.util.spec_from_file_location("multi_repo_sync_under_test", SCRIPT_PATH)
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


def write_check_script(repo_dir: Path, filename: str, exit_code: int, marker_path: Path | None = None) -> str:
    """Write a small Python check script inside a temp repo and return its shell command."""
    lines = ["import sys"]
    if marker_path is not None:
        lines.append("from pathlib import Path")
        lines.append(f"Path({str(marker_path)!r}).write_text('ran', encoding='utf-8')")
    lines.append(f"sys.exit({exit_code})")
    (repo_dir / filename).write_text("\n".join(lines) + "\n", encoding="utf-8")
    return f'"{sys.executable}" {filename}'


class TestResolveSkipTestRepos:
    def test_omitted_flag_returns_empty_even_with_header_defaults(self):
        mod = load_sync_module()
        skip_repos, reason = mod.resolve_skip_test_repos(None, ["a", "b"], {"a": "x", "b": "y"})
        assert skip_repos == frozenset()
        assert reason is None

    def test_bare_flag_uses_header_defaults(self):
        mod = load_sync_module()
        skip_repos, reason = mod.resolve_skip_test_repos([], ["a", "b"], {"a": "x", "b": "y", "c": "z"})
        assert skip_repos == frozenset({"a", "b"})
        assert reason == "via SYNC_SKIP_TEST_REPOS"

    def test_bare_flag_with_empty_defaults_raises(self):
        mod = load_sync_module()
        with pytest.raises(ValueError, match="SYNC_SKIP_TEST_REPOS is empty"):
            mod.resolve_skip_test_repos([], [], {"a": "x"})

    def test_bare_flag_with_unknown_default_raises(self):
        mod = load_sync_module()
        with pytest.raises(ValueError, match="missing-repo"):
            mod.resolve_skip_test_repos([], ["a", "missing-repo"], {"a": "x"})

    def test_explicit_flag_overrides_header_defaults(self):
        mod = load_sync_module()
        skip_repos, reason = mod.resolve_skip_test_repos(["b"], ["a"], {"a": "x", "b": "y"})
        assert skip_repos == frozenset({"b"})
        assert reason == "via --skip-test"

    @pytest.mark.parametrize(
        ("raw_args", "expected"),
        [
            (["a", "b"], frozenset({"a", "b"})),
            (["a,b"], frozenset({"a", "b"})),
            (["a, b", "c"], frozenset({"a", "b", "c"})),
            (["a", "a"], frozenset({"a"})),
        ],
    )
    def test_token_normalization_handles_spaces_commas_and_duplicates(self, raw_args, expected):
        mod = load_sync_module()
        skip_repos, reason = mod.resolve_skip_test_repos(raw_args, [], {"a": "1", "b": "2", "c": "3"})
        assert skip_repos == expected
        assert reason == "via --skip-test"

    @pytest.mark.parametrize("raw_args", [[""], [","], [" , "]])
    def test_empty_explicit_tokens_raise(self, raw_args):
        mod = load_sync_module()
        with pytest.raises(ValueError, match="Empty repository name"):
            mod.resolve_skip_test_repos(raw_args, ["a"], {"a": "1"})

    def test_unknown_explicit_repo_raises(self):
        mod = load_sync_module()
        with pytest.raises(ValueError, match="bad"):
            mod.resolve_skip_test_repos(["a", "bad"], [], {"a": "1"})


class TestBuildParserSkipTest:
    @pytest.mark.parametrize("subcommand", ["sync", "test"])
    def test_omitted_flag_parses_none(self, subcommand):
        mod = load_sync_module()
        args = mod.build_parser().parse_args([subcommand])
        assert args.skip_test is None

    @pytest.mark.parametrize("subcommand", ["sync", "test"])
    @pytest.mark.parametrize("flag", ["-s", "--skip-test"])
    def test_bare_flag_parses_empty_list(self, subcommand, flag):
        mod = load_sync_module()
        args = mod.build_parser().parse_args([subcommand, flag])
        assert args.skip_test == []

    @pytest.mark.parametrize("subcommand", ["sync", "test"])
    def test_space_and_repeated_flags_parse(self, subcommand):
        mod = load_sync_module()
        parser = mod.build_parser()
        assert parser.parse_args([subcommand, "-s", "a", "b"]).skip_test == ["a", "b"]
        assert parser.parse_args([subcommand, "-s", "a", "-s", "b"]).skip_test == ["a", "b"]
        assert parser.parse_args([subcommand, "--skip-test=a,b"]).skip_test == ["a,b"]

    def test_sync_tag_name_and_other_flags_combine_with_skip_test(self):
        mod = load_sync_module()
        parser = mod.build_parser()

        args_with_name = parser.parse_args(["sync", "mytag", "-s", "a", "b"])
        assert args_with_name.name == "mytag"
        assert args_with_name.skip_test == ["a", "b"]

        args_with_push = parser.parse_args(["sync", "-s", "-p"])
        assert args_with_push.skip_test == []
        assert args_with_push.push is True

    def test_test_single_repo_combines_with_skip_test(self):
        mod = load_sync_module()
        args = mod.build_parser().parse_args(["test", "-r", "a", "-s", "a"])
        assert args.repo == "a"
        assert args.skip_test == ["a"]


class TestSkipTestContracts:
    def test_execute_test_suite_never_runs_skipped_repo(self, tmp_path, monkeypatch, capsys):
        mod = load_sync_module()
        repo_a = tmp_path / "repo_a"
        repo_b = tmp_path / "repo_b"
        repo_a.mkdir()
        repo_b.mkdir()
        marker = tmp_path / "repo_a_ran.txt"

        cmd_a = write_check_script(repo_a, "check_a.py", exit_code=1, marker_path=marker)
        cmd_b = write_check_script(repo_b, "check_b.py", exit_code=0)

        monkeypatch.setattr(mod, "REPO_TEST_COMMANDS", {"repo_a": cmd_a, "repo_b": cmd_b})

        ok = mod.execute_test_suite(
            {"repo_a": str(repo_a), "repo_b": str(repo_b)},
            stop_on_failure=True,
            skip_repos={"repo_a"},
            skip_reason="via --skip-test",
        )
        out = capsys.readouterr().out

        assert ok is True
        assert not marker.exists()
        assert "repo_a      SKIPPED (via --skip-test)" in out
        assert "repo_b      PASSED" in out

    def test_cmd_sync_skips_pre_sync_test_only_and_still_commits_and_tags_all(self, tmp_path, monkeypatch, capsys):
        mod = load_sync_module()
        repo_a = tmp_path / "repo_a"
        repo_b = tmp_path / "repo_b"
        init_git_repo(repo_a)
        init_git_repo(repo_b)

        marker = tmp_path / "repo_a_ran.txt"
        cmd_a = write_check_script(repo_a, "check_a.py", exit_code=1, marker_path=marker)
        cmd_b = write_check_script(repo_b, "check_b.py", exit_code=0)

        (repo_a / "work_a.txt").write_text("change a\n", encoding="utf-8")
        (repo_b / "work_b.txt").write_text("change b\n", encoding="utf-8")

        zids = iter(["20261206000001", "20261206000002", "20261206000003"])
        monkeypatch.setattr(mod, "REPOS", {"repo_a": str(repo_a), "repo_b": str(repo_b)})
        monkeypatch.setattr(mod, "REPO_TEST_COMMANDS", {"repo_a": cmd_a, "repo_b": cmd_b})
        monkeypatch.setattr(mod, "SYNC_SKIP_TEST_REPOS", [])
        monkeypatch.setattr(mod, "get_zid", lambda: next(zids))
        monkeypatch.setattr(mod.time, "sleep", lambda _secs: None)

        log_path = tmp_path / "sync.md"
        args = argparse.Namespace(
            command="sync",
            name="snap-1",
            force=False,
            message="{zid} test",
            log_file=[str(log_path)],
            push=False,
            test=True,
            log_format="code",
            skip_test=["repo_a"],
        )

        mod.cmd_sync(args)
        out = capsys.readouterr().out

        assert not marker.exists()
        assert "sync: Skipping pre-sync tests for: repo_a (via --skip-test)" in out
        assert "repo_a      SKIPPED (via --skip-test)" in out
        assert "repo_b      PASSED" in out

        assert git_stdout(repo_a, "status", "--porcelain") == ""
        assert git_stdout(repo_b, "status", "--porcelain") == ""
        assert git_stdout(repo_a, "tag", "--list", "snap-1") == "snap-1"
        assert git_stdout(repo_b, "tag", "--list", "snap-1") == "snap-1"
        assert "work_a.txt" in git_stdout(repo_a, "show", "--name-only", "HEAD")
        assert "work_b.txt" in git_stdout(repo_b, "show", "--name-only", "HEAD")

        log_text = log_path.read_text(encoding="utf-8")
        assert "snap-1" in log_text
        assert "repo_a" in log_text
        assert "repo_b" in log_text

    def test_cmd_sync_aborts_on_unskipped_repo_failure_without_commits_or_tags(self, tmp_path, monkeypatch):
        mod = load_sync_module()
        repo_a = tmp_path / "repo_a"
        repo_b = tmp_path / "repo_b"
        head_a = init_git_repo(repo_a)
        head_b = init_git_repo(repo_b)

        cmd_a = write_check_script(repo_a, "check_a.py", exit_code=1)
        cmd_b = write_check_script(repo_b, "check_b.py", exit_code=1)

        (repo_a / "work_a.txt").write_text("pending a\n", encoding="utf-8")
        (repo_b / "work_b.txt").write_text("pending b\n", encoding="utf-8")

        monkeypatch.setattr(mod, "REPOS", {"repo_a": str(repo_a), "repo_b": str(repo_b)})
        monkeypatch.setattr(mod, "REPO_TEST_COMMANDS", {"repo_a": cmd_a, "repo_b": cmd_b})
        monkeypatch.setattr(mod.time, "sleep", lambda _secs: None)

        args = argparse.Namespace(
            command="sync",
            name="snap-fail",
            force=False,
            message="{zid} test",
            log_file=None,
            push=False,
            test=True,
            log_format="code",
            skip_test=["repo_a"],
        )

        with pytest.raises(SystemExit) as exc:
            mod.cmd_sync(args)

        assert exc.value.code == 1
        assert git_stdout(repo_a, "rev-parse", "HEAD") == head_a
        assert git_stdout(repo_b, "rev-parse", "HEAD") == head_b
        assert git_stdout(repo_a, "tag", "--list") == ""
        assert git_stdout(repo_b, "tag", "--list") == ""
        assert "work_a.txt" in git_stdout(repo_a, "status", "--porcelain")
        assert "work_b.txt" in git_stdout(repo_b, "status", "--porcelain")

    def test_cmd_sync_bare_skip_flag_uses_header_config(self, tmp_path, monkeypatch, capsys):
        mod = load_sync_module()
        repo_a = tmp_path / "repo_a"
        repo_b = tmp_path / "repo_b"
        init_git_repo(repo_a)
        init_git_repo(repo_b)

        cmd_a = write_check_script(repo_a, "check_a.py", exit_code=1)
        cmd_b = write_check_script(repo_b, "check_b.py", exit_code=0)

        (repo_a / "work_a.txt").write_text("change a\n", encoding="utf-8")
        (repo_b / "work_b.txt").write_text("change b\n", encoding="utf-8")

        zids = iter(["20261206000011", "20261206000012", "20261206000013"])
        monkeypatch.setattr(mod, "REPOS", {"repo_a": str(repo_a), "repo_b": str(repo_b)})
        monkeypatch.setattr(mod, "REPO_TEST_COMMANDS", {"repo_a": cmd_a, "repo_b": cmd_b})
        monkeypatch.setattr(mod, "SYNC_SKIP_TEST_REPOS", ["repo_a"])
        monkeypatch.setattr(mod, "get_zid", lambda: next(zids))
        monkeypatch.setattr(mod.time, "sleep", lambda _secs: None)

        args = argparse.Namespace(
            command="sync",
            name="snap-bare",
            force=False,
            message="{zid} test",
            log_file=None,
            push=False,
            test=True,
            log_format="code",
            skip_test=[],
        )

        mod.cmd_sync(args)
        out = capsys.readouterr().out

        assert "repo_a      SKIPPED (via SYNC_SKIP_TEST_REPOS)" in out
        assert "repo_b      PASSED" in out
        assert git_stdout(repo_a, "tag", "--list", "snap-bare") == "snap-bare"
        assert git_stdout(repo_b, "tag", "--list", "snap-bare") == "snap-bare"

    def test_cmd_sync_fails_fast_on_unknown_skip_repo_even_with_no_test(self, tmp_path, monkeypatch):
        mod = load_sync_module()
        repo_a = tmp_path / "repo_a"
        head_a = init_git_repo(repo_a)
        (repo_a / "work_a.txt").write_text("pending a\n", encoding="utf-8")

        monkeypatch.setattr(mod, "REPOS", {"repo_a": str(repo_a)})

        args = argparse.Namespace(
            command="sync",
            name="snap-never",
            force=False,
            message="{zid} test",
            log_file=None,
            push=False,
            test=False,
            log_format="code",
            skip_test=["unknown-repo"],
        )

        with pytest.raises(SystemExit) as exc:
            mod.cmd_sync(args)

        assert exc.value.code == 1
        assert git_stdout(repo_a, "rev-parse", "HEAD") == head_a
        assert git_stdout(repo_a, "tag", "--list") == ""

    def test_cmd_sync_skips_pre_sync_test_by_repo_zid_and_commits_tags_all(self, tmp_path, monkeypatch, capsys):
        mod = load_sync_module()
        repo_a = tmp_path / "20260101000001-repo-a"
        repo_b = tmp_path / "20260101000002-repo-b"
        init_git_repo(repo_a)
        init_git_repo(repo_b)

        marker = tmp_path / "repo_a_ran.txt"
        cmd_a = write_check_script(repo_a, "check_a.py", exit_code=1, marker_path=marker)
        cmd_b = write_check_script(repo_b, "check_b.py", exit_code=0)

        (repo_a / "work_a.txt").write_text("change a\n", encoding="utf-8")
        (repo_b / "work_b.txt").write_text("change b\n", encoding="utf-8")

        zids = iter(["20261206000021", "20261206000022", "20261206000023"])
        monkeypatch.setattr(mod, "REPOS", {"repo_a": str(repo_a), "repo_b": str(repo_b)})
        monkeypatch.setattr(mod, "REPO_TEST_COMMANDS", {"repo_a": cmd_a, "repo_b": cmd_b})
        monkeypatch.setattr(mod, "SYNC_SKIP_TEST_REPOS", [])
        monkeypatch.setattr(mod, "get_zid", lambda: next(zids))
        monkeypatch.setattr(mod.time, "sleep", lambda _secs: None)

        args = argparse.Namespace(
            command="sync",
            name="snap-zid",
            force=False,
            message="{zid} test",
            log_file=None,
            push=False,
            test=True,
            log_format="code",
            skip_test=["20260101000001"],
        )

        mod.cmd_sync(args)
        out = capsys.readouterr().out

        assert not marker.exists()
        assert "sync: Skipping pre-sync tests for: repo_a (via --skip-test)" in out
        assert "repo_a      SKIPPED (via --skip-test)" in out
        assert "repo_b      PASSED" in out
        assert git_stdout(repo_a, "status", "--porcelain") == ""
        assert git_stdout(repo_b, "status", "--porcelain") == ""
        assert git_stdout(repo_a, "tag", "--list", "snap-zid") == "snap-zid"
        assert git_stdout(repo_b, "tag", "--list", "snap-zid") == "snap-zid"


class TestRepoZidResolution:
    @pytest.mark.parametrize(
        ("repo_path", "expected_zid"),
        [
            (r"U:\voothi\20260629183335-kardenwort-desk", "20260629183335"),
            ("U:/voothi/20260629183335-kardenwort-desk/", "20260629183335"),
            (r"U:\voothi\20260629183335", "20260629183335"),
            (r"U:\voothi\20260629183335_repo", "20260629183335"),
            (r"U:\voothi.vault", None),
            (r"U:\voothi\2026-short", None),
            (r"U:\voothi\123456789012345-too-long", None),
        ],
    )
    def test_extract_repo_zid(self, repo_path, expected_zid):
        mod = load_sync_module()
        assert mod.extract_repo_zid(repo_path) == expected_zid

    def test_resolve_repo_identifier_accepts_key_zid_and_folder(self):
        mod = load_sync_module()
        known = {
            "kardenwort-desk": r"U:\voothi\20260629183335-kardenwort-desk",
            "vault": r"U:\voothi.vault",
        }
        assert mod.resolve_repo_identifier("kardenwort-desk", known) == "kardenwort-desk"
        assert mod.resolve_repo_identifier("20260629183335", known) == "kardenwort-desk"
        assert mod.resolve_repo_identifier("20260629183335-kardenwort-desk", known) == "kardenwort-desk"

    @pytest.mark.parametrize("bad_id", ["", "   ", None])
    def test_resolve_repo_identifier_empty_raises(self, bad_id):
        mod = load_sync_module()
        with pytest.raises(ValueError, match="Empty repository identifier"):
            mod.resolve_repo_identifier(bad_id, {"a": r"U:\voothi\20260101000001-a"})

    def test_resolve_repo_identifier_unknown_and_ambiguous_raise(self):
        mod = load_sync_module()
        known = {
            "repo-one": r"U:\voothi\20260101000001-one",
            "repo-two": r"U:\voothi\20260101000001-two",
        }
        with pytest.raises(ValueError, match="Ambiguous repository identifier '20260101000001'"):
            mod.resolve_repo_identifier("20260101000001", known)
        with pytest.raises(ValueError, match="Repository '20269999999999' not found in configuration"):
            mod.resolve_repo_identifier("20269999999999", known)

    def test_resolve_skip_test_repos_handles_zids_folders_mixed_and_int_defaults(self):
        mod = load_sync_module()
        known = {
            "kardenwort-desk": r"U:\voothi\20260629183335-kardenwort-desk",
            "autohotkey": r"U:\voothi\20240411110510-autohotkey",
            "vault": r"U:\voothi.vault",
        }

        assert mod.resolve_skip_test_repos(["20260629183335"], [], known) == (
            frozenset({"kardenwort-desk"}),
            "via --skip-test",
        )
        assert mod.resolve_skip_test_repos(
            ["20260629183335, vault", "20240411110510-autohotkey", "kardenwort-desk"],
            [],
            known,
        ) == (
            frozenset({"kardenwort-desk", "vault", "autohotkey"}),
            "via --skip-test",
        )
        assert mod.resolve_skip_test_repos([], ["20260629183335"], known) == (
            frozenset({"kardenwort-desk"}),
            "via SYNC_SKIP_TEST_REPOS",
        )
        assert mod.resolve_skip_test_repos([], [20260629183335], known) == (
            frozenset({"kardenwort-desk"}),
            "via SYNC_SKIP_TEST_REPOS",
        )

    def test_resolve_skip_test_repos_rejects_ambiguous_and_unknown_zids(self):
        mod = load_sync_module()
        known = {
            "repo-one": r"U:\voothi\20260101000001-one",
            "repo-two": r"U:\voothi\20260101000001-two",
        }
        with pytest.raises(ValueError, match="Ambiguous repository in --skip-test '20260101000001'"):
            mod.resolve_skip_test_repos(["20260101000001"], [], known)
        with pytest.raises(ValueError, match="Unknown repository in --skip-test: 20269999999999"):
            mod.resolve_skip_test_repos(["20269999999999"], [], known)


class TestCliSubprocess:
    @pytest.mark.parametrize("argv", [["--help"], ["test", "--help"], ["sync", "--help"]])
    def test_help_mentions_skip_test_and_config(self, argv):
        res = subprocess.run(
            [sys.executable, str(SCRIPT_PATH), *argv],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        assert res.returncode == 0
        assert "--skip-test" in res.stdout
        assert "SYNC_SKIP_TEST_REPOS" in res.stdout

    @pytest.mark.parametrize("subcommand", ["test", "sync"])
    def test_unknown_repo_fails_fast_with_exit_1(self, subcommand):
        res = subprocess.run(
            [sys.executable, str(SCRIPT_PATH), subcommand, "-s", "nonexistent-repo"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        assert res.returncode == 1
        assert "Unknown repository in --skip-test: nonexistent-repo" in res.stdout

    @pytest.mark.parametrize("subcommand", ["test", "sync"])
    def test_bare_skip_flag_with_empty_config_fails_fast(self, subcommand):
        res = subprocess.run(
            [sys.executable, str(SCRIPT_PATH), subcommand, "-s"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        assert res.returncode == 1
        assert "SYNC_SKIP_TEST_REPOS is empty" in res.stdout

    def test_cli_test_accepts_repo_and_skip_test_by_zid(self):
        res = subprocess.run(
            [sys.executable, str(SCRIPT_PATH), "test", "-r", "20260706123954", "-s", "20260706123954"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        assert res.returncode == 0
        assert "sync: Skipping tests for: multi-repo-sync (via --skip-test)" in res.stdout
        assert "multi-repo-sync  SKIPPED (via --skip-test)" in res.stdout

    def test_cli_unknown_zid_fails_fast(self):
        res_repo = subprocess.run(
            [sys.executable, str(SCRIPT_PATH), "test", "-r", "20269999999999"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        assert res_repo.returncode == 1
        assert "Repository '20269999999999' not found in configuration." in res_repo.stdout

        res_skip = subprocess.run(
            [sys.executable, str(SCRIPT_PATH), "test", "-s", "20269999999999"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        assert res_skip.returncode == 1
        assert "Unknown repository in --skip-test: 20269999999999" in res_skip.stdout
