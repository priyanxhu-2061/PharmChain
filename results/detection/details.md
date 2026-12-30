# The whole spread of every figure (simulated packs, seeds 3000 to 3029, 30 runs)

This file has the smallest and the largest run beside the mean and the standard deviation. [tables.md](tables.md) explains the systems and the figures, and is the file to read first. All packs were simulated, with buyers and copies that behave as the project itself assumed. The figures are not the accuracy of MediShield in the real world.

## Packs in a run (simulated packs, seeds 3000 to 3029, 30 runs)

| Packs | Number |
| --- | --- |
| Copied | 99.0 ± 9.0 [81 to 119] |
| Copied: Label copied, code not known | 40.1 ± 6.3 [31 to 60] |
| Copied: Label and code copied after use | 39.1 ± 5.7 [28 to 52] |
| Copied: Label and code copied, a copy checked first | 19.7 ± 4.4 [8 to 29] |
| Copied, and a copy was checked | 91.8 ± 9.2 [72 to 109] |
| Honest | 1901.0 ± 9.0 [1881 to 1919] |
| Honest and checked | 610.4 ± 19.2 [575 to 643] |

Mean ± standard deviation of the runs [smallest to largest run].

## Main results, with the present values (simulated packs, seeds 3000 to 3029, 30 runs)

| System | TP | FP | TN | FN | Precision | Recall | F1 | False alarm rate |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| A: Serial lookup | 0.0 ± 0.0 [0 to 0] | 0.0 ± 0.0 [0 to 0] | 1901.0 ± 9.0 [1881 to 1919] | 99.0 ± 9.0 [81 to 119] | none | 0.000 ± 0.000 [0.000 to 0.000] | 0.000 ± 0.000 [0.000 to 0.000] | 0.000 ± 0.000 [0.000 to 0.000] |
| B: Scan rules | 60.9 ± 7.5 [39 to 76] | 0.6 ± 0.7 [0 to 2] | 1900.4 ± 9.0 [1881 to 1919] | 38.1 ± 5.5 [27 to 51] | 0.990 ± 0.011 [0.968 to 1.000] | 0.615 ± 0.048 [0.481 to 0.697] | 0.757 ± 0.037 [0.650 to 0.816] | 0.0003 ± 0.0004 [0.000 to 0.001] |
| C: Scan rules and score | 61.1 ± 7.3 [41 to 76] | 6.5 ± 2.6 [2 to 12] | 1894.5 ± 8.8 [1878 to 1913] | 37.8 ± 5.4 [27 to 50] | 0.903 ± 0.038 [0.806 to 0.966] | 0.617 ± 0.046 [0.506 to 0.697] | 0.732 ± 0.037 [0.641 to 0.783] | 0.003 ± 0.001 [0.001 to 0.006] |
| D: All rules | 84.6 ± 8.5 [64 to 100] | 79.9 ± 8.8 [65 to 95] | 1821.2 ± 12.0 [1803 to 1843] | 14.3 ± 3.9 [8 to 21] | 0.515 ± 0.038 [0.451 to 0.590] | 0.855 ± 0.038 [0.790 to 0.918] | 0.642 ± 0.034 [0.574 to 0.703] | 0.042 ± 0.005 [0.034 to 0.050] |
| E: All rules and score | 85.6 ± 8.4 [65 to 101] | 94.1 ± 10.0 [73 to 112] | 1807.0 ± 13.3 [1784 to 1829] | 13.4 ± 3.7 [7 to 19] | 0.477 ± 0.037 [0.404 to 0.541] | 0.865 ± 0.036 [0.802 to 0.924] | 0.614 ± 0.034 [0.548 to 0.669] | 0.049 ± 0.005 [0.038 to 0.059] |

Mean ± standard deviation of the runs [smallest to largest run]. TP: copied packs with a warning. FP: honest packs (without copies) with a warning, which are false alarms. TN: honest packs without a warning. FN: copied packs without a warning. Higher is better for precision, recall and F1. Lower is better for the false alarm rate. “None” means that there was nothing to measure in any run, such as the precision without a warning. “(5 runs)” means that only 5 runs have a value, and the others are left out.

## Recall by kind of attack, with the present values (simulated packs, seeds 3000 to 3029, 30 runs)

| System | Label copied, code not known | Label and code copied after use | Label and code copied, a copy checked first |
| --- | --- | --- | --- |
| A: Serial lookup | 0.000 ± 0.000 [0.000 to 0.000] | 0.000 ± 0.000 [0.000 to 0.000] | 0.000 ± 0.000 [0.000 to 0.000] |
| B: Scan rules | 0.562 ± 0.092 [0.417 to 0.730] | 0.665 ± 0.087 [0.400 to 0.811] | 0.616 ± 0.104 [0.400 to 0.850] |
| C: Scan rules and score | 0.569 ± 0.090 [0.417 to 0.730] | 0.665 ± 0.087 [0.400 to 0.811] | 0.616 ± 0.104 [0.400 to 0.850] |
| D: All rules | 0.763 ± 0.071 [0.667 to 0.915] | 0.918 ± 0.052 [0.789 to 0.977] | 0.918 ± 0.062 [0.667 to 1.000] |
| E: All rules and score | 0.784 ± 0.064 [0.676 to 0.915] | 0.919 ± 0.052 [0.789 to 0.977] | 0.919 ± 0.062 [0.667 to 1.000] |

Mean ± standard deviation of the runs [smallest to largest run]. Recall is the share of the copied packs that were found. Higher is better.

## Checked packs only, with the present values (simulated packs, seeds 3000 to 3029, 30 runs)

| System | Recall | False alarm rate |
| --- | --- | --- |
| A: Serial lookup | 0.000 ± 0.000 [0.000 to 0.000] | 0.000 ± 0.000 [0.000 to 0.000] |
| B: Scan rules | 0.663 ± 0.052 [0.542 to 0.756] | 0.001 ± 0.001 [0.000 to 0.003] |
| C: Scan rules and score | 0.665 ± 0.050 [0.569 to 0.756] | 0.011 ± 0.004 [0.003 to 0.020] |
| D: All rules | 0.916 ± 0.028 [0.873 to 0.966] | 0.131 ± 0.013 [0.104 to 0.154] |
| E: All rules and score | 0.926 ± 0.028 [0.873 to 0.966] | 0.154 ± 0.015 [0.117 to 0.182] |

Mean ± standard deviation of the runs [smallest to largest run]. Higher is better for recall. Lower is better for the false alarm rate. Recall: only copied packs of which a copy was checked. False alarm rate: only checked honest packs.

## By severity of the warning, with the present values (simulated packs, seeds 3000 to 3029, 30 runs)

