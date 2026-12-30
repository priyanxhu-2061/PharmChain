# Requirements and their tests

Made by `bash app.sh evidence` from `test/evidence.toml` and the results in `evidence.json`. No
result is typed by hand.

A passed test shows what it does, on the computer below and with this version. It does not show that
a requirement is met in every case, or that the system is secure. “What the tests show” says how far
the tests of a line go.

The levels:

- **unit**: one part alone, with pretended neighbours. The contract runs on a pretended ledger, and
  the pages run in a pretended browser.
- **API with a pretended ledger**: requests to the whole API with a real PostgreSQL. The ledger's
  answers are made up.
- **part of the API with a database**: functions of the API called directly, with a real PostgreSQL.
  No request is sent, and the test itself writes the rows that they read.
- **running system**: the containers of this computer, with the real ledger. All four organisations
  are on it.
- **web server alone**: the image of the web server in a container of its own, for this test only,
  with something that never answers in the place of the API.
- **browser, on the running system**: the pages in Chromium, with the same system behind them.
- **browser, with invented answers**: the pages in Chromium, from the running web server. The test
  itself makes up, changes or drops answers of the API. So it shows how a page looks and behaves,
  and not that the system gives such an answer.
- **Git history**: a search in all commits of this copy of the project. Nothing is started.

**This run is not complete evidence:**

- F1: did not run: chaincode/test/medicine.test.ts: a suspended manufacturer cannot register
- F1: did not run: chaincode/test/shipment.test.ts: a suspended organisation cannot ship, accept or reject
- F1: did not run: chaincode/test/verification.test.ts: a suspended pharmacy cannot record a sale
- F2: did not run: backend/tests/test_batches.py: test_a_manufacturer_sees_only_its_own_batches
- F2: did not run: backend/tests/test_shipments.py: test_another_organisations_pack_is_answered_like_an_unknown_one
- F2: did not run: backend/tests/test_sales.py: test_another_pharmacy_sees_none_of_them
- F8: did not run: frontend/e2e/alerts.spec.ts: a buyer is told of the wrong codes of others, and not of an own mistake
- N1: did not run: chaincode/test/verification.test.ts: a pharmacy cannot redeem
- N1: did not run: backend/tests/test_units.py: test_only_a_manufacturer_registers_units
- N2: did not run: test/app.test.sh: no commit holds a password of the database or a certificate authority, an enrolment secret, the pepper or a private key of this installation
- N2: did not run: test/app.test.sh: the blocks of the ledger hold no password, enrolment secret, pepper or private key of the installation, no email address, and no scratch code, device or typed reason of this run
- N3: did not run: test/app.test.sh: the blocks of the ledger hold no password, enrolment secret, pepper or private key of the installation, no email address, and no scratch code, device or typed reason of this run
- S7: did not run: test/app.test.sh: both servers stop some of 40 checks sent one after another, and one more while 20 are open, with 429, and let the staff work

## Requirements and security cases

F1 to F10 and N1 to N6 are the requirements of the design (section 2), and S1 to S7 its security cases (section 12).

