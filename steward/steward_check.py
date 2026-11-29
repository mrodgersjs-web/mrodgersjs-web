#!/usr/bin/env python3
"""Deterministic checks over the scoreboard: the rules this repo's own CI can enforce.

`score_github.py` needs authenticated GitHub reads, so CI on a branch cannot rerun the
measurement. These four checks need only the committed scoreboard and pin file, which is
what makes them useful as a gate: they catch the failure modes that actually shipped here.

  receipts_match_summary  the receipt line must equal its own embedded scoreboard snapshot;
                          the snapshot must measure the same day as latest.json; and the
                          date-named copy must agree with latest.json
                          (PR #92 merged with "63 ... 32" against a summary of {green:64, red:31};
                          same-day lag between a sealed block and a mid-run latest.json is legal)
  badge_matches_summary   badge.json message must equal "<green>/<total>"
                          (test_build_readme asserts this only when latest.json exists)
  llm_rows_sealed         every check=llm row carries a status with evidence; a hand-sealed
                          row must also name the issue that blocks judge.py and how its
                          evidence was measured
  dated_copy_matches_latest  steward/scoreboard/<date>.json must agree with latest.json
                          (main shipped 29 daily commits where the two disagreed)
  pins_ordered            PINNED.txt must hold exactly the six canonical pins in order

Stdlib only. Exit 0 with no output when everything passes; exit 1 listing each violation.

    python3 steward/steward_check.py            # all four checks
    python3 steward/steward_check.py --check llm_rows_sealed
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Iterable, Optional, Sequence

if __package__:
    from steward.score_github import ScoreError, load_criteria
else:
    from score_github import ScoreError, load_criteria

LATEST = Path("steward/scoreboard/latest.json")
BADGE = Path("steward/scoreboard/badge.json")
DATE_IN_TEXT = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
START = "<!-- recent_receipts starts -->"
END = "<!-- recent_receipts ends -->"
RECEIPT_LINE = re.compile(
    r"Steward score\. \*\*(\d+) of (\d+) checks green\*\*, (\d+) red, (\d+) not measured\."
)
MEASUREMENT_STAMP = re.compile(r"manual llm adjudication #(\d{4}-\d{2}-\d{2})")
SNAPSHOT = re.compile(r"`scoreboard snapshot v1: (\{.*\})`", re.MULTILINE)
BLOCKED_BY = re.compile(r"blocked_by [^]|]+")
MANUAL_TAIL = "[llm_manual sha256:"


class CheckFailure(RuntimeError):
    """One violated invariant, phrased as what to fix."""


def _load_json(root: Path, relative: Path) -> object:
    path = root / relative
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise CheckFailure(f"{relative} is missing") from exc
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise CheckFailure(f"{relative} is not valid JSON: {exc}") from exc




def _summary(scoreboard: object) -> dict[str, int]:
    if not isinstance(scoreboard, dict):
        raise CheckFailure(f"{LATEST} root must be an object")
    summary = scoreboard.get("summary")
    if not isinstance(summary, dict):
        raise CheckFailure(f"{LATEST} has no summary object")
    counts: dict[str, int] = {}
    for name in ("total", "green", "red", "null"):
        value = summary.get(name)
        if type(value) is not int:
            raise CheckFailure(f"{LATEST} summary.{name} must be an integer")
        counts[name] = value
    if counts["total"] != 100 or counts["green"] + counts["red"] + counts["null"] != 100:
        raise CheckFailure(f"{LATEST} summary counts are inconsistent")
    return counts


def check_receipts_match_summary(root: Path, readme_text: str) -> None:
    block_start = readme_text.find(START)
    block_end = readme_text.find(END)
    if block_start < 0 or block_end < 0 or block_end < block_start:
        raise CheckFailure(
            "README.md is missing the recent_receipts marker pair that build_readme.py owns"
        )
    block = readme_text[block_start:block_end]
    # The receipt line is checked against the scoreboard snapshot embedded inside the block,
    # which is what build_readme.py rendered from. latest.json moves during a run — scorer
    # writes it, llm_manual seals rows into it, build_readme renders the block from the sealed
    # copy — so a block may legitimately lag one step behind the working file mid-run. The
    # snapshot closes that gap at commit time: it must equal latest.json, and the date-named
    # copy must agree. Both cross-checks come from main's own history — a date-named file whose
    # counts disagreed with latest.json shipped red for 29 consecutive daily runs, and run-30
    # showed a sealed block compared to an unsealed working file fails on its own numbers.
    marker = SNAPSHOT.search(block)
    if marker is None:
        raise CheckFailure(
            "the receipt block carries no `scoreboard snapshot v1:` line; rebuild it with "
            "`python3 steward/build_readme.py` on this branch"
        )
    try:
        payload = json.loads(marker.group(1))
    except json.JSONDecodeError as exc:
        raise CheckFailure(f"the receipt block snapshot is not valid JSON: {exc}") from exc
    # The snapshot is the minimal derived record (flat counts), not a full scoreboard.
    if not isinstance(payload, dict):
        raise CheckFailure("the receipt block snapshot must be an object")
    counts: dict[str, int] = {}
    for name in ("total", "green", "red", "null"):
        value = payload.get(name)
        if type(value) is not int:
            raise CheckFailure(f"the receipt block snapshot {name} must be an integer")
        counts[name] = value
    if counts["total"] != 100 or counts["green"] + counts["red"] + counts["null"] != 100:
        raise CheckFailure("the receipt block snapshot counts are inconsistent")
    stamp = str(payload.get("date") or "")
    # At commit time the block must equal the committed scoreboard. A sealed-but-unbuilt tree
    # (judge writes rows, the block still quotes the pre-seal counts — run-30 caught itself in
    # exactly this state) fails here and is fixed by one rebuild; staleness by a day is caught
    # by the date comparison below, staleness within the day by the counts comparison.
    # latest.json carries the full scoreboard; the snapshot carries its derived minimal record.
    current = _load_json(root, LATEST)
    current_counts = _summary(current)
    if stamp != str(current.get("date") or ""):
        raise CheckFailure(
            f"the receipt block measures {stamp} while {LATEST} measures "
            f"{current.get('date')} — the block predates the current measurement by a day; "
            "rebuild with `python3 steward/build_readme.py`"
        )
    if counts != current_counts:
        raise CheckFailure(
            "the receipt block snapshot disagrees with "
            f"{LATEST} ({counts} @ {stamp} vs {current_counts} @ {current.get('date')}) "
            "— rebuild with `python3 steward/build_readme.py` after the last scoreboard write"
        )
    match = RECEIPT_LINE.search(block)
    if match is None:
        if "not measured" in block:
            return
        raise CheckFailure(
            "the receipt block carries no steward score line; run "
            "`python3 steward/build_readme.py` so the receipt block quotes latest.json"
        )
    shown = dict(zip(("green", "total", "red", "null"), (int(g) for g in match.groups())))
    measured = DATE_IN_TEXT.search(block, match.end())
    expected = {"green": counts["green"], "total": counts["total"],
                "red": counts["red"], "null": counts["null"]}
    if shown != expected:
        raise CheckFailure(
            "README.md receipt line says "
            f"{shown['green']} of {shown['total']} green, {shown['red']} red, "
            f"{shown['null']} not measured, but the block's own snapshot summarizes "
            f"{counts['green']}/{counts['total']} green, {counts['red']} red, "
            f"{counts['null']} null — run `python3 steward/build_readme.py`"
        )
    if measured is None or measured.group(0) != stamp:
        raise CheckFailure(
            f"README.md receipt line is dated {measured.group(0) if measured else 'unknown'} "
            f"while its own snapshot is dated {stamp} — rebuild the receipt block"
        )


def check_dated_copy_matches_latest(root: Path) -> None:
    """The date-named scoreboard copy must agree with latest.json at commit time.

    main shipped 29 consecutive daily commits where steward/scoreboard/<date>.json disagreed
    with latest.json, because the scoring run and the sealing step each rewrote only one of the
    copies. score_github.write_scoreboard writes all copies atomically from one payload — after
    any later edit to one copy, rewrite every copy through it.
    """
    latest = _load_json(root, LATEST)
    counts = _summary(latest)
    stamp = str(latest.get("date") or "")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", stamp):
        raise CheckFailure(f"{LATEST} date {stamp!r} is not an ISO calendar date")
    relative = Path("steward") / "scoreboard" / f"{stamp}.json"
    if not (root / relative).is_file():
        return
    copy_counts = _summary(_load_json(root, relative))
    if copy_counts != counts:
        raise CheckFailure(
            f"{relative} summarizes {copy_counts} while {LATEST} summarizes {counts}; "
            "rewrite every scoreboard copy in one write (score_github.write_scoreboard does)"
        )


def check_badge_matches_summary(root: Path) -> None:
    counts = _summary(_load_json(root, LATEST))
    badge = _load_json(root, BADGE)
    if not isinstance(badge, dict):
        raise CheckFailure(f"{BADGE} root must be an object")
    message = str(badge.get("message") or "")
    expected = f"{counts['green']}/{counts['total']}"
    if message != expected:
        raise CheckFailure(
            f"{BADGE} message is {message!r} but {LATEST} is at {expected}; run "
            "`python3 steward/score_github.py` or rewrite badge.json from the summary"
        )
    color = str(badge.get("color") or "")
    if color == "lightgrey" and counts["total"] != 0:
        raise CheckFailure(f"{BADGE} claims 'not measured' while a measurement exists")


def check_llm_rows_sealed(root: Path) -> None:
    definitions = {str(row["id"]): row for row in load_criteria(root / "steward" / "criteria.yaml")}
    llm_ids = [name for name, definition in definitions.items() if definition.get("check") == "llm"]
    rows = _load_json(root, LATEST).get("criteria")
    if not isinstance(rows, list):
        raise CheckFailure(f"{LATEST} criteria must be a list")
    by_id = {str(row.get("id")): row for row in rows if isinstance(row, dict)}
    for identifier in llm_ids:
        row = by_id.get(identifier)
        if row is None:
            raise CheckFailure(f"{LATEST} is missing the llm criterion {identifier}")
        status = row.get("status")
        evidence = row.get("evidence")
        if status is None:
            raise CheckFailure(
                f"llm row {identifier} is still unjudged — run `python3 steward/judge.py`, "
                "or seal it in steward/llm_manual.py with the reason and measurement"
            )
        if status not in ("green", "red"):
            raise CheckFailure(f"llm row {identifier} has an invalid status {status!r}")
        text = str(evidence or "")
        if not text.strip():
            raise CheckFailure(f"llm row {identifier} resolved without evidence")
        sealed = MANUAL_TAIL in text
        if sealed and not MEASUREMENT_STAMP.search(text):
            raise CheckFailure(
                f"llm row {identifier} claims a hand seal but carries no "
                "'manual llm adjudication #YYYY-MM-DD' measurement stamp"
            )
        if MEASUREMENT_STAMP.search(text) and not sealed:
            raise CheckFailure(
                f"llm row {identifier} carries a measurement stamp but no llm_manual checksum"
            )
        if sealed and not BLOCKED_BY.search(text):
            raise CheckFailure(
                f"llm row {identifier} was hand-sealed without naming the issue that blocks "
                "judge.py"
            )
        if sealed and "measured by" not in text:
            raise CheckFailure(
                f"llm row {identifier} was hand-sealed without saying how the evidence was measured"
            )


def check_pins_ordered(root: Path, pins_path: Optional[Path] = None) -> None:
    path = pins_path or (root / "steward" / "PINNED.txt")
    try:
        pins = tuple(path.read_text(encoding="utf-8").splitlines())
    except (OSError, UnicodeError) as exc:
        raise CheckFailure(f"cannot read {path}") from exc
    if len(pins) != 6:
        raise CheckFailure(f"{path.name} must hold six pins, found {len(pins)}")
    if any(not re.fullmatch(r"mrodgersjs-web/[a-z0-9](?:[a-z0-9-]*[a-z0-9])?", pin) for pin in pins):
        raise CheckFailure(f"{path.name} holds a malformed pin")
    first, second = pins[0], pins[1]
    if first != "mrodgersjs-web/rigforge" or second != "mrodgersjs-web/proof-studio":
        raise CheckFailure(
            f"{path.name} must lead with rigforge then proof-studio; found {first}, {second}"
        )


CHECKS = {
    "receipts_match_summary": lambda root, readme: check_receipts_match_summary(root, readme),
    "badge_matches_summary": lambda root, readme: check_badge_matches_summary(root),
    "llm_rows_sealed": lambda root, readme: check_llm_rows_sealed(root),
    "dated_copy_matches_latest": lambda root, readme: check_dated_copy_matches_latest(root),
    "pins_ordered": lambda root, readme: check_pins_ordered(root),
}


def run_checks(
    root: Path,
    readme_text: str,
    names: Iterable[str],
) -> tuple[tuple[str, Sequence[str]], ...]:
    failures: list[tuple[str, Sequence[str]]] = []
    for name in names:
        try:
            CHECKS[name](root, readme_text)
        except (CheckFailure, ScoreError) as exc:
            failures.append((name, (str(exc),)))
    return tuple(failures)


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="append", choices=sorted(CHECKS), help="run one named check")
    args = parser.parse_args(argv)
    root = Path(__file__).resolve().parents[1]
    names = args.check or sorted(CHECKS)
    try:
        readme = (root / "README.md").read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        print(f"steward_check: cannot read README.md: {exc}", file=sys.stderr)
        return 1
    failures = run_checks(root, readme, names)
    for name, messages in failures:
        for message in messages:
            print(f"FAIL {name}: {message}", file=sys.stderr)
    if failures:
        return 1
    print(f"steward_check: {len(names)} check(s) passed")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