| System | Warnings that count | TP | FP | TN | FN | Precision | Recall | F1 | False alarm rate |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| B: Scan rules | All | 60.9 ± 7.5 [39 to 76] | 0.6 ± 0.7 [0 to 2] | 1900.4 ± 9.0 [1881 to 1919] | 38.1 ± 5.5 [27 to 51] | 0.990 ± 0.011 [0.968 to 1.000] | 0.615 ± 0.048 [0.481 to 0.697] | 0.757 ± 0.037 [0.650 to 0.816] | 0.0003 ± 0.0004 [0.000 to 0.001] |
| B: Scan rules | Medium or High | 60.8 ± 7.6 [39 to 76] | 0.1 ± 0.3 [0 to 1] | 1901.0 ± 9.1 [1881 to 1919] | 38.2 ± 5.5 [27 to 51] | 0.999 ± 0.004 [0.983 to 1.000] | 0.614 ± 0.049 [0.481 to 0.697] | 0.759 ± 0.038 [0.650 to 0.821] | 0.00004 ± 0.0001 [0.000 to 0.001] |
| B: Scan rules | High | 0.0 ± 0.0 [0 to 0] | 0.0 ± 0.0 [0 to 0] | 1901.0 ± 9.0 [1881 to 1919] | 99.0 ± 9.0 [81 to 119] | none | 0.000 ± 0.000 [0.000 to 0.000] | 0.000 ± 0.000 [0.000 to 0.000] | 0.000 ± 0.000 [0.000 to 0.000] |
| D: All rules | All | 84.6 ± 8.5 [64 to 100] | 79.9 ± 8.8 [65 to 95] | 1821.2 ± 12.0 [1803 to 1843] | 14.3 ± 3.9 [8 to 21] | 0.515 ± 0.038 [0.451 to 0.590] | 0.855 ± 0.038 [0.790 to 0.918] | 0.642 ± 0.034 [0.574 to 0.703] | 0.042 ± 0.005 [0.034 to 0.050] |
| D: All rules | Medium or High | 81.4 ± 8.4 [59 to 97] | 38.8 ± 6.7 [29 to 52] | 1862.2 ± 11.6 [1842 to 1885] | 17.5 ± 4.1 [9 to 23] | 0.677 ± 0.044 [0.600 to 0.760] | 0.823 ± 0.040 [0.728 to 0.908] | 0.742 ± 0.037 [0.667 to 0.802] | 0.020 ± 0.004 [0.015 to 0.027] |
| D: All rules | High | 52.6 ± 6.0 [39 to 63] | 38.6 ± 6.7 [29 to 51] | 1862.5 ± 11.6 [1845 to 1887] | 46.4 ± 6.7 [35 to 65] | 0.578 ± 0.047 [0.505 to 0.663] | 0.532 ± 0.045 [0.430 to 0.636] | 0.553 ± 0.037 [0.487 to 0.649] | 0.020 ± 0.004 [0.015 to 0.027] |
| E: All rules and score | All | 85.6 ± 8.4 [65 to 101] | 94.1 ± 10.0 [73 to 112] | 1807.0 ± 13.3 [1784 to 1829] | 13.4 ± 3.7 [7 to 19] | 0.477 ± 0.037 [0.404 to 0.541] | 0.865 ± 0.036 [0.802 to 0.924] | 0.614 ± 0.034 [0.548 to 0.669] | 0.049 ± 0.005 [0.038 to 0.059] |
| E: All rules and score | Medium or High | 81.4 ± 8.4 [59 to 97] | 38.8 ± 6.7 [29 to 52] | 1862.2 ± 11.6 [1842 to 1885] | 17.5 ± 4.1 [9 to 23] | 0.677 ± 0.044 [0.600 to 0.760] | 0.823 ± 0.040 [0.728 to 0.908] | 0.742 ± 0.037 [0.667 to 0.802] | 0.020 ± 0.004 [0.015 to 0.027] |
| E: All rules and score | High | 52.6 ± 6.0 [39 to 63] | 38.6 ± 6.7 [29 to 51] | 1862.5 ± 11.6 [1845 to 1887] | 46.4 ± 6.7 [35 to 65] | 0.578 ± 0.047 [0.505 to 0.663] | 0.532 ± 0.045 [0.430 to 0.636] | 0.553 ± 0.037 [0.487 to 0.649] | 0.020 ± 0.004 [0.015 to 0.027] |

Mean ± standard deviation of the runs [smallest to largest run]. TP: copied packs with a warning. FP: honest packs (without copies) with a warning, which are false alarms. TN: honest packs without a warning. FN: copied packs without a warning. Higher is better for precision, recall and F1. Lower is better for the false alarm rate. High: R1 (code used again) and R2 (code without a recorded sale); Medium: R3 (wrong codes) and R4 (devices); Low: R5 (scans), R6 (scan after the use) and the score. “None” means that there was nothing to measure in any run, such as the precision without a warning. “(5 runs)” means that only 5 runs have a value, and the others are left out.

## Recall by kind of attack and checked packs, by severity, with the present values (simulated packs, seeds 3000 to 3029, 30 runs)

| System | Warnings that count | Recall: Label copied, code not known | Recall: Label and code copied after use | Recall: Label and code copied, a copy checked first | Recall if a copy was checked | False alarm rate of checked packs |
| --- | --- | --- | --- | --- | --- | --- |
| B: Scan rules | All | 0.562 ± 0.092 [0.417 to 0.730] | 0.665 ± 0.087 [0.400 to 0.811] | 0.616 ± 0.104 [0.400 to 0.850] | 0.663 ± 0.052 [0.542 to 0.756] | 0.001 ± 0.001 [0.000 to 0.003] |
| B: Scan rules | Medium or High | 0.560 ± 0.094 [0.412 to 0.730] | 0.665 ± 0.087 [0.400 to 0.811] | 0.616 ± 0.104 [0.400 to 0.850] | 0.662 ± 0.052 [0.542 to 0.756] | 0.0001 ± 0.0004 [0.000 to 0.002] |
| B: Scan rules | High | 0.000 ± 0.000 [0.000 to 0.000] | 0.000 ± 0.000 [0.000 to 0.000] | 0.000 ± 0.000 [0.000 to 0.000] | 0.000 ± 0.000 [0.000 to 0.000] | 0.000 ± 0.000 [0.000 to 0.000] |
| D: All rules | All | 0.763 ± 0.071 [0.667 to 0.915] | 0.918 ± 0.052 [0.789 to 0.977] | 0.918 ± 0.062 [0.667 to 1.000] | 0.916 ± 0.028 [0.873 to 0.966] | 0.131 ± 0.013 [0.104 to 0.154] |
| D: All rules | Medium or High | 0.737 ± 0.073 [0.618 to 0.892] | 0.886 ± 0.060 [0.714 to 0.974] | 0.876 ± 0.066 [0.667 to 1.000] | 0.884 ± 0.033 [0.814 to 0.946] | 0.064 ± 0.010 [0.048 to 0.086] |
| D: All rules | High | 0.026 ± 0.034 [0.000 to 0.167] | 0.881 ± 0.060 [0.714 to 0.974] | 0.872 ± 0.067 [0.667 to 1.000] | 0.571 ± 0.047 [0.449 to 0.674] | 0.063 ± 0.010 [0.048 to 0.085] |
| E: All rules and score | All | 0.784 ± 0.064 [0.676 to 0.915] | 0.919 ± 0.052 [0.789 to 0.977] | 0.919 ± 0.062 [0.667 to 1.000] | 0.926 ± 0.028 [0.873 to 0.966] | 0.154 ± 0.015 [0.117 to 0.182] |
| E: All rules and score | Medium or High | 0.737 ± 0.073 [0.618 to 0.892] | 0.886 ± 0.060 [0.714 to 0.974] | 0.876 ± 0.066 [0.667 to 1.000] | 0.884 ± 0.033 [0.814 to 0.946] | 0.064 ± 0.010 [0.048 to 0.086] |
| E: All rules and score | High | 0.026 ± 0.034 [0.000 to 0.167] | 0.881 ± 0.060 [0.714 to 0.974] | 0.872 ± 0.067 [0.667 to 1.000] | 0.571 ± 0.047 [0.449 to 0.674] | 0.063 ± 0.010 [0.048 to 0.085] |