|  | Requirement | What the tests show | Not tested here | Tests | Result |
| --- | --- | --- | --- | --- | --- |
| F1 | Organisations register; the regulator approves or suspends them | The contract registers an organisation as pending, and only with the role that is meant for it. Only the regulator approves and suspends: the API and the contract both refuse the others. The real ledger shows a suspension and a new approval. On a pretended ledger, a suspended organisation can no longer register batches or packs, ship, accept, reject or sell. | The registration on the real ledger: it happens when the contract is first deployed, and this run changes nothing there. No page offers it. What a suspended organisation can no longer do, on the running system: the distributor is suspended for a moment only, and tries nothing in that time. | 11 | **did not run** |
| F2 | Users log in and act only within their organisation's role | A user signs in with a password and gets a session cookie that scripts cannot read. The API refuses what belongs to another role. User accounts, batches, packs and sales of another organisation are not found or not listed; of other data this line shows it for none. The pages of other roles send the user away. | - | 18 | **did not run** |
| F3 | Manufacturers register medicines, batches and units, and print labels | A manufacturer adds a medicine, registers a batch and makes packs, on screen and on the real ledger. The sheet of labels is saved as a PDF, and the QR codes read back from it are those of the packs. A label verifies with the key on the ledger, and a changed one does not. | Labels on paper: no printer was at hand. | 7 | passed |
| F4 | Organisations ship, accept and reject units | Packs go from the manufacturer over the distributor to the pharmacy, on screen and on the real ledger. Only the named receiver accepts or rejects, and rejected packs are the sender's again. Rejecting is tested through the API, not on screen. | - | 9 | passed |
| F5 | Pharmacies record one sale per unit | The pharmacy that holds a pack records its sale. The contract refuses a second sale, and the API and the page pass its answer on. Of two sales at the same moment one counts: this is shown with a pretended ledger only. | - | 7 | passed |
| F6 | Manufacturer or regulator requests a recall; regulator approves | Both can ask for a recall, and only the regulator decides. After the approval a pack of the batch is not accepted, shipped or sold. On the real ledger and on screen: a request, its approval, and through the API also a rejection. | - | 10 | passed |
| F7 | Consumers scan a QR code, enter a scratch code and receive a clear result | A browser with a simulated camera reads the QR code of the label sheet. The right code passes once; the same device, another device, a wrong code, a missing sale and a recall each get their own result. A search in the texts of the page finds none of a few words that would promise too much, such as “genuine” or “safe”. | A real phone with its camera and a printed label: none was at hand. The steps are in README.md, "Test with a real phone", and are still open. Whether buyers understand the results: nobody was asked. | 9 | passed |
| F8 | The system raises rule warnings and anomaly scores | Each of the seven rules raises its alert. A score above the limit raises one too; for this test the limit is lowered to 0.01. The API's own reader of the model gives the scores of scikit-learn. On the running system, a second use of a code, a missing sale and several wrong codes raise alerts (rules R1, R2 and R3). | The rules R4 to R7 and the score on the running system: they are tested with rows that the test itself writes into a test database. How many real copies the warnings find: there are no such data. Figures about simulated packs are in results/detection/. | 7 | **did not run** |
| F9 | The regulator investigates and records a decision | The regulator opens a case, closes it with one of three decisions and a reason, and that settles the alerts of the pack. A closed case stays as it is, and of two closings at once one counts. Nobody else can do or read any of it. | - | 8 | passed |
| F10 | Limited offline check of signed label data | Without a connection the page opens again, checks the signature, the expiry date and the stored list of recalls, says that the check is limited, and asks for no code. Nothing is told of a label with a wrong signature. | A real phone without a connection: none was at hand. It must first trust the certificate, and here the browser was told to accept it. | 5 | passed |
| N1 | Authorisation is checked in both the API and the chaincode | For batches, packs, shipments with their acceptance and rejection, sales, recalls and the approval of organisations, the API and the contract each refuse the wrong role. The use of a code is recorded by the regulator only: the contract refuses the others. A buyer has no account, so the API has no role to check there. On the running system both are shown for the registration of a batch: the API refuses a user of the pharmacy, and the contract refuses a call that did not come through the API. | - | 16 | **did not run** |
| N2 | Private keys, peppers and plaintext scratch codes never enter source control or the ledger | These secrets of this installation, as it is now, are in no commit of this copy of the project and in no block of the real ledger: the two passwords of the database, the passwords of the certificate authorities, the enrolment secrets, the pepper, the keys for tokens, labels and both web servers, and the keys of peers, orderer, administrators and gateways. They are searched for as they are written in their files. The blocks also hold none of the scratch codes that the same test had made, and neither the blocks nor the database hold the passwords of its four users in plain text. The API keeps no scratch code and sends none to a gateway. | The own signing keys of the certificate authorities: they are in the Docker volumes of the authorities, and this test does not read them there. Passwords of all other users: the system keeps only their hashes, so there is nothing to search for. None is searched for in the commits. Scratch codes of earlier packs, on the ledger and in the commits: nobody has them any more: the system shows a code once and keeps only its verifier. | 5 | **did not run** |
| N3 | No personal data on the ledger | The blocks of the real ledger hold no email address and none of the reasons and notes that the same test typed. The API sends a hash in place of a reason, and leaves out the note of a shipment. | - | 6 | **did not run** |
| N4 | All evaluation runs are reproducible from a recorded seed and configuration | The same seed gives the same packs. Training again gives the settings of the stored model, and its limit and the scores of sample packs, but for rounding in the last digits. The trees are not compared one by one. On training seeds, a repeated evaluation gives the same bytes. Each result names its seeds, settings, code and versions, and the stored tables are those of the stored results. | The stored results of the evaluation, worked out again with their own seeds: that is a command of its own: bash app.sh evaluate tune --check, and test --check. The same bytes on another computer: none was at hand. | 5 | passed |
| N5 | Latency and throughput are measured and reported; no target is claimed in advance | The program that measures counts a time up to the complete answer, and only for right answers. The stored tables are those of the stored times. | The times themselves: a measurement adds packs that stay on the ledger for ever, so it is not repeated here. The measured times are in results/performance/. That no target is claimed in advance: this is about the documents, and no test reads them. | 4 | passed |
| N6 | Consumer pages work from 375 px width, by keyboard, with text contrast of at least 4.5:1 | At 375, 768, 1024 and 1440 px no screen of the check scrolls sideways. At 375 and 1440 px the tool axe finds no fault, contrast included. Most of the result screens are shown with invented answers, because some of them cannot be brought about at will. A pack is checked with the keyboard alone, at 1440 px, on the running system. | A contrast of 4.5:1 for large text: axe asks for 3:1 there, as WCAG does. What axe cannot judge by itself, a screen reader, and a real phone: a person with the device would have to do it. | 5 | passed |
| S1 | Wrong organisation's token at a gateway | The token of each organisation is sent to all four running gateways. Each takes only its own organisation's and answers the others with 403. A token like that of a user's session, signed for this test, is refused by the regulator's gateway with 401; the other three are not asked. | - | 3 | passed |
| S2 | bypassing the API with another organisation's certificate | Without the API and the gateways, a program calls the real contract with the real certificate of the distributor to register a batch, and with that of the pharmacy to sell a pack that it does not hold. The contract refuses both, and also the distributor who cancels the manufacturer's shipment. | An organisation that runs a changed contract on its own peer: three of four organisations must agree to a change. network/test/network.test.sh checks that, but it stops parts of the network, so it is not part of this run. | 3 | passed |
| S3 | edited PostgreSQL row | A medicine is edited directly in the running database. The history of its pack then says that the record does not match, and says so no more when the edit is undone. The tests of the API do the same with other columns, and the buyer is told that the record does not match. | An edited sale, shipment, recall or user account, and the copies of a pack's owner and status: no test edits them. The API compares only medicine, batch and scratch code verifier with the ledger, and only in the history and the check of a pack, so such an edit can go unnoticed. See "Limitations" in README.md. | 3 | passed |
| S4 | duplicate sale | The pharmacy sells a pack on the real ledger and then sells it again: the contract refuses. The same on screen, from a second window that was opened before the first sale. | - | 4 | passed |
| S5 | two redemptions at once | Ten uses of one pack are sent to the real contract at the same time, and exactly one is committed. Through the web server, two devices that are started together send the right code: the ledger holds one use, and one device passes. One may arrive after the other there. With a pretended ledger, both are made to overlap. | - | 4 | passed |
| S6 | code replay | A scratch code that was used is entered again on the running system, by the same device and by another one. It does not pass again: the same device is told that it checked the pack before, and the other is warned of a possible copy. The ledger still holds one use. | - | 4 | passed |
| S7 | rate limits | Of 40 checks sent one after another from one address, the running web servers, also the one for phones, let at least 15 pass and stop some with 429. While 20 checks from an address are open, one more is stopped. After five wrong passwords for an email address the running API refuses the sixth try. With a pretended ledger, even the right scratch code must wait after ten wrong ones for a pack. | The rate of 5 checks a second: it is in the settings of the web server, with a burst of 20, and no test measures it. The limit of ten wrong scratch codes on the running system: it is tested with a pretended ledger only. Many addresses that attack at the same time: the limits are for one address each, and this run has one computer. | 5 | **did not run** |

