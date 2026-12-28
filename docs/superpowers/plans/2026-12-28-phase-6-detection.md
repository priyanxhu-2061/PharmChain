# Phase 6: Clone Detection Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Checks that look like a copied pack raise an alert, and the regulator can examine the pack, record a decision and close the case.

**Architecture:** A small part of the API without database or network (`app/detection/`) judges the checks of one pack: seven rules and an anomaly score. It runs after each buyer's check is recorded. The simulator uses the same code, so that Phase 7 measures what really runs. The model is trained outside the application with scikit-learn and stored as a JSON file, which the API reads with a few lines of its own. The contract and the gateways are not changed.

**Tech Stack:** As in Phase 5. New, for training only and in a project of its own (`ml/`): scikit-learn 1.10.0. The API gets no new package.

**Spec:** `docs/superpowers/specs/2026-12-23-medishield-design.md` (sections 9, 10, 11, 12, 13, 15 and 16)

**Tried before this plan was written** (Python 3.12 on Linux, 28 December 2026, with random numbers and no simulated packs):

| Question | Result |
|---|---|
| Can plain Python give the same score as scikit-learn, from a JSON file? | Yes. For 2,000 rows the largest difference was about 1e-16 |
| How long does one score take, and how large is the file? | 0.07 ms and 262 KB, for 100 trees of 256 samples |
| Does training again with the same seed give the same scores? | Yes, on the same computer. Another computer was not tried |

## Scope

| Built here | Not built here |
|---|---|
| Rules R1 to R7, anomaly score, alerts | Changing the rule values or the model by results (Phase 7, on tuning data only) |
| Simulator of honest buyers and copied packs, and one trained model | Any figure for precision, recall or false alarms (Phase 7) |
| Pages for the regulator: alerts, one pack's checks, cases | Alerts for the other three organisations; e-mail or phone messages |
| Finding a check by the reference that a buyer quotes | Links between packs through the same device |
| "Checks passed, with unusual activity" for the buyer | An automatic recall, or any decision taken by the score |
| | Simulated packs in the running database |

## Rules

A check is one row of `scan_records`. "Device" means one browser at one address, so it is weak evidence.

| Code | Raised when | Severity |
|---|---|---|
| R1 | The right code is used again from a device that did not use it first (`ALREADY_USED`) | High |
| R2 | The right code is entered while no sale is recorded (`NO_SALE`) | High |
| R3 | 3 or more wrong codes in 24 hours | Medium |
| R4 | 4 or more devices for one pack | Medium |
| R5 | 6 or more scans of the label (stage `SCAN`) in 10 minutes | Low |
| R6 | The label is checked by another device after the code was used | Low |
| R7 | Our record of the pack differs from the ledger or the label (`RECORD_MISMATCH`) | High |
| SCORE | The anomaly score is above the limit stored with the model | Low |

R1 to R6 have the values that the design fixed on 23 December 2026. R7 is new (change 1).

After a case is closed, the counts for that pack start again. Otherwise R4 would raise the same alert with every later check.

## What the regulator sees

```
 Alerts                          [ Find a check: K7QM2XPA ]
┌───────────────────────────────────────────────────────────────┐
│ Pack          Medicine          Reasons             Last seen │
│ ▲ High  U-…   Paracetamol 500   Code used again +2  10:42     │
│ ■ Medium U-…  Amoxicillin 250   3 wrong codes       09:15     │
└───────────────────────────────────────────────────────────────┘
 One pack
┌───────────────────────────────────────────────────────────────┐
│ Paracetamol 500 mg · Batch B-12 · sold by … · code used 27 Dec│
│ Why it is listed      R1 Code used again from another device  │
│ Anomaly score         0.71: orders this list, proves nothing  │
│ Checks   10:42 Device C  right code   already used            │
│          09:30 Device A  right code   passed                  │
│ [ Open a case ]   [ Pack history ]                            │
└───────────────────────────────────────────────────────────────┘
```

A case is closed with one decision and a written reason:

| Decision | Meaning |
|---|---|
| `NO_COPY_FOUND` | An honest explanation was found |
| `SUSPECTED_COPY` | A copy is likely. The regulator can then ask for a recall, as before |
| `INCONCLUSIVE` | It could not be decided |

## What the buyer sees

A pack that passes for the first time can also say "Unusual activity was seen for this pack. Ask the pharmacy, and look whether the pack or its label was opened or changed." This appears if, before the code was used:

