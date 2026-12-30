# MediShield: Architecture and Design (Phase 1)

Blockchain-Based Medicine Traceability System with Clone Detection

| | |
|---|---|
| Status | Approved 2026-12-23. **Implemented:** Phase 2, the Fabric network and the contract; Phase 3, the gateways, the FastAPI service and PostgreSQL for login, users, organisation status, medicines and batches; Phase 4a, units with signed labels and scratch codes, shipments, sales, recalls, stock and unit history, through the API; Phase 4b, the web application of the four organisations with printable label sheets; Phase 5, the buyer's check of a pack with its one-time scratch code, from the computer or from a phone on the same network, and a limited check without a connection; Phase 6, clone detection: rules and an anomaly score that raise alerts, the regulator's cases, and the simulator and training behind the score; and Phase 7, the evaluation (section 12). Each has its tests. **Phase 5: built and tested here; the test with a real phone is open.** **Proposed, not done:** Phase 8, the reports and the demonstration. **Not known:** how well the detection works with real packs. It was measured on simulated packs only. |
| Source | The project master prompt. The two project reports were not available, so this document must be reconciled with them (section 16). |
| Versions checked | 2026-12-23, against npm, PyPI and the Hyperledger repositories |

## 1. Intent, goals and limits

**Intent.** Build a working, defensible prototype that records the movement of medicine packs between organisations and raises evidence-based warnings when a pack identity appears to have been copied.

**Goals**

1. Record registration, transfer, sale, redemption and recall on Hyperledger Fabric, with authorisation enforced in chaincode.
2. Let a consumer check a pack without an account.
3. Detect suspected clones using a scratch code, sale status, rules and Isolation Forest.
4. Measure what each detection mechanism adds, using reproducible simulation.

**Non-goals.** National deployment, integration with real pharmacy systems, payment, prescriptions, cold-chain sensors, location collection, serialised aggregation (cartons and pallets), partial shipment acceptance.

**The project fails, even if it runs, if** it calls a pack "genuine", lets Isolation Forest decide a case alone, or reports results that were not measured.

### What blockchain does and does not protect

| Protects | Does not protect |
|---|---|
| Agreed history: a committed record cannot be quietly rewritten by one organisation | The physical medicine inside a pack |
| Attribution: each transaction is signed by an organisation's certificate | False data entered by an authorised organisation |
| Detection of changed off-chain records, by comparing hashes | Recovery of changed or deleted off-chain records; that requires backups |
| Rules on who may change a pack's state | A QR code being photographed and printed on another pack |

## 2. Requirements

### Functional

| ID | Requirement | Module |
|---|---|---|
| F1 | Organisations register; the regulator approves or suspends them | M1 |
| F2 | Users log in and act only within their organisation's role | M1 |
| F3 | Manufacturers register medicines, batches and units, and print labels | M2 |
| F4 | Organisations ship, accept and reject units | M3 |
| F5 | Pharmacies record one sale per unit | M3 |
| F6 | Manufacturer or regulator requests a recall; regulator approves | M3 |
| F7 | Consumers scan a QR code, enter a scratch code and receive a clear result | M4 |
| F8 | The system raises rule warnings and anomaly scores | M5 |
| F9 | The regulator investigates and records a decision | M5 |
| F10 | Limited offline check of signed label data | M4 |

### Non-functional

| ID | Requirement |
|---|---|
| N1 | Authorisation is checked in both the API and the chaincode |
| N2 | Private keys, peppers and plaintext scratch codes never enter source control or the ledger |
| N3 | No personal data on the ledger |
| N4 | All evaluation runs are reproducible from a recorded seed and configuration |
| N5 | Latency and throughput are measured and reported; no target is claimed in advance |
| N6 | Consumer pages work from 375 px width, by keyboard, with text contrast of at least 4.5:1 |

## 3. Problems found in the brief, and corrections

| # | Problem | Correction |
|---|---|---|
| 1 | "Already sold" is treated as suspicious, but the pharmacy records the sale before the consumer scans. Every honest buyer would be warned. | Separate `SOLD` from `REDEEMED`. Sold is the expected state. Warn when a code is reused, or used with no sale recorded. |
| 2 | Consumers have no Fabric identity, yet a redemption must be written to the ledger. | The regulator's gateway submits redemptions as a neutral party. |
| 3 | `VerifyMedicine` mixes reading and writing. | `VerifyMedicine` is a read-only query. A new `RedeemUnit` performs the one-time write. |
| 4 | `RegisterOrganisation` suggests a new organisation can join from a web form. Adding a Fabric organisation needs a channel configuration update. | The four organisations are created with the network. The contract controls their business status: pending, approved or suspended. |
| 5 | A plain SHA-256 hash of a short code can be guessed offline. | Store an HMAC-SHA-256 verifier keyed with a server secret (pepper), off-chain. |
| 6 | Permanent lockout after wrong codes would let anyone disable a genuine pack. | Temporary cooldown and rate limits; no permanent lock. |
| 7 | `GetHistoryForKey` is not protected against concurrent changes at commit time, according to the Fabric shim documentation. | Use it only in read-only queries. |
| 8 | The Fabric transaction timestamp is supplied by the client. | Treat it as claimed time. This limits the strength of the expiry check and must be stated. |
| 9 | Simulated data written by the same people who write the rules can give inflated scores. | Fix assumptions first, separate tuning from test data, vary the assumptions, and report weak cases (section 12). |
| 10 | Separate `ownership_transfers` and `pharmacies` tables duplicate the ledger and `organisations`. | Drop both. Read history from the ledger; a pharmacy is an organisation with that role. |
| 11 | A consumer's phone cannot have cached a pack it has never seen, so cached data alone gives little offline value. | Put a manufacturer-signed label payload inside the QR code. |

## 4. Approaches considered

### 4.1 Application deployment

| Option | Advantage | Disadvantage |
|---|---|---|
| **A. One shared API, four gateways (chosen)** | Manageable for a student team; keys remain separated by gateway | The shared API is a trusted component: if compromised, it could issue tokens accepted by any gateway |
| B. One API, database and gateway per organisation | Closest to a real consortium | Four deployments plus data exchange between them |
| C. One API and one gateway holding all keys | Simplest | Contradicts the requirement that each organisation controls its own key |

Option A is the choice for this draft. Its weakness must be reported as a limitation, with option B as the future improvement.

The API never passes the user's session token to a gateway. For each call it signs a separate gateway token with the audience `medishield-gateway`, a lifetime of two minutes and no `csrf` claim, and the API itself refuses such a token. A compromised gateway can therefore not act as a user at the API. It still holds its own organisation's Fabric key, and the manufacturer's gateway also holds the label key, so it could write to the ledger as that organisation or sign labels.

The shared API sees every scratch code while it makes a label. If compromised, it could copy the codes or ask the manufacturer's gateway to sign labels for units that do not exist. This belongs to the same limitation of option A.

### 4.2 Chaincode language

TypeScript is chosen over Go because the gateway is already TypeScript, so the team learns one language for both. Go is also well supported by Fabric, but would add a further language.

### 4.3 Fabric version

Fabric **2.5.17** is chosen over 3.1.6. MediShield needs none of the version 3 additions, such as BFT ordering. The Node chaincode compatibility table states that Fabric 3 continues to use the 2.5 Node chaincode image, so later migration of the contract remains feasible.

## 5. Technology versions

| Component | Version | Constraint found |
|---|---|---|
| Hyperledger Fabric | 2.5.17 | Gateway client requires Fabric 2.4 or later |
| Fabric CA | 1.5.24 | 2.0.0 is still alpha |
| Node.js (gateway and frontend tooling) | 22 LTS, at least 22.22 | fabric-gateway needs 22.12 or later; react-router 8 needs 22.22 or later |
| `@hyperledger/fabric-gateway` | 1.13.0 | |
| `fabric-contract-api`, `fabric-shim` | 2.5.8 | Chaincode image runs Node 22 |
| Python | 3.12 | scikit-learn 1.10 needs 3.12 or later |
| FastAPI / SQLAlchemy / Alembic | 0.168 / 2.1 / 1.20 | |
| scikit-learn | 1.10.0 | Only in `ml/`, for the training. The API does not have it |
| matplotlib | 3.11.2 | Only in `ml/`, for the charts of the evaluation |
| React / Vite / Tailwind CSS | 19.3.1 / 8.4.6 / 4.3.5 | |
| react-router / TanStack Query | 8.5.5 / 5.108.9 | |
| qrcode-generator / lucide-react / Fira Sans (`@fontsource/fira-sans`) | 2.0.4 / 1.96.0 / 5.3.1 | |
| TypeScript (frontend) / openapi-typescript | 5.9.3 / 7.13.0 | |
| nginx | 1.30.9 (`nginx:1.30.9-alpine`, fixed by digest) | |
| Vitest / Testing Library / jsdom | 5.1.2 / 16.3.3 / 31.3.0 | Component tests |
| jsQR | 1.4.0 | Reads QR codes on the consumer page, and in the browser tests |
| Playwright / axe / PDF.js | 1.63.0 / 4.14.1 / 6.5.438 | Browser tests only, in Chromium |

