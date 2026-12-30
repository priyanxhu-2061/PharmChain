# MediShield

A university project that traces medicine packs on Hyperledger Fabric.
Design: `docs/superpowers/specs/2026-12-23-medishield-design.md`.

| | |
|---|---|
| **Implemented** | The Fabric network and contract (Phase 2). Four gateways, the HTTP API with login and users, PostgreSQL, organisation approval and suspension, medicines and batches (Phase 3). The services that follow a pack (Phase 4a): units with signed labels and scratch codes, shipments that are accepted, rejected or cancelled, sales, recalls, stock, and the ledger history of a unit. The web application (Phase 4b): pages for the four organisations, printable label sheets, and browser tests. The buyer's check (Phase 5): a page without sign-in that scans a label, takes its scratch code once and shows a result, also for phones on the same network, and a limited check without a connection. Clone detection (Phase 6): seven rules and an anomaly score judge each pack after every check, the regulator examines the alerts and closes cases, and a buyer can be told of unusual activity. The evaluation (Phase 7): how many copied packs each part of the detection finds **in a simulation**, how fast the system answers on one computer, and which test covers which requirement. |
| **Built, not tested** | The buyer's check on a real phone and with a printed label. "Test with a real phone" below is the open test of Phase 5. |
| **Not known** | How well the detection works with real buyers, medicines and copies. It was measured on simulated packs only, whose behaviour the project invented. See "What the evaluation shows". |
| **Open decision** | In the simulation the anomaly score made the result worse. What to do with it, and with the values of the rules, is for the project owner to decide ([`results/decision.md`](results/decision.md)). The application is unchanged. |
| **Future** | Outside the current plan, for example one API and database for each organisation, TLS between all services and more than one orderer. |

What the ledger can show is whether a record still matches what was written,
and which organisation wrote it. It cannot show that a physical medicine
is genuine or safe.

**Not yet run on Windows or WSL2.** Everything below was run on Linux only, and the
pages in Chromium only. No label was printed on a real printer or read with a phone. Steps for
Windows, Android and iPhone are written from documentation or from memory, and are marked.

## The network

| Organisation | MSP ID | Peer port | CA port |
|---|---|---|---|
| Regulator | `RegulatorMSP` | 7051 | 7054 |
| Manufacturer | `ManufacturerMSP` | 8051 | 8054 |
| Distributor | `DistributorMSP` | 9051 | 9054 |
| Pharmacy | `PharmacyMSP` | 10051 | 10054 |
| Ordering | `OrdererMSP` | 7050 (admin 7053) | 11054 |

All peers join the channel `medichannel`. All ports listen on `127.0.0.1` only.
There is one orderer, so the network has no fault tolerance for ordering.

## Set up on Windows (once)

1. In PowerShell: `wsl --install -d Ubuntu-22.04`, restart if asked, and create
   your Linux user.
