# What the evaluation of MediShield shows, and what it does not

This file explains the results in this folder: how they were obtained, what they show, what they do not
show, and how to repeat them. Three questions were asked.

| Question | Answer in short | Where |
| --- | --- | --- |
| How many copied packs does each part of the detection find, and how many honest packs does it warn about? | In the simulation, all rules find more copies than the scan rules alone, with many more false alarms. The anomaly score lowers F1 | sections 1 to 3 |
| How fast does the running system answer? | On one computer, about 2 s for a single write and less than 0.1 s for a single check | section 4 |
| Which test covers which requirement? | See [tests/tables.md](tests/tables.md) | section 5 |

**All results on detection are about simulated packs.** The project itself invented how buyers and copies
behave. The results compare parts of the system under these assumptions. They are not the accuracy of
MediShield in the real world, and no detection is complete.

A test (`ml/tests/test_documents.py`) compares the figures in this file with the stored results. The commits are named
as in the project's working copy; section 6 has their names in the public repository.

## 1. Detection: method

**The simulation.** A program simulates the sale of medicine packs and the checks by their buyers
(`ml/simulate.py`). Every number of this behaviour is in `ml/assumptions.toml` and was fixed before any rule
or model had been run on simulated packs. Each run has 2000 packs, and each pack is copied with a chance of
5 %. Of the buyers, 30 % check their pack. There are three kinds of attack: the label is copied without
knowing the scratch code (40 % of the attacks), label and code are copied after the code was used (40 %), or
label and code are copied and a copy is checked first (20 %).

**The systems.** Five systems judge the same packs.

| System | What can warn | Sees scratch codes, sale and use |
| --- | --- | --- |
| A: Serial lookup | nothing: it only looks up whether the code is registered | no |
| B: Scan rules | R4 (devices), R5 (scans) | no |
| C: Scan rules and score | R4, R5 and an anomaly score of its own | only the sale, through its score |
| D: All rules | R1 to R6 | yes |
| E: All rules and score | R1 to R6 and the anomaly score: **the application as it is** | yes |

A cannot warn about a copy of a registered code, by construction. Its result of 0 is expected and is no
finding. R7 is left out, because it shows changed data and not a copy.

**How a pack is counted.** A pack is judged after each of its checks, from what was known at that moment.
Once a system has warned, the warning stays. A copied pack with a warning is a true positive (TP), and
without one a false negative (FN), also if nobody ever checked a copy. An honest pack, which is one without
copies, is a false positive (FP) with a warning, and a true negative (TN) without one.

- Precision is the share of the warned packs that were copied.
- Recall is the share of the copied packs that were warned about.
- F1 joins the two: 2 TP / (2 TP + FP + FN).
- The false alarm rate is the share of the honest packs that were warned about.

**The order of the work.** Three separate groups of seeds were used, so that no run served two purposes.

1. The score was trained on the seeds 1000 to 1004.
2. On the tuning seeds 2000 to 2029, 100 combinations of three limits were tried for the system D, and the
   one with the highest mean F1 was taken. The same was done for B, C and E with their own limits. These
   are the *chosen values*. The *present values* are those of the application, fixed before any result.
3. The choice was committed. Only then were the test seeds 3000 to 3029 used, **once**, with the program of
   commit `5957c44`. The results were committed as `ed4a82a`. A later `--check` repeats the same calculation and
   chooses nothing.

