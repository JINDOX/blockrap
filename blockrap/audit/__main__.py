"""Command line entry point: python -m blockrap.audit PATH [PATH ...]"""
from __future__ import annotations

import argparse
import sys
from typing import List, Optional

from . import __version__
from .report import render_json, render_markdown, render_text
from .rules import RANK, RULES, SEVERITIES, SPECIAL_RULES
from .scanner import Scanner, load_deny_file


def _list_rules() -> str:
    rows = ["%-22s %-10s %s" % (r.id, r.severity if isinstance(r.severity, str) else "/".join(sorted(set(r.severity.values()), key=lambda s: RANK[s])), r.title) for r in RULES]
    rows += ["%-22s %-10s %s" % (rid, sev, title) for rid, (sev, title) in SPECIAL_RULES.items()]
    return "\n".join(rows)


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="blockrap audit",
        description="Static safety and privacy scanner for AI skills, plugins, datapacks and zip archives. "
        "It never executes, imports or installs what it scans.",
    )
    ap.add_argument("paths", nargs="*", help="directories, files or .zip/.skill archives")
    ap.add_argument("--format", choices=("text", "markdown", "json"), default="text")
    ap.add_argument("--min-severity", choices=SEVERITIES, default="low", help="lowest severity to list (default: low)")
    ap.add_argument("--fail-on", choices=SEVERITIES, default="high", help="exit 1 if a finding at/above this exists (default: high)")
    ap.add_argument("--deny-term", action="append", default=[], metavar="TERM",
                    help="private word that must not appear (your name, city, handle...). Repeatable. Hits are masked in output.")
    ap.add_argument("--deny-word", action="append", default=[], metavar="WORD",
                    help="like --deny-term but matches whole words only (good for short words such as 'cat')")
    ap.add_argument("--deny-file", metavar="FILE",
                    help="text file with one private term per line ('w:' prefix = whole word, '#' = comment). "
                    "Keep this file out of git.")
    ap.add_argument("--exclude", action="append", default=[], metavar="GLOB", help="skip paths matching this glob (repeatable)")
    ap.add_argument("--max-per-rule", type=int, default=15)
    ap.add_argument("-o", "--output", help="write the report to this file instead of stdout")
    ap.add_argument("--list-rules", action="store_true", help="print the rule table and exit")
    ap.add_argument("--version", action="version", version="blockrap audit " + __version__)
    return ap


def main(argv: Optional[List[str]] = None) -> int:
    ap = build_parser()
    args = ap.parse_args(argv)

    if args.list_rules:
        print(_list_rules())
        return 0
    if not args.paths:
        ap.error("give at least one path (or --list-rules)")

    terms, words = list(args.deny_term), list(args.deny_word)
    if args.deny_file:
        try:
            file_terms, file_words = load_deny_file(args.deny_file)
        except (OSError, UnicodeDecodeError) as exc:
            ap.error("cannot read --deny-file: %s" % exc)
        terms += file_terms
        words += file_words
    report = Scanner(deny_terms=terms, excludes=args.exclude, deny_words=words).scan(args.paths)
    if args.format == "json":
        text = render_json(report)
    elif args.format == "markdown":
        text = render_markdown(report, args.min_severity, args.max_per_rule)
    else:
        text = render_text(report, args.min_severity, args.max_per_rule)

    if args.output:
        with open(args.output, "w", encoding="utf-8") as fh:
            fh.write(text)
    else:
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
        except Exception:  # noqa: BLE001
            pass
        sys.stdout.write(text)
    return 1 if report.worst_rank() >= RANK[args.fail_on] else 0


if __name__ == "__main__":
    sys.exit(main())
