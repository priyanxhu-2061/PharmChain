# MediShield

A university project that traces medicine packs on Hyperledger Fabric.
Design: `docs/superpowers/specs/2026-12-23-medishield-design.md`.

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
2. Install [Docker Desktop](https://www.docker.com/products/docker-desktop/).
   In Settings > Resources > WSL integration, switch on **Ubuntu-22.04**.
3. Open Ubuntu and clone the project inside your Linux home folder (`~`), not
   under `/mnt/c`:

   ```bash
   cd ~
   git clone <repository-url> medishield
   cd medishield
   ```

4. Install Node.js 22 (22.12 or newer) inside Ubuntu, for example with
   [nvm](https://github.com/nvm-sh/nvm): follow its install instructions, open a
   new window, then run `nvm install 22`. `deploy` and the tests need it.

## Daily commands

Run these in Ubuntu, from the project folder, without `sudo`.

```bash
bash network/install.sh             # once: downloads Fabric tools and images
bash network/network.sh up          # create what is missing and start
bash network/network.sh deploy      # put the contract on the network
bash network/network.sh status      # containers and ledger heights
(cd chaincode && npm ci && npm test)  # contract unit tests, no network needed
(cd e2e && npm test)                # contract tests on the running network
bash network/test/network.test.sh   # checks the network (stops and restarts parts of it)
bash network/network.sh down        # stop; all data is kept
bash network/network.sh clean       # delete ledgers, keys and passwords
```

After restarting the computer, start Docker Desktop and run `up` again. It also
starts the deployed contract. `up` waits until the orderer has elected its leader
and the peers have found each other, which took up to about half a minute here.

`up` creates `network/organizations/` (keys and certificates) and `network/.env`
(random CA passwords). Both are ignored by Git; never commit or share them.

To run `peer` commands by hand as one organisation's admin:

```bash
source network/orgs.sh
use_org regulator
peer channel getinfo -c medichannel
```

## The contract

`deploy` tests and builds `chaincode/`, then runs it as a service: one container
for each peer, named `<organisation>-medishield`. The version on the ledger is a
hash of the built code. Running `deploy` again with unchanged code changes
nothing; changed code is approved by all four organisations as the next sequence.

Three of the four organisations must endorse a change, so the network keeps
working with one peer stopped and refuses changes with two stopped.

## Measured

One run of the whole sequence from `clean` on 2026-12-23, on a cloud Linux
container with 4 CPUs (Intel Xeon, 2.10 GHz), 15 GB RAM, Ubuntu 24.04 and Docker
29.10. Not measured on WSL2. Docker images and the npm cache were already there,
so downloads are not included.

| Step | Time |
|---|---|
| `network.sh up` | 13 s (43 s in an earlier run: finding peers varies) |
| `network.sh deploy` | 35 s |
| unit tests | 2 s |
| end-to-end tests (first run, installs their packages) | 59 s |
| `network.test.sh` | 75 s |

One `docker stats --no-stream` reading at 13:18 UTC, just after that sequence,
with all 14 containers running. Memory use changes with activity and uptime.

| Containers | Memory |
|---|---|
| 4 peers | 57 to 63 MiB each |
| 4 contract services | 28 MiB each |
| orderer | 17 MiB |
| 5 certificate authorities | 9 to 11 MiB each |
| total | about 420 MiB |

## Limitations

- The link between a peer and its contract container is plain gRPC, without TLS,
  as in the official Fabric sample. The port is not published: it exists only on
  the project's private Docker network.
- While `deploy` switches to changed code, the old containers are replaced before
  the new version is committed. Contract calls fail for that time (12 to 14 s when
  measured here). If `deploy` stops with an error part-way, run it again.
- All organisations run on one computer, so this shows the rules of the
  network, not the independence of real organisations.

## Likely errors

**Docker is not reachable** (`Docker is not reachable`, or `docker: command not
found` inside Ubuntu). Start Docker Desktop, check that WSL integration is on for
Ubuntu-22.04, then close and reopen the Ubuntu window.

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
