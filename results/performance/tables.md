# Times of the running system

Made from the JSON files in this folder by `bash app.sh measure --tables`. No figure is typed by
hand.

**Four organisations share one computer here**, with their peers, gateways, the API, the database
and the program that measures. Between real organisations there would be a network, which takes
longer. The figures hold for the computer in each heading, and are no promise for another one.

How it was measured:

- A time runs from the sending of a request to its complete answer, as the measuring program sees
  it. Only complete and right answers have a time. All others are counted in the last column, by
  their HTTP status and code: 202 means that the ledger had not confirmed the write yet.
- “At the same time” is the number of workers. Each sends its next request as soon as its last one
  is answered (a closed loop). So a slow system also gets fewer requests, and the times do not show
  what happens when more and more arrive.
- Each level was measured in several rounds, in an order that changes from round to round.
  Connections were opened, and each kind of request was sent at least once, before anything was
  counted.
- The median is the time in the middle. 95 % of the answers took at most the 95th percentile
  (nearest rank); it is not given for fewer than 20 answers.
- “Complete in a second” divides the complete answers by the time from the first sending to the last
  answer of each round.
- “Processors at work” is the average during the level: of this program alone, and of the whole
  computer with everything on it.
- Unless a heading says otherwise, requests went straight to the API on port 8000, without
  encryption and **without the web server's limit** of 5 checks a second for one address.

## cloud-4cpu, 2026-12-30 19:47 UTC, short trial run, four organisations on one computer

|  |  |
| --- | --- |
| Processor | Intel(R) Xeon(R) Processor @ 2.10GHz, 4 processors |
| Memory | 15.7 GiB |
| Kernel | 6.18.44-fc-v5796 |
| Docker | 29.10.1 |
| Hyperledger Fabric | 2.5.17 |
| PostgreSQL | 17.12 |
| Python | 3.12.16 (API), 3.12.3 (this program) |
| Commit of the project folder | 686ac454132e9e3f196a69fcd71a0001c528b446 |
| A block closes | after 2 s or with 10 writes |
| Ledger height | 1344 before, 1379 after |
| Processes waiting before the run (load average) | 0.63 |
| Time of the whole run | 1.4 minutes |

The packs that a run adds can never be removed from the ledger, only with the whole system. Added for ever: 123 packs in 75 transactions. Planned were 123 packs in 75. Rows in the database:

| Table | Before | To be added | Added |
| --- | --- | --- | --- |
| medicines | 242 | 1 | 1 |
| medicine_batches | 323 | 1 | 1 |
| unit_groups | 307 | 6 | 6 |
| medicine_units | 722 | 123 | 123 |
| scratch_verifiers | 722 | 123 | 123 |
| shipments | 519 | 5 | 5 |
| shipment_items | 1042 | 150 | 150 |
| sales | 208 | 29 | 29 |
| redemptions | 115 | 29 | 29 |
| scan_records | 671 | 144 | 144 |
| blockchain_transactions | 2633 | 75 | 75 |
| audit_logs | 3418 | 76 | 76 |
| suspicious_activities | 128 | 0 | 0 |

No alert was raised: 82 were open before and after.

### Registration of packs, one request at a time (cloud-4cpu, 2026-12-30 19:47 UTC, short trial run, four organisations on one computer)

Each complete answer is one transaction that the ledger has committed: the API answers so only then. A single write waits up to 2 s for its block, because the ledger closes a block after 2 s or with 10 transactions. Several at the same time share a block.

| Packs in the request | Complete answers | Median (ms) | 95th percentile (ms) | Smallest (ms) | Largest (ms) | Complete in a second | Processors at work: this program | Processors at work: computer | Other answers |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 2 | 2079 | too few | 2076 | 2082 | 0.48 | 0.00 | 0.28 | none |
| 10 | 2 | 2117 | too few | 2114 | 2120 | 0.47 | 0.00 | 0.24 | none |
| 100 | 1 | 2398 | too few | 2398 | 2398 | 0.42 | 0.00 | 0.45 | none |

