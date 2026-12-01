"""Scanning engine for blockrap audit.

Reads directories, single files and zip/.skill archives. Never extracts, imports
or executes anything: archive members are read in memory with strict limits.
"""
from __future__ import annotations

import bisect
import dataclasses
import fnmatch
import hashlib
import json
import os
import re
import stat
import struct
import unicodedata
import zipfile
from collections import Counter
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

from .rules import RANK, RULES, SEVERITIES, kind_of

MAX_TEXT_BYTES = 1_500_000
MAX_FILE_BYTES = 60 * 1024 * 1024
MAX_ZIP_ENTRIES = 20_000
MAX_ZIP_TOTAL = 400 * 1024 * 1024
MAX_ZIP_RATIO = 1000
MAX_PER_RULE_PER_FILE = 12
LONG_LINE = 4000

_EXEC_MAGIC = (
    (b"\x7fELF", "ELF"),
    (b"\xcf\xfa\xed\xfe", "Mach-O"),
    (b"\xfe\xed\xfa\xcf", "Mach-O"),
    (b"\xca\xfe\xba\xbe", "Java class or Mach-O fat binary"),
)
_ARCHIVE_MAGIC = (
    (b"PK\x03\x04", "zip/jar"),
    (b"\x1f\x8b", "gzip"),
    (b"7z\xbc\xaf\x27\x1c", "7z"),
    (b"Rar!", "rar"),
)
_EXEC_EXT = frozenset({".exe", ".dll", ".so", ".dylib", ".msi", ".scr", ".vbs", ".apk"})
_CRED_FILE = re.compile(
    r"(?:^|/)(?:\.env(?:\.(?!example|sample|template)[\w.-]+)?|id_(?:rsa|ed25519|ecdsa)"
    r"|[^/]+\.(?:pem|p12|pfx|jks|keystore|kdbx)|\.npmrc|\.pypirc|\.netrc|\.git-credentials"
    r"|credentials\.json|service[-_]account[^/]*\.json)$",
    re.I,
)
_DOMAIN = re.compile(r"https?://([A-Za-z0-9][A-Za-z0-9.-]*\.[A-Za-z]{2,})(?::\d+)?")
_LICENSE_NAME = re.compile(r"^(?:licen[sc]e|copying|unlicense|notice)(?:[._-].*)?$", re.I)
_SHELLY = re.compile(r"(?i)\b(?:curl|wget|powershell|bash|sh\s+-c|node\s+-e|eval|nc|ncat)\b|https?://")
_GHA_UNTRUSTED = re.compile(
    r"\$\{\{\s*github\.(?:event\.(?:issue|pull_request|comment|review|review_comment|discussion|head_commit|commits)"
    r"[\w.\[\]*-]*\.(?:title|body|name|label|ref|message|email|login)|head_ref)\s*\}\}"
)
_GHA_USES = re.compile(r"^\s*-?\s*uses:\s*([^\s#]+)", re.M)


# ---------------------------------------------------------------------------
# data model
# ---------------------------------------------------------------------------
@dataclass
class Finding:
    rule: str
    severity: str
    title: str
    path: str
    line: int
    snippet: str

    def to_dict(self) -> dict:
        return dataclasses.asdict(self)


@dataclass
class Report:
    roots: List[str] = field(default_factory=list)
    files_seen: int = 0
    files_scanned: int = 0
    duplicates: int = 0
    findings: List[Finding] = field(default_factory=list)
    licenses: List[dict] = field(default_factory=list)
    domains: Counter = field(default_factory=Counter)
    skipped: List[dict] = field(default_factory=list)

    def counts(self) -> Dict[str, int]:
        c = {s: 0 for s in SEVERITIES}
        for f in self.findings:
            c[f.severity] += 1
        return c

    def worst_rank(self) -> int:
        return max((RANK[f.severity] for f in self.findings), default=-1)

    def to_dict(self) -> dict:
        return {
            "roots": self.roots,
            "files_seen": self.files_seen,
            "files_scanned": self.files_scanned,
            "duplicates_skipped": self.duplicates,
            "counts": self.counts(),
            "findings": [f.to_dict() for f in self.findings],
            "licenses": self.licenses,
            "domains": dict(self.domains.most_common(60)),
            "skipped": self.skipped,
        }


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
class _LineIndex:
    def __init__(self, text: str) -> None:
        self.text = text
        self.starts = [0] + [m.end() for m in re.finditer("\n", text)]

    def line_of(self, offset: int) -> int:
        return bisect.bisect_right(self.starts, offset)

    def span(self, offset: int):
        i = bisect.bisect_right(self.starts, offset) - 1
        start = self.starts[i]
        end = self.starts[i + 1] - 1 if i + 1 < len(self.starts) else len(self.text)
        return start, end