- R2 or R3 is reached by checks of **other** devices alone, or
- R4 is reached, or
- the last closed case of the pack says `SUSPECTED_COPY`.

The score never changes what a buyer reads.

## Assumptions of the simulator

**These numbers are invented.** No measured data on buyers in Nepal or elsewhere was used, and none is claimed. Approval of this plan fixes them before any rule or model has been run on simulated packs. Phase 7 varies those marked *.

| Assumption | Value |
|---|---|
| Packs in one run; days | 2,000; 90 |
| Packs that are copied * | 5 % (also 1 and 10) |
| Buyers who check their pack * | 30 % (also 10 and 60) |
| Of these, buyers who scan and never enter the code | 20 % |
| Scans before the code | 1, and one more with 30 % each time |
| Typing mistake at each entry | 8 % |
| Buyer checks again within 30 days | 25 % |
| Of these, from a new device because of cleared storage or a new address | 20 % |
| A family member also scans with another phone | 10 % |
| Sale not recorded when the buyer checks; later recorded within 48 hours | 4 %; half of them |
| Pack scanned by somebody before the sale | 3 % |
| Copies of one copied pack; spread over | 2 to 20, evenly; 60 days |
| Share of attacks: label copied, code unknown * | 40 % |
| Share of attacks: label and code copied, from an opened pack that was used | 40 % |
| Share of attacks: label and code copied, and a copy is checked first | 20 % |
| Buyer of a copy with a wrong printed code tries | 1 to 3 times |

Buyers of copies behave like honest buyers in everything else. An invented serial number is refused by the signature and leaves no record, so it is not part of the behaviour data.

Seeds: 1000 to 1099 for training, 2000 to 2099 for tuning, 3000 to 3099 for the test. **Phase 6 uses the training seeds only.**

## Changes to the approved design

These need the project owner's agreement. Task 7 records them in design section 16.

| # | Change | Reason |
|---|---|---|
| 1 | Rule R7: a record that does not match raises an alert | The buyer is told already, and the regulator would not know. It is a sign of changed data, not of a copy, and stays out of the comparison in Phase 7 |
| 2 | For the buyer, R2 and R3 count other devices only | The page tells a buyer to have a missing sale recorded and check again. That honest buyer, or one who types badly, must not be warned because of it |
| 3 | "Unusual activity" is a remark next to `PASSED`, like "Expired", and no result of its own | The stored result words stay as they are |
| 4 | One open alert for each pack and rule, with a count and first and last time | A person who repeats a check would otherwise add rows without end |
| 5 | `suspicious_activities` gains `times`, `last_seen_at` and `investigation_id`, and `rule_code` is always set (`SCORE` for the model); `investigations` gains `closed_by` | Needed for change 4, and to show which alerts a case settled |
| 6 | `GET /alerts` lists packs, and `GET /alerts/{unit_code}` shows one pack with its checks. `POST /investigations/{id}/close` replaces `PATCH` | A regulator examines a pack, not a rule. A case changes only once, when it is closed |
| 7 | `GET /checks/{reference}` for the regulator | A buyer is told to quote a reference, and no page can look it up yet |
| 8 | The model is a JSON file read by our own code, not a saved Python object | Loading such an object can run code, and the API would need about 145 MB of packages |

## Global Constraints

- All Global Constraints of the Phase 3, 4a, 4b and 5 plans still apply.
- `app/detection/` imports nothing from the rest of `app` and no package. It gets the time as an argument and never reads a clock.
- Detection never changes, delays beyond the limit of Task 3, or prevents a buyer's result. If it fails, one line without data is logged.
- Only checks recorded up to the moment of judging are used. At most the newest 500 checks of a pack are read.
- No device hash leaves the API or enters `evidence`. The pages show "Device A", "Device B", in order of first appearance within one pack.
- Alerts, checks and cases are for users of the regulator. Others get 403 `FORBIDDEN`.
- The score orders the list and may add the alert `SCORE`. It never sets a buyer's result, a severity above Low, or a decision.
- No text calls a pack copied, fake or genuine. Alerts say what was seen; only a person's decision says "suspected".
- Every place that shows the score says that it comes from simulated behaviour.
- No figure on how well detection works appears anywhere in this phase.
- Alerts and cases are in PostgreSQL only. The documents say that they are not protected by the ledger.

## Review Focus

