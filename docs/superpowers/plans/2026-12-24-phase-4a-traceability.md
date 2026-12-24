# Phase 4a: Traceability Services Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Through the API, one pack receives a unique identity and a signed label, moves from the manufacturer to the distributor to the pharmacy, and is sold once; a recall stops the packs of its batch.

**Architecture:** The FastAPI service gains units, labels, shipments, sales, recalls, stock and history, all written through the Phase 3 write path. That path is extended so that each contract function has one definition of what a committed or refused outcome changes in PostgreSQL, used by both the request and the reconcile command. Labels are signed inside the manufacturer's gateway, which alone holds the label private key. The contract does not change.

**Tech Stack:** As in Phase 3. No new package.

**Spec:** `docs/superpowers/specs/2026-12-23-medishield-design.md` (sections 7 to 10 and 15)

## Scope

Design section 15 puts the services and the dashboards in one Phase 4. They are two subsystems, so each has its own plan:

- **4a, this plan:** gateway, database and API. Exit test: one pack moves from manufacturer to sold, through the API, on the real network.
- **4b, next plan:** the React dashboards and the printable label sheet with QR images. Its exit test repeats the same path on screen.

Not in either: consumer scan and redemption (Phase 5), alerts (Phase 6).

## Changes to the approved design

These need the project owner's agreement. Task 7 records them in design section 16.

| # | Change | Reason |
|---|---|---|
| 1 | Phase 4 is split into 4a and 4b | Each part can be tested and approved alone |
| 2 | The manufacturer's gateway signs labels. The API never holds the label key. | The design requires each organisation to control its own keys |
| 3 | The QR payload also names the manufacturer's MSP ID and a format version | A checker must know which public key to use |
| 4 | The API sends gateways a separate token: audience `medishield-gateway`, two minutes, no `csrf` | A compromised gateway can then no longer use a user's session at the API (design section 4.1) |
| 5 | No `POST /batches/{id}/labels`. `POST /batches/{id}/units` returns the labels, 1 to 100 packs per request. | The design already says that both are one operation; one request is one transaction |
| 6 | New table `unit_groups`; new column `pending_tx_id` on `medicine_units` and `medicine_batches` | One transaction registers many units. A pack or batch with an unsettled change accepts no further change, so reconciliation can prove each outcome |
| 7 | New table `pepper_versions`, which holds a check value and never the pepper | With a wrong pepper file, every genuine scratch code would fail without explanation |
| 8 | `POST /shipments/{id}/cancel` is added; `shipments` and `recalls` gain `decision_reason` | The contract already has `CancelShipment` and stores hashes of these reasons |
| 9 | Distributors and pharmacies can read approved recalls | They hold the packs and must be able to act |
| 10 | Unit history states whether the PostgreSQL record still matches the ledger | Closes the Phase 3 limitation that only a test script makes this comparison |

## Global Constraints

- All Global Constraints of `docs/superpowers/plans/2026-12-23-phase-3-backend.md` still apply, except that gateways now receive the token of change 4.
- No request field names the acting organisation. The API's cached owner and status never authorise an action; the contract decides.
- A scratch code exists in plain text only in the one response that creates it. It never enters the database, the ledger, a log, an audit entry or an error. That response carries `Cache-Control: no-store`.
- The pepper and the label private key are files in `secrets/`, mode 600, never replaced once made. Only the API container reads the pepper; only `gateway-manufacturer` reads the label key.
- Unit ID: 16 bytes from Python `secrets`, Base32 without padding (26 characters).
- Scratch code: 10 characters from `23456789ABCDEFGHJKLMNPQRSTUVWXYZ`, printed `XXXXX-XXXXX`. Normalised by removing spaces and hyphens and converting to upper case.
- Verifier: HMAC-SHA-256(pepper, `<unit ID>:<normalised code>` in UTF-8), 32 bytes.
- Unit hash: `integrity_hash` over exactly `unitId`, `medicineCode`, `batchNo`, `manufactureDate`, `expiryDate`, `scratchVerifier` (lower-case hex).
- Reason hash: `integrity_hash` over `shipmentId` and `reason`, or `recallId` and `reason`. A reason is 1 to 500 characters.
- QR text: `<VERIFY_URL>#<base64url(payload)>.<base64url(signature)>`, no padding. The payload is canonical JSON with the keys `b` (batch number), `e` (expiry, YYYY-MM-DD), `m` (medicine code), `o` (MSP ID), `u` (unit ID) and `v` (the number 1). The signature is ECDSA P-256 with SHA-256 over the payload bytes, in the 64-byte `r||s` form that browsers verify.
- Every ledger write needs an `Idempotency-Key`: 201 or 200 `COMMITTED`, 202 `PENDING`, a recorded failure is repeated, and a new attempt needs a new key.
- A ledger write is never sent twice, and an unknown outcome is never reported as a failure.
- Every foreign key is indexed. Each new table has its line in `GRANTS` (`backend/app/migrate.py`).
- No document claims that a label, a signature or the ledger proves a physical medicine genuine.

