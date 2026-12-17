# Stage 08 Stack Reference: Uni-App / Mobile Client

> Load this reference **only** when implementing a uni-app stack whose root contains `src/manifest.json` (indicated by `stage08-init.py` / `agent-context.py --stage 08`).

## Entry Preflight & Real-Toolchain Proof
- Run `python scripts/check-app-scaffold.py <stack-root> --require-installed` at Phase 1 entry and stop on FAIL. This catches build breakages unit tests miss: missing `index.html`/`vite.config.*`, `manifest.json` without `"vueVersion": "3"`, unpinned or mismatched `@dcloudio/*` versions, pnpm isolated `node_modules` (requires `node-linker=hoisted`), and `vue`/`@vue/shared`/`@vue/compiler-sfc` version drift.
- Unit tests alone are **not** build proof: every affected uni-app stack must pass both:
  1. The blocking target build configured in `quality-gates.json` (e.g., `uni build -p app`, not only a test-harness build); and
  2. The dev-proxy smoke command (`node scripts/smoke-proxy.mjs` -> `smoke-check.json`) proving `/app-api` requests pass through without HTTP 403 `Invalid CORS request`.
- If a uni-app stack lacks real-toolchain build or proxy smoke coverage in `quality-gates.json`, report the gap explicitly instead of claiming full verification.
