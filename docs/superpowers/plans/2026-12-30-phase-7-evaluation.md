# Phase 7: Evaluation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Measured, repeatable answers to four questions: how many simulated copied packs each part of the system finds, how many honest packs it warns about, how fast the real system answers, and which requirement each test covers.

**Architecture:** `ml/evaluate.py` replays simulated packs check by check through the same rules and score as the API, and counts warnings for five systems. Values are chosen on tuning seeds, committed, and only then used on the test seeds. A second tool measures times on the running system. All output is stored in `results/`, and tables are made from it by code.

**Tech Stack:** As in Phase 6. New, in `ml/` only: matplotlib 3.11.2 for the charts. The API, the pages, the gateways and the contract get no new package.

**Spec:** `docs/superpowers/specs/2026-12-23-medishield-design.md` (sections 1, 2, 11, 12, 15 and 16)

**Tried before this plan was written** (30 December 2026, on the project's cloud computer). No detection figure was worked out or looked at:

| Question | Result |
|---|---|
| How long does it take to judge one run of 2,000 packs after every check? | About 0.2 s for 2,992 checks (training seed 1000) |
| Does the limit of 500 checks for one pack matter in the simulation? | Not in that run: the most was 30 |
| Can the check be measured without the web server's limit of 5 requests a second? | Yes, at the API's own port 8000, which only this computer reaches |
| Do the dependency audits run here? | Yes. `npm audit` (gateway, frontend, contract) and `pip-audit` (API) knew of no vulnerability on that day |

## Scope

| Built here | Not built here |
|---|---|
| Comparison of five systems on simulated packs, with variations | Any statement about real buyers, medicines or copies |
| Choice of rule values on tuning seeds, reported beside the present ones | A change of the rules or the model in the application: the owner decides after reading the results |
| Times of the real system on this computer, and a command for the demonstration computer | A target for speed, or tuning of Fabric |
| A table that links each requirement and security case to its tests | A security test by outsiders |
| Tables and charts for the report | The project reports themselves (Phase 8) |

## What is compared

| | System | What it sees |
|---|---|---|
| A | Serial lookup: is the code registered? | The label only. It never warns about a copied valid code, by construction |
| B | Scan rules: R4 and R5 | Scans and devices, as if labels had no scratch code |
| C | B and an anomaly score | The same. Its model is trained for this purpose, without the features `wrong_codes` and `scans_after_use` |
| D | All rules, R1 to R6 | Also codes, sale and use |
| E | D and the anomaly score: **the application as it is** | The same, with the stored model a95576324ff9 |

For B and C, every entry of a code and every use is removed from the simulated pack before it is judged. R7 is left out, because it shows changed data and not a copy.

**How a pack is counted.** It is judged after each of its checks, from what was known then. Once a system has warned, the warning stays, as in the application. No case is closed.

| | Warned | Not warned |
|---|---|---|
| **Copied pack** | TP | FN, also if nobody ever checked a copy |
| **Honest pack** | FP | TN |

**What is reported**, for every system, as mean, standard deviation, smallest and largest over 30 seeds:

- TP, FP, TN, FN, precision, recall, F1 and false alarm rate over all packs. Precision without any warning is "none" and never 0 or 1.
- Recall for each kind of attack, and recall over the copied packs of which at least one copy was checked.
- False alarm rate over honest packs that somebody checked.
- The same for warnings of severity High only, and Medium or above (B, D and E).
- For each rule: how many copied and how many honest packs it warned about.
- Warnings about a copied pack before any copy had been checked. They are right by luck, and are counted separately as well.
- Days, and checks of copies, from the first check of a copy to the first warning from then on.
- How many of the first 10, 20 and 50 packs in the regulator's list are copied: ordered by severity and score, as the application does, and by severity and last time only.

**Does the score add anything?** The answer is fixed now. E minus D, and C minus B, are worked out for each seed. The score "adds" to F1 only if the 95 % interval of the mean difference (Student's t, 29 degrees of freedom) lies above 0. The extra copies found and the extra false alarms are given in any case.

## Choosing values

On the tuning seeds 2000 to 2029, for B, C, D and E each:

| Value | Tried | Present |
|---|---|---|
| R3: wrong codes in 24 hours | 2, 3, 4, 5 | 3 |
| R4: devices | 2, 3, 4, 5, 6 | 4 |
| R5: scans in 10 minutes | 3, 4, 5, 6, 8 | 6 |
| Score limit: percentile over the honest packs of the training | 90, 95, 97, 99, 99.5 | 99 |

Chosen is the combination with the highest mean F1. If several are equal, the one that differs from the present values in the fewest places; then the first in the order of the table. The choice is committed before any test seed is used. The report gives **both** results on the test seeds: with the present values, which is the main result, and with the chosen ones.

## Variations

One at a time, on the same 30 test seeds, with the present values and without a new training:

| Assumption | Present | Also |
|---|---|---|
| Packs that are copied | 5 % | 1 %, 10 % |
| Buyers who check | 30 % | 10 %, 60 % |
| Attacks without a known code (`LABEL_ONLY`); the other two keep their proportion | 40 % | 20 %, 80 % |

**What to expect.** From the assumptions alone, worked out by hand: about 570 honest packs in a run are checked. A family member's scan (R6), a buyer's new device (R1, R6) and a sale that was not recorded (R2) give roughly 14 % of them a warning, or about 80 packs, against 100 copied packs. So even if every copied pack were found, about half of all warnings would be false. That would be no fault of the measurement. It is the price of these rules, and it goes into the report.

## Changes to the approved design

These need the project owner's agreement. Task 6 records them in design section 16.

| # | Change | Reason |
|---|---|---|
| 1 | A fifth system: all rules without the score (D). The full system becomes E | Design section 12 compares only the full system, so nobody could see what the score adds to all rules |
| 2 | A pack is judged after every check and a warning stays | The application does this. Judging only at the last check would hide false alarms that end by themselves |
| 3 | Results for each severity, and the first 10, 20 and 50 of the list | The regulator works from the top of a list. The score only orders packs of equal severity |
| 4 | Values are chosen by one rule fixed here, and shown beside the present ones. The application stays as it is | The present values were fixed before any result. A change is the owner's decision |
| 5 | One folder `results/` for all output, in place of `ml/results/` | Times and test evidence do not belong to `ml/` |
| 6 | matplotlib in `ml/` | Charts for the report, made from the stored results |

**One lasting effect, which also needs agreement.** The measurement of times uses the real ledger and database. Each complete run adds up to 2,500 packs named `PERF-…`, their shipments, sales and uses. **They can never be removed from the ledger**, except by deleting the whole system with `clean`. Task 4 makes one complete run and one short trial run on this cloud computer. On your own computer nothing is measured unless you start it.

## Global Constraints

- All Global Constraints of the plans of Phases 3 to 6 still apply.
- Every result says that it is about simulated behaviour with the project's own assumptions. No text calls it the accuracy of MediShield in the real world, and none says that detection is complete.
- No figure is typed by hand. Tables in `results/`, README and design are made or checked by code from the stored output.
- `ml/assumptions.toml`, `backend/app/detection/` and `model.json` are not changed. The variations are in `ml/evaluation.toml`.
- Test seeds: 3000 to 3029. Only `evaluate.py test` uses them. It refuses to run if the working tree has changes or `results/detection/tuning.json` is missing or was made with other code or settings. Tests of the code use training seeds.
- If a fault is found after the test seeds were used, it is corrected, the run is repeated, and the report names the fault and both results.
- A bad or dull result is reported like a good one.
- Each detection output names the hashes of the code and settings it was made with, the versions and the seeds, but not the commit, which would change the file. The commit goes into the message and `results/README.md`. A repeated run on the same computer gives the same bytes. Outputs with times name the commit.
- Times are never compared with other systems' published figures.

## Review Focus

1. Something from after the moment of judging reaches a rule or the score, for example that the pack was used later. Expected: the result of a check never depends on later ones. (Task 1)
2. A scan system (B, C) learns of a code or a use in an indirect way. Expected: it gives the same for two packs that differ only in codes. (Task 1)
3. A run or an attack has no warning, or no copied pack. Expected: "none" with the number of runs that have a value, and no division by zero. (Task 1)
4. The computer that measures is itself the limit, or an answer 429, 202 or 503 counts as fast success. Expected: only complete answers count, and all others are listed. (Task 4)
5. Somebody reads one table alone. Expected: its own heading says simulated, which seeds and which computer. (Tasks 3, 4, 6)

## File Structure

| File | Responsibility |
|---|---|
| `ml/evaluation.toml` | Systems, values to try, variations, numbers of seeds |
| `ml/replay.py` | One pack through its checks: what each rule and score reached, and when |
| `ml/measures.py` | From warnings to figures: counts, means, intervals, order of the list |
| `ml/evaluate.py` | The commands `tune`, `test` and `tables` |
| `ml/charts.py` | Charts from the stored results |
| `ml/scan-only-model.json` | The model of system C. Never read by the API |
| `docs/replay-vectors.json` | Packs and expected rules, which the API's own tests also judge |
| `test/measure.py`, `test/evidence.toml` | Times of the running system; requirement to tests |
| `results/{detection,performance,tests}/` | Stored output, tables and charts; `results/README.md` explains them |

---

### Task 1: Replay and measures

**Files:** Create `ml/evaluation.toml`, `ml/replay.py`, `ml/measures.py`, `ml/scan-only-model.json`, `docs/replay-vectors.json`, `ml/tests/test_{replay,measures}.py`, `backend/tests/test_replay.py`; modify `ml/train.py`

**Interfaces:**
- Consumes: `simulate.run`, `rules.judge`, the counting functions of `rules.py`, `features.of`, `forest.load`
- Produces: `replay.peaks(simulated, model) -> Peaks` (for each rule and the score, the highest value reached and each moment at which it rose), `replay.without_codes(pack) -> Pack`, `measures.warned(peaks, system, values) -> Warning | None` (time, severity, rules), `measures.figures(warnings) -> Figures`, `measures.spread(values) -> Spread` (mean, sd, min, max, n; "none" left out), `measures.difference(first, second) -> Interval`

- [ ] **Step 1: Write failing tests:** for 200 packs of seed 1000, the warnings from `peaks` with the present values equal those of `rules.judge` and `Forest.score` after every check; cutting a pack after check *n* does not change what was reached at *n*; a pack used later is judged as unused before; `without_codes` gives the same for two packs that differ only in codes and use; hand-counted examples for each figure, also without warnings, copied packs or checked packs; the interval against a worked example.
- [ ] **Step 2: See them fail,** then implement. The limits for rules are arguments here, never changed in `rules.py`.
- [ ] **Step 3: Train the model of system C** with the seeds, trees and limit of `train.py`, on packs without codes. `train.py` must still write byte-equal files for the API.
- [ ] **Step 4: Write `docs/replay-vectors.json`** from seed 1000 (20 packs, all three attacks, each of R1 to R6 at least once). `backend/tests/test_replay.py` stores these checks in the test database one by one, calls the application's `judge_pack` after each, and compares the open alerts. So the simulation is shown to measure what really runs.
- [ ] **Step 5: Run `bash app.sh test-ml` and `bash app.sh test`.** Commit `feat: replay simulated packs through each system`.

### Task 2: Choose the values

**Files:** Create `ml/evaluate.py`, `results/detection/tuning.json`, `ml/tests/test_evaluate.py`; modify `app.sh`

**Interfaces:**
- Consumes: Task 1
- Produces: `bash app.sh evaluate tune|test|tables [--check]`; `tuning.json` with every combination, its mean F1, and the choice for B, C, D and E

- [ ] **Step 1: Write failing tests:** the choice in made-up tables, with ties; `tune` refuses other seeds than 2000 to 2029; `test` refuses changes in the working tree, a missing choice, and a choice made with other code or settings; `--check` works everything out again and fails if one byte differs.
- [ ] **Step 2: Implement, commit** `feat: choose values on the tuning seeds`.
- [ ] **Step 3: Run `bash app.sh evaluate tune`,** then again with `--check`. Commit the output alone: `docs: fix the chosen values before the test`.

### Task 3: The test

**Files:** Create `results/detection/{test.json,tables.md,*.svg}`, `ml/charts.py`, `ml/tests/test_charts.py`; modify `ml/pyproject.toml`, `ml/uv.lock`

**Interfaces:**
- Consumes: Task 2
- Produces: `tables.md` with one table for each point of "What is reported", "Choosing values" and "Variations"; charts as SVG and PNG: precision and recall of the five systems, recall by attack, false alarm rate by system, F1 over the three variations

- [ ] **Step 1: Write tables and charts with failing tests,** using results of training seeds in a temporary folder. Each heading names "simulated", the seeds and the number of runs. The charts are readable in black and white and for colour-blind readers. Commit `feat: tables and charts of the evaluation`.
- [ ] **Step 2: Stop until Tasks 1 and 2 and step 1 are reviewed and corrected,** because a fault found later would mean using the test seeds twice. Then run `bash app.sh evaluate test` once. Note the commit and the time.
- [ ] **Step 3: Check the output against itself:** TP + FN = copied packs and FP + TN = honest packs in each run; E warns about every pack that D warns about; A never warns. Run `--check`.
- [ ] **Step 4: Name what favours a system in the simulation:** packs that only `SCORE` found, by age of the sale (above and below 210 days); warnings by luck. Write what was seen in `tables.md` in at most ten sentences, each with its figure.
- [ ] **Step 5: Commit** `docs: results on the test seeds`.

### Task 4: Times of the running system

**Files:** Create `test/measure.py`, `backend/tests/test_measure.py`, `results/performance/*`; modify `app.sh`

**Interfaces:**
- Produces: `bash app.sh measure [--short]`. It says how many packs it will add for good, and goes on only after the user has typed `measure`

| Measured | How |
|---|---|
| Registration of 1, 10, 50 and 100 packs in one request | 10 requests each |
| Shipment and acceptance of 10 and 100 packs | 10 each |
| Sale of a pack; use of a code | 1, 4, 8 and 16 at the same time, 30 to 100 requests each; also committed transactions in a second |
| Check of a label, for an unused and a used pack | 1, 4, 8, 16 and 32 at the same time, 200 each |
| Time to judge a pack with 1, 50 and 500 checks | 200 each, in the test database |

- [ ] **Step 1: Write failing tests:** median and 95th percentile; a 202, 429, 503 or lost answer is counted as such and never as a time; a level with fewer than 20 complete answers has no 95th percentile; the question is asked and "no" changes nothing.
- [ ] **Step 2: Implement.** Requests go to port 8000 on this computer, each user keeps a session, no secret is printed or stored. Each level is run three times in changed order. The output holds processor, memory, versions, block settings (2 s or 10 transactions), rows and heights before, and the load of the measuring program itself.
- [ ] **Step 3: Run `--short`, then the complete run** with nothing beside it, at most 20 minutes. Write the tables from the output. Say plainly that a single write waits up to 2 s for its block, that four organisations share one computer here, and that the check was measured without the web server's limit.
- [ ] **Step 4: Commit** `feat: measure the running system`.

### Task 5: Evidence for each requirement

**Files:** Create `test/evidence.toml`, `test/evidence.py`, `results/tests/*`; modify `app.sh`; add tests where one is missing

**Interfaces:**
- Produces: `bash app.sh evidence`, which runs the suites with a report file, joins their results with `evidence.toml`, and writes one table: F1 to F10, N1 to N6 and the seven security cases of design section 12, each with its tests, the level and the result of this run

- [ ] **Step 1: Find the tests for each line.** The seven security cases are: another organisation's token at a gateway; going past the API with another organisation's certificate; an edited database row; a sale twice; two uses at once; a repeated code; too many requests. Write what is missing as a failing test and add it.
- [ ] **Step 2: Implement the join.** It fails for a line without a test, a test that does not exist, or one that did not run. "Not tested here" is a permitted entry with a reason, for example a real phone.
- [ ] **Step 3: Record the dependency audits** (`npm audit`, `pip-audit`) with date and versions, and the names of all containers with their open ports.
- [ ] **Step 4: Run it and commit** `feat: link requirements to their tests`.

### Task 6: Documentation and exit test

**Files:** Create `results/README.md`; modify `README.md`, the design

- [ ] **Step 1: Write `results/README.md`:** method, results, what they do not show, how to repeat them, in formal simple English so that the report can use it. It must name: the simulated behaviour is invented; the same people wrote the rules and the simulation; sales older than about 210 days occur only with copies; the sale of a pack whose code was copied is never recorded late; a pack counts as found even if a buyer's own second phone caused the warning; skipped judgements and closed cases are not simulated; one computer.
- [ ] **Step 2: Update README** (commands, limits, the line "not measured") **and the design** (status, sections 11, 12, 14, 15, 16). A test compares every figure in both with `results/`.
- [ ] **Step 3: Write a decision paper of at most one page for the owner:** present and chosen values side by side, extra copies found, extra false alarms, and what a change would need. No change is made.
- [ ] **Step 4: Run the exit test.** Expected: every command succeeds, and the results come out again byte for byte.

```bash
bash network/network.sh up
(cd gateway && npm ci && npm test)
(cd frontend && npm ci && npm run check && npm test)
bash app.sh test
bash app.sh test-ml
bash app.sh evaluate tune --check
bash app.sh evaluate test --check
bash app.sh up && bash test/app.test.sh
bash app.sh test-ui
bash app.sh evidence
```

- [ ] **Step 5: Commit** `docs: what the evaluation shows and what it does not`.

## Known limits to report

- All detection figures are about simulated behaviour. They say how the layers compare under these assumptions, and nothing about real buyers.
- The assumptions, the rules and the evaluation come from the same project. Fixed seeds and values chosen beforehand reduce this problem, but do not remove it.
- 30 seeds show the spread by chance within one set of assumptions. They do not show whether the assumptions are right. The variations show a little of that.
- The times are from one cloud computer with 4 processors that also runs the measuring program. A real network between organisations would be slower.

**After this phase:** Phase 8: reports, diagrams, demonstration and viva preparation.