## Review Focus

1. The answer to a unit registration is lost, and the user repeats the key. Expected: the same units, `labels: null` and a clear message; never new codes for registered units. (Task 3)
2. Two people act on one pack at once, such as two sales, or accept against cancel. Expected: exactly one takes effect and the other receives a clear 409. (Tasks 2, 4, 5)
3. An outcome is unknown and the pack is used again at once. Expected: 409 `CHANGE_PENDING` until reconciliation settles it; stock never shows a state that the ledger does not have. (Tasks 2, 4)
4. A batch is recalled while its packs are on the way. Expected: accepting gives `RECALLED`; rejecting and cancelling still work, so no pack is stuck. (Tasks 4, 6)
5. The pepper or label key file is lost or replaced. Expected: a clear refusal at start, or when labels are requested; never labels that cannot be verified. (Tasks 1, 3, 7)

## File Structure

| File | Responsibility |
|---|---|
| `gateway/src/labels.ts` | Build and sign label payloads for this organisation |
| `gateway/src/{token,server,config,main}.ts` | New audience, label routes, optional label key file |
| `backend/app/services/effects.py` | For each contract function: what a committed or refused outcome changes in PostgreSQL |
| `backend/app/services/ledger.py` | Write path; takes and releases `pending_tx_id` |
| `backend/app/reconcile.py` | For each contract function: what the ledger must show |
| `backend/app/core/codes.py` | Unit IDs, scratch codes, verifiers, pepper check |
| `backend/app/label_key.py` | Records the label public key on the ledger, once |
| `backend/app/models/{units,trade,recalls}.py` | New tables |
| `backend/app/services/{units,shipments,sales,recalls}.py` | Business rules |
| `backend/app/api/{units,shipments,sales,recalls}.py`, `app/schemas/` likewise | Routes and shapes |
| `backend/alembic/versions/0002` to `0006` | One migration in each of Tasks 2 to 6 |
| `docs/hash-vectors.json`, `docs/label-vectors.json` | Shared vectors for hashes, and for payload and verification |

---

### Task 1: Gateway token and label signing

**Files:** Create `gateway/src/labels.ts`, `gateway/test/labels.test.ts`, `docs/label-vectors.json`; modify `gateway/src/{token,server,config,main}.ts`, `backend/app/core/security.py`, `backend/app/services/{gateway,ledger}.py`, `backend/app/reconcile.py`, `test/app.test.sh`

**Interfaces:**
- Consumes: `createVerifier`, `createLedger` (gateway); `create_service_token` (backend).
- Produces:
  - `create_gateway_token(user_id: str, msp_id: str, role: str) -> str`, also used by reconcile with `service:reconcile`. Claims `iss`, `aud`, `sub`, `org`, `role`, `iat`, `exp`, `jti`.
  - `GET /labels/key` returns `{"publicKey": "<PEM>"}`.
  - `POST /labels/sign` takes `{"labels": [{"unitId", "medicineCode", "batchNo", "expiryDate"}]}` (1 to 100) and returns `{"signed": ["<payload>.<signature>"]}` in the same order.
  - `GatewayClient.sign_labels(msp_id, token, labels: list[dict]) -> list[str]` and `GatewayClient.label_key(msp_id, token) -> str`. No signature affects the ledger, so any failure here is `LedgerUnavailable` or a refusal, never `CommitUnknown`.