Exact versions will be locked in `package-lock.json` and `uv.lock`. The TypeScript compiler version for chaincode will be fixed in Phase 2 after a real build, because contract decorators depend on compiler settings.

**Windows.** Fabric runs inside WSL2 (Ubuntu) with Docker Desktop integration, which is the path Fabric's own documentation recommends. Keep the repository in the WSL file system.

## 6. System architecture

```text
Presentation   React app: regulator | manufacturer | distributor | pharmacy
               React page of its own: consumer check (no account)
                               | HTTPS, one origin
Web server     nginx: the built pages, and /api passed on to FastAPI
               nginx for phones, optional: the consumer page only
                               | HTTP / REST, internal
Application    FastAPI: auth, catalogue, shipments, verification,
               rules, anomaly score, investigations
                 |                         | internal REST + gateway token
                 | SQL                     v
                 |          Gateway-REG  Gateway-MFR  Gateway-DST  Gateway-PHA
Gateway          |          (one org key and certificate in each container)
                 |                         | gRPC with TLS
                 v                         v
Data           PostgreSQL          Fabric channel "medichannel"
               readable data       4 peer organisations, 1 peer each
                                   1 ordering organisation (Raft)
                                   chaincode "medishield"
```

**Fabric organisations**

| Organisation | MSP ID |
|---|---|
| Regulator | `RegulatorMSP` |
| Manufacturer | `ManufacturerMSP` |
| Distributor | `DistributorMSP` |
| Pharmacy | `PharmacyMSP` |
| Ordering | `OrdererMSP` |

**Web server (implemented).** nginx serves the built pages at `https://localhost:5173` with a self-signed certificate that `app.sh up` makes, and passes `/api` on to FastAPI. Pages and API therefore share one origin, so the session cookie can be `Secure` and `SameSite` and needs no CORS. A Content Security Policy allows scripts, styles and connections from this origin only. The pages decide nothing: they show what the API returns, and the API and the contract enforce every rule.

**Web server for phones (implemented, not tried with a phone).** `app.sh up --phone ADDRESS` starts a second nginx container on port 5174 of every address of the computer. It serves the consumer page, its files, the three paths under `/api/v1/verify/` and the certificate of its authority. Every other path is 404, so the staff pages and the rest of the API stay on the computer. `app.sh` makes a certificate authority, signs one certificate for that address with it and does not keep the authority's private key, which is never in a file. A plain `app.sh up` removes the container. Both servers limit the three paths for each address to 5 requests a second, with 20 more at once, and to 20 open requests. A caller who hangs up counts until the API is done, because the API still waits for the gateway then.

One orderer is enough for a demonstration but gives no fault tolerance. This must be stated.

**Endorsement policy.** A majority of the channel's organisations, that is three of the four. One dishonest organisation therefore cannot commit a change that breaks the contract rules. The cost is that transactions stop if two peers are down.

**Gateway rules**

- Each gateway loads only its own organisation's key, from a read-only mounted file.
- It verifies the gateway token itself, using the API's public key, and rejects any token whose organisation is not its own (section 4.1).
- The manufacturer's gateway also signs labels, with a label key that no other container can read.
- It exposes a fixed list of named operations, not a general "invoke anything" endpoint.
- It is reachable only from the internal Docker network.

### Consumer verification sequence

```mermaid
sequenceDiagram
  participant C as Consumer page
  participant A as FastAPI
  participant D as PostgreSQL
  participant G as Regulator gateway
  participant F as Fabric
  C->>A: Signed QR payload, device secret
  A->>A: Check label signature
  A->>G: VerifyMedicine
  G->>F: Evaluate query
  F-->>A: Unit state, hash, recall flag
  A->>D: Load record, recompute hash, log scan
  A-->>C: Pack details, ask for scratch code
  C->>A: The same, scratch code, idempotency key
  A->>G: VerifyMedicine again
  A->>D: Compare verifier, count wrong codes
  A->>D: Store the redemption as PENDING, with the device hash
  A->>G: RedeemUnit
  G->>F: Submit transaction
  F-->>A: Committed or refused
  A->>D: Settle the redemption, log the check
  A-->>C: Result, reference and time
```

After each check that was stored, the scan too, the API judges the pack before it answers (section 11). This is not in the diagram, because it changes nothing in the answer.

A label whose signature is wrong causes no call to a gateway, once the manufacturer's key is known. The API reads each key from the ledger once and remembers it.

If two redemptions of one unit arrive together, the unit's `pending_tx_id` lets only one go to the ledger, and the contract refuses a second in any case. The other device gets "Not confirmed yet" or "Code already used". After a refusal the API records it, reads the ledger again and answers from that. An outcome that nobody knows is told as "Not confirmed yet", never as passed or failed.

## 7. Data placement

| Data | Fabric | PostgreSQL |
|---|---|---|
| Organisation role and status | Authoritative | Contact and display details |
| Medicine and batch description | Hash only | Full record |
| Unit owner and state | Authoritative | Rebuildable copy for search |
| Transfer, sale, redemption, recall | Authoritative, with history | Operational details and transaction ID |
| Scratch code | Never | HMAC verifier only |
| Scans, alerts, investigations | Never | Authoritative |
| User accounts | Never | Authoritative |

**Integrity hash.** Each unit's `dataHash` is SHA-256 over JSON with sorted keys, UTF-8 encoding and no extra whitespace. The fields are the unit ID, medicine code, batch number, manufacture date, expiry date and scratch verifier. Including the verifier means that swapping it in PostgreSQL is detected. The same function and shared test vectors are used everywhere the hash is calculated.

**Batch hash (implemented).** A batch's `dataHash` is computed by `backend/app/core/hashing.py` from exactly these fields, all as text:

| Field | Value |
|---|---|
| `batchId` | the batch's UUID, lower case with hyphens |
| `manufacturerMsp` | the manufacturer's MSP ID |
| `medicineCode`, `brandName`, `genericName`, `strength`, `dosageForm` | the medicine's `code`, `brand_name`, `generic_name`, `strength` and `dosage_form` |
| `batchNo` | the batch number |
| `manufactureDate`, `expiryDate` | `YYYY-MM-DD` |

Each value is normalised to Unicode NFC. The record is then written as compact JSON (keys sorted, no whitespace between tokens, non-ASCII characters written as they are and not as `\u` escapes), encoded as UTF-8 and hashed with SHA-256. The result is 64 lower-case hexadecimal characters. [`docs/hash-vectors.json`](../../hash-vectors.json) gives records with their canonical text and hash.

**Organisation status.** Only the ledger holds it. PostgreSQL has no status column; the API reads the status from the ledger whenever it shows one.

**Consistency between the two stores.** The API writes a `PENDING` row in `blockchain_transactions`, submits to Fabric, then marks the row `COMMITTED` or `FAILED`. A reconciliation command re-reads the ledger for rows left pending. The ledger wins any disagreement.

### Codes and labels

| Item | Design |
|---|---|
| Unit ID | 128 random bits from Python `secrets`, encoded in Base32. Not sequential. |
| Scratch code | 10 characters from a 32-character alphabet without confusing letters, giving 50 bits. Printed as `XXXXX-XXXXX`. |
| Verifier | HMAC-SHA-256(pepper, unit ID and normalised code), compared in constant time |
| QR content | `<HTTPS address>#<payload>.<signature>`, both in Base64url. The payload is canonical JSON with the keys `b` (batch number), `e` (expiry), `m` (medicine code), `o` (MSP ID of the manufacturer), `u` (unit ID) and `v` (format version 1). The signature is ECDSA P-256 with SHA-256 over the payload, in the 64-byte `r‖s` form. [`docs/label-vectors.json`](../../label-vectors.json) gives examples. |
| Pepper | 256 random bits in a file that only the API can read. PostgreSQL holds a check value (`pepper_versions`), never the pepper, so that a wrong file is noticed at start. |
| Label key | Separate from the Fabric transaction key. Only the manufacturer's gateway holds it, and signs with it. Its public half is stored in the organisation's ledger record, once; the gateway refuses to sign with any other key. |

Plaintext scratch codes exist only while a label file is generated. The label file is available once and is not stored. A valid signature shows which organisation issued a label. A label can be photocopied, and the signature does not show that the medicine in the pack is genuine. If the pepper leaked, a fast attacker could search 50 bits within practical time, so the pepper is a critical secret.

## 8. Smart contract design

### Ledger objects

