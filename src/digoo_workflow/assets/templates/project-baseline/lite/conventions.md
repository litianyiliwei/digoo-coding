# Engineering Conventions & Test Strategy (Lite Consolidated)

- Status: DRAFT | Version: 0.1.0 | Date: PENDING

## API Conventions

- Envelope / pagination / error model / HTTP status codes: PENDING
- Authentication, authorization (`x-permission` / `x-auth-state`), tenant scope & idempotency: PENDING
- Strongly-typed Request/Response DTO/VO rule (no raw `Map<String, Object>` payloads, no direct DB entity exposure in controllers): ENFORCED (`check-backend-wiring.py`)
- Third-Party Interface and Integration Conventions: `N/A + reason` (or timeout/retry/sandbox rules)

## Frontend Conventions

- Request layer, 401/token lifecycle, router guards, global state & error feedback shell: PENDING

### Visual Conventions

- Color tokens (`--color-bg`, `--color-surface`, `--color-brand`, `--color-text`, `--color-border`): PENDING
- Typography, spacing scale, border radius & target viewports: PENDING

## Test Strategy

- Stack test commands & report formats (`junit` / `vitest-json` / `playwright-json`): PENDING
- Behavioral gates: `verify-before-completion.py`, `check-test-execution.py`, `check-ui-wiring.py`, `check-backend-wiring.py`, `check-field-consistency.py`, `check-figma-layout.py` (UI Changes), optional `quality-gates.json`
