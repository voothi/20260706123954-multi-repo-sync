#!/usr/bin/env python3
import os
import sys
import time
import shlex
import tempfile
import argparse
import subprocess
import re
import string
from pathlib import Path

# Coordinated Repositories Configuration
REPOS = {
    "kardenwort-desk": r"U:\voothi\20260629183335-kardenwort-desk",
    "kardenwort": r"U:\voothi\20261011131135-kardenwort",
    "autohotkey": r"U:\voothi\20240411110510-autohotkey",
    "kardenwort-core": r"U:\voothi\20241223170748-kardenwort",
    # "oxford-3000-5000": r"U:\voothi\20260715190122-oxford-3000-5000",
    # "german-5000": r"U:\voothi\20260716201616-german-5000",
    # "goldendict": r"U:\voothi\20260113230706-goldendict",
    "deep-translator-11": r"U:\voothi\20241122093311-deep-translator",
    "deep-translator-44": r"U:\voothi\20260209094544-deep-translator",
    # "spacy-env": r"U:\voothi\20250825231214-spacy-env",
    "multi-repo-sync": r"U:\voothi\20260706123954-multi-repo-sync",
    "vault": r"U:\voothi.vault",
    "anki-templates": r"U:\voothi\20241106211123-anki-templates",
    "ankiconnect": r"U:\voothi\20251110002755-kardenwort-ankiconnect",
    "anki-importer": r"U:\voothi\20250401192017-anki-csv-importer",
    "intellifiller": r"U:\voothi\20251206123938-intellifiller-ai-addon-for-anki",
    # "openspec": r"U:\voothi\20260406202446-openspec",
    "argo": r"U:\voothi\20241121100211-argotranslate",
    # "lingva": r"U:\voothi\20250214181911-lingva-translate-cli",
    # "kardenwort-mpv": r"U:\voothi\20260308110646-kardenwort-mpv",
    # "kardenwort-quiz": r"U:\voothi\20260622113607-kardenwort-quiz",
    # "gd-anki-search": r"U:\voothi\20240408222910-goldendict-anki-search",
    "piper-tts": r"U:\voothi\20241206010110-piper-tts",
    "anki-gtts-player": r"U:\voothi\20250421115831-anki-gtts-player",
    "anki-tts-cli": r"U:\voothi\20260119103526-anki-tts-cli",
    "zid": r"U:\voothi\20241116203211-zid",
    "zid-name": r"U:\voothi\20240929203511-zid-name",
    # "obsdn-templates": r"U:\voothi\20250831153442-obsidian-templates",
    "note-creator": r"U:\voothi\20260529182202-obsidian-note-creator",
    "paste-image": r"U:\voothi\20260529201233-obsidian-paste-image",
    "remove-newline": r"U:\voothi\20240310195111-remove-newline-util",
    # "whisper": r"U:\voothi\20250228230803-whisper",
    # "subtitles": r"U:\voothi\20251228104300-subtitles",
    # "createjunction": r"U:\voothi\20251206145855-createjunction",
    # "convert-to-lf": r"U:\voothi\20241220151407-convert-to-lf",
    # "default": r"U:\voothi\20260531201104-default"
}

ZID_SCRIPT = r"U:\voothi\20241116203211-zid\zid.py"
DEFAULT_LOG_FILENAME = "multi-repo-sync.md"
DEFAULT_LOG_PATHS = [r"U:\voothi.vault\multi-repo-sync.md"]    # Default log paths to record sync history if -l/--log-file is omitted (e.g. [r"U:\voothi.vault\multi-repo-sync.md"])
GIT_REMOTE = "origin"
PUSH_TAGS = True  # Whether to push tags to remote origin repository by default
DELETE_REMOTE_TAGS = True  # Whether to delete tags from remote origin repository by default when deleting
LOG_COMMIT_VAL = "both"  # Options: "hash" (commit hash), "msg" (commit message/ZID), "both" (hash (msg))
LOG_FORMAT = "code"  # Options: "table" (Markdown table), "code" (Fenced code block text), "log" (Plain text log line)
LOG_NEWLINE = "lf"  # Options: "auto" (OS default), "lf" (\n), "crlf" (\r\n)
DEFAULT_CWD = r"U:\voothi\20260629183335-kardenwort-desk"   # Default working directory context (None means use shell's current directory)
DEFAULT_TAG_NAME_TEMPLATE = "{zid}-snapshot-desk"
DEFAULT_TAG_MSG_TEMPLATE = "Coordinated snapshot {zid} to desk"
DEFAULT_COMMIT_MSG_TEMPLATE = "{zid} to desk"
REVERSE_TAGS_ORDER = True  # Display tags starting from the latest/last (True) or alphabetical/chronological order (False)
STATUS_TAGS_MAX_LEN = 40  # Maximum character length for tags column in status output (None for unlimited)
STATUS_TAGS_MAX_COUNT = 3  # Maximum number of tags to show in status output (None or 0 for unlimited)
LOG_TAGS_MAX_LEN = 3   # Maximum character length for tags column in log files (None for unlimited)
LOG_TAGS_MAX_COUNT = 3  # Maximum number of tags to show in log files (None or 0 for unlimited)
STATUS_COLUMNS = ["REPOSITORY", "STATUS", "COMMIT", "MESSAGE", "TAGS"]  # Options: "REPOSITORY", "STATUS", "BRANCH", "COMMIT", "TAGS", "MESSAGE"
LOG_COLUMNS = ["REPOSITORY", "STATUS", "BRANCH", "COMMIT", "MESSAGE", "TAGS"]  # Options: "REPOSITORY", "STATUS", "BRANCH", "COMMIT", "TAGS", "MESSAGE"
DEFAULT_TEST_COMMAND = r".\venv\Scripts\pytest.exe tests\ -q"
FALLBACK_TEST_COMMAND = r"python -m pytest tests\ -q"
REPO_TEST_COMMANDS = {
    "autohotkey": r"python run_tests.py",
    "deep-translator-44": r'python -m pytest tests\test_net.py tests\test_net_perf.py tests\test_cli.py tests\test_data.py tests\test_engines_registry.py tests\test_httpresponse.py tests\test_lazy_registry.py -q',
}
AUTO_SKIP_TESTS_IF_NO_DIR = True
SYNC_REQUIRE_TESTS = True
SYNC_SKIP_TEST_REPOS = []  # Default repositories to skip during tests when -s/--skip-test is passed without arguments (names, folders, or ZIDs; e.g. ["kardenwort-desk"] or ["20260629183335"])
GIT_TIMEOUT = 60  # Default timeout in seconds for git subprocess operations

