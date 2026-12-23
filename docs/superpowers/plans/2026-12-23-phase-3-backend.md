# Phase 3: Backend and Gateways Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A signed-in manufacturer user registers a medicine batch through the API and it is committed on Fabric, while a token from another organisation is refused by the manufacturer's gateway.

**Architecture:** One TypeScript gateway program runs four times, once per organisation, and each copy holds only its own organisation's key. A FastAPI service handles login, users, medicines, batches and organisation status, stores readable data in PostgreSQL, and calls the gateway of the user's organisation with the user's own token.

**Tech Stack:** Node.js 22, TypeScript 5.8.3, Express 5.3.0, jose 6.3.1, `@hyperledger/fabric-gateway` 1.13.0, `@grpc/grpc-js` 1.14.7; Python 3.12, FastAPI 0.168, SQLAlchemy 2.1, Alembic 1.20, Pydantic 2.14, psycopg 3.3, PyJWT 2.15, argon2-cffi 25.1, httpx 0.29, pytest 9.2; PostgreSQL 17; uv for Python and its lock file; Docker Compose.

**Spec:** `docs/superpowers/specs/2026-12-23-medishield-design.md` (sections 6, 7, 9, 10 and 12)

## Scope

Built here: login, users, organisation list with approve and suspend, medicines, batches, four gateways, reconciliation of batches and organisation status.

Not built here: units, labels, shipments, sales, recalls and dashboards (Phase 4); consumer checks (Phase 5); alerts (Phase 6). Their tables are added by a migration in the phase that uses them, so no table exists without code and tests. The gateway does expose every contract function now, because its list is the full contract interface.

## Changes to the approved design

These need the project owner's agreement. Task 6 records them in design section 16.

| # | Change | Reason |
|---|---|---|
| 1 | `users` gains `is_admin boolean`. Only an organisation's admin manages its users. | Without it, every user could create users |
| 2 | No `POST /organisations`. `network.sh deploy` already registers and approves all four. | The call could only ever return `ALREADY_EXISTS` |
| 3 | A batch the contract refuses is deleted from `medicine_batches`; the `FAILED` row in `blockchain_transactions` stays | Otherwise a refused batch number could never be used again |
| 4 | Python packages are locked in `uv.lock`, not `requirements.txt` | One tool also supplies Python 3.12, which Ubuntu 22.04 does not have |
| 5 | `blockchain_transactions` gains `request_hash char(64)` | Detects one idempotency key reused for a different request |
| 6 | The database, API and gateways have their own file, `compose.yaml` in the project root, started by `app.sh` | Fabric can stay up while the application is rebuilt |

## Global Constraints

- The gateway takes its organisation from its own configuration and the user's from a verified token. No request field names the acting organisation.
- Tokens: ES256 only; `iss` `medishield-api`; `aud` `medishield`; lifetime 15 minutes; claims `sub` (user ID), `org` (MSP ID), `role`, `admin`, `csrf`, `iat`, `exp`, `jti`.
- Only the API holds the token private key. Each gateway holds the public key and its own Fabric identity, both mounted read-only. Never mount `users/Admin`, `ca-admin` or `network/.env`.
- Gateways publish no port. Only gateways join the Docker network `medishield`; the API and PostgreSQL do not.
- The API is published on `127.0.0.1:8000` only.
- No password, token, key or database URL in Git, logs, audit entries or error responses.
- PostgreSQL holds the readable record and Fabric holds the hash. The ledger wins any disagreement.
- Primary keys are UUID unless design section 9 says otherwise; every foreign key is indexed; times are `timestamptz`.
- Error responses are `{"code": "...", "message": "..."}`. Contract codes pass through unchanged.
- Backend tests use real PostgreSQL, never SQLite, because constraints are part of what is tested.
- Application containers run as a non-root user where the host user is not root, with a read-only file system and all capabilities dropped.
- Commands run in Bash inside WSL2 as an ordinary user.

