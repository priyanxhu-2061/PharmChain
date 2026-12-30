# Decision: the anomaly score and the rule values

For the project owner. **Nothing has been changed.** The application works as before. All figures here are about
**simulated** packs, whose behaviour the project invented. They are means of 30 runs with 2000 packs each, of which
about 99.0 were copied. [README.md](README.md) explains them.

| Anomaly score | Rule values | Copied packs found | False alarms | F1 | Compared with today |
| --- | --- | --- | --- | --- | --- |
| **as today** | **present** | 85.6 | 94.1 | 0.614 | – |
| gives no alert | present | 84.6 | 79.9 | 0.642 | −1.0 copies, −14.2 false alarms |
| as today | chosen | 88.6 | 88.6 | 0.641 | +3.0 copies, −5.5 false alarms |
| gives no alert | chosen | 87.9 | 82.4 | 0.652 | +2.3 copies, −11.6 false alarms |

False alarms are honest packs with a warning. A higher F1 is better. Means are rounded, so a difference can be 0.1
away from the columns. With the score in the order of the regulator's list, 7.2 of the first 10 packs were copied,
and without it 9.4 (present values).

| Value | Present | Chosen, with score | Chosen, without |
| --- | --- | --- | --- |
| R3: wrong codes in 24 hours | 3 | 2 | 2 |
| R4: devices | 4 | 3 | 4 |
| R5: scans in 10 minutes | 6 | 8 | 8 |
| Limit of the score (percentile) | 99 | 99.5 | – |

## Question 1: What happens to the anomaly score?

- **Keep it as it is.** No work. The reports must say that it lowered F1 in the simulation.
- **Change its use.** A page still shows the score, but it gives no alert and does not order the list. This needs changes
  in the API, the pages, their tests and the documents. The model is not trained again.
- **Remove it.** Same figures, more work: the model and its training go too. Goal 3 of the design names Isolation Forest
  and must change. Check what your reports promise.

## Question 2: Which rule values?

- **Keep the present ones.** No work.
- **Take the chosen ones.** Without the score: +3.3 copies and +2.6 false alarms. This needs new values in the rules, new
  tests and documents, and with the score a new model file. R3 and R4 also decide when a **buyer** reads "Unusual
  activity". How often honest buyers would then read it was not measured.

## Recommendation (you decide)

**Change the use of the score, and keep the present rule values.** The score found 1.0 more copies in a run, but
gave 14.2 more false alarms and pushed copied packs down in the list. If it is only shown, the project keeps the
method. The chosen rule values were a little better, but the gain is small, it rests on invented habits such as
typing mistakes, and some of the values lie at the edge of what was tried. If you have no time for a change, keep
everything and report the result honestly: that is a good outcome too.

**A change that is made because of these results cannot be proved with the same test seeds.** Each change therefore
needs a new evaluation: first write down the plan, then use seeds that nobody has looked at, such as 3030 to 3059.