### Shipment of packs, one request at a time (cloud-4cpu, 2026-12-30 19:47 UTC, short trial run, four organisations on one computer)

Each complete answer is one transaction that the ledger has committed: the API answers so only then. A single write waits up to 2 s for its block, because the ledger closes a block after 2 s or with 10 transactions. Several at the same time share a block.

| Packs in the shipment | Complete answers | Median (ms) | 95th percentile (ms) | Smallest (ms) | Largest (ms) | Complete in a second | Processors at work: this program | Processors at work: computer | Other answers |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 10 | 2 | 2106 | too few | 2101 | 2110 | 0.47 | 0.00 | 0.25 | none |
| 100 | 1 | 2426 | too few | 2426 | 2426 | 0.41 | 0.00 | 0.48 | none |

### Acceptance of a shipment, one request at a time (cloud-4cpu, 2026-12-30 19:47 UTC, short trial run, four organisations on one computer)

Each complete answer is one transaction that the ledger has committed: the API answers so only then. A single write waits up to 2 s for its block, because the ledger closes a block after 2 s or with 10 transactions. Several at the same time share a block.

| Packs in the shipment | Complete answers | Median (ms) | 95th percentile (ms) | Smallest (ms) | Largest (ms) | Complete in a second | Processors at work: this program | Processors at work: computer | Other answers |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 10 | 2 | 2108 | too few | 2108 | 2108 | 0.47 | 0.00 | 0.30 | none |
| 100 | 1 | 2419 | too few | 2419 | 2419 | 0.41 | 0.00 | 0.58 | none |

### Sale of a pack (cloud-4cpu, 2026-12-30 19:47 UTC, short trial run, four organisations on one computer)

Each complete answer is one transaction that the ledger has committed: the API answers so only then. A single write waits up to 2 s for its block, because the ledger closes a block after 2 s or with 10 transactions. Several at the same time share a block.

| At the same time | Complete answers | Median (ms) | 95th percentile (ms) | Smallest (ms) | Largest (ms) | Complete in a second | Processors at work: this program | Processors at work: computer | Other answers |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 4 | 2069 | too few | 2064 | 2071 | 0.48 | 0.00 | 0.27 | none |
| 4 | 8 | 2190 | too few | 2112 | 2270 | 1.82 | 0.00 | 0.40 | none |
| 8 | 16 | 2214 | too few | 2187 | 2231 | 3.60 | 0.01 | 0.46 | none |

### Use of a scratch code (cloud-4cpu, 2026-12-30 19:47 UTC, short trial run, four organisations on one computer)

Each complete answer is one transaction that the ledger has committed: the API answers so only then. A single write waits up to 2 s for its block, because the ledger closes a block after 2 s or with 10 transactions. Several at the same time share a block.

| At the same time | Complete answers | Median (ms) | 95th percentile (ms) | Smallest (ms) | Largest (ms) | Complete in a second | Processors at work: this program | Processors at work: computer | Other answers |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 4 | 2131 | too few | 2128 | 2138 | 0.47 | 0.00 | 0.37 | none |
| 4 | 8 | 2234 | too few | 2207 | 2268 | 1.78 | 0.00 | 0.42 | none |
| 8 | 16 | 2371 | too few | 2320 | 2425 | 3.34 | 0.00 | 0.67 | none |

### Check of a label, unused pack (cloud-4cpu, 2026-12-30 19:47 UTC, short trial run, four organisations on one computer)

The API reads the ledger twice for each check, stores the check and judges the pack. It writes nothing to the ledger. Measured straight at the API, without the web server's limit of 5 checks a second for one address.

| At the same time | Complete answers | Median (ms) | 95th percentile (ms) | Smallest (ms) | Largest (ms) | Complete in a second | Processors at work: this program | Processors at work: computer | Other answers |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 20 | 50.1 | 54.1 | 44.8 | 54.6 | 19.98 | 0.03 | 1.28 | none |
| 16 | 32 | 333 | 390 | 204 | 395 | 41.32 | 0.07 | 2.89 | none |