| Key | Fields |
|---|---|
| `ORG~mspId` | role, status, labelPublicKey |
| `BATCH~batchId` | manufacturerMsp, dataHash, expiryDate, recallStatus (`NONE`, `REQUESTED`, `RECALLED`) |
| `UNIT~unitId` | batchId, ownerMsp, status, dataHash, currentShipmentId |
| `SHIP~shipmentId` | fromMsp, toMsp, unitIds, status (`OPEN`, `ACCEPTED`, `REJECTED`, `CANCELLED`), reasonHash |
| `RECALL~recallId` | batchId, requestedBy, reasonHash, rejectionReasonHash, status |

Units do not update a counter on their batch, because that shared key would cause conflicts between parallel transactions.

### Unit lifecycle

```mermaid
stateDiagram-v2
  [*] --> REGISTERED
  REGISTERED --> IN_TRANSIT: ship
  IN_TRANSIT --> AT_DISTRIBUTOR: distributor accepts
  AT_DISTRIBUTOR --> IN_TRANSIT: ship
  IN_TRANSIT --> AT_PHARMACY: pharmacy accepts
  IN_TRANSIT --> REGISTERED: rejected or cancelled, manufacturer sent
  IN_TRANSIT --> AT_DISTRIBUTOR: rejected or cancelled, distributor sent
  AT_PHARMACY --> SOLD: sale
  SOLD --> REDEEMED: scratch code accepted
```

Recall is a batch flag rather than a unit state, so it does not erase where a unit was. The sender remains owner until the receiver accepts.

### Checks common to every function

1. Read the caller's MSP ID from the certificate through `ctx.clientIdentity.getMSPID()`. Never accept it as a parameter.
2. Load that organisation's ledger record. Except for bootstrap and registration, it must be `APPROVED`.
3. Validate the format and length of every input.
4. Failures throw a coded error, so nothing is written.

Common errors: `UNAUTHORISED`, `ORG_NOT_APPROVED`, `INVALID_INPUT`, `NOT_FOUND`.

### Functions that change state

| Function | Purpose | Caller | Inputs | Validation | State change | Event | Specific errors |
|---|---|---|---|---|---|---|---|
| `InitLedger` | Create the first approved regulator | `RegulatorMSP` | labelPublicKey (optional) | No regulator record exists | ORG created as `APPROVED` | `LedgerInitialised` | `ALREADY_EXISTS` |
| `RegisterOrganisation` | Ask to join | The organisation itself | role, labelPublicKey | Role allowed for this MSP; no record exists | ORG created as `PENDING` | `OrganisationRegistered` | `ALREADY_EXISTS`, `ROLE_NOT_ALLOWED` |
| `ApproveOrganisation` | Permit trading; also reinstates | Regulator | mspId | Target is `PENDING` or `SUSPENDED` | `APPROVED` | `OrganisationApproved` | `INVALID_STATE` |
| `SuspendOrganisation` | Stop trading | Regulator | mspId | Target is `APPROVED` and not the regulator | `SUSPENDED` | `OrganisationSuspended` | `INVALID_STATE` |
| `SetLabelKey` | Record the organisation's label public key | Any approved organisation, own record only | labelPublicKey | Non-empty PEM public key; no key stored yet | ORG key stored | `LabelKeySet` | `INVALID_STATE` |
| `RegisterMedicineBatch` | Record a batch | Manufacturer | batchId, dataHash, expiryDate | ID unused; expiry after claimed time | BATCH created | `BatchRegistered` | `ALREADY_EXISTS`, `INVALID_EXPIRY` |
| `RegisterMedicineUnits` | Record units in groups | Manufacturer | batchId, list of unitId and dataHash | Caller made the batch; not recalled; not expired at the claimed date (the expiry date itself is allowed); IDs unused; group within limit | UNITs created as `REGISTERED` | `UnitsRegistered` | `ALREADY_EXISTS`, `GROUP_TOO_LARGE`, `RECALLED`, `EXPIRED` |
| `TransferMedicine` | Create a shipment | Manufacturer or distributor | shipmentId, toMsp, unitIds | Caller owns every unit; correct state; receiver is approved and next in the chain; not recalled (expiry is not checked) | SHIP created; units `IN_TRANSIT` | `ShipmentCreated` | `NOT_OWNER`, `INVALID_ROUTE`, `RECALLED` |
| `AcceptShipment` | Take ownership | Named receiver | shipmentId | Shipment is open; no unit recalled; the sender may have been suspended since dispatch | Owner and status updated | `ShipmentAccepted` | `INVALID_STATE`, `RECALLED` |
| `RejectShipment` | Return custody | Named receiver | shipmentId, reasonHash | Shipment is open | Units return to the sender's state; SHIP `REJECTED` with reasonHash | `ShipmentRejected` | `INVALID_STATE` |
| `CancelShipment` | Take back a shipment | The shipment's sender | shipmentId, reasonHash | Shipment is open; recalls do not block it | Units return to the sender's state; SHIP `CANCELLED` with reasonHash | `ShipmentCancelled` | `INVALID_STATE` |
| `RecordSale` | Record one sale | Pharmacy | unitId | Caller owns it; `AT_PHARMACY`; not recalled or expired | `SOLD` | `UnitSold` | `NOT_OWNER`, `ALREADY_SOLD`, `INVALID_STATE`, `RECALLED`, `EXPIRED` |
| `RedeemUnit` | Use the scratch code once | Regulator | unitId | `SOLD`; not recalled | `REDEEMED` | `UnitRedeemed` | `ALREADY_REDEEMED`, `NOT_SOLD` |
| `RequestRecall` | Start a recall | Batch manufacturer or regulator | recallId, batchId, reasonHash | No open recall for the batch | RECALL `OPEN`; batch `REQUESTED` | `RecallRequested` | `INVALID_STATE` |
| `ApproveRecall` | Make a recall active | Regulator | recallId | Recall is open | RECALL `APPROVED`; batch `RECALLED` | `RecallApproved` | `INVALID_STATE` |
| `RejectRecall` | Refuse a recall request | Regulator | recallId, reasonHash | Recall is open | RECALL `REJECTED`; batch `NONE` | `RecallRejected` | `INVALID_STATE` |

`RegisterMedicineUnit` becomes `RegisterMedicineUnits` because one transaction per pack would be needlessly slow. The initial group limit is 100 units, to be adjusted after measurement.

### Read-only functions

| Function | Returns | Caller |
|---|---|---|
| `VerifyMedicine(unitId)` | Unit state, hash, expiry and recall status | Any channel member |
| `GetMedicineHistory(unitId)` | All committed versions with transaction IDs | Any approved organisation |
| `GetOrganisation(mspId)` | Role, status and label public key | Any channel member |
| `GetBatch(batchId)` | The full stored batch record | Any approved organisation |
| `GetShipment(shipmentId)` | The full stored shipment record | Any approved organisation |
| `GetRecall(recallId)` | The full stored recall record | Any approved organisation |

"Claimed date" is the date of the time the client puts in the transaction, in UTC. Expired packs may still be shipped, but not sold.

### Security considerations by group

- **Organisation functions.** The regulator's MSP ID and the MSP-to-role map are constants in the reviewed chaincode, so no request can claim another role.
- **Registration.** The contract proves who registered a unit, not that the medicine was really made.
- **Transfer.** Two-step handover prevents an organisation from pushing ownership onto another without consent.
- **Sale.** The pharmacy could record false sales or omit them. The ledger attributes this but cannot prevent it.
- **Redemption.** The contract cannot check the scratch code itself. It trusts the regulator's service to have done so, and that trust is attributable to the regulator's certificate.
- **Recall.** Two steps stop one manufacturer from activating a recall alone. Distribution continues while a request awaits approval, but the consumer sees a caution.

## 9. PostgreSQL design

All primary keys are UUID unless stated. `ts` means `timestamptz`. Every foreign key is indexed.

