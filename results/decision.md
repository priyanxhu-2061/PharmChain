# Decision: the anomaly score and the rule values

For the project owner. **Nothing has been changed.** All figures are about **simulated** packs, whose behaviour the
project invented: means of 30 runs with 2000 packs each, about 99.0 of them copied ([README.md](README.md)).

| Anomaly score | Rule values | Copied packs found | False alarms | F1 | Against today |
| --- | --- | --- | --- | --- | --- |
| **as today** | **present** | 85.6 | 94.1 | 0.614 | – |
| gives no alert | present | 84.6 | 79.9 | 0.642 | −1.0 copies, −14.2 alarms |
| as today | chosen | 88.6 | 88.6 | 0.641 | +3.0 copies, −5.5 alarms |
| gives no alert | chosen | 87.9 | 82.4 | 0.652 | +2.3 copies, −11.6 alarms |

| Rule values | R3: wrong codes in 24 hours | R4: devices | R5: scans in 10 minutes | Score limit (percentile) |
| --- | --- | --- | --- | --- |
| present | 3 | 4 | 6 | 99 |
| chosen, with score | 2 | 3 | 8 | 99.5 |
| chosen, without | 2 | 4 | 8 | – |

**F1 weighs a missed copy like a false alarm**, which is an honest pack with a warning. If missing a copy is
worse for you, look at the copies first. (Means are rounded.)

## Who would choose which?

- **Fewest false alarms:** no alert from the score, present values.
- **Most copies found:** score as today, chosen values. Against today, 3.0 more copies and 5.5 fewer
  false alarms. Against the first option, 4.0 more copies, 8.7 more false alarms and as good an F1.
- **Highest F1:** no alert from the score, chosen values.
- **No work:** keep everything, and report honestly that the score lowered F1.

## What is the work?

- **Score only shown:** no alert, no part in the order of the list (`services/alerts.py`); also texts and tests. The
  regulator's page of a pack shows it only if a rule warned, as it is stored with alerts. Open `SCORE` alerts stay
  until their case is closed.
- **Score removed:** same figures, more work: also the model, its training, two database columns with constraints and
  rights (new migration, `migrate.py`), and goal 3 of the design. Check what your reports promise.
- **Chosen values:** `detection/rules.py`, tests and texts; with the score also `ml/train.py` and a new model file.
  R3 and R4 also decide when a **buyer** reads "Unusual activity". How often honest buyers would was not measured.
- After a removal or with the chosen values, the stored results can be repeated only from the old commit.
- **Proof:** these test seeds cannot prove a change that was made because of them. That needs a new plan, then unused
  seeds such as 3030 to 3059, set in the code (`ml/evaluate.py`).

## Recommendation (you decide)

**Only show the score, and keep the present rule values.** This gives the fewest false alarms and a cleaner list: 9.4
of its first 10 packs were copied, against 7.2 with the score in the order. It costs 1.0 copies in a run. Without the
score, the chosen values gain little (+3.3 copies, +2.6 false alarms), and some lie at the edge of what was tried.
