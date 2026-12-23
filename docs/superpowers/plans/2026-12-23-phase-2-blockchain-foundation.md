# Phase 2: Blockchain Foundation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A four-organisation Fabric network running the complete MediShield contract, with tests proving that unauthorised actions fail on the real network.

**Architecture:** Shell scripts create one CA and one peer per organisation, plus one Raft orderer. The contract is split into five TypeScript contract classes that share access and validation helpers. It runs as a service, with one container per organisation.

**Tech Stack:** Hyperledger Fabric 2.5.17, Fabric CA 1.5.24, Node.js 22, TypeScript ~5.8, `fabric-contract-api` and `fabric-shim` 2.5.8, `@hyperledger/fabric-gateway` 1.13.0 (end-to-end tests only), Node's built-in test runner, Docker Compose.

**Spec:** `docs/superpowers/specs/2026-12-23-medishield-design.md` (sections 6, 7, 8 and 12)

## Global Constraints

- Channel `medichannel`; chaincode `medishield`; images pinned to `2.5.17` and `1.5.24`, never `latest`.
- MSP IDs: `RegulatorMSP`, `ManufacturerMSP`, `DistributorMSP`, `PharmacyMSP`, `OrdererMSP`.
- Endorsement is the channel default, a majority: three of four organisations.
- The caller is always `ctx.clientIdentity.getMSPID()`; no function accepts the caller's identity or role as trusted input.
- Keys, certificates, generated passwords, channel artifacts and `.env` files are never committed.
- No scratch code, verifier or personal data reaches the ledger.
- `getHistoryForKey` appears only in read-only functions.
- Maximum 100 units per registration or shipment.
- Errors are thrown as `Error` with message `CODE: explanation`, using the codes in the design.
- Commands run in Bash inside WSL2, with the repository in the Linux file system, not `/mnt/c`.

## Review Focus

1. The same unit ID twice in one request: rejected. Fabric reads do not see writes made earlier in the same transaction, so a plain existence check would miss it. (Tasks 3 and 4)
2. Two redemptions of one unit at the same time: exactly one commits. (Task 7)
3. A batch recalled while in transit: acceptance fails, but rejection still works, so stock is not stranded. (Task 6)
4. A second recall request while one is open, or after refusal: the first is an error, the second is allowed. (Task 6)
5. `network.sh up` run twice, or after a computer restart: ledger data survives. (Task 1)

## File Structure

| File | Responsibility |
|---|---|
| `.gitignore`, `.gitattributes` | Exclude secrets and output; force LF endings on scripts |
| `network/orgs.sh` | The only list of organisations, MSP IDs, domains and ports |
| `network/install.sh` | Download pinned Fabric binaries and images |
| `network/network.sh` | Commands: `up`, `down`, `clean`, `status` |
| `network/scripts/identities.sh` | Enrol identities with each CA |
| `network/scripts/channel.sh` | Create the channel and join peers |
| `network/scripts/deploy.sh` | Package, start, approve and commit the chaincode |
| `network/compose.yaml`, `network/configtx/configtx.yaml` | Containers and channel policy |
| `network/test/network.test.sh` | Network checks |
| `chaincode/src/model.ts` | Ledger types and constants |
| `chaincode/src/support.ts` | State access, authorisation, validation and time |
| `chaincode/src/{organisation,medicine,shipment,verification,recall}.ts` | One contract class each |
| `chaincode/src/index.ts` | Exports the five classes |
| `chaincode/test/fake.ts` | In-memory transaction context |
| `chaincode/test/*.test.ts` | One test file per contract class |
| `chaincode/Dockerfile`, `chaincode/package.sh` | Service image from locally built files |
| `e2e/` | Tests through the Gateway client on the real network |
| `README.md` | Windows, WSL2 and daily commands |

---

### Task 1: Four-organisation network

**Files:** Create `.gitignore`, `.gitattributes`, `README.md`, `network/*` except `scripts/deploy.sh`