2. Install [Docker Desktop](https://www.docker.com/products/docker-desktop/),
   with Docker Engine 25 or later (`docker version` shows it under "Server").
   In Settings > Resources > WSL integration, switch on **Ubuntu-22.04**.
3. Open Ubuntu and clone the project inside your Linux home folder (`~`), not
   under `/mnt/c`:

   ```bash
   cd ~
   git clone <repository-url> medishield
   cd medishield
   ```

4. Install Node.js 22 (22.22 or newer) inside Ubuntu, for example with
   [nvm](https://github.com/nvm-sh/nvm): follow its install instructions, open a
   new window, then run `nvm install 22`. `deploy` and the tests need it.
5. Inside Ubuntu, install the other tools and
   [uv](https://docs.astral.sh/uv/getting-started/installation/), which runs the
   backend tests and fetches Python 3.12 by itself:

   ```bash
   sudo apt update && sudo apt install -y curl openssl python3
   ```

## Daily commands

Run these in Ubuntu, from the project folder, without `sudo`.

```bash
bash network/install.sh             # once: downloads Fabric tools (checked by SHA-256) and images
bash network/network.sh up          # create what is missing and start
bash network/network.sh deploy      # put the contract on the network
bash network/network.sh status      # containers and ledger heights
(cd chaincode && npm ci && npm test)  # contract unit tests, no network needed
(cd gateway && npm ci && npm test)    # gateway tests, no network needed
(cd frontend && npm ci && npm run check && npm test)  # the pages: types, build and tests, no network needed
(cd e2e && npm test)                # contract tests on the running network
bash network/test/network.test.sh   # checks the network (stops and restarts parts of it)
bash network/network.sh down        # stop; all data is kept
bash network/network.sh clean       # delete ledgers, keys and passwords
```

After restarting the computer, start Docker Desktop and run `network.sh up` again.
It also starts the deployed contract. For the application, run `app.sh up` again
too (see below): its containers do not start by themselves. `network.sh up` waits until the orderer has elected its leader
and the peers have found each other, which took up to about half a minute here,
and until the deployed contract accepts connections.

`up` creates `network/organizations/` (keys and certificates) and `network/.env`
(random CA passwords and enrolment secrets). Both are ignored by Git; never commit or
share them.

To run `peer` commands by hand as one organisation's admin:

```bash
source network/orgs.sh
use_org regulator
peer channel getinfo -c medichannel
```

## The application

The web server, the API, its database and the four gateways run on top of the
network, in their own Compose file, `compose.yaml`. Use `app.sh`, not `docker compose`, and no
`sudo`.

```bash
bash network/network.sh up && bash network/network.sh deploy   # first
bash app.sh up          # build, create keys and passwords, update the database, start
bash app.sh up --no-build  # the same with the images already built, without building
bash app.sh up --phone 192.168.1.20  # also lets phones check packs; with your own address
bash app.sh seed        # once: the four organisations and their admins
bash app.sh reconcile   # settle writes whose outcome nobody learned
bash app.sh test        # backend tests, on a throwaway database
bash app.sh test-ml     # tests of the simulator and the training; needs no Docker
bash app.sh train       # trains the anomaly score again; see "The anomaly score" first
bash app.sh evaluate tables --check  # do the tables of the detection belong to its results? see "The evaluation"
bash app.sh measure --short  # measures times; ADDS PACKS FOR EVER, see "Times of the running system"
bash test/app.test.sh   # checks the running system; needs up and seed
bash app.sh test-ui     # browser tests on the running system; needs up and seed
bash app.sh evidence    # all tests, linked to the requirements; ADDS DATA FOR EVER, asks first
bash app.sh down        # stop and remove the containers; the database is kept
bash app.sh clean       # delete the containers and the database; asks first
```

`up` ends with the address of the web application, `https://localhost:5173` (see
"Open the application").

`up` returns when every container is healthy and the ledger has the public key that
labels are checked with. It creates what is missing in `secrets/` (mode 600, ignored
by Git) and never replaces what is there, apart from the certificates of the two web
servers and their keys. **Keep a copy of this folder in a safe
place, together with the database:** these files are in no other place, and whoever
has them can act as the system.

| File in `secrets/` | Keep a copy | What is lost with it |
|---|---|---|
| `pepper` | **yes** | No scratch code already printed can be checked. `up` stops and asks for the file |
| `label-private.pem` | **yes** | No more labels: the ledger takes one label key and never another. Labels already printed stay valid. `up` stops and asks for the file |
| `db-password` | **yes** | The existing database cannot be updated. `up` stops and asks for the file |
| `label-public.pem` | no | Nothing: `up` derives it from the private key again |
| `db-app-password` | no | Nothing: `up` makes a new one and gives it to the database |
| `token-private.pem`, `token-public.pem` | no | Everyone must log in again. If only the private one is lost, delete the public one too |
| `web-private.pem`, `web-cert.pem` | no | Nothing: `up` makes a new pair, also when under 30 days remain or the two do not match. The browser warns again |
| `phone-private.pem`, `phone-cert.pem`, `phone-ca.pem` | no | Nothing: `up --phone` makes new ones, also for another address or when under 30 days remain. Phones then need the new authority (see "Check a pack with a phone") |

`up` builds the images first, and a build may need the internet. Where there is
none, for example at a demonstration venue, run a normal `bash app.sh up` with
internet beforehand, then start with `bash app.sh up --no-build`. For phones add
`--phone <address>` there too: without it, port 5174 is closed. `--no-build` builds and
downloads nothing, and fails with the name of any image that is missing. It starts
the images as they are, so later changes to the code are not in them. It has not
been tried on a computer that was disconnected.

**Before an update of a system whose data matter**, keep a copy of the database. `up` changes its
tables where a new version needs it, and nothing makes a copy by itself. Run this in Ubuntu while the
application is running. It writes a file with the date and time in its name into your home folder,
which only you can read, and checks that PostgreSQL can list what is in it:

```bash
(
  umask 077
  file=~/medishield-$(date +%Y%m%d-%H%M%S).dump
  if docker exec medishield-app-db-1 pg_dump -U medishield -Fc medishield > "$file.part" &&
    [ -s "$file.part" ] &&
    docker exec -i medishield-app-db-1 pg_restore --list < "$file.part" > /dev/null &&
    mv "$file.part" "$file"
  then
    echo "Backup: $file"
  else
    rm -f "$file.part"
    echo "NO BACKUP WAS MADE"
    exit 1
  fi
)
```

Go on only if the last line begins with `Backup:`. **Keep a copy of the folder `secrets/` with it.** The
pepper is there, and without it no scratch code can be checked. Both are secret: the file holds every
user and check. Putting such a copy back was not tried in this project.

**Going back to an older version.** It cannot start with the newer database, so the newer tables must
go first, while the project folder still has this version. Make a backup as above. Then run this in
Ubuntu, in the project folder. It deletes nothing, and closes port 5174, which versions before Phase 5
do not know:

```bash
bash app.sh up
```

Then run **one** of the next two commands, not both.

To Phase 5, run only this. **It deletes for good all alerts, and all cases with their decisions.** The
checks and the used codes stay:

```bash
APP_UID=$(id -u) APP_GID=$(id -g) docker compose run --rm migrate alembic downgrade 0007
```

To the end of Phase 4, run only this instead (versions before that were not looked at). **It deletes for good all alerts and cases, the
records of all checks, and who used which code:**

```bash
APP_UID=$(id -u) APP_GID=$(id -g) docker compose run --rm migrate alembic downgrade 0006
```

The ledger still knows the used packs then. So after a later update their buyers read "Code already
used", also on the device that used the code.

After the one command, check out the older version and run `bash app.sh up`. The way back from Phase 6
was run only on the test database (`backend/tests/test_schema.py`), not on a running system.

`test/app.test.sh` stops the manufacturer's gateway for a short time, and suspends the distributor
and approves it again. It opens port 5174 to the network for about half a minute, with a
certificate of its own, and then puts your `phone-*` files back. It leaves behind four deactivated
users and one medicine in the database, and in the database and on the ledger four batches with ten
units, their shipments, sales and checks, one rejected recall and one approved one. In the database
alone it leaves four closed cases, which settle the alerts of its packs. If it stops with FAIL, some
packs can stay in the regulator's list. So can a pack whose anomaly score alone was above the limit. It approves a recall of its own batch only. Run nothing else
beside it, and do not run it while phones are using port 5174.

It searches all commits for the secrets of this installation, so it needs a copy of the project made with
`git clone`. In a ZIP download, which has no commits, it stops there with "could not read the commits".

On a network that inspects HTTPS, the image build cannot verify the download
servers. Give it that network's certificate file, without turning verification
off:

```bash
BUILD_CA_CERT=/path/to/certificate.crt bash app.sh up
```

### First login

`seed` creates `admin@<organisation>.medishield.example` for `regulator`,
`manufacturer`, `distributor` and `pharmacy`, and prints their passwords **once**.
Write them down, and pass them on yourself. There is no command that shows or resets one, and a second `seed`
changes nothing. Only `clean` starts again. It deletes the database (every user,
medicine, batch and audit entry) and keeps the ledger and `secrets/`, so batches
registered before then stay on the ledger without a database record.

### Open the application

1. In Ubuntu, run `bash app.sh up`, and once `bash app.sh seed`.
2. In a browser on the same computer, in Windows for example Edge or Chrome, open
   `https://localhost:5173`.
3. The browser warns, because the certificate is self-signed: `app.sh` made it, and no
   authority knows it. For a demonstration you can accept the warning (in Edge and
   Chrome: Advanced, then Continue or Proceed to localhost). Do this only for this
   address on your own computer.
4. Sign in, for example as `admin@manufacturer.medishield.example`, with the password
   that `seed` printed.

A session lasts 15 minutes. After that a window asks you to sign in again. The page
behind it stays, with what was typed and with labels that are not yet printed. If another
person signs in there, the page is closed.

To see two organisations side by side, use two browser profiles, or a normal and a
private window. All tabs of one window share one sign-in: if you sign in as another user in a
second tab, the page in the first is closed as soon as you return to it. What was typed there
and labels that are not yet printed are then lost.

**To avoid the warning on Windows** you can trust the certificate for your own Windows
user. These steps were **not tested on Windows**.

1. In Ubuntu, in the project folder, print the certificate's thumbprint and keep it:

   ```bash
   openssl x509 -in secrets/web-cert.pem -noout -fingerprint -sha1 | cut -d= -f2 | tr -d :
   ```

2. In PowerShell, without administrator rights, put your Linux user name in place of
   `<user>`. Windows asks whether to install the certificate. Its thumbprint must be the
   one from step 1.

   ```powershell
   certutil -user -addstore Root "\\wsl.localhost\Ubuntu-22.04\home\<user>\medishield\secrets\web-cert.pem"
   ```

   Older versions of Windows use `\\wsl$` in place of `\\wsl.localhost`.
3. Close all windows of the browser and open it again. Edge and Chrome use the
   certificates of Windows; other browsers may not.

To take it back, in PowerShell, with the thumbprint from step 1:

```powershell
certutil -user -delstore Root <thumbprint>
```

Add only `web-cert.pem`, and never copy a file with `private` in its name out of
`secrets/`. The certificate is valid for `localhost` and `127.0.0.1` for 397 days. When
`up` makes a new one, the warning comes back: remove the old one and add the new one.

### The pages

| Page | Manufacturer | Distributor | Pharmacy | Regulator |
|---|---|---|---|---|
| Medicines | sees all, adds its own | - | - | - |
| Batches | its own: registers, makes packs and labels | - | - | reads all |
| Stock | its own: ships packs | its own: ships packs | its own: sells packs | reads all |
| Shipments | its own: cancels | its own: accepts, rejects, cancels | its own: accepts, rejects | reads all |
| Sales | - | - | sells a pack, sees its sales | - |
| Recalls | those of its batches: asks for one | approved ones | approved ones | all: asks, approves, rejects |
| Alerts | - | - | - | packs whose checks gave a reason to look; one pack with its checks; opens and closes a case |
| Cases | - | - | - | all, open and closed |
| Pack history | packs it holds | packs it holds | packs it holds | every pack |
| Organisations | names and status | names and status | names and status | also approves and suspends |
| Users (admins only) | its own | its own | its own | its own |

Everyone, without signing in: `/verify`, the check of a pack.

The pages only hide what a role may not do. The API and the contract refuse it.

**"Waiting for ledger"** means that the outcome of a change is not known yet. It is neither
done nor failed. After five minutes, `bash app.sh reconcile` settles it if the ledger can
show what happened. No page does this. **"Outcome not known"** means that no usable answer
came. Its button sends the same request again, and the server does not do it twice.

### One pack on screen

This follows three packs from the manufacturer to a sale. Sign in as the admin of the
organisation that each step names, for example each in its own browser profile.

1. **Manufacturer.** Medicines > "Add medicine". A code such as `WALK-1` can be used only
   once.
2. Batches > "Register batch". Choose the medicine, and give a batch number and the two
   dates. The list is in the order of the batch numbers: search for yours and open it.
3. "Make packs", number of packs 3. The label sheet opens. Its scratch codes are **shown
   once**. Press "Print sheet" (see "Print labels"), then "I have printed them" and "Yes,
   all are printed".
4. On the batch, "Show the packs of this batch in the stock". Tick "Select all on this
   page", "Ship selected", receiver `distributor`, "Ship".
5. **Distributor.** Shipments > Incoming, open the shipment, "Accept", and accept the packs
   in the window. Stock, choose the batch number in the list (press "Next" until it
   appears), tick the packs and ship them to `pharmacy`.
6. **Pharmacy.** Accept the shipment. Sales: type the 26 characters beside the QR code of a
   label, or read the QR code with a hand scanner that types like a keyboard, then "Show
   pack" and "Sell this pack". "Sell" beside a pack in the stock leads to the same place.
7. Pack history: the same code. It shows six steps, from Registered to Sold, and "Our
   record of this pack matches the ledger". If you show the sold pack again on the Sales
   page, there is no button to sell it.
8. **Buyer.** Check the sold pack with its scratch code (see "Check a pack"). Its history then
   has a seventh step, Redeemed.
9. **Regulator.** Recalls > "Ask for a recall". Search for the batch number, choose the
   batch and give a reason. Open the recall, "Approve recall", and type the batch number to
   confirm. **An approved recall cannot be taken back**, so do this only with a batch made
   for it.
10. **Pharmacy.** The packs that are left say "Recalled" in the stock and have no "Sell"
    any more. The ledger refuses to sell them.

The same path with `curl` is at the end of this file. To follow an alert, see "Examine an alert".

### Print labels

- The sheet is made for A4, with ten labels of 95 by 55 mm on a page. In the print window
  choose A4, "Actual size" or 100 %, and no headers and footers.
- The labels are for plain paper, and the scratch code on them can be read by anyone.
  Covering it is a step by hand, or needs special label paper.
- Check that every label is on paper and can be read before you press "Yes, all are
  printed". The codes are stored nowhere. If the page is closed first, the packs stay
  registered without labels, and you must make new ones.
- **A PDF of the sheet holds the scratch codes in plain text.** Do not save one, or delete
  it once it is printed.
- If the ledger has not confirmed the packs, every label says "NOT CONFIRMED, DO NOT USE".
  Keep the page open. After five minutes run `bash app.sh reconcile` in Ubuntu, then press
  "Ask again" on the page. If the ledger has the packs, the marks go: print the sheet then,
  and destroy any sheet with the mark. If it does not, the page says that the labels must
  not be used.

What was measured, in a PDF made by Chromium and turned into pictures: the QR code is 34 mm
wide with its white border, 100 labels fill 10 pages, and every code could be read back at
300 dpi. The page of the check read a picture of 200 dpi through a simulated camera. Paper from a
real printer and the camera of a phone were not tested.

### Check a pack

The buyer's check needs no account. Try it on this computer with a pack that the pharmacy has
sold:

1. Open `https://localhost:5173/verify` and press "Scan QR code". Allow the camera, and hold the
   printed label in front of it. Without a camera, open the pack's `qrText` as an address (see
   "The API with curl"); the pages show it only as a picture.
2. Compare the medicine, batch and expiry date with the pack, and type the scratch code. Capitals
   and the hyphen do not matter.
3. Read the result.

| Result | Meaning | What to do |
|---|---|---|
| Registered pack: checks passed | The label and our record agree with the ledger, the sale is recorded, and the code was not used before. It is used now | - |
| You already checked this pack | The same browser used the code before | - |
| Code already used: possible copy | The code was used on another device or in another browser. **This is not proof of a copy** | Do not use it until the pharmacy has checked |
| No sale recorded | The code is right, but the pharmacy has not recorded the sale. The code is not used up | Ask the pharmacy to record it, then "Check again" |
| Scratch code does not match | A slip, or the code of another pack | Compare each letter |
| Too many wrong codes | Ten wrong codes for this pack within an hour, from anyone | Wait one hour |
| Recalled: do not use | The regulator has approved a recall of the batch | Return it to the pharmacy |
| Record does not match | Our record and the ledger, or the label, disagree | Do not use it until it has been checked |
| Not registered | No manufacturer known here signed this label, or the pack is unknown | Do not use it. Ask the pharmacy |
| Not confirmed yet | The outcome is not known: neither a pass nor a failure | Keep the page open and press "Ask again" after a few minutes |

"Expired", or "A recall of this batch is being examined", stands beside any of these, and above a
result that is otherwise good.

**"Unusual activity was seen for this pack"** can stand above "checks passed", and above no other
result. It appears if, before this use of the code and since the pack's last closed case,

- others entered three wrong codes in the last 24 hours, or the right code while no sale was
  recorded, or
- the pack was checked from four or more devices;

or if the last closed case of the pack ended with "Suspected copy". The buyer's own mistakes, on the
same device, do not count for the first point. It is a remark and no refusal. It is shown once: who
checks the pack again reads "You already checked this pack", without it.

Each result has a reference such as `K7QM-2XPA`. The regulator can find the check by it. **Every
result is about the label. None can show what is inside the pack.**

The browser keeps one random secret, by which the server knows this device again; the server
stores only its hash. The scratch code is stored nowhere. The same person counts as a new device,
and reads "Code already used" for a pack that they have checked before:

- in another browser, or after the browser's data were deleted;
- in a private window, whose secret goes when the window is closed;
- when the address of the page is another one: the computer's address has changed, or the pack was
  checked at `localhost` and now at port 5174.

**Without a connection** the page still opens after one earlier visit, and says "Limited check, not
current". It compares the manufacturer's signature, the expiry date and a list of recalled
batches from the last visit. It does not ask for the scratch code, and it cannot notice a copy or
say whether a pack was sold or used. This works only where the browser **trusts** the certificate:
with an accepted warning Chromium does not store the page.

### Examine an alert

After each check the API judges the pack by all its checks, or by those since its last closed case. If
a rule applies, the regulator finds the pack under "Alerts":

| Rule | It is raised when | Severity |
|---|---|---|
| R1 | the right code is used again, by a device that did not use it first | High |
| R2 | the right code is entered while no sale is recorded | High |
| R3 | 3 or more wrong codes were entered in 24 hours | Medium |
| R4 | 4 or more devices checked the pack | Medium |
| R5 | the label was scanned 6 or more times in 10 minutes | Low |
| R6 | another device scans the label after the code was used | Low |
| R7 | our record of the pack differs from the ledger or the label | High |
| SCORE | the anomaly score was above its limit (see "The anomaly score") | Low |

**An alert is a reason to look, and no proof of a copy.** A "device" is one browser at one address, so
one person can be several devices, and two people with one phone are one.

To try it, take a pack that the pharmacy has sold:

1. **Buyer.** Check the pack with its scratch code (see "Check a pack"): "checks passed".
2. Open `https://localhost:5173/verify` in a private window and check the same pack again: "Code
   already used: possible copy". Note the reference.
3. **Regulator.** Alerts. Type the reference, in capitals or not, and press "Find the check"; or
   choose the pack in the list. The most severe packs come first. The page says why the pack is
   listed and shows its newest 100 checks: when, by "Device A" or "Device B", what was done and what
   the buyer was told. The letters hold for this pack only.
4. "Open a case". It shows the other users of the regulator that somebody examines the pack. For the
   pack and its buyers nothing changes. A pack without alerts can have a case too, for example after
   a telephone call.
5. "Close the case". Choose "No copy found", "Suspected copy" or "Inconclusive", and give a reason
   of 1 to 2,000 characters. **A closed case cannot be changed.** All open alerts of the pack are
   settled with it, and the pack leaves the list. The counts start again: a later check is judged
   without the earlier ones. If the pack is listed again, the page says "Counted since the last case
   was closed", while the table of checks still shows the older ones too.
6. After "Suspected copy" the page has a link to ask for a recall of the batch. Nothing is asked for
   by itself, and no case stops a sale.

If two people close a case, the first decision counts, and the other is shown it. If the answer to a
closing is lost, the page reads the pack again and says whether the case is closed.

### The anomaly score

The score is a number from 0 to 1. It says how much the checks of a pack differ from those of
**simulated** packs, by eight numbers such as the count of scans, wrong codes and devices, the time
between checks and the hours since the sale. A higher score is more unusual. It orders packs of
equal severity in the list, and above a limit it raises the alert `SCORE`. It never changes what a
buyer reads, never gives a severity above Low and never decides a case.

**The simulated behaviour is invented.** The project chose every number of it itself, and they are
in `ml/assumptions.toml`: no measured data on buyers were used. **In the simulation the score made the
result worse** (see "What the evaluation shows"): it found few more copies and gave many more false alarms.

What the stored model is, as `backend/app/detection/model.json` says: 3,510 simulated packs from the
seeds 1000 to 1004, scikit-learn 1.10.0, limit 0.609. The limit is the 99th percentile of the scores
of the honest packs among them, **each at its last check**. The API gives a score at every check,
also at the first, so this does not mean that 1 % of the checks of honest buyers are above it.

```bash
bash app.sh test-ml   # the first time, uv downloads the packages: about 350 MB on disk
bash app.sh train     # writes both models again and prints their versions and the number of rows
```

Both run in Ubuntu without Docker and need `uv` (step 5 of the setup). `train` replaces two files that
belong together, `backend/app/detection/model.json` and `docs/score-vectors.json`, and a second model,
`ml/scan-only-model.json`, which is for the evaluation only: the API never reads it. With
unchanged code and assumptions it wrote equal files again; this was tried on one computer only.

**Train again after a change** in `ml/assumptions.toml`, `ml/simulate.py`, `ml/train.py`,
`backend/app/detection/features.py`, or a count in `rules.py` that the features use. `test-ml` fails
until then. After it:

1. Write `docs/replay-vectors.json` again, which holds expected scores:
   `(cd ml && PYTHONPATH=../backend uv run --locked python vectors.py)`.
2. Run `bash app.sh test` and `bash app.sh test-ml`, and commit all four files together. `git checkout`
   of the four brings the earlier models back.
3. Run `bash app.sh up`. The model is part of the API's image, so `up --no-build` keeps the old one.
4. The version changes with the trees. Each alert has the version of its score. **Open alerts keep
   the old score until their pack is checked again**, so for some time the list compares scores of
   two models. An alert `SCORE` that the old model raised stays until its case is closed. Settled
   alerts are never changed.

Do not train because of a result on the seeds 2000 to 2099 or 3000 to 3099: these are kept for tuning
and for the test, and `train.py` refuses them. The stored results belong to the stored model and rules: after a new
training, or a change in `backend/app/detection/` such as another limit of a rule, `evaluate test` refuses the
stored choice.
The test seeds 3000 to 3029 were used on 30 December 2026. **A change that is made because of their results
cannot be proved with them**: it needs a new plan and seeds that nobody has looked at.

### The evaluation

It compares five systems, from a serial lookup to the application as it is, on
simulated packs only (`ml/evaluation.toml`). It needs no Docker and changes nothing in the application.
[`results/README.md`](results/README.md) explains the method, the results and their limits:

```bash
bash app.sh evaluate tune     # chooses values on the seeds 2000 to 2029: results/detection/tuning.json
bash app.sh evaluate test     # the results on the seeds 3000 to 3029: results/detection/test.json
bash app.sh evaluate tables   # tables and charts from these two files
```

The results are stored already, so use `--check`, for example `bash app.sh evaluate test --check`. Without it,
`tune` and `test` write their file again.

`test` refuses to run while anything is not committed, and if the choice was made with other code,
settings or versions. It works the choice out again on the tuning seeds before it uses its own, and
stops if the committed file is another. Python must be exactly 3.12.3 too, which uv takes from `ml/.python-version`: do not
run `tune` again because another version was refused. With `--check`, each command works its files out again,
compares every byte and changes nothing.

`tables` simulates nothing. It writes `results/detection/tables.md`, which explains itself,
`details.md` beside it with the smallest and the largest run of every figure, and four charts, each
as SVG and as PNG for a page in A4. Run it again after either of the two files has
changed; `--check` finds tables or charts that do not belong to them. The bytes were compared on one
computer only. On another one, both texts should be the same, but the bytes of a chart can differ
although it looks the same.

The figures in the texts, in `results/README.md`, `results/decision.md`, here and in the design, are compared
with the stored results by `ml/tests/test_documents.py`, a part of `test-ml`. **After changing a text with a figure, run
`bash app.sh test-ml`.** Other words around a figure are fine. A new figure, a new heading of a part that is compared, or
another wording of the few sentences in `VERDICTS` must be changed in that file too; the message says which.

### Check a pack with a phone

`up --phone` starts a second web server on port 5174. It has the check and nothing else; the staff
pages stay on this computer. Computer and phone must be in the same network, and anyone else in it
can open the check too.

```bash
bash app.sh up --phone 192.168.1.20   # the address of this computer in that network
```

It ends with the address for the phone, `https://<address>:5174/verify`, and a fingerprint.
**Labels made from now on open that address. Labels made earlier name another one**, such as
`localhost`, which a phone's camera app cannot open: read those with "Scan QR code" on the page.
A plain `bash app.sh up` closes the port, and new labels name `localhost` again; so does
`up --no-build` without `--phone`. If the computer gets another address, run `up --phone` with the
new one. Every phone is then a new device (see "Check a pack").

The phone's browser warns, because nobody knows the certificate. There are two ways on:

- **Accept the warning.** Enough for the full check. Do this only for this address and in a
  network that you trust.
- **Install the authority** that signed the certificate, `phone-ca.pem`. Only then is there no
  warning, and only then can the check without a connection work. Its key was never in a file and
  is gone, so nobody can make another certificate with it. Still, **remove it after the
  demonstration**.

To install it, open `https://<address>:5174/medishield-ca.crt` on the phone. The warning comes
once more, so somebody in between could have changed the file: **compare the SHA-256 fingerprint**
on the phone, all of it, with the one from Ubuntu. If they differ, or the phone does not show one,
remove it. Android may ask you to set a screen lock first*.

```bash
openssl x509 -in secrets/phone-ca.pem -noout -subject -enddate -fingerprint -sha256
```

These steps were **not tried on a phone**. Names differ between versions and makers. The main
paths follow the help pages of [Google](https://support.google.com/pixelphone/answer/2844832) and
Apple ([profiles](https://support.apple.com/102400), [trust](https://support.apple.com/102390)), as
a web search quoted them on 27 December 2026; what is marked * is from memory.

| | Android (Pixel) | iPhone |
|---|---|---|
| Install | Settings > Security & privacy > More security settings > Encryption & credentials > Install a certificate > CA certificate*, and choose the downloaded file* | Open the address in Safari* and allow the download*. Within 8 minutes: Settings > the entry for the profile > Install |
| Compare | Encryption & credentials > Trusted credentials > User* > MediShield* | While installing: More Details* > the certificate*, **before** the next step |
| Trust | nothing more | Settings > General > About > Certificate Trust Settings: switch it on |
| Remove | Encryption & credentials > User credentials, or Trusted credentials > User > the certificate > Remove | Settings > General > VPN & Device Management* > the profile > Remove Profile* |

Chrome on Android uses such a certificate*. Firefox has its own list and may go on warning*.

### Test with a real phone

Phase 5 is complete only after this test. Tick each line, and write down what was different.
Do it at home or in another network that you trust, and finish it on one address: after a change of
address every phone is a new device. You need a printer and one phone, better two.

Prepare:

- [ ] In **Ubuntu**: `bash network/network.sh up`, then `bash app.sh up`. Sign in on this computer.
- [ ] In **PowerShell**: `ipconfig`. Under the Wi-Fi adapter, note the "IPv4 Address", such as
  `192.168.1.20`. Not the one under "vEthernet (WSL)".
- [ ] In **Ubuntu**, with your address: `bash app.sh up --phone 192.168.1.20`. Keep the
  fingerprint that it prints.
- [ ] On **this computer**, open `https://192.168.1.20:5174/verify` and accept the warning. "Check a
  medicine pack" appears. If not, the firewall is not the cause: check the address, and what `up`
  printed.
- [ ] Phone in the same Wi-Fi, mobile data off. Use the browser that the phone's camera app opens. Open
  the same address and accept the warning. The same page appears. If only the phone fails, see "The
  phone does not reach the page" under "Likely errors".
- [ ] Make a **new** batch with two packs (see "One pack on screen"). Labels made before name
  `localhost`.
- [ ] Print the sheet at 100 %. The QR code is 34 mm wide on paper. Write 1 and 2 on the two labels.
- [ ] Ship both packs to the pharmacy. Sell pack 1, not pack 2.

Check:

- [ ] First phone, pack 1: scan it with "Scan QR code". The medicine and batch are right.
- [ ] Type the right code with its last character changed to another letter from A to H: "Scratch code
  does not match". Do not use 0, 1, I or O. No code has them, so the page does not send such a code.
- [ ] Type the right code: "Registered pack: checks passed".
- [ ] Reload and check the pack again: "You already checked this pack".
- [ ] Pack 1 again, as a second device. The right code gives "Code already used: possible copy", with
  the time of the first use. Do **one** of these:
  - **With a second phone:** same Wi-Fi, mobile data off. Scan the label with its **camera app**,
    which opens the page. Accept the warning.
  - **With only one phone:** open a private window by hand, type the address of the page and accept the
    warning if it comes. Use "Scan QR code" there, **not** the camera app: that opens the normal
    window, which is the first device. Then close the private window and test the camera app on its
    own: scan pack 1 with it. The page opens, and the right code gives "You already checked this pack".
- [ ] Pack 2, right code: "No sale recorded". Sell it on the computer, press "Check again":
  "checks passed".
- [ ] On the computer, the pack history of pack 1 ends with one step "Redeemed".

Without a connection, if you want to test it:

- [ ] Install the authority, compare the fingerprint, and open the page without a warning. Wait a
  few seconds, then close it.
- [ ] Switch on flight mode and open the page again. Scan a label: "Limited check, not current",
  and no field for a code.

Clean up:

- [ ] Remove the authority from each phone.
- [ ] In **Ubuntu**: `bash app.sh up`, without `--phone`. The phone no longer reaches the page.
- [ ] In **PowerShell**: remove the firewall rule, if you made one. If you set the Wi-Fi to private for
  this test and it was public before, set it back.
- [ ] Destroy the sheet and any PDF of it.

### Browser tests

`bash app.sh test-ui` opens the running application in Chromium and follows packs on the
real ledger: the whole path with the mouse and again with the keyboard alone, the printed
sheet, a recall, the buyer's check, an alert from the second use of a code to a closed case, the
pages of each role, and every page at 375, 768, 1024 and 1440 px. For the check, a simulated camera sees the QR code of the printed sheet. The
tool axe checks the pages, and the windows of their buttons, for the faults of accessibility
that it can find by itself. Install once, in
Ubuntu; the second command asks for your Linux password:

```bash
(cd frontend && npm ci)
(cd frontend && npx playwright install --with-deps chromium)
```

Then `bash app.sh test-ui` asks for the passwords of the four first admins, without
showing them. Other settings come from the environment:

| Variable | Use |
|---|---|
| `UI_EMAIL_REGULATOR`, `UI_EMAIL_MANUFACTURER`, `UI_EMAIL_DISTRIBUTOR`, `UI_EMAIL_PHARMACY` | another admin of that organisation than the first one |
| `UI_PASSWORD_REGULATOR` and so on | the password, if it is not to be asked for. Do not type it into a command: it would stay in the shell's history |
| `CHROMIUM_PATH` | a Chromium that is already on the computer |

- Most tests make their own medicine and batch, named `UI-...`, with packs, shipments, sales,
  recalls, checks and used codes, and with them alerts and closed cases. They **stay** in the database
  and, but for checks, alerts and cases, on the ledger. At its end each test closes a case for the packs
  that it made suspicious, so a whole run leaves none of them in the regulator's list. A test that
  fails before its end leaves its packs there. So can an anomaly score above its limit, for a pack
  with ordinary checks. No organisation is suspended and no user is changed.
- The tests accept the self-signed certificate. This holds only for the browsers that they
  start.
- The pictures for the simulated camera show QR codes only. They are in a temporary folder that
  only you can open, and are deleted after each test.
- They sign in as admins only. That a user who is no admin has no Users page is checked by the
  tests of the pages (`npm test`) and of the API, not here.
- They record no pictures, video or trace, because these would hold passwords and scratch
  codes.
- A wrong password counts as a failed login. Five for one email in 15 minutes block it.

### The API

The pages use only this API. Every change needs the `X-CSRF-Token` header, except under
`/verify`, and a write to the ledger also needs a header `Idempotency-Key`. "The API with
curl" at the end of this file shows how to use both.

**Which key to send again.** The API does the work once for each key. This is the one rule, also
for the messages under "Likely errors". Only `/verify/redeem` has a shorter one, below:

| Answer to a write | Next request |
|---|---|
| none, an error answer without a `code` (such as a 502 or 504 page of the web server), 202, 503 `DATABASE_UNAVAILABLE`, 503 `LABELS_UNAVAILABLE`, 500 `INTERNAL`, 401 `NOT_AUTHENTICATED` (an expired login), 403 `CSRF_FAILED` or `FORBIDDEN` | the **same** key, once the cause is gone. This request, or an earlier one with the key, may have been done |
| `NOT_ON_LEDGER`, `OPERATOR_CHECK_NEEDED` | none before you have read "Likely errors" |
| 409 `CHANGE_PENDING` | the same or a new key: nothing was recorded |
| any other `code`, also 503 `LEDGER_UNAVAILABLE` and 502 `GATEWAY_ERROR` | a **new** key. The write was not done, and a failure that is recorded under a key is repeated for it |

| Path under `/api/v1` | Who |
|---|---|
| `POST /auth/login`, `POST /auth/logout`, `GET /auth/me` | anyone; signed in |
| `GET, POST /users`, `PATCH /users/{id}` | an admin, for their own organisation |
| `GET /organisations`; `POST /organisations/{id}/approve` or `/suspend` | everyone signed in; the regulator |
| `GET, POST /medicines` | everyone reads; a manufacturer adds |
| `GET /batches?batchNo=...`, `GET /batches/{id}` | a manufacturer its own; the regulator all |
| `POST /batches` | a manufacturer |
| `POST /batches/{id}/units` with `{"count": 1 to 100}` | a manufacturer, its own |
| `POST /shipments` with `{"toMsp": "...", "unitCodes": [1 to 100], "note": optional}` | a manufacturer or distributor, from its own stock |
| `POST /shipments/{id}/accept`; `/reject` with `{"reason": "1 to 500 characters"}` | the receiver |
| `POST /shipments/{id}/cancel` with `{"reason": "..."}` | the sender |
| `GET /shipments?direction=in\|out&status=OPEN`, `GET /shipments/{id}` | sender and receiver; the regulator all |
| `POST /sales` with `{"unitCode": "..."}`, `GET /sales` | a pharmacy, its own stock and sales |
| `GET /units?batch_id=...&status=SOLD`, `GET /units?unit_code=...` | a manufacturer, distributor or pharmacy its own stock; the regulator all |
| `GET /units/{code}/history` | who holds the unit; the regulator |
| `POST /recalls` with `{"batchId": "...", "reason": "1 to 500 characters"}` | the batch's manufacturer; the regulator |
| `POST /recalls/{id}/approve` (no body); `/reject` with `{"reason": "..."}` | the regulator |
| `GET /recalls`, `GET /recalls/{id}` | the regulator all; a manufacturer those of its batches; a distributor or pharmacy approved ones |
| `GET /alerts`: the packs with open alerts, the most urgent first | the regulator |
| `GET /alerts/{unit_code}`: one pack with its alerts, checks and cases, also without alerts | the regulator |
| `GET /checks/{reference}`: the pack, time and result of one check | the regulator |
| `GET /investigations?status=OPEN\|CLOSED`, `POST /investigations` with `{"unitCode": "..."}` | the regulator |
| `POST /investigations/{id}/close` with `{"decision": "...", "notes": "1 to 2,000 characters"}` | the regulator |
| `POST /verify/scan` with `{"label": "...", "device": "..."}` | anyone |
| `POST /verify/redeem` with `label`, `device` and `code` | anyone |
| `GET /verify/offline-bundle` | anyone |
| `GET /health` | anyone |

For the labels that `POST /batches/{id}/units` returns:

- They come with their scratch codes, **this one time only**: the codes are stored
  nowhere. A repeated key gives the same units with `"labels": null` and a `message`
  that says so. Keep the answer private until the labels are printed and the codes
  covered: whoever has it can copy the labels with their codes.
- Labels from a 202 (`PENDING`) are provisional. Keep them, but use them only once the
  same key reports `COMMITTED` (see "Likely errors"). **Destroy them only if it answers
  `NOT_ON_LEDGER` or `OPERATOR_CHECK_NEEDED`.** After any other error, such as a 503
  `DATABASE_UNAVAILABLE` or an expired login, keep them and send the same key later.
- Units whose labels were lost stay registered and in the manufacturer's stock, and
  cannot be labelled later. Make new units.
- `qrText` is an address with the pack's data and the manufacturer's signature behind
  the `#`. A browser does not send that part when it opens the address. The page takes it out
  of the address and sends it to `/verify/scan` in the body of a request.

The three paths under `/verify` belong to the buyer's check. They need no login and no CSRF
token. `label` is the text behind the `#`, `device` 32 random bytes in Base64url, and
`/verify/redeem` needs an `Idempotency-Key` too.

- `/verify/scan` answers `READY`, or why the label is refused. It does not say whether the pack is
  sold or used: that is told only after the right code.
- `/verify/redeem` checks the label again, then the code, and uses the code on the ledger. Its
  `result` is one of those under "Check a pack". After 202 with `WAITING`, or no answer at all (also
  an error answer without a `code`), the outcome is not known: send the same key again. After any
  other answer a new key is right, because the server knows the device.
- `unusualActivity` is `true` only beside `PASSED`. It is worked out for the moment of the use, so the
  same key gives the same answer later.
- Each stored check has a `reference` of eight characters. The page asks the buyer to quote it, and
  the regulator looks it up with `GET /checks/{reference}`; capitals and the hyphen do not matter.
- A label that no manufacturer signed is answered but not stored.
- `/verify/offline-bundle` has the public label keys and the approved recalls, for the check
  without a connection.
- The web server allows each address 5 requests a second to these paths, with 20 more at once, and
  20 open at a time. A caller who hangs up counts until the API is done. Above that it answers 429
  `TOO_MANY_REQUESTS`.

Alerts and cases are in PostgreSQL only and are never written to the ledger. So opening and closing
take no `Idempotency-Key`: a pack has one open case at most, a second one gets 409 `CASE_OPEN`, and
a second closing 409 `CASE_CLOSED`. After a lost answer read `GET /alerts/{unit_code}`. `decision`
is `NO_COPY_FOUND`, `SUSPECTED_COPY` or `INCONCLUSIVE`. Every other role gets 403 `FORBIDDEN`.
`evidence` holds numbers only, and no answer holds a device or its hash: `Device A` and so on are
letters for one pack in one answer.

A shipment is `OPEN` until it is `ACCEPTED`, `REJECTED` or `CANCELLED`. The
contract decides who may receive it and whether it may still be answered. The units
stay the sender's until the receiver accepts. `"pending": true` means that a write
about the shipment is not settled: it and its units still show their old state.
Lists are newest first and take `limit` and `offset`. `direction` is for the sender
and receiver; the regulator, who is neither, gets 400 for it. A reason is stored in
PostgreSQL and only its hash on the ledger.

A unit that is not in your stock is answered like an unknown code, and a shipment
that is already decided with 409 `INVALID_STATE`; neither is sent to the ledger.
Notes and reasons may hold line breaks. They are trimmed, and CR LF and CR become
LF; a reason's hash covers that text.

A recall concerns a whole batch. The manufacturer of the batch or the regulator
requests it, and the regulator approves or rejects it. A rejected one can be
followed by a new request; a batch with an open or approved one takes no other
(409 `INVALID_STATE`). Each write holds the batch until it is settled, so a batch
whose registration or recall is not settled answers 409 `CHANGE_PENDING`.

| Status of a recall | Meaning | `recallStatus` of its batch |
|---|---|---|
| `OPEN` | requested, not decided | `REQUESTED`, once the request is settled |
| `APPROVED` | in force | `RECALLED` |
| `REJECTED` | refused by the regulator | `NONE` |

`GET /batches` shows `recallStatus` beside `status`, which is still only that of
the registration. The contract, not the database, enforces an approved recall: it
refuses to ship, accept, sell or register units of the batch with 409 `RECALLED`.
Rejecting and cancelling a shipment still work, so that no pack is stuck.
Distributors and pharmacies see a recall only once its approval is settled, with
the reason of the request; `GET /units?batch_id=...` lists their packs of it.
`decisionReason` is that of a rejection; an approval has none.

A sale records that a pharmacy has sold one unit, and nothing about the buyer. A
unit has at most one sale. A second one is refused by the contract with 409
`ALREADY_SOLD`, and the first stays. `GET /sales` is newest first.

| Status of a unit | Meaning |
|---|---|
| `REGISTERED` | with the manufacturer |
| `IN_TRANSIT` | in an open shipment; still the sender's |
| `AT_DISTRIBUTOR`, `AT_PHARMACY` | accepted by that organisation |
| `SOLD` | the pharmacy has recorded its sale |
| `REDEEMED` | its scratch code was used, once |

`GET /units` answers from the API's copies, so it works while the ledger does not.
Each row names the owner (`ownerMsp`), since the regulator sees every organisation's.
`status` takes one of the states above. `unit_code` finds one unit by its whole code,
and gives an empty list if your organisation does not hold it. `limit` and `offset`
page the list, which is ordered by unit code. `"pending": true` means that a write
about the unit is not settled; `syncedAt` is when its status last followed a committed change, and
is empty until the unit is on the ledger. Each row also has `batchId`, and
`recalled`, which is `true` once an approval of a recall of that batch is settled.
It says nothing of a recall that is only requested.

To request a recall, the manufacturer or the regulator takes the batch's ID from
`GET /batches`. `batchNo=...` keeps only the batches whose number contains that text, in
any case.

`GET /units/{code}/history` reads the ledger as your own organisation and lists
every version of the unit, oldest first: transaction ID, time, owner, status and
shipment. **The time is what the submitting client claimed.** No peer checks it.
`recordMatches` says whether the database still has what the ledger's hashes cover:

| `recordMatches` | Meaning |
|---|---|
| `true` | the unit's hash and its batch's hash, recalculated from the database, equal the ledger's, and the unit is in the same batch |
| `false` | something that one of them covers differs: the medicine, the batch, its dates or the scratch code's verifier |
| `null` | the history was read but the batch was not, so it could not be compared |

The owner, status, sales and shipments in the database are not part of this check.
It shows that records agree, not that a physical medicine is genuine.

### What each container may read

Every application container runs without capabilities, without new privileges and
with a read-only file system. The gateways, the API and the web server run as your own user,
PostgreSQL as its `postgres` user.

| Container | Files and secrets it gets | Networks |
|---|---|---|
| `gateway-<organisation>` (4) | that organisation's TLS CA certificate, gateway certificate and private key; the token's public key. The manufacturer's alone also gets the private key that signs labels | `medishield` (Fabric), `medishield-app` |
| `api` | the token's private key; the pepper, which no other container gets; the password of the database role `medishield_app`. No Fabric identity and no label key. The model of the anomaly score is in its image and is no secret | `medishield-app`, `medishield-web` |
| `web` | the web server's certificate and private key | `medishield-web` |
| `web-phone` (only after `up --phone`) | the certificate for phones, its private key and the authority's certificate. The key of the authority does not exist any more. Of the pages, only the buyer's | `medishield-web` |
| `migrate` (runs during `up`, then removed) | both database passwords | `medishield-app` |
| `db` | the database volume; the owner's password only on its very first start | `medishield-app` |
| `db-test` (only for `app.sh test`) | nothing secret: data in memory, no password | its own; port 5433 on `127.0.0.1` |

The role `medishield_app`, used by the API, `seed` and `reconcile`, reads and writes rows. It
cannot create, alter or drop tables, and can only add to and read the audit log. It cannot remove
an alert or a case, nor change which pack or rule an alert is about or who opened a case. It can
change the rest of them, also a decision that was made: only the code of the API refuses that.
Phase 6 gives no container a new file or network. `medishield-app` has no way in or out of the
computer. `medishield-web` exists so that ports 8000 (the API) and 5173 (the web server) can be
published on `127.0.0.1`; the web server reaches the API over it. After `up --phone`, port 5174 is
published on every address of this computer, and is the only one that is. Address translation and
outside name lookups are off there. That stops connections to other computers, not every outgoing
packet: a packet can still leave, with a private address that no reply finds.

`docker inspect` shows a container's environment. The application passes
passwords as files, with one exception: on the first start of an empty database,
PostgreSQL gets the owner's password as an environment variable, and `up` then
replaces that container with one without it. Anyone who may use Docker can read
every file, volume and container here, so that permission is as strong as holding
all the keys.

## The contract

`deploy` tests and builds `chaincode/`, then runs it as a service: one container
for each peer, named `<organisation>-medishield`. The version on the ledger is a
hash of the built code and of the address file's template. Running `deploy` again
with unchanged code changes nothing; changed code is approved by all four
organisations as the next sequence.

Three of the four organisations must endorse a change. What is tested: a change
commits with one other organisation's peer stopped, and two signatures alone are
refused. This does not mean everything keeps working with a peer down: a client
connected to the stopped peer cannot work, and with the regulator's peer down
nothing can be redeemed.

## Measured

### The network alone (Phase 2)

One run of the whole sequence from `clean` on 2026-12-23, on a cloud Linux
container with 4 CPUs (Intel Xeon, 2.10 GHz), 15 GB RAM, Ubuntu 24.04 and Docker
29.10. Not measured on WSL2. Docker images and the npm cache were already there,
so downloads are not included.

| Step | Time |
|---|---|
| `network.sh up` | 41 s (13 s in an earlier run: finding peers varies) |
| `network.sh deploy` | 37 s |
| unit tests (114) | 2 s |
| end-to-end tests (7; first run, installs their packages) | 83 s |
| `network.test.sh` | 81 s |

One `docker stats --no-stream` reading at 13:39 UTC, just after that sequence,
with all 14 containers running. Memory use changes with activity and uptime.

| Containers | Memory |
|---|---|
| 4 peers | 59 to 65 MiB each |
| 4 contract services | 28 MiB each |
| orderer | 17 MiB |
| 5 certificate authorities | 9 to 11 MiB each |
| total | about 420 MiB |

### The complete system (Phase 3)

One run of the whole exit test from a clean state (no containers, volumes, ledger
or database) on 2026-12-23, on the same kind of machine: a cloud Linux container
with 4 CPUs (Intel Xeon, 2.10 GHz), 15 GB RAM, Ubuntu 24.04 and Docker 29.10.
Images and package caches were already there, so downloads and first builds are
not included. Not measured on Windows or WSL2.

| Step | Time |
|---|---|
| `network.sh up` and `deploy` | 77 s |
| gateway tests (41; one waits 12 s for a peer that is down) | 15 s |
| `app.sh test` (404 backend tests) | 28 s |
| `app.sh up` (empty database) and `app.sh seed` | 9 s |
| `test/app.test.sh` | 58 s |
| `network.test.sh` | 56 s |

One `docker stats --no-stream` reading at 17:24 UTC, after that run and one more
`test/app.test.sh`, with the network and the application running:

| Containers | Memory |
|---|---|
| 4 peers | 59 to 76 MiB each |
| 4 contract services | 28 to 29 MiB each |
| orderer | 18 MiB |
| 5 certificate authorities | 9 to 12 MiB each |
| 4 gateways | 29 to 39 MiB each |
| API | 79 MiB |
| PostgreSQL | 27 MiB |
| total, 20 containers | about 710 MiB |

The test database, which `app.sh test` leaves running until `down`, used another
75 MiB. Memory use changes with activity: each password check in the API takes
64 MiB while it runs, four at most.

### Following packs (Phase 4a)

One run of the whole exit test from a clean state (no containers, volumes, ledger or
database) on 2026-12-24, on the same kind of machine: a cloud Linux container with 4
CPUs (Intel Xeon, 2.10 GHz), 15 GB RAM, Ubuntu 24.04 and Docker 29.10. Images and
package caches were already there. Not measured on Windows or WSL2.

| Step | Time |
|---|---|
| `network.sh up` and `deploy` | 83 s |
| gateway `npm ci` and tests (56; one waits 12 s for a peer that is down) | 21 s |
| `app.sh test` (871 backend tests) | 194 s |
| `app.sh up` (empty database) and `app.sh seed` | 19 s |
| `test/app.test.sh` | 111 s |
| `network.test.sh` | 103 s |
| `test/app.test.sh` again | 116 s |

On the same day an installation of Phase 3 (database schema 0001, two batches) was
brought to this version with one `bash app.sh up` in 18 s; its batches, users and
transactions were unchanged.

The memory was read in another run that day, on a system that had been in use for hours:
one `docker stats --no-stream` reading at 07:21 UTC, just after a `test/app.test.sh`.

| Containers | Memory |
|---|---|
| 4 peers | 80 to 90 MiB each |
| 4 contract services | 30 to 35 MiB each |
| orderer | 28 MiB |
| 5 certificate authorities | 8 to 11 MiB each |
| 4 gateways | 29 to 50 MiB each |
| API | 83 MiB |
| PostgreSQL | 60 MiB |
| total, 20 containers | about 860 MiB |

The test database used another 204 MiB.

### The web application (Phase 4b)

One run of the exit test on 2026-12-24, on the same kind of machine. Unlike the runs above
it did **not** start from nothing: the network was running, the contract was unchanged and
not deployed again, and the ledger and the database were kept. The times for `up` are
therefore not those of a first start. Not measured on Windows or WSL2.

| Step | Time |
|---|---|
| `network.sh up` (already running) | 3 s |
| gateway `npm ci` and tests (56) | 23 s |
| frontend `npm ci`, `npm run check` and tests (415) | 51 s |
| `app.sh test` (891 backend tests) | 239 s |
| `app.sh up` (images already built) | 9 s |
| `app.sh seed` (changes nothing the second time) | 2 s |
| `test/app.test.sh` | 171 s |
| `app.sh test-ui` (11 browser tests, four at a time; a later run the same day, with more windows checked) | 87 s |

One `docker stats --no-stream` reading at 16:19 UTC, just after that run, on a system that
had been in use for four hours:

| Containers | Memory |
|---|---|
| 4 peers | 80 to 87 MiB each |
| 4 contract services | 31 to 36 MiB each |
| orderer | 30 MiB |
| 5 certificate authorities | 8 to 10 MiB each |
| 4 gateways | 35, 53, 61 and 316 MiB |
| API | 78 MiB |
| web server | 6 MiB |
| PostgreSQL | 65 MiB |
| total, 21 containers | about 1160 MiB |

The 316 MiB belong to the regulator's gateway. Its process held 86 MiB, as much as that of
the distributor's gateway (89 MiB). Where the rest comes from was not examined; files that the
system keeps in memory for the container are the likely reason. The test database used
another 138 MiB.

"NOT CONFIRMED" labels were tried twice by pausing the orderer for a short time. When the
transaction had reached it, `reconcile` found the packs on the ledger after five minutes and
the marks went from the page. When it had not, the page said that the labels must not be used.

### The complete path to the buyer (Phase 5)

One run of the exit test on 2026-12-27, on the same kind of machine. As in Phase 4b it did
**not** start from nothing: the network was running, and the ledger and the database were kept.
Images and package caches were already there. The gateway, frontend and backend tests ran at the
same time, so each of them took longer than it would alone. Not measured on Windows, WSL2 or a
phone.

| Step | Time |
|---|---|
| `network.sh up` (already running) | 2 s |
| gateway `npm ci` and tests (56) | 20 s |
| frontend `npm ci`, `npm run check` and tests (732) | 43 s |
| `app.sh test` (1196 backend tests) | 165 s |
| `app.sh up` (pages and backend built again, the rest cached) | 11 s |
| `test/app.test.sh` | 240 s |
| `app.sh test-ui` (17 browser tests, four at a time) | 78 s |

One `docker stats --no-stream` reading at 18:40 UTC, shortly before that run, on a system that had
been in use for hours and without the server for phones:

| Containers | Memory |
|---|---|
| 4 peers | 89 to 93 MiB each |
| 4 contract services | 32 to 35 MiB each |
| orderer | 52 MiB |
| 5 certificate authorities | 7 to 10 MiB each |
| 4 gateways | 38, 55, 64 and 268 MiB (the regulator's, as in Phase 4b) |
| API | 79 MiB |
| web server | 5 MiB |
| PostgreSQL | 69 MiB |
| total, 21 containers | about 1170 MiB |

The test database used another 260 MiB.

### From an alert to a closed case (Phase 6)

One run of the exit test on 2026-12-28, on the same kind of machine and, as in Phase 5, on an
existing installation: the network was running, the ledger and the database were kept, and images and
package caches were already there. The gateway, frontend, backend and `ml/` tests ran at the same time.
Not measured on Windows, WSL2 or a phone. These are times of tests, and say nothing about how well
copies are found.

| Step | Time |
|---|---|
| `network.sh up` (already running) | 2 s |
| gateway `npm ci` and tests (56) | 21 s |
| frontend `npm ci`, `npm run check` and tests (823) | 46 s |
| `app.sh test` (1575 backend tests) | 210 s |
| `app.sh test-ml` (57 tests, with new trainings) | 13 s |
| `app.sh up` (images already built) | 6 s |
| `test/app.test.sh` | 250 s |
| `app.sh test-ui` (21 browser tests, four at a time) | 108 s |

In a run before it, three browser tests failed. The causes were in the tests: one looked through the
list of alerts a second time without loading it again, and the watch on the browser's console did
not know a second wording of the refused service worker, which Chromium used on a busy computer.

On the same day an installation of Phase 5 (database schema 0007, 290 stored checks) was brought to
this version with one `bash app.sh up` in 18 s. The number of rows in every table and the contents
of the checks were unchanged.

One `docker stats --no-stream` reading at 11:40 UTC, just after that run, without the server for phones:

| Containers | Memory |
|---|---|
| 4 peers | 85 to 96 MiB each |
| 4 contract services | 32 to 36 MiB each |
| orderer | 47 MiB |
| 5 certificate authorities | 7 to 10 MiB each |
| 4 gateways | 38, 61, 72 and 274 MiB (the regulator's, as in Phase 4b) |
| API | 83 MiB |
| web server | 60 MiB |
| PostgreSQL | 72 MiB |
| total, 21 containers | about 1240 MiB |

The test database used another 325 MiB.

### What the evaluation shows (Phase 7)

The complete text is [`results/README.md`](results/README.md): method, results, limits and how to repeat them.
**The figures on detection are about simulated packs, whose behaviour the project invented. They are not the
accuracy of MediShield in the real world.** Means of 30 runs with 2000 packs each, about 99.0 of them copied, with
the values that the application uses. F1 joins precision and recall in one number, and higher is better:

| System | Copied packs found | Honest packs warned about | Precision | Recall | F1 |
|---|---|---|---|---|---|
| A: Serial lookup | 0.0 | 0.0 | none | 0.000 | 0.000 |
| B: Scan rules | 60.9 | 0.6 | 0.990 | 0.615 | 0.757 |
| C: Scan rules and score | 61.1 | 6.5 | 0.903 | 0.617 | 0.732 |
| D: All rules | 84.6 | 79.9 | 0.515 | 0.855 | 0.642 |
| E: All rules and score, the application as it is | 85.6 | 94.1 | 0.477 | 0.865 | 0.614 |

- All rules found more copied packs than the scan rules alone, with many more false alarms. In the application
  as it is, more than half of the warned packs were honest.
- **The anomaly score lowered F1**, in E against D and in C against B.
- Which system has the higher F1 depends on the assumptions, such as how many buyers check.

Times on one cloud computer with 4 processors, which runs all four organisations: a single sale took 2069 ms
(median), because a block closes only after 2 s or with 10 writes, and a single check of a label 43.5 ms. With
32 checks at the same time the median was 617 ms. In that run, 13 of 2307 checks were answered without the
pack being judged.

Which test covers which requirement, how many there are and when they ran is in
[`results/tests/tables.md`](results/tests/tables.md) only.

### Times of the running system

`bash app.sh measure` measures how fast the running system on this computer answers: the registration,
shipment and acceptance of packs, sales, uses of scratch codes and checks of labels, some of them by up to
32 at the same time.

**It writes to the real ledger and the real database, and packs on the ledger can never be removed.** Only
deleting the whole system does that (`network.sh clean` and `app.sh clean`). The packs belong to one medicine
and one batch named `PERF-` and the date. The program says how much it adds, and goes on only after you
have typed `measure`:

| | Packs | Transactions | Checks | Time, estimated |
|---|---|---|---|---|
| `--short`, a trial | 123 | 75 | 144 | about 2 minutes |
| complete | 1611 | 632 | 2307 | about 11 minutes |

```bash
bash app.sh measure --short --name laptop-8cpu   # a trial of every part
bash app.sh measure --name laptop-8cpu           # the complete run
bash app.sh measure --tables                     # tables from all stored results; no request is sent
```

Run it in a terminal, after `up` and `seed`, and use the computer for nothing else meanwhile. It asks for
the passwords of the four first admins and takes the same variables as "Browser tests". `--name` stands for
the computer in the results: choose one that tells nothing about you. Without it, the name is `cloud-4cpu`,
the project's cloud computer.

The checks are spread over packs and pretended buyers so that no rule and no score raises an alert. This is
worked out beforehand with the application's own rules, and the open alerts are counted before and after.
If the system is not healthy, nothing is written. Ctrl-C ends the run in order: what was measured is kept in
a file with `incomplete` in its name, and the packs made until then stay. At its end the program says how
many packs and transactions were really added.

A run is complete only if at least 80 % of the planned requests of each level have a complete answer, and
everything could be read at the end. A few refused or waiting writes stay in it: they are results. The run
stops when the system or a session is lost: after a round without any complete answer, with a 401, or with
more than 2 lost answers. It is then incomplete, with the reason in the file and in the tables, and an
earlier complete result stays as it is. A trial has few requests at each level, so a single failure can be
enough there.

**How to read the output.** `results/performance/<name>.json` holds every single time. `tables.md` beside
it, which only `--tables` writes, has the median, the 95th percentile (from 20 answers on), the smallest and
the largest. Look first at the column "Other answers": only complete and right answers have a time. Then at
"Processors at work": if the measuring program itself was busy, the system may be faster than shown. A
single write waits up to 2 s for its block. The figures are those of one computer that runs all four
organisations, and most requests went past the web server and its limit. After each run, make the tables
again, because `app.sh test` compares them with the files.

### Requirements and their tests

`bash app.sh evidence` runs all tests of the project and writes which of them show which requirement
(F1 to F10, N1 to N6) and which of the seven security cases of the design. The answer is in
[`results/tests/tables.md`](results/tests/tables.md).

```bash
bash app.sh evidence                   # runs everything; run "up" just before, and "seed" once; needs a terminal
bash app.sh evidence --tables          # makes the tables again from the stored run; runs no test
bash app.sh evidence --tables --check  # only compares them, and writes nothing
```

**It leaves data behind for ever.** The tests on the running system add medicines, batches and about 40
packs, with their shipments, sales, checks, alerts and cases, and four users that are deactivated at the
end. They also replace the API container a few times, stop a gateway and suspend the distributor for a
moment, and open port 5174 to the network for about half a minute. So the command says this first, and goes
on only when you type `evidence`. Run nothing else beside it. It asks for the passwords of the four first
admins, as `test-ui` does, and only the browser tests get them. Ctrl-C ends it: the tests that run at that
moment still clean up, so wait for the end. Nothing is stored then.

Tests that cannot disturb each other run at the same time, at most two suites. Those on the running system
follow one after another.

**How to read the output.** Each line says what its tests show, and what nobody tested here and why. A line
has passed only if every test that it names ran and passed. A skipped test counts as not run. If a test
failed or did not run, the tables say so at the top, and the command ends with an error. The tables also
have the open ports of all containers, and what `npm audit` and `pip-audit` knew about the packages that
day: "not done" means that the service gave no answer. An audit that was not done or found something is no error
of the command. It is named at the end and at the top of the tables, so look there.

`test/evidence.toml` names the tests of each line. Read a test before you name it there, and claim only what
it shows. After a change there, run `evidence --tables`: `app.sh test` checks that each named test exists and
that the tables are those of the stored run. A test that this run did not have is then shown as "did not
run", the tables say at the top that the run is not complete, and `evidence --tables --check` ends with an
error until the next `evidence`. A test that was changed under the same name keeps its stored result; the
commit in the tables says which version ran.

`evidence` refuses to start if the running contract, or the code of the running API (`backend/app` and
`backend/alembic`), is not that of this folder. **The web server and the gateways are not compared: run `up` first**, or the
tables may name a version that did not run. A finished run replaces the
stored results, also if a test failed; Git keeps the old ones if they were committed.

Not part of it: `network/test/network.test.sh`, which stops parts of the network, and
`app.sh evaluate test --check`, which repeats the measured detection.

## Limitations

The buyer's check:

- **It is about the label and its history.** Nobody can tell from it what is inside a pack.
- If a copy is checked before the pack it was copied from, the copy passes, and the honest buyer reads
  "Code already used". Only a later check, such as the genuine buyer's, raises the alert.
- A forged label can lead to another website that looks the same and shows any result. Compare the
  address, or open the page yourself and use its scanner. The scanner never opens an address.
- Whoever has the QR code of a pack can block its codes for an hour with ten wrong ones, and keep it
  blocked for as long as they send ten more every hour. Guesses sent at the same moment can pass the
  limit of ten by a few.
- A device is known only while its browser keeps its data, and only at one address of the page.
- "Not confirmed yet" can last until `app.sh reconcile` is run. If a use that `reconcile` had
  recorded as failed is on the ledger after all, that pack gets this answer until somebody corrects
  the database; no command does.
- A pass can be wrong if three things come together: a database restored from an old copy, so
  that it does not know a use; a regulator's peer that is behind; and a lost answer of its gateway.
- Labels of a suspended manufacturer still count, because its packs may already be sold.
- The recall list of the check without a connection comes from the database and is as old as the
  last visit. The expiry date is judged by the later of the phone's clock and the date of the
  list.
- The database keeps a record of each check with the hash of the device, but no name, address,
  place or type of browser. The log of the web server has none of these either, with one exception:
  its error log can name a phone's address when something other than the check itself fails.
- **The hash of the device links all packs that were checked in one browser, with the times.**
- The records of checks grow without an end, and no command clears them. With one genuine label, each
  address can add about 5 a second.
- For a check the API acts with the role of the regulator, because the contract lets nobody else
  record the use of a code. Only our own code limits this to reading and `RedeemUnit`.
- The limit of 20 open checks is for one address and one of the two servers. While a gateway is slow,
  several addresses together can still keep the API too busy for the staff.
- Behind Docker all phones can appear as one address, and then share one limit of requests.
- The server for phones is open to everyone in the network. Close it when you are done.
- The page is in English only.

Clone detection:

- **How well it works with real packs is not known.** The evaluation used simulated packs only. There, 94.1 of
  1901.0 honest packs got a warning, and 13.4 of 99.0 copied packs got none.
- **The anomaly score lowered F1 in the simulation.** The application still uses it, for the alert `SCORE` and
  for the order of packs of equal severity.
- **A copy that nobody checks is not seen.** Nor is one whose first check comes before that of the
  genuine pack, until somebody checks the genuine one.
- **The model learned from simulated behaviour whose assumptions are the project's own**
  (`ml/assumptions.toml`). Recalled packs, records that do not match and outcomes that are not
  known were not simulated, nor were closed cases or checks that are answered without judging. In the
  simulation, checks more than about 210 days after the sale are nearly always those of copies (180 + 30 days
  in that file). This could favour the score, but in the evaluation it alone warned about no pack at such an
  age.
- A copied pack whose code is unknown is, in the simulation, never checked before the genuine pack is
  sold, and the sale of a pack whose code was copied is never recorded late.
- The limit of the score comes from packs at their last check, not from single checks. An
  honest pack can be above it for a time. `SCORE` then stays, although the score has gone down again.
- After a case, the score sees only the later checks, as if the pack were new, but it still knows
  the sale and the use of the code.
- **Addresses and browsers are not persons.** An honest buyer with a second phone, cleared browser
  data or another address of the page can raise R1, R4 and R6. Somebody who clears the browser each
  time can look like many.
- **A buyer's own second phone can cause the remark "unusual activity"**: three wrong codes, or a
  check before the sale was recorded, on one phone and the right code on the other.
- Anyone with a photo of a label can raise alerts for that pack, and the remark for its buyer.
- The remark is shown once, with the pass, and not at a later check. It is left out if working it out
  fails or takes too long (100 ms for a question to the database); the API logs that.
- **Alerts and cases are in PostgreSQL only. The ledger does not protect them.** Who controls the
  database can change or remove them, also a decision, and nothing would show it. The audit log
  records who opened and closed a case, not the decision, and is in the same database.
- **Judging can be left out.** At most four packs are judged at a time, and a check waits at most
  half a second for a place and two for the judging. Under a burst of checks, also of other packs,
  a pack may stay unjudged until its **next** check. Nothing repeats it.
- **These time limits begin once the database has answered.** They cover neither the wait for a free
  connection to it nor a connection that has gone silent. The final review of Phase 6 measured an
  answer after 8.1 s with all connections taken for 8 s, and after 7.1 s with a connection silent for
  7 s. The check is stored and its result is right by then; the buyer only waits for it.
- Checks made before Phase 6 are judged only when the pack is checked again.
- A check that began before a case was closed and is stored just after raises nothing: a gap of
  milliseconds. A check that is stored just before is settled with the case, although nobody has
  seen it.
- At most the newest 500 checks of a pack are judged, and the newest 100 are shown. So 500 later
  checks push older ones out, for the rules and also for the buyer's remark. A check that was found by
  its reference is not marked on the page, and is not in the table if it is older.
- "Last seen" can move, and a count can fall, without a new event of that kind: the rules with a time
  window no longer count old checks, and any later check of the pack works the numbers out again.
- Closing a case can be answered with 503 although the case was closed, if the database's own answer
  was lost. The page then reads the pack again and says what it finds. With `curl`, read
  `GET /alerts/{unit_code}` before you close it again.
- A fourth device whose own scan could not be stored is not counted, so its buyer does not get the
  remark for four devices.
- Each check is judged after it is stored, so its buyer waits a little longer for the answer.
- Only the regulator sees alerts. No e-mail or message is sent. Packs that were checked by the same
  device are not linked.
- Another computer may train a slightly different model. Then the last digits of its scores differ,
  and a test of `test-ml` can fail there.

Application:

- The regulator can request a recall and approve it alone. The two steps only stop
  a manufacturer from putting a recall in force by itself.
- **The API holds the key that signs user tokens.** If the API were taken over,
  it could act as any organisation (design section 4.1).
- A gateway gets a token of its own from the API, for two minutes and one
  organisation, and never the user's session token. The API refuses that token. A
  compromised gateway can still use its own organisation's Fabric key, and the
  manufacturer's can sign labels.
- **A label's signature shows who issued the label, and nothing about the medicine.** A
  label can be photocopied, and neither the signature nor the ledger shows that the
  medicine in a pack is genuine.
- A lost label file cannot be made again. Its units stay registered, and new units
  are needed.
- The API sees every scratch code while it makes a label. A compromised API could copy
  them, or ask the gateway to sign labels for units that do not exist.
- The label key cannot be changed. If it were stolen, the thief could sign labels with
  other unit IDs, and there is no way yet to declare the key invalid. Only the ledger
  shows that such a unit was never registered.
- After a 202, the labels are valid only if the same key later reports `COMMITTED`.
- A pack with an unsettled change waits at least five minutes, and until
  `app.sh reconcile` is run. Nothing runs that command by itself.
- Changes made outside the API, such as with the Fabric command line, do not update the
  stock list. It is also behind the ledger for a write that `reconcile` cannot settle or
  that is marked `OPERATOR_CHECK_NEEDED`: the packs show their old state until
  someone corrects the database, which no command does.
- A pharmacy can fail to record a sale, or record a false one. The ledger shows who
  recorded it, not whether it is true.
- Only the history of a unit compares a stored record with the ledger. After a
  direct edit in PostgreSQL, `GET /batches` still shows `COMMITTED` and
  `GET /units` shows the edited values. A batch without units, and the copies of
  owner and status, are compared by no API or command.
- A copied session token works at the API until it expires, at most 15 minutes, even
  after the user has logged out. The API refuses a deactivated user or an old password
  at once.
- A user who is reactivated within 15 minutes can use an old token again, unless
  a new password is set.
- Creating a user tells an admin whether that email already exists in another
  organisation.
- Failed logins are counted in the API's memory, so a restart forgets them. The
  API sees every program on this computer as one address, so five wrong passwords
  for an email block that email for everyone for up to 15 minutes.
- The browser reaches the web server over HTTPS. Traffic between the web server, API,
  gateways and database is plain HTTP or unencrypted PostgreSQL, on one computer. The API is not meant to be reachable
  from another computer.
- The API cannot open connections to the peers or, as tested on Linux, to the
  outside. Packets to the outside are not dropped, though; only replies cannot
  come back. It can still reach this computer through its bridge address, so
  programs that listen on all interfaces are reachable from it. Docker Desktop
  routes traffic differently, and this block has not been checked there.
- `reconcile` leaves a row `PENDING` when the ledger cannot prove the outcome,
  and no command settles such a row by hand yet.
- The time of a request is not its order on the ledger.
- Status changes made outside the API, such as those of `network.sh deploy`, have
  no row in the database.
- A transaction has no expiry. After a long orderer outage, one that was given up
  on could still be committed.
- `reconcile` asks all four peers. It removes a batch when the regulator's and at
  least one other do not hold it, and none does. If every peer that answers is
  behind, it can remove a batch that is committed on the ledger. A group of units is
  judged and removed in the same way, by looking for one of its units.
  A shipment is removed in the same way. An acceptance, rejection or cancellation is
  dropped when the regulator's and at least one other peer show the shipment without
  it, and none shows it. If they are behind, a retry cannot repair that: the contract
  answers `INVALID_STATE`, and the database keeps the shipment `OPEN` with its packs
  in transit. A sale is dropped in the same way, when those two show the unit not
  sold; a retry then gets 409 `ALREADY_SOLD`, and no sale is in the database.
  A recall request is removed when those two do not hold it and none does; if it is
  committed after all, the ledger flags the batch, a new request gets 409
  `INVALID_STATE`, and no route shows or decides the recall. An approval or a
  rejection is dropped like the decision of a shipment, and our copy stays `OPEN`.
  If an approval that was dropped commits late, the recall is in force on the ledger,
  but distributors and pharmacies never see it, and no unit or batch is marked.
- After a sale made outside the API, or one dropped by `reconcile` and committed
  late, a new request for that unit is refused. If its answer is lost instead,
  `reconcile` finds the unit sold and records that request as the sale, with its
  user and time.
- Who owns a unit and whether a shipment is decided are checked against the API's
  copies before the ledger is asked, so that nobody can hold another's units with a
  request that would be refused. The copies authorise nothing, but they can refuse:
  after a change made outside the API, or a write wrongly dropped by `reconcile`,
  the rightful owner is told `NOT_FOUND`.
- There is no password reset command. An admin can set new passwords for the
  users of their own organisation; if the only admin's password is lost, only
  `app.sh clean` helps.
- The database and `secrets/` are not encrypted, and nothing makes a backup of them.
- `network.sh clean` erases the ledger but not the database, so the two then
  disagree. Run `app.sh clean` too.

Web application:

- The certificate is self-signed. Browsers warn until you trust it. The staff pages open on
  this computer only.
- Nothing on a page says that a medicine is genuine. The QR code can be photocopied. An alert or
  "Suspected copy" is about the checks of a pack and is no proof either.
- Whoever sees the label sheet, or a PDF of it, sees the scratch codes. They are kept only in the
  memory of the open page, but the browser and its extensions can read that.
- Signing out in one tab does not clear the others. They may still show data, also a label
  sheet with scratch codes, so close them.
- Lists show the database's copy of the ledger. Only the pack history asks the ledger
  itself.
- A pack or batch that waits for the ledger is settled by `app.sh reconcile`, not from a
  page.
- Lists of batches and medicines are in the order of their numbers or codes, 50 on a page,
  so a new one need not be on the first page. The stock is in the order of the pack codes,
  which are random, and has no search by batch number: to choose a batch in the list you may
  have to turn pages. The link on the page of the batch leads there directly. On a narrow screen a wide list scrolls
  sideways inside its frame.
- The pages were tried in Chromium only, at the widths of phones but not on a phone. axe finds
  only part of all faults of accessibility, and no person who uses a screen reader has tried
  the pages.

Network and contract:

- The link between a peer and its contract container is plain gRPC, without TLS,
  as in the official Fabric sample. The port is not published: it exists only on
  the project's private Docker network.
- While `deploy` switches to changed code, the old containers are replaced before
  the new version is committed. Contract calls fail for that time (12 to 14 s when
  measured here). If `deploy` stops with an error part-way, run it again.
- All organisations run on one computer, so this shows the rules of the
  network, not the independence of real organisations.
- Enrolment secrets and CA passwords are passed to the Fabric tools on their
  command lines, so other users of the same computer can briefly see them.
- Fabric does not check what a contract container really runs. The version names
  the code an organisation approved.
- The contract image starts from `hyperledger/fabric-nodeenv:2.5`, a tag that can
  move to a newer build.
- Expiry is judged by the date the client claims for its transaction, in UTC. In
  Nepal (UTC+05:45) a pack stays saleable until 05:45 on the day after expiry.
- Expired packs can be shipped but not sold.

## Likely errors

**`The Fabric network is not running`** or **`The contract is not deployed`** from
`app.sh up`. Run `bash network/network.sh up`, then `deploy`.

**`The application is not running`** from `seed` or `reconcile`. Run
`bash app.sh up` first.

**The image build cannot download** (`certificate verify failed`,
`SELF_SIGNED_CERT_IN_CHAIN`). The network inspects HTTPS: set `BUILD_CA_CERT`, as
above.

**The browser warns about the certificate** of `https://localhost:5173`. That is expected: see
"Open the application". If it warns again after you trusted the certificate, `up` has made a
new one. If the address does not open at all, run `bash app.sh up`.

**`... is not a private IPv4 address`** from `up --phone`. Give the address of this computer in
the phone's network: four numbers that begin with `192.168.`, `10.` or `172.16.` to `172.31.`.

**The phone does not reach the page.** These steps are for Windows and were **not tried there**.

1. Is it the address from `ipconfig`, today? Is the phone in the same Wi-Fi, not in a guest
   network? Some public networks keep devices apart; then use another one, such as the hotspot of
   a phone.
2. Docker Desktop publishes such a port to the local network unless its network settings limit
   ports to `localhost` ([its documentation](https://docs.docker.com/desktop/features/networking/)).
3. Windows Firewall may refuse it. In **PowerShell as administrator**, see whether the Wi-Fi is
   `Private`, and allow the port for private networks:

   ```powershell
   Get-NetConnectionProfile
   New-NetFirewallRule -DisplayName "MediShield phone" -Direction Inbound -Action Allow -Protocol TCP -LocalPort 5174 -Profile Private
   ```

   Set your own Wi-Fi to private in Settings > Network & internet > Wi-Fi, and never a public one.
   A rule that blocks Docker Desktop wins over this one: look for it under Windows Security >
   Firewall & network protection > Allow an app through firewall. Afterwards:

   ```powershell
   Remove-NetFirewallRule -DisplayName "MediShield phone"
   ```

**The camera app opens `localhost`, or an address that does not answer.** The label was made
before `up --phone`, or with another address. Open the page yourself and use "Scan QR code".

**The phone warns again** although the authority was installed. A new certificate has a new
authority, for example after a change of address. Remove the old one and install the new one. On an
iPhone, the trust has to be switched on separately.

**"The check is busy".** Too many requests at once, or the ledger or the database does not answer.
Wait a moment. If it stays, run `bash network/network.sh up` and `bash app.sh up`.

**"Not confirmed yet" stays.** Wait five minutes, run `bash app.sh reconcile`, then press "Ask
again".

**The page of the check stays old or does not open** although the server is right. The service
worker in that browser may be faulty. On one device, delete the data of the site in the settings of
the browser. That also deletes the device's secret, so packs already checked there then give "Code
already used". For all devices, give them a service worker that removes itself: deleting the file is
not enough. Take the two lines with `startOffline` out of `frontend/src/verify/main.tsx`, put this in
place of `frontend/src/verify/offline/sw.ts`, and run `bash app.sh up`, with `--phone` if phones
have it. Each browser gets it at its next visit.

```ts
/// <reference lib="webworker" />
export {};
declare const self: ServiceWorkerGlobalScope;
self.addEventListener('install', () => void self.skipWaiting());
self.addEventListener('activate', event => event.waitUntil((async () => {
    const ours = (await caches.keys()).filter(name => name.startsWith('medishield-verify-'));
    await Promise.all(ours.map(name => caches.delete(name)));
    await self.registration.unregister();
})()));
```

**`Chromium is missing`** or **`The packages of the pages are missing`** from `test-ui`. Run the
command in the message once (see "Browser tests").

**`test-ui` cannot sign in.** The message names the email address. Check the password, or name
another admin with `UI_EMAIL_...`. After five wrong ones wait 15 minutes.

**A test of `test-ui` gets 202 where it expects 201.** The ledger did not answer in time. Check
`network.sh status`, wait five minutes, run `bash app.sh reconcile`, then the tests again.

**`up` fails with a message about `start_interval`.** Docker Engine is older than
25. Update Docker Desktop.

**`up` says that `secrets/db-password`, `secrets/pepper` or
`secrets/label-private.pem` `is missing`.** The database or the ledger was used with that
file, and a new one could not take its place. No file was made or changed. For a lost
pepper the database container may have been started, to ask whether the pepper was used.
Restore the file from your copy, then run `up` again. If there is no copy: without the
password or the pepper only `app.sh clean` helps, which deletes the database. Without the
label key only `network.sh clean` helps, which erases the ledger. Then run `app.sh clean`
too, and delete `secrets/label-public.pem`, which belongs to the lost key, before the
next `up`.

**`Another "app.sh up" is running`.** Only one may run at a time, because two could each
make a key. Wait until the other has ended; the lock ends with it.

**The migration fails with `password authentication failed`.** `secrets/db-password` does
not belong to this database. Restore the original, or run `app.sh clean`, which deletes
the database.

**`... label-public.pem does not belong to ...`**, or the same for `token-public.pem`. One
file of the pair was replaced. If the private one is the original, delete the public one
and run `up` again. Otherwise restore the private one first.

**`The ledger holds another label key for the manufacturer`** at the end of `up`, or 409
`LABEL_KEY_MISMATCH` when registering units. `secrets/label-private.pem` is not the key
that this ledger was used with. No label was signed with it. Restore the original,
delete `secrets/label-public.pem`, and run `up` again.

**`The label key is not recorded`** or **`is not settled`** at the end of `up`. The
application is running, but the ledger could not be asked or did not confirm. Run `up`
again: it looks on the ledger first and never replaces a key.

**`WARNING: the manufacturer is SUSPENDED`** (or `PENDING`) at the end of `up`. Its label
key could not be recorded. Approve the manufacturer as the regulator, then run `up` again.

**The very first `up` was interrupted**, and now `db` is unhealthy or the
migration fails (`no pg_hba.conf entry` or `database "medishield" does not
exist`). PostgreSQL stopped while creating the
database, but already counts it as created. There is nothing in it yet: run
`bash app.sh clean`, then `up`.

**Port 8000, 5173, 5174 or 5433 is taken** (`port is already allocated`). Stop the program
that holds it (`sudo ss -ltnp | grep -E ':(8000|5173|5174|5433) '`).

**`missing or invalid settings: PEPPER_PATH (not the pepper of this database)`** in the
API's log, or 500 `WRONG_PEPPER`. `secrets/pepper` is not the file that this database
was used with. Restore the original and run `bash app.sh up`.

**409 `BATCH_NOT_READY`** when registering units. The batch itself is still `PENDING`:
wait five minutes and run `bash app.sh reconcile`.

**409 `CHANGE_PENDING`** on a write. An earlier change to one of the units, or to
the batch, is not settled: another request is still waiting for the ledger, or an
answer was lost. Nothing was recorded, so the same key can be used again. Wait, and
if it stays, run `bash app.sh reconcile` after five minutes.

**409 `CASE_OPEN`** or **`CASE_CLOSED`**. Another user of the regulator, or an earlier request of
yours, was first. The page shows the case as it is; with `curl`, read `GET /alerts/{unit_code}`.

**409 `UNIT_NOT_READY`** when opening a case. The ledger has not confirmed the pack yet, and may still
refuse it. Wait five minutes and run `bash app.sh reconcile`.

**409 `CONFLICT`** when closing a case. The pack was busy for too long, for example because it was
being checked many times. Nothing was changed. Send it again.

**`a pack was not judged`** in the API's log (`docker logs medishield-app-api-1 2>&1 | grep 'not
judged'`). The database was too slow or too many packs were checked at once. The buyer's result is
not affected. The pack is judged at its next check.

**`no anomaly score, the model cannot be used`** in the API's log.
`backend/app/detection/model.json` is damaged or does not fit the code. The rules go on without the
score. Restore the file with `git checkout backend/app/detection/model.json
docs/score-vectors.json`, or run `bash app.sh train`, then `bash app.sh up`.

**409 `INVALID_STATE`** for a recall. A request: the batch already has an open or
approved recall (`GET /recalls`). A decision: the recall is already decided.
Neither is sent to the ledger when the database shows it; otherwise the contract
answers the same.

**409 `RECALLED`** when registering units, shipping, accepting or selling. The
batch has an approved recall. Rejecting or cancelling a shipment still works. If
the answer to the approval was lost, the ledger may refuse already while the recall
is not yet listed for distributors and pharmacies, and its batch and units are not
marked: wait five minutes and run `bash app.sh reconcile`.

**409 `ALREADY_SOLD`** when recording a sale. The ledger holds a sale of this unit
already. `GET /sales` shows it, unless it was recorded outside the API or dropped
by `reconcile` (see "Limitations").

**503 `LEDGER_UNAVAILABLE`** for the history of a unit. The gateway or peer of your
organisation is not running. `GET /units` still works.

**404 `NOT_FOUND`** for the history of a unit that is in your stock. The ledger does
not have it. If the unit is `pending`, its registration is not settled (see
`CHANGE_PENDING`). If it is not, the database and the ledger disagree, and an operator
must check: rows were edited or inserted in the database, or the ledger was erased.

**409 `NO_LABEL_KEY`** when registering units. The manufacturer's gateway has no key to
sign labels with. Nothing was recorded. Run `bash app.sh up`.

**503 `LABELS_UNAVAILABLE`** when registering units. The manufacturer's gateway did not
sign the labels, most likely because it is not running. Nothing was recorded. Run
`bash app.sh up`, then send the request again with the **same** `Idempotency-Key`: an
earlier request with it, whose answer was lost, may have been done.

**`uv is missing`** or `The test database is not running`. Install uv (step 5),
and use `bash app.sh test`, which starts the test database.

**429 `TOO_MANY_ATTEMPTS`** at login. Wait the seconds in the `Retry-After` header.

**503 `LEDGER_UNAVAILABLE`** on a write, with login and reading still working. The
gateway or peer of your organisation is not running, or two peers of other
organisations are stopped: three of the four organisations must endorse. Check
`network.sh status`; `network.sh up` starts a peer, `app.sh up` a gateway. Then
send the write again with a new `Idempotency-Key`.

**202 with `"status": "PENDING"`** (or `"pending": true`). The outcome is not known yet.
Wait five minutes, run `bash app.sh reconcile`, then repeat the request with the same
key. Keep labels that came with it (see "The API"). A stopped orderer also gives this answer,
not 503; `network.sh up` starts it.

**503 `DATABASE_UNAVAILABLE`.** The API cannot reach PostgreSQL. Run
`bash app.sh up`, then send the write again with the **same** `Idempotency-Key`: the
first request may have been saved before the connection was lost, and a new key could
write it twice.

**409 `NOT_ON_LEDGER`** when a key is repeated. `reconcile` did not find the write on
the ledger and recorded it as failed. Fabric may still have committed it afterwards.
Do not send it again until an operator has looked on the ledger and it is not there;
then use a new key. The API's log (command below) can show that it was written, but
an empty log does not prove that it was not.

**500 `OPERATOR_CHECK_NEEDED`.** `reconcile` recorded a write as failed, and Fabric
committed it afterwards. **Do not send it again:** with a new key, a second batch,
group of units, shipment, sale, recall or status change could be written.

- The ledger holds the change. For a batch, that is its ID, manufacturer, hash and
  expiry date; for each unit, its ID, batch, owner, status and hash; for a
  shipment, its two organisations, units, status and reason hash; for a sale, the
  unit's status; for a recall, its ID, batch, who asked, status and reason hashes, and
  the recall status of the batch.
- The database has the transaction as `FAILED`, with the error code
  `OPERATOR_CHECK_NEEDED` and the ledger's transaction ID. A batch has been removed
  from it, so its batch number looks free. A group of units has been removed too,
  with the verifiers of its scratch codes, and its labels are not returned: these
  units cannot be labelled. A new shipment, sale or recall request has been removed too,
  and an acceptance, rejection or cancellation was not applied, so stock still shows the
  units as before. The audit log still shows the attempt.
- The approval or rejection of a recall was not applied either: the database shows the
  recall as `OPEN`. **An approval may therefore be in force while those who hold the
  packs do not see it:** the ledger refuses to ship, accept or sell them with `RECALLED`,
  but `GET /recalls` does not list the recall for distributors and pharmacies, and
  `GET /units` shows `"recalled": false`. Tell them yourself.

No command or API repairs this. Keep the request you sent, because the batch
number and manufacture date are not on the ledger, and take both IDs from the API's
log to whoever maintains the database:
`docker logs medishield-app-api-1 2>&1 | grep 'FAILED here'`. If the log also says
`not marked`, the database still shows `NOT_ON_LEDGER` for this transaction; the
log is then right, and a repeated key gives 409 `NOT_ON_LEDGER`.

**`network.sh clean` leaves the network `medishield` behind** (`Resource is still
in use`), because the gateways are attached. Run `bash app.sh down` first.

**Docker is not reachable** (`Docker is not reachable`, or `docker: command not
found` inside Ubuntu). Start Docker Desktop, check that WSL integration is on for
Ubuntu-22.04, then close and reopen the Ubuntu window.

**Wrong or Windows Node.js** (`node was not found`, `node ... is too old`, or `a
path under /mnt/ is a Windows installation`). Use a Linux Node.js 22.22
or newer inside Ubuntu; the Windows one does not work. Do step 4 of the setup,
open a new window and check that `command -v node npm` shows no `/mnt/` path.

**Older network** (`This network was created by an older version of the project`).
Run `clean`, then `up` and `deploy`. This erases the ledger.

**Port already in use** (`port is already allocated` or `address already in
use`). Another program, often another Fabric network, holds one of the ports in
the table. Find it with `docker ps` or `sudo ss -ltnp | grep 7051`, stop it, and
run `up` again.

**Windows line endings** (`$'\r': command not found` or `set: pipefail: invalid
option name`). The scripts have CRLF endings, usually because the project was
cloned or edited from Windows. Clone it again inside `~` using Ubuntu.

**`up` gives up on a CA or a peer** after Docker was reset, or after an earlier
copy of the project ran on this computer. The saved volumes no longer match the
keys in this folder. Run `clean`, then `up`. This erases the ledger.

## The API with curl

An alternative to the pages, for scripts and for looking at single answers. The API also
describes itself at `http://127.0.0.1:8000/docs`.

### Log in

The login cookie is marked `Secure` and the API speaks plain HTTP on this
computer only, so `curl` does not send the cookie back by itself. These functions
pass it as a header from a file, which also keeps it out of the process list. Paste
them into the Ubuntu window. They are Bash, for WSL2 and Linux; they do not work in
PowerShell.

```bash
work=$(mktemp -d)   # only you can read a folder that mktemp makes
api=http://127.0.0.1:8000/api/v1
# login NAME EMAIL : asks for the password and keeps the session as NAME
login() {
  local p
  read -rsp "Password of $2: " p; echo
  printf '%s' "$p" |
    python3 -c 'import json, sys; print(json.dumps({"email": sys.argv[1], "password": sys.stdin.read()}))' "$2" |
    curl --noproxy '*' -sS -D "$work/headers.txt" -o "$work/session.json" \
      -H 'Content-Type: application/json' --data @- "$api/auth/login"
  printf 'Cookie: %s\nX-CSRF-Token: %s\n' \
    "$(sed -n 's/^set-cookie: \(medishield_session=[^;]*\).*/\1/Ip' "$work/headers.txt")" \
    "$(pick csrfToken < "$work/session.json")" > "$work/$1"
}
# ask NAME METHOD PATH [BODY] [KEY] : one request; without KEY it gets a new Idempotency-Key
ask() {
  local body=()
  [[ -z ${4-} ]] || body=(--data @-)   # from stdin, so that no body is in the process list
  printf '%s' "${4-}" |
    curl --noproxy '*' -sS -X "$2" -H @"$work/$1" -H 'Content-Type: application/json' \
      -H "Idempotency-Key: ${5:-$(cat /proc/sys/kernel/random/uuid)}" "${body[@]}" "$api$3"
}
# pick FIELD : that field of the answer it reads, or the error; "unitCodes.0" is the first of a list
pick() {
  python3 -c 'import json, sys
value = answer = json.load(sys.stdin)
try:
    for name in sys.argv[1].split("."):
        value = value[int(name)] if isinstance(value, list) else value[name]
except KeyError:
    sys.exit("{code}: {message}".format(**{"code": "no such field", "message": name} | answer))
print(value if isinstance(value, str) else json.dumps(value))' "$1"
}
login maker admin@manufacturer.medishield.example
ask maker GET /organisations; echo
```

`--noproxy` keeps the password away from a web proxy, if your shell has one set.

A token lasts 15 minutes; log in again after that. Every change needs the
`X-CSRF-Token` header, except under `/verify`, and a write to the ledger also needs a header
`Idempotency-Key` with a new UUID. When a request must be sent again, the table "Which key
to send again" under "The API" says whether with the same key or a new one.

An admin changes a password, their own included, with `PATCH /api/v1/users/{id}`. The
new one has at least 12 characters. This changes your own, without showing it on the
screen, in the shell's history or in the process list. Log in again afterwards:

```bash
user=$(ask maker GET /auth/me | pick user.id)
read -rsp 'New password: ' p; echo
ask maker PATCH "/users/$user" \
  "$(printf '%s' "$p" | python3 -c 'import json, sys; print(json.dumps({"password": sys.stdin.read()}))')"; echo
unset p
```

When you are done: `rm -rf "$work"`. That also deletes a label file you have made there.

### One pack with curl

This needs a running, seeded system and the functions `login`, `ask` and `pick` from
"Log in". Log in as the four admins. A login lasts 15 minutes.

```bash
login maker admin@manufacturer.medishield.example
login carrier admin@distributor.medishield.example
login seller admin@pharmacy.medishield.example
login regulator admin@regulator.medishield.example
```

The manufacturer adds a medicine and a batch, and makes three packs. The answer with the
labels goes to a file: it is **shown once**, so do not close the window before you
have used it, and show it to nobody.

```bash
medicine=$(ask maker POST /medicines '{"code":"WALK-1","brandName":"Example","genericName":"paracetamol","strength":"500 mg","dosageForm":"tablet"}' | pick id)
batch=$(ask maker POST /batches '{"medicineId":"'"$medicine"'","batchNo":"W-001","manufactureDate":"2026-01-01","expiryDate":"2028-01-01"}' | pick id)
key=$(cat /proc/sys/kernel/random/uuid)   # kept, to ask again if the answer is PENDING
ask maker POST "/batches/$batch/units" '{"count":3}' "$key" > "$work/labels.json"
pick status < "$work/labels.json"         # COMMITTED
units=$(pick unitCodes < "$work/labels.json")
```

If the status is `PENDING`, repeat that request with the same `"$key"` into **another**
file after `bash app.sh reconcile`, so that the labels are not overwritten.

The packs go to the distributor and on to the pharmacy. Each receiver accepts them.

```bash
shipment=$(ask maker POST /shipments '{"toMsp":"DistributorMSP","unitCodes":'"$units"'}' | pick id)
ask carrier POST "/shipments/$shipment/accept" | pick status    # ACCEPTED
shipment=$(ask carrier POST /shipments '{"toMsp":"PharmacyMSP","unitCodes":'"$units"'}' | pick id)
ask seller POST "/shipments/$shipment/accept" | pick status     # ACCEPTED
```

The pharmacy sells one pack. A second sale of it is refused. The history then has six
entries, from `REGISTERED` to `SOLD`, and `recordMatches` is `true`.

```bash
unit=$(pick unitCodes.0 < "$work/labels.json")
ask seller POST /sales '{"unitCode":"'"$unit"'"}' | pick txId
ask seller POST /sales '{"unitCode":"'"$unit"'"}' | pick txId   # ALREADY_SOLD
ask seller GET "/units/$unit/history" | python3 -m json.tool
```

A recall stops the packs that are left. It cannot be taken back, so try it only on a
batch made for it.

```bash
recall=$(ask regulator POST /recalls '{"batchId":"'"$batch"'","reason":"demonstration"}' | pick id)
ask regulator POST "/recalls/$recall/approve" | pick status     # APPROVED
other=$(pick unitCodes.1 < "$work/labels.json")
ask seller POST /sales '{"unitCode":"'"$other"'"}' | pick txId  # RECALLED
ask seller GET "/units?batch_id=$batch" | python3 -m json.tool  # "recalled": true
```

A code like `WALK-1` can be used once for each manufacturer: take another one to do
this again.