Mean ± standard deviation of the runs [smallest to largest run]. Higher is better for recall. Lower is better for the false alarm rate. High: R1 (code used again) and R2 (code without a recorded sale); Medium: R3 (wrong codes) and R4 (devices); Low: R5 (scans), R6 (scan after the use) and the score.

## By rule, with the present values (simulated packs, seeds 3000 to 3029, 30 runs)

| System | Rule | Copied packs | Honest packs | Only this rule: copied packs | Only this rule: honest packs |
| --- | --- | --- | --- | --- | --- |
| B: Scan rules | R4 (devices) | 60.8 ± 7.6 [39 to 76] | 0.1 ± 0.3 [0 to 1] | 60.5 ± 7.5 [39 to 74] | 0.1 ± 0.3 [0 to 1] |
| B: Scan rules | R5 (scans) | 0.4 ± 0.6 [0 to 2] | 0.5 ± 0.7 [0 to 2] | 0.1 ± 0.3 [0 to 1] | 0.5 ± 0.7 [0 to 2] |
| C: Scan rules and score | R4 (devices) | 60.8 ± 7.6 [39 to 76] | 0.1 ± 0.3 [0 to 1] | 57.6 ± 7.4 [39 to 71] | 0.1 ± 0.3 [0 to 1] |
| C: Scan rules and score | R5 (scans) | 0.4 ± 0.6 [0 to 2] | 0.5 ± 0.7 [0 to 2] | 0.1 ± 0.3 [0 to 1] | 0.5 ± 0.7 [0 to 2] |
| C: Scan rules and score | Score | 3.3 ± 1.9 [0 to 8] | 6.0 ± 2.4 [2 to 11] | 0.3 ± 0.6 [0 to 2] | 5.9 ± 2.4 [2 to 11] |
| D: All rules | R1 (code used again) | 52.1 ± 6.2 [37 to 62] | 21.5 ± 4.9 [12 to 31] | 0.0 ± 0.0 [0 to 0] | 0.0 ± 0.0 [0 to 0] |
| D: All rules | R2 (code without a recorded sale) | 0.5 ± 0.9 [0 to 4] | 17.1 ± 3.6 [10 to 24] | 0.2 ± 0.5 [0 to 2] | 17.1 ± 3.6 [10 to 24] |
| D: All rules | R3 (wrong codes) | 25.4 ± 5.6 [16 to 41] | 0.2 ± 0.7 [0 to 3] | 5.7 ± 2.3 [1 to 11] | 0.2 ± 0.5 [0 to 2] |
| D: All rules | R4 (devices) | 60.8 ± 7.6 [39 to 76] | 0.1 ± 0.3 [0 to 1] | 2.4 ± 1.4 [0 to 6] | 0.03 ± 0.2 [0 to 1] |
| D: All rules | R5 (scans) | 0.4 ± 0.6 [0 to 2] | 0.5 ± 0.7 [0 to 2] | 0.03 ± 0.2 [0 to 1] | 0.4 ± 0.7 [0 to 2] |
| D: All rules | R6 (scan after the use) | 61.6 ± 7.1 [46 to 75] | 62.2 ± 7.2 [49 to 74] | 3.2 ± 1.6 [0 to 7] | 40.5 ± 6.3 [27 to 57] |
| E: All rules and score | R1 (code used again) | 52.1 ± 6.2 [37 to 62] | 21.5 ± 4.9 [12 to 31] | 0.0 ± 0.0 [0 to 0] | 0.0 ± 0.0 [0 to 0] |
| E: All rules and score | R2 (code without a recorded sale) | 0.5 ± 0.9 [0 to 4] | 17.1 ± 3.6 [10 to 24] | 0.0 ± 0.0 [0 to 0] | 13.7 ± 3.8 [7 to 22] |
| E: All rules and score | R3 (wrong codes) | 25.4 ± 5.6 [16 to 41] | 0.2 ± 0.7 [0 to 3] | 5.3 ± 2.2 [1 to 10] | 0.2 ± 0.5 [0 to 2] |
| E: All rules and score | R4 (devices) | 60.8 ± 7.6 [39 to 76] | 0.1 ± 0.3 [0 to 1] | 1.9 ± 1.2 [0 to 4] | 0.03 ± 0.2 [0 to 1] |
| E: All rules and score | R5 (scans) | 0.4 ± 0.6 [0 to 2] | 0.5 ± 0.7 [0 to 2] | 0.03 ± 0.2 [0 to 1] | 0.3 ± 0.7 [0 to 2] |
| E: All rules and score | R6 (scan after the use) | 61.6 ± 7.1 [46 to 75] | 62.2 ± 7.2 [49 to 74] | 2.9 ± 1.5 [0 to 6] | 39.9 ± 6.3 [27 to 56] |
| E: All rules and score | Score | 20.5 ± 4.8 [11 to 31] | 18.8 ± 3.1 [14 to 26] | 1.0 ± 0.9 [0 to 4] | 14.2 ± 3.4 [8 to 22] |

Mean ± standard deviation of the runs [smallest to largest run]. Packs with a warning by this rule. Several rules can warn about one pack. “Only this rule”: no other rule of the same system warned. Honest packs are false alarms.

## Warnings that were right by luck, with the present values (simulated packs, seeds 3000 to 3029, 30 runs)

| System | Copied packs with a warning (TP) | Of these, by luck |
| --- | --- | --- |
| A: Serial lookup | 0.0 ± 0.0 [0 to 0] | 0.0 ± 0.0 [0 to 0] |
| B: Scan rules | 60.9 ± 7.5 [39 to 76] | 0.03 ± 0.2 [0 to 1] |
| C: Scan rules and score | 61.1 ± 7.3 [41 to 76] | 0.2 ± 0.4 [0 to 1] |
| D: All rules | 84.6 ± 8.5 [64 to 100] | 6.0 ± 1.9 [1 to 10] |
| E: All rules and score | 85.6 ± 8.4 [65 to 101] | 7.1 ± 2.3 [1 to 11] |

Mean ± standard deviation of the runs [smallest to largest run]. By luck: warned about before anybody had checked a copy.

## Delay of the warning, with the present values (simulated packs, seeds 3000 to 3029, 30 runs)

