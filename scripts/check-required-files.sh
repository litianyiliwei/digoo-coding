#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
STRICT=0
if [[ "${1:-}" == "--strict" ]]; then STRICT=1; shift; fi
if [[ $# -gt 0 ]]; then echo "Usage: $0 [--strict]" >&2; exit 2; fi
cd "$ROOT"

required=(
  "docs/product/requirements-analysis.md"
  "docs/product/glossary.md"
  "docs/product/workflows.md"
  "docs/product/data-objects.csv"
  "docs/product/rd-matrix.csv"
  "docs/product/business-rules.md"
  "docs/product/acceptance-policy.md"
  "docs/product/open-questions.md"
  "docs/product/BASELINE-BRIEF.md"
  "docs/product/BASELINE-INDEX.md"
  "docs/product/reference-research.md"
  "docs/product/role-permission-matrix.csv"
  "docs/product/change-sizing.md"
  "docs/product/decisions.md"
  "docs/product/assumptions.md"
  "docs/product/lessons.md"
  "docs/product/id-conventions.md"
  "docs/architecture/system-context.md"
  "docs/architecture/technology-decisions.md"
  "docs/architecture/containers-and-deployment.md"
  "docs/architecture/data-flows.md"
  "docs/architecture/logical-erd.md"
  "docs/architecture/domain-boundaries.md"
  "docs/architecture/api-conventions.md"
  "docs/architecture/frontend-conventions.md"
  "docs/architecture/test-strategy.md"
  "docs/architecture/baseline-status.md"
  "docs/architecture/baseline-manifest.json"
  "docs/architecture/constraint-registry.json"
  "docs/project/baseline-audit-report.md"
  "process/TEMPLATE-POLICY.md"
  "process/OUTPUT-TEMPLATE-MATRIX.csv"
)
missing=0
placeholders=0
for f in "${required[@]}"; do
  if [[ ! -s "$f" ]]; then echo "ERROR MISSING: $f"; missing=1; continue; fi
  # process/ documents are policies/registries that name template markers as
  # vocabulary (e.g. TODO/TBD in TEMPLATE-POLICY.md); they are never filled
  # artifacts, so they are presence-checked but never placeholder-scanned.
  case "$f" in process/*) continue ;; esac
  # "待确认" is valid business language for an open question or a field
  # category, not necessarily an unfilled template. Detect explicit template
  # markers; PENDING remains visible in non-strict mode and is handled by the
  # artifact-specific gates that know whether unresolved items are allowed.
  # Inline code spans quote marker words as vocabulary rather than mark an
  # unfilled slot, so strip them before scanning.
  if sed -E 's/`[^`]*`//g' "$f" | grep -E 'TODO(:|\b)|TBD|\[填充\]|^[[:space:]]*(待补充|待填写)([[:space:]（(：:]|$)' >/dev/null; then
    echo "WARN PLACEHOLDER: $f"
    placeholders=1
  fi
done
if (( missing )); then echo "Required baseline files missing/empty." >&2; exit 1; fi
if (( STRICT && placeholders )); then echo "Strict mode failed: baseline templates still contain placeholders." >&2; exit 1; fi
echo "Required baseline file presence check passed."
if (( placeholders )); then echo "Warning: placeholders remain. Use --strict to enforce a fully populated baseline."; fi