## The tests of each line

|  | Level | File | Test | Result |
| --- | --- | --- | --- | --- |
| F1 | unit | `chaincode/test/organisation.test.ts` | a new organisation starts PENDING | passed |
| F1 | unit | `chaincode/test/organisation.test.ts` | an organisation cannot claim another role | passed |
| F1 | unit | `chaincode/test/organisation.test.ts` | only the regulator approves | passed |
| F1 | unit | `chaincode/test/organisation.test.ts` | only the regulator suspends | passed |
| F1 | unit | `chaincode/test/organisation.test.ts` | a suspended organisation can be approved again | passed |
| F1 | unit | `chaincode/test/medicine.test.ts` | a suspended manufacturer cannot register | **did not run** |
| F1 | unit | `chaincode/test/shipment.test.ts` | a suspended organisation cannot ship, accept or reject | **did not run** |
| F1 | unit | `chaincode/test/verification.test.ts` | a suspended pharmacy cannot record a sale | **did not run** |
| F1 | API with a pretended ledger | `backend/tests/test_organisations.py` | test_the_regulator_approves_and_suspends | passed |
| F1 | API with a pretended ledger | `backend/tests/test_organisations.py` | test_only_the_regulator_approves_or_suspends | passed |
| F1 | running system | `test/app.test.sh` | the regulator suspends and re-approves the distributor, and the ledger shows each | passed |
| F2 | API with a pretended ledger | `backend/tests/test_auth.py` | test_login_sets_a_locked_down_cookie_and_keeps_the_token_out_of_the_body | passed |
| F2 | API with a pretended ledger | `backend/tests/test_auth.py` | test_wrong_password_unknown_email_and_inactive_user_answer_alike | passed |
| F2 | API with a pretended ledger | `backend/tests/test_auth.py` | test_a_role_guard_lets_only_the_named_roles_through | passed |
| F2 | API with a pretended ledger | `backend/tests/test_users.py` | test_another_organisations_user_gives_404 | passed |
| F2 | API with a pretended ledger | `backend/tests/test_batches.py` | test_a_manufacturer_sees_only_its_own_batches | **did not run** |
| F2 | API with a pretended ledger | `backend/tests/test_shipments.py` | test_another_organisations_pack_is_answered_like_an_unknown_one | **did not run** |
| F2 | API with a pretended ledger | `backend/tests/test_sales.py` | test_another_pharmacy_sees_none_of_them | **did not run** |
| F2 | API with a pretended ledger | `backend/tests/test_medicines.py` | test_other_roles_read_but_cannot_create | passed |
| F2 | API with a pretended ledger | `backend/tests/test_batches.py` | test_distributors_and_pharmacies_use_no_batches | passed |
| F2 | API with a pretended ledger | `backend/tests/test_shipments.py` | test_only_a_manufacturer_or_distributor_ships | passed |
| F2 | API with a pretended ledger | `backend/tests/test_sales.py` | test_only_a_pharmacy_sells_and_lists_sales | passed |
| F2 | running system | `test/app.test.sh` | login through port 5173 sets the Secure, HttpOnly, SameSite=Strict cookie, and requests arrive whole | passed |
| F2 | running system | `test/app.test.sh` | a pharmacy user registering a batch gets 403 | passed |
| F2 | running system | `test/app.test.sh` | alerts, checks and cases are for the regulator only | passed |
| F2 | browser, on the running system | `frontend/e2e/access.spec.ts` | manufacturer: the menu has the pages of this role only, and the others send away | passed |
| F2 | browser, on the running system | `frontend/e2e/access.spec.ts` | distributor: the menu has the pages of this role only, and the others send away | passed |
| F2 | browser, on the running system | `frontend/e2e/access.spec.ts` | pharmacy: the menu has the pages of this role only, and the others send away | passed |
| F2 | browser, on the running system | `frontend/e2e/access.spec.ts` | regulator: the menu has the pages of this role only, and the others send away | passed |
| F3 | unit | `chaincode/test/medicine.test.ts` | a manufacturer registers a batch and units | passed |
| F3 | API with a pretended ledger | `backend/tests/test_medicines.py` | test_manufacturer_creates | passed |
| F3 | API with a pretended ledger | `backend/tests/test_batches.py` | test_a_committed_batch_returns_201_and_the_ledger_got_the_hash_of_the_row | passed |
| F3 | API with a pretended ledger | `backend/tests/test_units.py` | test_committed_units_match_their_labels_and_the_ledger | passed |
| F3 | running system | `test/app.test.sh` | a manufacturer admin logs in, creates a medicine and registers a batch | passed |
| F3 | running system | `test/app.test.sh` | units get labels that verify with the key read from the ledger, and changed ones do not | passed |
| F3 | browser, on the running system | `frontend/e2e/path.spec.ts` | three packs are made, labelled, shipped twice, and one is sold, once | passed |
| F4 | unit | `chaincode/test/shipment.test.ts` | a unit moves manufacturer to distributor to pharmacy | passed |
| F4 | unit | `chaincode/test/shipment.test.ts` | only the named receiver can accept | passed |
| F4 | unit | `chaincode/test/shipment.test.ts` | rejection returns units to the sender state | passed |
| F4 | API with a pretended ledger | `backend/tests/test_shipments.py` | test_units_move_from_manufacturer_to_distributor_to_pharmacy | passed |
| F4 | API with a pretended ledger | `backend/tests/test_shipments.py` | test_rejected_and_cancelled_units_return_to_the_sender | passed |
| F4 | API with a pretended ledger | `backend/tests/test_shipments.py` | test_only_the_receiver_answers_and_only_the_sender_cancels | passed |
| F4 | running system | `test/app.test.sh` | a pack goes from the manufacturer over the distributor to the pharmacy and is sold, and the ledger's history shows each step | passed |
| F4 | running system | `test/app.test.sh` | a second sale gives ALREADY_SOLD, and rejected packs are the manufacturer's again | passed |
| F4 | browser, on the running system | `frontend/e2e/path.spec.ts` | three packs are made, labelled, shipped twice, and one is sold, once | passed |
| F5 | unit | `chaincode/test/verification.test.ts` | a pharmacy sells once | passed |
| F5 | unit | `chaincode/test/verification.test.ts` | a distributor cannot record a sale | passed |
| F5 | unit | `chaincode/test/verification.test.ts` | a pharmacy can only sell a unit it owns and holds | passed |
| F5 | API with a pretended ledger | `backend/tests/test_sales.py` | test_a_committed_sale_marks_the_pack_sold | passed |
| F5 | API with a pretended ledger | `backend/tests/test_sales.py` | test_two_sales_of_one_pack_at_the_same_moment | passed |
| F5 | running system | `test/app.test.sh` | a second sale gives ALREADY_SOLD, and rejected packs are the manufacturer's again | passed |
| F5 | browser, on the running system | `frontend/e2e/path.spec.ts` | three packs are made, labelled, shipped twice, and one is sold, once | passed |
| F6 | unit | `chaincode/test/recall.test.ts` | a manufacturer requests and the regulator approves | passed |
| F6 | unit | `chaincode/test/recall.test.ts` | the regulator can request a recall | passed |
| F6 | unit | `chaincode/test/recall.test.ts` | only a manufacturer or the regulator can request a recall | passed |
| F6 | unit | `chaincode/test/recall.test.ts` | only the regulator can decide a recall | passed |
| F6 | API with a pretended ledger | `backend/tests/test_recalls.py` | test_a_committed_request_is_open_and_the_ledger_got_the_reason_hash | passed |
| F6 | API with a pretended ledger | `backend/tests/test_recalls.py` | test_the_regulator_decides | passed |
| F6 | API with a pretended ledger | `backend/tests/test_recalls.py` | test_only_the_regulator_decides | passed |
| F6 | running system | `test/app.test.sh` | a recall is requested and rejected on the ledger | passed |
| F6 | running system | `test/app.test.sh` | a recalled pack is not accepted, shipped or sold, but can be rejected; a shipment is cancelled | passed |
| F6 | browser, on the running system | `frontend/e2e/recall.spec.ts` | the regulator recalls a batch, and the pharmacy can no longer sell its packs | passed |
| F7 | API with a pretended ledger | `backend/tests/test_verify.py` | test_a_right_label_shows_the_pack_and_asks_for_the_code | passed |
| F7 | API with a pretended ledger | `backend/tests/test_redeem.py` | test_the_right_code_passes_once | passed |
| F7 | API with a pretended ledger | `backend/tests/test_redeem.py` | test_another_device_is_told_that_the_code_was_used | passed |
| F7 | API with a pretended ledger | `backend/tests/test_redeem.py` | test_a_wrong_code_tells_nothing_about_the_sale | passed |
| F7 | unit | `frontend/src/verify/Result.test.tsx` | no text promises anything about the medicine | passed |
| F7 | running system | `test/app.test.sh` | through the web server, a scratch code passes once, and a second device is told that it was used | passed |
| F7 | running system | `test/app.test.sh` | port 5174 gives the check of a pack, its files and the authority, and nothing else; new labels open it | passed |
| F7 | browser, on the running system | `frontend/e2e/consumer.spec.ts` | a pack goes from the manufacturer to a buyer, and its code passes once | passed |
| F7 | browser, on the running system | `frontend/e2e/consumer.spec.ts` | a pack of a recalled batch is refused, and its code is not used | passed |
| F8 | unit | `backend/tests/test_forest.py` | test_matches_scikit_learn | passed |
| F8 | part of the API with a database | `backend/tests/test_alerts.py` | test_each_rule_raises_one_alert | passed |
| F8 | part of the API with a database | `backend/tests/test_alerts.py` | test_above_the_limit_the_score_raises_an_alert | passed |
| F8 | part of the API with a database | `backend/tests/test_alerts.py` | test_a_pack_that_nothing_is_wrong_with_has_no_alert | passed |
| F8 | running system | `test/app.test.sh` | a second device and a missing sale raise alerts, and a reference leads to its check | passed |
| F8 | browser, on the running system | `frontend/e2e/alerts.spec.ts` | a second use of a code raises an alert, and a case settles it, with the mouse | passed |
| F8 | browser, on the running system | `frontend/e2e/alerts.spec.ts` | a buyer is told of the wrong codes of others, and not of an own mistake | **did not run** |
| F9 | API with a pretended ledger | `backend/tests/test_investigations.py` | test_a_case_is_opened_also_without_an_alert | passed |
| F9 | API with a pretended ledger | `backend/tests/test_investigations.py` | test_closing_settles_the_open_alerts_of_this_pack | passed |
| F9 | API with a pretended ledger | `backend/tests/test_investigations.py` | test_a_closed_case_stays_as_it_is | passed |
| F9 | API with a pretended ledger | `backend/tests/test_alerts_api.py` | test_only_the_regulator_gets_an_answer | passed |
| F9 | running system | `test/app.test.sh` | alerts, checks and cases are for the regulator only | passed |
| F9 | running system | `test/app.test.sh` | a case is closed once and settles the alerts, and a later use raises a new one | passed |
| F9 | browser, on the running system | `frontend/e2e/alerts.spec.ts` | a second use of a code raises an alert, and a case settles it, with the mouse | passed |
| F9 | browser, on the running system | `frontend/e2e/alerts.spec.ts` | a second use of a code raises an alert, and a case settles it, with the keyboard alone | passed |
| F10 | unit | `frontend/src/verify/offline/limited.test.ts` | nothing of a label with a wrong signature is told, also if its batch is recalled | passed |
| F10 | unit | `frontend/src/verify/offline/LimitedResult.test.tsx` | a label that got no answer is compared with the stored list, and the page says how little that is | passed |
| F10 | API with a pretended ledger | `backend/tests/test_offline_bundle.py` | test_it_lists_batches_with_an_approved_and_settled_recall_only | passed |
| F10 | running system | `test/app.test.sh` | the list for phones holds the label key of the manufacturer and the recalled batch, and no other batch of this run | passed |
| F10 | browser, on the running system | `frontend/e2e/consumer.spec.ts` | without a connection the page opens again, says that its check is limited, and asks for no code | passed |
| N1 | unit | `chaincode/test/medicine.test.ts` | a pharmacy cannot register a batch | passed |
| N1 | unit | `chaincode/test/shipment.test.ts` | only a manufacturer or distributor can ship | passed |
| N1 | unit | `chaincode/test/shipment.test.ts` | only the named receiver can accept | passed |
| N1 | unit | `chaincode/test/verification.test.ts` | a pharmacy cannot redeem | **did not run** |
| N1 | unit | `chaincode/test/verification.test.ts` | a distributor cannot record a sale | passed |
| N1 | unit | `chaincode/test/recall.test.ts` | only the regulator can decide a recall | passed |
| N1 | unit | `chaincode/test/organisation.test.ts` | only the regulator approves | passed |
| N1 | API with a pretended ledger | `backend/tests/test_batches.py` | test_distributors_and_pharmacies_use_no_batches | passed |
| N1 | API with a pretended ledger | `backend/tests/test_units.py` | test_only_a_manufacturer_registers_units | **did not run** |
| N1 | API with a pretended ledger | `backend/tests/test_shipments.py` | test_only_a_manufacturer_or_distributor_ships | passed |
| N1 | API with a pretended ledger | `backend/tests/test_shipments.py` | test_only_the_receiver_answers_and_only_the_sender_cancels | passed |
| N1 | API with a pretended ledger | `backend/tests/test_sales.py` | test_only_a_pharmacy_sells_and_lists_sales | passed |
| N1 | API with a pretended ledger | `backend/tests/test_recalls.py` | test_only_the_regulator_decides | passed |
| N1 | API with a pretended ledger | `backend/tests/test_organisations.py` | test_only_the_regulator_approves_or_suspends | passed |
| N1 | running system | `test/app.test.sh` | a pharmacy user registering a batch gets 403 | passed |
| N1 | running system | `e2e/test/network.test.ts` | a real distributor certificate cannot register a batch | passed |
| N2 | API with a pretended ledger | `backend/tests/test_units.py` | test_no_scratch_code_is_kept_or_logged | passed |
| N2 | API with a pretended ledger | `backend/tests/test_redeem.py` | test_the_code_and_the_device_secret_are_kept_nowhere | passed |
| N2 | Git history | `test/app.test.sh` | no commit holds a password of the database or a certificate authority, an enrolment secret, the pepper or a private key of this installation | **did not run** |
| N2 | running system | `test/app.test.sh` | the blocks of the ledger hold no password, enrolment secret, pepper or private key of the installation, no email address, and no scratch code, device or typed reason of this run | **did not run** |
| N2 | running system | `test/app.test.sh` | the database holds no scratch code, no device secret, no pepper, no password in plain text and no key | passed |
| N3 | unit | `chaincode/test/medicine.test.ts` | a manufacturer registers a batch and units | passed |
| N3 | API with a pretended ledger | `backend/tests/test_shipments.py` | test_a_committed_shipment_puts_its_units_in_transit | passed |
| N3 | API with a pretended ledger | `backend/tests/test_shipments.py` | test_rejected_and_cancelled_units_return_to_the_sender | passed |
| N3 | API with a pretended ledger | `backend/tests/test_recalls.py` | test_a_committed_request_is_open_and_the_ledger_got_the_reason_hash | passed |
| N3 | API with a pretended ledger | `backend/tests/test_redeem.py` | test_the_right_code_passes_once | passed |
| N3 | running system | `test/app.test.sh` | the blocks of the ledger hold no password, enrolment secret, pepper or private key of the installation, no email address, and no scratch code, device or typed reason of this run | **did not run** |
| N4 | unit | `ml/tests/test_simulate.py` | test_the_same_seed_gives_the_same_packs_and_another_seed_others | passed |
| N4 | unit | `ml/tests/test_train.py` | test_the_stored_model_is_what_training_gives_now | passed |
| N4 | unit | `ml/tests/test_evaluate.py` | test_tune_and_test_write_their_files_and_check_finds_them_equal | passed |
| N4 | unit | `ml/tests/test_evaluate.py` | test_a_file_says_what_it_is_and_what_it_was_made_with | passed |
| N4 | unit | `ml/tests/test_tables.py` | test_the_stored_tables_belong_to_the_stored_results | passed |
| N5 | unit | `backend/tests/test_measure.py` | test_a_time_runs_from_sending_to_the_whole_answer | passed |
| N5 | unit | `backend/tests/test_measure.py` | test_an_answer_that_is_not_complete_and_right_is_counted_and_is_no_time | passed |
| N5 | API with a pretended ledger | `backend/tests/test_measure.py` | test_a_short_run_does_exactly_what_it_said | passed |
| N5 | unit | `backend/tests/test_measure.py` | test_the_stored_tables_belong_to_the_stored_results | passed |
| N6 | browser, on the running system | `frontend/e2e/access.spec.ts` | the start of the check passes the same checks | passed |
| N6 | browser, with invented answers | `frontend/e2e/consumer.spec.ts` | every screen of the check passes axe and has no sideways scroll | passed |
| N6 | browser, on the running system | `frontend/e2e/consumer.spec.ts` | the scanner passes the same checks, and opens no address that it reads | passed |
| N6 | browser, on the running system | `frontend/e2e/consumer.spec.ts` | without a connection the page opens again, says that its check is limited, and asks for no code | passed |
| N6 | browser, on the running system | `frontend/e2e/consumer.spec.ts` | a pack goes from the manufacturer to a buyer, and its code passes once | passed |
| S1 | unit | `gateway/test/token.test.ts` | refuses another organisation's token | passed |
| S1 | running system | `test/app.test.sh` | a session token is refused; each gateway token works at its own gateway only | passed |
| S1 | running system | `test/app.test.sh` | the manufacturer's token gives WRONG_ORGANISATION at the regulator's gateway | passed |
| S2 | running system | `e2e/test/network.test.ts` | a real distributor certificate cannot register a batch | passed |
| S2 | running system | `e2e/test/network.test.ts` | a real pharmacy certificate cannot sell a pack it does not own | passed |
| S2 | running system | `e2e/test/network.test.ts` | only the sender can cancel a shipment, and the pack can then be shipped again | passed |
| S3 | API with a pretended ledger | `backend/tests/test_stock.py` | test_an_edit_in_postgresql_is_noticed | passed |
| S3 | API with a pretended ledger | `backend/tests/test_verify.py` | test_a_changed_record_does_not_match_and_is_not_shown | passed |
| S3 | running system | `test/app.test.sh` | an edit made directly in PostgreSQL gives recordMatches false (and was undone) | passed |
| S4 | unit | `chaincode/test/verification.test.ts` | a pharmacy sells once | passed |
| S4 | API with a pretended ledger | `backend/tests/test_sales.py` | test_a_second_sale_is_refused_by_the_contract_and_the_first_stays | passed |
| S4 | running system | `test/app.test.sh` | a second sale gives ALREADY_SOLD, and rejected packs are the manufacturer's again | passed |
| S4 | browser, on the running system | `frontend/e2e/path.spec.ts` | three packs are made, labelled, shipped twice, and one is sold, once | passed |
| S5 | API with a pretended ledger | `backend/tests/test_redeem.py` | test_two_devices_at_the_same_moment | passed |
| S5 | API with a pretended ledger | `backend/tests/test_redeem.py` | test_many_at_once_without_any_order | passed |
| S5 | running system | `e2e/test/network.test.ts` | ten simultaneous redemptions: exactly one commits | passed |
| S5 | running system | `test/app.test.sh` | two devices at the same moment make one use on the ledger, and only one passes | passed |
| S6 | unit | `chaincode/test/verification.test.ts` | the regulator redeems a sold pack once | passed |
| S6 | API with a pretended ledger | `backend/tests/test_redeem.py` | test_another_device_is_told_that_the_code_was_used | passed |
| S6 | running system | `test/app.test.sh` | through the web server, a scratch code passes once, and a second device is told that it was used | passed |
| S6 | browser, on the running system | `frontend/e2e/consumer.spec.ts` | a pack goes from the manufacturer to a buyer, and its code passes once | passed |
| S7 | API with a pretended ledger | `backend/tests/test_auth.py` | test_the_sixth_attempt_after_five_failures_gives_429 | passed |
| S7 | API with a pretended ledger | `backend/tests/test_redeem.py` | test_after_ten_wrong_codes_even_the_right_one_must_wait | passed |
| S7 | running system | `test/app.test.sh` | both servers stop some of 40 checks sent one after another, and one more while 20 are open, with 429, and let the staff work | **did not run** |
| S7 | web server alone | `test/app.test.sh` | in both servers, a caller who hangs up counts until the API is done | passed |
| S7 | running system | `test/app.test.sh` | X-Forwarded-For does not get around the limit on failed logins | passed |

