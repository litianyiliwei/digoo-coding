#!/usr/bin/env bash
set -euo pipefail
if [[ $# -lt 1 || $# -gt 3 ]]; then echo "Usage: $0 <change-id> [--ui-mode <design-first|requirements-direct|mixed|no-ui>]" >&2; exit 2; fi
CHANGE_ID="$1"; shift
UI_MODE=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --ui-mode)
      [[ $# -ge 2 ]] || { echo "--ui-mode requires a value" >&2; exit 2; }
      UI_MODE="$2"; shift 2 ;;
    *) echo "Unknown argument: $1" >&2; exit 2 ;;
  esac
done
[[ "$CHANGE_ID" =~ ^[a-z0-9]+(-[a-z0-9]+)*$ ]] || { echo "Invalid change-id: use lowercase kebab-case." >&2; exit 2; }
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PYTHON="$(command -v python3 || command -v python)" || { echo "python3/python not found in PATH" >&2; exit 2; }
CHANGE_DIR="$ROOT/openspec/changes/$CHANGE_ID"
TEMPLATE_DIR="$ROOT/templates/change-assets"
[[ -d "$CHANGE_DIR" ]] || { echo "Change does not exist: $CHANGE_DIR. Create it first with openspec new change <id>." >&2; exit 1; }

if [[ -z "$UI_MODE" ]]; then
  UI_MODE="$("$PYTHON" -c "import sys; sys.path.insert(0, r'$ROOT/scripts'); import gate_common as gm; print(gm.resolve_ui_context(r'$ROOT', '$CHANGE_ID')['effective_ui_mode'])")"
fi
case "$UI_MODE" in
  design-first|requirements-direct|mixed|no-ui) ;;
  *) echo "Invalid --ui-mode: $UI_MODE (expected design-first|requirements-direct|mixed|no-ui)" >&2; exit 2 ;;
esac

mkdir -p "$CHANGE_DIR/api" "$CHANGE_DIR/design" "$CHANGE_DIR/design/evidence"

# Unified behavioral-first assets (opt-in audit CSVs are NOT pre-created as unfilled stubs).
assets=(
  "design/baseline-impact.md:design/baseline-impact.md"
  "design/user-stories.md:design/user-stories.md"
  "api/openapi.yaml:api/openapi.yaml"
  "design/test-cases.csv:design/test-cases.csv"
  "evidence/code-review.md:design/evidence/code-review.md"
  "design/independent-verification-report.md:design/evidence/independent-verification-report.md"
  "design/independent-verification.schema.json:design/evidence/independent-verification.schema.json"
  "evidence/acceptance.md:design/evidence/acceptance.md"
)
if [[ "$UI_MODE" == "design-first" || "$UI_MODE" == "mixed" ]]; then
  assets+=(
    "design/figma-audit-lite.md:design/figma-audit.md"
    "evidence/ui-review.md:design/evidence/ui-review.md"
    "design/ui-actions.csv:design/ui-actions.csv"
  )
elif [[ "$UI_MODE" == "requirements-direct" ]]; then
  assets+=(
    "design/ui-actions.csv:design/ui-actions.csv"
  )
fi

created=0; skipped=0
for pair in "${assets[@]}"; do
  src_rel="${pair%%:*}"; dst_rel="${pair##*:}"
  src="$TEMPLATE_DIR/$src_rel"; dst="$CHANGE_DIR/$dst_rel"
  [[ -f "$src" ]] || { echo "SKIP missing template: $src_rel"; continue; }
  if [[ -e "$dst" ]]; then echo "SKIP existing: $dst"; skipped=$((skipped+1)); else cp "$src" "$dst"; echo "CREATED: $dst"; created=$((created+1)); fi
done
if [[ "$UI_MODE" == "requirements-direct" && ! -e "$CHANGE_DIR/design/figma-audit.md" ]]; then
  cat > "$CHANGE_DIR/design/figma-audit.md" <<EOF
# UI Design Audit

- Change ID: $CHANGE_ID
- Status: DIRECT_FROM_REQUIREMENTS

## Design Source and Selection

- Design source status: DIRECT_FROM_REQUIREMENTS
- Reason for skipping UI design: UI built directly from requirements without Stage 06 visual design.
EOF
  echo "CREATED: $CHANGE_DIR/design/figma-audit.md"
  created=$((created+1))
elif [[ "$UI_MODE" == "no-ui" && ! -e "$CHANGE_DIR/design/figma-audit.md" ]]; then
  cat > "$CHANGE_DIR/design/figma-audit.md" <<EOF
# UI Design Audit

- Change ID: $CHANGE_ID
- Status: N/A

## Design Source and Selection

- Design source status: N/A
- Reason for no UI: Approved Change scope contains no user-facing UI.
EOF
  echo "CREATED: $CHANGE_DIR/design/figma-audit.md"
  created=$((created+1))
fi
echo "Created $created asset(s) (ui_mode=$UI_MODE); preserved $skipped existing asset(s)."
if [[ ! -f "$CHANGE_DIR/design/baseline-impact.md" ]]; then
  echo "ERROR: mandatory design/baseline-impact.md template was not created." >&2
  exit 1
fi
echo "Mandatory baseline impact record: $CHANGE_DIR/design/baseline-impact.md"
if [[ ! -f "$CHANGE_DIR/design/baseline-binding.json" ]]; then
  "$PYTHON" "$ROOT/scripts/baseline-governance.py" init-binding --change-id "$CHANGE_ID"
else
  echo "PRESERVED existing baseline binding: $CHANGE_DIR/design/baseline-binding.json"
fi
echo "This helper creates supplemental files only; it does not generate OpenSpec proposal/spec/design/tasks artifacts."