1. A buyer enters the right code before the sale is recorded, the pharmacy records it, and the buyer checks again. Expected: passed, without "unusual activity"; the regulator still sees R2. (Tasks 1, 4)
2. The database or the detection code fails just after a code was used. Expected: the buyer's result is the same as without detection. (Tasks 3, 4)
3. One person repeats a check without pause. Expected: at most one open alert for each rule, and the time for each check does not grow with the number of old checks. (Task 3)
4. Two regulators open or close a case for one pack at the same moment. Expected: one succeeds, the other reads that it was already done, and no decision is overwritten. (Tasks 5, 6)
5. A pack whose registration the ledger refused is removed, as today, although its label was scanned many times. Expected: no alert holds it. (Task 3)

## File Structure

| File | Responsibility |
|---|---|
| `backend/app/detection/{checks,rules,features,forest}.py`, `model.json` | Judges the checks of one pack; no database |
| `backend/alembic/versions/0008_detection.py`, `backend/app/models/review.py` | Tables `suspicious_activities` and `investigations` |
| `backend/app/services/{alerts,investigations}.py`, `api/{alerts,investigations}.py`, `schemas/review.py` | Raising and reading alerts; cases |
| `ml/{pyproject.toml,uv.lock,assumptions.toml,simulate.py,train.py}`, `ml/tests/` | Simulator and training |
| `docs/score-vectors.json` | Rows and their scores by scikit-learn, for the API's tests |
| `frontend/src/features/alerts/`, `frontend/src/features/cases/` | The regulator's pages |
| `frontend/e2e/alerts.spec.ts` | From a second use to a closed case, on the running system |

---

### Task 1: Judge the checks of one pack

**Files:** Create `backend/app/detection/{__init__,checks,rules,features}.py`; tests `test_rules.py`, `test_features.py`

**Interfaces:**
- `Check(at: datetime, device: str, stage: str, code_result: str, result: str)` and `Pack(checks: Sequence[Check], sale_at: datetime | None, used_at: datetime | None, used_by: str | None)`, both frozen; checks are in order of time.
- `Finding(rule: str, severity: str, evidence: dict[str, int])`.
- `rules.judge(pack: Pack, now: datetime, since: datetime | None = None) -> list[Finding]`. Only checks after `since` and up to `now` count.
- `rules.unusual_for(pack: Pack, device: str, now: datetime, since: datetime | None = None) -> bool`, by the section "What the buyer sees", without the closed case.
- `features.NAMES: tuple[str, ...]` and `features.of(pack: Pack, now: datetime) -> list[float]`: `scans`, `median_gap`, `shortest_gap`, `wrong_codes`, `devices`, `scans_after_use`, `hours_since_sale`, `no_sale`. Counts and hours are stored as `log1p`. Without two checks both gaps are 90 days; without a sale `hours_since_sale` is 0 and `no_sale` is 1.

- [ ] **Step 1: Write failing tests.** For each rule: one below the limit, at the limit, and just outside the time window; checks before `since` and after `now` do not count; R1 is not raised for `WAITING` or `ALREADY_CHECKED`; R6 counts only the stage `SCAN`; evidence holds numbers only. For the buyer: the path of Review Focus 1 gives False; the same `NO_SALE` from another device gives True; three own wrong codes give False and three of others True. Each feature by a pack worked out by hand; a later check never changes the features of an earlier `now`.
- [ ] **Step 2: Implement.** A test reads the imports of the package and fails for any other than the standard library.
- [ ] **Step 3: Run** `bash app.sh test`. Expected: all pass. **Commit** `feat: judge the checks of one pack`.

### Task 2: Simulator and model

**Files:** Create `ml/`, `backend/app/detection/forest.py`, `backend/app/detection/model.json`, `docs/score-vectors.json`; modify `app.sh` (`test-ml`, `train`), `.gitignore`; tests `ml/tests/`, `backend/tests/test_forest.py`

**Interfaces:**
- `ml/assumptions.toml`: every number of the table above, and the three ranges of seeds.
- `simulate.run(assumptions, seed) -> list[Simulated]`, with `Simulated(pack: Pack, copied: bool, attack: str | None)`. `result` of each simulated check follows the order of precedence of design section 11.
- `forest.load(path) -> Forest` checks the names of the features and the format, and raises `ValueError` otherwise. `Forest.score(row: list[float]) -> float` from 0 to 1, higher is more unusual. `Forest.limit: float`, `Forest.version: str`, the first 12 characters of the SHA-256 of the trees.
- `train.py` takes seeds 1000 to 1004, one row for each checked pack at its last check, 100 trees, 256 samples, `random_state=7`. The limit is the 99th percentile of the scores of the honest packs among them.

