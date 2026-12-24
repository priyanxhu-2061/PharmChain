# Phase 4b: Dashboards and Label Sheet Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Users of all four organisations do their work in a browser: one pack is registered, labelled on a printable sheet, shipped, accepted and sold on screen, and a recall stops its batch.

**Architecture:** A React single-page application, built to static files and served over HTTPS by an nginx container that also passes `/api` to FastAPI, so that pages and API share one origin and the session cookie needs no CORS. The application decides nothing: it shows what the API returns, and the API and the contract enforce every rule. Label sheets are built in the browser from the one response that contains the scratch codes.

**Tech Stack:** React 19.3.1, react-router 8.5.5, @tanstack/react-query 5.108.9, Tailwind CSS 4.3.5, lucide-react 1.96.0, qrcode-generator 2.0.4, @fontsource/fira-sans 5.3.1; Vite 8.4.6, @vitejs/plugin-react 6.4.0, TypeScript 5.9.3, openapi-typescript 7.13.0; Vitest 5.1.2, jsdom 31.3.0, Testing Library 16.3.3, @playwright/test 1.63.0, @axe-core/playwright 4.14.1, jsqr 1.4.0; nginx 1.30.9 (`nginx:1.30.9-alpine`). Type check, build and one component test were tried together on Node 22.24 before this plan was written.

**Spec:** `docs/superpowers/specs/2026-12-23-medishield-design.md` (sections 9, 10, 13, 14 and 15)

## Scope

Built here: sign-in, the pages below, the label sheet, the web container, and small API additions that the pages need.

| Page | Path | Who |
|---|---|---|
| Medicines | `/medicines` | Manufacturer |
| Batches, one batch, make packs and labels | `/batches`, `/batches/:id` | Manufacturer; regulator reads |
| Stock | `/stock` | All; the regulator sees every organisation's packs |
| Pack history | `/packs`, `/packs/:code` | The holder and the regulator |
| Shipments, one shipment | `/shipments`, `/shipments/:id` | Manufacturer, distributor, pharmacy; regulator reads |
| Sales | `/sales` | Pharmacy |
| Recalls | `/recalls` | All, as the API allows |
| Organisations | `/organisations` | All read; regulator approves and suspends |
| Users | `/users` | Admins, own organisation |

Not built here: consumer page, camera scanning and offline check (Phase 5); alerts and investigations (Phase 6). No menu entry points to them. Charts are left out: design section 15 lists them among the first cuts, and no page needs one.

## Changes to the approved design

These need the project owner's agreement. Task 7 records them in design section 16.

| # | Change | Reason |
|---|---|---|
| 1 | The regulator can read batches: `GET /batches` and `GET /batches/{id}`, with a new filter `batchNo` | A recall names a batch ID, and the regulator has no list to choose from |
| 2 | `BatchOut` gains `manufacturerMsp`, `medicineCode`, `brandName` and `pending` | The page would otherwise need a second request per row and could not show an unsettled change |
| 3 | A value that is already taken gives 409 `ALREADY_USED`; `CONFLICT` keeps only its ledger meaning | One code with two meanings cannot be explained to a user |
| 4 | nginx serves the application at `https://localhost:5173` with a self-signed certificate made by `app.sh` | The labels already name this address, and the session cookie is `Secure` |
| 5 | When a session ends after 15 minutes, a sign-in window opens over the page | The short lifetime stays, and no typed text or unprinted label is lost |
| 6 | A Users page is added | Admins can already manage users through the API; section 13 had no page for it |
| 7 | API types are generated from the API's own OpenAPI description | Pages and API cannot drift apart unnoticed |

## Global Constraints