| Table | Columns (type) | Keys and constraints | Extra indexes |
|---|---|---|---|
| `organisations` | id, name varchar(200), role_id, msp_id varchar(64), licence_no varchar(64), address text, contact_email varchar(254), created_at ts | PK id; FK role_id to roles; UNIQUE msp_id, licence_no | |
| `roles` | id smallint, name varchar(32) | PK id; UNIQUE name | |
| `users` | id, organisation_id, email varchar(254), password_hash text, is_active bool, is_admin bool, created_at ts | PK id; FK organisation_id; UNIQUE email | |
| `medicines` | id, manufacturer_id, code varchar(64), brand_name varchar(200), generic_name varchar(200), strength varchar(64), dosage_form varchar(64) | PK id; FK manufacturer_id to organisations; UNIQUE (manufacturer_id, code) | generic_name |
| `medicine_batches` | id, medicine_id, batch_no varchar(64), manufacture_date date, expiry_date date, data_hash char(64), pending_tx_id nullable | PK id; FK medicine_id; FK pending_tx_id to blockchain_transactions; UNIQUE (medicine_id, batch_no); CHECK expiry after manufacture | expiry_date |
| `unit_groups` | id, batch_id, created_by, size smallint, created_at ts | PK id; FKs to batches and users | |
| `medicine_units` | id, unit_code varchar(32), batch_id, group_id, data_hash char(64), owner_id_cache, status_cache varchar(20), synced_at ts nullable, pending_tx_id nullable | PK id; FK batch_id; FK group_id to unit_groups; FK owner_id_cache to organisations; FK pending_tx_id to blockchain_transactions; UNIQUE unit_code | (owner_id_cache, status_cache) |
| `pepper_versions` | version smallint, check_value bytea | PK version | |
| `scratch_verifiers` | unit_id, verifier bytea, key_version smallint | PK and FK unit_id; FK key_version to pepper_versions | |
| `shipments` | id, from_org_id, to_org_id, status varchar(16), note varchar(500) nullable, created_by, created_at ts, decided_at ts nullable, decision_reason varchar(500) nullable | PK id; FKs to organisations and users; CHECK sender differs from receiver; CHECK status | (to_org_id, status) |
| `shipment_items` | shipment_id, unit_id | PK (shipment_id, unit_id); both FK | |
| `sales` | id, unit_id, pharmacy_id, sold_by, sold_at ts | PK id; FKs to units, organisations, users; UNIQUE unit_id | (pharmacy_id, sold_at) |
| `redemptions` | id, unit_id, device_hash char(64), redeemed_at ts | PK id, the same as its row in `blockchain_transactions`; FK unit_id; UNIQUE unit_id; CHECK device_hash | |
| `scan_records` | id bigint, unit_id nullable, submitted_code varchar(64), device_hash char(64) nullable, stage varchar(16), code_result varchar(16), result varchar(32), reference varchar(8), scanned_at ts | PK id; FK unit_id, set to null if the unit is removed; UNIQUE reference; CHECK device_hash, stage, code_result, result | (unit_id, scanned_at) |
| `recalls` | id, batch_id, requested_by_org, requested_by, reason varchar(500), status varchar(16), requested_at ts, decided_at ts nullable, decision_reason varchar(500) nullable | PK id; FKs to batches, organisations and users; CHECK status | (batch_id, status) |
| `suspicious_activities` | id, unit_id, rule_code varchar(16), severity varchar(8), anomaly_score double precision nullable, model_version varchar(32) nullable, evidence jsonb, times integer, created_at ts, last_seen_at ts, investigation_id nullable | PK id; FKs to units and investigations; UNIQUE (unit_id, rule_code) while investigation_id is null; CHECK rule_code, severity; CHECK score and model version together | |
| `investigations` | id, unit_id, opened_by, status varchar(16), decision varchar(24) nullable, notes text nullable, opened_at ts, closed_by nullable, closed_at ts nullable | PK id; FKs to units and users; UNIQUE unit_id while the status is `OPEN`; CHECK that a closed case has a decision, notes, a person and a time, and an open one none | (status, opened_at); (unit_id, closed_at) |
| `blockchain_transactions` | id, tx_id varchar(64) nullable, function_name varchar(64), entity_type varchar(32), entity_id varchar(64), idempotency_key uuid, request_hash char(64), status varchar(12), error_code varchar(48), created_at ts | PK id; UNIQUE tx_id, idempotency_key | (status, created_at); entity_id |
| `audit_logs` | id bigint, user_id nullable, action varchar(64), entity_type varchar(32), entity_id varchar(64), created_at ts | PK id; FK user_id | (user_id, created_at) |

**Relationships.** A role has many organisations; an organisation has many users and medicines; a medicine has many batches; a batch has many units and recalls. The units of one request form a group, which one ledger transaction registers. A unit has one verifier, at most one sale and one redemption, and many scans, alerts and investigations. Shipments and units are many-to-many through `shipment_items`.

`owner_id_cache` and `status_cache` are deliberate copies for stock search. They are never used to authorise an action or to produce a consumer result. The API may use them to refuse a request that the contract would also refuse.

`pending_tx_id` names the ledger write that is changing a unit or batch and is not settled yet. Until it is settled, by the request or by the reconciliation command, the row accepts no further change.

`submitted_code` in `scan_records` holds the unit ID, never a scratch code. `device_hash` is SHA-256 of `device:` and the browser's secret. No IP address, location or browser name is stored. A label that no manufacturer signed is not stored at all.

An alert is open while its `investigation_id` is empty. Closing a case writes the case into all open alerts of the pack. `times` counts how often the evidence of an open alert changed, not the checks. `evidence` holds numbers only, never a device, and is empty for `SCORE`. The API's database role can delete neither table's rows, and cannot change which pack or rule an alert names or who opened a case.

## 10. API plan

All paths begin with `/api/v1`.

| Area | Endpoints | Access |
|---|---|---|
| Authentication | `POST /auth/login`, `POST /auth/logout`, `GET /auth/me` | Public or signed in |
| Organisations | `GET /organisations`, `POST /organisations/{id}/approve`, `POST /organisations/{id}/suspend` | Read: signed in; approve and suspend: regulator |
| Users | `GET, POST /users`, `PATCH /users/{id}` | Within own organisation |
| Medicines | `GET, POST /medicines` | Read all; write manufacturer |
| Batches | `GET, POST /batches`, `GET /batches/{id}`, `POST /batches/{id}/units` | Read: manufacturer its own, regulator all; write: manufacturer |
| Stock and history | `GET /units`, `GET /units/{code}/history` | Own stock; regulator all |
| Shipments | `GET, POST /shipments`, `GET /shipments/{id}`, `POST /shipments/{id}/accept`, `POST /shipments/{id}/reject`, `POST /shipments/{id}/cancel` | Read: sender, receiver and regulator; create and cancel: sender; accept and reject: receiver |
| Sales | `GET, POST /sales` | Pharmacy |
| Recalls | `GET, POST /recalls`, `GET /recalls/{id}`, `POST /recalls/{id}/approve`, `POST /recalls/{id}/reject` | Read: regulator all, manufacturer those of its batches, distributor and pharmacy approved ones; request: manufacturer and regulator; decide: regulator |
| Consumer | `POST /verify/scan`, `POST /verify/redeem`, `GET /verify/offline-bundle` | Public, rate limited |
| Review | `GET /alerts`, `GET /alerts/{unit_code}`, `GET /checks/{reference}`, `GET, POST /investigations`, `POST /investigations/{id}/close` | Regulator |

Label generation and unit registration are one operation: labels are returned in the same response that creates the units, because plaintext codes are not stored. One request makes 1 to 100 units. A lost label file therefore requires new units.

A batch is returned with `recall_status`. A unit in stock is returned with `batch_id`, `owner_msp` and `recalled`, because the regulator reads the units of every organisation and because a holder must see that a pack may no longer move. The history of a unit states in `record_matches` whether the PostgreSQL record still matches the ledger.

**Since Phase 4b.** `GET /batches?batchNo=...` keeps the batches whose number contains that text. A batch is also returned with `manufacturer_msp`, `medicine_code`, `brand_name` and `pending`. `GET /units?unit_code=...` finds one unit in the caller's stock by its whole code. A value that is already taken gives 409 `ALREADY_USED`; `CONFLICT` keeps only its ledger meaning. 503 `LABELS_UNAVAILABLE` means that the manufacturer's gateway did not sign the labels and that nothing was recorded; the same key is used again. The types of the pages are generated from the API's OpenAPI description.

**Consumer paths, since Phase 5.** They take no session. `POST /verify/scan` takes `label` and `device`; `POST /verify/redeem` also takes `code` and an `Idempotency-Key`. Both return `result`, `pack`, `expired`, `recall_requested`, `reference`, `checked_at` and `first_used_at`. A scan that finds nothing wrong answers `READY`; whether a pack is sold or used is told only after the right code. An outcome that is not known is 202 with `WAITING`. `GET /verify/offline-bundle` returns the manufacturers' label keys, read from the ledger, and the approved recalls, read from PostgreSQL, with the time.

**Review paths, since Phase 6.** `GET /alerts` lists the packs that have open alerts, by severity, then score, then time. `GET /alerts/{unit_code}` returns one pack with its open and settled alerts, its newest 100 checks and its cases, also if it has no alert. `POST /investigations` takes `unitCode`; closing takes `decision` (`NO_COPY_FOUND`, `SUSPECTED_COPY` or `INCONCLUSIVE`) and `notes`. The errors are `CASE_OPEN`, `CASE_CLOSED`, `UNIT_NOT_READY` and `CONFLICT`. There is no `Idempotency-Key`, because nothing goes to the ledger and a pack has at most one open case, which is closed once. Opening and closing are in the audit log, without the notes. A consumer answer also has `unusualActivity`.

**Security controls.** Argon2id password hashes; short-lived JWTs signed with an asymmetric key and held in an `HttpOnly`, `Secure`, `SameSite` cookie, with CSRF protection; Pydantic validation; SQLAlchemy bound parameters; request limits per address (nginx, consumer paths) and per unit (ten wrong codes in an hour); secrets from environment files excluded by `.gitignore`; audit log entries without secret values. Logout clears the cookie; a copied token remains valid until its short expiry.