- [ ] **Step 1: Commit `assumptions.toml` alone** as `docs: fix the assumptions of the simulation`, before any other file of this task.
- [ ] **Step 2: Write failing tests.** The same seed gives equal packs, and another seed others; over many packs each share is near its assumption; each attack gives the results that the design's table names; honest awkward behaviour (cleared storage, family, unrecorded sale) appears. `train.py` refuses a seed outside the training range. `forest.score` equals `docs/score-vectors.json` within 1e-9; a file with changed names or format is refused.
- [ ] **Step 3: Implement.** The simulator turns behaviour into checks and calls no rule. `train` writes the model and the vectors; training twice gives equal files. It prints the version and the number of rows, and no measure of quality.
- [ ] **Step 4: Run** `bash app.sh test-ml` and `bash app.sh test`. Expected: all pass; the API's image has no new package. **Commit** `feat: simulate packs and train the anomaly score`.

### Task 3: Raise alerts

**Files:** Create migration `0008_detection.py`, `backend/app/models/review.py`, `backend/app/services/alerts.py`; modify `services/verification.py`, `services/redemption.py`, `migrate.py`; tests `test_schema.py`, `test_migrate.py`, `test_alerts.py`

**Interfaces:**
- `suspicious_activities`: `id` uuid, `unit_id`, `rule_code`, `severity` (`HIGH`, `MEDIUM`, `LOW`), `anomaly_score` null, `model_version` null, `evidence` jsonb, `times` integer, `created_at`, `last_seen_at`, `investigation_id` null. Unique (`unit_id`, `rule_code`) where `investigation_id` is null.
- `investigations`: `id`, `unit_id`, `opened_by`, `status` (`OPEN`, `CLOSED`), `decision` null, `notes` text null, `opened_at`, `closed_by` null, `closed_at` null. Unique `unit_id` where `status` is `OPEN`. A CHECK makes a closed row have decision, notes, person and time, and an open one none.
- `GRANTS`: both SELECT and INSERT; UPDATE only of what changes (`times`, `last_seen_at`, `evidence`, `anomaly_score`, `model_version`, `investigation_id`; `status`, `decision`, `notes`, `closed_by`, `closed_at`). No DELETE.
- `alerts.load_pack(session, unit_id) -> Pack` reads the newest 500 checks. `alerts.after_check(session, unit_id) -> None` runs after the check is committed, in a transaction of its own with a time limit of 2 seconds in the database, and never raises.

- [ ] **Step 1: Write failing tests.** Each rule raises one row; a repetition raises `times` and `last_seen_at` only; two checks at the same moment give one row; after a case is closed old checks raise nothing and new ones do; a check with `NOT_REGISTERED` is never judged, and a refused pack is removed as before; every kind of failure (database, model file, rule) leaves the answer to the buyer equal; with 20,000 old checks of one pack the added time is within 50 ms of that with 500.
- [ ] **Step 2: Implement**, with a migration that can also be undone.
- [ ] **Step 3: Run** `bash app.sh test`; measure and report the time that detection adds to a check. **Commit** `feat: raise alerts from the buyers' checks`.

### Task 4: Tell the buyer

**Files:** Modify `schemas/verify.py`, `services/redemption.py`, `frontend/src/verify/{ask.ts,texts.ts,Result.tsx}`; tests `test_redeem.py`, `VerifyApp.test.tsx`

**Interfaces:** `CheckOut.unusual_activity: bool`, True only with `PASSED`. It is worked out **before** the code is sent to the ledger, so that a failure there uses up nothing. Checks before the pack's last closed case do not count. Asked again with the same key, it is worked out for the time of the use, so that the answer stays the same.

- [ ] **Step 1: Write failing tests.** Review Focus 1 on the API; other devices' wrong codes give the remark; a closed case `SUSPECTED_COPY` gives it and `NO_COPY_FOUND` does not; a repeated key gives the same answer although more checks were made since; no other result has it; the page refuses an answer without the field; the remark is the main heading with an icon in amber, `PASSED` stands below, as with "Expired"; axe at 375 px.
- [ ] **Step 2: Implement.** **Run** `bash app.sh test`, `npm run check`, `npm test`. **Commit** `feat: tell the buyer of unusual activity`.

