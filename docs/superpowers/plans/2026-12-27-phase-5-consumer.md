# Phase 5: Consumer Check Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A buyer scans the QR code of a pack with a phone, enters the scratch code once, and reads a clear result; a second use of the same code from another device is reported as "already used".

**Architecture:** A small public page of its own (`/verify`), separate from the staff application, talks to three public API paths. The API checks the label's signature, compares its record with the ledger through the regulator's gateway, and submits the existing contract function `RedeemUnit` as the regulator's service. A second, optional web container opens only this page to the local network, so that a phone can reach it while the staff pages stay on the computer. The contract and the gateways are not changed.

**Tech Stack:** As in Phase 4b. One package moves from development to production: jsqr 1.4.0. No new package.

**Spec:** `docs/superpowers/specs/2026-12-23-medishield-design.md` (sections 6, 7, 9, 10, 11, 13, 15 and 16)

**Tried before this plan was written** (Chromium on Linux, local HTTPS server, 27 December 2026):

| Question | Result |
|---|---|
| Can the browser check our label signatures? | Yes. Web Crypto accepted the three signatures in `docs/label-vectors.json` and refused the three changed ones |
| Can jsQR read a code of a label's size from a camera picture? | Yes, with a simulated camera |
| Does the page work after the user accepts the certificate warning? | Scanning and signature checks: yes. **Offline use: no.** Chromium refuses to register a service worker while the certificate is not trusted |
| Does offline use work when certificate errors are switched off for a test? | Yes: the page opened without a network and kept the label |

Nothing was tried on a real phone.

## Scope

| Built here | Not built here |
|---|---|
| Page to scan, enter the code and read the result | Rules R1 to R6, alerts, anomaly score, investigations (Phase 6) |
| `POST /verify/scan`, `POST /verify/redeem`, `GET /verify/offline-bundle` | The result "Checks passed, with unusual activity", because it needs those rules (Phase 6) |
| A record of each check, as data for Phase 6 | A Nepali version of the page. All its texts are in one file, so that one can be added |
| Access from a phone on the same network | Access from the internet |
| Limited offline check (Task 6, the first thing to drop if time is short) | Any new contract function |

## What the buyer sees

```
 1. Start                  2. Enter the code           3. Result
┌──────────────────────┐  ┌──────────────────────┐  ┌──────────────────────┐
│ MediShield           │  │ Paracetamol 500 mg   │  │ ✓ Registered pack:   │
│ Check a medicine pack│  │ Batch B-12           │  │   checks passed      │
│                      │  │ Expiry 31 Jan 2028   │  │                      │
│ [  Scan QR code    ] │  │ Made by …            │  │ Paracetamol 500 mg … │
│                      │  │                      │  │ Reference K7QM-2XPA  │
│ 1 Scan the label     │  │ Scratch code         │  │                      │
│ 2 Enter the code     │  │ [ _____-_____ ]      │  │ This check is about  │
│ 3 Read the result    │  │ [ Check this pack ]  │  │ the label, not the   │
│                      │  │ The code works once. │  │ medicine inside.     │
└──────────────────────┘  └──────────────────────┘  └──────────────────────┘
```

The phone's own camera app also opens step 2 directly, because the QR code is a link.

| Result code | Title | What the page advises |
|---|---|---|
| `NOT_REGISTERED` | Not registered | Do not use it. Ask the pharmacy |
| `RECORD_MISMATCH` | Record does not match | Do not use it until it has been checked |
| `RECALLED` | Recalled: do not use | Return it to the pharmacy |
| `TRY_LATER` | Too many wrong codes | Wait one hour |
| `WRONG_CODE` | Scratch code does not match | Compare each letter and try again |
| `NO_SALE` | No sale recorded | Ask the pharmacy to record the sale, then check again. The code is not used up |
| `ALREADY_CHECKED` | You already checked this pack | It passed on this device, with date and time |
| `ALREADY_USED` | Code already used: possible copy | Not proof of a copy. Do not use it until the pharmacy has checked, with date and time of the first use |
| `WAITING` | Not confirmed yet | Ask again in a few minutes. This is neither a pass nor a failure |
| `PASSED` | Registered pack: checks passed | None |

