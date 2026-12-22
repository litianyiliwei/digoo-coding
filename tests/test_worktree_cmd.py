from __future__ import annotations

import json
import subprocess
from pathlib import Path

from digoo_workflow import cli, state_store


def _git(cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )


def _make_repo(path: Path, *, split: bool = True) -> Path:
    repo = path / "demo-repo"
    repo.mkdir()
    _git(repo, "init", "-b", "main")
    _git(repo, "config", "user.email", "dev@example.invalid")
    _git(repo, "config", "user.name", "Test Dev")
    layout = "split" if split else "legacy"
    assert cli.main(["init", "--project", str(repo), "--state-layout", layout, "--lang", "en"]) == 0
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", "init repo")
    return repo


def test_worktree_add_list_remove_cycle(tmp_path: Path, capsys) -> None:
    repo = _make_repo(tmp_path, split=True)
    wt_dir = tmp_path / "demo-repo-wt-chg-a"
    capsys.readouterr()

    rc_add = cli.main(["worktree", "add", "chg-a", "--root", str(repo)])
    assert rc_add == 0
    out_add = capsys.readouterr().out
    assert f"WORKTREE_ADDED={wt_dir.resolve()}" in out_add
    assert "BRANCH=change/chg-a" in out_add
    assert "NOTE=Project uses single-file" not in out_add
    assert (wt_dir / "workflow" / "state" / "project.json").is_file()
    assert state_store.detect_layout(wt_dir) == "split"

    rc_list = cli.main(["worktree", "list", "--json", "--root", str(repo)])
    assert rc_list == 0
    items = json.loads(capsys.readouterr().out)
    assert len(items) == 2
    assert any(Path(item["worktree"]).resolve() == wt_dir.resolve() for item in items)

    # Dirty worktree refuses removal without --force
    (wt_dir / "dirty.txt").write_text("wip", encoding="utf-8")
    rc_rm_fail = cli.main(["worktree", "remove", "chg-a", "--root", str(repo)])
    assert rc_rm_fail == 1
    capsys.readouterr()

    rc_rm_force = cli.main(["worktree", "remove", "chg-a", "--force", "--root", str(repo)])
    assert rc_rm_force == 0
    assert "WORKTREE_REMOVED=" in capsys.readouterr().out
    assert not wt_dir.exists()


def test_worktree_legacy_note_and_invalid_change_id(tmp_path: Path, capsys) -> None:
    repo = _make_repo(tmp_path, split=False)
    capsys.readouterr()

    rc_bad = cli.main(["worktree", "add", "../escape", "--root", str(repo)])
    assert rc_bad == 1
    capsys.readouterr()

    custom_path = tmp_path / "custom-wt"
    rc_add = cli.main(["worktree", "add", "chg-legacy", "--path", str(custom_path), "--root", str(repo)])
    assert rc_add == 0
    out = capsys.readouterr().out
    assert "split-state" in out
    assert cli.main(["worktree", "remove", "chg-legacy", "--path", str(custom_path), "--root", str(repo)]) == 0