def _clean(s: str) -> str:
    out = []
    for ch in s:
        cat = unicodedata.category(ch)
        if ch == "\t":
            out.append(" ")
        elif cat in ("Cc", "Cf", "Co", "Cs"):
            out.append("\\u{%04x}" % ord(ch) if ord(ch) <= 0xFFFF else "\\U{%08x}" % ord(ch))
        else:
            out.append(ch)
    return "".join(out)


def _snippet(text: str, idx: _LineIndex, m: "re.Match[str]", mask: bool, replacement: Optional[str] = None,
             deny: Sequence[Tuple[int, "re.Pattern[str]"]] = ()) -> str:
    start, end = idx.span(m.start())
    line = text[start:end]
    if mask or replacement is not None:
        s, e = m.start() - start, m.end() - start
        token = m.group(0)
        repl = replacement if replacement is not None else token[:4] + "..." + "[%d chars]" % len(token)
        line = line[:s] + repl + line[e:]
    # Every private term on the line is hidden, not only the one that was matched, and this happens
    # before the line is cut to its display length so that no half of a term is left behind.
    for n, rx in deny:
        line = rx.sub("<term #%d>" % n, line)
    line = _clean(line.strip())
    return line if len(line) <= 150 else line[:147] + "..."


def load_deny_file(path: str) -> Tuple[List[str], List[str]]:
    """Read a private-terms file and return (terms, words).

    One term per line. A line that starts with ``#`` is a comment. A ``w:`` prefix means the term
    only matches whole words. A byte-order mark at the start (Windows Notepad adds one) is ignored.
    Raises OSError if the file cannot be read.
    """
    terms: List[str] = []
    words: List[str] = []
    with open(path, encoding="utf-8-sig") as fh:
        for raw in fh:
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            if line.lower().startswith("w:"):
                word = line[2:].strip()
                if word:
                    words.append(word)
            else:
                terms.append(line)
    return terms, words


def guess_license(text: str) -> str:
    t = " ".join(text[:8000].split()).lower()
    if "apache license" in t and "version 2.0" in t:
        return "Apache-2.0"
    if "gnu affero general public license" in t:
        return "AGPL-3.0" if "version 3" in t else "AGPL"
    if "gnu lesser general public license" in t:
        return "LGPL"
    if "gnu general public license" in t:
        return "GPL-3.0" if "version 3" in t else ("GPL-2.0" if "version 2" in t else "GPL")
    if "mozilla public license" in t:
        return "MPL-2.0"
    if "creative commons" in t:
        if "sharealike" in t:
            return "CC-BY-SA"
        if "noncommercial" in t:
            return "CC-NC"
        if "cc0" in t or "public domain dedication" in t:
            return "CC0"
        return "CC-BY"
    if "permission is hereby granted, free of charge" in t:
        return "MIT"
    if "permission to use, copy, modify, and/or distribute" in t:
        return "ISC"
    if "redistribution and use in source and binary forms" in t:
        return "BSD-3-Clause" if "neither the name" in t else "BSD-2-Clause"
    if "free and unencumbered software released into the public domain" in t:
        return "Unlicense"
    return "UNKNOWN"


_HOLDER = re.compile(r"(?im)^\s*(?:copyright\s*(?:\(c\)|©)?|\(c\))\s*(?:\d{4}(?:\s*[-,–]\s*\d{4})*)?\s*,?\s*(.+?)\s*$")


def guess_holder(text: str) -> str:
    for m in _HOLDER.finditer(text[:4000]):
        holder = m.group(1).strip()
        if "[name" in holder.lower() or holder.lower().startswith(("notice", "the following", "owner")):
            continue
        if len(holder) > 3:
            return holder[:80]
    return ""


def _is_pe(data: bytes) -> bool:
    if len(data) < 0x40 or data[:2] != b"MZ":
        return False
    (off,) = struct.unpack_from("<I", data, 0x3C)
    return 0 < off < len(data) - 4 and data[off: off + 4] == b"PE\x00\x00"


