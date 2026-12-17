# 2026-12-17 — accessibility and large-page layout audit

> Status: **Verified (L2, mock browser, 2026-12-17)** for the automated
> accessibility gate and layout checks. Mock backend/gateway only; no robot,
> camera, CAN or DDS path was opened. This is not a manual screen-reader
> certification or a VPAT.

## 1. Scope

- Audit record: [`docs/audits/ACCESSIBILITY-AUDIT-20261217.md`](../../docs/audits/ACCESSIBILITY-AUDIT-20261217.md)
- Automation: [`frontend/e2e/accessibility.spec.ts`](../../frontend/e2e/accessibility.spec.ts)
- Engine: `axe-core@4.14.1`, injected into Chromium by Playwright
- Rules: WCAG 2.0/2.1/2.2 A/AA tags (`wcag2a`, `wcag2aa`, `wcag21a`,
  `wcag21aa`, `wcag22a`, `wcag22aa`) plus `region`
- Pages: 15 (device picker; ArmPi overview/joints/teleop/diagnostics/
  capabilities/settings/trajectory/events; PiPER overview/joints; AR5
  overview; capture workbench; data review; ckw review)

## 2. Command and result

```bash
cd frontend
npm run build
npx playwright test e2e/accessibility.spec.ts
```

Result on 2026-12-17:

```text
19 passed (28.9s)
```

- 15/15 page axe scans: zero violations.
- Version-mismatch notice: the build-version banner is contained in a named
  `系统通知` landmark and passes axe.
- Skip link (`跳到主要内容`): first Tab focuses it, Enter moves focus to
  `#studio-main`.
- Event timeline: a row can be focused and selected with Enter; the selected
  row exposes an accessible name and opens the event detail.
- Layout: all 15 pages at 1280px and 390px viewport widths have
  `documentElement.scrollWidth <= window.innerWidth` (no horizontal overflow).

## 3. Fixes verified by this record

- `WorkspaceBrand`: removed the mismatched `aria-label`; visible
  `JCHENG STUDIO` is the accessible name.
- `DeviceSidebar`: removed the overriding `aria-label`; status and label are
  announced together. Dashboard/motion/pose/task E2E selectors were scoped to
  the navigation element with suffix matching.
- `AppShell`: added the skip link, focusable `main#studio-main`, and a
  labelled `系统通知` region wrapping conditional WebSocket/version/error/stop
  notices.
- Full mock browser suite: 47/47 passed; pose/task suite: 4/4 passed (same
  tree).
- `base.css`: textarea now inherits font and shares the focus-visible outline;
  skip-link is visually hidden until focused.
- `package.json` / `package-lock.json`: added `axe-core@4.14.1` as a dev
  dependency.

## 4. Limits

- Automated checks only; no NVDA/VoiceOver manual pass, no Firefox/Safari, no
  physical mobile device, no AAA claim, no VPAT/ACR.
- Existing modal Escape/focus-trap/restoration and route error-boundary
  behaviour remain covered by the earlier Playwright specs, not re-certified
  manually here.
- Canvas/chart/device thumbnails are outside the colour-contrast audit.