## 11. Verification and clone detection

### Consumer results, in order of precedence

| Condition | Result code | Result shown |
|---|---|---|
| Bad signature or unknown unit | `NOT_REGISTERED` | Not registered |
| Stored record does not match the ledger hash, or the label | `RECORD_MISMATCH` | Record does not match |
| Batch recalled | `RECALLED` | Recalled: do not use |
| Ten wrong codes for the unit in the last hour | `TRY_LATER` | Too many wrong codes |
| Wrong scratch code | `WRONG_CODE` | Scratch code does not match |
| Right code, no sale recorded | `NO_SALE` | No sale recorded |
| Right code, already redeemed by the same device | `ALREADY_CHECKED` | You already checked this pack |
| Right code, already redeemed otherwise | `ALREADY_USED` | Code already used: possible copy |
| All passed | `PASSED` | Registered pack: checks passed |
| The outcome is not known | `WAITING`, in place of the result that is not known | Not confirmed yet |
| All passed, with signs of a copy before this use | `PASSED`, with the remark `unusualActivity` | Registered pack: checks passed, below "Unusual activity was seen for this pack" |

Every result is read from the ledger, never from `status_cache`. A pack expired at the time of checking always shows the expiry warning, alongside any other result, and an open recall request shows that it is being examined. If the result is otherwise good, the warning is the heading and the result stands below it. Every result states that the check is about the label and cannot show what is inside the pack.

**When a genuine buyer is warned.** The browser makes a random secret before the first check and keeps it. The server stores its hash with the redemption, before it asks the ledger. A repeated check from the same browser is therefore recognised, also when the first answer was lost. The browser keeps the secret for one address of the page. At another one, such as a new address of the computer, or port 5174 after `localhost`, it is a new device, and the genuine buyer reads "Code already used". For these and other cases, the page explains that a warning is not proof, advises against use until checked, and gives a reference number to quote. The regulator finds the check by it.

**A use in doubt.** If reconciliation recorded a redemption as failed and the ledger shows the pack as redeemed after all, nobody knows whose use it was. The check then answers "Not confirmed yet" and logs it for the operator, and never "possible copy".

**A result without a record.** If the record of a check cannot be stored, a decided result is still given, without a reference. Only a wrong code that cannot be counted gives an error, because the limit of ten could otherwise be passed.

### When the buyer is told of unusual activity (implemented)

The remark stands beside `PASSED` only. It is worked out for the moment at which the code was used, and counts what was stored by then since the pack's last closed case. It appears if

- R2 or R3 (below) is reached by the checks of **other** devices alone,
- R4 is reached, or
- the last closed case of the pack ended with `SUSPECTED_COPY`.

The score never causes it. The remark is no refusal, and is not repeated at a later check (`ALREADY_CHECKED`). If it cannot be worked out in time, it is left out and one line is logged.

### Rules (implemented)

| Code | Condition | Severity |
|---|---|---|
| R1 | Correct code reused by a device that did not redeem it | High |
| R2 | Correct code entered while no sale is recorded | High |
| R3 | Three or more wrong codes in 24 hours | Medium |
| R4 | Four or more devices for one unit | Medium |
| R5 | Six or more scans in 10 minutes | Low |
| R6 | Scan by a different device after redemption | Low |
| R7 | The stored record differs from the ledger or the label | High |
| `SCORE` | The anomaly score is above the limit stored with the model | Low |

The values are those fixed on 2026-12-23, before any result was seen. In Phase 7 other values were chosen on the tuning seeds and compared with these on the test seeds. The application keeps the values above until the project owner decides (`results/decision.md`).

A device is represented by a random identifier in browser storage, hashed by the server. It resets when storage is cleared, so it is weak evidence. Location is not collected.

**How a pack is judged.** After a check is committed, the API judges the pack in the same request, in a transaction of its own. The buyer's result is decided by then. An advisory lock for each pack orders judging and the closing of a case. There is one open alert for each pack and rule. It is touched again only when its evidence changes, because R1, R2 and R4 would otherwise move with every harmless check. After a case is closed, only later checks count, for the rules and for the score.

**Limits of the effort.** At most the newest 500 checks are read. Four packs are judged at a time; another waits 500 ms for a place and is then left for its next check, with one line in the log. A lock may take 500 ms, a statement 1 s and the whole judging 2 s. These three begin once the database has answered. They do not cover the wait for a free connection or a connection that has gone silent (section 16).

### Anomaly score, an Isolation Forest (implemented)

- **Features** (`backend/app/detection/features.py`), calculated only from data available at the time of the check: number of checks, median gap, shortest gap, wrong codes, distinct devices, scans by others after redemption, hours since sale, and a flag for missing sale. The counts and hours go through a logarithm.
- **Training** (`ml/`): on simulated packs, copied ones included and not marked, each at its last check. `backend/app/detection/model.json` records what it was made from: 3,510 packs from the seeds 1000 to 1004, 100 trees of 256 samples, random state 7, scikit-learn 1.10.0 and the hash of the assumptions.
- **Model file:** JSON, read by `backend/app/detection/forest.py`. A test compares its scores with those of scikit-learn (`docs/score-vectors.json`). The version is the beginning of the SHA-256 of the trees.
- **Limit:** 0.609, the 99th percentile of the scores of the simulated honest packs, each at its last check. This is not "1 % of checks": the API gives a score at every check, and an honest pack can be above the limit early and below it later.
- **Use:** the score orders packs of equal severity in the regulator's list, and may add the alert `SCORE`. It never sets a consumer result or closes a case by itself.
- **Why both methods:** rules explain known patterns; the model may surface unusual combinations that no rule describes. In the evaluation it did not add to F1 but lowered it, on simulated packs (section 12). It is still used as described here; what to do with it is an open decision (section 16).

**The simulated behaviour is the project's own invention.** `ml/assumptions.toml` holds every number, and none comes from measured data on buyers. The project owner approved the main ones with the Phase 6 plan; those added while building are marked in the file.

### What cloning looks like to the system

| Attack | Expected behaviour |
|---|---|
| Invented serial number | Rejected: not registered or signature invalid |
| QR copied, no valid scratch code | Code mismatch; R3 after three wrong codes in 24 hours, R4 after four devices |
| QR and code both copied from an opened pack | First redemption passes; later ones read "Code already used" and raise R1. If the copy is redeemed first, the genuine buyer receives the warning. |
| Copied pack that nobody scans | Not detected |

### Offline verification

| Check | Online | Offline |
|---|---|---|
| Label signed by a known manufacturer | Yes | Yes, with cached public keys |
| Printed expiry | Yes | Yes, by the later of the device clock and the time of the cached list |
| Recall | Current | Only as of the cached list's date |
| Sale and redemption | Current | No |
| Scratch code | Yes | No |
| Copied QR | May be flagged | Cannot be detected |

The offline result is always "Limited check, not current", with the date of the cached data. If the label is recalled, expired or not confirmed, that is the heading and "Limited check" stands below. A list older than 30 days is called old. The limited check takes the place of an unanswered scan only: an unanswered code stays "Not confirmed yet", because it may have been used. It needs one earlier visit and a certificate that the browser trusts, since browsers register no service worker otherwise. Codes are never queued for later submission, because the user might mistake a queued code for a completed check.

## 12. Testing and evaluation

### Functional and security tests

| Level | Coverage |
|---|---|
| Chaincode unit tests | Every function: allowed caller, wrong role, wrong owner, wrong state, suspended organisation |
| API tests (pytest) | Permissions, validation, hashing, verifier, rules, result precedence |
| Component tests (Vitest) | Each page with invented answers: loading, empty, refused, waiting, outcome not known, session ended |
| Browser tests (Playwright, on the running system) | The path from a medicine to a sale by mouse and by keyboard alone; the printed sheet and its QR codes; a recall; the consumer check, with a simulated camera that sees the printed QR code, from two devices, by keyboard, of a recalled pack, without a connection (also with an unsigned label and after the expiry date) and in a browser that stores nothing; an alert from the second use of a code to a closed case, by mouse and by keyboard, a closing whose answer is lost, and the remark of unusual activity; the pages of each role, signed in as an admin; axe (at 375 and 1440 px) and page width (at 375, 768, 1024 and 1440 px) on every page, the windows that its buttons open, and the menu |
| Tests of `ml/` (pytest) | The simulator against the API's own rules of precedence, the shares of the assumptions, and a new training compared with the stored model |
| Integration on real Fabric | Full path from registration to redemption; rejection; recall |
| Security | Wrong organisation's token at a gateway; bypassing the API with another organisation's certificate; edited PostgreSQL row; duplicate sale; two redemptions at once; code replay; rate limits |

### Clone detection experiment (done in Phase 7)

The steps below were done, with the changes of section 16. For the first step this holds only in part: the present rule values are older than the assumptions, and only the chosen values came after them. R7 stays out of the comparison, because it shows changed data and not a copy.

