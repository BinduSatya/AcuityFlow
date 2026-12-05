# Midnight Sapphire implementation

## Audit and plan

The frontend uses React 19, Vite 7, MUI 7, TanStack Query 5 and React Router 7 with hash routes. `LiveWorkspace.tsx` owns auth handoff, route aliases, project context and the shell. The page modules under `src/app/Native*.tsx` call the existing same-origin `/api/v2` client. `native.tsx` contains shared sections, status, empty states and query wrappers. CSS in `styles.css` plus MUI in `theme.ts` is the styling system. No chart dependency or browser test runner is declared. The worktree also contains an unrelated untracked `docs/github-canonical-sync-plan.md`; this UI work does not touch it.

Affected files: `index.html`, `src/theme.ts`, `src/styles.css`, `src/main.tsx`, `src/app/LiveWorkspace.tsx`, shared components in `src/app/native.tsx`, and page modules where needed. The existing route and endpoint inventory is in `OPERATIONS_DESK_MIGRATION.md`; that file documents the previous visual direction and is superseded by this one.

1. Replace central tokens and MUI theme with Midnight Sapphire and Manrope/IBM Plex Mono. Keep System/Light/Dark preference and pre-paint theme initialization.
2. Remove the rail and build a full-width header with labeled module navigation, contextual links, project scope, Inbox, theme control, profile actions and an authorized navigation command palette. Preserve all route paths and aliases.
3. Apply shared loading skeletons and status semantics, then migrate the highest-use views using existing data and controls. Do not change API contracts or metric calculations.
4. Run typecheck, existing tests and production build; document remaining browser, role and metric verification work.

## Design-system guide

Use `--af-*` CSS roles for canvas, surface, text, border, brand and elevation. MUI components consume matching palette values from `theme.ts`. Semantic states use `--tone-*` or `.status-tag` classes with text labels; never encode state in color alone. Use Manrope for interface text and IBM Plex Mono only for technical identifiers. Data tables and forms remain opaque; functional glass is confined to the header and overlays, with reduced-transparency fallback. New views should keep project IDs in query paths, use `can(actor, permission)` only for presentation gating, and rely on server authorization for data access.

The light control boundary uses `#8292AA`, a slight contrast adjustment from the brief's `#8798AF`: it reaches about 3.16:1 on white instead of 2.94:1. Decorative borders retain their separate softer token.

## Implemented in this pass

- Midnight Sapphire light/dark tokens, semantic status pairs, Manrope and IBM Plex Mono, and pre-paint persisted theme selection.
- Full-width labeled module header and contextual destinations, mobile module drawer, Inbox shortcut, profile menu and permission-filtered command palette. Quick actions navigate to real work item and entry forms or existing routes.
- Project selector remains visible in Action Center and GitHub project integration settings because their existing approval and mapping controls depend on the selected project; Reviews and the repository directory retain their existing wider scopes.
- Layout-matched loading skeleton variants with reduced-motion fallback and retry controls on primary data views.
- Route-backed work-item inspector, table sorting, URL-backed status/blocked/overdue filters and Overview drilldowns. Existing board drag behavior and status editing paths remain in place.
- Review stage tracker, compact searchable repository directory, work-entry history table with its original actions, evidence provenance disclosure and non-clickable planned integrations.
- Existing sprint capacity series is explicitly labeled as capacity consumption. A member comparison chart uses available and estimated hours already returned by the worksheet, with the original capacity table as the data view. Backend values and calculations were not changed.

## Remaining verification and migration

- Browser screenshots and responsive interaction checks could not be captured: Vite required sandbox escalation to start, and headless Edge did not produce a screenshot. Validate 1440, 1024, 768, 390 and 320px with real employee, manager and admin sessions.
- Existing generic section skeletons still cover some secondary async panels. Several legacy screen compositions still need review against the brief.
- Verify sprint scope/estimate history and capacity formulas against backend contracts before adding a true remaining-work burndown, burnup or velocity chart. There is no chart library dependency; existing charts are SVG.
- The primary production chunk remains above Vite's 500 kB advisory threshold. Split or defer code only after profiling.
- No authenticated browser flow, review privacy check, cross-project mutation test or visual contrast check against rendered pages has run. Token-pair calculations meet at least 4.5:1 for body, accent and semantic badge text in both themes, but composited UI still needs inspection.