## Not tested in this run

| What | Why |
| --- | --- |
| A real phone | none was at hand |
| Windows 11 with WSL2 | all tests ran on the computer named under “The run” |
| Another computer, or several computers with one organisation each | all four organisations share this one |
| Putting back a copy of the database | it would replace the data of the running system |
| A start from empty | it would delete the running system and its ledger |
| network/test/network.test.sh: stopped peers, and a restart of the network | it stops parts of the running network, so it is started by hand |
| An attack by somebody outside the project | all tests were written by the project itself |

## The run

|  |  |
| --- | --- |
| Date | 2026-12-30 20:25 UTC |
| Version of the project | commit 27e7f81560f9cc67057cbace8047e4f2ac8ec936 |
| Computer | Intel(R) Xeon(R) Processor @ 2.10GHz, 4 processors, 15.7 GiB, kernel 6.18.44-fc-v5796 |
| Docker | 29.10.1 |
| Hyperledger Fabric | 2.5.17 |
| PostgreSQL | 17.12 |
| Python | 3.12.16 (API), 3.12.3 (its tests) |
| Node.js | 22.24.0 |
| Playwright | 1.63.0 |
| Contract | not checked whether the running contract is that of this version |
| API | not compared with this version |
| Web server and gateways | not compared: whether they are those of this version is known only to whoever ran `bash app.sh up` before |
| Time | 14 minutes |