- [ ] **Step 1: Write failing tests.** Gateway: a session token (audience `medishield`) gives 401; a gateway token works. Backend: every API route refuses a gateway token; `CurrentUser` no longer passes the session token on; a captured gateway request contains neither the session token nor the `csrf` value.
- [ ] **Step 2: Implement the separate token.** Update the tokens made in `test/app.test.sh`.
- [ ] **Step 3: Write failing tests for signing.** The payload has exactly the six keys in canonical form; `o` is the gateway's own MSP ID and cannot be sent; the signature verifies with WebCrypto (`crypto.subtle.verify`), as a browser will do it; one changed byte fails; a role other than `MANUFACTURER` gives 403; 0 or 101 labels, an unknown field or a wrong type gives 400; a gateway without a key file gives 409 `NO_LABEL_KEY`; a key that differs from the ledger's `labelPublicKey` gives 409 `LABEL_KEY_MISMATCH` and signs nothing.
- [ ] **Step 4: Implement `labels.ts`** with `node:crypto`. The comparison with the ledger is remembered only after it has succeeded.
- [ ] **Step 5: Record `docs/label-vectors.json`:** three payloads (one with a Devanagari batch number), each with a public key, a valid signature and an invalid one. The key pair is made for this file and its private half is not kept.
- [ ] **Step 6: Run** `npm test` in `gateway/` and `bash app.sh test`. Expected: all pass. **Commit** `feat: sign labels in the manufacturer's gateway and give gateways their own token`.

---

### Task 2: One definition of each outcome

**Files:** Create `backend/app/services/effects.py`, `backend/alembic/versions/0002_pending_changes.py`, `backend/tests/test_effects.py`; modify `backend/app/services/ledger.py`, `backend/app/models/{catalogue,ledger}.py`, `backend/app/reconcile.py`, `README.md`, `network/scripts/check-node.sh`, `e2e/package.json`, `test/app.test.sh`

**Migration 0002:** `medicine_batches.pending_tx_id` (null, foreign key to `blockchain_transactions.id`) and an index on `blockchain_transactions.entity_id`.

**Interfaces:**
- Produces:
  - `submit(...)` now calls `prepare(row_id)`, so that business rows can name their transaction. `Outcome` gains `replayed: bool`, true whenever the answer comes from a stored row.
  - `known(session, actor, *, key, operation, request) -> Outcome | None` answers a key that is already stored, without sending anything.
  - `Effect(on_committed, on_failed)`, both `(session, row: BlockchainTransaction) -> None`, and `EFFECTS: dict[str, Effect]`. `settle` calls one of them in the same database transaction as the change from `PENDING`. A function without an entry cannot be submitted.
  - `take(session, table, ids, row_id) -> None` sets `pending_tx_id` where it is null, in ID order, and raises 409 `CHANGE_PENDING` unless every row was taken. `settle` releases them. Tasks 3 to 6 use it inside `prepare`.
  - `Evidence(operation, args, happened, absent)` and `PROOFS: dict[str, Callable[..., Evidence]]` for reconcile.

**Reconcile rule for every function except approve and suspend, which keep theirs:** ask all four gateways. Any answer that shows the change gives `COMMITTED`. Contradicting data is reported and nothing changes. `FAILED` needs the regulator and at least one other organisation to show that it did not happen. Otherwise the row stays `PENDING`.

