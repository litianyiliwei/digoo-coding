# Frontend Conventions

> Change ID: N/A (project-level baseline)
> Status: PENDING
> Source baseline: PENDING
> Related requirement/AC IDs: PENDING
> Version/date: PENDING

> Shared frontend engineering conventions. Stage 06 consumes the `## Visual Conventions` section as its visual input set; keep it current.

## Directory and Component Rules

- PENDING — directory layout, component naming, component library policy, shared vs feature-local components.

## State Management

- PENDING — explicit **global state** boundary (auth/user profile, permission codes & dynamic menus, global dictionaries/config, active tenant/theme/locale) vs. **page-local & server-cache state** (must stay out of global store), **URL/route state** (filters/pagination/tabs preserved on reload), **dirty-form unsaved-leave guard**, persistence & local-storage schema versioning/migration, and mandatory **logout / account-switch / multi-tab sync** cleanup contract.

## Request Layer

- PENDING — unified HTTP client location, BaseURL/multi-env proxy, automatic auth token injection, 401 token refresh & concurrent request queue, global error handling tiers (silent / toast / modal / redirect-login), timeout/retry boundaries, anti-duplicate-submit / loading lock rules, and frontend `TraceId` / error reporting correlation.

## Routing, Guards, and Global Feedback Shell

> Define global navigation, permission enforcement, and UI feedback mechanisms here so Stage 07 Changes only bind concrete routes, permission codes, and per-action feedback rather than redesigning the shell.

- PENDING — global route guards (auth check, permission check, dynamic route mounting), button-level permission directive/policy (hide vs. disable), 403/404/offline fallback pages, page cache (`keep-alive`) policy, realtime connection shell (SSE/WebSocket auth/heartbeat/reconnect, or `N/A + reason`), and global loading/toast/confirm/error-boundary shell.

## Multi-Platform and Native Capabilities

> Record cross-platform sharing strategy, platform-specific adapters (web/h5/mini-program/app/desktop/pda), native bridge/offline/push/permission rules, and minimum compatible API/app version / force-update strategy; write `N/A + reason` for single-platform web-only projects.

- PENDING

## Accessibility and Internationalization

- PENDING

## Visual Conventions

> The single visual authority consumed by stages 06 and 07: token source and CSS/theme mapping (e.g. CSS variables / Element Plus / uni-app theme), typography/scale, spacing/radius/shadow rules, icon/imagery rules, and responsive/viewport baselines. Write `N/A + reason` only when the project has no UI.

- PENDING — token source and CSS/theme mapping, typography and scale, spacing/radius/shadow rules, component-library theme mapping per platform, icon/imagery rules, responsive/viewport baselines.