| System | Days, mean | Days, median | Checks of copies, mean | Found at the first check of a copy | Packs with a delay | Left out: never found (FN) | Left out: a warning, but none from the first check of a copy on |
| --- | --- | --- | --- | --- | --- | --- | --- |
| A: Serial lookup | none | none | none | 0.0 ± 0.0 [0 to 0] | 0.0 ± 0.0 [0 to 0] | 99.0 ± 9.0 [81 to 119] | 0.0 ± 0.0 [0 to 0] |
| B: Scan rules | 35.6 ± 4.9 [24.0 to 44.6] | 26.8 ± 2.8 [20.5 to 32.1] | 7.3 ± 0.4 [6.6 to 8.2] | 0.3 ± 0.5 [0 to 1] | 60.9 ± 7.5 [39 to 76] | 38.1 ± 5.5 [27 to 51] | 0.0 ± 0.0 [0 to 0] |
| C: Scan rules and score | 35.2 ± 5.1 [23.5 to 44.1] | 26.5 ± 2.8 [20.0 to 32.1] | 7.3 ± 0.4 [6.6 to 8.1] | 0.6 ± 0.8 [0 to 3] | 61.0 ± 7.3 [41 to 76] | 37.8 ± 5.4 [27 to 50] | 0.1 ± 0.3 [0 to 1] |
| D: All rules | 9.9 ± 2.4 [5.9 to 16.2] | 0.03 ± 0.1 [0.0 to 0.5] | 3.2 ± 0.4 [2.5 to 4.1] | 41.9 ± 6.9 [33 to 57] | 84.0 ± 8.6 [63 to 100] | 14.3 ± 3.9 [8 to 21] | 0.6 ± 0.7 [0 to 2] |
| E: All rules and score | 9.3 ± 2.4 [4.9 to 14.6] | 0.01 ± 0.03 [0.0 to 0.2] | 3.0 ± 0.4 [2.3 to 3.9] | 43.7 ± 7.1 [35 to 59] | 85.0 ± 8.6 [65 to 101] | 13.4 ± 3.7 [7 to 19] | 0.6 ± 0.7 [0 to 2] |

Mean ± standard deviation of the runs [smallest to largest run]. Delay: from the first check of a copy to the first warning, or new evidence for an open one, from then on. A shorter delay is better only if few packs are left out. “None” means that there was nothing to measure in any run, such as the precision without a warning. “(5 runs)” means that only 5 runs have a value, and the others are left out.

## Copied packs at the top of the regulator's list, with the present values (simulated packs, seeds 3000 to 3029, 30 runs)

| System | Order | First 10 | First 20 | First 50 |
| --- | --- | --- | --- | --- |
| B: Scan rules | Severity, last time | 10.0 ± 0.0 [10 to 10] | 20.0 ± 0.0 [20 to 20] | 49.6 ± 2.0 [39 to 50] of 49.6 |
| C: Scan rules and score | Severity, score, last time | 10.0 ± 0.0 [10 to 10] | 20.0 ± 0.0 [20 to 20] | 49.6 ± 1.7 [41 to 50] of 49.9 |
| C: Scan rules and score | Severity, last time | 10.0 ± 0.0 [10 to 10] | 20.0 ± 0.0 [20 to 20] | 49.6 ± 1.7 [41 to 50] of 49.9 |
| D: All rules | Severity, last time | 9.4 ± 0.8 [7 to 10] | 18.0 ± 1.4 [15 to 20] | 41.4 ± 2.6 [37 to 47] |
| E: All rules and score | Severity, score, last time | 7.2 ± 1.5 [4 to 9] | 13.3 ± 2.0 [10 to 17] | 34.0 ± 3.1 [27 to 40] |
| E: All rules and score | Severity, last time | 9.4 ± 0.8 [7 to 10] | 18.0 ± 1.4 [15 to 20] | 41.4 ± 2.6 [38 to 47] |

Mean ± standard deviation of the runs [smallest to largest run]. Copied packs among the first ones. Higher is better. If the list was shorter on average, the cell says so.

## Packs that only the score warned about, with the present values (simulated packs, seeds 3000 to 3029, 30 runs)

| System | Packs | All | Up to 210 days after the sale | Above 210 days | No sale recorded by then | Of these, by luck |
| --- | --- | --- | --- | --- | --- | --- |
| C: Scan rules and score | Copied | 0.3 ± 0.6 [0 to 2] | 0.0 ± 0.0 [0 to 0] | 0.0 ± 0.0 [0 to 0] | 0.3 ± 0.6 [0 to 2] | 0.1 ± 0.3 [0 to 1] |
| C: Scan rules and score | Honest | 5.9 ± 2.4 [2 to 11] | 0.0 ± 0.0 [0 to 0] | 0.0 ± 0.0 [0 to 0] | 5.9 ± 2.4 [2 to 11] | – |
| E: All rules and score | Copied | 1.0 ± 0.9 [0 to 4] | 0.9 ± 1.0 [0 to 4] | 0.0 ± 0.0 [0 to 0] | 0.1 ± 0.3 [0 to 1] | 0.1 ± 0.3 [0 to 1] |
| E: All rules and score | Honest | 14.2 ± 3.4 [8 to 22] | 13.3 ± 3.4 [7 to 20] | 0.0 ± 0.0 [0 to 0] | 0.9 ± 0.8 [0 to 3] | – |

Mean ± standard deviation of the runs [smallest to largest run]. Packs with a warning by the score and by no rule, by the time from the sale to this warning. By luck: before anybody had checked a copy. Honest packs are false alarms.

## Present and chosen values (simulated packs, seeds 3000 to 3029, 30 runs)