**Interfaces:**
- Produces: `network/orgs.sh`, exporting `ORGS=(regulator manufacturer distributor pharmacy)` and functions `org_msp NAME`, `org_domain NAME`, `org_peer_port NAME`, `org_ca_port NAME`, and `use_org NAME`, which sets the `CORE_PEER_*` variables for the `peer` command.
- Produces: identities under `network/organizations/`, with an `Admin` and a `gateway` client identity per organisation, and the Docker network `medishield`.

| Organisation | Domain | Peer port | CA port |
|---|---|---|---|
| regulator | `regulator.medishield.example` | 7051 | 7054 |
| manufacturer | `manufacturer.medishield.example` | 8051 | 8054 |
| distributor | `distributor.medishield.example` | 9051 | 9054 |
| pharmacy | `pharmacy.medishield.example` | 10051 | 10054 |
| orderer | `orderer.medishield.example` | 7050 (admin 7053) | 11054 |

- [ ] **Step 1: Initialise Git and write the ignore rules.** Ignore `network/bin/`, `network/config/`, `network/organizations/`, `network/channel-artifacts/`, `node_modules/`, `dist/`, `build/`, `.env`. Set `*.sh text eol=lf`.

- [ ] **Step 2: Write the failing test, `network/test/network.test.sh`.** For each organisation it runs:

```bash
use_org "$org"
peer channel getinfo -c medichannel | grep -q '"height"' || fail "$org has not joined"
```

It then checks that `git status --porcelain --untracked-files=all` lists no path containing `keystore`, `.env` or `_sk`.

- [ ] **Step 3: Run it.** `bash network/test/network.test.sh`. Expected: fails because the peers do not exist.

- [ ] **Step 4: Write `orgs.sh` and `install.sh`.** Download the two Linux archives from the official GitHub releases of `fabric` v2.5.17 and `fabric-ca` v1.5.24. Pull `hyperledger/fabric-peer`, `fabric-orderer` and `fabric-ca` at pinned tags. Skip anything already present.

- [ ] **Step 5: Write `compose.yaml` and `identities.sh`.** One CA container per organisation, LevelDB state, named volumes and TLS everywhere. Peers set `CHAINCODE_AS_A_SERVICE_BUILDER_CONFIG={"peername":"<org>"}` and do not mount the Docker socket. CA passwords are random, generated once into `network/.env`. Enable NodeOUs so that `client`, `peer` and `admin` roles are distinguished.

- [ ] **Step 6: Write `configtx.yaml` and `channel.sh`.** Follow the official test network's `ChannelUsingRaft` profile with four application organisations. Application policies `Endorsement` and `LifecycleEndorsement` are both `MAJORITY Endorsement`. Join the orderer through `osnadmin`, then join each peer.

- [ ] **Step 7: Write `network.sh`.** `up` creates only what is missing and starts containers. `down` stops containers and keeps data. `clean` deletes volumes and generated files, and asks the user to type `medishield` first. `status` lists containers and heights.

- [ ] **Step 8: Run the test.** `bash network/install.sh && bash network/network.sh up && bash network/test/network.test.sh`. Expected: `PASS: 4 peers on medichannel`.

- [ ] **Step 9: Test persistence.** Extend the test to record the regulator peer's `currentBlockHash`, run `down`, `up` and `up` again, and assert that the hash is unchanged. Expected: PASS.

- [ ] **Step 10: Write `README.md`.** Give the Windows steps: `wsl --install -d Ubuntu-22.04`, Docker Desktop WSL integration, cloning inside `~`, and the commands above. List the likely errors: Docker not reachable from WSL, port already in use, CRLF line endings.

- [ ] **Step 11: Commit.** `git commit -m "feat: four-organisation Fabric network"`

---

### Task 2: Contract core and organisation functions

**Files:** Create `chaincode/package.json`, `tsconfig.json`, `src/model.ts`, `src/support.ts`, `src/organisation.ts`, `src/index.ts`, `test/fake.ts`, `test/organisation.test.ts`

