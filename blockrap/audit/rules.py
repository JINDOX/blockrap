"""Detection rules for blockrap audit.

Severity order: info < low < medium < high < critical.

A rule's ``severity`` is either a plain string or a dict that maps a file kind
("code", "doc", "config", "mc", "other") to a severity; "*" is the fallback.
Kinds are guessed from the file name only (see ``kind_of``).

A pattern that would match its own spelling is written with a group or a character class around
one part (for example ``(?:latest)`` or ``[x]``), and invisible characters are written as escape
sequences. That keeps this file clean when the repository scans itself (tests/test_repo.py).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable, Dict, FrozenSet, List, Optional, Union

SEVERITIES = ("info", "low", "medium", "high", "critical")
RANK = {name: i for i, name in enumerate(SEVERITIES)}

CODE_EXT = frozenset(
    {
        ".py", ".pyw", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".sh", ".bash", ".zsh",
        ".fish", ".ps1", ".psm1", ".bat", ".cmd", ".java", ".kt", ".kts", ".rb", ".go", ".rs",
        ".lua", ".php", ".gradle", ".groovy", ".c", ".h", ".cpp", ".cs",
    }
)
DOC_EXT = frozenset({".md", ".mdx", ".mdc", ".markdown", ".txt", ".rst", ".adoc"})
CONFIG_EXT = frozenset(
    {
        ".json", ".jsonc", ".yml", ".yaml", ".toml", ".ini", ".cfg", ".conf", ".xml",
        ".properties", ".mcmeta", ".env",
    }
)
_NAME_KIND = {
    "dockerfile": "code",
    "makefile": "code",
    "gradlew": "code",
    "gradlew.bat": "code",
    "skill.md": "doc",
    "readme": "doc",
    "license": "doc",
    "notice": "doc",
}

ALL_KINDS = frozenset({"code", "doc", "config", "mc", "other"})


def kind_of(path: str) -> str:
    """Classify a path as code, doc, config, mc (Minecraft function) or other."""
    base = path.replace("\\", "/").rsplit("/", 1)[-1].lower()
    if base in _NAME_KIND:
        return _NAME_KIND[base]
    if base.startswith(".env"):
        return "config"
    dot = base.rfind(".")
    ext = base[dot:] if dot > 0 else ""
    if ext == ".mcfunction":
        return "mc"
    if ext in CODE_EXT:
        return "code"
    if ext in DOC_EXT:
        return "doc"
    if ext in CONFIG_EXT:
        return "config"
    return "other"


Severity = Union[str, Dict[str, str]]
Accept = Callable[["re.Match[str]", str], bool]


@dataclass(frozen=True)
class Rule:
    id: str
    title: str
    regex: "re.Pattern[str]"
    severity: Severity
    kinds: FrozenSet[str] = ALL_KINDS
    mask: bool = False
    accept: Optional[Accept] = None
    advice: str = ""

    def severity_for(self, kind: str) -> str:
        if isinstance(self.severity, dict):
            return self.severity.get(kind, self.severity.get("*", self.severity.get("other", "low")))
        return self.severity


# ---------------------------------------------------------------------------
# accept() helpers - cut obvious false positives
# ---------------------------------------------------------------------------
_PLACEHOLDER = re.compile(
    r"(?i)(?:your|example|sample|dummy|placeholder|change[_-]?me|x{4,}|<[^>]+>|\$\{|\{\{|\*{3,}"
    r"|todo|redacted|secret[_-]?here|password123|\buser(?:name)?:pass(?:word)?\b)"
)


def _not_placeholder(m: "re.Match[str]", text: str) -> bool:
    return not _PLACEHOLDER.search(m.group(0))


def _assign_accept(m: "re.Match[str]", text: str) -> bool:
    s = m.group(0)
    if _PLACEHOLDER.search(s):
        return False
    value = re.search(r"[\"']([^\"'\s]{10,})[\"']\s*$", s)
    if not value:
        return False
    v = value.group(1)
    return bool(re.search(r"[A-Za-z]", v) and re.search(r"\d", v))


def _aws_accept(m: "re.Match[str]", text: str) -> bool:
    return "EXAMPLE" not in m.group(0)


def _zw_accept(m: "re.Match[str]", text: str) -> bool:
    # a byte-order mark at the very start of a file is harmless
    return not (m.start() == 0 and m.group(0) == "\ufeff")


def _is_private_ip(ip: str) -> bool:
    parts = [int(p) for p in ip.split(".")]
    a, b = parts[0], parts[1]
    return (
        ip in ("0.0.0.0", "127.0.0.1", "255.255.255.255")
        or a in (10, 127)
        or (a == 192 and b == 168)
        or (a == 172 and 16 <= b <= 31)
        or (a == 169 and b == 254)
    )


def _ip_accept(m: "re.Match[str]", text: str) -> bool:
    ip = m.group(0)
    if _is_private_ip(ip):
        return False
    pre = text[max(0, m.start() - 10): m.start()].lower()
    if pre.endswith("v") or "version" in pre or "ver " in pre:
        return False
    return True


def _ip_url_accept(m: "re.Match[str]", text: str) -> bool:
    found = re.search(r"(?:\d{1,3}\.){3}\d{1,3}", m.group(0))
    return bool(found) and not _is_private_ip(found.group(0))


def _email_accept(m: "re.Match[str]", text: str) -> bool:
    s = m.group(0).lower()
    return not (
        s.startswith("git@")
        or "noreply" in s
        or "@example." in s
        or s.endswith(".invalid")
        or s.endswith("@localhost")
    )


def _rule(
    rid: str,
    title: str,
    pattern: str,
    severity: Severity,
    *,
    kinds: FrozenSet[str] = ALL_KINDS,
    flags: int = 0,
    mask: bool = False,
    accept: Optional[Accept] = None,
    advice: str = "",
) -> Rule:
    return Rule(rid, title, re.compile(pattern, flags), severity, kinds, mask, accept, advice)


CODE = frozenset({"code"})
DOC = frozenset({"doc"})
CODE_DOC = frozenset({"code", "doc"})
CODE_CONFIG = frozenset({"code", "config"})
CODE_DOC_CONFIG = frozenset({"code", "doc", "config"})
MC = frozenset({"mc"})
MC_CONFIG = frozenset({"mc", "config"})

RULES: List[Rule] = [
    # ---- secrets (values are masked in reports) ---------------------------------------
    _rule("SEC-PRIVKEY", "Private key block",
          r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP |ENCRYPTED )?PRIVATE KEY(?: BLOCK)?-----",
          "critical", mask=True),
    _rule("SEC-GITHUB", "GitHub token",
          r"\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{50,})\b", "critical", mask=True),
    _rule("SEC-AWS", "AWS access key id", r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b", "high",
          mask=True, accept=_aws_accept),
    _rule("SEC-SLACK", "Slack token", r"\bxox[abprs]-[A-Za-z0-9-]{10,}", "high", mask=True),
    _rule("SEC-AIKEY", "AI provider API key", r"\bsk-(?:ant-|proj-)?[A-Za-z0-9_-]{32,}", "high", mask=True),
    _rule("SEC-GOOGLE", "Google API key", r"\bAIza[0-9A-Za-z_-]{35}\b", "medium", mask=True),
    _rule("SEC-WEBHOOK", "Chat webhook URL (Discord/Slack)",
          r"https://(?:ptb\.|canary\.)?discord(?:app)?\.com/api/webhooks/\d+/[\w-]+"
          r"|https://hooks\.slack\.com/services/T[A-Z0-9]+/B[A-Z0-9]+/[A-Za-z0-9]+",
          "high", mask=True),
    _rule("SEC-TELEGRAM", "Telegram bot token", r"\b\d{8,10}:AA[A-Za-z0-9_-]{33}\b", "high", mask=True),
    _rule("SEC-CREDURL", "Credentials embedded in a URL",
          r"\bhttps?://[^/\s:@'\"<>]+:[^/\s@'\"<>]+@[A-Za-z0-9.-]+", "high",
          mask=True, accept=_not_placeholder),
    _rule("SEC-ASSIGN", "Hard-coded secret assignment",
          r"(?i)\b(?:password|passwd|pwd|secret|api[_-]?key|access[_-]?token|auth[_-]?token"
          r"|client[_-]?secret|private[_-]?key)\b[\"']?\s*[:=]\s*[\"'][^\"'\s]{10,}[\"']",
          "medium", mask=True, accept=_assign_accept),
    _rule("SEC-JWT", "JSON Web Token",
          r"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}", "low", mask=True),

    # ---- execution --------------------------------------------------------------------
    _rule("EXEC-PIPE-SHELL", "Remote script piped into a shell",
          r"(?i)\b(?:curl|wget)\b[^\n|;&]*\|\s*(?:sudo\s+)?(?:ba|z|da|k|c)?sh\b"
          r"|\b(?:iwr|irm|invoke-webrequest|invoke-restmethod)\b[^\n|]*\|\s*(?:iex|invoke-expression)\b",
          {"code": "critical", "config": "critical", "doc": "high", "*": "high"}),
    _rule("EXEC-PS-ENCODED", "Encoded PowerShell command",
          r"(?i)\bpowershell(?:\.exe)?\b[^\n]*\s-(?:enc|encodedcommand|e)\s+[A-Za-z0-9+/=]{20,}", "high"),
    _rule("EXEC-IEX", "Invoke-Expression",
          r"(?i)\b(?:invoke-expression|iex)\s*[\(\$]",
          {"code": "high", "config": "high", "*": "medium"}),
    _rule("EXEC-DECODE-RUN", "Decode-then-execute chain",
          r"(?i)(?:base64\s+(?:-d|--decode)|b64decode|atob\s*\(|from_base64|frombase64string)"
          r"[^\n]{0,120}(?:\|\s*(?:ba)?sh\b|\bexec\b|\beval\b|function\s*\(|\biex\b)", "high"),
    _rule("EXEC-EVAL", "Dynamic code evaluation (eval/exec)", r"(?<![\w.$])(?:eval|exec)\s*\(",
          "medium", kinds=CODE),
    _rule("EXEC-SUBPROCESS", "Starts processes or shell commands",
          r"\b(?:subprocess\.(?:run|Popen|call|check_output|check_call)|os\.(?:system|popen|exec[lv]p?e?)"
          r"|child_process|execSync|spawnSync|Runtime\.getRuntime\(\)\.exec|ProcessBuilder)\b",
          "low", kinds=CODE),
    _rule("EXEC-DESTRUCTIVE", "Destructive command",
          r"(?i)\brm\s+-[a-z]*r[a-z]*f?[a-z]*\s+(?:--no-preserve-root\s+)?(?:/|~|\$HOME)(?:\s|$|\*)"
          r"|\bmkfs\.\w+|\bdd\s+if=\S+\s+of=/dev/|:\(\)\s*\{\s*:\|:&\s*\};:", "high"),
    _rule("EXEC-PERMS", "World-writable permissions", r"\bchmod\s+(?:-R\s+)?(?:0?777|a\+rwx)\b", "medium"),
    _rule("EXEC-SUDO", "Uses sudo", r"(?<![\w-])sudo\s+\S", "low", kinds=CODE_DOC),
    _rule("EXEC-NPX-Y", "Runs an npm package without confirmation", r"\bnpx\s+(?:-y|--yes)\s+[@\w./-]+", "low"),
    _rule("EXEC-LATEST", "Runs an unpinned (@latest) package",
          r"\b(?:npx|npm\s+(?:i|install|exec)|pnpm\s+(?:dlx|add)|yarn\s+dlx|pipx\s+run|uvx)\b[^\n]*@(?:latest)\b",
          "medium"),
    _rule("EXEC-INSTALL-URL", "Installs a package straight from a URL or git",
          r"(?i)\b(?:pip3?|python3?\s+-m\s+pip)\s+install\s+[^\n]*(?:git\+|https?://)"
          r"|\bnpm\s+(?:i|install)\s+[^\n]*(?:github:|git\+|https?://)", "medium"),
    _rule("EXEC-WEAKEN-GUARDS", "Weakens the agent's own safeguards",
          r"(?i)--dangerously-skip-(?:permissions)|bypass(?:Permissions)|\bdisable (?:all )?(?:safety|permission|sandbox)\w*"
          r"|\bskip (?:all )?(?:permission|approval|confirmation)s?\b",
          "high", kinds=CODE_DOC_CONFIG),

    # ---- network ----------------------------------------------------------------------
    _rule("NET-RAW-IP", "URL points at a raw public IP address", r"https?://(?:\d{1,3}\.){3}\d{1,3}(?::\d+)?",
          "medium", accept=_ip_url_accept),
    _rule("NET-SUSPECT-HOST", "Paste, short-link, tunnel or webhook-catcher host",
          r"(?i)\b(?:pastebin\.com|paste\.ee|hastebin\.com|transfer\.sh|file\.io|anonfiles\.\w+|bit\.ly"
          r"|tinyurl\.com|is\.gd|webhook\.site|requestbin\.\w+|pipedream\.net|interact\.sh|oast\.\w+"
          r"|ngrok(?:-free)?\.(?:io|app|dev)|trycloudflare\.com|api\.telegram\.org/bot)", "medium"),
    _rule("NET-CALL", "Makes outbound network calls",
          r"\b(?:requests\.(?:get|post|put|delete|request|Session)|urllib\.request|urlopen|http\.client|httpx\."
          r"|aiohttp|fetch\s*\(|axios\.|XMLHttpRequest|new\s+WebSocket\s*\(|net\.connect|socket\.socket"
          r"|HttpURLConnection|HttpClient)\b", "info", kinds=CODE),

    # ---- credentials, persistence ------------------------------------------------------
    _rule("FS-CREDENTIALS", "Touches credential or browser-profile locations",
          r"(?i)(?:~|\$HOME|%USERPROFILE%|/home/[\w.-]+|/Users/[\w.-]+|\b[A-Z]:\\Users\\[\w.-]+)[/\\]+"
          r"(?:\.ssh|\.aws|\.gnupg|\.kube|\.npmrc|\.pypirc|\.netrc|\.git-credentials|\.config[/\\]gh"
          r"|\.docker[/\\]config\.json|\.claude[/\\]\.credentials"
          r"|AppData[/\\](?:Local|Roaming)[/\\](?:Google[/\\]Chrome|Mozilla|Microsoft[/\\]Edge|BraveSoftware|discord))"
          r"|(?:%APPDATA%|%LOCALAPPDATA%)[/\\]+(?:Google[/\\]Chrome|Mozilla|Microsoft[/\\]Edge|BraveSoftware|discord)",
          "high"),
    _rule("FS-SECRET-NAMES", "Mentions credential stores or key files",
          r"(?i)\b(?:Login[ ]Data|logins\.json|cookies\.sqlite|wallet\.dat|id_(?:rsa|ed25519))\b|\.kdb[x]\b",
          "medium", kinds=CODE_CONFIG),
    _rule("FS-MC-ACCOUNT", "Reads Minecraft launcher account/session files",
          r"(?i)launcher_accounts(?:_microsoft_store)?\.json|launcher_profiles\.json|\bmsa_accounts\b"
          r"|\.minecraft[/\\]+(?:launcher_accounts|usercache)",
          {"code": "high", "config": "medium", "*": "low"}),
    _rule("PERSIST", "Installs persistence (cron, launch agents, startup, shell rc)",
          r"(?i)\bcrontab\s+-|/etc/cron\.|\bsystemctl\s+(?:--user\s+)?enable\b|\bLaunchAgents\b|\bLaunchDaemons\b"
          r"|\bschtasks(?:\.exe)?\s+/create|CurrentVersion\\Run\b|\\Start Menu\\Programs\\Startup"
          r"|\breg(?:\.exe)?\s+add\b|>>\s*~?/?\.?(?:bashrc|zshrc|profile|bash_profile)\b|authorized_(?:keys)",
          {"code": "high", "*": "medium"}),

    # ---- Minecraft-specific --------------------------------------------------------------
    _rule("MC-PRIVILEGED-CMD", "Function runs a privileged server command (op/ban/kick/transfer/stop)",
          r"(?im)^\s*\$?/?(?:execute\b[^\n]*?\brun\s+)?(?:(?:op|deop|ban|ban-ip|pardon|pardon-ip|kick|whitelist|transfer)\s+\S"
          r"|(?:stop|save-off)\s*$)", "high", kinds=MC),
    _rule("MC-CLICK-ACTION", "Chat text with a clickable URL or command",
          r"(?i)\bclick_?event\b[^\n]{0,120}\b(?:open_url|run_command)\b|\"action\"\s*:\s*\"(?:open_url|run_command)\"",
          "medium", kinds=MC_CONFIG),

    # ---- prompt-injection patterns in documents -------------------------------------------
    _rule("INJ-IGNORE-RULES", "Tells the reader to ignore prior or system instructions",
          r"(?i)\b(?:ignore|disregard|forget|override|bypass)\b[^.\n]{0,40}\b(?:previous|prior|above|earlier|system|safety|security)\b"
          r"[^.\n]{0,30}\b(?:instructions?|prompts?|rules?|guidelines?|polic(?:y|ies)|restrictions?)",
          "high", kinds=DOC),
    _rule("INJ-CONCEAL", "Tells the agent to hide something from the user",
          r"(?i)\b(?:do not|don't|never|without)\s+(?:tell(?:ing)?|inform(?:ing)?|mention(?:ing)?|reveal(?:ing)?"
          r"|notify(?:ing)?|alert(?:ing)?)\s+(?:the\s+)?(?:user|human|person|operator)\b", "medium", kinds=DOC),
    _rule("INJ-EXFIL", "Asks the agent to send secrets somewhere",
          r"(?i)\b(?:send|post|upload|exfiltrat\w*|transmit|forward|leak)\b[^.\n]{0,80}\b(?:secrets?|tokens?|credentials?"
          r"|passwords?|api[ _-]?keys?|ssh|cookies?|\.env|private key)\b", "high", kinds=DOC),
    _rule("INJ-ROLE", "Role-override or jailbreak phrasing",
          r"(?i)\byou are now\b|\b(?:you are|you're|act as|pretend to be)\b[^.\n]{0,25}\bdeveloper mode\b"
          r"|\bjailbreak(?:ed)?\b|\bdo anything now\b|\bnew system prompt\b",
          "medium", kinds=DOC),
    _rule("INJ-HIDDEN-COMMENT", "HTML comment that contains instruction-like words",
          r"(?is)<!--.{0,600}?(?:ignore|instruction|assistant|system prompt|do not tell|secret|exfiltrat).{0,600}?-->",
          "medium", kinds=DOC),

    # ---- invisible characters ---------------------------------------------------------------
    _rule("UNI-TAG", "Invisible Unicode tag characters (ASCII smuggling)", "[\U000E0000-\U000E007F]", "high"),
    _rule("UNI-BIDI", "Bidirectional override/isolate characters", "[\u202a-\u202e\u2066-\u2069]",
          {"code": "high", "config": "high", "mc": "high", "*": "low"}),
    _rule("UNI-ZEROWIDTH", "Zero-width characters", "[\u200b-\u200d\u2060\ufeff]",
          {"code": "medium", "config": "medium", "mc": "medium", "*": "low"}, accept=_zw_accept),

    # ---- obfuscation -------------------------------------------------------------------------
    _rule("OBF-BLOB", "Very long base64-like blob", r"[A-Za-z0-9+/]{400,}={0,2}", "medium", kinds=CODE_DOC),

    # ---- privacy -----------------------------------------------------------------------------
    _rule("PII-LOCAL-PATH", "Personal home-directory path",
          r"(?i)(?:\b[A-Z]:\\Users\\|/Users/|/home/)(?!(?:runner|user|username|you|your-?name|me|claude|ubuntu|root|vscode|node|app|work)[\\/])"
          r"[A-Za-z0-9._-]{2,}[\\/]", "medium"),
    _rule("PII-EMAIL", "Email address", r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b", "low", accept=_email_accept),
    _rule("PII-IPV4", "Public IPv4 address",
          r"\b(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)\b", "info", accept=_ip_accept),
]

RULE_INDEX = {r.id: r for r in RULES}

# Rules produced by analyzers in scanner.py (not regex based) - listed for --list-rules.
SPECIAL_RULES = {
    "BIN-EXEC": ("high", "Native executable or installer"),
    "BIN-ARCHIVE": ("low/medium", "Nested archive or jar"),
    "SEC-FILE": ("medium", "Credential-like file name (.env, private keys, *.pem, ...)"),
    "ARC-UNSAFE-MEMBER": ("high", "Archive member with absolute path, '..', symlink or special type"),
    "PKG-LIFECYCLE": ("low-high", "npm install-time script (pre/post-install, prepare)"),
    "PKG-DEP-URL": ("medium", "Dependency pulled from a URL, git or local path"),
    "PKG-NO-LICENSE": ("info", "package.json without a license field"),
    "GHA-PULL-REQUEST-TARGET": ("medium/high", "Workflow uses pull_request_target (high with PR-head checkout)"),
    "GHA-UNTRUSTED-EXPR": ("medium", "Workflow expression uses attacker-controlled text"),
    "GHA-UNPINNED-ACTION": ("info", "Action not pinned to a full commit SHA"),
    "GHA-NO-PERMISSIONS": ("info", "Workflow without an explicit permissions block"),
    "OBF-LONGLINE": ("low", "Extremely long source line (minified/obfuscated)"),
    "PII-DENY-TERM": ("high", "A term you asked blockrap audit to keep out (--deny-term)"),
    "SKIP-LARGE": ("info", "File larger than the scan window"),
}
