# AGENTS.md — Digoo v4 Toolkit Conventions

- Pure Python 3.10+ stdlib core (`pyproject.toml` has zero required runtime dependencies; optional `[ast]` extra for `tree-sitter`).
- `src/digoo/spec/data/workflow.spec.json` is the Single Source of Truth for tracks, stages, typed artifacts, and declarative gates.
- Never add module-level mutable `ROOT` globals, `runpy.run_path`, `sys.path.insert`, or business-repo `scripts/` execution fallbacks.
- Never commit generated 7-agent plugin copies into Git; synthesize them on demand via `digoo plugin build|install`.
- Run verification before any review:
  - `PYTHONPATH=src python -m pytest -q`
  - `PYTHONPATH=src python -m digoo spec validate`