def run_git(repo_path, args, timeout=GIT_TIMEOUT):
    try:
        res = subprocess.run(
            ["git"] + args,
            cwd=repo_path,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=True,
            timeout=timeout,
        )
        return (res.stdout or "").strip(), (res.stderr or "").strip()
    except FileNotFoundError:
        return None, "git executable not found in PATH"
    except subprocess.TimeoutExpired:
        return None, f"command timed out after {timeout}s"
    except subprocess.CalledProcessError as e:
        return None, (e.stderr or "").strip()

def get_zid():
    if not os.path.exists(ZID_SCRIPT):
        # Fallback to generating a timestamp locally if the ZID script is not found
        print(f"sync: Warning - ZID script not found at '{ZID_SCRIPT}'. Falling back to system datetime.")
        import datetime
        return datetime.datetime.now().strftime("%Y%m%d%H%M%S")
    try:
        res = subprocess.run(
            ["python", ZID_SCRIPT, "--no-clipboard"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=True
        )
        return res.stdout.strip()
    except Exception as e:
        print(f"sync: Warning - Failed to execute ZID script ({e}). Falling back to system datetime.")
        import datetime
        return datetime.datetime.now().strftime("%Y%m%d%H%M%S")

def format_tags(tags_list, max_len=None, max_tags=None):
    if not tags_list:
        return "-"
        
    has_more_by_count = False
    if max_tags is not None and max_tags > 0 and len(tags_list) > max_tags:
        tags_list_limited = tags_list[:max_tags]
        has_more_by_count = True
    else:
        tags_list_limited = tags_list
        
    joined = ", ".join(tags_list_limited)
    if max_len is None:
        if has_more_by_count:
            return joined + ", ..."
        return joined
        
    if len(joined) <= max_len and not has_more_by_count:
        return joined
        
    result = []
    for tag in tags_list_limited:
        candidate_tags = result + [tag]
        candidate_str = ", ".join(candidate_tags) + ", ..."
        if len(candidate_str) > max_len:
            break
        result.append(tag)
        
    if not result:
        if max_len <= 3:
            return tags_list_limited[0][:max_len]
        return tags_list_limited[0][:max_len - 3] + "..."
        
    return ", ".join(result) + ", ..."

def cmd_status(args):
    # Collect all repository status details
    rows = []
    for name, path in REPOS.items():
        if not os.path.exists(path):
            rows.append({
                "REPOSITORY": name,
                "STATUS": "missing",
                "BRANCH": "-",
                "COMMIT": "-",
                "TAGS": "-",
                "MESSAGE": "(path not found)"
            })
            continue
            
        branch, _ = run_git(path, ["rev-parse", "--abbrev-ref", "HEAD"])
        commit_hash, _ = run_git(path, ["log", "-1", "--pretty=format:%h"])
        commit_msg, _ = run_git(path, ["log", "-1", "--pretty=format:%s"])
        tags, _ = run_git(path, ["tag", "--points-at", "HEAD"])
        dirty, _ = run_git(path, ["status", "--porcelain"])
        
        tags_list = tags.splitlines() if tags else []
        if REVERSE_TAGS_ORDER:
            tags_list.reverse()
        
        rows.append({
            "REPOSITORY": name,
            "STATUS": "dirty" if dirty else "clean",
            "BRANCH": branch if branch else "detached",
            "COMMIT": commit_hash if commit_hash else "-",
            "TAGS": format_tags(tags_list, max_len=STATUS_TAGS_MAX_LEN, max_tags=STATUS_TAGS_MAX_COUNT),
            "MESSAGE": commit_msg if commit_msg else "(No commits)"
        })
        
    # Dynamically compute column widths for enabled columns
    widths = {}
    for col in STATUS_COLUMNS:
        widths[col] = max(max(len(r.get(col, "")) for r in rows), len(col))
    
    # Print aligned columns
    header_parts = []
    for idx, col in enumerate(STATUS_COLUMNS):
        if idx == len(STATUS_COLUMNS) - 1:
            header_parts.append(col)
        else:
            header_parts.append(f"{col:<{widths[col]}}")
    print(" ".join(header_parts))
    
    for r in rows:
        row_parts = []
        for idx, col in enumerate(STATUS_COLUMNS):
            val = r.get(col, "")
            if idx == len(STATUS_COLUMNS) - 1:
                row_parts.append(val)
            else:
                row_parts.append(f"{val:<{widths[col]}}")
        print(" ".join(row_parts))

def _find_dirty_repos():
    """Return (dirty_repo_pairs, had_error) for existing configured repositories."""
    dirty_repos = []
    had_error = False
    for name, path in REPOS.items():
        if not os.path.exists(path):
            continue
        dirty, err = run_git(path, ["status", "--porcelain"])
        if dirty is None:
            print(f"{name}: Error - Failed to inspect status ({err})")
            had_error = True
        elif dirty:
            dirty_repos.append((name, path))
    return dirty_repos, had_error

def _confirm_dirty_repos_for_tag(args):
    """Warn and optionally prompt before tagging dirty repositories; return False to abort."""
    dirty_pairs, had_error = _find_dirty_repos()
    if had_error:
        print("sync: Error - Aborting tag: one or more repositories failed git status check.")
        return False
    if not dirty_pairs:
        return True
    dirty_names = [name for name, _ in dirty_pairs]
    print(f"sync: Warning - The following repositories have uncommitted changes: {', '.join(dirty_names)}")
    print("sync: The tag will be attached to the latest commit, not the uncommitted workspace changes.")
    if args.force:
        return True
    if input("sync: Do you want to proceed? [y/N]: ").strip().lower() != "y":
        print("sync: Aborted.")
        return False
    return True

def _tag_single_repo(name, path, tag_name, tag_msg, push):
    """Create and optionally push an annotated tag in a single repository; return True on success."""
    if not os.path.exists(path):
        print(f"{name}: Skipped (path not found)")
        return True

    out_tag, err = run_git(path, ["tag", "-a", tag_name, "-m", tag_msg])
    if out_tag is None:
        print(f"{name}: Error - Failed to tag ({err})")
        return False

    print(f"{name}: Tag complete")
    if not push:
        return True

    print(f"{name}: Pushing tag [remote={GIT_REMOTE}]...")
    out_push, err_push = run_git(path, ["push", GIT_REMOTE, tag_name])
    if out_push is None:
        print(f"{name}: Error - Failed to push tag ({err_push})")
        return False

    print(f"{name}: Push complete")
    return True

_TAG_FORBIDDEN_CHARS_RE = re.compile(r"[\x00-\x20\x7f\s~^:?*\[\\{}]")
_TAG_FORBIDDEN_PATTERNS = (
    (re.compile(r"\.\.|//|@\{|/\.|\.lock(?:/|\Z)"), "contains forbidden git ref sequence"),
    (re.compile(r"^[./-]|[./]\Z"), "has invalid leading or trailing character"),
    (_TAG_FORBIDDEN_CHARS_RE, "contains whitespace, control, brace, or forbidden git ref characters"),
)

def _validate_tag_name(tag_name: str) -> str:
    """Validate a resolved git tag name against git ref-format rules; return tag_name or raise ValueError."""
    if not isinstance(tag_name, str) or not tag_name or tag_name == "@":
        raise ValueError(f"Invalid tag name '{tag_name}': must be a non-empty valid git ref name.")
    for pattern, reason in _TAG_FORBIDDEN_PATTERNS:
        if pattern.search(tag_name):
            raise ValueError(f"Invalid tag name '{tag_name}': {reason}.")
    return tag_name

def _format_template(template, values, label):
    """Safely format a template allowing only keys in values; fail fast on malformed braces."""
    try:
        fields = list(string.Formatter().parse(template))
    except ValueError as e:
        raise ValueError(f"Invalid {label} template '{template}': {e}") from e
    for _literal, field_name, format_spec, conversion in fields:
        if field_name is None:
            continue
        if field_name not in values or format_spec or conversion:
            raise ValueError(
                f"Invalid placeholder '{{{field_name}}}' in {label} template '{template}'."
            )
    return template.format(**values)

def _resolve_tag_inputs(args, zid_val):
    """Format and validate tag name and tag message templates."""
    raw_name = getattr(args, "name", None)
    raw_msg = getattr(args, "message", None)
    name_template = DEFAULT_TAG_NAME_TEMPLATE if raw_name is None else raw_name
    msg_template = DEFAULT_TAG_MSG_TEMPLATE if raw_msg is None else raw_msg
    tag_name = _validate_tag_name(_format_template(name_template, {"zid": zid_val}, "tag name"))
    tag_msg = _format_template(msg_template, {"zid": zid_val, "tag_name": tag_name}, "tag message")
    return tag_name, tag_msg

def _log_to_files(tag_name, args):
    """Write sync history entries for all configured log paths; return True if all succeed."""
    all_ok = True
    for log_path in getattr(args, "log_file", None) or []:
        if not log_tag_to_file(tag_name, log_path, log_format=args.log_format):
            all_ok = False
    return all_ok

def cmd_tag(args):
    zid_val = get_zid()
    try:
        tag_name, tag_msg = _resolve_tag_inputs(args, zid_val)
    except ValueError as e:
        print(f"sync: Error - {e}")
        sys.exit(1)

    print(f"sync: Creating coordinated tag [name={tag_name}]")
    if not _confirm_dirty_repos_for_tag(args):
        sys.exit(1)

    success = True
    for name, path in REPOS.items():
        if not _tag_single_repo(name, path, tag_name, tag_msg, args.push):
            success = False

    if not success:
        print("sync: Error - Tagging or pushing failed for one or more repositories. Skipping sync log.")
        sys.exit(1)

    if not _log_to_files(tag_name, args):
        sys.exit(1)

def log_tag_to_file(tag_name, log_path_str, log_format=None):
    import datetime
    log_path = Path(log_path_str)
    
    newline_char = None if LOG_NEWLINE == "auto" else ("\r\n" if LOG_NEWLINE == "crlf" else "\n")
    
    # 1. Resolve log_format orthogonally: fall back to file suffix if format is not explicitly passed
    resolved_format = log_format
    if resolved_format is None:
        if log_path.suffix.lower() == ".log":
            resolved_format = "log"
        elif log_path.suffix.lower() == ".md":
            resolved_format = LOG_FORMAT if LOG_FORMAT != "log" else "code"
        else:
            resolved_format = LOG_FORMAT
            
    # 2. If path is a directory or lacks suffix, append default filename
    if log_path.is_dir() or log_path_str.endswith(("/", "\\")) or not log_path.suffix:
        default_name = "multi-repo-sync.log" if resolved_format == "log" else DEFAULT_LOG_FILENAME
        log_path = log_path / default_name
        
    # Re-verify format if we appended default filename and log_format was not explicitly passed
    if log_format is None:
        if log_path.suffix.lower() == ".log":
            resolved_format = "log"
        else:
            resolved_format = LOG_FORMAT if LOG_FORMAT != "log" else "code"
            
    # Get commit identifiers and statuses based on configuration
    hashes = {}
    for name, path in REPOS.items():
        if os.path.exists(path):
            branch, _ = run_git(path, ["rev-parse", "--abbrev-ref", "HEAD"])
            commit_hash, _ = run_git(path, ["log", "-1", "--pretty=format:%h"])
            commit_msg, _ = run_git(path, ["log", "-1", "--pretty=format:%s"])
            tags, _ = run_git(path, ["tag", "--points-at", "HEAD"])
            dirty, _ = run_git(path, ["status", "--porcelain"])
            
            tags_list = tags.splitlines() if tags else []
            if REVERSE_TAGS_ORDER:
                tags_list.reverse()
            hashes[name] = {
                "REPOSITORY": name,
                "STATUS": "dirty" if dirty else "clean",
                "BRANCH": branch if branch else "detached",
                "COMMIT": commit_hash if commit_hash else "-",
                "TAGS": format_tags(tags_list, max_len=LOG_TAGS_MAX_LEN, max_tags=LOG_TAGS_MAX_COUNT),
                "MESSAGE": commit_msg if commit_msg else "-"
            }
        else:
            hashes[name] = {
                "REPOSITORY": name,
                "STATUS": "missing",
                "BRANCH": "-",
                "COMMIT": "-",
                "TAGS": "-",
                "MESSAGE": "absent"
            }
            
    date_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    
    try:
        write_header = not log_path.exists() or log_path.stat().st_size == 0
        log_path.parent.mkdir(parents=True, exist_ok=True)
        
        if resolved_format in ("log", "table"):
            with open(log_path, "a", encoding="utf-8", newline=newline_char) as f:
                if resolved_format == "log":
                    # Flat single-line log format (perfect for sorting by ZID)
                    parts = [f"{tag_name}", f"[{date_str}]"]
                    for name in REPOS.keys():
                        if hashes[name]["STATUS"] == "missing":
                            parts.append(f"{name}:absent")
                        else:
                            c_hash = hashes[name]["COMMIT"]
                            c_msg = hashes[name]["MESSAGE"]
                            if LOG_COMMIT_VAL == "msg":
                                val = c_msg
                            elif LOG_COMMIT_VAL == "both":
                                val = f"{c_hash}({c_msg})"
                            else:  # "hash"
                                val = c_hash
                            parts.append(f"{name}:{val}")
                    f.write(" ".join(parts) + "\n")
                elif resolved_format == "table":
                    # Flat horizontal table (perfect for sorting by ZID)
                    repo_names = list(REPOS.keys())
                    if write_header:
                        f.write("# Multi-Repo Sync History\n\n")
                        headers = ["Tag / ZID", "Date"] + repo_names
                        alignments = [":---"] * len(headers)
                        f.write("| " + " | ".join(headers) + " |\n")
                        f.write("| " + " | ".join(alignments) + " |\n")
                    
                    row_data = [tag_name, date_str]
                    for name in repo_names:
                        if hashes[name]["STATUS"] == "missing":
                            row_data.append("absent")
                        else:
                            c_hash = hashes[name]["COMMIT"]
                            c_msg = hashes[name]["MESSAGE"]
                            if LOG_COMMIT_VAL == "msg":
                                row_data.append(c_msg)
                            elif LOG_COMMIT_VAL == "both":
                                row_data.append(f"{c_hash} ({c_msg})")
                            else:  # "hash"
                                row_data.append(c_hash)
                    
                    f.write("| " + " | ".join(row_data) + " |\n")
        else:
            # Vertical/detailed format per release (code block or vertical table)
            # Parse existing sections to maintain chronological TOC
            sections = []
            if log_path.exists() and log_path.stat().st_size > 0:
                with open(log_path, "r", encoding="utf-8", newline=newline_char) as f:
                    content = f.read()
                parts = content.split("## Release ")
                for part in parts[1:]:
                    lines = part.strip().splitlines()
                    if not lines:
                        continue
                    header_line = lines[0].strip()
                    body = "\n".join(lines[1:])
                    # Strip existing navigation links
                    if "[Return to Top]" in body:
                        body = body.split("[Return to Top]")[0].strip()
                    
                    tag_name_extracted = header_line.split("(")[0].strip()
                    date_str_extracted = ""
                    if "(" in header_line:
                        date_str_extracted = header_line.split("(")[1].replace(")", "").strip()
                    
                    sections.append({
                        "tag": tag_name_extracted,
                        "date": date_str_extracted,
                        "body": body.strip()
                    })
            
            # Generate the new section body
            new_body = ""
            if resolved_format == "code":
                widths = {}
                for col in LOG_COLUMNS:
                    widths[col] = max(max(len(hashes[n].get(col, "")) for n in REPOS.keys()), len(col))
                
                new_body += "```text\n"
                header_parts = []
                for idx, col in enumerate(LOG_COLUMNS):
                    if idx == len(LOG_COLUMNS) - 1:
                        header_parts.append(col)
                    else:
                        header_parts.append(f"{col:<{widths[col]}}")
                new_body += " ".join(header_parts) + "\n"
                
                for name in REPOS.keys():
                    row_parts = []
                    for idx, col in enumerate(LOG_COLUMNS):
                        val = hashes[name].get(col, "")
                        if idx == len(LOG_COLUMNS) - 1:
                            row_parts.append(val)
                        else:
                            row_parts.append(f"{val:<{widths[col]}}")
                    new_body += " ".join(row_parts) + "\n"
                new_body += "```"
            else:
                new_body += "| " + " | ".join(LOG_COLUMNS) + " |\n"
                new_body += "| " + " | ".join([":---"] * len(LOG_COLUMNS)) + " |\n"
                for name in REPOS.keys():
                    row_data = [hashes[name].get(col, "") for col in LOG_COLUMNS]
                    new_body += "| " + " | ".join(row_data) + " |\n"
            
            sections.append({
                "tag": tag_name,
                "date": date_str,
                "body": new_body.strip()
            })
            
            _atomic_write_text(log_path, _render_vertical_sync_history(sections), newline_char)
                    
        print(f"sync: Appended snapshot info [file={log_path.resolve()}]")
        return True
    except Exception as e:
        print(f"sync: Error - Failed to write sync log ({e})")
        return False

def _render_vertical_sync_history(sections):
    """Render the full vertical Markdown sync history with Table of Contents."""
    chunks = ["# Multi-Repo Sync History\n\n", "## Table of Contents\n"]
    for s in sections:
        heading_text = f"Release {s['tag']} ({s['date']})"
        anchor = re.sub(r"[^\w\s-]", "", heading_text.lower())
        anchor = re.sub(r"\s+", "-", anchor.strip())
        chunks.append(f"- [Release {s['tag']} ({s['date']})](#{anchor})\n")
    chunks.append("\n")
    for s in sections:
        chunks.append(f"## Release {s['tag']} ({s['date']})\n\n")
        chunks.append(s["body"] + "\n\n")
        chunks.append("[Return to Top](#table-of-contents)\n\n")
    return "".join(chunks)

def _atomic_write_text(target_path, text, newline_char):
    """Write text atomically to target_path via a same-directory temp file and os.replace."""
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline=newline_char,
            dir=target_path.parent,
            prefix=f".{target_path.name}.",
            suffix=".tmp",
            delete=False,
        ) as tmp_file:
            tmp_path = Path(tmp_file.name)
            tmp_file.write(text)
            tmp_file.flush()
            os.fsync(tmp_file.fileno())
        os.replace(tmp_path, target_path)
    except Exception:
        if tmp_path is not None:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass
        raise

