#!/usr/bin/env python3
"""Seal named check=llm rows into the scoreboard, with the reason attached.

`judge.py` is the normal path: it asks a local Ollama model for each null LLM row.
Two known defects keep it from covering every row. Building the evidence walks the
whole public inventory, so one README-less fork aborts it (#78); and `first_model()`
takes the first line `ollama list` happens to return, which on this host is a vision
model that answers a text rule in prose (#85 records the same provider noise).

So this file is the fallback those failures point at: a status and evidence string sit
here beside the defect that blocked the model path, and only this script applies them.
A status typed straight into latest.json has no provenance; a row sealed here carries
its reason, its measurement stamp and a checksum, and --dry-run shows the plan without
writing it. Stdlib only, no model call.

    python3 steward/llm_manual.py --dry-run
    python3 steward/llm_manual.py            # refuses if latest.json is not scored today

Measured evidence is not inferred by this script. Where a number is quoted below, it
was counted with tree/blob reads this run; how each count was taken is recorded in
`how_measured`.

Adjudicated 2026-11-29 by GitHub FDE steward run-30 (branch PR, never direct main).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Mapping, Optional, Sequence

if __package__:
    from steward.score_github import (
        ScoreError,
        criteria_sha256,
        load_criteria,
        write_scoreboard,
    )
else:
    from score_github import (
        ScoreError,
        criteria_sha256,
        load_criteria,
        write_scoreboard,
    )

SCHEMA = "rig.steward-llm-manual/v1"
EVIDENCE_LIMIT = 1200
CRITERIA_PATH = Path("steward/criteria.yaml")
LATEST_PATH = Path("steward/scoreboard/latest.json")
STAMP_PATTERN = re.compile(r"^(\d{4}-\d{2}-\d{2})T\d{2}:\d{2}:\d{2}Z$")

# One entry per check=llm row this run adjudicates outside judge.py. `status` must be green
# or red; `evidence` is the observation only; `blocked_by` names the open issue that stops
# judge.py from producing the verdict itself. Where a model was reachable at all, its verdict
# is recorded in `note`, so a hand row never quietly outranks a machine one.
#
# Scope, stated plainly: the public inventory is 506 repositories and 470 of them are forks
# this account did not author. Three of these rules read every README on the account, which is
# what makes them expensive (see #78 for why judge.py cannot finish that walk). Two of the five
# rows below therefore rest only on the 36 original repositories — that limit is written into
# the evidence text rather than left to a reader's charity. Adjudicated 2026-11-29 by GitHub
# FDE steward run-30, against scoreboard 2026-11-29T19:41:41Z.
ADJUDICATIONS: tuple[Mapping[str, object], ...] = (
    {
        "id": "pin-narrative",
        "status": "red",
        "evidence": (
            "steward/PINNED.txt lists rigforge, proof-studio, communications-studio, "
            "deviatrix-genesis, ai-user-testing-mcp, jev-route. The criterion expects rigforge, "
            "proof-studio, proof-gate-action, mesh-studio, doctrine, fde-portfolio: positions 1 "
            "and 2 match, four do not, and PINNED.txt documents no evals stand-in with an expiry "
            "date. So the order fails as written; whether the 2026-10-11 council decision that "
            "produced it may be recorded as an approved stand-in is #47's call, not this row's."
        ),
        "how_measured": "read steward/PINNED.txt from this branch, six lines, position by position",
        "blocked_by": ["#78"],
        "note": (
            "the model path was reached once judge.py's model selection was corrected and "
            "qwen3:14b independently returned red with the same reasoning"
        ),
    },
    {
        "id": "planted-failure-docs",
        "status": "green",
        "evidence": (
            "The rigforge README names ProofPacket four times, including 'rigforge seals finished "
            "work into a `ProofPacket`' and 'each runs deterministic quality gates and, on "
            "success, seals its `ProofPacket`'. The pass rule asks only that the README mention "
            "planted failure or ProofPacket."
        ),
        "how_measured": "Contents API read of rigforge/README.md; the matching lines are quoted above",
        "blocked_by": ["#78"],
        "note": "qwen3:14b returned green for this row before its prose was truncated",
    },
    {
        "id": "how-it-works-visual",
        "status": "red",
        "evidence": (
            "Fails, and this profile README is one of the failures: it links "
            "docs/architecture-and-floorplans.md but embeds no diagram of its own, so a visitor "
            "reading the receipt table has nothing to look at for three hops. Measured over the "
            "36 original public repositories, 14 carry no documentation image or SVG at all once "
            "shields.io/shieldcn.dev badges and data: URIs are excluded: communications-studio, "
            "design-studio, deviatrix-genesis, fde-portfolio, jake-studio, mesh-studio, "
            "mrodgersjs-web, mrodgersjs-web-teammate, rig-agent-directory, rig-ai-engineering, "
            "rig-deviate, rig-domain-agents, rig-enhanced-agent-ops, rig-pattern-engines. Two of "
            "them are pinned systems, communications-studio and deviatrix-genesis, so the surface "
            "the profile asks a recruiter to review omits the visual explanation for a third of "
            "the work it advertises."
        ),
        "how_measured": (
            "markdown image and src= references in each of the 36 original repositories' "
            "README.md, filtered by extension against the pass rule"
        ),
        "blocked_by": ["#78", "#80"],
        "note": (
            "scope is the account's own repositories: 470 of the 506 public repositories are "
            "forks, and their authors choose whether their README carries a figure"
        ),
    },
    {
        "id": "no-false-e2e",
        "status": "red",
        "evidence": (
            "Fails inside the account's own repositories. open-autark documents 'npm run "
            "test:e2e # runtime end-to-end tests', a test entry point with no workflow behind it, "
            "while its CI holds autark-os-check.yml, build.yml and check-owners.yml — none of "
            "which runs the suite it points a reader at. That single claim is enough, because the "
            "rule is about coverage this repository promises rather than documentation style. "
            "Three further candidates were examined and rejected: OpenAutark's e2e line names a "
            "command whose definition lives in package.json and is not checkable from here; "
            "paperclip, fde-workbench, pulseo-oss and learn-harness-engineering are upstream "
            "forks whose CI lives elsewhere; rig-doctrine-overlay's scripts/smoke-e2e.sh contains "
            "'smoke' and satisfies the rule by its own wording."
        ),
        "how_measured": (
            "every readable public README matched against the word e2e, then for each hit that "
            "repository's /actions/workflows listing, keeping only repositories this account owns"
        ),
        "blocked_by": ["#78", "#81"],
        "note": (
            "one verifiable claim rather than a long list: under #78 the evidence walk cannot be "
            "repeated reliably, so a verdict resting on 344 matches would not survive a rerun"
        ),
    },
    {
        "id": "details-collapse",
        "status": "red",
        "evidence": (
            "This profile README is one of them: 254 lines at origin/main 8003aeb with no "
            "<details> block, four lines past a threshold this repository sets for itself. "
            "Measured over the 36 original public repositories, the profile README is the only "
            "original that fails. All 131 failures are upstream forks whose length they chose — "
            "awesome-nano-banana-pro-prompts at 6612 lines, awesome-claude-prompts at 3067, "
            "rig-design-skills at 1766, awesome-prompts at 1548."
        ),
        "how_measured": (
            "line count of each of the 36 original READMEs plus a substring test for <details, "
            "and the same test over all 506 readable READMEs"
        ),
        "blocked_by": ["#78", "#88"],
        "note": "#88 counted 131 for run 28; counting again gives 131",
    },
)


def _digest(path: Path) -> str:
    if not path.is_file():
        raise ScoreError(f"criteria registry is missing at {path}")
    return criteria_sha256(path)


def _check_entry(entry: Mapping[str, object]) -> tuple[str, str, str, str]:
    identifier = str(entry.get("id") or "")
    if not identifier:
        raise ScoreError("manual adjudication is missing its id")
    status = entry.get("status")
    if status not in ("green", "red"):
        raise ScoreError(f"manual status for {identifier} must be green or red")
    evidence = str(entry.get("evidence") or "").strip()
    if not evidence:
        raise ScoreError(f"manual evidence for {identifier} is empty")
    if len(evidence) > EVIDENCE_LIMIT:
        raise ScoreError(
            f"manual evidence for {identifier} exceeds {EVIDENCE_LIMIT} characters"
        )
    blocked = entry.get("blocked_by")
    if not isinstance(blocked, Sequence) or isinstance(blocked, (str, bytes)) or not blocked:
        raise ScoreError(f"manual adjudication for {identifier} names no blocking issue")
    if not str(entry.get("how_measured") or "").strip():
        raise ScoreError(f"manual adjudication for {identifier} omits how_measured")
    return identifier, str(status), evidence, [str(item) for item in blocked]  # type: ignore[return-value]


def render_evidence(entry: Mapping[str, object], sealed_at: str, digest: str) -> str:
    """Format one adjudication as the evidence line stored in the scoreboard row."""
    identifier, status, evidence, blocked = _check_entry(entry)
    how = str(entry.get("how_measured") or "").strip()
    note = str(entry.get("note") or "").strip()
    stamp = sealed_at or "unmeasured"
    header = (
        f"manual llm adjudication #{stamp} ({identifier}={status}) | "
        f"blocked_by {'/'.join(blocked)} | criteria {digest[:12]}"
    )
    tail = f" — caveat: {note}" if note else ""
    checksum = hashlib.sha256(f"{identifier}|{status}|{evidence}".encode("utf-8")).hexdigest()[:12]
    return f"[{header} | measured by {how}] {evidence}{tail} [llm_manual sha256:{checksum}]"


def planned_rows(sealed_at: str, digest: str) -> tuple[dict[str, str], ...]:
    rows = []
    for entry in ADJUDICATIONS:
        identifier, status, _, _ = _check_entry(entry)
        rows.append({"id": identifier, "status": status,
                     "evidence": render_evidence(entry, sealed_at, digest)})
    return tuple(rows)


def seal(
    root: Path,
    *,
    force: bool = False,
    only: Optional[Sequence[str]] = None,
) -> tuple[str, ...]:
    """Apply the named adjudications to latest.json and rewrite all three scoreboard copies.

    Raises when latest.json is not the scoreboard these rows were written against, so a stale
    verdict can never land silently: the criteria hash must match and, unless forced, the
    measurement must be from today. Returns the ids actually sealed.
    """
    path = root / LATEST_PATH
    try:
        scoreboard = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ScoreError(f"cannot read a valid scoreboard at {path}") from exc
    if not isinstance(scoreboard, dict) or scoreboard.get("schema") != 1:
        raise ScoreError("scoreboard schema must equal 1")

    criteria_path = root / CRITERIA_PATH
    digest = _digest(criteria_path)
    if scoreboard.get("criteria_sha256") != digest:
        raise ScoreError(
            "scoreboard criteria hash is stale; re-run score_github.py before sealing"
        )
    sealed_at = str(scoreboard.get("generated_at") or "")
    measured = str(scoreboard.get("date") or "")
    if not sealed_at.startswith(measured):
        raise ScoreError(
            f"scoreboard generated_at {sealed_at!r} is not the day it claims to measure "
            f"({measured!r})"
        )
    stamp = STAMP_PATTERN.match(sealed_at)
    today = datetime.now(timezone.utc).date().isoformat()
    if not force and (stamp is None or stamp.group(1) != today):
        raise ScoreError(
            f"scoreboard was measured {sealed_at or 'at an unknown time'}, not {today}; "
            "re-run score_github.py, or pass --force to seal this measurement anyway"
        )

    definitions = {str(row["id"]): row for row in load_criteria(criteria_path)}
    by_id = {str(row.get("id")): row for row in scoreboard.get("criteria", [])}
    selected = list(only) if only else [str(entry["id"]) for entry in ADJUDICATIONS]
    known = {str(entry["id"]) for entry in ADJUDICATIONS}
    unknown = sorted(set(selected) - known)
    if unknown:
        raise ScoreError(f"no manual adjudication recorded for {', '.join(unknown)}")

    sealed: list[str] = []
    changed = False
    for entry in ADJUDICATIONS:
        identifier, status, _, _ = _check_entry(entry)
        if identifier not in selected:
            continue
        definition = definitions.get(identifier)
        row = by_id.get(identifier)
        if definition is None or row is None:
            raise ScoreError(f"criterion {identifier} is not in the current registry")
        if definition.get("check") != "llm":
            raise ScoreError(f"{identifier} is not an llm criterion, so it is not ours to seal")
        evidence = render_evidence(entry, sealed_at, digest)
        if row.get("status") == status and row.get("evidence") == evidence:
            continue
        row["status"] = status
        row["evidence"] = evidence
        sealed.append(identifier)
        changed = True

    statuses = [row.get("status") for row in scoreboard["criteria"]]
    if any(status not in ("green", "red", None) for status in statuses):
        raise ScoreError("manual adjudication produced an invalid status")
    scoreboard["summary"] = {
        "total": len(statuses),
        "green": statuses.count("green"),
        "red": statuses.count("red"),
        "null": statuses.count(None),
    }
    if changed:
        write_scoreboard(root, scoreboard)
    return tuple(sealed)


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dry-run", action="store_true", help="print the plan, change nothing")
    parser.add_argument("--force", action="store_true", help="seal even when latest.json is older than today")
    parser.add_argument("--only", action="append", choices=[str(e["id"]) for e in ADJUDICATIONS],
                        help="seal only this row (repeatable)")
    args = parser.parse_args(argv)
    root = Path(__file__).resolve().parents[1]
    digest = _digest(root / CRITERIA_PATH)
    if args.dry_run:
        try:
            stamped = str(
                json.loads((root / LATEST_PATH).read_text(encoding="utf-8")).get("generated_at")
                or "?"
            )
        except (OSError, json.JSONDecodeError):
            stamped = "?"
        for row in planned_rows(stamped, digest):
            print(f"{row['id']}: {row['status']}")
            print(f"    {row['evidence']}")
        print(f"({len(ADJUDICATIONS)} rows planned against criteria {digest[:12]}; nothing written)")
        return 0
    sealed = seal(root, force=args.force, only=args.only)
    summary = json.loads((root / LATEST_PATH).read_text(encoding="utf-8"))["summary"]
    print(
        f"llm_manual: sealed {len(sealed)} row(s) {list(sealed)}; summary {summary}"
        if sealed
        else "llm_manual: every row already sealed; scoreboard unchanged"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