The table is in order of precedence, except that `WAITING` replaces a result that is not known yet. An expired pack always shows "Expired" as well, and an open recall request shows "A recall of this batch is being examined".

## Changes to the approved design

These need the project owner's agreement. Task 7 records them in design section 16.

| # | Change | Reason |
|---|---|---|
| 1 | The browser makes a random secret before the first check, and the server keeps only its hash with the redemption. It replaces the signed receipt | A receipt sent after the check is lost with a broken connection. The genuine buyer would then be told "possible copy" |
| 2 | A new table `redemptions` | Links the one use of a code to its device hash and its ledger transaction, as `sales` does for a sale |
| 3 | `scan_records` gains `reference`, a random code of 8 characters | Section 11 promises a reference number. The row's own number would show how many checks are made |
| 4 | Whether a pack is sold or already used is told only after the right scratch code | Someone who copies QR codes could otherwise find out which packs are worth copying |
| 5 | A label with a wrong signature is answered but not stored | Anyone could otherwise fill the database with invented labels |
| 6 | Ten wrong codes for a pack in one hour stop further codes for that pack until fewer than ten remain in the last hour | Section 11 names "Too many attempts" without a number |
| 7 | The consumer page is built as a separate page with its own files | A buyer's phone need not load the staff application, and the two share no session code |
| 8 | `localStorage` and a service worker are allowed for `/verify` only | The secret of change 1 and the offline check need them. The staff pages stay without both |
| 9 | `app.sh up --phone ADDRESS` starts a second web container that serves only the consumer page, on port 5174 | A phone must reach the page, and the sign-in page must not be offered to the whole network |
| 10 | For that address `app.sh` makes a certificate authority, signs one certificate with it and deletes the authority's private key | Phones trust an authority, not a single certificate. With its key deleted, nobody can make further certificates that the phone would trust |

## Global Constraints

- All Global Constraints of the Phase 3, 4a and 4b plans still apply, except as changed by 8.
- The scratch code travels only in the body of `POST /verify/redeem`. It never enters a URL, `localStorage`, a cache, the database, the ledger, a log or an error. The column `submitted_code` holds the unit ID.
- The device secret is 32 random bytes in base64url. The server stores only SHA-256 of `device:` and the secret, in lower-case hex. No IP address, location or browser name is stored.
- Results are read from the ledger, never from `status_cache`.
- A label that failed the signature check causes no call to a gateway.
- An unknown outcome is shown as `WAITING`, never as passed or failed.
- The page scans only labels: it takes the text after `#` and never opens an address that it has scanned.
- Offline, the page never asks for or keeps a scratch code.
- Every result says: "This check is about the label. It cannot show what is inside the pack." No text says genuine, authentic, safe or real of a medicine.
- The page works from 375 px, by keyboard, with contrast of at least 4.5:1, and passes axe (WCAG 2.1 A and AA). Status is always an icon plus words.
- Camera permission is given to `/verify` alone. Every other page keeps `camera=()`.
- The files in `secrets/` that exist today are not replaced or renamed.

## Review Focus

1. The connection drops while the code is being used, and the buyer reloads the page. Expected: `ALREADY_CHECKED` or `WAITING` on the same device, never `ALREADY_USED`. (Tasks 1, 3, 4)
2. Two devices use the right code at the same moment. Expected: one `PASSED`; the other gets `WAITING` or `ALREADY_USED`; one transaction on the ledger. (Task 3)
3. The camera is refused, missing or in use. Expected: plain words, and the advice to scan with the phone's own camera app. (Task 4)
4. The browser stores nothing, for example in a private window. Expected: the check works, and the page says before the code is used that it cannot recognise this device later. (Task 4)
5. The computer has another network address on the next day. Expected: `up --phone` with the new address works; old labels can still be read with the page's own scanner. (Tasks 4, 5)

## File Structure