1. Write and commit the simulation assumptions **before** choosing rule thresholds.
2. Label each simulated unit as cloned or not. Include awkward normal behaviour: repeat scans, family members, typing errors, cleared browser storage and unrecorded sales.
3. Generate separate tuning and test data from different seeds.
4. Compare: (A) serial lookup, (B) rules on scan behaviour, (C) those rules plus Isolation Forest, (D) all rules, with scratch and redemption evidence, (E) all rules plus Isolation Forest, the application as it is.
5. For (B) and (C), remove scratch-dependent rules and features. Otherwise the comparison with (D) and (E) would be unfair.
6. Report TP, FP, TN, FN, precision, recall (which is the detection rate), F1 and false alarm rate, as mean and spread over at least 30 seeds, and separately for each attack type.
7. Repeat with different clone rates, scan rates and probabilities that the attacker knows the code.

Serial lookup cannot detect a copied valid serial by construction, so its low result on that attack is expected and is not a finding. All results describe simulated behaviour and must not be presented as real-world accuracy.

**Results** (simulated packs, seeds 3000 to 3029, means of 30 runs with 2000 packs each, about 99.0 of them copied; present values):

| System | Copied packs found | Honest packs warned about | Precision | Recall | F1 |
|---|---|---|---|---|---|
| A: Serial lookup | 0.0 | 0.0 | none | 0.000 | 0.000 |
| B: Scan rules | 60.9 | 0.6 | 0.990 | 0.615 | 0.757 |
| C: Scan rules and score | 61.1 | 6.5 | 0.903 | 0.617 | 0.732 |
| D: All rules | 84.6 | 79.9 | 0.515 | 0.855 | 0.642 |
| E: All rules and score | 85.6 | 94.1 | 0.477 | 0.865 | 0.614 |

- **The score lowers F1.** The mean difference is −0.028 for E minus D (95 % interval −0.032 to −0.024) and −0.025 for C minus B (−0.029 to −0.021).
- All rules found more copied packs than the scan rules alone and warned about many more honest ones. Which has the higher F1 depends on the assumptions.
- The chosen values gave a higher F1 than the present ones for B, C, D and E. For E it was 0.641 against 0.614.

Method, all limits and the way to repeat this are in `results/README.md`, and every table is in `results/detection/`.

### Performance

This was the plan: measure registration latency by group size, transfer latency, verification response time, committed transactions per second and detection time, at several concurrency levels. Report median, 95th percentile, sample size, hardware and network configuration.

It was done with `test/measure.py` on one cloud computer with 4 processors, which runs all four organisations. A single sale took 2069 ms (median): the ledger closes a block after 2 s or with 10 writes, and a single write waits for that. With 16 sales at the same time the median was 496 ms, because they fill blocks. A single check of a label took 43.5 ms, and 617 ms with 32 at the same time. In the whole run, 13 of 2307 checks were answered without the pack being judged; at which level was not recorded. Judging a pack took 6.7 ms with one check and 11.4 ms with 500, in a nearly empty test database. All tables are in `results/performance/tables.md`. Times between real organisations were not measured.

### Requirements and their tests

`bash app.sh evidence` runs all tests and links them to the requirements of section 2 and to the security cases above. The result, with what nobody tested, is in `results/tests/tables.md`.

## 13. User interface

- **Application (implemented):** one shell with a menu for the role, lists with pages, one page for each batch, shipment, recall and pack, and windows for forms and questions. Below 1024 px the menu is a drawer.
- **Visual style:** plain light surfaces, navy text, blue `#0369A1` actions, Fira Sans, and restrained motion.
- **Status:** always icon plus text, never colour alone.
- **Unsettled writes:** a 202 or `pending` is shown as "Waiting for ledger", never as success or failure. A lost answer is shown as "Outcome not known", with a button that repeats the same idempotency key. The application never repeats a write by itself.
- **Label sheet:** A4, ten labels of 95 by 55 mm on a page, drawn in the browser from the one answer that holds the scratch codes. The codes stay in the memory of the open page. A second question comes before the labels go.
- **Consumer page (implemented):** one task per screen: scan, enter code, read result. It is built apart from the staff application, with its own files. The phone's own camera app also opens it, because the QR code is an address; the part with the label is taken out of the address at once. The scanner accepts labels only and never opens an address. All texts are in one file, in English.
- **Storage:** `localStorage` holds the device secret, and a service worker holds the files of the page and the list for the limited check. Both are for `/verify` only. The scratch code is in the memory of the page and in the body of one request.
- **Alerts and cases (implemented):** the regulator's list gives the reasons in words, and one page for a pack shows why it is listed, its checks by "Device A", "Device B" and its cases. No text calls a pack copied, fake or genuine; only a person's decision says "suspected".
- **Phones:** camera access requires HTTPS outside `localhost`. Phones on the same network reach the consumer page on port 5174 (section 6), after accepting the browser's warning or installing the authority. This was not tried with a phone. The staff pages are reachable from the same computer only.

| Role | Pages implemented |
|---|---|
| Regulator | Batches, stock, shipments, recalls (request, approve, reject), alerts, one pack's checks, cases (open, close), pack history, organisations (approve, suspend), users |
| Manufacturer | Medicines, batches with packs and labels, stock, shipments, recalls (request), pack history, organisations, users |
| Distributor | Stock, shipments, approved recalls, pack history, organisations, users |
| Pharmacy | Stock, shipments, sales, approved recalls, pack history, organisations, users |

Users is for admins, and shows their own organisation. The consumer page is open to everyone, without an account.

## 14. Folder structure

```text
medishield/
  network/            Fabric configuration and start/stop scripts
    configtx/         channel configuration
    scripts/          steps run by network.sh
    test/             network checks
  chaincode/          TypeScript contract
    src/              contracts, models, access checks
    test/
  gateway/            TypeScript service, run once per organisation
    src/
    test/
  backend/            FastAPI
    app/
      api/            route handlers
      core/           settings, database, security, hashing, errors
      models/         SQLAlchemy models
      schemas/        Pydantic models
      services/       business logic
      detection/      rules, features and score, without database or network; model.json
    alembic/          database migrations
    tests/
  e2e/                contract tests on the running network
  test/               checks and times of the running system; which test covers which requirement
  results/            stored output of the evaluation; README.md explains it, decision.md is for the owner
    detection/        simulated packs: results, tables and charts
    performance/      times of the running system
    tests/            requirements and their tests
  docs/               design, plans, test vectors for hashes, labels and scores
  ml/                 simulator, training and evaluation; uses detection/ of the backend
    assumptions.toml  every number of the simulated behaviour, and the seeds
    evaluation.toml   what is compared, the values that are tried and the variations
    tests/
  frontend/           React applications for staff and consumers, served by nginx
    public/           manifest and icons of the consumer page
    src/
      api/            client, generated types, sentences for errors, writes
      session/        signing in, and again when the session ends
      components/     shell, lists, windows, fields, notices
      features/       one folder per task
      verify/         the consumer page; offline/ holds its service worker
    e2e/              browser tests on the running system
    nginx.conf        web server; nginx-phone.conf for phones, nginx-shared.conf for both
  compose.yaml        database, API, gateways and web servers (Fabric has network/compose.yaml)
  app.sh              starts and stops the application
  .env.example        names only, no values
```

## 15. Development roadmap

No dates are given, because the deadline, team size and available hours are not known. Each phase ends only when its exit test passes.

| Phase | Work | Exit test |
|---|---|---|
| 1. Planning | This document, reconciled with the reports | Supervisor and team approve |
| 2a. Network | Four organisations and orderer running in WSL2 | A sample transaction is endorsed by three organisations |
| 2b. Chaincode | Contract and unit tests | Wrong-role and wrong-owner calls fail on the real network |
| 3. Backend | Database, authentication, one gateway, then four | A user registers a batch through the API; another organisation's token is refused |
| 4a. Traceability services (implemented) | Units, labels, shipments, sale, recall, stock and history, through the API | One pack moves from manufacturer to sold, through the API, on the real network |
| 4b. Dashboards (implemented) | React application and the printable label sheet | The same path on screen |
| 5. Consumer (built and tested here; the test with a real phone is open) | Consumer page, scanning, redemption, access from a phone, offline check | A phone redeems a printed label once; the second attempt is flagged |
| 6. Detection (implemented) | Simulator, rules, model, review dashboard | An alert can be investigated and closed |
| 7. Evaluation (implemented; exit test open: the last run of all tests is still to be made) | Functional, security, detection and performance runs | Results regenerate from the recorded seeds |
| 8. Finalisation (next) | Report, diagrams, demonstration, viva preparation | Full rehearsal on the demonstration machine |

Phase 2 carries the most technical risk. **If time runs short, cut in this order:** offline check, dashboard charts, distributor-specific screens. Do not cut chaincode authorisation, one-time redemption or the evaluation.