**Interfaces, `model.ts`:**

```ts
export type Role = 'REGULATOR' | 'MANUFACTURER' | 'DISTRIBUTOR' | 'PHARMACY';
export type OrgStatus = 'PENDING' | 'APPROVED' | 'SUSPENDED';
export type UnitStatus = 'REGISTERED' | 'IN_TRANSIT' | 'AT_DISTRIBUTOR' | 'AT_PHARMACY' | 'SOLD' | 'REDEEMED';
export type RecallFlag = 'NONE' | 'REQUESTED' | 'RECALLED';
export interface Organisation { mspId: string; role: Role; status: OrgStatus; labelPublicKey: string }
export interface Batch { batchId: string; manufacturerMsp: string; dataHash: string; expiryDate: string; recallStatus: RecallFlag }
export interface Unit { unitId: string; batchId: string; ownerMsp: string; status: UnitStatus; dataHash: string; currentShipmentId: string }
export interface Shipment { shipmentId: string; fromMsp: string; toMsp: string; unitIds: string[]; status: 'OPEN' | 'ACCEPTED' | 'REJECTED'; reasonHash: string }
export interface Recall { recallId: string; batchId: string; requestedBy: string; reasonHash: string; status: 'OPEN' | 'APPROVED' | 'REJECTED' }
export const REGULATOR_MSP = 'RegulatorMSP';
export const ROLE_BY_MSP: Record<string, Role>;  // the four MSP IDs in Global Constraints
export const MAX_GROUP = 100;
```

**Interfaces, `support.ts`:**

```ts
export type Kind = 'ORG' | 'BATCH' | 'UNIT' | 'SHIP' | 'RECALL';
export function fail(code: string, detail: string): never;
export async function find<T>(ctx: Context, kind: Kind, id: string): Promise<T | undefined>;
export async function load<T>(ctx: Context, kind: Kind, id: string): Promise<T>;  // NOT_FOUND
export async function save<T>(ctx: Context, kind: Kind, id: string, value: T): Promise<void>;
export async function requireCaller(ctx: Context, ...roles: Role[]): Promise<Organisation>;  // UNAUTHORISED, ORG_NOT_APPROVED
export function checkId(value: string, name: string): void;    // /^[A-Za-z0-9-]{8,64}$/
export function checkHash(value: string, name: string): void;  // /^[0-9a-f]{64}$/
export function checkDate(value: string, name: string): void;  // real YYYY-MM-DD date
export function claimedDate(ctx: Context): string;             // UTC YYYY-MM-DD from getTxTimestamp()
export function emit(ctx: Context, name: string, payload: object): void;
```

`save` writes JSON with sorted keys, so every endorser produces identical bytes. Keys use `createCompositeKey(kind, [id])`.

**Interfaces, `OrganisationContract`:** `InitLedger(labelPublicKey)`, `RegisterOrganisation(role, labelPublicKey)`, `ApproveOrganisation(mspId)`, `SuspendOrganisation(mspId)`, all `Promise<void>`; `GetOrganisation(mspId): Promise<string>` returning JSON.

- [ ] **Step 1: Write `test/fake.ts`.** Export `class FakeLedger` with `state`, `events`, `now: Date` and `async run<T>(mspId: string, action: (ctx: Context) => Promise<T>): Promise<T>`. It must copy two Fabric behaviours: `getState` does not see writes from the same transaction, and a thrown error discards all writes and events. Also support `getHistoryForKey`.

- [ ] **Step 2: Write failing tests in `organisation.test.ts`.**