def cmd_checkout(args):
    tag_name = args.name
    if not tag_name:
        print("sync: Error - You must specify a tag/branch name to checkout.")
        sys.exit(1)
    # 1. Pre-check dirty repos
    dirty_repos = []
    for name, path in REPOS.items():
        if os.path.exists(path):
            dirty, _ = run_git(path, ["status", "--porcelain"])
            if dirty:
                dirty_repos.append(name)
                
    if dirty_repos and not args.force:
        print(f"sync: Error - Cannot checkout because of uncommitted changes in: {', '.join(dirty_repos)}")
        print("sync: Use -f/--force to discard uncommitted changes or stash them first.")
        sys.exit(1)
        
    print(f"sync: Checking out [target={tag_name}]")
    for name, path in REPOS.items():
        if not os.path.exists(path):
            print(f"{name}: Skipped (path not found)")
            continue
            
        cmd = ["checkout", tag_name]
        if args.force:
            cmd.append("-f")
            
        out_checkout, err = run_git(path, cmd)
        if out_checkout is None:
            print(f"{name}: Error - Failed to checkout ({err})")
        else:
            print(f"{name}: Checkout complete")

def cmd_delete(args):
    tag_name = args.name
    if not tag_name:
        print("sync: Error - You must specify a tag name to delete.")
        sys.exit(1)
        
    print(f"sync: Deleting tag [target={tag_name}]")
    for name, path in REPOS.items():
        if not os.path.exists(path):
            continue
            
        out_delete, err = run_git(path, ["tag", "-d", tag_name])
        if out_delete is None:
            print(f"{name}: Error - Failed to delete tag ({err})")
        else:
            print(f"{name}: Delete complete")
            if args.push:
                print(f"{name}: Deleting remote tag [remote={GIT_REMOTE}]...")
                out_push, err_push = run_git(path, ["push", GIT_REMOTE, "--delete", tag_name])
                if out_push is None:
                    print(f"{name}: Error - Failed to delete remote tag ({err_push})")
                else:
                    print(f"{name}: Remote delete complete")