| File | Responsibility |
|---|---|
| `backend/alembic/versions/0007_consumer_checks.py`, `backend/app/models/consumer.py` | Tables `redemptions` and `scan_records` |
| `backend/app/core/labels.py` | Reads a label's text and checks its signature |
| `backend/app/services/verification.py` | The two checks and their results |
| `backend/app/services/{effects,ledger}.py`, `backend/app/reconcile.py` | `RedeemUnit` as a ledger write, and settling it |
| `backend/app/api/verify.py`, `backend/app/schemas/verify.py` | The three public paths |
| `frontend/verify.html`, `frontend/src/verify/` | The consumer page; all texts in `texts.ts` |
| `frontend/src/verify/offline/`, `frontend/public/` | Service worker, limited check, manifest and icons |
| `frontend/nginx.conf`, `frontend/nginx-phone.conf`, `frontend/nginx-shared.conf` | Web servers for the computer and for phones |
| `compose.yaml`, `app.sh` | Service `web-phone` and `up --phone ADDRESS` |
| `frontend/e2e/consumer.spec.ts` | The buyer's path on the running system |

---

### Task 1: Record one use of a code

**Files:** Create migration `0007_consumer_checks.py`, `backend/app/models/consumer.py`; modify `services/effects.py`, `services/ledger.py`, `services/users.py`, `reconcile.py`, `migrate.py`; tests `test_schema.py`, `test_migrate.py`, `test_effects.py`, `test_reconcile.py`

**Interfaces:**
- `redemptions`: `id` uuid (primary key, equal to the ID of its row in `blockchain_transactions`), `unit_id` (unique, foreign key), `device_hash` char(64), `redeemed_at`.
- `scan_records`: as in design section 9, plus `reference` varchar(8), unique. `stage` is `SCAN` or `REDEEM`; `code_result` is `NONE`, `RIGHT` or `WRONG`; `result` is a result code of this plan or `READY`.
- `GRANTS`: `redemptions` SELECT, INSERT, DELETE; `scan_records` SELECT, INSERT.
- `effects.REDEEM = "RedeemUnit"`. Committed: `status_cache` becomes `REDEEMED`. Failed: the row in `redemptions` with this ID is removed.
- `CurrentUser.id` becomes `uuid.UUID | None`. `service_actor(session) -> CurrentUser` gives the regulator's organisation without a user. `ledger.submit()` then signs the gateway token with the subject `service:verify` and writes the audit entry without a user.
- Reconciliation proof for `RedeemUnit`, from `VerifyMedicine`: `REDEEMED` shows the change, `SOLD` shows that there was none.