### Task 5: Alerts and cases through the API

**Files:** Create `services/investigations.py`, `api/alerts.py`, `api/investigations.py`, `schemas/review.py`; modify `services/alerts.py`, `main.py`; tests `test_alerts_api.py`, `test_investigations.py`, `test_openapi.py`

**Interfaces** (all for the regulator):
- `GET /alerts`: one entry for each pack with an open alert: unit code, medicine, batch, highest severity, rules, latest score, first and last time, whether a case is open. Order: severity, score, last time.
- `GET /alerts/{unit_code}`: also for a pack without alerts. Pack, sale, use, open and settled alerts, the newest 100 checks with "Device A" and so on, and all cases.
- `GET /checks/{reference}`: the unit code, time and result; case and hyphen do not matter; 404 `NOT_FOUND`.
- `GET /investigations?status=`, `POST /investigations` with `unit_code` (409 `CASE_OPEN`), `POST /investigations/{id}/close` with `decision` and `notes` of 1 to 2,000 characters (409 `CASE_CLOSED`). Closing links the pack's open alerts to the case, in the same transaction.
- Audit entries `case.open` and `case.close`, without the notes.

- [ ] **Step 1: Write failing tests.** Each path refuses the three other roles and a person who is not signed in; the CSRF header is required; the order of the list; no device hash in any answer; two at once opening, and two closing; an alert raised while the case is being closed is either settled by it or stays open, and is never lost.
- [ ] **Step 2: Implement**, and generate the API description and the types of the pages.
- [ ] **Step 3: Run** `bash app.sh test`. **Commit** `feat: examine alerts and close cases`.

### Task 6: The regulator's pages

**Files:** Create `frontend/src/features/alerts/`, `frontend/src/features/cases/`; modify `pages.tsx`; tests beside them

**Interfaces:** Pages "Alerts" (`/alerts`, `/alerts/:code`) and "Cases" (`/cases`), for `REGULATOR` only, built from the present list, details, badge and window components.

- [ ] **Step 1: Write failing tests** with invented answers: loading, empty ("No alerts"), refused, session ended; each reason in plain words with its numbers; a reference typed with small letters and a hyphen; opening and closing a case; "already opened" and "already closed" show the present state; a lost answer is shown as "Outcome not known" and is checked by reading the pack again; text of a note is shown as text, never as HTML; the sentence on the score.
- [ ] **Step 2: Implement.** `SUSPECTED_COPY` offers a link to ask for a recall of the batch; nothing is asked automatically.
- [ ] **Step 3: Look at** both pages at 375, 768, 1024 and 1440 px. **Run** `npm run check` and `npm test`. **Commit** `feat: show alerts and cases to the regulator`.

### Task 7: The whole path and documentation

**Files:** Create `frontend/e2e/alerts.spec.ts`; modify `test/app.test.sh`, `README.md`, the design

- [ ] **Step 1: Write the browser test:** a sold pack passes; a second device gets "Code already used"; the regulator finds the pack by the reference and in the list, opens a case, closes it with a reason; the list no longer shows it; a further use lists it again; axe and page widths; once by keyboard. A second test shows the remark of Task 4 to a buyer. Each is seen failing once for a rule broken on purpose.
- [ ] **Step 2: Update `README.md`** (pages, API, training again, limits, what each container may read) **and the design** (status, the eight changes, sections 9 to 15, folder `ml/`).
- [ ] **Step 3: Run the exit test.** Expected: every command succeeds.

```bash
bash network/network.sh up
(cd gateway && npm ci && npm test)
(cd frontend && npm ci && npm run check && npm test)
bash app.sh test
bash app.sh test-ml
bash app.sh up && bash test/app.test.sh
bash app.sh test-ui
```

- [ ] **Step 4: Commit** `feat: follow one alert to a closed case`.

## Known limits to report

- Copies that nobody checks are not found. If a copy is checked before the genuine pack, the copy passes, and only the genuine buyer's check raises the alert.
- An honest buyer with cleared storage, another address or a second phone can raise R1, R4 and R6.
- Anyone with a photo of a label can raise alerts for that pack, and the "unusual activity" remark for its buyer. The remark is not a refusal.
- The model has learned invented behaviour. Whether it adds anything to the rules is open until Phase 7, and "little" is a valid result.
- Checks recorded before this phase are judged only when the pack is checked again.
- Alerts and cases can be changed by whoever controls the database.