- All Global Constraints of the Phase 3 and Phase 4a plans still apply.
- No `localStorage`, `sessionStorage`, IndexedDB or service worker. The CSRF token and labels live in memory only.
- Scratch codes never enter the query cache, a URL, the console, a file or an error report. They leave memory when the label page is left.
- Every ledger write sends an `Idempotency-Key` made when the user first submits a form. A retry of the same content reuses it; changed content, or an answer that records a failure, gets a new one. The application never retries a write by itself.
- 202 and `pending: true` are shown as "Waiting for ledger", never as success or failure. A lost connection or a 5xx answer to a write is shown as "Outcome not known", with a button that repeats the same key.
- The pages hide what a role may not do, for convenience only. Hiding is not a security control.
- Text from the API is rendered as text. No `dangerouslySetInnerHTML`.
- Content Security Policy: `default-src 'self'; img-src 'self' data:; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'`. No inline script or style, and nothing is loaded from another host.
- Look, from design section 13: light surfaces, navy text, actions `#0369A1`, Fira Sans, restrained motion. Colours are named tokens in one file. Status is always an icon plus a word.
- Contrast at least 4.5:1; every action works by keyboard with visible focus; every field has a label; targets at least 44 px high on phones; no sideways page scroll at 375, 768, 1024 and 1440 px; `prefers-reduced-motion` respected.
- Every list page has loading, empty, error and filled states.
- No text says that a label, a scan or the ledger proves a medicine genuine.
- Exact versions in `package.json`, locked in `package-lock.json`. Node 22.22 or later.

## Review Focus

1. The connection drops while packs are being registered. Expected: "Outcome not known"; the retry shows the packs, and says that their labels are lost and new packs are needed. Never a second set of packs. (Task 4)
2. The user leaves, reloads or closes the label page before printing. Expected: a warning first, because the codes cannot be shown again. (Task 4)
3. The session ends in the middle of a form or on the label page. Expected: sign in on top, continue with nothing lost; if another person signs in, all data of the first is cleared. (Task 2)
4. A double click on Sell, Accept or Approve. Expected: one request, one transaction. (Tasks 2, 5, 6)
5. Two people work on one shipment, and the second acts on an old page. Expected: the reason in plain words, and the page refreshes to the true state. (Task 5)

## File Structure

| File | Responsibility |
|---|---|
| `frontend/openapi.json`, `src/api/schema.d.ts` | API description and generated types; both committed |
| `src/api/client.ts` | `fetch` wrapper: CSRF header, error format, 401 event |
| `src/api/errors.ts` | One plain sentence for each error code |
| `src/api/useWrite.ts` | Ledger writes: key handling and the four outcomes |
| `src/session/` | Session context, sign-in form, sign-in window |
| `src/components/` | Shell, DataTable, Pager, StatusBadge, Dialog, Field, Notice, WriteResult |
| `src/features/{medicines,batches,labels,stock,packs,shipments,sales,recalls,organisations,users}/` | One folder per task of a user |
| `src/theme.css` | Tokens and print rules |
| `frontend/e2e/` | Playwright tests on the running system |
| `frontend/Dockerfile`, `frontend/nginx.conf` | Build and web server |

---

### Task 1: What the pages need from the API

**Files:** Modify `backend/app/api/batches.py`, `backend/app/services/catalogue.py`, `backend/app/schemas/catalogue.py`, `backend/app/core/errors.py`; create `backend/app/openapi.py`, `backend/tests/test_openapi.py`, `frontend/openapi.json`; tests `backend/tests/{test_batches,test_app,test_users,test_medicines}.py`

**Interfaces:**
- `GET /batches?batchNo=&limit=&offset=`: manufacturer sees its own, regulator all; `batchNo` is a case-insensitive "contains" match in which `%` and `_` have no special meaning.
- `BatchOut` as in change 2. `pending` is `pending_tx_id IS NOT NULL`. `status` is unchanged.
- Any value refused by a unique constraint gives 409 `ALREADY_USED`.
- `python -m app.openapi` prints the OpenAPI JSON with sorted keys, without a database or secrets. It uses the same router list as `create_app`.