## Review Focus

1. The gateway times out after sending: the batch may or may not be on the ledger. Expected: status `PENDING`, never a false "failed". (Tasks 1 and 5)
2. A double click or a retry of the same request: one batch, one transaction. (Task 5)
3. A user is deactivated while signed in: the next API request is refused. (Task 4)
4. The same medicine name typed with different Unicode forms: one hash, not a false mismatch. (Task 3)
5. Fabric is stopped while the API runs: login and reading still work, and a write gives a clear 503. (Tasks 5 and 6)

## File Structure

| File | Responsibility |
|---|---|
| `gateway/src/config.ts` | Read and check environment settings |
| `gateway/src/token.ts` | Verify a user token for this organisation |
| `gateway/src/operations.ts` | The fixed table of contract functions |
| `gateway/src/fabric.ts` | Connection, submit, evaluate, error translation |
| `gateway/src/server.ts`, `main.ts` | HTTP routes; start and stop |
| `gateway/test/*.test.ts` | Tests with a fake Fabric client and real tokens |
| `backend/app/core/{config,db,security,hashing,errors}.py` | Settings, sessions, passwords and tokens, integrity hash, error format |
| `backend/app/models/`, `backend/app/schemas/` | SQLAlchemy tables; Pydantic request and response types |
| `backend/app/services/{gateway,ledger,users,catalogue}.py` | Gateway client; transaction rows; business rules |
| `backend/app/api/{deps,auth,users,organisations,medicines,batches}.py` | Current user, CSRF and role checks; route handlers |
| `backend/app/{main,seed,reconcile}.py` | Application; first accounts; pending rows |
| `backend/alembic/versions/0001_foundation.py` | First migration |
| `backend/tests/` | pytest, one file per route group plus hashing and security |
| `compose.yaml`, `app.sh` | Containers; commands `up`, `down`, `seed`, `reconcile`, `test`, `clean` |
| `test/app.test.sh` | Checks on the complete running system |

---

### Task 1: Gateway service

**Files:** Create `gateway/package.json`, `tsconfig.json`, `src/*`, `test/*`

**Interfaces:**
- Consumes: the contract functions in design section 8, on channel `medichannel`, chaincode `medishield`.
- Produces: `POST /operations/:name` with header `Authorization: Bearer <token>` and a JSON object of named arguments. Success is `200 {"result": <parsed JSON or null>, "txId": "<id>"}`; `txId` is null for reads. `GET /health` returns `200 {"mspId": "..."}` without a token.
- Produces: environment names `MSP_ID`, `PEER_ENDPOINT`, `PEER_HOST_ALIAS`, `TLS_ROOT_PATH`, `CERT_PATH`, `KEY_PATH`, `TOKEN_PUBLIC_KEY_PATH`, `PORT` (default 3000).

| Situation | HTTP | `code` |
|---|---|---|
| No token, bad signature, wrong algorithm, issuer or audience, expired | 401 | `INVALID_TOKEN` |
| Valid token of another organisation | 403 | `WRONG_ORGANISATION` |
| Operation not in the table | 404 | `UNKNOWN_OPERATION` |
| Missing, extra or wrongly typed argument; body over 100 kB | 400 | `INVALID_INPUT` |
| Contract error `CODE: text` | 403 for `UNAUTHORISED`, `ORG_NOT_APPROVED`, `NOT_OWNER`, `ROLE_NOT_ALLOWED`; 404 for `NOT_FOUND`; 400 for `INVALID_INPUT`, `INVALID_EXPIRY`, `GROUP_TOO_LARGE`; 409 for the rest | the contract's code |
| Commit failed with `MVCC_READ_CONFLICT` | 409 | `CONFLICT` |
| Failure before the transaction was sent to the orderer | 503 | `LEDGER_UNAVAILABLE` |
| Sent, but the commit status is unknown | 504, with `txId` | `COMMIT_UNKNOWN` |