### Main risks

| Risk | Response |
|---|---|
| Fabric setup on Windows consumes time | Use WSL2; start from the official test network, then extend it |
| Demonstration laptop lacks memory | Test all containers together at the end of Phase 2 |
| Venue has no internet | Run everything locally; pre-download images |
| Isolation Forest adds little | It lowered F1 in the simulation (section 12). Report it honestly; this is a valid finding |

## 16. Open points and author's decisions

**To confirm against the two reports**

1. Do the stated objectives match section 1?
2. Do the reports name a different Fabric version, contract list or unit lifecycle?
3. Have the reports already promised location analysis or a particular offline feature?

**Decisions made in this draft, open to change:** shared API with four gateways; Fabric 2.5; TypeScript chaincode; no location collection; majority endorsement; signed QR payload; 10-character scratch code; initial rule thresholds; group limit of 100 units.

**Amendments after approval (Phase 2 planning):** `RejectRecall` was added, because without it a refused request would leave a batch marked `REQUESTED` permanently. Chaincode runs as a service, with one container per organisation, so peers do not need access to the Docker socket and no package download is needed at demonstration time.

**Amendments during Phase 2 (implementation):**

- `SetLabelKey` was added: section 7 puts the label key on the ledger, but nothing could record it for an organisation created without one. It works once, because a new key would invalidate labels already printed.
- `GetBatch`, `GetShipment` and `GetRecall` were added for approved organisations, so that PostgreSQL can be compared with the ledger. Suspended organisations cannot use them.
- `CancelShipment` was added, so that packs are not stuck when the receiver is suspended or silent. If the sender is suspended too, they wait for reinstatement.
- The shipment record holds `reasonHash`, so that a rejection or cancellation has a reason that can be checked.
- The recall record holds `rejectionReasonHash`, so that refusing a request does not overwrite its reason.
- Unit registration refuses a recalled batch (`RECALLED`) and an expired one (`EXPIRED`), so that no new packs are created that could not be sold. Shipping expired packs stays allowed, because returns and disposal are outside the design.
- `RecordSale` reports `NOT_OWNER` when the pharmacy does not hold the unit, to tell this apart from a wrong state.
- A receiver may accept goods from a sender suspended after dispatch: suspension stops new trade, and these goods are already on the way.

**Changes made in Phase 3 (implementation).** They differ from the approved design. The project owner approved them on 2026-12-23, with the Phase 3 plan that lists them.

1. `users` has `is_admin`. Only an organisation's admin manages its users, since otherwise every user could create users.
2. There is no `POST /organisations`. `network.sh deploy` already registers and approves all four, so the call could only return `ALREADY_EXISTS`.
3. A batch that the contract refuses is removed from `medicine_batches`; its `FAILED` row in `blockchain_transactions` stays. Otherwise the batch number could never be used again.
4. Python packages are locked in `uv.lock` instead of `requirements.txt`. One tool then also supplies Python 3.12, which Ubuntu 22.04 lacks.
5. `blockchain_transactions` has `request_hash`, which detects one idempotency key being used for a different request.
6. The database, API and gateways are defined in `compose.yaml` in the project root and started by `app.sh`, so that Fabric can stay up while the application is rebuilt.

The API, the seed command and reconciliation connect to PostgreSQL as a role that cannot create, alter or drop objects and can only insert into and read `audit_logs`. Migrations run as the owner in a separate, temporary container.

**Reconciliation as implemented.** The command examines rows that have been `PENDING` for more than five minutes and settles one only when the ledger proves the outcome. Otherwise the row stays `PENDING` and the command exits with status 1.

- *Batches.* The manufacturer's and the regulator's peers are both asked. If the manufacturer's answer is `ORG_NOT_APPROVED`, the distributor's and then the pharmacy's peers are asked too. A record with a different hash, from any of them, is reported and nothing is changed. Otherwise a record with the same hash gives `COMMITTED`. The row becomes `FAILED`, and the batch is removed, only if the regulator's peer reports `NOT_FOUND` and so does the manufacturer's or, when that one answered `ORG_NOT_APPROVED`, the distributor's or the pharmacy's.
- *Approval and suspension.* The row stays `PENDING` if another change for that organisation is pending, or was committed within five minutes of it, because request time does not give ledger order. The state after the change is taken from the next committed change or, if there is none, from two peers that both answer and agree. A state that contradicts the change gives `FAILED`. A consistent state gives `COMMITTED` only if the preceding committed change was not of the same kind and either the row has a transaction ID or the preceding change was the opposite one.

**Changes made in Phase 4a (implementation).** They differ from the approved design. The project owner approved them with the Phase 4a plan that lists them.

1. Phase 4 is divided into 4a, the services, and 4b, the dashboards, so that each part can be tested and approved alone.
2. The manufacturer's gateway signs labels, and the API never holds the label key, because each organisation is to control its own keys.
3. The QR payload also names the manufacturer's MSP ID and a format version. A checker must know which public key to use.
4. The API sends gateways a separate token (section 4.1), so that a compromised gateway cannot use a user's session.
5. There is no `POST /batches/{id}/labels`. `POST /batches/{id}/units` returns the labels, for 1 to 100 packs in one request and one transaction.
6. The table `unit_groups` was added, and `pending_tx_id` in `medicine_units` and `medicine_batches`. One transaction registers many units, and a pack or batch with an unsettled change accepts no further change, so that reconciliation can prove each outcome.
7. The table `pepper_versions` holds a check value and never the pepper. With a wrong pepper file, every genuine scratch code would otherwise fail without explanation.
8. `POST /shipments/{id}/cancel` was added, and `shipments` and `recalls` have `decision_reason`. The contract already had `CancelShipment` and stores hashes of these reasons.
9. Distributors and pharmacies can read approved recalls, because they hold the packs and must be able to act.
10. The history of a unit states whether the PostgreSQL record still matches the ledger. Phase 3 made this comparison only in a test script.

In addition, `recalls` has `decided_at` in place of `approved_at`, because a rejection has a time too.

**Reconciliation since Phase 4a.** The rule for batches described above for Phase 3 is replaced by one rule for every function except approval and suspension of an organisation. All four gateways are asked. An answer that shows the change gives `COMMITTED`. An answer that contradicts the stored record is reported, and nothing is changed. The row becomes `FAILED`, and what the request had stored is undone, only if the regulator's peer and at least one other show that the change did not take place and none shows that it did. Otherwise the row stays `PENDING`.

**Key files.** `app.sh up` makes the pepper and the label key once and records the public half of the label key on the ledger. If one of these files is missing although the database or the ledger was used with it, `up` stops before it makes a new one.

**Changes made in Phase 4b (implementation).** They differ from the approved design. The Phase 4b plan lists the first seven.

1. The regulator can read batches, with the filter `batchNo`. A recall names a batch, and the regulator had no list to choose from.
2. A batch is returned with `manufacturer_msp`, `medicine_code`, `brand_name` and `pending`. A page would otherwise need a second request for each row, and could not show an unsettled change.
3. A value that is already taken gives 409 `ALREADY_USED`, and `CONFLICT` keeps only its ledger meaning. One code with two meanings cannot be explained to a user.
4. nginx serves the application at `https://localhost:5173` with a self-signed certificate from `app.sh`. The labels already name this address, and the session cookie is `Secure`.
5. When a session ends after 15 minutes, a window for signing in opens over the page. The short lifetime stays, and no typed text or unprinted label is lost when the same person signs in again. If another person signs in, there or in another tab of the same browser, the page is closed.
6. A Users page was added. Admins could already manage users through the API.
7. The types of the pages are generated from the API's OpenAPI description, so that a difference between pages and API is found by the type check.

Further points were settled during the implementation:

- `GET /units` takes `unit_code`, so that the pharmacy sees a pack before it is sold. "Sell" in the pharmacy's stock leads to the same question.
- The stock has "Select all on this page", because a shipment holds up to 100 packs.
- 503 `LABELS_UNAVAILABLE` was added for a manufacturer's gateway that cannot sign. Nothing is recorded then.
- Labels from a 202 are shown with the mark "NOT CONFIRMED, DO NOT USE". "Ask again" on that page repeats the request with the same key, and only tells what the server knows. A row that is not settled changes only when `app.sh reconcile` settles it, for rows older than five minutes. If the packs are on the ledger, the marks go; if not, the labels go.
- A question must be answered before the labels leave the page, because the scratch codes are never shown again.
- Passwords, idempotency keys, the CSRF token and scratch codes are held in the memory of the page only. No browser storage and no service worker is used.

A start from nothing (no containers, volumes, ledger or database) was last tried in Phase 4a. In Phase 4b the exit test ran on an existing installation. Nothing was tried on Windows or WSL2, with a real printer, or with a phone.

**Changes made in Phase 5 (implementation).** They differ from the approved design. The project owner approved the first ten on 2026-12-27, with the Phase 5 plan that lists them.

