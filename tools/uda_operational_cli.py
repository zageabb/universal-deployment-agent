"""Operator-driven V2 installation and interrupted-transaction recovery."""
import argparse
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
from tools.uda_maintenance_evidence import read_private_json, approval
from tools.uda_release_transaction_journal import locked, private
from tools.uda_operational_release_controller import Controller
from tools.uda_production_service_isolation import UserSystemd
from tools.uda_production_health_adapter import Health
from tools.uda_production_backup_scope import scope
from tools.uda_runtime_integrity import ROOT


def review_processes(report):
    # Each finding requires an explicit operator decision, not a blanket bypass.
    findings = report["findings"]
    if not findings:
        return True
    print(json.dumps(findings, indent=2), file=sys.stderr)
    return input("Review these current process indicators; type REVIEWED to confirm no protected writes: ") == "REVIEWED"


class Operator:
    def __init__(self):
        self.confirmed = False
        self.reviewed = None
        self.accept_uninspectable = False

    def confirm(self):
        if not sys.stdin.isatty():
            raise ValueError("Interactive operator terminal required")
        self.confirmed = input(
            "Freeze manual UDA writers and SCI release publishing; confirm external application data is protected independently. Type FREEZE: "
        ) == "FREEZE"
        if not self.confirmed:
            raise ValueError("Operator maintenance declaration refused")

    def guard(self):
        return self.confirmed

    def review(self, report):
        opaque = [x for x in report["findings"] if x["indicator"] == "uninspectable"]
        if opaque and not self.accept_uninspectable:
            print(json.dumps(opaque, indent=2), file=sys.stderr)
            if input("Uninspectable same-UID processes may change during this operation. Independently verify writer freeze; accept this residual risk for this transaction only? Type ACCEPT-OPAQUE: ") != "ACCEPT-OPAQUE":
                return False
            self.accept_uninspectable = True
        concrete = [x for x in report["findings"] if x["indicator"] != "uninspectable"]
        findings = sorted((x["pid"], x["indicator"]) for x in concrete)
        if findings != self.reviewed:
            if not review_processes({"findings": concrete}):
                return False
            self.reviewed = findings
        return True


def run(args):
    home = Path.home()
    if os.getuid() == 0:
        raise ValueError("Run as the UDA owner, not root")
    roots = scope(home)
    journal = args.journal.absolute()
    private(journal)
    if any(journal.resolve().is_relative_to(p.resolve()) for p in roots.values()):
        raise ValueError("Journal must be outside protected storage")
    operator = Operator()
    config = roots["config"] / "config.json"
    health = Health(config, attempts=2)
    with locked(journal) as session:
        if args.action == "install":
            plan = read_private_json(args.plan.absolute())
            evidence = read_private_json(args.approval.absolute())
            approval(plan, evidence)
            if (journal / "transaction.json").exists():
                raise ValueError("Existing transaction; use recovery or review")
            revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
            if plan["contract"]["revision"] != revision:
                raise ValueError("Release checkout revision mismatch")
        else:
            record = session.load()
            if record["phase"] not in {"isolating", "isolated", "applying", "switching", "health", "recovering", "review"}:
                raise ValueError("No interrupted transaction eligible for recovery")
        operator.confirm()
        controller = Controller(session, args.stage.absolute() if args.stage else None,
                                home, UserSystemd(), operator.guard, operator.guard,
                                health, health, process_review=operator.review)
        if args.action == "install":
            controller.execute(plan, evidence, journal / "uda-backup.tar",
                               journal / "sci-release-backup.tar")
        else:
            controller.recover()
        phase = session.load()["phase"]
        print(json.dumps({"phase": phase, "journal": str(journal)}))
        return 0 if phase in {"accepted", "rolled_back"} and (args.action == "recover" or phase == "accepted") else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["install", "recover"])
    parser.add_argument("--journal", type=Path, required=True)
    parser.add_argument("--stage", type=Path)
    parser.add_argument("--plan", type=Path)
    parser.add_argument("--approval", type=Path)
    args = parser.parse_args()
    if args.action == "install" and not all((args.stage, args.plan, args.approval)):
        parser.error("install requires --stage, --plan and --approval")
    try:
        return run(args)
    except (Exception, KeyboardInterrupt) as exc:
        print(json.dumps({"status": "REVIEW", "error": str(exc),
                          "journal": str(args.journal)}), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