- [ ] **Step 1: Write failing token tests**, with keys generated in the test: `accepts a valid token of this organisation`, `refuses another organisation's token` (403), `refuses an expired token`, `refuses alg none`, `refuses HS256 signed with the public key`, `refuses a wrong issuer or audience`, `refuses a token signed by another key` (each 401). In every refused case assert that the fake Fabric client received no call.
- [ ] **Step 2: Implement `verifyToken(token: string): Promise<Claims>`** with jose `jwtVerify`, `algorithms: ['ES256']`, and a comparison of `org` with `MSP_ID`.
- [ ] **Step 3: Write failing operation tests.** `exposes exactly the contract's functions`: compare the table with the `@Transaction` methods found in `chaincode/src/*.ts`, including whether each is a submit or an evaluate, so the two cannot drift apart. `passes arguments in contract order whatever the JSON order`. `refuses missing, extra and non-string arguments`. `accepts an array for unitsJson and unitIdsJson and sends it as JSON text`.
- [ ] **Step 4: Implement `OPERATIONS: Record<string, { contract: string; args: string[]; kind: 'submit' | 'evaluate' }>`** and argument checks. Look names up with `Object.hasOwn`, so `constructor` is not an operation.
- [ ] **Step 5: Write failing error tests**, one for each row of the table above, with errors built from the client library's own classes (`EndorseError`, `SubmitError`, `CommitStatusError`, `CommitError`). A test asserts that an unexpected error gives 500 `INTERNAL` with no internal text in the response.
- [ ] **Step 6: Implement `fabric.ts`.** Submit in separate steps (new proposal, endorse, submit, wait for status), so that a failure before and after sending can be told apart. Classify a `SubmitError` as `COMMIT_UNKNOWN`, because a lost reply does not prove that the orderer refused it. Deadlines are those in `e2e/src/connect.ts`. Read contract codes from `GatewayError.details`.
- [ ] **Step 7: Run** `cd gateway && npm ci && npm test`. Expected: all pass. **Commit** `feat: organisation gateway with a fixed operation list`.

### Task 2: Four gateway containers

**Files:** Create `gateway/Dockerfile`, `compose.yaml`, `app.sh`, `test/app.test.sh`; modify `.gitignore`

**Interfaces:**
- Consumes: Task 1; Docker network `medishield`; `network/organizations/<domain>/users/gateway/msp` and `msp/tlscacerts/ca.crt`; `network/orgs.sh`.
- Produces: services `gateway-regulator`, `gateway-manufacturer`, `gateway-distributor`, `gateway-pharmacy`, port 3000 on the internal Docker network `medishield-app`; `secrets/token-private.pem` and `secrets/token-public.pem` (mode 600, ignored by Git).

- [ ] **Step 1: Write the failing check** in `test/app.test.sh`. From a container on `medishield-app`, with a token made for `ManufacturerMSP` by the project's private key: `GetOrganisation` succeeds at `gateway-manufacturer` and gives `WRONG_ORGANISATION` at the other three. No gateway has a published port. Each gateway container can read exactly one organisation's key.
- [ ] **Step 2: Write `gateway/Dockerfile`** on `node:22-slim`: a build stage with `npm ci`, and a final stage with production packages only.
- [ ] **Step 3: Write `compose.yaml`** with a shared YAML anchor for the four gateways. `medishield` is external; `medishield-app` is `internal: true`. Containers use `user: "${APP_UID}:${APP_GID}"` so they can read key files of mode 600, plus `read_only: true`, `cap_drop: [ALL]` and `no-new-privileges`. The health check calls `/health`.
- [ ] **Step 4: Write `app.sh up` and `down`.** `up` stops with a clear message when the Fabric network or the contract is not running. It creates missing keys, never replaces existing ones, and returns when all health checks pass.
- [ ] **Step 5: Run** `bash app.sh up && bash test/app.test.sh`. Expected: `PASS`. **Commit** `feat: one gateway container per organisation`.