### Check of a label, used pack (cloud-4cpu, 2026-12-30 19:47 UTC, short trial run, four organisations on one computer)

The API reads the ledger twice for each check, stores the check and judges the pack. It writes nothing to the ledger. Measured straight at the API, without the web server's limit of 5 checks a second for one address.

| At the same time | Complete answers | Median (ms) | 95th percentile (ms) | Smallest (ms) | Largest (ms) | Complete in a second | Processors at work: this program | Processors at work: computer | Other answers |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 20 | 53.2 | 56.9 | 45.6 | 58.4 | 19.13 | 0.02 | 1.31 | none |
| 16 | 32 | 386 | 466 | 171 | 470 | 36.16 | 0.06 | 2.76 | none |

### One buyer alone, check of a label through the web server (cloud-4cpu, 2026-12-30 19:47 UTC, short trial run, four organisations on one computer)

This is nearest to what a person waits for: over HTTPS on port 5173, with pauses that keep within the web server's limit. The page itself, the camera and a real network are not in it.

| At the same time | Complete answers | Median (ms) | 95th percentile (ms) | Smallest (ms) | Largest (ms) | Complete in a second | Processors at work: this program | Processors at work: computer | Other answers |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 5 | 56.6 | too few | 45.8 | 59.8 | - | 0.01 | 0.54 | none |

### Judging a pack, in the test database (cloud-4cpu, 2026-12-30 19:47 UTC, short trial run, four organisations on one computer)

The application's own function, called directly and not through the API. The test database is nearly empty and kept in memory, so the real one can be slower.

| Checks of the pack | Complete answers | Median (ms) | 95th percentile (ms) | Smallest (ms) | Largest (ms) | Complete in a second | Processors at work: this program | Processors at work: computer | Other answers |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 20 | 5.3 | 8.0 | 4.0 | 8.0 | 184.84 | 0.67 | 0.83 | none |
| 50 | 20 | 7.1 | 9.2 | 4.5 | 10.0 | 142.55 | 0.65 | 0.86 | none |
| 500 | 20 | 10.1 | 11.4 | 8.1 | 11.7 | 99.75 | 0.70 | 1.20 | none |

## cloud-4cpu, 2026-12-30 19:49 UTC, complete run, four organisations on one computer

|  |  |
| --- | --- |
| Processor | Intel(R) Xeon(R) Processor @ 2.10GHz, 4 processors |
| Memory | 15.7 GiB |
| Kernel | 6.18.44-fc-v5796 |
| Docker | 29.10.1 |
| Hyperledger Fabric | 2.5.17 |
| PostgreSQL | 17.12 |
| Python | 3.12.16 (API), 3.12.3 (this program) |
| Commit of the project folder | 686ac454132e9e3f196a69fcd71a0001c528b446 |
| A block closes | after 2 s or with 10 writes |
| Ledger height | 1379 before, 1609 after |
| Processes waiting before the run (load average) | 1.37 |
| Time of the whole run | 8.9 minutes |

The packs that a run adds can never be removed from the ledger, only with the whole system. Added for ever: 1611 packs in 632 transactions. Planned were 1611 packs in 632. Rows in the database:

| Table | Before | To be added | Added |
| --- | --- | --- | --- |
| medicines | 243 | 1 | 1 |
| medicine_batches | 324 | 1 | 1 |
| unit_groups | 313 | 41 | 41 |
| medicine_units | 845 | 1611 | 1611 |
| scratch_verifiers | 845 | 1611 | 1611 |
| shipments | 524 | 24 | 24 |
| shipment_items | 1192 | 1372 | 1372 |
| sales | 237 | 271 | 271 |
| redemptions | 144 | 271 | 271 |
| scan_records | 815 | 2307 | 2307 |
| blockchain_transactions | 2708 | 632 | 632 |
| audit_logs | 3494 | 633 | 633 |
| suspicious_activities | 128 | 0 | 0 |

No alert was raised: 82 were open before and after.

**13 checks were answered without the pack being judged**, because too many came at once or the database was slow. Their times leave the judging out.

