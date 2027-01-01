# Which copied packs does each part of the detection find? (simulated packs, seeds 3000 to 3029, 30 runs)

## What was measured (simulated packs, seeds 3000 to 3029, 30 runs)

A computer program simulated the sale of medicine packs and the checks by their buyers. Some packs were copied. Five systems judged the same packs after every check. E is the application as it is. A only looks up whether a code is registered, so by construction it never warns about a copy of a registered code.

| System | Rules | Sees scratch codes and use |
| --- | --- | --- |
| A: Serial lookup | none | no |
| B: Scan rules | R4, R5 | no |
| C: Scan rules and score | R4, R5, score | no |
| D: All rules | R1, R2, R3, R4, R5, R6 | yes |
| E: All rules and score | R1, R2, R3, R4, R5, R6, score | yes |

R1: code used again; R2: code without a recorded sale; R3: wrong codes; R4: devices; R5: scans; R6: scan after the use.

C and E know the time of the sale through their score. In the simulation, the sale of a pack whose code was copied is always recorded at once, which real sales need not be.

Each run has 2000 packs. On average, 99.0 of them were copied, and somebody checked a copy of 91.8 of these. Of the 1901.0 packs without copies, called honest here, 610.4 were checked. Once a system has warned about a pack, the warning stays.

Precision, recall, F1 and false alarm rate are shares from 0 to 1. Means are rounded, so sums of them can differ in the last digit. [details.md](details.md) has the smallest and the largest run for every figure.

## What this does not show (simulated packs, seeds 3000 to 3029, 30 runs)

The project itself made up how buyers and copies behave (`ml/assumptions.toml`). No real buyer, medicine or copy was observed. The figures compare the systems under these assumptions. They are not the accuracy of MediShield in the real world. The spread is that of chance between runs and does not show whether the assumptions are right.

The same people wrote the rules and the simulation. In it, at most four devices see an honest pack: that of its buyer, a new one of the same buyer, that of one family member, and that of somebody before the sale. The project assumed that each of the last three is seldom, so all four together are very rare. Every copy can add devices of its own. This favours R4, which counts devices and which B, C, D and E all have. B and C rest on it more, because they have only R4, R5 and, in C, the score. Real honest packs may pass through more hands.

Other assumptions weigh against D and E, which alone have R1, R2 and R6. Of the buyers who check, 10 % have a family member who scans the label too (R6), and 5 % check again with a new device (R1 and R6). Of the honest packs, 4 % have no recorded sale when the buyer checks (R2). Each of these can set off the rules named with it although nothing was copied. These shares, too, are the project's own guess, and the real ones may be higher or lower.

## What was seen, written after the results were known (simulated packs, seeds 3000 to 3029, 30 runs)

These sentences were written after the results were known, for the present values and the simulated packs only. Each figure is a mean over the runs.