### Task 3: Backend foundation

**Files:** Create `backend/pyproject.toml`, `uv.lock`, `app/core/{config,db,hashing,errors}.py`, `app/models/*`, `app/main.py`, `alembic.ini`, `alembic/*`, `tests/{conftest,test_hashing,test_schema}.py`, `docs/hash-vectors.json`; modify `compose.yaml`

**Interfaces:**
- Produces: tables `roles`, `organisations`, `users` (with `is_admin`), `medicines`, `medicine_batches`, `blockchain_transactions` (with `request_hash char(64)`) and `audit_logs`, with the columns and constraints of design section 9.
- Produces: `integrity_hash(record: dict[str, str]) -> str` and `batch_hash(batch, medicine, manufacturer_msp) -> str`.
- Produces: `GET /api/v1/health`, returning 200 only when the database answers.
- Produces: pytest fixture `db`, a session on a real PostgreSQL that is rolled back after each test.

- [ ] **Step 1: Write failing hash tests.** `matches the shared vectors` reads `docs/hash-vectors.json`: at least three records, one with Devanagari text and one with quotes and a backslash, each with its canonical text and SHA-256 calculated by a separate tool and not by this function. `key order does not matter`. `composed and decomposed Unicode give one hash`. `refuses values that are not strings`.
- [ ] **Step 2: Implement `integrity_hash`:** Unicode NFC on every value, then `json.dumps(record, sort_keys=True, separators=(",", ":"), ensure_ascii=False)`, UTF-8, SHA-256, lower-case hex. `batch_hash` covers exactly: `batchId`, `manufacturerMsp`, `medicineCode`, `brandName`, `genericName`, `strength`, `dosageForm`, `batchNo`, `manufactureDate`, `expiryDate` (dates as `YYYY-MM-DD`).
- [ ] **Step 3: Write failing schema tests:** `expiry must follow manufacture`, `batch number is unique per medicine`, `medicine code is unique per manufacturer`, `email is unique whatever its letter case`, `idempotency key is unique`, `every foreign key has an index` (read from the PostgreSQL catalogue), `models and migration agree` (`alembic check`).
- [ ] **Step 4: Write the models and `0001_foundation.py`.** The migration inserts the four roles. `blockchain_transactions.status` is `PENDING`, `COMMITTED` or `FAILED`, by CHECK constraint. Emails are stored in lower case. Test both `upgrade` and `downgrade`.
- [ ] **Step 5: Add PostgreSQL to `compose.yaml`:** `postgres:17-alpine` on `medishield-app` with a named volume and a generated password, and a `test` profile database held in memory on `127.0.0.1:5433`.
- [ ] **Step 6: Run** `cd backend && uv sync --frozen && uv run pytest`. Expected: all pass. **Commit** `feat: backend foundation, first tables and integrity hash`.

### Task 4: Login and users

**Files:** Create `app/core/security.py`, `app/api/{deps,auth,users}.py`, `app/services/users.py`, `app/schemas/{auth,users}.py`, `app/seed.py`, `tests/{test_auth,test_users}.py`

**Interfaces:**
- Consumes: Task 3 models; the token claims in Global Constraints.
- Produces: `POST /auth/login`, `POST /auth/logout`, `GET /auth/me`, `GET /users`, `POST /users`, `PATCH /users/{id}` under `/api/v1`.
- Produces: `CurrentUser` (with `id`, `organisation_id`, `msp_id`, `role`, `is_admin`, `token`) and `require_role(*roles)`, both for use with FastAPI `Depends`.