- [ ] **Step 1: Write failing tests:** each `Effect` runs once, whether the request or reconcile settles the row, also when both try at once; an exception inside an effect leaves the row `PENDING` and all data unchanged; two simultaneous `take` calls on overlapping sets give one success and one 409, without deadlock; a refused `take` records no transaction row, so its key stays free.
- [ ] **Step 2: Move batches to `EFFECTS` and `PROOFS`.** All existing batch and reconcile tests pass unchanged, except where the number of gateways asked is asserted.
- [ ] **Step 3: Settle the Phase 3 leftovers,** a test first where behaviour changes:
  - reconcile of an approval treats an `OPERATOR_CHECK_NEEDED` row as unsettled
  - a failed `mark_for_operator` no longer lets a repeated key suggest a new one
  - the README names `DATABASE_UNAVAILABLE`, after which the same key is correct
  - `check-node.sh` and `e2e/package.json` require Node 22.13
  - the cleanup in `test/app.test.sh` deletes only rows whose audit entry names this run's own user
- [ ] **Step 4: Run** `bash app.sh test`. Expected: all pass. **Commit** `refactor: define each ledger outcome once for requests and reconciliation`.

---

### Task 3: Units, scratch codes and labels

**Files:** Create `backend/app/core/codes.py`, `backend/app/models/units.py`, `backend/app/{schemas,services,api}/units.py`, `backend/alembic/versions/0003_units.py`, tests; modify `core/{config,hashing}.py`, `effects.py`, `reconcile.py`, `migrate.py`, `docs/hash-vectors.json`

**Tables:** `unit_groups` (id, batch_id, created_by, size smallint, created_at). `medicine_units` as in design section 9, plus `group_id` and `pending_tx_id`. `scratch_verifiers` (unit_id PK and FK, verifier bytea, key_version FK). `pepper_versions` (version smallint PK, check_value bytea). New units are saved with `pending_tx_id` set, so they cannot be shipped before their registration is settled.

**Interfaces:**
- Consumes: `sign_labels`, `known`, `submit`, `EFFECTS`, `PROOFS`.
- Produces: `new_unit_code() -> str`, `new_scratch_code() -> str`, `normalise(code: str) -> str`, `verifier(pepper: bytes, unit_code: str, code: str) -> bytes`, `unit_hash(unit, batch, medicine, verifier) -> str`; settings `PEPPER_PATH` and `VERIFY_URL` (default `https://localhost:5173/verify`).
- `POST /batches/{id}/units` takes `{"count": 1..100}` and returns `{group_id, status, tx_id, unit_codes, labels}`, where `labels` is a list of `{unit_code, qr_text, scratch_code}` or null.

**Order of work in one request:** answer a known key; make the codes; have them signed with no database transaction open; save group, units, verifiers and the `PENDING` row together; submit; settle; answer. If the outcome is `replayed`, another request with this key was first: the new codes are thrown away, and the stored group is returned with `labels` null.

- [ ] **Step 1: Write failing tests for `codes.py`:** lengths and alphabet; normalising `abcde-23456` and `ABCDE 23456` gives one value; the verifier matches a fixed vector and changes with the unit ID; a pepper file that is missing, shorter than 32 bytes, or different from the stored check value stops the API at start with the setting's name and no value.
- [ ] **Step 2: Write failing tests for the route:**
  - 201: PostgreSQL holds exactly `count` units, each verifier matches its returned code, and the gateway received the same IDs and hashes
  - 202: the labels are returned, marked by status `PENDING`
  - repeated key: the same `unit_codes`, `labels` null, no gateway call
  - two requests with one key at the same moment: one group exists, one answer has its labels, and the other has `labels` null
  - refused by the contract (`RECALLED`, `EXPIRED`): group, units and verifiers are gone, and the `FAILED` row stays
  - signing fails: nothing is recorded, and the same key works afterwards
  - a batch that is not `COMMITTED` gives 409 `BATCH_NOT_READY`; another manufacturer's gives 404; another role gives 403
  - no scratch code appears in any table, log line or audit entry
- [ ] **Step 3: Implement.** Proof for reconcile: `VerifyMedicine` of one unit of the group, with its hash compared. One is enough, because the transaction registers all units or none.
- [ ] **Step 4: Run** `bash app.sh test` and `alembic check`. Expected: all pass, no difference. **Commit** `feat: register units and return their labels once`.

---

### Task 4: Shipments

**Files:** Create `backend/app/models/trade.py`, `backend/app/{schemas,services,api}/shipments.py`, `backend/alembic/versions/0004_shipments.py`, tests; modify `effects.py`, `reconcile.py`, `migrate.py`

