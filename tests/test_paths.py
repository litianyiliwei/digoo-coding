from __future__ import annotations

from pathlib import Path
import glob
import tomllib
import pytest

from digoo_workflow import DEFAULT_INSTALL_SOURCE, __version__, paths


def test_project_root_walks_up_from_nested_subdir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DIGOO_PROJECT_ROOT", raising=False)
    ws_repo = tmp_path / "ws-repo"
    ws_repo.mkdir()
    (ws_repo / "workflow-state.json").write_text('{"schema_version":"2.0"}', encoding="utf-8")
    nested = ws_repo / "backend" / "src" / "app"
    nested.mkdir(parents=True)
    assert paths.project_root(cwd=nested) == ws_repo.resolve()

    # .git fallback when no workflow-state.json exists
    git_repo = tmp_path / "other-repo"
    (git_repo / ".git").mkdir(parents=True)
    git_nested = git_repo / "pkg" / "sub"
    git_nested.mkdir(parents=True)
    assert paths.project_root(cwd=git_nested) == git_repo.resolve()

    # Fallback to cwd when neither workflow-state.json nor .git exists above it
    plain = tmp_path / "plain"
    plain.mkdir()
    assert paths.project_root(cwd=plain) == plain.resolve()


def test_project_root_respects_env_var(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DIGOO_PROJECT_ROOT", str(tmp_path))
    assert paths.project_root() == tmp_path.resolve()

    explicit_dir = tmp_path / "explicit"
    explicit_dir.mkdir()
    assert paths.project_root(explicit=explicit_dir) == explicit_dir.resolve()


def test_toolkit_asset_resolves_contract_and_blocks_traversal() -> None:
    stages = paths.toolkit_asset("process/WORKFLOW-STAGES.json")
    assert stages.is_file()
    tmpl = paths.toolkit_asset("templates/workflow/workflow-state.default.json")
    assert tmpl.is_file()
    logo = paths.toolkit_asset("logo.svg")
    assert logo.is_file()
    assert paths.toolkit_root().is_dir()

    with pytest.raises(ValueError):
        paths.toolkit_asset("../../pyproject.toml")
    with pytest.raises(ValueError):
        paths.toolkit_asset("/etc/passwd")
    with pytest.raises(ValueError):
        paths.toolkit_asset("C:\\Windows\\System32\\drivers\\etc\\hosts")
    with pytest.raises(ValueError):
        paths.toolkit_asset("process/../process/WORKFLOW-STAGES.json")
    with pytest.raises(FileNotFoundError):
        paths.toolkit_asset("process/DOES-NOT-EXIST.json")


def test_satisfies_spec_and_version_mismatch_fails_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert paths.parse_version("3.0.0") == (3, 0, 0)
    assert paths.satisfies_spec("3.0.0", ">=3.0.0,<4.0.0")
    assert not paths.satisfies_spec("2.13.0", ">=3.0.0,<4.0.0")
    assert paths.satisfies_spec("3.2.1", "==3.2.1")
    assert paths.satisfies_spec("3.2.1", "!=3.2.0,>3.0.0,<=3.2.1")
    assert paths.default_version_spec("3.2.1") == ">=3.0.0,<4.0.0"
    assert DEFAULT_INSTALL_SOURCE == "git+https://github.com/litianyiliwei/digoo-coding.git"
    assert isinstance(__version__, str) and len(__version__) > 0

    # Absent workflow-state.json or absent toolkit_version returns None
    paths.check_toolkit_version(tmp_path, current_version="3.0.0")
    (tmp_path / "workflow-state.json").write_text('{"schema_version":"2.0"}', encoding="utf-8")
    paths.check_toolkit_version(tmp_path, current_version="3.0.0")

    (tmp_path / "workflow-state.json").write_text(
        '{"schema_version":"2.0","toolkit_version":">=3.99.0,<4.0.0"}',
        encoding="utf-8",
    )
    monkeypatch.delenv("DIGOO_SKIP_VERSION_CHECK", raising=False)
    monkeypatch.delenv("DIGOO_INSTALL_SOURCE", raising=False)
    monkeypatch.delenv("CI", raising=False)
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)

    with pytest.raises(paths.VersionMismatchError) as exc:
        paths.check_toolkit_version(tmp_path, current_version="3.0.0")
    assert "digoo-coding.git" in str(exc.value)
    assert "digoo plugin install --all" in str(exc.value)

    monkeypatch.setenv("DIGOO_INSTALL_SOURCE", "https://example.invalid/custom.git")
    assert paths.install_source() == "https://example.invalid/custom.git"
    with pytest.raises(paths.VersionMismatchError) as custom_exc:
        paths.check_toolkit_version(tmp_path, current_version="3.0.0")
    assert "https://example.invalid/custom.git" in str(custom_exc.value)


def test_skip_version_check_blocked_in_ci(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "workflow-state.json").write_text(
        '{"schema_version":"2.0","toolkit_version":">=3.99.0,<4.0.0"}',
        encoding="utf-8",
    )
    monkeypatch.setenv("DIGOO_SKIP_VERSION_CHECK", "1")
    monkeypatch.setenv("CI", "true")
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    with pytest.raises(paths.VersionMismatchError):
        paths.check_toolkit_version(tmp_path, current_version="3.0.0")

    monkeypatch.delenv("CI", raising=False)
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    with pytest.raises(paths.VersionMismatchError):
        paths.check_toolkit_version(tmp_path, current_version="3.0.0")

    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    # Outside CI, DIGOO_SKIP_VERSION_CHECK=1 allows bypass
    paths.check_toolkit_version(tmp_path, current_version="3.0.0")


def test_pyproject_package_data_covers_all_assets() -> None:
    repo_root = Path(__file__).resolve().parents[1]
    pyproject = tomllib.loads((repo_root / "pyproject.toml").read_text(encoding="utf-8"))
    patterns = pyproject["tool"]["setuptools"]["package-data"]["digoo_workflow.assets"]
    assert isinstance(patterns, list) and len(patterns) > 0

    assets_root = repo_root / "src" / "digoo_workflow" / "assets"
    all_assets = {
        p.relative_to(assets_root).as_posix()
        for p in assets_root.rglob("*")
        if p.is_file() and p.name != "__init__.py" and "__pycache__" not in p.parts
    }
    assert len(all_assets) > 0

    matched: set[str] = set()
    for pattern in patterns:
        for rel in glob.glob(pattern, root_dir=assets_root, recursive=True):
            candidate = assets_root / rel
            if candidate.is_file() and candidate.name != "__init__.py" and "__pycache__" not in candidate.parts:
                matched.add(candidate.relative_to(assets_root).as_posix())

    uncovered = sorted(all_assets - matched)
    assert uncovered == [], f"Assets missing from pyproject.toml package-data: {uncovered}"