- [ ] **Step 1: Write failing tests.** The regulator lists batches of the manufacturer and reads one; distributor and pharmacy get 403; `batchNo="_"` matches only a batch number with an underscore; `pending` is true during an unsettled recall request and false after it; a repeated medicine code, batch number and user email each give `ALREADY_USED`; the regulator still cannot create a batch or units; `frontend/openapi.json` equals the output of `app.openapi`.
- [ ] **Step 2: Implement.** No migration is needed.
- [ ] **Step 3: Run** `bash app.sh test`. Expected: all pass. **Commit** `feat: let the regulator find batches and describe the API for the pages`.

---

### Task 2: Application shell and session

**Files:** Create `frontend/` with `package.json`, `package-lock.json`, `tsconfig.json`, `vite.config.ts`, `index.html`, `src/{main,App}.tsx`, `src/theme.css`, `src/api/`, `src/session/`, `src/components/`, tests beside each file

**Interfaces:**
- Produces:
  - `api<T>(method, path, {body?, key?, signal?}): Promise<{status: number, data: T}>`; throws `ApiError {status, code, message, retryAfter?}` or `NoAnswer`.
  - `useWrite<T>(send: (key: string) => Promise<{status, data: T}>)` returns `{state: 'idle'|'sending'|'committed'|'pending'|'refused'|'unknown', data?, error?, submit(content), retry(), reset()}`. `submit` while `sending` does nothing.
  - `usePage<T>(path, filters)`: 50 rows per page, asks for 51 to know whether a next page exists; filters and page are in the URL.
  - `useSession(): {user, signIn, signOut}`; `<RequireRole roles>`.
  - Components named in File Structure.
- Scripts: `npm run dev` (Vite proxies `/api` to `127.0.0.1:8000`), `build`, `test`, `types` (writes `schema.d.ts`), `check` (types unchanged, `tsc`, build).

- [ ] **Step 1: Scaffold** with the exact versions above.
- [ ] **Step 2: Write failing tests.** The client sends `X-CSRF-Token` only on writes and `Idempotency-Key` only when given; an answer that is not JSON (nginx 502) becomes a 5xx error without a crash. `useWrite`: two quick submits make one request; the same content after `unknown` reuses the key; changed content does not; 202 gives `pending`; 409 gives `refused` and a new key next time. Session: 401 on any request opens the sign-in window and the form behind keeps its text; signing in as another user empties the query cache and goes to that user's first page; 429 shows the minutes to wait; sign-out empties the cache even when the request fails. Each role sees exactly its menu entries. Every code raised by the API, gateway and contract has a sentence, and an unknown code shows a general one.
- [ ] **Step 3: Implement.** Dialogs use the native `<dialog>` element. The menu becomes a drawer below 1024 px. Tables scroll inside their own frame.
- [ ] **Step 4: Run** `npm run check && npm test`. Expected: all pass. **Commit** `feat: add the web application with sign-in and role menus`.

---

### Task 3: Web container

**Files:** Create `frontend/{Dockerfile,nginx.conf,.dockerignore}`; modify `compose.yaml`, `app.sh`, `test/app.test.sh`, `.gitignore`, `.env.example`

**Interfaces:**
- Service `web`, image `medishield-web:1.0.0`, published on `127.0.0.1:5173` only, in the network `web` only. It can reach the API and neither the database nor a gateway.
- `app.sh up` makes `secrets/web-private.pem` and `secrets/web-cert.pem`: P-256, self-signed, `CA:FALSE`, names `localhost` and `127.0.0.1`, valid 397 days. It replaces the pair when fewer than 30 days remain. These two files may be replaced; the other secrets may not.
- nginx: TLS 1.2 and 1.3; `/api/` goes to `api:8000` with a read timeout of 150 s, no retry on another upstream, and the name resolved again when the API container is replaced; unknown paths give `index.html`; hashed assets are cached for a year, `index.html` and `/api/` are `no-store`; headers: the CSP above, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, `Permissions-Policy: camera=(), microphone=(), geolocation=()`.
- The container has a read-only file system, no capabilities and the host user's ID, as the others.