```ts
test('only the regulator can initialise', () => rejects(run('ManufacturerMSP', c => org.InitLedger(c, '')), /^Error: UNAUTHORISED/));
test('initialising twice fails', ...);                         // ALREADY_EXISTS
test('a new organisation starts PENDING', ...);                // status === 'PENDING'
test('an organisation cannot claim another role', ...);        // DistributorMSP as MANUFACTURER: ROLE_NOT_ALLOWED
test('only the regulator approves', ...);                      // UNAUTHORISED
test('a suspended organisation can be approved again', ...);   // SUSPENDED to APPROVED
test('the regulator cannot be suspended', ...);                // INVALID_STATE
test('a failed call writes nothing', ...);                     // state and events unchanged
```

- [ ] **Step 3: Run.** `cd chaincode && npm install && npm test`. Expected: compile failure, because the contract is missing. The `test` script is `tsc -p tsconfig.test.json && node --test build/test`.

- [ ] **Step 4: Implement the files above.** Base compiler settings on the official `asset-transfer-basic/chaincode-typescript` sample: `experimentalDecorators` and `emitDecoratorMetadata`. Mark reads `@Transaction(false)` and writes `@Transaction()`.

- [ ] **Step 5: Run `npm test`.** Expected: 8 pass, 0 fail.

- [ ] **Step 6: Commit.** `git commit -m "feat: contract core and organisation approval"`

---

### Task 3: Batch and unit registration

**Files:** Create `chaincode/src/medicine.ts`, `chaincode/test/medicine.test.ts`; modify `chaincode/src/index.ts`

**Interfaces, `MedicineContract`:** `RegisterMedicineBatch(batchId, dataHash, expiryDate)`; `RegisterMedicineUnits(batchId, unitsJson)`, where `unitsJson` is `[{"unitId": "...", "dataHash": "..."}]`. Lists travel as JSON strings and are parsed and checked by the contract. Add `parseList(json: string, name: string): unknown[]` to `support.ts`: it throws `INVALID_INPUT` for bad JSON, a non-array or an empty list, and `GROUP_TOO_LARGE` above `MAX_GROUP`.

- [ ] **Step 1: Write failing tests.**

```ts
test('a manufacturer registers a batch and units', ...);       // unit REGISTERED, ownerMsp ManufacturerMSP
test('a pharmacy cannot register a batch', ...);               // UNAUTHORISED
test('a suspended manufacturer cannot register', ...);         // ORG_NOT_APPROVED
test('an existing batch or unit ID is refused', ...);          // ALREADY_EXISTS
test('the same unit twice in one request is refused', ...);    // INVALID_INPUT
test('an expiry date in the past is refused', ...);            // INVALID_EXPIRY
test('2027-02-30 is refused', ...);                            // INVALID_INPUT
test('100 units pass and 101 fail', ...);                      // GROUP_TOO_LARGE
test('units cannot be added to a recalled batch', ...);        // RECALLED
test('one bad unit registers none of the group', ...);
```

- [ ] **Step 2: Run `npm test`.** Expected: the new tests fail.
- [ ] **Step 3: Implement `medicine.ts`.** Only the batch's own manufacturer may add units; otherwise `UNAUTHORISED`.
- [ ] **Step 4: Run `npm test`.** Expected: 18 pass.
- [ ] **Step 5: Commit.** `git commit -m "feat: batch and unit registration"`

---

### Task 4: Shipments

**Files:** Create `chaincode/src/shipment.ts`, `chaincode/test/shipment.test.ts`; modify `chaincode/src/index.ts`

**Interfaces, `ShipmentContract`:** `TransferMedicine(shipmentId, toMsp, unitIdsJson)`, `AcceptShipment(shipmentId)`, `RejectShipment(shipmentId, reasonHash)`.

Permitted routes: manufacturer (`REGISTERED`) to distributor (`AT_DISTRIBUTOR`); distributor (`AT_DISTRIBUTOR`) to pharmacy (`AT_PHARMACY`). Rejection restores the sender's starting status. `ownerMsp` changes only on acceptance.

- [ ] **Step 1: Write failing tests.**