def _commit_single_repo(name, path, msg_template):
    """Stage and commit all changes in one repository; return (ok, zid)."""
    last_zid = get_zid()
    commit_msg = (msg_template or DEFAULT_COMMIT_MSG_TEMPLATE).format(zid=last_zid, tag_name=last_zid)
    print(f"\n{name}: Staging changes and committing...")

    out_add, err_add = run_git(path, ["add", "-A"])
    if out_add is None:
        print(f"{name}: Error - Failed to stage changes ({err_add})")
        return False, last_zid

    out_commit, err_commit = run_git(path, ["commit", "-m", commit_msg])
    if out_commit is None:
        print(f"{name}: Error - Failed to commit ({err_commit})")
        return False, last_zid

    print(f"{name}: Commit complete [msg={commit_msg}]")
    return True, last_zid

def _commit_dirty_repos(dirty_repos, msg_template, initial_ok):
    """Commit each dirty repository sequentially; return (all_ok, last_committed_zid)."""
    all_ok = initial_ok
    last_committed_zid = None
    for i, (name, path) in enumerate(dirty_repos):
        if i > 0:
            print("sync: Sleeping 1.1s for unique timestamp...")
            time.sleep(1.1)
        ok, zid = _commit_single_repo(name, path, msg_template)
        if ok:
            last_committed_zid = zid
        else:
            all_ok = False
    return all_ok, last_committed_zid