- [ ] **Step 1: Extend `test/app.test.sh` with failing checks:** the page answers over HTTPS with every header; a deep link such as `/batches` gives the page; login through port 5173 sets a `Secure`, `HttpOnly`, `SameSite=Strict` cookie; a request body above 1 MB gives 413; the `web` container cannot reach the database or a gateway and holds only its own key; replacing the API container does not leave 502 answers; a second `up` keeps the certificate; `up --no-build` names a missing web image.
- [ ] **Step 2: Implement.** Pin the image by version and digest.
- [ ] **Step 3: Run** `bash app.sh up && bash test/app.test.sh`. Expected: PASS. **Commit** `feat: serve the web application over HTTPS`.

---

### Task 4: Medicines, batches and the label sheet

**Files:** Create `src/features/{medicines,batches,labels}/`; modify `src/theme.css`

**Interfaces:**
- Consumes: `useWrite`, `usePage`, components (Task 2); `POST /batches/{id}/units` (1 to 100).
- Produces: `<LabelSheet labels medicine batch confirmed>` and `qrSvg(text): JSX` (error correction M, quiet zone 4 modules, one SVG path).
- Sheet: A4 portrait, margins 10 mm, 2 columns by 5 rows, each label 95 × 55 mm with cut lines. A label shows the QR code at 34 mm including its quiet zone, brand name and strength, batch number, expiry date, unit ID in groups, a box "Scratch code" with the code, and the line "Check this pack at" with the address of the QR text. 264 characters give 65 × 65 modules, about 0.47 mm each.

- [ ] **Step 1: Write failing tests.** `qrSvg` of a 264-character text decodes with jsQR to the same text. 11 labels give 2 pages. A form with an expiry date before the manufacture date is stopped before sending. `labels: null` shows the API's message and offers new packs. A 202 answer prints "NOT CONFIRMED, DO NOT USE" on every label. Leaving the page before printing asks first; after "I have printed them" it does not. No scratch code is in the query cache or the URL. A recalled or pending batch has no "Make packs" button, and the page says why.
- [ ] **Step 2: Implement.** Printing uses the browser's print window, where the user can also save a PDF. The page warns that such a file holds secret codes.
- [ ] **Step 3: Run** `npm run check && npm test`. Expected: all pass. **Commit** `feat: add medicines, batches and a printable label sheet`.

---

### Task 5: Stock, shipments and pack history

**Files:** Create `src/features/{stock,shipments,packs}/`, `src/api/unitCode.ts`

**Interfaces:**
- `readUnitCode(text: string): string | null`: accepts a 26-character unit ID in any case, with spaces or hyphens, or the full QR text, from which it takes `u`. It does not check the signature, and no page says that it does.
- Stock: filters by status and batch; packs are selected across pages, at most 100, then "Ship selected" opens the shipment form. Packs that are recalled or pending cannot be selected; the row says why.
- Shipments: tabs Incoming and Outgoing; accept (receiver), reject with a reason (receiver), cancel with a reason (sender).
- The receivers offered are the approved organisations that the contract's routes allow: manufacturer to distributor, distributor to pharmacy. The contract stays the judge.
- History: steps from oldest to newest, with the note that times are stated by the submitting organisation, and `recordMatches` as "matches the ledger", "DOES NOT MATCH the ledger" or "could not be compared".

- [ ] **Step 1: Write failing tests** for all of the above, and for Review Focus 5: a refused accept shows the reason and reloads the shipment. A pack held by someone else shows the API's answer without revealing more.
- [ ] **Step 2: Implement.**
- [ ] **Step 3: Run** `npm run check && npm test`. Expected: all pass. **Commit** `feat: add stock, shipments and pack history`.

---

### Task 6: Sales, recalls, organisations and users

**Files:** Create `src/features/{sales,recalls,organisations,users}/`