1. D found more copied packs in a run than B (84.6 against 60.9, of 99.0), but it also warned about many more honest packs (79.9 against 0.6), and its F1 was lower (0.642 against 0.757).
2. The same was seen for E, the application as it is, against C: 85.6 against 61.1 copied packs, 94.1 against 6.5 honest packs, and an F1 of 0.614 against 0.732.
3. Of the three severity levels, D and E had the highest F1 if only Medium or High warnings count (the score's warnings are Low, so D and E are then the same): both then found 81.4 copied packs, warned about 38.8 honest packs and had an F1 of 0.742, against 0.642 (D) and 0.614 (E) with all warnings and 0.553 with High alone. This is still below the 0.757 of B, but only narrowly (difference 0.015, 95 % interval 0.001 to 0.029).
4. The score lowered F1, from 0.642 in D to 0.614 in E and from 0.757 in B to 0.732 in C, because the 1.0 and 0.3 more copied packs that it found in a run came with 14.2 and 5.9 more honest packs with a warning.
5. The score knows the age of a recorded sale, and in the simulation checks more than 210 days after the sale are nearly always those of copies, which could favour it. But in no run did the score alone warn about a pack at such an age, so this added no pack to those that the rules found. In E, it alone warned about 0.9 copied and 13.3 honest packs up to that age and about 0.1 and 0.9 without a recorded sale, and in C only about packs without a recorded sale (0.3 and 5.9).
6. The score also put fewer copied packs at the top of the regulator's list: of the first 10 packs of E, 7.2 were copied with the score in the order and 9.4 without it.
7. More copied packs had a warning that was right by luck (it came before anybody had checked a copy, or although nobody ever did) in D (6.0 of 84.6 copied packs with a warning) and E (7.1 of 85.6) than in B (0.03) and C (0.2).
8. In six further cases, one assumption was changed at a time, see “Other assumptions, with the present values”. Whether D or B had the higher F1 depends on the assumptions, and in the same way for E and C: when 10 % of the buyers check, it was D (0.598 against 0.271), when 10 % of the packs are copied, no difference is shown (0.756 against 0.756), and in the other four changed cases it was B.
9. In none of the six changed cases is it shown that the score raised F1: in five of them it lowered F1 both in E against D and in C against B, and when 10 % of the buyers check, no effect on F1 is shown.
10. E did not find 13.4 copied packs in a run: nobody had checked a copy of 6.5 of them, and a copy of the other 6.8 was checked but neither a rule nor the score warned. B did not find 38.1: nobody had checked a copy of 7.2 of them, and no rule warned about the other 30.9.

## Main results, with the present values (simulated packs, seeds 3000 to 3029, 30 runs)

The present values are the limits that the application uses. They were fixed before any result was known. Packs that nobody checked count too, as TN or FN. Precision is the share of the warnings that were right, and recall the share of the copied packs that were found. F1 joins the two: 2 TP / (2 TP + FP + FN). The false alarm rate is the share of the honest packs with a warning.

| System | TP | FP | TN | FN | Precision | Recall | F1 | False alarm rate |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A: Serial lookup | 0.0 ± 0.0 | 0.0 ± 0.0 | 1901.0 ± 9.0 | 99.0 ± 9.0 | none | 0.000 ± 0.000 | 0.000 ± 0.000 | 0.000 ± 0.000 |
| B: Scan rules | 60.9 ± 7.5 | 0.6 ± 0.7 | 1900.4 ± 9.0 | 38.1 ± 5.5 | 0.990 ± 0.011 | 0.615 ± 0.048 | 0.757 ± 0.037 | 0.0003 ± 0.0004 |
| C: Scan rules and score | 61.1 ± 7.3 | 6.5 ± 2.6 | 1894.5 ± 8.8 | 37.8 ± 5.4 | 0.903 ± 0.038 | 0.617 ± 0.046 | 0.732 ± 0.037 | 0.003 ± 0.001 |
| D: All rules | 84.6 ± 8.5 | 79.9 ± 8.8 | 1821.2 ± 12.0 | 14.3 ± 3.9 | 0.515 ± 0.038 | 0.855 ± 0.038 | 0.642 ± 0.034 | 0.042 ± 0.005 |
| E: All rules and score | 85.6 ± 8.4 | 94.1 ± 10.0 | 1807.0 ± 13.3 | 13.4 ± 3.7 | 0.477 ± 0.037 | 0.865 ± 0.036 | 0.614 ± 0.034 | 0.049 ± 0.005 |

Mean ± standard deviation of the runs. TP: copied packs with a warning. FP: honest packs (without copies) with a warning, which are false alarms. TN: honest packs without a warning. FN: copied packs without a warning. Higher is better for precision, recall and F1. Lower is better for the false alarm rate. “None” means that there was nothing to measure in any run, such as the precision without a warning. “(5 runs)” means that only 5 runs have a value, and the others are left out.

### Main results: smallest and largest run (simulated packs, seeds 3000 to 3029, 30 runs)

| System | TP | FP | TN | FN | Precision | Recall | F1 | False alarm rate |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A: Serial lookup | 0 to 0 | 0 to 0 | 1881 to 1919 | 81 to 119 | none | 0.000 to 0.000 | 0.000 to 0.000 | 0.000 to 0.000 |
| B: Scan rules | 39 to 76 | 0 to 2 | 1881 to 1919 | 27 to 51 | 0.968 to 1.000 | 0.481 to 0.697 | 0.650 to 0.816 | 0.000 to 0.001 |
| C: Scan rules and score | 41 to 76 | 2 to 12 | 1878 to 1913 | 27 to 50 | 0.806 to 0.966 | 0.506 to 0.697 | 0.641 to 0.783 | 0.001 to 0.006 |
| D: All rules | 64 to 100 | 65 to 95 | 1803 to 1843 | 8 to 21 | 0.451 to 0.590 | 0.790 to 0.918 | 0.574 to 0.703 | 0.034 to 0.050 |
| E: All rules and score | 65 to 101 | 73 to 112 | 1784 to 1829 | 7 to 19 | 0.404 to 0.541 | 0.802 to 0.924 | 0.548 to 0.669 | 0.038 to 0.059 |

Smallest to largest run. TP: copied packs with a warning. FP: honest packs (without copies) with a warning, which are false alarms. TN: honest packs without a warning. FN: copied packs without a warning. Higher is better for precision, recall and F1. Lower is better for the false alarm rate. “None” means that there was nothing to measure in any run, such as the precision without a warning. “(5 runs)” means that only 5 runs have a value, and the others are left out.

![Precision and recall of the five systems, simulated packs. Seeds 3000 to 3029, 30 runs of 2000 packs each. Present values.](precision-and-recall.svg)

![False alarm rate of the five systems, simulated packs. Seeds 3000 to 3029, 30 runs of 2000 packs each. Present values.](false-alarm-rate.svg)

## Recall by kind of attack, with the present values (simulated packs, seeds 3000 to 3029, 30 runs)

On average, a run had 40.1 packs for “Label copied, code not known”, 39.1 packs for “Label and code copied after use” and 19.7 packs for “Label and code copied, a copy checked first”.

| System | Label copied, code not known | Label and code copied after use | Label and code copied, a copy checked first |
| --- | --- | --- | --- |
| A: Serial lookup | 0.000 ± 0.000 | 0.000 ± 0.000 | 0.000 ± 0.000 |
| B: Scan rules | 0.562 ± 0.092 | 0.665 ± 0.087 | 0.616 ± 0.104 |
| C: Scan rules and score | 0.569 ± 0.090 | 0.665 ± 0.087 | 0.616 ± 0.104 |
| D: All rules | 0.763 ± 0.071 | 0.918 ± 0.052 | 0.918 ± 0.062 |
| E: All rules and score | 0.784 ± 0.064 | 0.919 ± 0.052 | 0.919 ± 0.062 |

Mean ± standard deviation of the runs. Recall is the share of the copied packs that were found. Higher is better.

![Recall by kind of attack, simulated packs. Seeds 3000 to 3029, 30 runs of 2000 packs each. Present values.](recall-by-attack.svg)

## Checked packs only, with the present values (simulated packs, seeds 3000 to 3029, 30 runs)

No system can judge a pack that nobody checks. So packs without a check are left out here.

| System | Recall | False alarm rate |
| --- | --- | --- |
| A: Serial lookup | 0.000 ± 0.000 | 0.000 ± 0.000 |
| B: Scan rules | 0.663 ± 0.052 | 0.001 ± 0.001 |
| C: Scan rules and score | 0.665 ± 0.050 | 0.011 ± 0.004 |
| D: All rules | 0.916 ± 0.028 | 0.131 ± 0.013 |
| E: All rules and score | 0.926 ± 0.028 | 0.154 ± 0.015 |

Mean ± standard deviation of the runs. Higher is better for recall. Lower is better for the false alarm rate. Recall: only copied packs of which a copy was checked. False alarm rate: only checked honest packs.

## By severity of the warning, with the present values (simulated packs, seeds 3000 to 3029, 30 runs)

“Medium or High” and “High” count only the rules of that severity, as if the system had no others. So the score counts under “All” only. [details.md](details.md) has TN and FN as well.

| System | Warnings that count | TP | FP | Precision | Recall | F1 | False alarm rate |
| --- | --- | --- | --- | --- | --- | --- | --- |
| B: Scan rules | All | 60.9 ± 7.5 | 0.6 ± 0.7 | 0.990 ± 0.011 | 0.615 ± 0.048 | 0.757 ± 0.037 | 0.0003 ± 0.0004 |
| B: Scan rules | Medium or High | 60.8 ± 7.6 | 0.1 ± 0.3 | 0.999 ± 0.004 | 0.614 ± 0.049 | 0.759 ± 0.038 | 0.00004 ± 0.0001 |
| B: Scan rules | High | 0.0 ± 0.0 | 0.0 ± 0.0 | none | 0.000 ± 0.000 | 0.000 ± 0.000 | 0.000 ± 0.000 |
| D: All rules | All | 84.6 ± 8.5 | 79.9 ± 8.8 | 0.515 ± 0.038 | 0.855 ± 0.038 | 0.642 ± 0.034 | 0.042 ± 0.005 |
| D: All rules | Medium or High | 81.4 ± 8.4 | 38.8 ± 6.7 | 0.677 ± 0.044 | 0.823 ± 0.040 | 0.742 ± 0.037 | 0.020 ± 0.004 |
| D: All rules | High | 52.6 ± 6.0 | 38.6 ± 6.7 | 0.578 ± 0.047 | 0.532 ± 0.045 | 0.553 ± 0.037 | 0.020 ± 0.004 |
| E: All rules and score | All | 85.6 ± 8.4 | 94.1 ± 10.0 | 0.477 ± 0.037 | 0.865 ± 0.036 | 0.614 ± 0.034 | 0.049 ± 0.005 |
| E: All rules and score | Medium or High | 81.4 ± 8.4 | 38.8 ± 6.7 | 0.677 ± 0.044 | 0.823 ± 0.040 | 0.742 ± 0.037 | 0.020 ± 0.004 |
| E: All rules and score | High | 52.6 ± 6.0 | 38.6 ± 6.7 | 0.578 ± 0.047 | 0.532 ± 0.045 | 0.553 ± 0.037 | 0.020 ± 0.004 |

Mean ± standard deviation of the runs. TP: copied packs with a warning. FP: honest packs (without copies) with a warning, which are false alarms. Higher is better for precision, recall and F1. Lower is better for the false alarm rate. High: R1 (code used again) and R2 (code without a recorded sale); Medium: R3 (wrong codes) and R4 (devices); Low: R5 (scans), R6 (scan after the use) and the score. “None” means that there was nothing to measure in any run, such as the precision without a warning. “(5 runs)” means that only 5 runs have a value, and the others are left out.

## By rule, with the present values (simulated packs, seeds 3000 to 3029, 30 runs)

| Rule | Warns if |
| --- | --- |
| R1 | The right code is entered again, on another device than the one that used it |
| R2 | The right code is entered, but no sale is recorded |
| R3 | 3 or more wrong codes in 24 hours |
| R4 | 4 or more devices |
| R5 | 6 or more scans in 10 minutes |
| R6 | Another device scans the label after the code was used |
| Score | The anomaly score is above its limit |

| System | Rule | Copied packs | Honest packs | Only this rule: copied packs | Only this rule: honest packs |
| --- | --- | --- | --- | --- | --- |
| B: Scan rules | R4 (devices) | 60.8 ± 7.6 | 0.1 ± 0.3 | 60.5 ± 7.5 | 0.1 ± 0.3 |
| B: Scan rules | R5 (scans) | 0.4 ± 0.6 | 0.5 ± 0.7 | 0.1 ± 0.3 | 0.5 ± 0.7 |
| C: Scan rules and score | R4 (devices) | 60.8 ± 7.6 | 0.1 ± 0.3 | 57.6 ± 7.4 | 0.1 ± 0.3 |
| C: Scan rules and score | R5 (scans) | 0.4 ± 0.6 | 0.5 ± 0.7 | 0.1 ± 0.3 | 0.5 ± 0.7 |
| C: Scan rules and score | Score | 3.3 ± 1.9 | 6.0 ± 2.4 | 0.3 ± 0.6 | 5.9 ± 2.4 |
| D: All rules | R1 (code used again) | 52.1 ± 6.2 | 21.5 ± 4.9 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| D: All rules | R2 (code without a recorded sale) | 0.5 ± 0.9 | 17.1 ± 3.6 | 0.2 ± 0.5 | 17.1 ± 3.6 |
| D: All rules | R3 (wrong codes) | 25.4 ± 5.6 | 0.2 ± 0.7 | 5.7 ± 2.3 | 0.2 ± 0.5 |
| D: All rules | R4 (devices) | 60.8 ± 7.6 | 0.1 ± 0.3 | 2.4 ± 1.4 | 0.03 ± 0.2 |
| D: All rules | R5 (scans) | 0.4 ± 0.6 | 0.5 ± 0.7 | 0.03 ± 0.2 | 0.4 ± 0.7 |
| D: All rules | R6 (scan after the use) | 61.6 ± 7.1 | 62.2 ± 7.2 | 3.2 ± 1.6 | 40.5 ± 6.3 |
| E: All rules and score | R1 (code used again) | 52.1 ± 6.2 | 21.5 ± 4.9 | 0.0 ± 0.0 | 0.0 ± 0.0 |
| E: All rules and score | R2 (code without a recorded sale) | 0.5 ± 0.9 | 17.1 ± 3.6 | 0.0 ± 0.0 | 13.7 ± 3.8 |
| E: All rules and score | R3 (wrong codes) | 25.4 ± 5.6 | 0.2 ± 0.7 | 5.3 ± 2.2 | 0.2 ± 0.5 |
| E: All rules and score | R4 (devices) | 60.8 ± 7.6 | 0.1 ± 0.3 | 1.9 ± 1.2 | 0.03 ± 0.2 |
| E: All rules and score | R5 (scans) | 0.4 ± 0.6 | 0.5 ± 0.7 | 0.03 ± 0.2 | 0.3 ± 0.7 |
| E: All rules and score | R6 (scan after the use) | 61.6 ± 7.1 | 62.2 ± 7.2 | 2.9 ± 1.5 | 39.9 ± 6.3 |
| E: All rules and score | Score | 20.5 ± 4.8 | 18.8 ± 3.1 | 1.0 ± 0.9 | 14.2 ± 3.4 |

Mean ± standard deviation of the runs. Packs with a warning by this rule. Several rules can warn about one pack. “Only this rule”: no other rule of the same system warned. Honest packs are false alarms.

## Warnings that were right by luck, with the present values (simulated packs, seeds 3000 to 3029, 30 runs)

A copied pack can get a warning before anybody has checked a copy, or although nobody ever does. Then only checks of the genuine pack led to it, and it was right by luck. Such packs are part of TP.

| System | Copied packs with a warning (TP) | Of these, by luck |
| --- | --- | --- |
| A: Serial lookup | 0.0 ± 0.0 | 0.0 ± 0.0 |
| B: Scan rules | 60.9 ± 7.5 | 0.03 ± 0.2 |
| C: Scan rules and score | 61.1 ± 7.3 | 0.2 ± 0.4 |
| D: All rules | 84.6 ± 8.5 | 6.0 ± 1.9 |
| E: All rules and score | 85.6 ± 8.4 | 7.1 ± 2.3 |

Mean ± standard deviation of the runs. By luck: warned about before anybody had checked a copy.

## Delay of the warning, with the present values (simulated packs, seeds 3000 to 3029, 30 runs)

The delay runs from the first check of a copy to the first warning from then on. New evidence for a warning that was already open counts as well. The check that led to the warning is counted, so 1 is the least. Packs without such a warning have no delay and are left out: the last two columns say how many.

| System | Days, mean | Days, median | Checks of copies, mean | Found at the first check of a copy | Packs with a delay | Left out: never found (FN) | Left out: a warning, but none from the first check of a copy on |
| --- | --- | --- | --- | --- | --- | --- | --- |
| A: Serial lookup | none | none | none | 0.0 ± 0.0 | 0.0 ± 0.0 | 99.0 ± 9.0 | 0.0 ± 0.0 |
| B: Scan rules | 35.6 ± 4.9 | 26.8 ± 2.8 | 7.3 ± 0.4 | 0.3 ± 0.5 | 60.9 ± 7.5 | 38.1 ± 5.5 | 0.0 ± 0.0 |
| C: Scan rules and score | 35.2 ± 5.1 | 26.5 ± 2.8 | 7.3 ± 0.4 | 0.6 ± 0.8 | 61.0 ± 7.3 | 37.8 ± 5.4 | 0.1 ± 0.3 |
| D: All rules | 9.9 ± 2.4 | 0.03 ± 0.1 | 3.2 ± 0.4 | 41.9 ± 6.9 | 84.0 ± 8.6 | 14.3 ± 3.9 | 0.6 ± 0.7 |
| E: All rules and score | 9.3 ± 2.4 | 0.01 ± 0.03 | 3.0 ± 0.4 | 43.7 ± 7.1 | 85.0 ± 8.6 | 13.4 ± 3.7 | 0.6 ± 0.7 |

Mean ± standard deviation of the runs. Delay: from the first check of a copy to the first warning, or new evidence for an open one, from then on. A shorter delay is better only if few packs are left out. “None” means that there was nothing to measure in any run, such as the precision without a warning. “(5 runs)” means that only 5 runs have a value, and the others are left out.

## Copied packs at the top of the regulator's list, with the present values (simulated packs, seeds 3000 to 3029, 30 runs)

The regulator works from the top of a list. How many of the first 10, 20 and 50 packs are copied? The application orders by severity, then score, then the time of the last new evidence. For C and E, the second row has the same packs, ordered without the score. The list is taken once, at the end of each run.

| System | Order | First 10 | First 20 | First 50 |
| --- | --- | --- | --- | --- |
| B: Scan rules | Severity, last time | 10.0 ± 0.0 | 20.0 ± 0.0 | 49.6 ± 2.0 of 49.6 |
| C: Scan rules and score | Severity, score, last time | 10.0 ± 0.0 | 20.0 ± 0.0 | 49.6 ± 1.7 of 49.9 |
| C: Scan rules and score | Severity, last time | 10.0 ± 0.0 | 20.0 ± 0.0 | 49.6 ± 1.7 of 49.9 |
| D: All rules | Severity, last time | 9.4 ± 0.8 | 18.0 ± 1.4 | 41.4 ± 2.6 |
| E: All rules and score | Severity, score, last time | 7.2 ± 1.5 | 13.3 ± 2.0 | 34.0 ± 3.1 |
| E: All rules and score | Severity, last time | 9.4 ± 0.8 | 18.0 ± 1.4 | 41.4 ± 2.6 |

Mean ± standard deviation of the runs. Copied packs among the first ones. Higher is better. If the list was shorter on average, the cell says so.

## Does the score add anything? With the present values (simulated packs, seeds 3000 to 3029, 30 runs)

The rule was fixed before any result: the score adds to F1 only if the whole 95 % interval of the mean difference between two systems on the same runs (Student's t) is above 0.

| Mean difference (95 % interval) | In F1 | Extra copies found | Extra false alarms |
| --- | --- | --- | --- |
| E minus D | −0.028 (−0.032 to −0.024) | +1.0 (+0.6 to +1.3) | +14.2 (+12.9 to +15.5) |
| C minus B | −0.025 (−0.029 to −0.021) | +0.3 (+0.05 to +0.5) | +5.9 (+5.0 to +6.8) |

Above 0, the first system has the higher F1, or more packs. Extra false alarms are bad.

**E against D: the score does not add to F1, but lowers it.** The interval for F1, −0.032 to −0.024, lies wholly below 0. On average, E found 1.0 more copied packs in a run than D, and warned about 14.2 more honest packs.

**C against B: the score does not add to F1, but lowers it.** The interval for F1, −0.029 to −0.021, lies wholly below 0. On average, C found 0.3 more copied packs in a run than B, and warned about 5.9 more honest packs.

### The same differences with the chosen values (simulated packs, seeds 3000 to 3029, 30 runs)

Each system has its own chosen values here (see the next section). The answer above rests on the present values, not on these.

| Mean difference (95 % interval) | In F1 | Extra copies found | Extra false alarms |
| --- | --- | --- | --- |
| E minus D | −0.011 (−0.013 to −0.009) | +0.7 (+0.4 to +1.0) | +6.1 (+5.4 to +6.9) |
| C minus B | −0.013 (−0.016 to −0.010) | +0.1 (−0.01 to +0.2) | +2.9 (+2.3 to +3.5) |

Above 0, the first system has the higher F1, or more packs. Extra false alarms are bad.

**E against D: E has the lower F1.** The interval for F1, −0.013 to −0.009, lies wholly below 0. On average, E found 0.7 more copied packs in a run than D, and warned about 6.1 more honest packs. The two also differ in a limit (R4: devices), so this is more than the effect of the score.

**C against B: C has the lower F1.** The interval for F1, −0.016 to −0.010, lies wholly below 0. On average, C found 0.1 more copied packs in a run than B, and warned about 2.9 more honest packs. Their rules have the same limits, so the two differ in the score alone.

## Packs that only the score warned about, with the present values (simulated packs, seeds 3000 to 3029, 30 runs)

The score knows how long ago a pack was sold, and no rule does. In the simulation, the buyer of a pack without copies makes the last check at most about 210 days after the sale. Copies are sold over the time after that sale, so they can be checked later still. Checks after that time are therefore nearly always those of copies, which favours the score. The project assumed this, and real buyers need not behave so.

| System | Packs | All | Up to 210 days after the sale | Above 210 days | No sale recorded by then | Of these, by luck |
| --- | --- | --- | --- | --- | --- | --- |
| C: Scan rules and score | Copied | 0.3 ± 0.6 | 0.0 ± 0.0 | 0.0 ± 0.0 | 0.3 ± 0.6 | 0.1 ± 0.3 |
| C: Scan rules and score | Honest | 5.9 ± 2.4 | 0.0 ± 0.0 | 0.0 ± 0.0 | 5.9 ± 2.4 | – |
| E: All rules and score | Copied | 1.0 ± 0.9 | 0.9 ± 1.0 | 0.0 ± 0.0 | 0.1 ± 0.3 | 0.1 ± 0.3 |
| E: All rules and score | Honest | 14.2 ± 3.4 | 13.3 ± 3.4 | 0.0 ± 0.0 | 0.9 ± 0.8 | – |

Mean ± standard deviation of the runs. Packs with a warning by the score and by no rule, by the time from the sale to this warning. By luck: before anybody had checked a copy. Honest packs are false alarms.

## Present and chosen values (simulated packs, seeds 3000 to 3029, 30 runs)

On other runs, the tuning seeds, every combination of some limits was tried. For each system, the one with the highest mean F1 was chosen and stored before the test seeds were used. The application still has the present values.

| System | Values | TP | FP | Precision | Recall | F1 | False alarm rate |
| --- | --- | --- | --- | --- | --- | --- | --- |
| B: Scan rules | Present | 60.9 ± 7.5 | 0.6 ± 0.7 | 0.990 ± 0.011 | 0.615 ± 0.048 | 0.757 ± 0.037 | 0.0003 ± 0.0004 |
| B: Scan rules | Chosen | 75.1 ± 8.8 | 4.7 ± 2.2 | 0.941 ± 0.026 | 0.757 ± 0.038 | 0.839 ± 0.027 | 0.002 ± 0.001 |
| C: Scan rules and score | Present | 61.1 ± 7.3 | 6.5 ± 2.6 | 0.903 ± 0.038 | 0.617 ± 0.046 | 0.732 ± 0.037 | 0.003 ± 0.001 |
| C: Scan rules and score | Chosen | 75.2 ± 8.9 | 7.6 ± 2.3 | 0.908 ± 0.026 | 0.758 ± 0.039 | 0.826 ± 0.026 | 0.004 ± 0.001 |
| D: All rules | Present | 84.6 ± 8.5 | 79.9 ± 8.8 | 0.515 ± 0.038 | 0.855 ± 0.038 | 0.642 ± 0.034 | 0.042 ± 0.005 |
| D: All rules | Chosen | 87.9 ± 8.8 | 82.4 ± 9.0 | 0.516 ± 0.038 | 0.888 ± 0.036 | 0.652 ± 0.034 | 0.043 ± 0.005 |
| E: All rules and score | Present | 85.6 ± 8.4 | 94.1 ± 10.0 | 0.477 ± 0.037 | 0.865 ± 0.036 | 0.614 ± 0.034 | 0.049 ± 0.005 |
| E: All rules and score | Chosen | 88.6 ± 8.8 | 88.6 ± 9.2 | 0.500 ± 0.038 | 0.895 ± 0.035 | 0.641 ± 0.034 | 0.047 ± 0.005 |

Mean ± standard deviation of the runs. TP: copied packs with a warning. FP: honest packs (without copies) with a warning, which are false alarms. Higher is better for precision, recall and F1. Lower is better for the false alarm rate.

### How the values were chosen (simulated packs, tuning seeds 2000 to 2029, 30 runs)

These means of F1 come from the runs on which the values were chosen, so they favour the chosen ones. They are no result.

| System | Values | R3: wrong codes | R4: devices | R5: scans | Score: percentile | Mean F1 |
| --- | --- | --- | --- | --- | --- | --- |
| B: Scan rules | Present | – | 4 | 6 | – | 0.755 |
| B: Scan rules | Chosen | – | 3 | 8 | – | 0.838 |
| C: Scan rules and score | Present | – | 4 | 6 | 99 | 0.730 |
| C: Scan rules and score | Chosen | – | 3 | 8 | 99.5 | 0.824 |
| D: All rules | Present | 3 | 4 | 6 | – | 0.636 |
| D: All rules | Chosen | 2 | 4 | 8 | – | 0.649 |
| E: All rules and score | Present | 3 | 4 | 6 | 99 | 0.607 |
| E: All rules and score | Chosen | 2 | 3 | 8 | 99.5 | 0.638 |
| Tried |  | 2, 3, 4, 5 | 2, 3, 4, 5, 6 | 3, 4, 5, 6, 8 | 90, 95, 97, 99, 99.5 |  |

At an edge of what was tried: B, R5: scans 8 (highest); C, R5: scans 8 (highest); C, Score: percentile 99.5 (highest); D, R3: wrong codes 2 (lowest); D, R5: scans 8 (highest); E, R3: wrong codes 2 (lowest); E, R5: scans 8 (highest); E, Score: percentile 99.5 (highest). A better value may lie beyond. The list of values was fixed in the plan and was not widened.

## Other assumptions, with the present values (simulated packs, seeds 3000 to 3029, 30 runs)

One assumption at a time was changed, on the same seeds. The values and the score's model stayed the same. If the share of attacks without a known code changes, the other two kinds keep their proportion. If fewer packs are copied, the same number of false alarms weighs more in the precision.

![F1 under other assumptions, simulated packs. Seeds 3000 to 3029, 30 runs of 2000 packs each. Present values.](f1-by-assumption.svg)

### F1 under other assumptions (simulated packs, seeds 3000 to 3029, 30 runs)

| Assumption | Value | A: Serial lookup | B: Scan rules | C: Scan rules and score | D: All rules | E: All rules and score |
| --- | --- | --- | --- | --- | --- | --- |
| Packs that are copied | 1 % | 0.000 ± 0.000 | 0.747 ± 0.090 | 0.635 ± 0.091 | 0.280 ± 0.043 | 0.253 ± 0.041 |
| Packs that are copied | 5 % (present) | 0.000 ± 0.000 | 0.757 ± 0.037 | 0.732 ± 0.037 | 0.642 ± 0.034 | 0.614 ± 0.034 |
| Packs that are copied | 10 % | 0.000 ± 0.000 | 0.756 ± 0.027 | 0.745 ± 0.030 | 0.756 ± 0.019 | 0.740 ± 0.018 |
| Buyers who check | 10 % | 0.000 ± 0.000 | 0.271 ± 0.047 | 0.270 ± 0.046 | 0.598 ± 0.043 | 0.598 ± 0.045 |
| Buyers who check | 30 % (present) | 0.000 ± 0.000 | 0.757 ± 0.037 | 0.732 ± 0.037 | 0.642 ± 0.034 | 0.614 ± 0.034 |
| Buyers who check | 60 % | 0.000 ± 0.000 | 0.918 ± 0.022 | 0.865 ± 0.027 | 0.537 ± 0.034 | 0.503 ± 0.035 |
| Attacks without a known code | 20 % | 0.000 ± 0.000 | 0.779 ± 0.026 | 0.752 ± 0.032 | 0.661 ± 0.034 | 0.633 ± 0.035 |
| Attacks without a known code | 40 % (present) | 0.000 ± 0.000 | 0.757 ± 0.037 | 0.732 ± 0.037 | 0.642 ± 0.034 | 0.614 ± 0.034 |
| Attacks without a known code | 80 % | 0.000 ± 0.000 | 0.716 ± 0.040 | 0.694 ± 0.041 | 0.602 ± 0.035 | 0.581 ± 0.034 |

Mean ± standard deviation of the runs. Higher is better.

### Precision under other assumptions (simulated packs, seeds 3000 to 3029, 30 runs)

| Assumption | Value | A: Serial lookup | B: Scan rules | C: Scan rules and score | D: All rules | E: All rules and score |
| --- | --- | --- | --- | --- | --- | --- |
| Packs that are copied | 1 % | none | 0.939 ± 0.059 | 0.649 ± 0.090 | 0.168 ± 0.030 | 0.149 ± 0.027 |
| Packs that are copied | 5 % (present) | none | 0.990 ± 0.011 | 0.903 ± 0.038 | 0.515 ± 0.038 | 0.477 ± 0.037 |
| Packs that are copied | 10 % | none | 0.996 ± 0.005 | 0.952 ± 0.022 | 0.683 ± 0.026 | 0.652 ± 0.026 |
| Buyers who check | 10 % | none | 0.987 ± 0.031 | 0.861 ± 0.094 | 0.672 ± 0.045 | 0.648 ± 0.049 |
| Buyers who check | 30 % (present) | none | 0.990 ± 0.011 | 0.903 ± 0.038 | 0.515 ± 0.038 | 0.477 ± 0.037 |
| Buyers who check | 60 % | none | 0.990 ± 0.012 | 0.874 ± 0.035 | 0.373 ± 0.032 | 0.340 ± 0.031 |
| Attacks without a known code | 20 % | none | 0.994 ± 0.008 | 0.909 ± 0.039 | 0.526 ± 0.039 | 0.489 ± 0.039 |
| Attacks without a known code | 40 % (present) | none | 0.990 ± 0.011 | 0.903 ± 0.038 | 0.515 ± 0.038 | 0.477 ± 0.037 |
| Attacks without a known code | 80 % | none | 0.989 ± 0.013 | 0.899 ± 0.037 | 0.492 ± 0.037 | 0.457 ± 0.036 |

Mean ± standard deviation of the runs. Higher is better. “None” means that there was nothing to measure in any run, such as the precision without a warning. “(5 runs)” means that only 5 runs have a value, and the others are left out.

### Recall under other assumptions (simulated packs, seeds 3000 to 3029, 30 runs)

| Assumption | Value | A: Serial lookup | B: Scan rules | C: Scan rules and score | D: All rules | E: All rules and score |
| --- | --- | --- | --- | --- | --- | --- |
| Packs that are copied | 1 % | 0.000 ± 0.000 | 0.628 ± 0.119 | 0.631 ± 0.119 | 0.847 ± 0.084 | 0.850 ± 0.082 |
| Packs that are copied | 5 % (present) | 0.000 ± 0.000 | 0.615 ± 0.048 | 0.617 ± 0.046 | 0.855 ± 0.038 | 0.865 ± 0.036 |
| Packs that are copied | 10 % | 0.000 ± 0.000 | 0.610 ± 0.035 | 0.612 ± 0.035 | 0.847 ± 0.023 | 0.857 ± 0.020 |
| Buyers who check | 10 % | 0.000 ± 0.000 | 0.158 ± 0.032 | 0.161 ± 0.031 | 0.540 ± 0.053 | 0.557 ± 0.052 |
| Buyers who check | 30 % (present) | 0.000 ± 0.000 | 0.615 ± 0.048 | 0.617 ± 0.046 | 0.855 ± 0.038 | 0.865 ± 0.036 |
| Buyers who check | 60 % | 0.000 ± 0.000 | 0.856 ± 0.037 | 0.858 ± 0.037 | 0.968 ± 0.022 | 0.972 ± 0.022 |
| Attacks without a known code | 20 % | 0.000 ± 0.000 | 0.641 ± 0.035 | 0.643 ± 0.036 | 0.894 ± 0.029 | 0.900 ± 0.028 |
| Attacks without a known code | 40 % (present) | 0.000 ± 0.000 | 0.615 ± 0.048 | 0.617 ± 0.046 | 0.855 ± 0.038 | 0.865 ± 0.036 |
| Attacks without a known code | 80 % | 0.000 ± 0.000 | 0.563 ± 0.050 | 0.567 ± 0.049 | 0.778 ± 0.048 | 0.801 ± 0.042 |

Mean ± standard deviation of the runs. Higher is better.

### False alarm rate under other assumptions (simulated packs, seeds 3000 to 3029, 30 runs)

| Assumption | Value | A: Serial lookup | B: Scan rules | C: Scan rules and score | D: All rules | E: All rules and score |
| --- | --- | --- | --- | --- | --- | --- |
| Packs that are copied | 1 % | 0.000 ± 0.000 | 0.0004 ± 0.0004 | 0.004 ± 0.001 | 0.043 ± 0.004 | 0.050 ± 0.004 |
| Packs that are copied | 5 % (present) | 0.000 ± 0.000 | 0.0003 ± 0.0004 | 0.003 ± 0.001 | 0.042 ± 0.005 | 0.049 ± 0.005 |
| Packs that are copied | 10 % | 0.000 ± 0.000 | 0.0002 ± 0.0003 | 0.003 ± 0.002 | 0.043 ± 0.004 | 0.051 ± 0.005 |
| Buyers who check | 10 % | 0.000 ± 0.000 | 0.0001 ± 0.0003 | 0.001 ± 0.001 | 0.014 ± 0.002 | 0.017 ± 0.002 |
| Buyers who check | 30 % (present) | 0.000 ± 0.000 | 0.0003 ± 0.0004 | 0.003 ± 0.001 | 0.042 ± 0.005 | 0.049 ± 0.005 |
| Buyers who check | 60 % | 0.000 ± 0.000 | 0.0005 ± 0.001 | 0.007 ± 0.002 | 0.088 ± 0.007 | 0.102 ± 0.008 |
| Attacks without a known code | 20 % | 0.000 ± 0.000 | 0.0002 ± 0.0003 | 0.003 ± 0.001 | 0.043 ± 0.005 | 0.050 ± 0.005 |
| Attacks without a known code | 40 % (present) | 0.000 ± 0.000 | 0.0003 ± 0.0004 | 0.003 ± 0.001 | 0.042 ± 0.005 | 0.049 ± 0.005 |
| Attacks without a known code | 80 % | 0.000 ± 0.000 | 0.0004 ± 0.0004 | 0.003 ± 0.001 | 0.042 ± 0.004 | 0.049 ± 0.005 |

Mean ± standard deviation of the runs. Lower is better.

### Does the score add to F1 under other assumptions? (simulated packs, seeds 3000 to 3029, 30 runs)

Mean difference in F1, its 95 % interval, and the answer by the same rule as above. The rows marked “present” repeat the main result. About one in twenty such intervals misses the true mean by chance, so one row that differs from the others shows little.

| Assumption | Value | E minus D | C minus B |
| --- | --- | --- | --- |
| Packs that are copied | 1 % | −0.027 (−0.030 to −0.025): lowers F1 | −0.111 (−0.123 to −0.099): lowers F1 |
| Packs that are copied | 5 % (present) | −0.028 (−0.032 to −0.024): lowers F1 | −0.025 (−0.029 to −0.021): lowers F1 |
| Packs that are copied | 10 % | −0.016 (−0.019 to −0.014): lowers F1 | −0.011 (−0.014 to −0.009): lowers F1 |
| Buyers who check | 10 % | +0.001 (−0.004 to +0.005): not shown | −0.001 (−0.004 to +0.003): not shown |
| Buyers who check | 30 % (present) | −0.028 (−0.032 to −0.024): lowers F1 | −0.025 (−0.029 to −0.021): lowers F1 |
| Buyers who check | 60 % | −0.035 (−0.037 to −0.033): lowers F1 | −0.053 (−0.059 to −0.046): lowers F1 |
| Attacks without a known code | 20 % | −0.029 (−0.032 to −0.025): lowers F1 | −0.026 (−0.031 to −0.022): lowers F1 |
| Attacks without a known code | 40 % (present) | −0.028 (−0.032 to −0.024): lowers F1 | −0.025 (−0.029 to −0.021): lowers F1 |
| Attacks without a known code | 80 % | −0.021 (−0.026 to −0.016): lowers F1 | −0.021 (−0.025 to −0.017): lowers F1 |

## How this file was made (simulated packs, seeds 3000 to 3029, 30 runs)

`bash app.sh evaluate tables` made this file, details.md and the charts from two files, whose SHA-256 values are below. They hold every figure of every run. `--check` makes all of it again and compares every byte. The runs were made with python 3.12.3, numpy 2.5.5, scikit-learn 1.10.0, scipy 1.18.1.

| File | SHA-256 |
| --- | --- |
| `results/detection/tuning.json` | `d3ea596f8d5e8eb00b64ad03a6faa0b9e128e533b5d743e1660b395610efacfd` |
| `results/detection/test.json` | `a7dda2bddd0799d7a740ab651e632a75f1b82441278699837fd36a3b558d0af7` |

Equal bytes were tried on one computer only. On another one, both texts should be the same. The charts can differ in a few bytes, because processors round differently, and `--check` then names them. Look at such a chart: its numbers must be those of the table.