**Tables:** `shipments` and `shipment_items` as in design section 9, plus `shipments.decision_reason`.

**Interfaces:**
- `POST /shipments` `{to_msp, unit_codes: 1..100, note?}`; `POST /shipments/{id}/accept`; `/reject` and `/cancel` `{reason}`; `GET /shipments?direction=in|out&status=`; `GET /shipments/{id}` with its unit codes. Each result has `status` and `pending: bool`.
- Read access: sender, receiver and regulator. For anyone else a shipment does not exist (404).

| Function | On `COMMITTED` | On `FAILED` | Proof: happened / did not |
|---|---|---|---|
| `TransferMedicine` | units `IN_TRANSIT` | shipment and items removed | `GetShipment` found / `NOT_FOUND` |
| `AcceptShipment` | owner is the receiver, `AT_DISTRIBUTOR` or `AT_PHARMACY`; shipment `ACCEPTED` | nothing else | status `ACCEPTED` / any other |
| `RejectShipment`, `CancelShipment` | units return to the sender's state; shipment `REJECTED` or `CANCELLED` | `decision_reason` cleared | that status and the same `reasonHash` / any other |

Every row of this table also takes the units' `pending_tx_id` before the call and releases it afterwards.

- [ ] **Step 1: Write failing tests:** each table row, through the request and through reconcile; an unknown unit code gives 404 before any record; `NOT_OWNER`, `INVALID_ROUTE`, `RECALLED` and `ORG_NOT_APPROVED` pass through unchanged; accept and cancel at the same moment give one success and one 409; after a 202, a second change to the same pack gives `CHANGE_PENDING`; a third organisation gets 404; repeated unit codes give 400.
- [ ] **Step 2: Implement** with migration 0004.
- [ ] **Step 3: Run** `bash app.sh test`. Expected: all pass. **Commit** `feat: ship, accept, reject and cancel`.

---

### Task 5: Sales, stock and history

**Files:** Create `backend/app/{schemas,services,api}/sales.py`, `backend/alembic/versions/0005_sales.py`, tests; modify `models/trade.py`, `services/units.py`, `api/units.py`, `effects.py`, `reconcile.py`, `migrate.py`

**Interfaces:**
- `POST /sales` `{unit_code}` and `GET /sales`: pharmacy, own sales only. A sale takes the unit's `pending_tx_id`; a refused sale removes its `sales` row.
- `GET /units?batch_id=&status=`: own stock from the cached copy; the regulator sees all. Each unit has `pending` and `synced_at`.
- `GET /units/{code}/history`: current owner or regulator, else 404. Returns the ledger's entries, oldest first, and `record_matches`: true, false or null (ledger data incomplete). It recalculates the unit hash and the batch hash from PostgreSQL and compares both with the ledger.

- [ ] **Step 1: Write failing tests:** a sale sets the cache to `SOLD`; a second sale gives `ALREADY_SOLD`; two sales at once give one sale; `EXPIRED`, `RECALLED` and `NOT_OWNER` pass through and leave no `sales` row; reconcile takes `SOLD` or `REDEEMED` as proof, and `AT_PHARMACY` as proof that it did not happen; editing `brand_name`, `batch_no` or a verifier in PostgreSQL gives `record_matches: false`; no response contains a verifier; ledger down gives 503 for history while `GET /units` still works.
- [ ] **Step 2: Implement** with migration 0005.
- [ ] **Step 3: Run** `bash app.sh test`. Expected: all pass. **Commit** `feat: record sales and show stock and pack history`.

---

### Task 6: Recalls

**Files:** Create `backend/app/models/recalls.py`, `backend/app/{schemas,services,api}/recalls.py`, `backend/alembic/versions/0006_recalls.py`, tests; modify `effects.py`, `reconcile.py`, `migrate.py`

