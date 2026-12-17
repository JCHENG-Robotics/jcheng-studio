# Accessibility and large-page layout audit — 2026-12-17

> Status: **Verified (L2, mock browser, 2026-12-17)** for the automated
> accessibility gate and the 1280px/390px layout check on the fifteen main
> Studio pages. This is an automated WCAG A/AA scan plus keyboard and layout
> checks; it is not a manual screen-reader certification or a VPAT.
> Product version 1.0.0. English canonical; evidence is
> [`evidence/20261217_accessibility_audit/README.md`](../../evidence/20261217_accessibility_audit/README.md).

## 1. Scope and method

- Tool: `axe-core@4.14.1` (`frontend/package-lock.json`), injected by
  `frontend/e2e/accessibility.spec.ts` into Chromium through Playwright.
- Rules: WCAG 2.0/2.1/2.2 Level A and AA tags
  (`wcag2a`, `wcag2aa`, `wcag21a`, `wcag21aa`, `wcag22a`, `wcag22aa`) plus
  the `region` landmark rule.
- Environment: mock backend and mock gateway only; no robot, DDS, camera or
  real gateway is opened. The frontend is built before the browser run.
- Pages (15): device picker `/`; ArmPi Ultra overview, joints, teleop,
  diagnostics, capabilities, settings, trajectory, events; PiPER X overview
  and joints; AR5 overview; capture workbench; data review; ckw review.
- Additional checks: skip-link keyboard focus transfer to the main region,
  event-timeline row keyboard selection with Enter, version-mismatch notice
  contained in a named `系统通知` landmark, and horizontal-overflow checks on
  all fifteen pages at 1280px and 390px viewport widths. Modal Escape/focus
  trapping and focus restoration remain covered by
  `frontend/e2e/pose-takeover.spec.ts`.

## 2. Findings fixed in this audit

| Area | Finding | Fix |
|---|---|---|
| Brand link accessible name | `WorkspaceBrand` replaced visible `JCHENG STUDIO` with an `aria-label` that did not contain the visible text (`label-content-name-mismatch`) | Removed the overriding `aria-label`; visible text is the accessible name and `title` keeps the home hint |
| Device navigation accessible names | `DeviceSidebar` links used `aria-label` equal to the label only, hiding the status prefix described visibly (`label-content-name-mismatch`) | Removed the overriding `aria-label` so the status and label are announced together; E2E link selectors were scoped to the navigation with suffix matching |
| Skip navigation | No keyboard bypass to the main content | Added `跳到主要内容` as the first focusable element in `AppShell`, targeting `#studio-main`; clicking or Enter moves focus to the main region |
| Focus visibility | Textarea focus did not share the focus-visible outline; textarea font did not inherit the console font | Added `textarea` to the font-inherit and focus-visible selectors in `base.css` |
| Automated regression gate | No accessibility audit existed | Added `frontend/e2e/accessibility.spec.ts` covering axe scans, skip link, event-row keyboard selection, version-mismatch notice landmark and overflow at both widths |
| Notices outside landmarks | The version-mismatch/WebSocket/error/stop banners sat outside landmarks (`region` rule) | Wrapped conditional notices in a labelled `系统通知` region and added a mismatch-banner regression test |

## 3. Result

Command (from `frontend/` after `npm run build`):

```bash
npx playwright test e2e/accessibility.spec.ts
```

Result on 2026-12-17: **19 passed (28.9s)** — 15 page axe scans with zero
violations, one version-mismatch notice landmark scan, one skip-link keyboard
check, one event-timeline keyboard check and one loop over 15 pages at 1280px
and 390px with no horizontal overflow. The full mock browser suite also passed
**47/47** and the pose/task suite **4/4** on the same tree.

## 4. Limits and follow-up

- Automated axe checks cannot judge reading order, state-change announcements,
  live-region usefulness or screen-reader UX; no NVDA/VoiceOver manual pass
  was performed.
- Only Chromium (Playwright cached build) was exercised; no Firefox, Safari or
  physical mobile device was run.
- The audit covers the fifteen primary console pages. Deep modal flows and
  rare error/empty states are covered only by the existing E2E specs.
- Colour contrast is checked by axe for rendered text and controls; charts,
  canvas overlays and third-party device thumbnails are not contrast-audited.
- No WCAG AAA claim, VPAT/ACR or legal conformance statement is made.