def cmd_commit(args):
    print("sync: Evaluating repositories for commit...")
    dirty_repos, had_status_error = _find_dirty_repos()
    if not dirty_repos:
        if not had_status_error:
            print("sync: No uncommitted changes found. Nothing to commit.")
        return not had_status_error

    print(f"sync: Uncommitted changes detected in: {', '.join(name for name, _ in dirty_repos)}")
    all_ok, last_zid = _commit_dirty_repos(dirty_repos, getattr(args, "message", None), not had_status_error)
    if all_ok and last_zid:
        all_ok = _log_to_files(last_zid, args)
    return all_ok

TEST_CMD_VALUE_OPTIONS = frozenset({
    "-k", "-m", "-o", "-c", "-p", "-n", "-W",
    "--rootdir", "--confcutdir", "--basetemp", "--junitxml", "--maxfail",
    "--ignore", "--ignore-glob", "--deselect", "--log-level", "--tb",
})

def _iter_positional_cmd_tokens(cmd_to_run):
    """Yield non-executable positional tokens from a shell command, skipping option values."""
    try:
        tokens = shlex.split(cmd_to_run, posix=False)
    except ValueError:
        return
    skip_next = False
    for tok in tokens[1:]:
        if skip_next:
            skip_next = False
            continue
        if tok.startswith("-"):
            skip_next = tok in TEST_CMD_VALUE_OPTIONS
            continue
        yield tok

def _is_dir_target_token(unquoted, clean_tok):
    """Return True when a positional token explicitly targets a test directory."""
    if not clean_tok or clean_tok.lower().endswith((".exe", ".py")):
        return False
    return unquoted.endswith(("\\", "/")) or clean_tok.lower() in ("tests", "test")

def _is_missing_test_dir(cmd_to_run, repo_path):
    """Return True if cmd_to_run targets an explicit test directory absent in repo_path."""
    for tok in _iter_positional_cmd_tokens(cmd_to_run):
        unquoted = tok.strip("\"'")
        clean_tok = unquoted.rstrip("\\/")
        if _is_dir_target_token(unquoted, clean_tok) and not os.path.exists(os.path.join(repo_path, clean_tok)):
            return True
    return False

def _resolve_repo_test_command(repo_name, repo_path, command_override):
    """Return (cmd_to_run, skip_reason) for a repository."""
    if not os.path.exists(repo_path):
        return None, "path not found"
    if command_override:
        return command_override, None
    if repo_name in REPO_TEST_COMMANDS:
        cmd = REPO_TEST_COMMANDS[repo_name]
        return (None, "disabled in config") if cmd is None else (cmd, None)
    local_pytest = os.path.join(repo_path, "venv", "Scripts", "pytest.exe")
    return (DEFAULT_TEST_COMMAND if os.path.exists(local_pytest) else FALLBACK_TEST_COMMAND), None