**Interfaces:**
- `POST /recalls` `{batch_id, reason}`: the batch's manufacturer or the regulator. `POST /recalls/{id}/approve` and `/reject` `{reason}`: regulator.
- `GET /recalls`: the regulator sees all, a manufacturer those of its own batches, distributors and pharmacies approved ones only.
- Each write takes the batch's `pending_tx_id`. Proofs come from `GetRecall`: found or `NOT_FOUND` for a request, the final status for a decision, always with the reason's hash.

- [ ] **Step 1: Write failing tests:** request, approve and reject through the request and through reconcile; a refused request leaves no `recalls` row; a rejected recall can be followed by a new one; approve and reject at the same moment give one success; another manufacturer gets 404; distributors see no open or rejected recall; after approval, shipping, accepting and selling give `RECALLED`, while reject and cancel work.
- [ ] **Step 2: Implement** with migration 0006.
- [ ] **Step 3: Run** `bash app.sh test`. Expected: all pass. **Commit** `feat: request and decide recalls`.

---

### Task 7: Complete system and exit test

**Files:** Create `backend/app/label_key.py` and its test; modify `app.sh`, `compose.yaml`, `.env.example`, `test/app.test.sh`, `README.md`, the design

**Interfaces:**
- `app.sh up` makes `secrets/pepper`, `secrets/label-private.pem` and `secrets/label-public.pem` if missing. After the API is healthy it runs `python -m app.label_key`: no key on the ledger, record it; the same key, do nothing; another key, stop and ask for the original file. No user is signed in, so it uses a gateway token for `service:label-key` and writes an audit entry without a user. If the answer is unknown, it reads the ledger again before deciding. If the manufacturer is not approved, it warns and `up` continues. If `scratch_verifiers` has rows and the pepper is missing, `up` stops and asks for the file to be restored.

- [ ] **Step 1: Extend `test/app.test.sh` with failing checks through the API:**
  - the pack's path: 3 units made, shipped, accepted by the distributor, shipped on, accepted by the pharmacy, 1 sold; the ledger's history shows every step
  - a second sale gives `ALREADY_SOLD`
  - a pack is rejected and returns; a shipment is cancelled
  - a recalled batch cannot be accepted or sold; its shipment can be rejected
  - a direct edit in PostgreSQL gives `record_matches: false`, and the edit is undone
  - a QR text from the API verifies with the public key read from the ledger, and a changed one does not
  - reconcile settles an aged `PENDING` row of a unit registration, a shipment, a sale and a recall
  - only `gateway-manufacturer` can read the label key, and only the API the pepper
  - no scratch code, pepper, key or token is in any container's log
  - a second `up` changes no secret; an `up` from the Phase 3 database keeps its batches
- [ ] **Step 2: Implement** the scripts and `label_key.py`.
- [ ] **Step 3: Update `README.md`:** a walk through one pack's life with commands, a warning to keep the label file private and that it is shown once, new errors, limits, and measured results with the machine named.
- [ ] **Step 4: Update the design:** status line, the ten changes above, sections 4.1, 7, 9, 10 and 15.
- [ ] **Step 5: Run the exit test** from a clean state, then `test/app.test.sh` again straight after the network test. Expected: every command succeeds.

```bash
bash network/network.sh up && bash network/network.sh deploy
(cd gateway && npm ci && npm test)
bash app.sh test
bash app.sh up && bash app.sh seed && bash test/app.test.sh
bash network/test/network.test.sh && bash test/app.test.sh
```

- [ ] **Step 6: Commit** `feat: follow one pack from manufacturer to sale`.

## Known limits to report

- A label signature shows who issued the label. It can be photocopied, and it does not show that the medicine in the pack is genuine.
- A lost label file cannot be made again. Its units stay registered, and new units are needed.
- The API sees every scratch code while it makes a label. A compromised API could copy them, or ask the gateway to sign labels for units that do not exist.
- After a 202, the printed labels are valid only if reconciliation later reports `COMMITTED`.
- A pack with an unsettled change waits at least five minutes and until `app.sh reconcile` is run.
- Changes made outside the API, such as with the Fabric command line, do not update the stock list.
- The regulator can both request and approve a recall alone. The contract permits this.
- A pharmacy can fail to record a sale, or record a false one. The ledger shows who recorded it, not whether it is true.
