# MediShield

A university project that traces medicine packs on Hyperledger Fabric.
Design: `docs/superpowers/specs/2026-12-23-medishield-design.md`.

| | |
|---|---|
| **Implemented** | The Fabric network and contract (Phase 2). Four gateways, the HTTP API with login and users, PostgreSQL, organisation approval and suspension, medicines and batches (Phase 3). Registering units and returning their signed labels (Phase 4, in progress): the code is there and tested against a stand-in gateway, but it answers `NO_LABEL_KEY` until a later step of this phase installs the manufacturer's label key. Shipping units, accepting, rejecting or cancelling a shipment, recording a sale, stock, and the ledger history of a unit (Phase 4): tested against a stand-in gateway only, because no unit can be registered on the running system yet. Requesting, approving and rejecting the recall of a batch (Phase 4): tested against a stand-in gateway; on the running system, only requesting and rejecting one. |
| **Proposed, not implemented** | Dashboards (the rest of Phase 4), consumer checks (Phase 5), clone detection (Phase 6) and its evaluation (Phase 7). There is no web page yet: the API is used with `curl` or its `/docs` page. |
| **Future** | Outside the current plan, for example one API and database for each organisation, TLS between all services and more than one orderer. |

What the ledger can show is whether a record still matches what was written,
and which organisation wrote it. It cannot show that a physical medicine
is genuine or safe.

**Not yet run on Windows or WSL2.** Everything below was run on Linux only.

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

4. Install Node.js 22 (22.13 or newer) inside Ubuntu, for example with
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

The API, its database and the four gateways run on top of the network, in their
own Compose file, `compose.yaml`. Use `app.sh`, not `docker compose`, and no
`sudo`.

```bash
bash network/network.sh up && bash network/network.sh deploy   # first
bash app.sh up          # build, create keys and passwords, update the database, start
bash app.sh up --no-build  # the same with the images already built, without building
bash app.sh seed        # once: the four organisations and their admins
bash app.sh reconcile   # settle writes whose outcome nobody learned
bash app.sh test        # backend tests, on a throwaway database
bash test/app.test.sh   # checks the running system; needs up and seed
bash app.sh down        # stop and remove the containers; the database is kept
bash app.sh clean       # delete the containers and the database; asks first
```

`up` returns when every container is healthy. It creates what is missing in
`secrets/` (mode 600, ignored by Git) and never replaces what is there: the key
pair for user tokens, the password of the database's owner, the password of the
role that the API uses, and the pepper for scratch codes. Keep these files with the
database: without `secrets/db-password` an existing database cannot be updated, and
without the original `secrets/pepper` the API does not start and no scratch code
already printed can be checked.

`up` builds the images first, and a build may need the internet. Where there is
none, for example at a demonstration venue, run a normal `bash app.sh up` with
internet beforehand, then start with `bash app.sh up --no-build`. It builds and
downloads nothing, and fails with the name of any image that is missing. It starts
the images as they are, so later changes to the code are not in them. It has not
been tried on a computer that was disconnected.

`test/app.test.sh` stops the manufacturer's gateway for a short time, and suspends
the distributor and approves it again. It leaves behind three deactivated users,
one medicine, two batches and one rejected recall, in the database and on the ledger.

On a network that inspects HTTPS, the image build cannot verify the download
servers. Give it that network's certificate file, without turning verification
off:

```bash
BUILD_CA_CERT=/path/to/certificate.crt bash app.sh up
```

### First login

`seed` creates `admin@<organisation>.medishield.example` for `regulator`,
`manufacturer`, `distributor` and `pharmacy`, and prints their passwords **once**.
Write them down. There is no command that shows or resets one, and a second `seed`
changes nothing. Only `clean` starts again. It deletes the database (every user,
medicine, batch and audit entry) and keeps the ledger and `secrets/`, so batches
registered before then stay on the ledger without a database record.

The login cookie is marked `Secure` and the API speaks plain HTTP on this
computer only, so `curl` does not send the cookie back by itself. Pass it as a
header from a file, which also keeps it out of the process list:

```bash
work=$(mktemp -d)   # only you can read a folder that mktemp makes
read -rsp 'Password: ' p; echo
printf '{"email":"admin@manufacturer.medishield.example","password":"%s"}' "$p" |
  curl --noproxy '*' -sS -D "$work/headers.txt" -o "$work/session.json" \
    -H 'Content-Type: application/json' --data @- http://127.0.0.1:8000/api/v1/auth/login
unset p
printf 'Cookie: %s\nX-CSRF-Token: %s\n' \
  "$(sed -n 's/^set-cookie: \(medishield_session=[^;]*\).*/\1/Ip' "$work/headers.txt")" \
  "$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["csrfToken"])' "$work/session.json")" \
  > "$work/session.txt"
curl --noproxy '*' -sS -H @"$work/session.txt" http://127.0.0.1:8000/api/v1/organisations
```

`--noproxy` keeps the password away from a web proxy, if your shell has one set.