def _execute_test_command(repo_name, repo_path, cmd_to_run):
    """Run cmd_to_run inside repo_path and return (status, detail)."""
    print(f"\n{'=' * 60}")
    print(f"[{repo_name}] {cmd_to_run}")
    print(f"{'=' * 60}")
    sys.stdout.flush()
    try:
        res = subprocess.run(cmd_to_run, cwd=repo_path, shell=True)
        return ("PASSED", None) if res.returncode == 0 else ("FAILED", f"exit code {res.returncode}")
    except KeyboardInterrupt:
        print(f"\n{repo_name}: Test execution interrupted by user.")
        raise
    except Exception as e:
        return "FAILED", str(e)

def run_repo_tests(repo_name, repo_path, command_override=None):
    cmd_to_run, skip_reason = _resolve_repo_test_command(repo_name, repo_path, command_override)
    if skip_reason:
        return "SKIPPED", skip_reason
    if not cmd_to_run:
        return "SKIPPED", "no command specified"
    if AUTO_SKIP_TESTS_IF_NO_DIR and _is_missing_test_dir(cmd_to_run, repo_path):
        return "SKIPPED", "no tests dir"
    return _execute_test_command(repo_name, repo_path, cmd_to_run)

def print_test_summary(results):
    print("\n" + "=" * 60)
    print("TEST SUMMARY")
    print("=" * 60)
    
    max_repo_len = max([len(r["repo"]) for r in results] + [10])
    print(f"{'REPOSITORY':<{max_repo_len}}  STATUS")
    print(f"{'-' * max_repo_len}  {'-' * 30}")
    
    passed_count = 0
    failed_count = 0
    skipped_count = 0
    
    for r in results:
        repo = r["repo"]
        status = r["status"]
        detail = r.get("detail")
        
        status_str = status
        if detail:
            status_str += f" ({detail})"
            
        if status == "PASSED":
            passed_count += 1
        elif status == "FAILED":
            failed_count += 1
        elif status == "SKIPPED":
            skipped_count += 1
            
        print(f"{repo:<{max_repo_len}}  {status_str}")
        
    print("=" * 60)
    print(f"Total: {len(results)}, Passed: {passed_count}, Failed: {failed_count}, Skipped: {skipped_count}")
    print("=" * 60)

ZID_PREFIX_RE = re.compile(r"^(\d{14})(?:[-_]|$)")

def extract_repo_zid(repo_path):
    """Extract the leading 14-digit ZID from a repository path's folder name, or None."""
    match = ZID_PREFIX_RE.match(Path(repo_path).name)
    return match.group(1) if match else None

def _match_repo_by_path(token, known_repos):
    """Return all REPOS keys whose folder basename or leading 14-digit ZID matches token."""
    matches = []
    for name, path in known_repos.items():
        if Path(path).name == token or extract_repo_zid(path) == token:
            matches.append(name)
    return matches

def resolve_repo_identifier(identifier, known_repos):
    """Resolve a repo key, folder basename, or 14-digit ZID to its canonical REPOS key."""
    if identifier is None or not str(identifier).strip():
        raise ValueError("Empty repository identifier.")

    token = str(identifier).strip()
    if token in known_repos:
        return token

    matches = _match_repo_by_path(token, known_repos)
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        raise ValueError(f"Ambiguous repository identifier '{token}': matches {', '.join(matches)}")
    raise ValueError(f"Repository '{token}' not found in configuration.")

def _parse_repo_tokens(raw_items):
    """Split raw space/comma-separated repository tokens into stripped non-empty names."""
    if not raw_items:
        return []
    parts = []
    for item in raw_items:
        if item is None:
            continue
        parts.extend(part.strip() for part in str(item).split(","))
    return [part for part in parts if part]

def _resolve_skip_tokens(tokens, known_repos):
    """Resolve each skip token to a canonical REPOS key; fail fast on unknown or ambiguous entries."""
    resolved = []
    unknown = []
    for token in tokens:
        if token in known_repos:
            resolved.append(token)
            continue
        matches = _match_repo_by_path(token, known_repos)
        if len(matches) == 1:
            resolved.append(matches[0])
        elif len(matches) > 1:
            raise ValueError(f"Ambiguous repository in --skip-test '{token}': matches {', '.join(matches)}")
        else:
            unknown.append(token)

    if unknown:
        unique_unknown = list(dict.fromkeys(unknown))
        raise ValueError(f"Unknown repository in --skip-test: {', '.join(unique_unknown)}")

    return frozenset(resolved)

class _SkipTestAction(argparse.Action):
    """Collect -s/--skip-test tokens while recording whether a bare flag was also passed."""

    def __call__(self, parser, namespace, values, option_string=None):
        current = getattr(namespace, self.dest, None)
        if current is None:
            current = []
        if values:
            current.extend(values)
        else:
            setattr(namespace, "skip_test_use_defaults", True)
        setattr(namespace, self.dest, current)

def _require_tokens(raw_items, empty_msg):
    """Parse repository tokens and raise ValueError when none are present."""
    tokens = _parse_repo_tokens(raw_items)
    if not tokens:
        raise ValueError(empty_msg)
    return tokens

def resolve_skip_test_repos(raw_skip_args, default_skip_repos, known_repos, include_defaults=False):
    """Resolve and validate the set of repository names whose tests should be skipped."""
    if raw_skip_args is None and not include_defaults:
        return frozenset(), None

    explicit_empty = "Empty repository name provided to --skip-test."
    default_empty = "No repositories specified for --skip-test and SYNC_SKIP_TEST_REPOS is empty."

    if raw_skip_args and include_defaults:
        tokens = _require_tokens(raw_skip_args, explicit_empty) + _require_tokens(default_skip_repos, default_empty)
        return _resolve_skip_tokens(tokens, known_repos), "via --skip-test + SYNC_SKIP_TEST_REPOS"
    if raw_skip_args:
        tokens = _require_tokens(raw_skip_args, explicit_empty)
        return _resolve_skip_tokens(tokens, known_repos), "via --skip-test"
    tokens = _require_tokens(default_skip_repos, default_empty)
    return _resolve_skip_tokens(tokens, known_repos), "via SYNC_SKIP_TEST_REPOS"

def _resolve_cli_skip_test_repos(args):
    """Resolve skip-test repositories from CLI args and fail fast on invalid input."""
    try:
        return resolve_skip_test_repos(
            getattr(args, "skip_test", None),
            SYNC_SKIP_TEST_REPOS,
            REPOS,
            include_defaults=getattr(args, "skip_test_use_defaults", False),
        )
    except ValueError as e:
        print(f"sync: Error - {e}")
        sys.exit(1)