```ts
test('a unit moves manufacturer to distributor to pharmacy', ...); // AT_PHARMACY, owner PharmacyMSP
test('the sender still owns units in transit', ...);
test('a manufacturer cannot ship straight to a pharmacy', ...);    // INVALID_ROUTE
test('an organisation cannot ship units it does not own', ...);    // NOT_OWNER
test('units already in transit cannot be shipped again', ...);     // INVALID_STATE
test('the receiver must be approved', ...);                        // ORG_NOT_APPROVED
test('only the named receiver can accept', ...);                   // UNAUTHORISED
test('a shipment cannot be accepted twice', ...);                  // INVALID_STATE
test('rejection returns units to the sender state', ...);          // both routes
test('the same unit twice in one shipment is refused', ...);       // INVALID_INPUT
```

- [ ] **Step 2: Run `npm test`.** Expected: the new tests fail.
- [ ] **Step 3: Implement `shipment.ts`.** Clear `currentShipmentId` on acceptance and rejection. Read each batch once per call. Refuse recalled batches in `TransferMedicine` and `AcceptShipment`, but not in `RejectShipment`.
- [ ] **Step 4: Run `npm test`.** Expected: 28 pass.
- [ ] **Step 5: Commit.** `git commit -m "feat: shipment transfer, acceptance and rejection"`

---

### Task 5: Sale, redemption and queries

**Files:** Create `chaincode/src/verification.ts`, `chaincode/test/verification.test.ts`; modify `chaincode/src/index.ts`

**Interfaces, `VerificationContract`:** `RecordSale(unitId)`, `RedeemUnit(unitId)`; read-only `VerifyMedicine(unitId)` and `GetMedicineHistory(unitId)`, both returning JSON strings.

```ts
interface VerifyResult { unitId: string; batchId: string; status: UnitStatus; dataHash: string; expiryDate: string; recallStatus: RecallFlag; manufacturerMsp: string }
interface HistoryEntry { txId: string; timestamp: string; unit: Unit }  // oldest first
```

- [ ] **Step 1: Write failing tests.**

```ts
test('a pharmacy sells once', ...);                            // SOLD, then ALREADY_SOLD
test('a distributor cannot record a sale', ...);               // UNAUTHORISED
test('a pack can be sold on its expiry date, not after', ...); // EXPIRED the next day
test('a recalled pack cannot be sold', ...);                   // RECALLED
test('the regulator redeems a sold pack once', ...);           // REDEEMED, then ALREADY_REDEEMED
test('an unsold pack cannot be redeemed', ...);                // NOT_SOLD
test('a pharmacy cannot redeem', ...);                         // UNAUTHORISED
test('a recalled pack cannot be redeemed', ...);               // RECALLED
test('verify returns state, hash, expiry and recall', ...);
test('verify of an unknown unit fails', ...);                  // NOT_FOUND
test('history lists every state, oldest first', ...);
```

- [ ] **Step 2: Run `npm test`.** Expected: the new tests fail.
- [ ] **Step 3: Implement `verification.ts`.** Selling a `SOLD` or `REDEEMED` unit gives `ALREADY_SOLD`. Sort history by timestamp, because the contract must not rely on iterator order.
- [ ] **Step 4: Run `npm test`.** Expected: 39 pass.
- [ ] **Step 5: Commit.** `git commit -m "feat: one-time sale, redemption and verification queries"`

---

### Task 6: Recall

**Files:** Create `chaincode/src/recall.ts`, `chaincode/test/recall.test.ts`; modify `chaincode/src/index.ts`

**Interfaces, `RecallContract`:** `RequestRecall(recallId, batchId, reasonHash)`, `ApproveRecall(recallId)`, `RejectRecall(recallId, reasonHash)`.

- [ ] **Step 1: Write failing tests.**

```ts
test('a manufacturer requests and the regulator approves', ...);     // batch RECALLED
test('the regulator can request a recall', ...);
test('a manufacturer cannot recall another manufacturer batch', ...); // UNAUTHORISED; seed the batch directly
test('a manufacturer cannot approve its own request', ...);          // UNAUTHORISED
test('a second request while one is open is refused', ...);          // INVALID_STATE
test('a new request is allowed after refusal', ...);                 // batch REQUESTED again
test('an approved recall blocks acceptance but not rejection', ...); // uses ShipmentContract
test('unit history is unchanged by a recall', ...);
```