def _unsafe_member(info: zipfile.ZipInfo) -> Optional[str]:
    name = info.filename
    if "\x00" in name or "\\" in name:
        return "bad-characters"
    if name.startswith("/") or (len(name) > 1 and name[1] == ":"):
        return "absolute-path"
    if ".." in name.split("/"):
        return "path-traversal"
    mode = info.external_attr >> 16
    if mode and (stat.S_ISLNK(mode) or stat.S_ISCHR(mode) or stat.S_ISBLK(mode) or stat.S_ISFIFO(mode) or stat.S_ISSOCK(mode)):
        return "symlink-or-special-file"
    if info.file_size > 1_000_000 and info.compress_size and info.file_size / info.compress_size > MAX_ZIP_RATIO:
        return "suspicious-compression-ratio"
    return None


# ---------------------------------------------------------------------------
# scanner
# ---------------------------------------------------------------------------
class Scanner:
    def __init__(self, deny_terms: Sequence[str] = (), excludes: Sequence[str] = (),
                 deny_words: Sequence[str] = ()) -> None:
        """deny_terms match anywhere (substring); deny_words match whole words only.

        Hits are reported as '<term #N>' (N counts terms first, then words) so the private
        text never appears in a report.
        """
        patterns = [re.escape(t) for t in deny_terms if t]
        patterns += [r"(?<![\w])" + re.escape(w) + r"(?![\w])" for w in deny_words if w]
        self.deny = [(i + 1, re.compile(p, re.I)) for i, p in enumerate(patterns)]
        self.excludes = list(excludes)

    # -- public --------------------------------------------------------------------
    def scan(self, paths: Sequence[str]) -> Report:
        report = Report(roots=[os.path.basename(os.path.normpath(p)) or p for p in paths])
        seen: Dict[str, str] = {}
        for p in paths:
            if os.path.isdir(p):
                self._scan_dir(p, report, seen)
            elif os.path.isfile(p) and zipfile.is_zipfile(p):
                self._scan_zip(p, report, seen)
            elif os.path.isfile(p):
                self._scan_file(p, os.path.basename(p), report, seen)
            else:
                report.skipped.append({"path": p, "reason": "not found"})
        return report

    # -- containers ----------------------------------------------------------------
    def _excluded(self, *names: str) -> bool:
        """True if an exclude pattern matches the full label (``root/dir/file``) or the path inside the
        scanned root (``dir/file``), so that ``--exclude "tests/*"`` does what it says."""
        return any(fnmatch.fnmatch(n, pat) for pat in self.excludes for n in names if n)

    def _mask_terms(self, text: str) -> str:
        """Hide every private term in text that a report is about to quote."""
        for n, rx in self.deny:
            text = rx.sub("<term #%d>" % n, text)
        return text

    def _snip(self, text: str, idx: "_LineIndex", m: "re.Match[str]", mask: bool,
              replacement: Optional[str] = None) -> str:
        return _snippet(text, idx, m, mask, replacement, self.deny)

    def _scan_dir(self, root: str, report: Report, seen: Dict[str, str]) -> None:
        base = os.path.basename(os.path.normpath(root))
        for dp, dn, fn in os.walk(root, followlinks=False):
            dn.sort()
            for name in sorted(fn):
                path = os.path.join(dp, name)
                rel = os.path.relpath(path, root).replace(os.sep, "/")
                if rel.startswith(".git/") and not (
                    rel == ".git/config" or (rel.startswith(".git/hooks/") and not rel.endswith(".sample"))
                ):
                    continue  # object store is binary noise; config and live hooks matter
                self._scan_file(path, "%s/%s" % (base, rel), report, seen, rel)

    def _scan_file(self, path: str, label: str, report: Report, seen: Dict[str, str], rel: str = "") -> None:
        if self._excluded(label, rel):
            return
        report.files_seen += 1
        try:
            st = os.lstat(path)
        except OSError as exc:
            report.skipped.append({"path": label, "reason": "unreadable: %s" % exc})
            return
        if stat.S_ISLNK(st.st_mode):
            report.skipped.append({"path": label, "reason": "symlink (not followed)"})
            return
        if st.st_size > MAX_FILE_BYTES:
            report.skipped.append({"path": label, "reason": "larger than %d MB" % (MAX_FILE_BYTES // 1048576)})
            return
        with open(path, "rb") as fh:
            data = fh.read(MAX_TEXT_BYTES + 1)
        self._scan_blob(label, data, st.st_size, report, seen)

    def _scan_zip(self, path: str, report: Report, seen: Dict[str, str]) -> None:
        base = os.path.basename(path)
        try:
            zf = zipfile.ZipFile(path)
        except zipfile.BadZipFile:
            report.skipped.append({"path": base, "reason": "not a valid zip"})
            return
        with zf:
            infos = zf.infolist()
            if len(infos) > MAX_ZIP_ENTRIES or sum(i.file_size for i in infos) > MAX_ZIP_TOTAL:
                report.skipped.append({"path": base, "reason": "archive exceeds size/entry limits"})
                return
            for info in infos:
                if info.is_dir():
                    continue
                label = "%s!/%s" % (base, info.filename)
                reason = _unsafe_member(info)
                if reason:
                    report.skipped.append({"path": label, "reason": reason})
                    self._add(report, "ARC-UNSAFE-MEMBER", "high", "Unsafe archive member (%s)" % reason, label, 0, "")
                    continue
                if self._excluded(label, info.filename):
                    continue
                if info.file_size > MAX_FILE_BYTES:
                    report.skipped.append({"path": label, "reason": "member too large"})
                    continue
                report.files_seen += 1
                with zf.open(info) as fh:
                    data = fh.read(MAX_TEXT_BYTES + 1)
                self._scan_blob(label, data, info.file_size, report, seen)

    # -- one file ------------------------------------------------------------------
    def _add(self, report: Report, rule: str, severity: str, title: str, path: str, line: int, snippet: str) -> None:
        report.findings.append(Finding(rule, severity, title, path, line, self._mask_terms(snippet)))

    def _scan_blob(self, label: str, data: bytes, size: int, report: Report, seen: Dict[str, str]) -> None:
        # Same bytes can deserve different severities in a .sh and a .md file, so the kind is part of the key.
        digest = "%s:%d:%s" % (hashlib.sha256(data).hexdigest(), size, kind_of(label))
        if digest in seen:
            report.duplicates += 1
            return
        seen[digest] = label
        report.files_scanned += 1

        base = label.rsplit("/", 1)[-1]
        ext = os.path.splitext(base)[1].lower()
        head = data[:8]

        flagged_exec = False
        for magic, what in _EXEC_MAGIC:
            if head.startswith(magic):
                self._add(report, "BIN-EXEC", "high", "Native executable (%s)" % what, label, 0, "")
                flagged_exec = True
                break
        if not flagged_exec and (_is_pe(data) or ext in _EXEC_EXT):
            self._add(report, "BIN-EXEC", "high", "Native executable or installer (%s)" % (ext or "PE"), label, 0, "")
        elif ext == ".jar" or (head.startswith(b"PK\x03\x04") and ext not in (".zip", ".mcpack", ".mcaddon", ".mcworld", ".skill")):
            sev = "low" if label.endswith("gradle/wrapper/gradle-wrapper.jar") else "medium"
            self._add(report, "BIN-ARCHIVE", sev, "Nested archive or jar - cannot be inspected here", label, 0, "")
        else:
            for magic, what in _ARCHIVE_MAGIC:
                if head.startswith(magic):
                    self._add(report, "BIN-ARCHIVE", "low", "Nested archive (%s)" % what, label, 0, "")
                    break

        if _CRED_FILE.search(label):
            self._add(report, "SEC-FILE", "medium", "Credential-like file name - verify its contents", label, 0, base)

        if b"\x00" in data[:4096]:
            return  # binary data (textures, NBT, ...)

        text = data.decode("utf-8", errors="replace")
        if size > MAX_TEXT_BYTES:
            self._add(report, "SKIP-LARGE", "info", "Only the first %d KB were scanned" % (MAX_TEXT_BYTES // 1024), label, 0, "")
        kind = kind_of(label)
        idx = _LineIndex(text)

        for rule in RULES:
            if kind not in rule.kinds:
                continue
            hits = 0
            for m in rule.regex.finditer(text):
                if rule.accept is not None and not rule.accept(m, text):
                    continue
                self._add(report, rule.id, rule.severity_for(kind), rule.title, label, idx.line_of(m.start()),
                          self._snip(text, idx, m, rule.mask))
                hits += 1
                if hits >= MAX_PER_RULE_PER_FILE:
                    break

        for n, rx in self.deny:
            hits = 0
            for m in rx.finditer(text):
                self._add(report, "PII-DENY-TERM", "high", "Private term #%d present" % n, label,
                          idx.line_of(m.start()), self._snip(text, idx, m, False, "<term #%d>" % n))
                hits += 1
                if hits >= MAX_PER_RULE_PER_FILE:
                    break

        if base == "package.json":
            self._analyze_package_json(label, text, idx, report)
        if "/.github/workflows/" in "/" + label and ext in (".yml", ".yaml"):
            self._analyze_workflow(label, text, idx, report)
        if kind == "code":
            for i, line in enumerate(text.split("\n"), 1):
                if len(line) > LONG_LINE:
                    self._add(report, "OBF-LONGLINE", "low", "Extremely long source line (%d chars)" % len(line), label, i, "")
                    break
        for m in _DOMAIN.finditer(text):
            report.domains[self._mask_terms(m.group(1).lower())] += 1
        if _LICENSE_NAME.match(base):
            report.licenses.append({"path": label, "spdx": guess_license(text),
                                    "holder": self._mask_terms(guess_holder(text))})

    # -- analyzers -----------------------------------------------------------------
    def _line_of_key(self, text: str, idx: _LineIndex, key: str) -> int:
        pos = text.find('"%s"' % key)
        return idx.line_of(pos) if pos >= 0 else 1

    def _analyze_package_json(self, label: str, text: str, idx: _LineIndex, report: Report) -> None:
        try:
            data = json.loads(text)
        except ValueError:
            return
        if not isinstance(data, dict):
            return
        scripts = data.get("scripts")
        if isinstance(scripts, dict):
            for name in ("preinstall", "install", "postinstall", "prepare"):
                cmd = scripts.get(name)
                if not isinstance(cmd, str):
                    continue
                risky = bool(_SHELLY.search(cmd))
                if name == "prepare":
                    sev = "medium" if risky else "low"
                else:
                    sev = "high" if risky else "medium"
                self._add(report, "PKG-LIFECYCLE", sev, "npm '%s' script runs automatically at install time" % name,
                          label, self._line_of_key(text, idx, name), ("%s: %s" % (name, cmd))[:150])
        for section in ("dependencies", "devDependencies", "optionalDependencies", "peerDependencies"):
            deps = data.get(section)
            if isinstance(deps, dict):
                for dep, spec in deps.items():
                    if isinstance(spec, str) and re.match(r"(?i)^(?:git\+|git://|https?://|github:|file:|link:)", spec):
                        self._add(report, "PKG-DEP-URL", "medium", "Dependency fetched from URL/git/path", label,
                                  self._line_of_key(text, idx, dep), ("%s: %s" % (dep, spec))[:150])
        if "license" not in data and "licenses" not in data:
            self._add(report, "PKG-NO-LICENSE", "info", "package.json has no license field", label, 1, "")

    def _analyze_workflow(self, label: str, text: str, idx: _LineIndex, report: Report) -> None:
        if "pull_request_target" in text:
            risky = re.search(r"ref:\s*\$\{\{\s*github\.event\.pull_request\.head", text) is not None
            self._add(report, "GHA-PULL-REQUEST-TARGET", "high" if risky else "medium",
                      "Workflow uses pull_request_target" + (" and checks out the PR head" if risky else ""),
                      label, idx.line_of(text.find("pull_request_target")), "")
        for m in _GHA_UNTRUSTED.finditer(text):
            self._add(report, "GHA-UNTRUSTED-EXPR", "medium", "Expression uses attacker-controlled text",
                      label, idx.line_of(m.start()), self._snip(text, idx, m, False))
            break
        unpinned = []
        for m in _GHA_USES.finditer(text):
            ref = m.group(1)
            if ref.startswith(("./", "docker://")):
                continue
            if not re.search(r"@[0-9a-f]{40}$", ref):
                unpinned.append((idx.line_of(m.start()), ref))
        if unpinned:
            self._add(report, "GHA-UNPINNED-ACTION", "info",
                      "%d action reference(s) not pinned to a commit SHA" % len(unpinned), label,
                      unpinned[0][0], unpinned[0][1][:120])
        if not re.search(r"(?m)^permissions:", text):
            self._add(report, "GHA-NO-PERMISSIONS", "info", "No top-level permissions block", label, 1, "")