A token lasts 15 minutes; log in again after that. Every change needs the
`X-CSRF-Token` header, and a write to the ledger also needs a header
`Idempotency-Key` with a new UUID. Send the same key again only when no answer
arrived, after a 202, or after a 503 `DATABASE_UNAVAILABLE`: the API then does not
send the write a second time. After any other error answer, use a new key, because a
recorded failure is repeated for every later request with its key. Two errors are
exceptions, `OPERATOR_CHECK_NEEDED` and `NOT_ON_LEDGER`: do not send that write again
before you have read "Likely errors". An admin
changes a password, their own included, with `PATCH /api/v1/users/{id}` and
`{"password": "at least 12 characters"}`; their ID is in the answer to
`/api/v1/auth/me`. When you are done: `rm -rf "$work"`.

| Path under `/api/v1` | Who |
|---|---|
| `POST /auth/login`, `POST /auth/logout`, `GET /auth/me` | anyone; signed in |
| `GET, POST /users`, `PATCH /users/{id}` | an admin, for their own organisation |
| `GET /organisations`; `POST /organisations/{id}/approve` or `/suspend` | everyone signed in; the regulator |
| `GET, POST /medicines` | everyone reads; a manufacturer adds |
| `GET, POST /batches`, `GET /batches/{id}` | a manufacturer, its own |
| `POST /batches/{id}/units` with `{"count": 1 to 100}` | a manufacturer, its own |
| `POST /shipments` with `{"toMsp": "...", "unitCodes": [1 to 100], "note": optional}` | a manufacturer or distributor, from its own stock |
| `POST /shipments/{id}/accept`; `/reject` with `{"reason": "1 to 500 characters"}` | the receiver |
| `POST /shipments/{id}/cancel` with `{"reason": "..."}` | the sender |
| `GET /shipments?direction=in\|out&status=OPEN`, `GET /shipments/{id}` | sender and receiver; the regulator all |
| `POST /sales` with `{"unitCode": "..."}`, `GET /sales` | a pharmacy, its own stock and sales |
| `GET /units?batch_id=...&status=SOLD` | a manufacturer, distributor or pharmacy its own stock; the regulator all |
| `GET /units/{code}/history` | who holds the unit; the regulator |
| `POST /recalls` with `{"batchId": "...", "reason": "1 to 500 characters"}` | the batch's manufacturer; the regulator |
| `POST /recalls/{id}/approve` (no body); `/reject` with `{"reason": "..."}` | the regulator |
| `GET /recalls`, `GET /recalls/{id}` | the regulator all; a manufacturer those of its batches; a distributor or pharmacy approved ones |
| `GET /health` | anyone |

The manufacturer's label key is installed by a later step of this phase. Until then
`POST /batches/{id}/units` answers 409 `NO_LABEL_KEY` and records nothing. With the
key, this applies:

- The answer holds the labels with their scratch codes, **this one time only**: the
  codes are stored nowhere. A repeated key gives the same units with
  `"labels": null` and a `message` that says so.
- Labels from a 202 (`PENDING`) are provisional. Keep them, but use them only once
  the same key reports `COMMITTED` (see "Likely errors"). If it reports an error
  instead, destroy them.
- Units whose labels were lost stay registered and in the manufacturer's stock, and
  cannot be labelled later. Make new units.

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
| `REDEEMED` | its scratch code was used; no route does this yet |

`GET /units` answers from the API's copies, so it works while the ledger does not.
Each row names the owner (`ownerMsp`), since the regulator sees every organisation's.
`status` takes one of the states above, and `limit` and `offset` page the list,
which is ordered by unit code. `"pending": true` means that a write about the unit
is not settled; `syncedAt` is when its status last followed a committed change, and
is empty until the unit is on the ledger. Each row also has `batchId`, and
`recalled`, which is `true` once an approval of a recall of that batch is settled.
It says nothing of a recall that is only requested.

To request a recall, a manufacturer takes the batch's ID from `GET /batches`. The
regulator, who may not read that list, takes `batchId` from `GET /units`, so a batch
without units is not listed for the regulator.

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
with a read-only file system. The gateways and the API run as your own user,
PostgreSQL as its `postgres` user.

| Container | Files and secrets it gets | Networks |
|---|---|---|
| `gateway-<organisation>` (4) | that organisation's TLS CA certificate, gateway certificate and private key; the token's public key | `medishield` (Fabric), `medishield-app` |
| `api` | the token's private key; the pepper; the password of the database role `medishield_app`. No Fabric identity | `medishield-app`, `medishield-web` |
| `migrate` (runs during `up`, then removed) | both database passwords | `medishield-app` |
| `db` | the database volume; the owner's password only on its very first start | `medishield-app` |
| `db-test` (only for `app.sh test`) | nothing secret: data in memory, no password | its own; port 5433 on `127.0.0.1` |