| System | Values | TP | FP | TN | FN | Precision | Recall | F1 | False alarm rate |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| B: Scan rules | Present | 60.9 ± 7.5 [39 to 76] | 0.6 ± 0.7 [0 to 2] | 1900.4 ± 9.0 [1881 to 1919] | 38.1 ± 5.5 [27 to 51] | 0.990 ± 0.011 [0.968 to 1.000] | 0.615 ± 0.048 [0.481 to 0.697] | 0.757 ± 0.037 [0.650 to 0.816] | 0.0003 ± 0.0004 [0.000 to 0.001] |
| B: Scan rules | Chosen | 75.1 ± 8.8 [54 to 92] | 4.7 ± 2.2 [1 to 9] | 1896.3 ± 9.3 [1878 to 1916] | 23.9 ± 3.6 [18 to 31] | 0.941 ± 0.026 [0.887 to 0.986] | 0.757 ± 0.038 [0.667 to 0.810] | 0.839 ± 0.027 [0.783 to 0.885] | 0.002 ± 0.001 [0.001 to 0.005] |
| C: Scan rules and score | Present | 61.1 ± 7.3 [41 to 76] | 6.5 ± 2.6 [2 to 12] | 1894.5 ± 8.8 [1878 to 1913] | 37.8 ± 5.4 [27 to 50] | 0.903 ± 0.038 [0.806 to 0.966] | 0.617 ± 0.046 [0.506 to 0.697] | 0.732 ± 0.037 [0.641 to 0.783] | 0.003 ± 0.001 [0.001 to 0.006] |
| C: Scan rules and score | Chosen | 75.2 ± 8.9 [54 to 92] | 7.6 ± 2.3 [4 to 13] | 1893.4 ± 9.1 [1877 to 1915] | 23.8 ± 3.6 [18 to 31] | 0.908 ± 0.026 [0.855 to 0.958] | 0.758 ± 0.039 [0.667 to 0.810] | 0.826 ± 0.026 [0.777 to 0.870] | 0.004 ± 0.001 [0.002 to 0.007] |
| D: All rules | Present | 84.6 ± 8.5 [64 to 100] | 79.9 ± 8.8 [65 to 95] | 1821.2 ± 12.0 [1803 to 1843] | 14.3 ± 3.9 [8 to 21] | 0.515 ± 0.038 [0.451 to 0.590] | 0.855 ± 0.038 [0.790 to 0.918] | 0.642 ± 0.034 [0.574 to 0.703] | 0.042 ± 0.005 [0.034 to 0.050] |
| D: All rules | Chosen | 87.9 ± 8.8 [66 to 103] | 82.4 ± 9.0 [67 to 97] | 1818.6 ± 12.4 [1798 to 1841] | 11.0 ± 3.6 [4 to 18] | 0.516 ± 0.038 [0.452 to 0.604] | 0.888 ± 0.036 [0.815 to 0.957] | 0.652 ± 0.034 [0.584 to 0.721] | 0.043 ± 0.005 [0.036 to 0.051] |
| E: All rules and score | Present | 85.6 ± 8.4 [65 to 101] | 94.1 ± 10.0 [73 to 112] | 1807.0 ± 13.3 [1784 to 1829] | 13.4 ± 3.7 [7 to 19] | 0.477 ± 0.037 [0.404 to 0.541] | 0.865 ± 0.036 [0.802 to 0.924] | 0.614 ± 0.034 [0.548 to 0.669] | 0.049 ± 0.005 [0.038 to 0.059] |
| E: All rules and score | Chosen | 88.6 ± 8.8 [67 to 104] | 88.6 ± 9.2 [71 to 103] | 1812.5 ± 12.4 [1794 to 1836] | 10.3 ± 3.4 [3 to 18] | 0.500 ± 0.038 [0.435 to 0.592] | 0.895 ± 0.035 [0.822 to 0.967] | 0.641 ± 0.034 [0.570 to 0.715] | 0.047 ± 0.005 [0.038 to 0.054] |

Mean ± standard deviation of the runs [smallest to largest run]. TP: copied packs with a warning. FP: honest packs (without copies) with a warning, which are false alarms. TN: honest packs without a warning. FN: copied packs without a warning. Higher is better for precision, recall and F1. Lower is better for the false alarm rate.

## TP under other assumptions, with the present values (simulated packs, seeds 3000 to 3029, 30 runs)

| Assumption | Value | A: Serial lookup | B: Scan rules | C: Scan rules and score | D: All rules | E: All rules and score |
| --- | --- | --- | --- | --- | --- | --- |
| Packs that are copied | 1 % | 0.0 ± 0.0 [0 to 0] | 12.7 ± 2.4 [6 to 18] | 12.7 ± 2.5 [6 to 18] | 17.3 ± 3.5 [12 to 26] | 17.4 ± 3.5 [12 to 26] |
| Packs that are copied | 5 % (present) | 0.0 ± 0.0 [0 to 0] | 60.9 ± 7.5 [39 to 76] | 61.1 ± 7.3 [41 to 76] | 84.6 ± 8.5 [64 to 100] | 85.6 ± 8.4 [65 to 101] |
| Packs that are copied | 10 % | 0.0 ± 0.0 [0 to 0] | 121.7 ± 10.1 [99 to 141] | 122.2 ± 10.0 [101 to 141] | 169.0 ± 9.3 [149 to 184] | 170.9 ± 9.3 [153 to 187] |
| Buyers who check | 10 % | 0.0 ± 0.0 [0 to 0] | 16.5 ± 4.0 [10 to 24] | 16.8 ± 3.9 [10 to 25] | 56.4 ± 9.0 [39 to 76] | 58.2 ± 9.3 [40 to 80] |
| Buyers who check | 30 % (present) | 0.0 ± 0.0 [0 to 0] | 60.9 ± 7.5 [39 to 76] | 61.1 ± 7.3 [41 to 76] | 84.6 ± 8.5 [64 to 100] | 85.6 ± 8.4 [65 to 101] |
| Buyers who check | 60 % | 0.0 ± 0.0 [0 to 0] | 87.8 ± 9.5 [72 to 114] | 88.0 ± 9.5 [72 to 114] | 99.4 ± 10.7 [79 to 127] | 99.7 ± 10.8 [79 to 128] |
| Attacks without a known code | 20 % | 0.0 ± 0.0 [0 to 0] | 64.9 ± 7.9 [48 to 84] | 65.1 ± 7.9 [49 to 84] | 90.5 ± 10.6 [70 to 114] | 91.1 ± 10.6 [71 to 115] |
| Attacks without a known code | 40 % (present) | 0.0 ± 0.0 [0 to 0] | 60.9 ± 7.5 [39 to 76] | 61.1 ± 7.3 [41 to 76] | 84.6 ± 8.5 [64 to 100] | 85.6 ± 8.4 [65 to 101] |
| Attacks without a known code | 80 % | 0.0 ± 0.0 [0 to 0] | 55.6 ± 7.0 [42 to 71] | 56.0 ± 6.9 [43 to 71] | 76.8 ± 8.1 [63 to 92] | 79.1 ± 8.3 [65 to 94] |

Mean ± standard deviation of the runs [smallest to largest run]. TP: copied packs with a warning.

## FP under other assumptions, with the present values (simulated packs, seeds 3000 to 3029, 30 runs)