All tests of each suite, named above or not:

| Suite | Command | Passed | Failed | Skipped | Ended well | Seconds |
| --- | --- | --- | --- | --- | --- | --- |
| api | `bash app.sh test` | 1782 | 0 | 0 | yes | 370 |
| ml | `bash app.sh test-ml` | 490 | 0 | 0 | yes | 92 |
| gateway | `(cd gateway && npm test)` | 56 | 0 | 0 | yes | 16 |
| contract | `(cd chaincode && npm test)` | 114 | 0 | 0 | yes | 2 |
| pages | `(cd frontend && npm test)` | 824 | 0 | 0 | yes | 43 |
| network | `(cd e2e && npm test)` | 7 | 0 | 0 | yes | 78 |
| system | `bash test/app.test.sh` | 59 | 0 | 0 | yes | 257 |
| browser | `bash app.sh test-ui` | 21 | 0 | 0 | yes | 111 |

## Known vulnerabilities of the packages

Only what the public lists knew at that time, and only the packages that the finished programs need: not those for building and testing, and not the images of the containers. “None known” does not mean that there are none.

| Packages of | Tool | Date | Looked at | Vulnerabilities |
| --- | --- | --- | --- | --- |
| gateway | npm audit 10.9.9 | 2026-12-30 20:39 UTC | 105 | none known |
| frontend (pages) | npm audit 10.9.9 | 2026-12-30 20:39 UTC | 15 | none known |
| chaincode (contract) | npm audit 10.9.9 | 2026-12-30 20:39 UTC | 82 | none known |
| backend (API) | pip-audit 2.10.1 | 2026-12-30 20:39 UTC | 31 | none known |

