"""Renderers for blockrap audit reports (text, markdown, json)."""
from __future__ import annotations

import json
from typing import Dict, List, Tuple

from . import __version__
from .scanner import Finding, Report
from .rules import RANK, SEVERITIES


def _groups(findings: List[Finding], min_rank: int):
    groups: Dict[Tuple[str, str, str], List[Finding]] = {}
    for f in findings:
        if RANK[f.severity] < min_rank:
            continue
        groups.setdefault((f.rule, f.severity, f.title), []).append(f)
    ordered = sorted(groups.items(), key=lambda kv: (-RANK[kv[0][1]], kv[0][0]))
    for _key, items in ordered:
        items.sort(key=lambda f: (f.path, f.line))
    return ordered


def _head(report: Report, min_severity: str) -> List[str]:
    c = report.counts()
    return [
        "blockrap audit %s   roots: %s" % (__version__, ", ".join(report.roots)),
        "files seen: %d   scanned (unique content): %d   duplicates skipped: %d"
        % (report.files_seen, report.files_scanned, report.duplicates),
        "findings: " + " | ".join("%s %d" % (s, c[s]) for s in reversed(SEVERITIES))
        + "   (listing >= %s)" % min_severity,
    ]


def render_text(report: Report, min_severity: str = "low", max_per_rule: int = 15) -> str:
    out = _head(report, min_severity) + [""]
    for (rule, sev, title), items in _groups(report.findings, RANK[min_severity]):
        out.append("[%s] %s - %s (%d)" % (sev.upper(), rule, title, len(items)))
        for f in items[:max_per_rule]:
            where = "%s:%d" % (f.path, f.line) if f.line else f.path
            out.append("    %s  %s" % (where, f.snippet) if f.snippet else "    %s" % where)
        if len(items) > max_per_rule:
            out.append("    ... %d more" % (len(items) - max_per_rule))
        out.append("")
    if report.licenses:
        out.append("licenses found:")
        for lic in report.licenses[:20]:
            out.append("    %-8s %-28s %s" % (lic["spdx"], lic["holder"][:28], lic["path"]))
        out.append("")
    if report.domains:
        out.append("hosts mentioned (top 25): " + ", ".join("%s(%d)" % kv for kv in report.domains.most_common(25)))
        out.append("")
    if report.skipped:
        out.append("skipped (%d):" % len(report.skipped))
        for s in report.skipped[:15]:
            out.append("    %s - %s" % (s["path"], s["reason"]))
    return "\n".join(out).rstrip() + "\n"


def render_markdown(report: Report, min_severity: str = "low", max_per_rule: int = 10) -> str:
    c = report.counts()
    out = ["# blockrap audit report", "",
           "- tool: blockrap audit %s" % __version__,
           "- roots: %s" % ", ".join("`%s`" % r for r in report.roots),
           "- files seen: %d, unique content scanned: %d, duplicates skipped: %d"
           % (report.files_seen, report.files_scanned, report.duplicates), "",
           "| " + " | ".join(reversed(SEVERITIES)) + " |",
           "|" + "---|" * len(SEVERITIES),
           "| " + " | ".join(str(c[s]) for s in reversed(SEVERITIES)) + " |", ""]
    for (rule, sev, title), items in _groups(report.findings, RANK[min_severity]):
        out.append("## %s `%s` - %s (%d)" % (sev.upper(), rule, title, len(items)))
        out.append("")
        for f in items[:max_per_rule]:
            where = "%s:%d" % (f.path, f.line) if f.line else f.path
            out.append("- `%s`%s" % (where, (" - `%s`" % f.snippet.replace("`", "'")) if f.snippet else ""))
        if len(items) > max_per_rule:
            out.append("- ... %d more" % (len(items) - max_per_rule))
        out.append("")
    if report.licenses:
        out += ["## Licenses found", "", "| SPDX guess | Holder | File |", "|---|---|---|"]
        for lic in report.licenses[:30]:
            out.append("| %s | %s | `%s` |" % (lic["spdx"], lic["holder"] or "-", lic["path"]))
        out.append("")
    return "\n".join(out).rstrip() + "\n"


def render_json(report: Report) -> str:
    return json.dumps(report.to_dict(), indent=2, ensure_ascii=False) + "\n"