| Assumption | Value | A: Serial lookup | B: Scan rules | C: Scan rules and score | D: All rules | E: All rules and score |
| --- | --- | --- | --- | --- | --- | --- |
| Packs that are copied | 1 % | 0.0 ± 0.0 [0 to 0] | 0.8 ± 0.7 [0 to 2] | 7.0 ± 2.2 [2 to 12] | 85.3 ± 7.8 [73 to 102] | 99.1 ± 7.9 [84 to 117] |
| Packs that are copied | 5 % (present) | 0.0 ± 0.0 [0 to 0] | 0.6 ± 0.7 [0 to 2] | 6.5 ± 2.6 [2 to 12] | 79.9 ± 8.8 [65 to 95] | 94.1 ± 10.0 [73 to 112] |
| Packs that are copied | 10 % | 0.0 ± 0.0 [0 to 0] | 0.4 ± 0.6 [0 to 2] | 6.2 ± 2.7 [2 to 14] | 78.3 ± 7.3 [60 to 93] | 91.5 ± 8.4 [72 to 110] |
| Buyers who check | 10 % | 0.0 ± 0.0 [0 to 0] | 0.2 ± 0.5 [0 to 2] | 2.6 ± 1.7 [0 to 6] | 27.4 ± 4.1 [20 to 36] | 31.4 ± 4.7 [23 to 44] |
| Buyers who check | 30 % (present) | 0.0 ± 0.0 [0 to 0] | 0.6 ± 0.7 [0 to 2] | 6.5 ± 2.6 [2 to 12] | 79.9 ± 8.8 [65 to 95] | 94.1 ± 10.0 [73 to 112] |
| Buyers who check | 60 % | 0.0 ± 0.0 [0 to 0] | 0.9 ± 1.0 [0 to 4] | 12.6 ± 3.4 [5 to 19] | 167.3 ± 12.9 [146 to 187] | 193.9 ± 14.5 [172 to 222] |
| Attacks without a known code | 20 % | 0.0 ± 0.0 [0 to 0] | 0.4 ± 0.5 [0 to 1] | 6.4 ± 2.5 [2 to 13] | 81.4 ± 8.7 [62 to 96] | 95.2 ± 10.2 [75 to 115] |
| Attacks without a known code | 40 % (present) | 0.0 ± 0.0 [0 to 0] | 0.6 ± 0.7 [0 to 2] | 6.5 ± 2.6 [2 to 12] | 79.9 ± 8.8 [65 to 95] | 94.1 ± 10.0 [73 to 112] |
| Attacks without a known code | 80 % | 0.0 ± 0.0 [0 to 0] | 0.7 ± 0.8 [0 to 2] | 6.3 ± 2.3 [2 to 10] | 79.1 ± 8.3 [64 to 96] | 94.0 ± 9.2 [74 to 111] |

Mean ± standard deviation of the runs [smallest to largest run]. FP: honest packs (without copies) with a warning, which are false alarms.

## TN under other assumptions, with the present values (simulated packs, seeds 3000 to 3029, 30 runs)

| Assumption | Value | A: Serial lookup | B: Scan rules | C: Scan rules and score | D: All rules | E: All rules and score |
| --- | --- | --- | --- | --- | --- | --- |
| Packs that are copied | 1 % | 1979.5 ± 3.8 [1971 to 1986] | 1978.7 ± 3.7 [1970 to 1985] | 1972.6 ± 4.7 [1965 to 1983] | 1894.2 ± 8.7 [1878 to 1909] | 1880.4 ± 8.6 [1863 to 1896] |
| Packs that are copied | 5 % (present) | 1901.0 ± 9.0 [1881 to 1919] | 1900.4 ± 9.0 [1881 to 1919] | 1894.5 ± 8.8 [1878 to 1913] | 1821.2 ± 12.0 [1803 to 1843] | 1807.0 ± 13.3 [1784 to 1829] |
| Packs that are copied | 10 % | 1800.4 ± 10.8 [1777 to 1818] | 1800.0 ± 10.7 [1776 to 1818] | 1794.3 ± 11.0 [1771 to 1814] | 1722.1 ± 11.8 [1688 to 1737] | 1708.9 ± 12.7 [1679 to 1729] |
| Buyers who check | 10 % | 1895.7 ± 11.6 [1872 to 1925] | 1895.5 ± 11.6 [1872 to 1925] | 1893.1 ± 11.4 [1869 to 1920] | 1868.4 ± 12.6 [1837 to 1898] | 1864.4 ± 12.9 [1828 to 1894] |
| Buyers who check | 30 % (present) | 1901.0 ± 9.0 [1881 to 1919] | 1900.4 ± 9.0 [1881 to 1919] | 1894.5 ± 8.8 [1878 to 1913] | 1821.2 ± 12.0 [1803 to 1843] | 1807.0 ± 13.3 [1784 to 1829] |
| Buyers who check | 60 % | 1897.4 ± 10.6 [1872 to 1921] | 1896.5 ± 10.6 [1872 to 1921] | 1884.7 ± 10.2 [1867 to 1911] | 1730.1 ± 16.0 [1707 to 1771] | 1703.5 ± 17.1 [1672 to 1746] |
| Attacks without a known code | 20 % | 1898.8 ± 11.2 [1876 to 1920] | 1898.4 ± 11.3 [1876 to 1919] | 1892.4 ± 10.2 [1871 to 1909] | 1817.4 ± 14.3 [1791 to 1852] | 1803.6 ± 15.7 [1773 to 1834] |
| Attacks without a known code | 40 % (present) | 1901.0 ± 9.0 [1881 to 1919] | 1900.4 ± 9.0 [1881 to 1919] | 1894.5 ± 8.8 [1878 to 1913] | 1821.2 ± 12.0 [1803 to 1843] | 1807.0 ± 13.3 [1784 to 1829] |
| Attacks without a known code | 80 % | 1901.2 ± 9.2 [1880 to 1917] | 1900.6 ± 9.4 [1879 to 1916] | 1895.0 ± 8.8 [1877 to 1909] | 1822.1 ± 12.3 [1791 to 1839] | 1807.3 ± 13.1 [1777 to 1829] |

Mean ± standard deviation of the runs [smallest to largest run]. TN: honest packs without a warning.

## FN under other assumptions, with the present values (simulated packs, seeds 3000 to 3029, 30 runs)

| Assumption | Value | A: Serial lookup | B: Scan rules | C: Scan rules and score | D: All rules | E: All rules and score |
| --- | --- | --- | --- | --- | --- | --- |
| Packs that are copied | 1 % | 20.5 ± 3.8 [14 to 29] | 7.8 ± 3.2 [1 to 16] | 7.7 ± 3.2 [1 to 16] | 3.2 ± 1.8 [0 to 7] | 3.1 ± 1.7 [0 to 7] |
| Packs that are copied | 5 % (present) | 99.0 ± 9.0 [81 to 119] | 38.1 ± 5.5 [27 to 51] | 37.8 ± 5.4 [27 to 50] | 14.3 ± 3.9 [8 to 21] | 13.4 ± 3.7 [7 to 19] |
| Packs that are copied | 10 % | 199.6 ± 10.8 [182 to 223] | 77.8 ± 7.8 [57 to 97] | 77.4 ± 7.8 [57 to 96] | 30.5 ± 5.2 [19 to 43] | 28.6 ± 4.6 [18 to 38] |
| Buyers who check | 10 % | 104.3 ± 11.6 [75 to 128] | 87.7 ± 9.9 [65 to 104] | 87.4 ± 9.9 [65 to 104] | 47.8 ± 7.2 [34 to 64] | 46.0 ± 6.8 [33 to 61] |
| Buyers who check | 30 % (present) | 99.0 ± 9.0 [81 to 119] | 38.1 ± 5.5 [27 to 51] | 37.8 ± 5.4 [27 to 50] | 14.3 ± 3.9 [8 to 21] | 13.4 ± 3.7 [7 to 19] |
| Buyers who check | 60 % | 102.6 ± 10.6 [79 to 128] | 14.8 ± 4.2 [7 to 24] | 14.7 ± 4.2 [7 to 24] | 3.2 ± 2.2 [0 to 9] | 2.9 ± 2.1 [0 to 9] |
| Attacks without a known code | 20 % | 101.2 ± 11.2 [80 to 124] | 36.4 ± 5.6 [26 to 48] | 36.2 ± 5.6 [26 to 48] | 10.8 ± 3.3 [6 to 21] | 10.1 ± 3.1 [6 to 20] |
| Attacks without a known code | 40 % (present) | 99.0 ± 9.0 [81 to 119] | 38.1 ± 5.5 [27 to 51] | 37.8 ± 5.4 [27 to 50] | 14.3 ± 3.9 [8 to 21] | 13.4 ± 3.7 [7 to 19] |
| Attacks without a known code | 80 % | 98.8 ± 9.2 [83 to 120] | 43.2 ± 6.4 [31 to 62] | 42.7 ± 6.4 [31 to 62] | 22.0 ± 5.4 [13 to 35] | 19.7 ± 4.6 [13 to 31] |