- [ ] **Step 1: Write failing login tests.** `sets an HttpOnly, Secure, SameSite=Strict cookie and does not return the token in the body`; `wrong password and unknown email give the same answer`; `inactive user is refused`; `sixth attempt after five failures gives 429`; `password hash is Argon2id`; `logout clears the cookie`; `an expired token gives 401`.
- [ ] **Step 2: Implement login.** The cookie is `medishield_session`. The body is `{"user": {...}, "csrfToken": "..."}`, and `GET /auth/me` returns the same body so that a page reload works. An unknown email still runs one password check, so timing does not reveal which emails exist. Failures are counted in memory per address and email over 15 minutes; note in a comment that this suits one API process only.
- [ ] **Step 3: Write failing CSRF and session tests.** `a change without the X-CSRF-Token header is refused` (403 `CSRF_FAILED`), `a token from another session is refused`, `a GET needs no header`, `a deactivated user is refused on the next request`.
- [ ] **Step 4: Implement `deps.py`.** Every request loads the user from the database. Every method other than GET, HEAD and OPTIONS compares the header with the `csrf` claim in constant time. Login is the only exception.
- [ ] **Step 5: Write failing user tests.** `an admin sees and creates users only in their own organisation`; `an organisation ID in the request body is refused`; `a non-admin gets 403`; `another organisation's user gives 404`; `an admin cannot deactivate or demote themselves`; `a password under 12 characters is refused`; `each change writes an audit entry without the password`.
- [ ] **Step 6: Implement the user routes**, with Pydantic models set to `extra="forbid"`.
- [ ] **Step 7: Implement `app/seed.py`.** It creates the four organisations and one admin each (`admin@<organisation>.medishield.example`), with random passwords printed once to the terminal and never logged. A second run changes nothing. Test both runs.
- [ ] **Step 8: Run** `uv run pytest`. Expected: all pass. **Commit** `feat: login, CSRF protection and user management`.

### Task 5: Medicines, batches and organisation status

**Files:** Create `app/services/{gateway,ledger,catalogue}.py`, `app/api/{organisations,medicines,batches}.py`, `app/schemas/{organisations,catalogue}.py`, `app/reconcile.py`, `tests/{test_gateway_client,test_medicines,test_batches,test_organisations,test_reconcile}.py`

**Interfaces:**
- Consumes: the gateway interface in Task 1; `CurrentUser` and `require_role` in Task 4; `batch_hash` in Task 3.
- Produces: `GatewayClient.call(msp_id: str, token: str, operation: str, args: dict) -> GatewayResult`, which raises `LedgerRefused(code, message)`, `LedgerUnavailable` or `CommitUnknown(tx_id)`.
- Produces: `GET, POST /medicines`; `GET, POST /batches`; `GET /batches/{id}`; `GET /organisations`; `POST /organisations/{id}/approve` and `/suspend`; command `python -m app.reconcile`.

- [ ] **Step 1: Write failing client tests** with httpx's mock transport: each HTTP status in Task 1's table maps to the right exception. A connection refused is `LedgerUnavailable`; a read timeout is `CommitUnknown` with no transaction ID. The client never retries a submit.
- [ ] **Step 2: Implement `GatewayClient`**, with a 120 s read timeout, longer than the sum of the gateway's own deadlines. Hosts come from a fixed map of MSP ID to URL.
- [ ] **Step 3: Write failing medicine tests:** `manufacturer creates`, `other roles read but cannot create`, `the same code twice gives 409`.
- [ ] **Step 4: Write failing batch tests:**
  - `a committed batch returns 201 with the transaction ID, and the ledger received batch_hash of the stored row`
  - `the PENDING row is saved before the gateway is called`
  - `a contract refusal removes the batch, keeps a FAILED row with the code, and the batch number can be used again`
  - `an unknown commit returns 202 with status PENDING and keeps the batch`
  - `a stopped ledger returns 503 and leaves nothing pending`
  - `the same Idempotency-Key returns the first result and calls the gateway once`, also when two requests arrive together
  - `the same key with a different body gives 409 IDEMPOTENCY_MISMATCH`
  - `another manufacturer's medicine cannot be used`
  - `a missing Idempotency-Key gives 400`
