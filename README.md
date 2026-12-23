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

## Daily commands

Run these in Ubuntu, from the project folder, without `sudo`.

```bash
bash network/install.sh             # once: downloads Fabric tools and images
bash network/network.sh up          # create what is missing and start
bash network/network.sh status      # containers and ledger heights
bash network/test/network.test.sh   # checks the network (restarts it once)
bash network/network.sh down        # stop; all data is kept
bash network/network.sh clean       # delete ledgers, keys and passwords
```

After restarting the computer, start Docker Desktop and run `up` again.

`up` creates `network/organizations/` (keys and certificates) and `network/.env`
(random CA passwords). Both are ignored by Git; never commit or share them.

To run `peer` commands by hand as one organisation's admin:

```bash
source network/orgs.sh
use_org regulator
peer channel getinfo -c medichannel
```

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