Mean ± standard deviation of the runs [smallest to largest run]. FN: copied packs without a warning.

## Precision under other assumptions, with the present values (simulated packs, seeds 3000 to 3029, 30 runs)

| Assumption | Value | A: Serial lookup | B: Scan rules | C: Scan rules and score | D: All rules | E: All rules and score |
| --- | --- | --- | --- | --- | --- | --- |
| Packs that are copied | 1 % | none | 0.939 ± 0.059 [0.750 to 1.000] | 0.649 ± 0.090 [0.462 to 0.875] | 0.168 ± 0.030 [0.117 to 0.239] | 0.149 ± 0.027 [0.100 to 0.213] |
| Packs that are copied | 5 % (present) | none | 0.990 ± 0.011 [0.968 to 1.000] | 0.903 ± 0.038 [0.806 to 0.966] | 0.515 ± 0.038 [0.451 to 0.590] | 0.477 ± 0.037 [0.404 to 0.541] |
| Packs that are copied | 10 % | none | 0.996 ± 0.005 [0.983 to 1.000] | 0.952 ± 0.022 [0.891 to 0.982] | 0.683 ± 0.026 [0.640 to 0.746] | 0.652 ± 0.026 [0.603 to 0.712] |
| Buyers who check | 10 % | none | 0.987 ± 0.031 [0.867 to 1.000] | 0.861 ± 0.094 [0.667 to 1.000] | 0.672 ± 0.045 [0.534 to 0.737] | 0.648 ± 0.049 [0.506 to 0.722] |
| Buyers who check | 30 % (present) | none | 0.990 ± 0.011 [0.968 to 1.000] | 0.903 ± 0.038 [0.806 to 0.966] | 0.515 ± 0.038 [0.451 to 0.590] | 0.477 ± 0.037 [0.404 to 0.541] |
| Buyers who check | 60 % | none | 0.990 ± 0.012 [0.952 to 1.000] | 0.874 ± 0.035 [0.793 to 0.958] | 0.373 ± 0.032 [0.319 to 0.441] | 0.340 ± 0.031 [0.287 to 0.406] |
| Attacks without a known code | 20 % | none | 0.994 ± 0.008 [0.980 to 1.000] | 0.909 ± 0.039 [0.803 to 0.977] | 0.526 ± 0.039 [0.422 to 0.635] | 0.489 ± 0.039 [0.390 to 0.590] |
| Attacks without a known code | 40 % (present) | none | 0.990 ± 0.011 [0.968 to 1.000] | 0.903 ± 0.038 [0.806 to 0.966] | 0.515 ± 0.038 [0.451 to 0.590] | 0.477 ± 0.037 [0.404 to 0.541] |
| Attacks without a known code | 80 % | none | 0.989 ± 0.013 [0.962 to 1.000] | 0.899 ± 0.037 [0.833 to 0.970] | 0.492 ± 0.037 [0.430 to 0.563] | 0.457 ± 0.036 [0.395 to 0.546] |

Mean ± standard deviation of the runs [smallest to largest run]. Higher is better. “None” means that there was nothing to measure in any run, such as the precision without a warning. “(5 runs)” means that only 5 runs have a value, and the others are left out.

## Recall under other assumptions, with the present values (simulated packs, seeds 3000 to 3029, 30 runs)

| Assumption | Value | A: Serial lookup | B: Scan rules | C: Scan rules and score | D: All rules | E: All rules and score |
| --- | --- | --- | --- | --- | --- | --- |
| Packs that are copied | 1 % | 0.000 ± 0.000 [0.000 to 0.000] | 0.628 ± 0.119 [0.385 to 0.933] | 0.631 ± 0.119 [0.385 to 0.933] | 0.847 ± 0.084 [0.632 to 1.000] | 0.850 ± 0.082 [0.632 to 1.000] |
| Packs that are copied | 5 % (present) | 0.000 ± 0.000 [0.000 to 0.000] | 0.615 ± 0.048 [0.481 to 0.697] | 0.617 ± 0.046 [0.506 to 0.697] | 0.855 ± 0.038 [0.790 to 0.918] | 0.865 ± 0.036 [0.802 to 0.924] |
| Packs that are copied | 10 % | 0.000 ± 0.000 [0.000 to 0.000] | 0.610 ± 0.035 [0.542 to 0.700] | 0.612 ± 0.035 [0.547 to 0.700] | 0.847 ± 0.023 [0.776 to 0.900] | 0.857 ± 0.020 [0.812 to 0.905] |
| Buyers who check | 10 % | 0.000 ± 0.000 [0.000 to 0.000] | 0.158 ± 0.032 [0.105 to 0.212] | 0.161 ± 0.031 [0.109 to 0.212] | 0.540 ± 0.053 [0.451 to 0.620] | 0.557 ± 0.052 [0.468 to 0.641] |
| Buyers who check | 30 % (present) | 0.000 ± 0.000 [0.000 to 0.000] | 0.615 ± 0.048 [0.481 to 0.697] | 0.617 ± 0.046 [0.506 to 0.697] | 0.855 ± 0.038 [0.790 to 0.918] | 0.865 ± 0.036 [0.802 to 0.924] |
| Buyers who check | 60 % | 0.000 ± 0.000 [0.000 to 0.000] | 0.856 ± 0.037 [0.786 to 0.931] | 0.858 ± 0.037 [0.789 to 0.931] | 0.968 ± 0.022 [0.905 to 1.000] | 0.972 ± 0.022 [0.911 to 1.000] |
| Attacks without a known code | 20 % | 0.000 ± 0.000 [0.000 to 0.000] | 0.641 ± 0.035 [0.591 to 0.714] | 0.643 ± 0.036 [0.591 to 0.724] | 0.894 ± 0.029 [0.819 to 0.941] | 0.900 ± 0.028 [0.828 to 0.941] |
| Attacks without a known code | 40 % (present) | 0.000 ± 0.000 [0.000 to 0.000] | 0.615 ± 0.048 [0.481 to 0.697] | 0.617 ± 0.046 [0.506 to 0.697] | 0.855 ± 0.038 [0.790 to 0.918] | 0.865 ± 0.036 [0.802 to 0.924] |
| Attacks without a known code | 80 % | 0.000 ± 0.000 [0.000 to 0.000] | 0.563 ± 0.050 [0.462 to 0.677] | 0.567 ± 0.049 [0.473 to 0.677] | 0.778 ± 0.048 [0.701 to 0.868] | 0.801 ± 0.042 [0.725 to 0.868] |