def _print_skipped_repos_notice(target_repos, skip_repos, skip_reason, label="tests"):
    """Print which target repositories will be skipped during test execution."""
    if not skip_repos:
        return
    ordered_skipped = [name for name in target_repos if name in skip_repos]
    if ordered_skipped:
        print(f"sync: Skipping {label} for: {', '.join(ordered_skipped)} ({skip_reason})")

def execute_test_suite(
    target_repos,
    stop_on_failure=False,
    command_override=None,
    skip_repos=None,
    skip_reason="via --skip-test",
):
    results = []
    has_failure = False
    skipped_set = frozenset(skip_repos) if skip_repos else frozenset()
    
    for name, path in target_repos.items():
        if name in skipped_set:
            results.append({"repo": name, "status": "SKIPPED", "detail": skip_reason})
            continue

        status, detail = run_repo_tests(name, path, command_override=command_override)
        results.append({"repo": name, "status": status, "detail": detail})
        if status != "FAILED":
            continue
        has_failure = True
        if stop_on_failure:
            print("\nsync: Stop-on-failure requested. Halting further test execution.")
            break
                
    print_test_summary(results)
    return not has_failure

def cmd_test(args):
    skip_repos, skip_reason = _resolve_cli_skip_test_repos(args)

    if args.repo:
        try:
            resolved_repo = resolve_repo_identifier(args.repo, REPOS)
        except ValueError as e:
            print(f"sync: Error - {e}")
            sys.exit(1)
        target_repos = {resolved_repo: REPOS[resolved_repo]}
    else:
        target_repos = REPOS

    _print_skipped_repos_notice(target_repos, skip_repos, skip_reason, label="tests")
    success = execute_test_suite(
        target_repos=target_repos,
        stop_on_failure=args.stop_on_failure,
        command_override=args.cmd,
        skip_repos=skip_repos,
        skip_reason=skip_reason,
    )
    if not success:
        sys.exit(1)

def _run_pre_sync_tests(skip_repos, skip_reason):
    """Execute pre-sync test verification and exit non-zero on failure."""
    print("sync: Running pre-sync test suite verification...")
    _print_skipped_repos_notice(REPOS, skip_repos, skip_reason, label="pre-sync tests")
    success = execute_test_suite(
        target_repos=REPOS,
        stop_on_failure=True,
        command_override=None,
        skip_repos=skip_repos,
        skip_reason=skip_reason,
    )
    if not success:
        print("\nsync: Error - Pre-sync test verification failed. Aborting sync.")
        sys.exit(1)
    print("\nsync: Pre-sync test verification passed. Proceeding with sync.\n")

def cmd_sync(args):
    skip_repos, skip_reason = _resolve_cli_skip_test_repos(args)
    if getattr(args, "test", False):
        _run_pre_sync_tests(skip_repos, skip_reason)

    print("sync: Starting commit phase...")
    original_log_file = getattr(args, "log_file", None)
    args.log_file = None
    commit_ok = cmd_commit(args)
    args.log_file = original_log_file
    if not commit_ok:
        print("sync: Error - Commit phase failed. Aborting tag phase.")
        sys.exit(1)

    print("\nsync: Sleeping 1.1s for unique tag timestamp...")
    time.sleep(1.1)

    print("\nsync: Starting tag phase...")
    cmd_tag(args)