The role `medishield_app`, used by the API, `seed` and `reconcile`, reads and
writes rows. It cannot create, alter or drop tables, and can only add to and read
the audit log. `medishield-app` has no way in or out of the computer.
`medishield-web` exists only so that port 8000 can be published on `127.0.0.1`.
Address translation and outside name lookups are off there. That stops
connections to other computers, not every outgoing packet: a packet can still
leave, with a private address that no reply finds.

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

## Limitations

Application:

- The regulator can request a recall and approve it alone. The two steps only stop
  a manufacturer from putting a recall in force by itself.
- **The API holds the key that signs user tokens.** If the API were taken over,
  it could act as any organisation (design section 4.1).
- **A gateway receives the user's whole session token**, with its `csrf` claim,
  and can reach the API. A compromised gateway could therefore act as a user of
  its own organisation whose request it handled, for up to 15 minutes. With an
  admin's token it could create a lasting admin. A separate token for gateways is
  a future improvement.
- Only the history of a unit compares a stored record with the ledger. After a
  direct edit in PostgreSQL, `GET /batches` still shows `COMMITTED` and
  `GET /units` shows the edited values. A batch without units, and the copies of
  owner and status, are compared by no API or command.
- A gateway accepts a token until it expires, at most 15 minutes, even after the
  user was logged out, deactivated, demoted or given a new password. The API
  itself refuses a deactivated user or an old password at once.
- A user who is reactivated within 15 minutes can use an old token again, unless
  a new password is set.
- Creating a user tells an admin whether that email already exists in another
  organisation.
- Failed logins are counted in the API's memory, so a restart forgets them. The
  API sees every program on this computer as one address, so five wrong passwords
  for an email block that email for everyone for up to 15 minutes.
- Traffic between the browser, API, gateways and database is plain HTTP or
  unencrypted PostgreSQL, on one computer. The API is not meant to be reachable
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
- The database is not encrypted and has no backup.
- `network.sh clean` erases the ledger but not the database, so the two then
  disagree. Run `app.sh clean` too.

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

**`up` fails with a message about `start_interval`.** Docker Engine is older than
25. Update Docker Desktop.

**`The database exists, but .../db-password is missing`**, or the migration fails
with `password authentication failed`. The files in `secrets/` do not belong to
this database. Restore them, or run `app.sh clean`, which deletes the database.

**The very first `up` was interrupted**, and now `db` is unhealthy or the
migration fails (`no pg_hba.conf entry` or `database "medishield" does not
exist`). PostgreSQL stopped while creating the
database, but already counts it as created. There is nothing in it yet: run
`bash app.sh clean`, then `up`.

**Port 8000 or 5433 is taken** (`port is already allocated`). Stop the program
that holds it (`sudo ss -ltnp | grep -E ':(8000|5433) '`).

**`missing or invalid settings: PEPPER_PATH (not the pepper of this database)`** in the
API's log, or 500 `WRONG_PEPPER`. `secrets/pepper` is not the file that this database
was used with. Restore the original and run `bash app.sh up`.

**409 `BATCH_NOT_READY`** when registering units. The batch itself is still `PENDING`:
wait five minutes and run `bash app.sh reconcile`.

**409 `CHANGE_PENDING`** on a write. An earlier change to one of the units, or to
the batch, is not settled: another request is still waiting for the ledger, or an
answer was lost. Nothing was recorded, so the same key can be used again. Wait, and
if it stays, run `bash app.sh reconcile` after five minutes.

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
sign labels with, which is so until a later step of this phase. Nothing was recorded.

**`uv is missing`** or `The test database is not running`. Install uv (step 5),
and use `bash app.sh test`, which starts the test database.

**429 `TOO_MANY_ATTEMPTS`** at login. Wait the seconds in the `Retry-After` header.

**503 `LEDGER_UNAVAILABLE`** on a write, with login and reading still working. The
gateway or peer of your organisation is not running, or two peers of other
organisations are stopped: three of the four organisations must endorse. Check
`network.sh status`; `network.sh up` starts a peer, `app.sh up` a gateway. Then
send the write again with a new `Idempotency-Key`.

**202 with `"status": "PENDING"`.** The outcome is not known yet. Wait five
minutes and run `bash app.sh reconcile`. A stopped orderer also gives this answer,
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
group of units, shipment, sale or status change would be written.

- The ledger holds the change. For a batch, that is its ID, manufacturer, hash and
  expiry date; for each unit, its ID, batch, owner, status and hash; for a
  shipment, its two organisations, units, status and reason hash; for a sale, the
  unit's status.
- The database has the transaction as `FAILED`, with the error code
  `OPERATOR_CHECK_NEEDED` and the ledger's transaction ID. A batch has been removed
  from it, so its batch number looks free. A group of units has been removed too,
  with the verifiers of its scratch codes, and its labels are not returned: these
  units cannot be labelled. A new shipment or sale has been removed too, and an
  acceptance, rejection or cancellation was not applied, so stock still shows the
  units as before. The audit log still shows the attempt.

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
path under /mnt/ is a Windows installation`). Use a Linux Node.js 22.13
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