Mean ± standard deviation of the runs [smallest to largest run]. Higher is better.

## F1 under other assumptions, with the present values (simulated packs, seeds 3000 to 3029, 30 runs)

| Assumption | Value | A: Serial lookup | B: Scan rules | C: Scan rules and score | D: All rules | E: All rules and score |
| --- | --- | --- | --- | --- | --- | --- |
| Packs that are copied | 1 % | 0.000 ± 0.000 [0.000 to 0.000] | 0.747 ± 0.090 [0.541 to 0.966] | 0.635 ± 0.091 [0.444 to 0.903] | 0.280 ± 0.043 [0.197 to 0.377] | 0.253 ± 0.041 [0.173 to 0.344] |
| Packs that are copied | 5 % (present) | 0.000 ± 0.000 [0.000 to 0.000] | 0.757 ± 0.037 [0.650 to 0.816] | 0.732 ± 0.037 [0.641 to 0.783] | 0.642 ± 0.034 [0.574 to 0.703] | 0.614 ± 0.034 [0.548 to 0.669] |
| Packs that are copied | 10 % | 0.000 ± 0.000 [0.000 to 0.000] | 0.756 ± 0.027 [0.703 to 0.821] | 0.745 ± 0.030 [0.680 to 0.813] | 0.756 ± 0.019 [0.715 to 0.796] | 0.740 ± 0.018 [0.705 to 0.776] |
| Buyers who check | 10 % | 0.000 ± 0.000 [0.000 to 0.000] | 0.271 ± 0.047 [0.190 to 0.346] | 0.270 ± 0.046 [0.194 to 0.346] | 0.598 ± 0.043 [0.510 to 0.664] | 0.598 ± 0.045 [0.503 to 0.670] |
| Buyers who check | 30 % (present) | 0.000 ± 0.000 [0.000 to 0.000] | 0.757 ± 0.037 [0.650 to 0.816] | 0.732 ± 0.037 [0.641 to 0.783] | 0.642 ± 0.034 [0.574 to 0.703] | 0.614 ± 0.034 [0.548 to 0.669] |
| Buyers who check | 60 % | 0.000 ± 0.000 [0.000 to 0.000] | 0.918 ± 0.022 [0.880 to 0.964] | 0.865 ± 0.027 [0.807 to 0.923] | 0.537 ± 0.034 [0.475 to 0.611] | 0.503 ± 0.035 [0.437 to 0.578] |
| Attacks without a known code | 20 % | 0.000 ± 0.000 [0.000 to 0.000] | 0.779 ± 0.026 [0.741 to 0.829] | 0.752 ± 0.032 [0.695 to 0.822] | 0.661 ± 0.034 [0.569 to 0.740] | 0.633 ± 0.035 [0.542 to 0.708] |
| Attacks without a known code | 40 % (present) | 0.000 ± 0.000 [0.000 to 0.000] | 0.757 ± 0.037 [0.650 to 0.816] | 0.732 ± 0.037 [0.641 to 0.783] | 0.642 ± 0.034 [0.574 to 0.703] | 0.614 ± 0.034 [0.548 to 0.669] |
| Attacks without a known code | 80 % | 0.000 ± 0.000 [0.000 to 0.000] | 0.716 ± 0.040 [0.632 to 0.807] | 0.694 ± 0.041 [0.606 to 0.798] | 0.602 ± 0.035 [0.533 to 0.674] | 0.581 ± 0.034 [0.512 to 0.639] |

Mean ± standard deviation of the runs [smallest to largest run]. Higher is better.

## False alarm rate under other assumptions, with the present values (simulated packs, seeds 3000 to 3029, 30 runs)

| Assumption | Value | A: Serial lookup | B: Scan rules | C: Scan rules and score | D: All rules | E: All rules and score |
| --- | --- | --- | --- | --- | --- | --- |
| Packs that are copied | 1 % | 0.000 ± 0.000 [0.000 to 0.000] | 0.0004 ± 0.0004 [0.000 to 0.001] | 0.004 ± 0.001 [0.001 to 0.006] | 0.043 ± 0.004 [0.037 to 0.051] | 0.050 ± 0.004 [0.042 to 0.059] |
| Packs that are copied | 5 % (present) | 0.000 ± 0.000 [0.000 to 0.000] | 0.0003 ± 0.0004 [0.000 to 0.001] | 0.003 ± 0.001 [0.001 to 0.006] | 0.042 ± 0.005 [0.034 to 0.050] | 0.049 ± 0.005 [0.038 to 0.059] |
| Packs that are copied | 10 % | 0.000 ± 0.000 [0.000 to 0.000] | 0.0002 ± 0.0003 [0.000 to 0.001] | 0.003 ± 0.002 [0.001 to 0.008] | 0.043 ± 0.004 [0.034 to 0.051] | 0.051 ± 0.005 [0.040 to 0.061] |
| Buyers who check | 10 % | 0.000 ± 0.000 [0.000 to 0.000] | 0.0001 ± 0.0003 [0.000 to 0.001] | 0.001 ± 0.001 [0.000 to 0.003] | 0.014 ± 0.002 [0.011 to 0.019] | 0.017 ± 0.002 [0.012 to 0.024] |
| Buyers who check | 30 % (present) | 0.000 ± 0.000 [0.000 to 0.000] | 0.0003 ± 0.0004 [0.000 to 0.001] | 0.003 ± 0.001 [0.001 to 0.006] | 0.042 ± 0.005 [0.034 to 0.050] | 0.049 ± 0.005 [0.038 to 0.059] |
| Buyers who check | 60 % | 0.000 ± 0.000 [0.000 to 0.000] | 0.0005 ± 0.001 [0.000 to 0.002] | 0.007 ± 0.002 [0.003 to 0.010] | 0.088 ± 0.007 [0.077 to 0.099] | 0.102 ± 0.008 [0.091 to 0.117] |
| Attacks without a known code | 20 % | 0.000 ± 0.000 [0.000 to 0.000] | 0.0002 ± 0.0003 [0.000 to 0.001] | 0.003 ± 0.001 [0.001 to 0.007] | 0.043 ± 0.005 [0.033 to 0.050] | 0.050 ± 0.005 [0.040 to 0.061] |
| Attacks without a known code | 40 % (present) | 0.000 ± 0.000 [0.000 to 0.000] | 0.0003 ± 0.0004 [0.000 to 0.001] | 0.003 ± 0.001 [0.001 to 0.006] | 0.042 ± 0.005 [0.034 to 0.050] | 0.049 ± 0.005 [0.038 to 0.059] |
| Attacks without a known code | 80 % | 0.000 ± 0.000 [0.000 to 0.000] | 0.0004 ± 0.0004 [0.000 to 0.001] | 0.003 ± 0.001 [0.001 to 0.005] | 0.042 ± 0.004 [0.034 to 0.051] | 0.049 ± 0.005 [0.039 to 0.058] |

Mean ± standard deviation of the runs [smallest to largest run]. Lower is better.