### Registration of packs, one request at a time (cloud-4cpu, 2026-12-30 19:49 UTC, complete run, four organisations on one computer)

Each complete answer is one transaction that the ledger has committed: the API answers so only then. A single write waits up to 2 s for its block, because the ledger closes a block after 2 s or with 10 transactions. Several at the same time share a block.

| Packs in the request | Complete answers | Median (ms) | 95th percentile (ms) | Smallest (ms) | Largest (ms) | Complete in a second | Processors at work: this program | Processors at work: computer | Other answers |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 10 | 2078 | too few | 2063 | 2085 | 0.48 | 0.00 | 0.30 | none |
| 10 | 10 | 2107 | too few | 2089 | 2119 | 0.47 | 0.00 | 0.25 | none |
| 50 | 10 | 2240 | too few | 2195 | 2300 | 0.45 | 0.00 | 0.39 | none |
| 100 | 10 | 2373 | too few | 2339 | 2429 | 0.42 | 0.00 | 0.45 | none |

### Shipment of packs, one request at a time (cloud-4cpu, 2026-12-30 19:49 UTC, complete run, four organisations on one computer)

Each complete answer is one transaction that the ledger has committed: the API answers so only then. A single write waits up to 2 s for its block, because the ledger closes a block after 2 s or with 10 transactions. Several at the same time share a block.

| Packs in the shipment | Complete answers | Median (ms) | 95th percentile (ms) | Smallest (ms) | Largest (ms) | Complete in a second | Processors at work: this program | Processors at work: computer | Other answers |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 10 | 10 | 2099 | too few | 2081 | 2108 | 0.48 | 0.00 | 0.26 | none |
| 100 | 10 | 2310 | too few | 2260 | 2366 | 0.43 | 0.00 | 0.42 | none |

### Acceptance of a shipment, one request at a time (cloud-4cpu, 2026-12-30 19:49 UTC, complete run, four organisations on one computer)

Each complete answer is one transaction that the ledger has committed: the API answers so only then. A single write waits up to 2 s for its block, because the ledger closes a block after 2 s or with 10 transactions. Several at the same time share a block.

| Packs in the shipment | Complete answers | Median (ms) | 95th percentile (ms) | Smallest (ms) | Largest (ms) | Complete in a second | Processors at work: this program | Processors at work: computer | Other answers |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 10 | 10 | 2100 | too few | 2081 | 2112 | 0.48 | 0.00 | 0.28 | none |
| 100 | 10 | 2278 | too few | 2240 | 2344 | 0.44 | 0.00 | 0.41 | none |

### Sale of a pack (cloud-4cpu, 2026-12-30 19:49 UTC, complete run, four organisations on one computer)

Each complete answer is one transaction that the ledger has committed: the API answers so only then. A single write waits up to 2 s for its block, because the ledger closes a block after 2 s or with 10 transactions. Several at the same time share a block.

| At the same time | Complete answers | Median (ms) | 95th percentile (ms) | Smallest (ms) | Largest (ms) | Complete in a second | Processors at work: this program | Processors at work: computer | Other answers |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 30 | 2069 | 2082 | 2058 | 2083 | 0.48 | 0.00 | 0.26 | none |
| 4 | 60 | 2125 | 2147 | 2095 | 2152 | 1.88 | 0.00 | 0.34 | none |
| 8 | 80 | 2203 | 2241 | 2093 | 2251 | 3.06 | 0.00 | 0.43 | none |
| 16 | 100 | 496 | 2188 | 260 | 2222 | 11.17 | 0.01 | 1.22 | none |

### Use of a scratch code (cloud-4cpu, 2026-12-30 19:49 UTC, complete run, four organisations on one computer)

Each complete answer is one transaction that the ledger has committed: the API answers so only then. A single write waits up to 2 s for its block, because the ledger closes a block after 2 s or with 10 transactions. Several at the same time share a block.

