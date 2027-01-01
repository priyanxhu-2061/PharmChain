"""For measure.py: what this computer, Docker, Fabric, PostgreSQL and Git know. Everything here only
reads."""

import os
import platform
import re
import subprocess
from pathlib import Path

import measure_tables as tables

from app.detection import forest

ROOT = Path(__file__).parents[1]
ORGS = {
    "regulator": "RegulatorMSP",
    "manufacturer": "ManufacturerMSP",
    "distributor": "DistributorMSP",
    "pharmacy": "PharmacyMSP",
}
# Where a run adds rows, by its plan.
TABLES = (
    "medicines", "medicine_batches", "unit_groups", "medicine_units", "scratch_verifiers",
    "shipments", "shipment_items", "sales", "redemptions", "scan_records",
    "blockchain_transactions", "audit_logs", "suspicious_activities",
)  # fmt: skip


class Stop(tables.Refused):
    """Ends the program. Its text is ours alone, so that it can be printed and stored."""


def block_settings() -> dict:
    """The network was made with this file, and nothing in the project changes it afterwards."""
    said = (ROOT / "network" / "configtx" / "configtx.yaml").read_text(encoding="utf-8")
    seconds = re.search(r"^\s*BatchTimeout: ([0-9.]+)s\s*$", said, re.M)
    count = re.search(r"^\s*MaxMessageCount: ([0-9]+)\s*$", said, re.M)
    if not seconds or not count:
        raise Stop("The block settings are not in network/configtx/configtx.yaml.")
    return {"seconds": float(seconds[1]), "transactions": int(count[1])}


class Machine:
    """Only reads. The output of a command is used, and never printed."""

    SERVICES = ("api", "web", "db", *(f"gateway-{org}" for org in ORGS))

    def say(self, *arguments: str) -> str:
        try:
            done = subprocess.run(
                arguments,
                capture_output=True,
                text=True,
                timeout=60,
                check=True,
                cwd=ROOT,
                # So that Ctrl-C reaches this program only, and no reading is cut off by it.
                start_new_session=True,
            )
        except (OSError, subprocess.SubprocessError):
            raise Stop(f"A command of {arguments[0]} failed.") from None
        return done.stdout.strip()

    def container(self, service: str) -> str:
        project = "label=com.docker.compose.project=medishield-app"
        named = f"label=com.docker.compose.service={service}"
        return self.say("docker", "ps", "-q", "--filter", project, "--filter", named)

    def sql(self, statement: str) -> str:
        read_only = "PGOPTIONS=-c default_transaction_read_only=on"
        psql = ("psql", "-U", "medishield", "-d", "medishield", "-qtAX", "-v", "ON_ERROR_STOP=1")
        db = self.container("db")
        return self.say("docker", "exec", "-e", read_only, db, *psql, "-c", statement)

    def unhealthy(self) -> list[str]:
        problems = []
        for service in self.SERVICES:
            container = self.container(service)
            state = container and self.say(
                "docker", "inspect", "-f", "{{.State.Health.Status}}", container
            )
            if state != "healthy":
                problems.append(f"{service} is not healthy")
        if len(self.heights()) != len(ORGS):
            problems.append("not every peer tells the height of its ledger")
        if not problems and not self.same_detection():
            problems.append("the running API judges packs with other code than this folder has")
        return problems

    def same_detection(self) -> bool:
        """The plan was checked with the judge of this folder, so the API must have the same."""
        names = sorted(each.name for each in forest.MODEL.parent.iterdir() if each.is_file())
        there = self.say(
            "docker", "exec", "-w", "/app/app/detection", self.container("api"), "sha256sum", *names
        )
        here = subprocess.run(
            ["sha256sum", *names], capture_output=True, text=True, cwd=forest.MODEL.parent
        )
        return there == here.stdout.strip()

    def heights(self) -> dict[str, int]:
        script = (
            'source network/orgs.sh; for org in "${ORGS[@]}"; do use_org "$org"; '
            'echo "$org $(peer channel getinfo -c "$CHANNEL" 2>/dev/null)"; done'
        )
        found = re.findall(r'^(\w+) .*"height":(\d+)', self.say("bash", "-c", script), re.M)
        return {org: int(height) for org, height in found}

    def rows(self) -> dict[str, int]:
        counts = " UNION ALL ".join(f"SELECT '{name}', count(*) FROM {name}" for name in TABLES)
        found = dict(line.split("|") for line in self.sql(counts).splitlines())
        return {name: int(found[name]) for name in TABLES}

    def outcomes(self) -> dict[str, int]:
        """Writes that are on the ledger, and writes of which the application does not know it."""
        counts = " UNION ALL ".join(
            f"SELECT '{status}', count(*) FROM blockchain_transactions WHERE status = '{status}'"
            for status in ("COMMITTED", "PENDING")
        )
        found = dict(line.split("|") for line in self.sql(counts).splitlines())
        return {status: int(count) for status, count in found.items()}

    def not_judged(self, since: str) -> int:
        """Checks that were answered without the pack being judged. The API only logs it."""
        api = self.container("api")
        try:
            log = subprocess.run(
                ["docker", "logs", "--since", since, api], capture_output=True, text=True,
                timeout=60, check=True, start_new_session=True,
            )  # fmt: skip
        except (OSError, subprocess.SubprocessError):
            raise Stop("The log of the API could not be read.") from None
        return (log.stdout + log.stderr).count("a pack was not judged")

    def computer(self) -> dict:
        def value(file: str, name: str) -> str | None:
            found = re.search(rf"^{name}\s*:\s*(.+)$", Path(file).read_text(), re.M)
            return found and found[1].strip()

        kilobytes = value("/proc/meminfo", "MemTotal").split()[0]
        return {
            "processor": value("/proc/cpuinfo", "model name") or platform.machine(),
            "processors": os.cpu_count(),
            "memory_gib": round(int(kilobytes) / 1024**2, 1),
            "kernel": platform.release(),
        }

    def versions(self) -> dict:
        peer = self.say(
            "docker", "inspect", "-f", "{{.Config.Image}}", "peer0.regulator.medishield.example"
        )
        asked = "import platform; print(platform.python_version())"
        return {
            "docker": self.say("docker", "version", "--format", "{{.Server.Version}}"),
            "fabric": peer.rpartition(":")[2],
            "postgresql": self.sql("SHOW server_version"),
            "python_api": self.say(
                "docker", "exec", self.container("api"), "python", "-c", asked
            ),
        }  # fmt: skip

    def commit(self) -> tuple[str, bool]:
        changed = self.say("git", "status", "--porcelain", "--", ".", ":!results/performance")
        return self.say("git", "rev-parse", "HEAD"), bool(changed)