**Interfaces:**
- Sale: a field that takes what `readUnitCode` accepts (a hand scanner types the QR text), then a confirmation with the medicine, batch and expiry when the pack is in stock. Nothing about the buyer is asked. After a sale the field is empty and focused.
- Recall: manufacturer and regulator choose a batch through the `batchNo` search and give a reason. The regulator approves or rejects. Approving asks for the batch number to be typed, because it cannot be undone.
- Organisations: approve or suspend, with a confirmation that names the organisation; `ledgerStatus: null` is shown as "Not known".
- Users: add, deactivate, activate, make admin, set a new password (at least 12 characters). In their own row a user can only set a new password; the API refuses the rest (`OWN_ACCOUNT`).

- [ ] **Step 1: Write failing tests** for all of the above: a sold pack shows the sentence for `ALREADY_SOLD`; a recalled one that for `RECALLED`; double click on Sell sends one request; distributor and pharmacy see approved recalls and no buttons; a password is never kept after the form closes.
- [ ] **Step 2: Implement.**
- [ ] **Step 3: Run** `npm run check && npm test`. Expected: all pass. **Commit** `feat: add sales, recalls, organisations and users`.

---

### Task 7: The whole path on screen, and documentation

**Files:** Create `frontend/playwright.config.ts`, `frontend/e2e/{path,recall,access}.spec.ts`; modify `app.sh`, `README.md`, the design

**Interfaces:** `bash app.sh test-ui` runs the browser tests against the running system. It asks for the passwords of the four first admins through the environment, never prints them, and records no trace or video, because these would hold passwords and scratch codes.

- [ ] **Step 1: Write the tests** on the real network, each with its own medicine and batch:
  - *path:* manufacturer makes a medicine, a batch and 3 packs; the sheet is printed to PDF, its first page is turned into an image and the QR code read from it equals the API's text; ship, accept, ship on, accept, sell one; a second sale is refused; the history shows six steps and "matches the ledger"
  - *recall:* the regulator finds the batch, requests and approves; the pharmacy's sale is refused and its stock says recalled
  - *access:* each role opens every path of another role and is sent away; every page passes axe (WCAG 2 A and AA) and has no sideways scroll at 375, 768, 1024 and 1440 px; the main path is walked once by keyboard alone
  - *verify:* `/verify` with a label's fragment shows the notice in Known limits and sends nothing to the server
- [ ] **Step 2: Look at every page** at 375 and 1440 px, and correct what is cut, crowded or unclear.
- [ ] **Step 3: Update `README.md`:** opening the application, the certificate warning and how to trust the certificate on Windows, a walk through one pack's life on screen, printing, limits and measured results. Move the `curl` walk to the end, as an alternative.
- [ ] **Step 4: Update the design:** status, the seven changes, sections 5, 6, 10, 13, 14 and 15.
- [ ] **Step 5: Run the exit test** from a clean state. Expected: every command succeeds.

```bash
bash network/network.sh up && bash network/network.sh deploy
(cd gateway && npm ci && npm test)
(cd frontend && npm ci && npm run check && npm test)
bash app.sh test
bash app.sh up && bash app.sh seed && bash test/app.test.sh
bash app.sh test-ui
```

- [ ] **Step 6: Commit** `feat: follow one pack from manufacturer to sale on screen`.

## Known limits to report

- The certificate is self-signed. Browsers warn until the user trusts it, and phones cannot open the page yet (Phase 5).
- The QR code opens `/verify`, which does not exist before Phase 5. Until then the application shows "Checking packs is not available yet" there.
- Labels are printed on plain paper with the scratch code visible. Covering the code is a manual step or needs special label paper.
- A PDF saved from the print window holds scratch codes in plain text.
- A signed-in user's list shows our copy of the ledger. Only the pack history asks the ledger itself.
- A pack or batch that waits for the ledger is settled by `app.sh reconcile`, not from the page.
- The browser tests use Chromium only.