- [ ] **Step 1: Write failing tests.** Two redemptions for one unit are refused by the database; the application role cannot change or delete a scan record; each effect as above, and a pending unit is released by both; reconcile settles a pending redemption as `COMMITTED` (`REDEEMED` on the ledger), as `FAILED` (`SOLD` at the regulator's and one other peer), and leaves it `PENDING` when only one peer answers.
- [ ] **Step 2: Implement**, with a migration that can also be undone.
- [ ] **Step 3: Run** `bash app.sh test`. Expected: all pass. **Commit** `feat: record the one use of a scratch code`.

### Task 2: Check a label

**Files:** Create `backend/app/core/labels.py`, `services/verification.py`, `schemas/verify.py`, `api/verify.py`; modify `services/units.py`, `main.py`; tests `test_labels.py`, `test_verify.py`

**Interfaces:**
- `labels.read(text: str) -> Label | None` for `<payload>.<signature>` of at most 1,000 characters: keys exactly `b e m o u v`, `v` is the number 1, all others text. `labels.signed_by(text, public_key_pem) -> bool`. Tested with `docs/label-vectors.json`.
- `verification.label_key(session, gateway, msp_id) -> str | None`: the key from `GetOrganisation`, only for an organisation with the role `MANUFACTURER` in PostgreSQL. A key that was found is remembered; "no key" is not.
- `units.record_matches(...)`: taken out of `unit_history()` and used by both, covering the unit's hash, its batch and the batch's hash.
- `POST /api/v1/verify/scan`, body `{label, device}`, no cookie and no CSRF header. Answer 200 `CheckOut`: `result`, `pack` or null (`brandName`, `genericName`, `strength`, `dosageForm`, `batchNo`, `manufactureDate`, `expiryDate`, `manufacturer`), `expired`, `recallRequested`, `reference` or null, `checkedAt`, `firstUsedAt` or null.
- Results here: `NOT_REGISTERED`, `RECORD_MISMATCH`, `RECALLED`, or `READY` to ask for the code. The printed batch number, expiry and medicine code must also equal the record; otherwise `RECORD_MISMATCH`.
- An unreachable ledger gives 503 `LEDGER_UNAVAILABLE`, never a result.
- "Expired" compares with today's date in UTC, as the contract does. The expiry date itself is still valid.

- [ ] **Step 1: Write failing tests.** Each result; precedence (a recalled pack with a changed record gives `RECORD_MISMATCH`); a changed signature, an unknown organisation and a distributor's MSP ID give `NOT_REGISTERED` without any gateway call; a signed label of an unknown unit is stored with `unit_id` empty; `NOT_FOUND` from the ledger for a unit we know gives `NOT_REGISTERED`; a changed brand name in PostgreSQL gives `RECORD_MISMATCH`; the answer for `SOLD` and for `REDEEMED` is the same; no log line holds the device secret; text that is not base64url, not JSON or too long is answered without an error 500.
- [ ] **Step 2: Implement.** Update `frontend/openapi.json` and the generated types.
- [ ] **Step 3: Run** `bash app.sh test` and `npm run check`. Expected: all pass. **Commit** `feat: let anyone check the label of a pack`.

### Task 3: Use the scratch code once

**Files:** Modify `services/verification.py`, `schemas/verify.py`, `api/verify.py`; tests `test_verify.py`, `test/app.test.sh`

**Interfaces:**
- `POST /api/v1/verify/redeem`, body `{label, device, code}`, header `Idempotency-Key`. Answer 200 or 202 `CheckOut`; 202 only with `WAITING`. The code must have 10 characters of the alphabet after normalisation; otherwise 422, which does not count as an attempt.
- The stored key is derived from the device hash and the header, so that no caller can meet another's key.
- Order: everything from Task 2; then the limit of change 6, counted in `scan_records`; then the verifier, compared in constant time; then the state on the ledger.
- State on the ledger after the right code:

| State | Condition | Result |
|---|---|---|
| Not `SOLD` or `REDEEMED` | | `NO_SALE` |
| `REDEEMED` | device hash equals that of `redemptions`, whether its transaction is settled or not | `ALREADY_CHECKED`, or `PASSED` for a repeat of the first request's key |
| `REDEEMED` | otherwise | `ALREADY_USED` |
| `SOLD` | the unit has an unsettled change | `WAITING` |
| `SOLD` | otherwise | submit `RedeemUnit`: `PASSED`, or `WAITING` when the outcome is unknown |

- If the contract refuses with `ALREADY_REDEEMED`, `NOT_SOLD`, `RECALLED` or `CONFLICT`, the ledger is read once more and the table applies again. Any other failure is returned as in Phase 4a.
- After the ledger has accepted the code, a failure to store the scan record must not change the answer; it is logged.

- [ ] **Step 1: Write failing tests.** Every row of the table; both orders of two simultaneous requests; the connection lost after the commit, then the same key and then a new key from the same device; the tenth and eleventh wrong code, and the right code during the wait; ten wrong codes for one pack do not affect another; a right code before the sale can be used after the sale; an expired pack passes with `expired: true`; a recalled one is refused and its code stays unused; the code appears in no table and no log.
- [ ] **Step 2: Implement.**
- [ ] **Step 3: Extend `test/app.test.sh`** with a sale, a check from one device, and a second from another, on the real ledger.
- [ ] **Step 4: Run** `bash app.sh test`, then `test/app.test.sh` alone. Expected: all pass. **Commit** `feat: accept a scratch code once and report a second use`.

### Task 4: The consumer page

**Files:** Create `frontend/verify.html`, `src/verify/{main,VerifyApp,Scanner,CodeForm,Result,Pack}.tsx`, `src/verify/{texts,device,label}.ts` and their tests; modify `vite.config.ts`, `App.tsx`, `nginx.conf`, `package.json`; delete `src/VerifyPage.tsx`

**Interfaces:**
- Vite builds two pages, `index.html` and `verify.html`. nginx serves the second for `/verify` and `/verify/`, on the address that printed labels already name.
- `labelFrom(text: string): string | null`: the part after `#` of any address, or the bare text, if it has the form of a label.
- `device(): {secret: string; kept: boolean}`, stored under `medishield-device`.
- `Scanner`: rear camera, at most five pictures a second, longer side reduced to 800 px. The camera stops when a label is found, when the user leaves and when the page is hidden.
- Uses `api()` and `useWrite()` of Phase 4b, so that a lost answer repeats the same key.
- A new label in the address of an open page (`hashchange`) starts a new check.

- [ ] **Step 1: Write failing component tests.** Each result with title, icon and advice from `texts.ts`; the expiry and recall notes; the camera refused, missing and busy; storage refused; typing `abcde fghjk` is sent as the same code as `ABCDE-FGHJK`; a letter that is not in the alphabet is named; a double click sends one request; a lost answer shows "Not confirmed yet" and "Ask again"; 503 and 429 in plain words; a scanned web address without a label opens nothing; focus moves to each new screen's heading; no file of the staff pages is loaded by `verify.html`.
- [ ] **Step 2: Implement.** Permissions-Policy depends on the request's path.
- [ ] **Step 3: Look at every screen** at 375, 768 and 1440 px.
- [ ] **Step 4: Run** `npm run check && npm test`. Expected: all pass. **Commit** `feat: add the page where a buyer checks a pack`.

### Task 5: Reach the page from a phone

**Files:** Create `frontend/nginx-phone.conf`, `frontend/nginx-shared.conf`; modify `frontend/Dockerfile`, `frontend/nginx.conf`, `compose.yaml`, `app.sh`; test `test/app.test.sh`

**Interfaces:**
- `bash app.sh up --phone 192.168.1.20` accepts one private IPv4 address and may be combined with `--no-build`. It sets `VERIFY_URL=https://192.168.1.20:5174/verify` for new labels, starts `web-phone`, and prints the address and the SHA-256 fingerprint of the authority's certificate.
- `up` without `--phone` removes the container `web-phone` and returns to the address on this computer.
- `secrets/phone-ca.pem`, `phone-cert.pem` and `phone-private.pem` are made for that address. They are made again when the address changes, when a file is missing or when under 30 days remain. The authority's private key exists only while the certificate is signed, in a temporary folder with mode 700 that is always removed.
- `web-phone` has the same restrictions as `web`, port `0.0.0.0:5174`, and serves only `/verify`, its built files and `/api/v1/verify/`, plus the authority's certificate at `/medishield-ca.crt`. Every other path is 404.
- Both servers allow each address 5 requests a second to `/api/v1/verify/`, with bursts of 20, and answer 429 above that.

- [ ] **Step 1: Write failing checks in `test/app.test.sh`.** Through port 5174: a check works; `/`, `/api/v1/auth/login` and `/api/v1/health` are 404; the certificate names the address and is accepted with `phone-ca.pem`; no key of the authority is left; a public address, a name and a malformed address are refused before anything changes; a burst gets 429 and the staff API still answers; after a plain `up` port 5174 is closed; the existing web certificate is unchanged.
- [ ] **Step 2: Implement.**
- [ ] **Step 3: Run** `test/app.test.sh` alone. Expected: all pass. **Commit** `feat: open the check, and only that, to phones on the same network`.

### Task 6: Limited offline check

May be dropped without changing any other task.

**Files:** Create `src/verify/offline/{sw,bundle,LimitedResult}`, `frontend/public/{manifest.webmanifest,icon-192.png,icon-512.png}`; modify `api/verify.py`, `services/verification.py`, `vite.config.ts`; tests beside them

**Interfaces:**
- `GET /api/v1/verify/offline-bundle`: `{generatedAt, manufacturers: [{mspId, name, labelPublicKey}], recalledBatches: [{mspId, medicineCode, batchNo}]}`.
- `/verify-sw.js` with the scope `/verify`. The build writes the list of the page's files and a version into it. It keeps those files and the last bundle, and nothing else; it never touches a POST.
- Used only when a request got no answer. Title: "Limited check, not current", with the date of the stored list. Lines: label signed by a known manufacturer; printed expiry, by this phone's clock; not on, or on, the stored recall list. It says that a copied label cannot be noticed and that the code was not checked.

- [ ] **Step 1: Write failing tests.** Signature right, wrong and from an unknown manufacturer; expired; recalled on the stored list; no stored list; no field for the code; an old version's cache is removed; the staff pages have no service worker.
- [ ] **Step 2: Implement.**
- [ ] **Step 3: Run** `bash app.sh test` and `npm run check && npm test`. Expected: all pass. **Commit** `feat: add a limited check without a connection`.

### Task 7: The whole path, documentation and the phone

**Files:** Create `frontend/e2e/consumer.spec.ts`; modify `frontend/e2e/access.spec.ts`, `frontend/playwright.config.ts`, `README.md`, the design

- [ ] **Step 1: Write the browser tests** on the running system: a pack is made, shipped and sold on screen; its label is read by a simulated camera; the code passes once; the same browser gets `ALREADY_CHECKED`; a second browser context gets `ALREADY_USED`; the pack history shows `REDEEMED`; a recalled pack is refused; offline after one visit, the limited result appears; axe and page widths on every screen; the path once by keyboard. The camera picture is a `.y4m` file given with `--use-file-for-fake-video-capture`; the offline test alone starts Chromium with `--ignore-certificate-errors`, without which no service worker is registered. Each test is seen failing once for a rule broken on purpose. No scratch code appears in a failure message.
- [ ] **Step 2: Update `README.md`:** checking a pack on the computer; finding the computer's address on Windows; `up --phone`; the Windows firewall; accepting the warning or installing the certificate, comparing its fingerprint and **removing it after the demonstration**; what each result means; limits. Steps that were not tried on Windows, Android or iOS are marked so.
- [ ] **Step 3: Update the design:** status, the ten changes, sections 6, 9, 10, 11, 13 and 15.
- [ ] **Step 4: Run the exit test.** Expected: every command succeeds.

```bash
bash network/network.sh up
(cd gateway && npm ci && npm test)
(cd frontend && npm ci && npm run check && npm test)
bash app.sh test
bash app.sh up && bash test/app.test.sh
bash app.sh test-ui
```

- [ ] **Step 5: Commit** `feat: follow one pack to the buyer's check`.
- [ ] **Step 6: The project owner's test, with a real phone and a printed label.** The phone passes the pack once; a second phone or a private window gets "Code already used". Phase 5 is complete only after this. Until then the documents say that it was not tested on a phone.

## Known limits to report

- The check covers the label and its history. Nobody can tell from it what is inside a pack.
- If a copy is checked before the genuine pack, the genuine buyer receives the warning. A copy that nobody checks is not noticed.
- A forged label can lead to a look-alike website that shows any result. Buyers should compare the address, or start from the page itself and use its scanner.
- Whoever has a pack's QR code can block its codes for an hour with ten wrong entries.
- The device is recognised only while the browser keeps its data. After clearing it, or in another browser, the buyer sees "Code already used".
- A `WAITING` result that does not resolve by itself is settled by `app.sh reconcile`.
- Behind Docker, all phones can appear to the web server as one address and then share one request limit.
- The recall list used offline is as old as the last visit.
- The phone must be on the same network as the computer, and some public networks keep devices apart.