- [ ] **Step 5: Implement `ledger.submit(...)`.** It saves the business row and the `PENDING` row in one database transaction, commits, calls the gateway with no database transaction open, then records the outcome. The ledger's `batchId` is the batch UUID. A changed body is detected by comparing the SHA-256 of the request with `request_hash`.
- [ ] **Step 6: Write failing organisation tests:** `every role sees names and ledger status`; `only the regulator approves or suspends`; `INVALID_STATE from the contract gives 409`; `status is read from the ledger and not stored`.
- [ ] **Step 7: Implement the organisation routes**, using `GetOrganisation`, `ApproveOrganisation` and `SuspendOrganisation`.
- [ ] **Step 8: Write failing reconciliation tests:** a `PENDING` batch found on the ledger with the same hash becomes `COMMITTED`; `NOT_FOUND` on a row older than 5 minutes becomes `FAILED` and its batch is removed; a different hash is reported, changes nothing and makes the command exit 1; newer rows are left alone; a pending approval or suspension is settled from the organisation's status.
- [ ] **Step 9: Implement `app/reconcile.py`.** It signs a 1-minute token with `sub` `service:reconcile` for the organisation concerned. State in a comment that the API can do this because it holds the signing key, which is the trust limit in design section 4.1.
- [ ] **Step 10: Run** `uv run pytest`. Expected: all pass. **Commit** `feat: medicines, batches and organisation status through the ledger`.

### Task 6: Complete system and exit test

**Files:** Create `backend/Dockerfile`, `.env.example`; modify `compose.yaml`, `app.sh`, `test/app.test.sh`, `README.md`, the design

**Interfaces:**
- Consumes: all earlier tasks.
- Produces: `bash app.sh up`, `seed`, `reconcile`, `test`, `down`, and `clean`, which asks before deleting the database.

- [ ] **Step 1: Extend `test/app.test.sh` with failing checks through `http://127.0.0.1:8000`:**
  - a manufacturer admin logs in, creates a medicine and registers a batch; the ledger's `GetBatch` returns the same hash as the database
  - the manufacturer's token sent to the regulator's gateway gives `WRONG_ORGANISATION`
  - a pharmacy user registering a batch gets 403
  - after a `brand_name` is edited directly in PostgreSQL, the recalculated hash no longer matches the ledger; the test then restores it
  - with one gateway stopped, a batch gives 503 while login and `GET /medicines` still work; the gateway is restarted even if the check fails
  - the API container cannot open a connection to a peer
  - the logs of all containers contain no password or token used in the test
- [ ] **Step 2: Write `backend/Dockerfile`** on `python:3.12-slim`, installing from `uv.lock`. The image has no tests or development packages. `app.sh up` runs the migration before starting the API.
- [ ] **Step 3: Update `README.md`:** commands, first login, what each container may read, measured memory for the complete system with the machine named, limitations, likely errors.
- [ ] **Step 4: Update the design:** status line, the six changes above, and the rule that only the ledger holds organisation status.
- [ ] **Step 5: Run the exit test** from a clean state. Expected: every command succeeds.

```bash
bash network/network.sh up && bash network/network.sh deploy
(cd gateway && npm test)
bash app.sh test
bash app.sh up && bash app.sh seed && bash test/app.test.sh
bash network/test/network.test.sh
```

- [ ] **Step 6: Commit** `feat: run the complete backend and record Phase 3`.

## Known limits to report

- The API holds the token signing key, so a compromised API could act as any organisation (design section 4.1).
- Logging out clears the cookie, but a copied token works until it expires, at most 15 minutes. API requests by a deactivated user are refused at once.
- Traffic between the API and the gateways is plain HTTP on a private Docker network on one computer.
- Login attempt counts are lost when the API restarts.