| At the same time | Complete answers | Median (ms) | 95th percentile (ms) | Smallest (ms) | Largest (ms) | Complete in a second | Processors at work: this program | Processors at work: computer | Other answers |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 30 | 2126 | 2141 | 2116 | 2158 | 0.47 | 0.00 | 0.29 | none |
| 4 | 60 | 2244 | 2276 | 2209 | 2303 | 1.78 | 0.00 | 0.45 | none |
| 8 | 80 | 2394 | 2476 | 2192 | 2493 | 2.84 | 0.00 | 0.63 | none |
| 16 | 100 | 875 | 2336 | 417 | 2443 | 8.93 | 0.01 | 1.53 | none |

### Check of a label, unused pack (cloud-4cpu, 2026-12-30 19:49 UTC, complete run, four organisations on one computer)

The API reads the ledger twice for each check, stores the check and judges the pack. It writes nothing to the ledger. Measured straight at the API, without the web server's limit of 5 checks a second for one address.

| At the same time | Complete answers | Median (ms) | 95th percentile (ms) | Smallest (ms) | Largest (ms) | Complete in a second | Processors at work: this program | Processors at work: computer | Other answers |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 200 | 43.5 | 51.2 | 32.2 | 67.7 | 22.90 | 0.03 | 1.33 | none |
| 4 | 200 | 79.1 | 106 | 51.0 | 129 | 48.55 | 0.06 | 2.21 | none |
| 8 | 200 | 138 | 177 | 79.3 | 223 | 55.59 | 0.06 | 2.42 | none |
| 16 | 200 | 302 | 436 | 153 | 505 | 49.45 | 0.06 | 2.52 | none |
| 32 | 200 | 617 | 1061 | 183 | 1175 | 46.26 | 0.06 | 2.57 | none |

### Check of a label, used pack (cloud-4cpu, 2026-12-30 19:49 UTC, complete run, four organisations on one computer)

The API reads the ledger twice for each check, stores the check and judges the pack. It writes nothing to the ledger. Measured straight at the API, without the web server's limit of 5 checks a second for one address.

| At the same time | Complete answers | Median (ms) | 95th percentile (ms) | Smallest (ms) | Largest (ms) | Complete in a second | Processors at work: this program | Processors at work: computer | Other answers |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 200 | 44.2 | 58.7 | 32.4 | 107 | 21.70 | 0.03 | 1.28 | none |
| 4 | 200 | 82.9 | 102 | 48.3 | 122 | 47.61 | 0.06 | 2.18 | none |
| 8 | 200 | 148 | 200 | 84.1 | 233 | 51.61 | 0.06 | 2.46 | none |
| 16 | 200 | 324 | 435 | 172 | 579 | 46.82 | 0.06 | 2.63 | none |
| 32 | 200 | 559 | 944 | 199 | 1092 | 49.80 | 0.07 | 2.55 | none |

### One buyer alone, check of a label through the web server (cloud-4cpu, 2026-12-30 19:49 UTC, complete run, four organisations on one computer)

This is nearest to what a person waits for: over HTTPS on port 5173, with pauses that keep within the web server's limit. The page itself, the camera and a real network are not in it.

| At the same time | Complete answers | Median (ms) | 95th percentile (ms) | Smallest (ms) | Largest (ms) | Complete in a second | Processors at work: this program | Processors at work: computer | Other answers |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 30 | 48.8 | 55.9 | 40.2 | 56.1 | - | 0.01 | 0.43 | none |

### Judging a pack, in the test database (cloud-4cpu, 2026-12-30 19:49 UTC, complete run, four organisations on one computer)

The application's own function, called directly and not through the API. The test database is nearly empty and kept in memory, so the real one can be slower.

| Checks of the pack | Complete answers | Median (ms) | 95th percentile (ms) | Smallest (ms) | Largest (ms) | Complete in a second | Processors at work: this program | Processors at work: computer | Other answers |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 200 | 6.7 | 9.3 | 3.9 | 12.7 | 147.86 | 0.64 | 1.15 | none |
| 50 | 200 | 7.0 | 10.1 | 4.2 | 11.7 | 138.50 | 0.64 | 1.00 | none |
| 500 | 200 | 11.4 | 14.0 | 6.5 | 18.2 | 89.84 | 0.69 | 1.28 | none |