1. The browser makes a random secret before the first check, and the server keeps only its hash with the redemption. It replaces the signed receipt. A receipt sent after the check is lost with a broken connection, and the genuine buyer would then be told "possible copy".
2. The table `redemptions` was added. It links the one use of a code to its device hash and its ledger transaction, as `sales` does for a sale.
3. `scan_records` has `reference`, a random code of 8 characters. The row's own number would show how many checks are made.
4. Whether a pack is sold or already used is told only after the right scratch code. Someone who copies QR codes could otherwise find out which packs are worth copying.
5. A label with a wrong signature is answered but not stored. Anyone could otherwise fill the database with invented labels.
6. Ten wrong codes for a pack in one hour stop further codes for that pack until fewer than ten remain in the last hour. A refused attempt compares no code and is not counted, so that the wait ends.
7. The consumer page is built as a separate page with its own files. A buyer's phone need not load the staff application, and the two share no session code.
8. `localStorage` and a service worker are allowed for `/verify` only. The staff pages stay without both.
9. `app.sh up --phone ADDRESS` starts a second web container that serves only the consumer page, on port 5174. The sign-in page is not offered to the network.
10. For that address `app.sh` makes a certificate authority, signs one certificate with it and does not keep the authority's private key. Phones trust an authority, not a single certificate, and nobody can make further certificates that the phone would trust.

Further points were settled during the implementation:

- A redemption whose outcome is in doubt is told as "Not confirmed yet", and a decided result is given even if its record cannot be stored (section 11).
- The page waits 30 seconds for the answer to a label and 60 for the answer to a code. Then it says that there was no answer, and asks again with the same key.
- nginx sends built text files compressed and limits the consumer paths (section 6). It answers 429 as JSON, since the page would take anything else for "no answer". The addresses of buyers are not written to its error log for these paths.
- The list of recalls for the limited check comes from PostgreSQL, because the contract has no list of recalled batches. A restored old database gives an old list.
- The expiry date without a connection is judged by the later of the phone's time and the list's time. A phone's clock can be behind, and the list proves a lower limit.
- Labels of a suspended manufacturer still count, because its packs may already be sold.
- One case is known and not handled. If the database was restored from an old copy and does not know a use, the regulator's peer is behind, and the gateway's answer is lost, a used code can end as "checks passed".
- A pack whose use is in doubt has no command that settles it.

The exit test ran on an existing installation, on Linux, with a simulated camera in Chromium. The project owner's test with a real phone and a printed label is open, and Phase 5 is complete only after it.

**Changes made in Phase 6 (implementation).** They differ from the approved design. The project owner approved them on 2026-12-28, with the Phase 6 plan that lists them.

1. Rule R7 was added: a record that does not match raises an alert. The buyer is told already, and the regulator would not know. It is a sign of changed data, not of a copy.
2. For the buyer, R2 and R3 count other devices only. The page tells a buyer to have a missing sale recorded and to check again. That buyer, or one who types badly, must not be warned because of it.
3. "Unusual activity" is a remark beside `PASSED`, like "Expired", and no result of its own. The stored result words stay as they are.
4. There is one open alert for each pack and rule, with a count and first and last time. A person who repeats a check would otherwise add rows without end.
5. `suspicious_activities` has `times`, `last_seen_at` and `investigation_id`, and `rule_code` is always set; `investigations` has `closed_by`. Change 4 needs this, and it shows which alerts a case settled.
6. `GET /alerts` lists packs and `GET /alerts/{unit_code}` shows one with its checks. `POST /investigations/{id}/close` replaces `PATCH`. A regulator examines a pack, not a rule, and a case changes only once.
7. `GET /checks/{reference}` was added. A buyer is told to quote a reference, and no page could look it up.
8. The model is a JSON file read by our own code. Loading a saved Python object can run code, and the API would need about 145 MB of packages (measured for the Phase 6 plan).

Further points were settled during the implementation:

- Assumptions were needed that the plan does not have, such as the time from sale to first check. They were chosen before a rule or model had been run on simulated packs. One was added in review: 20 % of all buyers who check first do so within 180 days instead of 7, since a late first check could otherwise only have been that of a copy.
- The score, too, sees only the checks after the last closed case. `SCORE` would otherwise come back at every check of a settled pack.
- `times` counts changes of the evidence and is not shown on the page, where it could be read as a number of checks.
- If a pack has a closed case and open alerts, the page says "Counted since the last case was closed", because the table below still shows the older checks.
- `SCORE` stays open until a case is closed, although a later check may lower the score below the limit. The page says that the score "was above" its limit.

**Known limits of Phase 6**

- Copies that nobody checks are not found. If a copy is checked before the genuine pack, the copy passes, and only a later check, such as the genuine buyer's, raises the alert.
- The model learned from simulated behaviour whose assumptions are the project's own. Whether it adds anything to the rules was open until Phase 7. There it lowered F1 on simulated packs (section 12).
- Not simulated: recalled packs, records that do not match, labels that are not registered, and outcomes that are not known. In the simulation, checks more than about 210 days after the sale are nearly always those of copies (180 days to a first check and 30 to a second), which could favour the model there. In the evaluation the score alone warned about no pack at such an age. The sale of a pack whose code was copied is never recorded late, and a copy with an unknown code is never checked before the genuine sale. `results/README.md` names these.
- Alerts and cases are in PostgreSQL only. Whoever controls the database can change them, and the ledger would not show it.
- Under a burst of checks a pack may not be judged until its next check. Nothing repeats the judging. The limit of four is for each API process and for all packs together.
- The time limits of judging begin once the database has answered. The final review measured an answer after 8.1 s with all connections taken for 8 s, and after 7.1 s with a connection silent for 7 s. The check is stored and its result is right by then.
- "Last seen" can move, and a count can fall, without a new event, because old checks leave the window of a rule. 500 later checks push older ones out, for the rules and for the buyer's remark.
- Closing a case can be answered with 503 although the case was closed, if the database's answer to the commit was lost. The page then reads the pack again; another caller must do so too.
- A check that began before a case was closed and is committed after it raises nothing, a matter of milliseconds. A check stored just before the closing is settled with it, although the regulator has not seen it.
- Addresses and browsers are not persons. An honest buyer with a second phone, cleared storage or another address can raise R1, R4 and R6. Wrong codes, or a check before the sale was recorded, on a buyer's own second phone cause the remark on the first.
- Anyone with a photo of a label can raise alerts for that pack and the remark for its buyer.
- The remark is not shown at a later check, and is left out if it takes too long. A fourth device whose own scan could not be stored is not told.
- Checks from before Phase 6 are judged only when the pack is checked again.
- The training was repeated on one computer only. Another may give slightly different trees.

The exit test ran on an existing installation, on Linux. Its times are in the README. Proposed for later, without a plan: alerts for the other organisations, messages to the regulator, and links between packs that the same device checked.

**Changes made in Phase 7 (evaluation).** They differ from the approved design. The project owner approved them on 2026-12-30, with the Phase 7 plan that lists them.

1. A fifth system was added: all rules without the score (D). The full system became E. Otherwise nobody could see what the score adds to all rules.
2. A pack is judged after every check, and a warning stays. The application does this. Judging only at the last check would hide false alarms that end by themselves.
3. Results are given for each severity, and for the first 10, 20 and 50 packs of the list. The regulator works from the top of a list, and the score orders only packs of equal severity.
4. Values are chosen by one rule that was fixed beforehand, and shown beside the present ones. The application stays as it is. The present values were fixed before any result, and a change is the owner's decision.
5. One folder `results/` holds all output, in place of `ml/results/`. Times and the evidence of tests do not belong to `ml/`.
6. matplotlib is used in `ml/`, for charts made from the stored results. The API, the pages, the gateways and the contract got no new package.

The measurement of times added packs named `PERF-` to the ledger of the project's cloud computer, and they stay there. The project owner agreed to this beforehand.

**Open decision after Phase 7.** The project owner decides whether the anomaly score is kept as it is, used in another way or removed, and whether the rules get the chosen values. `results/decision.md` has the figures and a recommendation. A change that is made because of these results cannot be proved with the test seeds 3000 to 3029, because they are used up.

**Known limits of Phase 7**

- All figures on detection are about simulated packs. The assumptions, the rules and the evaluation come from the same project. Values and seeds that were fixed beforehand reduce this problem and do not remove it.
- The spread between the 30 runs is that of chance. It does not show whether the assumptions are right.
- Some chosen values lie at an edge of the values that were tried, and the list was not widened.
- A copied pack counts as found even if a buyer's own second phone caused the warning. Checks without judging and closed cases were not simulated.
- The times are from one computer that runs all four organisations and the measuring program.
- Equal bytes of the results were tried on one computer only.

**Contribution statement.** MediShield combines established techniques: permissioned ledgers, serialisation, scratch-code authentication and anomaly detection. Its contribution is their integration and a measured comparison of the detection layers. No claim of being first is made.