**The rule for the score** was fixed before any result: the score adds to F1 only if the whole 95 % interval
of the mean difference between two systems on the same runs (Student's t) is above 0.

## 2. Detection: results

Unless a sentence says otherwise, every figure is the mean of 30 runs with the test seeds and the present
values. All tables, with the spread between the runs, are in [detection/tables.md](detection/tables.md) and
[detection/details.md](detection/details.md).

### Main result (simulated packs, seeds 3000 to 3029, 30 runs)

On average, a run had 99.0 copied packs and 1901.0 honest ones. Somebody checked a copy of 91.8 of the copied
packs, and 610.4 of the honest packs were checked.

| System | Copied packs found (TP) | Honest packs warned about (FP) | Precision | Recall | F1 |
| --- | --- | --- | --- | --- | --- |
| A: Serial lookup | 0.0 | 0.0 | none | 0.000 | 0.000 |
| B: Scan rules | 60.9 | 0.6 | 0.990 | 0.615 | 0.757 |
| C: Scan rules and score | 61.1 | 6.5 | 0.903 | 0.617 | 0.732 |
| D: All rules | 84.6 | 79.9 | 0.515 | 0.855 | 0.642 |
| E: All rules and score | 85.6 | 94.1 | 0.477 | 0.865 | 0.614 |

- **The scratch code and the use of it found more copies, and they cost many false alarms.** D
  found 84.6 copied packs and B 60.9, but D warned about 79.9 honest packs and B about 0.6. By F1, B is better
  than D.
- **The rule on the sale (R2) gave almost only false alarms.** It warned about 17.1 honest packs in a run and 0.5 copied
  ones, of which only 0.2 were found by no other rule of D. This comes from how the simulation is made (section 3)
  and does not show that the rule is useless.
- **In the application as it is, fewer than half of the warned packs were copied** (precision 0.477). Of the
  honest packs that somebody checked, a share of 0.154 got a warning.
- Most false alarms come from ordinary behaviour that the simulation assumes: a family member who scans the
  label too, a buyer with a new device, and a sale that is not recorded. An alert is therefore a reason to
  look, and no proof.

### The anomaly score lowers F1

| Mean difference, with its 95 % interval | In F1 | Extra copied packs found | Extra honest packs warned about |
| --- | --- | --- | --- |
| E minus D | −0.028 (−0.032 to −0.024) | +1.0 | +14.2 |
| C minus B | −0.025 (−0.029 to −0.021) | +0.3 | +5.9 |

By the rule that was fixed beforehand, the score does not add to F1. **It makes F1 worse**, both in E against
D and in C against B, because the few extra copies that it finds come with many more false alarms. It also puts
fewer copied packs at the top of the regulator's list: of the first 10 packs, 7.2 were copied when the score
was part of the order, and 9.4 when it was not.

This is a result on one model, trained on simulated packs. It does not show that no anomaly score could help.

### Other results

- **Kind of attack.** E found a share of 0.784 of the packs whose label alone was copied, 0.919 of those
  copied with the code after its use, and 0.919 of those of which a copy was checked first.
- **Severity.** If only warnings of severity Medium or High count, D and E are the same. They then found 81.4
  copied packs, warned about 38.8 honest ones and had an F1 of 0.742. This is below the 0.757 of B, but only
  narrowly.
- **Delay.** From the first check of a copy, E needed 3.0 checks of copies on average until its next warning, and B
  7.3. New evidence for a warning that was already open ends the delay too. The two means are over
  different packs, because those without such a warning are left out: E had 85.0 in a run and B 60.9.
- **Luck.** 7.1 of the 85.6 copied packs that E warned about had their warning before anybody had checked a
  copy, or although nobody ever did. Such a warning is right by luck.
- **Not found.** E did not warn about 13.4 copied packs in a run.

### Other assumptions

One assumption at a time was changed, with the present values. F1 was:

| Assumption | B | C | D | E |
| --- | --- | --- | --- | --- |
| As above | 0.757 | 0.732 | 0.642 | 0.614 |
| 1 % of the packs are copied | 0.747 | 0.635 | 0.280 | 0.253 |
| 10 % of the packs are copied | 0.756 | 0.745 | 0.756 | 0.740 |
| 10 % of the buyers check | 0.271 | 0.270 | 0.598 | 0.598 |
| 60 % of the buyers check | 0.918 | 0.865 | 0.537 | 0.503 |
| 20 % of the attacks are without a known code | 0.779 | 0.752 | 0.661 | 0.633 |
| 80 % of the attacks are without a known code | 0.716 | 0.694 | 0.602 | 0.581 |

Whether B or D has the higher F1 depends on the assumptions. If few buyers check, D is clearly better. In none
of these cases is it shown that the score raises F1. When 10 % of the buyers check, no effect is shown, and in
all other cases the score lowers it.

### Present and chosen values

| System | Values | R3: wrong codes | R4: devices | R5: scans | Score: percentile | TP | FP | F1 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| B: Scan rules | Present | – | 4 | 6 | – | 60.9 | 0.6 | 0.757 |
| B: Scan rules | Chosen | – | 3 | 8 | – | 75.1 | 4.7 | 0.839 |
| C: Scan rules and score | Present | – | 4 | 6 | 99 | 61.1 | 6.5 | 0.732 |
| C: Scan rules and score | Chosen | – | 3 | 8 | 99.5 | 75.2 | 7.6 | 0.826 |
| D: All rules | Present | 3 | 4 | 6 | – | 84.6 | 79.9 | 0.642 |
| D: All rules | Chosen | 2 | 4 | 8 | – | 87.9 | 82.4 | 0.652 |
| E: All rules and score | Present | 3 | 4 | 6 | 99 | 85.6 | 94.1 | 0.614 |
| E: All rules and score | Chosen | 2 | 3 | 8 | 99.5 | 88.6 | 88.6 | 0.641 |

The chosen values gave a higher F1 for every system on the test seeds too. **In every system, at least one
chosen value lies at an edge of the values that were tried**, so a better one may lie beyond. The list of
values was fixed in the plan and was not widened. The application still has the present values;
[decision.md](decision.md) is about whether to change them.

## 3. Detection: what the results do not show

**The behaviour is invented.** No real buyer, medicine or copy was observed. If real people check more often,
lend their packs or make more mistakes, all figures change.

**The same people wrote the rules and the simulation**, and the present values of the rules were already known
when the simulation was written. Fixed seeds, and values and rules of judging that were fixed beforehand, reduce
this problem. They do not remove it.

**30 runs show only the spread by chance** within one set of assumptions, and not whether the assumptions are
right. The changed assumptions above show a little of that.

**Some simplifications favour one side:**

- At most four devices see an honest pack in the simulation, and all four together are very rare. This favours
  R4, which counts devices, and with it B and C most. Real honest packs may pass through more hands.
- Checks more than about 210 days after the sale are nearly always those of copies. This could favour the score,
  which knows the age of the sale. In these runs the score alone warned about no pack at such an age.
- The sale of a pack whose code was copied is never recorded late, and a copy with an unknown code is never
  checked before the genuine pack is sold. Nobody enters the right code for such a copy either. So a copy never sets
  off R2, the rule on the sale, although R2 still warns about honest packs. This weighs against D and E. Real sales
  need not be so orderly.
- Other shares weigh against D and E, such as the 4 % of honest packs without a recorded sale when the buyer
  checks. They too are the project's own guess.

**A pack counts as found even if a buyer's own second phone caused the warning.** The count asks whether a
copied pack was warned about, and not whether the warning came from the copy.

**Some things were not simulated:** checks that are answered without the pack being judged, because too many came
at once or the database was slow (section 4); the closing of a case, after which the counting starts again; the
regulator who works through the list day by day (the list was taken once, at the end of each run); recalled packs;
records that do not match; and outcomes that are not known.

**Some things were chosen after the results were known:**

- the selection and the wording of what this file and the tables call seen;
- the limit for the words "only narrowly": a difference in F1 of less than 0.02;
- figures of `test.json` that no table shows. In this folder these are the differences in
  [decision.md](decision.md) between the application as it is and each choice with chosen values, between the two sets
  of values of D, and between E with the chosen and D with the present ones. They were worked out later from the stored
  runs.

**The test seeds are used up.** Whoever changes the system because of these results cannot prove the change with
the same seeds. That needs seeds that nobody has looked at, and a plan that is fixed first.

## 4. Times of the running system

**Method.** `test/measure.py` sent requests to the running system: registration, shipment, sale, use of a code
and check of a label. It counted the time from sending to the complete answer. The complete run took 8.9 minutes
at commit `686ac45`, on a cloud computer with 4 processors and 15.7 GiB of memory. All tables, also
those of a short trial run before it, are in [performance/tables.md](performance/tables.md). No target had been set.

| Request | At the same time | Median | 95th percentile | Complete in a second |
| --- | --- | --- | --- | --- |
| Sale of a pack | 1 | 2069 ms | 2082 ms | 0.48 |
| Sale of a pack | 8 | 2203 ms | 2241 ms | 3.06 |
| Sale of a pack | 16 | 496 ms | 2188 ms | 11.17 |
| Use of a scratch code | 1 | 2126 ms | 2141 ms | 0.47 |
| Use of a scratch code | 16 | 875 ms | 2336 ms | 8.93 |
| Check of a label, unused pack | 1 | 43.5 ms | 51.2 ms | 22.90 |
| Check of a label, unused pack | 8 | 138 ms | 177 ms | 55.59 |
| Check of a label, unused pack | 32 | 617 ms | 1061 ms | 46.26 |

**Why a write is faster when many come at once.** The ledger collects writes in a block and closes it after 2 s,
or as soon as it holds 10 writes. A single write therefore waits for the 2 s to pass. With 16 at the same time a
block is often full before that, so the median falls; 8 at the same time do not fill a block and wait as long as
one. The 95th percentile stays above 2 s, because some writes are still in a block that is not full: above all the
last ones of each round, when no more requests follow. With a steady flow their share could be another. The wait is a
setting of the network, and not the time that the work takes.

**A check does not write to the ledger** and has no such wait. More checks at once share the same processors: from
4 at the same time on, between 46 and 56 were complete in a second, and each one waits longer. One buyer alone,
through the web server with its encryption, had a median of 48.8 ms.

**What these times do not show:**

- **Four organisations share one computer**, with the database and the measuring program. Between real
  organisations there would be a network, which takes longer, and each would have its own computer.
- They hold for this computer only. They are not compared with the published figures of other systems.
- Except for the buyer alone, requests went past the web server and its limit of 5 checks a second for one address.
- **Under load, some checks are answered without the pack being judged:** 13 of the 2307 checks in this run. The
  buyer's result does not depend on it, but an alert can be missing until the next check of the pack. The run stored
  only their number, not at which load it happened. The simulation of sections 1 to 3 does not have this.
- Each worker sent its next request after its last answer. What happens when more and more requests arrive was not
  measured.
- The camera, the page and a phone's network are not in the times.

## 5. Requirements and their tests

[tests/tables.md](tests/tables.md) links each requirement of the design (F1 to F10, N1 to N6) and each security case
(S1 to S7) to the tests that cover it, and says what nobody tested. The requirement F1 has nothing to do with the
measure F1 above. The number of tests, the date of the run and its result are only there. If a test did not run, the
first lines of that file say so. A passed test shows what it does, and not that a requirement is met in every case or
that the system is secure.

## 6. How to repeat the results

Run these in Ubuntu, in the project folder. They need no Docker, change no file and send nothing to the running
system.

```bash
bash app.sh evaluate tune --check     # tries all values on the tuning seeds again
bash app.sh evaluate test --check     # works out the results on the test seeds again
bash app.sh evaluate tables --check   # makes the tables and charts again
bash app.sh measure --tables --check  # makes the tables of the times again from the stored times
bash app.sh evidence --tables --check # makes the tables of the tests again from the stored run
```

The first three compare every byte with the stored files. `evaluate test --check` needs a folder without uncommitted
changes outside `results/detection/`. Equal bytes were tried on one computer only; on another one the bytes of a chart
can differ. The last command ends with an error as long as the stored run is not complete.

**The version of Python counts.** The stored results name Python 3.12.3, and `tune --check` and `test` refuse any other,
also another 3.12. `ml/.python-version` makes uv take or fetch exactly this one. If a command says that the choice was
made with other versions, correct the version. **Do not run `tune` without `--check` because of that message**: it
would replace the choice that was fixed before the test.

**The names of the commits.** The results name the commits of the project's working copy. The public repository has the
same commits in the same order, but it names objects by SHA-256, so each commit has another name there:

| Step | Working copy | Public repository |
| --- | --- | --- |
| Program of the tuning | `0f9bfcc` | `a7c4313` |
| Choice committed | `79e275e` | `9e79875` |
| Program of the test | `5957c44` | `5b9d86d` |
| Results of the test committed | `ed4a82a` | `bfc7663` |
| Program of the times | `686ac45` | `455cb8a` |
| Program of the last run of all tests | `bc74be1` | `b27f32b` |

For the run of all tests, [tests/tables.md](tests/tables.md) names the commit of the working copy. Its name in the public
repository is known only after that commit is published, so it is in this table only if it was added later.

A new measurement of times, `bash app.sh measure`, and a new run of all tests, `bash app.sh evidence`, **add data to the
ledger for ever**. Read "Times of the running system" and "Requirements and their tests" in the [README](../README.md)
first. New times will differ from the stored ones.

| File | What it holds |
| --- | --- |
| `detection/tuning.json`, `detection/test.json` | every combination that was tried, and every figure of every run |
| `detection/tables.md`, `detection/details.md`, four charts | made from these two files |
| `performance/*.json`, `performance/tables.md` | every single time, and the tables made from them |
| `tests/evidence.json`, `tests/tables.md` | the last run of all tests, and the tables made from it |
| `decision.md` | what the project owner has to decide |