## Containers and their open ports

All containers of the network and the application at the end of the run. A port at 127.0.0.1 is reached from this computer only. A port “inside only” is named by the image, and other containers on the same Docker network can reach it. A container can listen on more ports than its image names.

| Container | Runs | Open on this computer | Inside only |
| --- | --- | --- | --- |
| ca.distributor.medishield.example | yes | 127.0.0.1:9054 to 9054/tcp | 7054/tcp |
| ca.manufacturer.medishield.example | yes | 127.0.0.1:8054 to 8054/tcp | 7054/tcp |
| ca.orderer.medishield.example | yes | 127.0.0.1:11054 to 11054/tcp | 7054/tcp |
| ca.pharmacy.medishield.example | yes | 127.0.0.1:10054 to 10054/tcp | 7054/tcp |
| ca.regulator.medishield.example | yes | 127.0.0.1:7054 to 7054/tcp | - |
| distributor-medishield | yes | none | - |
| manufacturer-medishield | yes | none | - |
| medishield-app-api-1 | yes | 127.0.0.1:8000 to 8000/tcp | - |
| medishield-app-db-1 | yes | none | 5432/tcp |
| medishield-app-db-test-1 | yes | 127.0.0.1:5433 to 5432/tcp | - |
| medishield-app-gateway-distributor-1 | yes | none | - |
| medishield-app-gateway-manufacturer-1 | yes | none | - |
| medishield-app-gateway-pharmacy-1 | yes | none | - |
| medishield-app-gateway-regulator-1 | yes | none | - |
| medishield-app-web-1 | yes | 127.0.0.1:5173 to 8443/tcp | 80/tcp |
| orderer.medishield.example | yes | 127.0.0.1:7050 to 7050/tcp, 127.0.0.1:7053 to 7053/tcp | - |
| peer0.distributor.medishield.example | yes | 127.0.0.1:9051 to 9051/tcp | 7051/tcp |
| peer0.manufacturer.medishield.example | yes | 127.0.0.1:8051 to 8051/tcp | 7051/tcp |
| peer0.pharmacy.medishield.example | yes | 127.0.0.1:10051 to 10051/tcp | 7051/tcp |
| peer0.regulator.medishield.example | yes | 127.0.0.1:7051 to 7051/tcp | - |
| pharmacy-medishield | yes | none | - |
| regulator-medishield | yes | none | - |

## What the run left behind

More rows in the database, and more blocks on the ledger, at the end than at the beginning. The blocks can never be removed. The packs of the suite “network” are on the ledger only, so no row counts them.

|  | Added |
| --- | --- |
| medicines | 13 |
| medicine_batches | 16 |
| unit_groups | 16 |
| medicine_units | 32 |
| scratch_verifiers | 32 |
| shipments | 26 |
| shipment_items | 48 |
| sales | 12 |
| redemptions | 9 |
| scan_records | 61 |
| blockchain_transactions | 130 |
| audit_logs | 179 |
| suspicious_activities | 21 |
| users | 4 |
| investigations | 14 |
| alerts that no case has settled | 0 |
| blocks on the ledger | 96 |