- [ ] **Step 2: Run `npm test`.** Expected: the new tests fail.
- [ ] **Step 3: Implement `recall.ts`.** `RejectRecall` stores its own `reasonHash` on the recall record and resets the batch flag to `NONE`.
- [ ] **Step 4: Run `npm test`.** Expected: 47 pass.
- [ ] **Step 5: Commit.** `git commit -m "feat: recall request, approval and refusal"`

---

### Task 7: Deploy and prove it on the real network

**Files:** Create `chaincode/Dockerfile`, `chaincode/package.sh`, `network/scripts/deploy.sh`, `e2e/package.json`, `e2e/tsconfig.json`, `e2e/src/connect.ts`, `e2e/test/network.test.ts`; modify `network/compose.yaml`, `network/network.sh`, `README.md`

**Interfaces:**
- Consumes: `orgs.sh` from Task 1 and the five contract classes.
- Produces: `network.sh deploy`; `connect(org: string): Promise<{ contract(name: string): Contract; close(): void }>`, which Phase 3 will use as the starting point for the gateway.

- [ ] **Step 1: Write failing end-to-end tests.** Each run uses fresh random IDs, so that tests can repeat on a kept ledger.

```ts
test('one pack goes from registration to redemption');        // final status REDEEMED, 7 history entries
test('a real distributor certificate cannot register a batch');  // UNAUTHORISED
test('a real pharmacy certificate cannot sell a pack it does not own'); // NOT_OWNER
test('ten simultaneous redemptions: exactly one commits');
test('a recalled batch cannot be sold');                      // RECALLED
```

The seven entries are registered, in transit, at distributor, in transit, at pharmacy, sold and redeemed. In the simultaneous test, a losing call may fail either with `ALREADY_REDEEMED` or with commit status `MVCC_READ_CONFLICT`.

- [ ] **Step 2: Run.** `cd e2e && npm install && npm test`. Expected: fails because the chaincode is not deployed.

- [ ] **Step 3: Write `package.sh` and `Dockerfile`.** `package.sh` runs the unit tests, compiles, and stages `dist` with production dependencies in `chaincode/build/image`. The Dockerfile copies that folder onto `hyperledger/fabric-nodeenv:2.5` and starts `fabric-chaincode-node server`, as a non-root user. No package download occurs inside Docker.

- [ ] **Step 4: Write `deploy.sh`.** Build a `ccaas` package whose `connection.json` address is `{{.peername}}-medishield:9999`. Install it on all four peers, start the four chaincode containers with the resulting package ID, approve for all four organisations, and commit with the next sequence number. Finally call `InitLedger`, and register and approve the other three organisations if they do not already exist.

- [ ] **Step 5: Run.** `bash network/network.sh deploy && cd e2e && npm test`. Expected: 5 pass.

- [ ] **Step 6: Prove the endorsement policy.** Extend `network/test/network.test.sh`: with one peer stopped, a registration succeeds; with two stopped, it fails; then restart both. Expected: PASS.

- [ ] **Step 7: Rehearse from nothing.** Run `clean`, `up`, `deploy` and every test. Record elapsed time and `docker stats --no-stream` memory use in `README.md`, labelled with the machine used.

- [ ] **Step 8: Commit.** `git commit -m "feat: deploy contract and verify on Fabric"`

---

## Phase 2 exit test

All of the following must pass from a clean state:

```bash
bash network/network.sh up && bash network/network.sh deploy
(cd chaincode && npm test) && (cd e2e && npm test)
bash network/test/network.test.sh
```

**Outside this phase:** PostgreSQL, FastAPI, the production gateway service, QR codes, scratch codes, user interface, and performance measurement.