def build_parser():
    """Build and return the top-level CLI argument parser."""
    parser = argparse.ArgumentParser(
        description="Coordinated repository sync, tag, and checkout manager.",
        epilog="""
subcommand options:
  global
    -C, --cwd PATH            Change the working directory before running the utility. Overrides DEFAULT_CWD.
  test
    -r, --repo REPO           Run tests for a single specified repository (name, folder, or ZID).
    -x, --stop-on-failure     Stop execution immediately on first test failure.
    --cmd CMD                 Override the test command string to execute.
  test / sync
    -s, --skip-test [REPOS]   Skip tests for listed repositories (name, folder, or ZID; bare flag uses SYNC_SKIP_TEST_REPOS; for sync <name>, place <name> before -s or separate with --).
  tag / commit / sync
    -m, --message MSG         Template for tag/commit message. Use {zid} to dynamically inject the generated ZID.
    -l, --log-file PATHS...   One or more paths to history log files to record sync snapshots (defaults to DEFAULT_LOG_PATHS).
    --log-format FORMAT       Logging format (choices: table, code, log). Overrides LOG_FORMAT.
  tag / sync
    -f, --force               Force tag creation without confirmation on dirty worktrees.
    -p, --push                Push tags to remote origin repository (default: PUSH_TAGS).
    --no-push                 Do not push tags to remote origin repository.
  sync
    --test                    Run test suite verification before sync (default: SYNC_REQUIRE_TESTS).
    --no-test                 Skip test suite verification before sync.
  delete
    -p, --push                Delete tags from remote origin repository (default: DELETE_REMOTE_TAGS).
    --no-push                 Do not delete tags from remote origin repository.
  checkout
    -f, --force               Force checkout (discarding local changes).
        """,
        formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("-C", "--cwd", default=DEFAULT_CWD, metavar="<path>", help="Change the working directory before running the utility (default: DEFAULT_CWD or shell's current directory).")
    subparsers = parser.add_subparsers(dest="command", required=True, title="commands", metavar="<command>")
    
    # status subcommand
    subparsers.add_parser("status", help="Show current branch, status, and tags across repositories.")
    
    # test subcommand
    parser_test = subparsers.add_parser("test", help="Run test suite across repositories.")
    parser_test.add_argument("-r", "--repo", help="Run tests for a single specified repository (name, folder, or ZID).")
    parser_test.add_argument("-x", "--stop-on-failure", action="store_true", help="Stop execution immediately on first test failure.")
    parser_test.add_argument("--cmd", help="Override test command string to execute.")
    parser_test.add_argument(
        "-s",
        "--skip-test",
        nargs="*",
        action=_SkipTestAction,
        default=None,
        metavar="REPO",
        help="Skip tests for listed repositories by name, folder, or ZID (space/comma-separated; bare flag uses SYNC_SKIP_TEST_REPOS).",
    )

    # tag subcommand
    parser_tag = subparsers.add_parser("tag", help="Create a coordinated tag across all repositories.")
    parser_tag.add_argument("name", nargs="?", help="Tag name. Defaults to current ZID if omitted.")
    parser_tag.add_argument("-f", "--force", action="store_true", help="Force tag creation without confirmation on dirty worktrees.")
    parser_tag.add_argument("-m", "--message", help="Tag message template. Use {zid} to insert ZID.")
    parser_tag.add_argument("-l", "--log-file", nargs="+", help="One or more paths to history log files to record sync snapshots (defaults to DEFAULT_LOG_PATHS).")
    parser_tag.add_argument("-p", "--push", action="store_true", default=None, help="Push tags to remote origin repository (default: PUSH_TAGS).")
    parser_tag.add_argument("--no-push", action="store_false", dest="push", help="Do not push tags to remote origin repository.")
    parser_tag.add_argument("--log-format", choices=["table", "code", "log"], default=None, help="Logging format. Overrides LOG_FORMAT.")
    
    # commit subcommand
    parser_commit = subparsers.add_parser("commit", help="Commit dirty repositories sequentially with unique ZIDs.")
    parser_commit.add_argument("-m", "--message", help="Commit message template. Use {zid} to insert ZID.")
    parser_commit.add_argument("-l", "--log-file", nargs="+", help="One or more paths to history log files to record post-commit hashes (defaults to DEFAULT_LOG_PATHS).")
    parser_commit.add_argument("--log-format", choices=["table", "code", "log"], default=None, help="Logging format. Overrides LOG_FORMAT.")
    
    # checkout subcommand
    parser_checkout = subparsers.add_parser("checkout", help="Checkout a specific tag/branch across all repositories.")
    parser_checkout.add_argument("name", help="Tag or branch name to checkout.")
    parser_checkout.add_argument("-f", "--force", action="store_true", help="Force checkout (discarding local changes).")
    
    # sync subcommand
    parser_sync = subparsers.add_parser("sync", help="Commit dirty repositories and immediately tag them.")
    parser_sync.add_argument("name", nargs="?", help="Tag name. Defaults to current ZID if omitted.")
    parser_sync.add_argument("-f", "--force", action="store_true", help="Force tag creation without confirmation on dirty worktrees.")
    parser_sync.add_argument("-m", "--message", help="Tag/commit message template. Use {zid} to insert ZID.")
    parser_sync.add_argument("-l", "--log-file", nargs="+", help="One or more paths to history log files to record sync snapshots (defaults to DEFAULT_LOG_PATHS).")
    parser_sync.add_argument("-p", "--push", action="store_true", default=None, help="Push tags to remote origin repository (default: PUSH_TAGS).")
    parser_sync.add_argument("--no-push", action="store_false", dest="push", help="Do not push tags to remote origin repository.")
    parser_sync.add_argument("--test", action="store_true", default=None, help="Run test suite verification before sync (default: SYNC_REQUIRE_TESTS).")
    parser_sync.add_argument("--no-test", action="store_false", dest="test", help="Skip test suite verification before sync.")
    parser_sync.add_argument(
        "-s",
        "--skip-test",
        nargs="*",
        action=_SkipTestAction,
        default=None,
        metavar="REPO",
        help="Skip pre-sync tests for listed repositories by name, folder, or ZID while still committing and tagging them (space/comma-separated; bare flag uses SYNC_SKIP_TEST_REPOS; when supplying positional <name>, place <name> before -s or separate with --).",
    )
    parser_sync.add_argument("--log-format", choices=["table", "code", "log"], default=None, help="Logging format. Overrides LOG_FORMAT.")
    
    # delete subcommand
    parser_delete = subparsers.add_parser("delete", help="Delete a specific tag across all repositories.")
    parser_delete.add_argument("name", help="Tag name to delete.")
    parser_delete.add_argument("-p", "--push", action="store_true", default=None, help="Delete tags from remote origin repository (default: DELETE_REMOTE_TAGS).")
    parser_delete.add_argument("--no-push", action="store_false", dest="push", help="Do not delete tags from remote origin repository.")
    return parser

def _resolve_log_file_paths(log_files, base_cwd):
    """Resolve relative log file paths against base_cwd while preserving trailing directory slashes."""
    resolved = []
    for path_str in log_files:
        if not path_str or os.path.isabs(path_str):
            resolved.append(path_str)
            continue
        abs_path = os.path.abspath(os.path.join(base_cwd, path_str))
        if path_str.endswith(("/", "\\")) and not abs_path.endswith(("/", "\\")):
            abs_path += os.sep
        resolved.append(abs_path)
    return resolved

def _apply_cli_defaults(args, orig_cwd):
    """Apply header defaults and resolve relative log paths against orig_cwd."""
    if getattr(args, "push", "MISSING") is None:
        args.push = DELETE_REMOTE_TAGS if args.command == "delete" else PUSH_TAGS
    if getattr(args, "test", "MISSING") is None:
        args.test = SYNC_REQUIRE_TESTS
    if hasattr(args, "log_file") and not args.log_file:
        args.log_file = list(DEFAULT_LOG_PATHS)
    if getattr(args, "log_file", None):
        args.log_file = _resolve_log_file_paths(args.log_file, orig_cwd)

def _dispatch_command(args):
    """Dispatch a parsed CLI command to its handler."""
    if args.command == "commit":
        if not cmd_commit(args):
            sys.exit(1)
        return
    handlers = {
        "status": cmd_status,
        "test": cmd_test,
        "tag": cmd_tag,
        "checkout": cmd_checkout,
        "sync": cmd_sync,
        "delete": cmd_delete,
    }
    handler = handlers.get(args.command)
    if handler is not None:
        handler(args)

def main(argv=None):
    orig_cwd = os.getcwd()
    parser = build_parser()
    args = parser.parse_args(argv)
    _apply_cli_defaults(args, orig_cwd)

    changed_cwd = False
    if args.cwd:
        try:
            os.chdir(args.cwd)
            changed_cwd = True
        except Exception as e:
            print(f"sync: Error - Could not change working directory to '{args.cwd}' ({e})")
            sys.exit(1)

    try:
        _dispatch_command(args)
    finally:
        if changed_cwd:
            os.chdir(orig_cwd)


if __name__ == "__main__":
    main()
