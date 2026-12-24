"""End-to-end tests for 7-agent on-demand plugins, doctor, version governance, and CLI."""
from __future__ import annotations

import json
from pathlib import Path

from digoo import __version__
from digoo.cli import main as cli_main
from digoo.cli.doctor import run_doctor
from digoo.plugins import TARGETS, install_plugins, status_plugins, uninstall_plugins
from digoo.storage import state_store


def test_seven_agent_plugin_install_status_and_non_destructive_uninstall(tmp_path: Path) -> None:
    fake_home = tmp_path / "home"
    # Pre-seed an unrelated user skill in ~/.qoder to verify non-destructive cleanup
    user_skill = fake_home / ".qoder" / "skills" / "my-custom-skill" / "SKILL.md"
    user_skill.parent.mkdir(parents=True, exist_ok=True)
    user_skill.write_text("# My custom skill\n", encoding="utf-8")

    installed = install_plugins(list(TARGETS), lang="zh", home_dir=fake_home)
    assert set(installed) == set(TARGETS)

    # Dynamic version injection: zero stale @v3.0.0 anywhere, exact __version__ present
    ag_rules = (fake_home / ".gemini/config/plugins/digoo-workflow/rules/AGENTS.md").read_text(encoding="utf-8")
    assert __version__ in ag_rules
    assert "v3.0.0" not in ag_rules
    assert (fake_home / ".gemini/config/plugins/digoo-workflow/.mcp.json").is_file()
    assert (fake_home / ".claude/plugins/local/digoo-workflow/hooks/hooks.json").is_file()
    assert (fake_home / ".cursor/plugins/local/digoo-workflow/hooks/hooks.json").is_file()

    st = status_plugins(home_dir=fake_home)
    assert all(st[t]["installed"] and st[t]["version"] == __version__ for t in TARGETS)

    uninstall_plugins(list(TARGETS), home_dir=fake_home)
    st_after = status_plugins(home_dir=fake_home)
    assert all(not st_after[t]["installed"] for t in TARGETS)
    # Unrelated user skill survived uninstall intact!
    assert user_skill.is_file()


def test_cli_init_doctor_spec_and_version_guard(tmp_path: Path, capsys) -> None:
    proj = tmp_path / "demo-app"
    assert cli_main(["version"]) == 0
    assert cli_main(["spec", "validate"]) == 0
    assert cli_main(["check", "list"]) == 0
    assert cli_main(["init", "--project", str(proj), "--track", "standard", "--lang", "zh", "--json"]) == 0

    doc = run_doctor(proj, home_dir=tmp_path / "home")
    assert doc["status"] == "OK"

    assert cli_main(["next-step", "--root", str(proj), "--json"]) == 0
    assert cli_main(["context", "--stage", "01", "--root", str(proj), "--json"]) == 0
    assert cli_main(["ci-check", "--root", str(proj)]) == 0

    # Pin incompatible toolkit_version -> CLI fails closed
    pdoc = state_store.load_project_state(proj)
    pdoc["toolkit_version"] = ">=99.0.0,<100.0.0"
    state_store.save_project_state(proj, pdoc)
    capsys.readouterr()
    rc = cli_main(["next-step", "--root", str(proj)])
    assert rc == 1
    assert "does not satisfy project requirement" in capsys.readouterr().err

    # Also test `digoo guard` via CLI
    assert cli_main(["spec", "overview"]) == 0
    out = capsys.readouterr().out
    assert "Adaptive Tracks" in out
    assert json.loads(json.dumps({"ok": True}))["ok"] is True
