#!/usr/bin/env bash
# Regression tests for check-required-files.sh (presence + placeholder scan).
set -uo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SCRIPT="$ROOT/scripts/check-required-files.sh"
PY_SCRIPT="$ROOT/scripts/check-required-files.py"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
fail=0

required_paths() {
  sed -n '/^REQUIRED_FILES = \[/,/^\]/p' "$PY_SCRIPT" | grep -oE '"[^"]+"' | tr -d '"'
}

make_fixture() {
  local dir="$1" f
  rm -rf "$dir"
  mkdir -p "$dir/scripts"
  cp "$SCRIPT" "$dir/scripts/check-required-files.sh"
  cp "$PY_SCRIPT" "$dir/scripts/check-required-files.py"
  while IFS= read -r f; do
    mkdir -p "$dir/$(dirname "$f")"
    printf '# populated artifact\n' > "$dir/$f"
  done < <(required_paths)
  # process/ policies are prose documents that name template markers as
  # vocabulary (both in code spans and in plain words); they are never filled
  # artifacts, so they must not trip the placeholder scan.
  cat > "$dir/process/TEMPLATE-POLICY.md" <<'EOF'
# Template Policy
Unresolved items use `PENDING`/`TODO`/`TBD`; strict gates reject them.
A bare TODO or TBD in this policy document is the rule's subject, not an
unfilled artifact.
EOF
  cat > "$dir/process/OUTPUT-TEMPLATE-MATRIX.csv" <<'EOF'
column,meaning
marker,TODO is vocabulary in this registry
EOF
}

check() { # label expected dir [args...]
  local label="$1" expected="$2" dir="$3"
  shift 3
  OUT="$(cd "$dir" && bash scripts/check-required-files.sh "$@" 2>&1)"
  local code=$?
  if [[ $code -ne "$expected" ]]; then
    echo "FAIL: $label (exit $code, expected $expected)"
    printf '%s\n' "$OUT" | sed 's/^/    /'
    fail=1
  else
    echo "ok: $label"
  fi
}

# 1. Fully populated baseline, process/ policies full of marker vocabulary:
#    strict passes and emits no placeholder warning.
make_fixture "$TMP/base"
check "strict passes with process policy vocabulary" 0 "$TMP/base" --strict
if grep -q "WARN PLACEHOLDER" <<<"$OUT"; then
  echo "FAIL: strict run warned about process/ policy documents"; fail=1
fi

# 2. A real artifact with an unfilled marker fails strict.
make_fixture "$TMP/artifact-todo"
printf 'TODO: fill this section\n' > "$TMP/artifact-todo/docs/product/glossary.md"
check "strict rejects TODO in a real artifact" 1 "$TMP/artifact-todo" --strict
if ! grep -q "Strict mode failed" <<<"$OUT"; then
  echo "FAIL: missing strict failure message for real artifact TODO"; fail=1
fi

# 3. Non-strict mode warns on real artifact placeholders but exits 0.
check "non-strict warns on real artifact TODO" 0 "$TMP/artifact-todo"
if ! grep -q "WARN PLACEHOLDER: docs/product/glossary.md" <<<"$OUT"; then
  echo "FAIL: missing placeholder warning in non-strict mode"; fail=1
fi

# 4. An artifact that quotes marker words as inline code vocabulary passes strict.
make_fixture "$TMP/artifact-inline"
printf 'Rows may use `TODO` / `TBD` as status vocabulary.\n' > "$TMP/artifact-inline/docs/product/glossary.md"
check "strict ignores inline code-span vocabulary" 0 "$TMP/artifact-inline" --strict
if grep -q "WARN PLACEHOLDER" <<<"$OUT"; then
  echo "FAIL: inline code span treated as placeholder"; fail=1
fi

# 5. Missing required files always fail, strict or not.
make_fixture "$TMP/missing"
rm "$TMP/missing/docs/product/glossary.md"
check "missing required file fails" 1 "$TMP/missing" --strict

if (( fail )); then
  echo "TEST_CHECK_REQUIRED_FILES_FAILED"
  exit 1
fi
echo "TEST_CHECK_REQUIRED_FILES_PASSED"
