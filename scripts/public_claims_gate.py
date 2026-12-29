#!/usr/bin/env python3
"""Deterministic Public Claims & Live Release-Door Truth Gate.

Verifies that every public claim advertised in a repository's front-door docs
(README.md, RELEASE-NOTES.md, packaging/*/README.md, sdk/*/README.md) and
optional live website URL actually resolves today:

  1. Relative markdown links resolve to real files in the repository.
  2. Advertised package installs resolve live:
     - ``brew install <owner>/<tap>/<formula>`` (live tap formula + SHA/version)
     - ``pip install`` / ``uv tool install`` / ``uvx`` (PyPI JSON != 404)
     - ``npm install`` / ``npx`` (npm registry != 404)
     - ``docker pull ghcr.io/...`` (anonymous GHCR manifest pull == 200)
     - ``curl .../install.sh`` and ``irm .../install.ps1`` (HTTP 200)
  3. Public URLs (release downloads, CDN images, badges, site links) resolve
     without 404/410/5xx errors.
  4. Optional ``--cli`` subcommand check verifies advertised CLI commands exist
     in ``--help``.

Escape hatch for intentional synthetic/placeholder examples:
  Put ``<!-- public-claims-ignore -->`` on the same line or immediately above a
  code block.

Exit codes:
  0 = all blocking checks pass
  1 = one or more blocking claims failed (false/404/broken)
  2 = invalid arguments or unreadable target
"""

from __future__ import annotations

import argparse
import concurrent.futures
from dataclasses import asdict, dataclass
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
from typing import Callable
import urllib.error
import urllib.parse
import urllib.request

DEFAULT_DOC_GLOBS: tuple[str, ...] = (
    "README.md",
    "llms.txt",
    "docs/*/llms.txt",
    "docs/*/RELEASE-NOTES.md",
    "docs/RELEASE-NOTES.md",
    "packaging/*/README.md",
    "sdk/*/README.md",
)

IGNORE_MARKER = "public-claims-ignore"

_LINK_RE = re.compile(r"!?\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
_HTML_SRC_HREF_RE = re.compile(r"""(?:href|src)=["'](https?://[^"'\s<>]+)["']""", re.I)
_FENCED_BLOCK_RE = re.compile(r"(?:<!--\s*public-claims-ignore\s*-->\s*\n)?```([a-zA-Z0-9_-]*)\n(.*?)```", re.S)
_BREW_RE = re.compile(r"\bbrew\s+install\s+(?:--[a-z0-9-]+\s+)*([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+/[A-Za-z0-9_.@-]+)")
_PYPI_RE = re.compile(
    r"\b(?:uv\s+tool\s+install|uvx|pip3?\s+install)\s+([^\n|;&]+)"
)
_NPM_RE = re.compile(
    r"\b(?:npm\s+(?:install|i)|pnpm\s+add|yarn\s+add|npx)\s+([^\n|;&]+)"
)
_DOCKER_RE = re.compile(
    r"\b(?:docker|podman)\s+pull\s+((?:ghcr\.io|docker\.io)/[A-Za-z0-9_./-]+(?::[A-Za-z0-9_.-]+)?)"
)
_DOCKER_BUILD_ARG_RE = re.compile(
    r"\b(?:docker|podman)\s+build\b[^\n]*?--build-arg\s+([A-Za-z_][A-Za-z0-9_]*)="
)
_AUR_RE = re.compile(r"\b(?:yay|paru)\s+-S\s+(?:--[a-z0-9-]+\s+)*([a-z0-9][a-z0-9@._+-]*)")
_INSTALLER_URL_RE = re.compile(
    r"(?:curl\b[^\n|]*?|irm\s+)(https://[^\s\"'|;)]+\.(?:sh|ps1))"
)
_PLACEHOLDER_RE = re.compile(r"<[^>]+>|\$\{?[A-Za-z_][A-Za-z0-9_]*\}?|\bYOUR_[A-Z0-9_]+\b")
_EXAMPLE_HOSTS: frozenset[str] = frozenset({
    "localhost",
    "127.0.0.1",
    "0.0.0.0",
    "example.com",
    "example.org",
    "example.net",
    "example.invalid",
})
_DEV_TOOLS_SKIP: frozenset[str] = frozenset({
    "pip",
    "build",
    "setuptools",
    "wheel",
    "pytest",
    "ruff",
    "mypy",
    "pyflakes",
    "pre-commit",
    "uv",
    "twine",
})
_STRICT_URL_HOSTS: tuple[str, ...] = (
    "github.com",
    "raw.githubusercontent.com",
    "cdn.jsdelivr.net",
    "ghcr.io",
    "pypi.org",
    "registry.npmjs.org",
)
_OCI_ACCEPT = (
    "application/vnd.oci.image.index.v1+json, "
    "application/vnd.oci.image.manifest.v1+json, "
    "application/vnd.docker.distribution.manifest.list.v2+json, "
    "application/vnd.docker.distribution.manifest.v2+json"
)

# Public-face discipline rules: block internal process narration, triage tags,
# local paths, session/tracker IDs, and amateur placeholders in public PRs/commits/docs.
_PUBLIC_TEXT_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("internal_audit_narration", re.compile(r"\b(?:adversarial\s+)?truth[- ]audit\b|\bcaught in the wild\b", re.I)),
    ("internal_priority_tag", re.compile(r"\bP[012]\s*(?:\u2014|--|-|:|\band\b\s*P[012])")),
    ("internal_handoff_jargon", re.compile(r"\bthe handoff\b|\bhandoff (?:doc(?:ument)?|file)\b|\bworld\s+[ab]\b", re.I)),
    ("internal_tracker_or_session_id", re.compile(r"\b(?:td-[0-9a-f]{6}|sess_[0-9a-f]{8,})\b")),
    ("local_home_or_volume_path", re.compile(r"(?:/Users/[A-Za-z0-9_.-]+|/home/[A-Za-z0-9_.-]+|/Volumes/[A-Za-z0-9_.-]+)")),
    ("tailnet_hostname", re.compile(r"(?<![A-Za-z0-9.-])(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+ts\.net\b", re.I)),
    ("placeholder_slop", re.compile(r"\b(?:TODO:\s*fill\s+in|TBD\s+before\s+merge|Lorem\s+ipsum)\b", re.I)),
)


def check_public_text_discipline(text: str, source: str) -> list[ClaimFinding]:
    """Fail closed when public PR titles, bodies, or commits leak internal process or slop."""
    findings: list[ClaimFinding] = []
    if not text:
        return findings
    clean = _strip_ignored_lines(text)
    for rule_name, pat in _PUBLIC_TEXT_RULES:
        for m in pat.finditer(clean):
            findings.append(
                ClaimFinding(
                    "public_text",
                    m.group(0),
                    source,
                    False,
                    "P0",
                    rule_name.upper(),
                    f"Public text must state objective technical facts; remove internal/unprofessional phrase ({rule_name})",
                )
            )
    return findings


@dataclass(frozen=True)
class HttpResult:
    status: int
    body: bytes
    headers: dict[str, str]
    error: str = ""


@dataclass(frozen=True)
class ClaimFinding:
    kind: str
    claim: str
    source: str
    ok: bool
    severity: str  # "P0" | "P1" | "WARN" | "OK"
    status: str
    detail: str


HttpOpener = Callable[[str, str, dict[str, str], float], HttpResult]


def default_http_open(url: str, method: str, headers: dict[str, str], timeout: float) -> HttpResult:
    req = urllib.request.Request(url, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read() if method != "HEAD" else b""
            hdrs = {k.lower(): v for k, v in resp.headers.items()}
            return HttpResult(status=int(resp.status), body=raw, headers=hdrs)
    except urllib.error.HTTPError as exc:
        try:
            err_body = exc.read() if exc.fp is not None else b""
        except OSError:
            err_body = b""
        hdrs = {k.lower(): v for k, v in (exc.headers.items() if exc.headers else [])}
        return HttpResult(status=int(exc.code), body=err_body, headers=hdrs, error=str(exc.reason))
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return HttpResult(status=0, body=b"", headers={}, error=str(exc))


def _is_placeholder_or_local(text: str) -> bool:
    if _PLACEHOLDER_RE.search(text):
        return True
    parsed = urllib.parse.urlparse(text)
    host = (parsed.hostname or "").lower()
    if host in _EXAMPLE_HOSTS or host.endswith(".invalid") or host.endswith(".local"):
        return True
    return False


def _strip_ignored_lines(text: str) -> str:
    kept: list[str] = []
    for line in text.splitlines():
        if IGNORE_MARKER in line:
            continue
        kept.append(line)
    return "\n".join(kept)


def discover_public_docs(repo_root: Path, explicit_docs: list[Path] | None = None) -> list[Path]:
    if explicit_docs:
        return [p if p.is_absolute() else (repo_root / p) for p in explicit_docs]
    seen: set[Path] = set()
    docs: list[Path] = []
    for pattern in DEFAULT_DOC_GLOBS:
        for hit in sorted(repo_root.glob(pattern)):
            if hit.is_file() and hit not in seen:
                seen.add(hit)
                docs.append(hit)
    return docs


def extract_claims(
    doc_path: Path,
    text: str,
    repo_root: Path,
    *,
    source_label: str | None = None,
) -> dict[str, list[tuple[str, str]]]:
    """Extract verifiable public claims from one document or HTML page."""
    if source_label:
        src = source_label
    else:
        try:
            src = str(doc_path.relative_to(repo_root))
        except ValueError:
            src = str(doc_path)

    claims: dict[str, list[tuple[str, str]]] = {
        "relative_links": [],
        "urls": [],
        "brew": [],
        "aur": [],
        "pypi": [],
        "npm": [],
        "docker": [],
        "docker_build_args": [],
        "installers": [],
    }
    clean = _strip_ignored_lines(text)

    # Markdown links & HTML href/src
    for m in _LINK_RE.finditer(clean):
        target = m.group(1).strip().strip("<>")
        if not target or target.startswith("#") or target.startswith("mailto:"):
            continue
        if target.startswith(("http://", "https://")):
            if not _is_placeholder_or_local(target):
                claims["urls"].append((target, src))
        elif doc_path.exists():
            claims["relative_links"].append((target, src))

    for m in _HTML_SRC_HREF_RE.finditer(clean):
        url = m.group(1).strip()
        if not _is_placeholder_or_local(url):
            claims["urls"].append((url, src))

    # Command claims inside fenced blocks, or full text for HTML/JS/plain-text surfaces
    blocks: list[str] = []
    for m in _FENCED_BLOCK_RE.finditer(text):
        full = m.group(0)
        if IGNORE_MARKER in full.splitlines()[0]:
            continue
        blocks.append(m.group(2))
    if not blocks and doc_path.suffix.lower() in (".html", ".htm", ".js", ".mjs", ".txt", ""):
        # Unescape common JS newline literals so minified script strings scan line-by-line
        unrolled = clean.replace("\\n", "\n") if doc_path.suffix.lower() in (".js", ".mjs") else clean
        blocks.append(unrolled)

    for block in blocks:
        for raw_line in block.splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or IGNORE_MARKER in line:
                continue

            for bm in _BREW_RE.finditer(line):
                spec = bm.group(1)
                if not _is_placeholder_or_local(spec):
                    claims["brew"].append((spec, src))

            for im in _INSTALLER_URL_RE.finditer(line):
                url = im.group(1)
                if not _is_placeholder_or_local(url):
                    claims["installers"].append((url, src))

            for dm in _DOCKER_RE.finditer(line):
                img = dm.group(1)
                if not _is_placeholder_or_local(img):
                    claims["docker"].append((img, src))

            for dba in _DOCKER_BUILD_ARG_RE.finditer(line):
                arg_name = dba.group(1)
                claims["docker_build_args"].append((arg_name, src))

            for am in _AUR_RE.finditer(line):
                aur_pkg = am.group(1)
                if not _is_placeholder_or_local(aur_pkg):
                    claims["aur"].append((aur_pkg, src))

            for pm in _PYPI_RE.finditer(line):
                arg_str = pm.group(1).split("#", 1)[0].strip()
                try:
                    tokens = shlex.split(arg_str)
                except ValueError:
                    tokens = arg_str.split()
                skip_next = False
                for tok in tokens:
                    if skip_next:
                        skip_next = False
                        continue
                    if tok in ("-r", "--requirement", "-c", "--constraint", "-e", "--editable", "-w", "--wheel-dir", "--from", "-i", "--index-url"):
                        skip_next = True
                        continue
                    if tok.startswith("-") or tok.startswith(".") or "/" in tok or tok.endswith((".whl", ".tar.gz", ".txt")):
                        continue
                    pkg = re.split(r"[=<>!~;\[]", tok, maxsplit=1)[0].strip()
                    if pkg and pkg.lower() not in _DEV_TOOLS_SKIP and not _is_placeholder_or_local(pkg):
                        claims["pypi"].append((pkg, src))
                        break

            for nm in _NPM_RE.finditer(line):
                arg_str = nm.group(1).split("#", 1)[0].strip()
                try:
                    tokens = shlex.split(arg_str)
                except ValueError:
                    tokens = arg_str.split()
                for tok in tokens:
                    if tok.startswith("-") or tok.startswith(".") or tok.endswith(".tgz"):
                        continue
                    if _is_placeholder_or_local(tok):
                        continue
                    # Preserve @scope/pkg while stripping trailing @version
                    if tok.startswith("@") and "/" in tok:
                        scope_pkg = tok.split("/", 1)
                        pkg = scope_pkg[0] + "/" + scope_pkg[1].split("@", 1)[0]
                    else:
                        pkg = tok.split("@", 1)[0]
                    if pkg and pkg not in ("--yes", "-y"):
                        claims["npm"].append((pkg, src))
                        break

    return claims


def check_relative_link(target: str, source: str, repo_root: Path) -> ClaimFinding:
    clean_target = target.split("#", 1)[0].split("?", 1)[0]
    src_path = repo_root / source
    resolved = (src_path.parent / clean_target).resolve()
    if resolved.exists():
        return ClaimFinding("relative_link", target, source, True, "OK", "EXISTS", str(resolved))
    return ClaimFinding("relative_link", target, source, False, "P0", "MISSING", f"Broken relative link: {target}")


def check_url(url: str, source: str, opener: HttpOpener, timeout: float, *, strict: bool = False) -> ClaimFinding:
    ua = {"User-Agent": "agent-policy-public-claims-gate/1.0"}
    res = opener(url, "HEAD", ua, timeout)
    if res.status in (403, 405, 400):
        res = opener(url, "GET", {**ua, "Range": "bytes=0-1023"}, timeout)
    if res.status in (200, 206, 301, 302, 303, 307, 308):
        return ClaimFinding("url", url, source, True, "OK", f"HTTP {res.status}", "Reachable")
    host = (urllib.parse.urlparse(url).hostname or "").lower()
    is_strict = strict or host in _STRICT_URL_HOSTS
    if res.status in (403, 429) and not is_strict:
        return ClaimFinding("url", url, source, True, "WARN", f"HTTP {res.status}", f"Bot-gated ({res.error or 'rate/access limit'})")
    sev = "P0" if is_strict or res.status in (404, 410) else "P1"
    return ClaimFinding("url", url, source, False, sev, f"HTTP {res.status}" if res.status else "NETWORK_ERROR", res.error or f"Unreachable ({res.status})")


def check_pypi_package(pkg: str, source: str, opener: HttpOpener, timeout: float, expected_version: str | None = None) -> ClaimFinding:
    url = f"https://pypi.org/pypi/{urllib.parse.quote(pkg, safe='')}/json"
    res = opener(url, "GET", {"User-Agent": "agent-policy-public-claims-gate/1.0"}, timeout)
    if res.status != 200:
        return ClaimFinding(
            "pypi",
            pkg,
            source,
            False,
            "P0",
            f"HTTP {res.status}" if res.status else "NETWORK_ERROR",
            f"Advertised PyPI package '{pkg}' is not published ({url})",
        )
    try:
        info = json.loads(res.body.decode("utf-8", errors="replace")).get("info", {})
        live_ver = str(info.get("version", ""))
    except (ValueError, AttributeError):
        live_ver = ""
    if expected_version and live_ver and live_ver != expected_version.lstrip("v"):
        return ClaimFinding(
            "pypi",
            pkg,
            source,
            False,
            "P1",
            "VERSION_DRIFT",
            f"PyPI '{pkg}' is at {live_ver}, expected {expected_version.lstrip('v')}",
        )
    return ClaimFinding("pypi", pkg, source, True, "OK", "HTTP 200", f"PyPI '{pkg}' live at {live_ver or 'unknown'}")


def check_npm_package(pkg: str, source: str, opener: HttpOpener, timeout: float, expected_version: str | None = None) -> ClaimFinding:
    url = f"https://registry.npmjs.org/{urllib.parse.quote(pkg, safe='@/')}"
    res = opener(url, "GET", {"User-Agent": "agent-policy-public-claims-gate/1.0"}, timeout)
    if res.status != 200:
        return ClaimFinding(
            "npm",
            pkg,
            source,
            False,
            "P0",
            f"HTTP {res.status}" if res.status else "NETWORK_ERROR",
            f"Advertised npm package '{pkg}' is not published ({url})",
        )
    try:
        live_ver = str(json.loads(res.body.decode("utf-8", errors="replace")).get("dist-tags", {}).get("latest", ""))
    except (ValueError, AttributeError):
        live_ver = ""
    if expected_version and live_ver and live_ver != expected_version.lstrip("v"):
        return ClaimFinding(
            "npm",
            pkg,
            source,
            False,
            "P1",
            "VERSION_DRIFT",
            f"npm '{pkg}' latest is {live_ver}, expected {expected_version.lstrip('v')}",
        )
    return ClaimFinding("npm", pkg, source, True, "OK", "HTTP 200", f"npm '{pkg}' live at {live_ver or 'unknown'}")


def check_brew_formula(spec: str, source: str, opener: HttpOpener, timeout: float, expected_version: str | None = None) -> ClaimFinding:
    parts = spec.split("/")
    if len(parts) != 3:
        return ClaimFinding("brew", spec, source, False, "P1", "INVALID_SPEC", f"Unexpected tap spec: {spec}")
    owner, tap, formula = parts
    tap_repo = tap if tap.startswith("homebrew-") else f"homebrew-{tap}"
    url = f"https://raw.githubusercontent.com/{owner}/{tap_repo}/main/Formula/{formula}.rb"
    res = opener(url, "GET", {"User-Agent": "agent-policy-public-claims-gate/1.0"}, timeout)
    if res.status != 200:
        return ClaimFinding(
            "brew",
            spec,
            source,
            False,
            "P0",
            f"HTTP {res.status}" if res.status else "NETWORK_ERROR",
            f"Homebrew tap formula missing at {url}",
        )
    body = res.body.decode("utf-8", errors="replace")
    m = re.search(r'^\s*version\s+"([^"]+)"', body, re.M)
    live_ver = m.group(1) if m else ""
    if expected_version and live_ver and live_ver != expected_version.lstrip("v"):
        return ClaimFinding(
            "brew",
            spec,
            source,
            False,
            "P0",
            "VERSION_DRIFT",
            f"Live Homebrew tap {owner}/{tap_repo} serves {live_ver}, expected {expected_version.lstrip('v')}",
        )
    return ClaimFinding("brew", spec, source, True, "OK", "HTTP 200", f"Homebrew tap {spec} live at {live_ver or 'HEAD'}")


def check_docker_image(image: str, source: str, opener: HttpOpener, timeout: float) -> ClaimFinding:
    if ":" in image.rsplit("/", 1)[-1]:
        repo_part, tag = image.rsplit(":", 1)
    else:
        repo_part, tag = image, "latest"
    if repo_part.startswith("ghcr.io/"):
        repo_path = repo_part[len("ghcr.io/"):].lower()
        tok_url = f"https://ghcr.io/token?scope=repository:{repo_path}:pull"
        tok_res = opener(tok_url, "GET", {"User-Agent": "agent-policy-public-claims-gate/1.0"}, timeout)
        if tok_res.status != 200:
            return ClaimFinding("docker", image, source, False, "P0", f"HTTP {tok_res.status}", f"GHCR token failed for {image}")
        try:
            token = json.loads(tok_res.body.decode("utf-8")).get("token", "")
        except ValueError:
            token = ""
        man_url = f"https://ghcr.io/v2/{repo_path}/manifests/{tag}"
        man_res = opener(
            man_url,
            "HEAD",
            {"Authorization": f"Bearer {token}", "Accept": _OCI_ACCEPT, "User-Agent": "agent-policy-public-claims-gate/1.0"},
            timeout,
        )
        if man_res.status == 200:
            return ClaimFinding("docker", image, source, True, "OK", "HTTP 200", f"Anonymous GHCR pull OK for {image}")
        return ClaimFinding(
            "docker",
            image,
            source,
            False,
            "P0",
            f"HTTP {man_res.status}" if man_res.status else "NETWORK_ERROR",
            f"Advertised Docker image '{image}' failed anonymous pull ({man_res.error or man_res.status})",
        )
    return ClaimFinding("docker", image, source, True, "WARN", "SKIPPED", f"Non-GHCR registry check not enabled for {image}")


def check_aur_package(pkg: str, source: str, opener: HttpOpener, timeout: float) -> ClaimFinding:
    url = f"https://aur.archlinux.org/rpc/v5/info/{urllib.parse.quote(pkg, safe='')}"
    res = opener(url, "GET", {"User-Agent": "agent-policy-public-claims-gate/1.0"}, timeout)
    if res.status != 200:
        return ClaimFinding("aur", pkg, source, False, "P0", f"HTTP {res.status}", f"AUR lookup failed ({url})")
    try:
        count = int(json.loads(res.body.decode("utf-8", errors="replace")).get("resultcount", 0))
    except (ValueError, TypeError):
        count = 0
    if count < 1:
        return ClaimFinding("aur", pkg, source, False, "P0", "AUR_NOT_FOUND", f"Advertised AUR package '{pkg}' does not exist on AUR")
    return ClaimFinding("aur", pkg, source, True, "OK", "HTTP 200", f"AUR package '{pkg}' exists")


def check_docker_build_arg(arg_name: str, source: str, repo_root: Path) -> ClaimFinding:
    dockerfile = repo_root / "Dockerfile"
    if not dockerfile.is_file():
        return ClaimFinding("docker_build_arg", arg_name, source, False, "P0", "NO_DOCKERFILE", f"Advertised --build-arg {arg_name}=... but repo has no Dockerfile")
    text = dockerfile.read_text(encoding="utf-8", errors="replace")
    if re.search(rf"^\s*ARG\s+{re.escape(arg_name)}(?:\s|=|$)", text, re.M):
        return ClaimFinding("docker_build_arg", arg_name, source, True, "OK", "DECLARED", f"ARG {arg_name} declared in Dockerfile")
    return ClaimFinding(
        "docker_build_arg",
        arg_name,
        source,
        False,
        "P0",
        "UNDECLARED_ARG",
        f"Advertised --build-arg {arg_name}=... is not declared as ARG in Dockerfile",
    )


def check_security_md_ownership(repo_root: Path, expected_repo: str | None = None) -> list[ClaimFinding]:
    sec = repo_root / "SECURITY.md"
    if not sec.is_file():
        return []
    repo_slug = expected_repo
    if not repo_slug:
        proc = subprocess.run(
            ["git", "-C", str(repo_root), "remote", "get-url", "origin"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        if proc.returncode == 0:
            m = re.search(r"github\.com[:/]([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+?)(?:\.git)?$", proc.stdout.strip())
            if m:
                repo_slug = m.group(1)
    if not repo_slug:
        return []
    text = sec.read_text(encoding="utf-8", errors="replace")
    findings: list[ClaimFinding] = []
    for m in re.finditer(r"https://github\.com/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)/security/advisories/new", text):
        target_repo = m.group(1)
        if target_repo.lower() != repo_slug.lower():
            findings.append(
                ClaimFinding(
                    "security_md",
                    m.group(0),
                    "SECURITY.md",
                    False,
                    "P0",
                    "WRONG_REPO",
                    f"SECURITY.md directs vulnerability reports to {target_repo} instead of {repo_slug}",
                )
            )
    return findings


def check_hf_model(slug: str, source: str, opener: HttpOpener, timeout: float) -> ClaimFinding:
    url = f"https://huggingface.co/api/models/{slug}"
    res = opener(url, "GET", {"User-Agent": "agent-policy-public-claims-gate/1.0"}, timeout)
    if res.status == 200:
        return ClaimFinding("hf_model", slug, source, True, "OK", "HTTP 200", f"HF model '{slug}' publicly reachable")
    return ClaimFinding(
        "hf_model",
        slug,
        source,
        False,
        "P0",
        f"HTTP {res.status}" if res.status else "NETWORK_ERROR",
        f"Curated HuggingFace model '{slug}' returned {res.status} (gated, private, or wrong slug)",
    )


def discover_hf_models(repo_root: Path, extra_catalogs: list[Path] | None = None) -> list[tuple[str, str]]:
    """Auto-discover curated HuggingFace model slugs from known JSON catalog files."""
    candidates: list[Path] = []
    if extra_catalogs:
        candidates.extend(p if p.is_absolute() else (repo_root / p) for p in extra_catalogs)
    for pattern in ("tools/*/planner_catalogs.json", "planner_catalogs.json"):
        for hit in sorted(repo_root.glob(pattern)):
            if hit.is_file() and hit not in candidates:
                candidates.append(hit)
    models: list[tuple[str, str]] = []
    for path in candidates:
        try:
            data = json.loads(path.read_text(encoding="utf-8", errors="replace"))
        except (OSError, ValueError):
            continue
        try:
            src = str(path.relative_to(repo_root))
        except ValueError:
            src = str(path)
        aliases = data.get("hub_cli_curated_aliases") if isinstance(data, dict) else None
        if isinstance(aliases, dict):
            for _alias, entry in aliases.items():
                if isinstance(entry, dict) and isinstance(entry.get("hf"), str):
                    slug = entry["hf"].split(":", 1)[0].strip()
                    if "/" in slug and not _is_placeholder_or_local(slug):
                        models.append((slug, src))
    return models


def _crawl_site_surfaces(
    site_url: str,
    html: str,
    repo_root: Path,
    http_open: HttpOpener,
    timeout: float,
) -> list[tuple[Path, str]]:
    """Fetch same-origin JS bundles, llms.txt, llms-full.txt, and well-known agent skills."""
    parsed = urllib.parse.urlparse(site_url)
    origin = f"{parsed.scheme}://{parsed.netloc}"
    extra_urls: list[tuple[str, str]] = [
        (f"{origin}/llms.txt", ".txt"),
        (f"{origin}/llms-full.txt", ".txt"),
    ]
    for sm in re.finditer(r"""<script[^>]+src=["']([^"']+)["']""", html, re.I):
        raw_src = sm.group(1).strip()
        full_url = urllib.parse.urljoin(site_url, raw_src)
        sp = urllib.parse.urlparse(full_url)
        if sp.netloc == parsed.netloc and sp.path.endswith((".js", ".mjs")):
            extra_urls.append((full_url, ".js"))

    # Discover well-known agent skills index if published
    idx_url = f"{origin}/.well-known/agent-skills/index.json"
    idx_res = http_open(idx_url, "GET", {"User-Agent": "agent-policy-public-claims-gate/1.0"}, timeout)
    if idx_res.status == 200:
        try:
            idx_data = json.loads(idx_res.body.decode("utf-8", errors="replace"))
            skills = idx_data.get("skills", []) if isinstance(idx_data, dict) else []
            for sk in skills:
                if isinstance(sk, dict) and isinstance(sk.get("url"), str):
                    sk_url = urllib.parse.urljoin(origin + "/", sk["url"])
                    extra_urls.append((sk_url, ".md"))
        except ValueError:
            pass

    seen: set[str] = set()
    surfaces: list[tuple[Path, str, str]] = []
    for url, suffix in extra_urls:
        if url in seen:
            continue
        seen.add(url)
        res = http_open(url, "GET", {"User-Agent": "agent-policy-public-claims-gate/1.0"}, timeout)
        if res.status == 200 and res.body:
            # Ensure virtual path carries expected suffix for extractor
            vpath = Path(url if url.endswith(suffix) else f"{url}{suffix}")
            surfaces.append((vpath, url, res.body.decode("utf-8", errors="replace")))
    return surfaces


def audit_repo(
    *,
    repo_root: Path,
    docs: list[Path] | None = None,
    site_url: str | None = None,
    expected_version: str | None = None,
    expected_repo: str | None = None,
    hf_models: list[tuple[str, str]] | None = None,
    hf_catalogs: list[Path] | None = None,
    check_network: bool = True,
    opener: HttpOpener | None = None,
    timeout: float = 15.0,
) -> list[ClaimFinding]:
    http_open = opener or default_http_open
    doc_paths = discover_public_docs(repo_root, docs)
    merged: dict[str, list[tuple[str, str]]] = {
        "relative_links": [],
        "urls": [],
        "brew": [],
        "aur": [],
        "pypi": [],
        "npm": [],
        "docker": [],
        "docker_build_args": [],
        "installers": [],
    }
    for p in doc_paths:
        if not p.is_file():
            continue
        extracted = extract_claims(p, p.read_text(encoding="utf-8", errors="replace"), repo_root)
        for k, vals in extracted.items():
            merged[k].extend(vals)

    findings: list[ClaimFinding] = []
    findings.extend(check_security_md_ownership(repo_root, expected_repo=expected_repo))
    if site_url and check_network:
        site_res = http_open(site_url, "GET", {"User-Agent": "agent-policy-public-claims-gate/1.0"}, timeout)
        if site_res.status != 200:
            findings.append(
                ClaimFinding("site", site_url, "site_url", False, "P0", f"HTTP {site_res.status}", f"Live site unreachable ({site_res.error})")
            )
        else:
            findings.append(ClaimFinding("site", site_url, "site_url", True, "OK", "HTTP 200", "Live site reachable"))
            html = site_res.body.decode("utf-8", errors="replace")
            extracted_site = extract_claims(Path(site_url), html, repo_root, source_label=site_url)
            for k in ("urls", "brew", "aur", "pypi", "npm", "docker", "docker_build_args", "installers"):
                merged[k].extend(extracted_site[k])
            for vpath, url_label, body in _crawl_site_surfaces(site_url, html, repo_root, http_open, timeout):
                ext_extra = extract_claims(vpath, body, repo_root, source_label=url_label)
                for k in ("brew", "aur", "pypi", "npm", "docker", "docker_build_args", "installers"):
                    merged[k].extend(ext_extra[k])

    resolved_hf = list(hf_models) if hf_models is not None else discover_hf_models(repo_root, hf_catalogs)

    # Deduplicate by (kind, claim) preserving first source
    def dedup(items: list[tuple[str, str]]) -> list[tuple[str, str]]:
        seen: set[str] = set()
        out: list[tuple[str, str]] = []
        for claim, src in items:
            if claim not in seen:
                seen.add(claim)
                out.append((claim, src))
        return out

    for target, src in dedup(merged["relative_links"]):
        findings.append(check_relative_link(target, src, repo_root))
    for arg_name, src in dedup(merged["docker_build_args"]):
        findings.append(check_docker_build_arg(arg_name, src, repo_root))

    if not check_network:
        return findings

    tasks: list[Callable[[], ClaimFinding]] = []
    for url, src in dedup(merged["installers"]):
        tasks.append(lambda u=url, s=src: check_url(u, s, http_open, timeout, strict=True))
    for spec, src in dedup(merged["brew"]):
        tasks.append(lambda sp=spec, s=src: check_brew_formula(sp, s, http_open, timeout, expected_version))
    for pkg, src in dedup(merged["aur"]):
        tasks.append(lambda pk=pkg, s=src: check_aur_package(pk, s, http_open, timeout))
    for pkg, src in dedup(merged["pypi"]):
        tasks.append(lambda pk=pkg, s=src: check_pypi_package(pk, s, http_open, timeout, expected_version))
    for pkg, src in dedup(merged["npm"]):
        tasks.append(lambda pk=pkg, s=src: check_npm_package(pk, s, http_open, timeout, expected_version))
    for img, src in dedup(merged["docker"]):
        tasks.append(lambda im=img, s=src: check_docker_image(im, s, http_open, timeout))
    for slug, src in dedup(resolved_hf):
        tasks.append(lambda sl=slug, s=src: check_hf_model(sl, s, http_open, timeout))
    installer_urls = {u for u, _ in merged["installers"]}
    for url, src in dedup(merged["urls"]):
        if url in installer_urls:
            continue
        tasks.append(lambda u=url, s=src: check_url(u, s, http_open, timeout, strict=False))

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        futs = [pool.submit(fn) for fn in tasks]
        for fut in futs:
            findings.append(fut.result())

    return findings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify public claims and live release doors across a repo.")
    parser.add_argument("--repo", type=Path, default=Path("."), help="Repository root directory")
    parser.add_argument("--doc", dest="docs", action="append", type=Path, default=[], help="Explicit doc(s) to scan")
    parser.add_argument("--site-url", default="", help="Optional live website URL to fetch and audit")
    parser.add_argument("--version", default="", help="Expected live release version (e.g. 1.0.0 or v1.0.0)")
    parser.add_argument("--hf-catalog", dest="hf_catalogs", action="append", type=Path, default=[], help="Extra JSON catalog(s) with curated HF model slugs")
    parser.add_argument("--pr-title", default="", help="Optional public PR title to check for internal process leaks / slop")
    parser.add_argument("--pr-body-file", type=Path, default=None, help="Optional PR body markdown file to check for internal process leaks / slop")
    parser.add_argument("--commit-range", default="", help="Optional git commit range (e.g. origin/main..HEAD) to check commit messages")
    parser.add_argument("--offline", action="store_true", help="Check relative links, SECURITY.md, Dockerfile args, and public text only (no HTTP requests)")
    parser.add_argument("--timeout", type=float, default=15.0, help="Per-request HTTP timeout in seconds")
    parser.add_argument("--json", action="store_true", help="Emit structured JSON report")
    args = parser.parse_args(argv)

    repo_root = args.repo.resolve()
    if not repo_root.is_dir():
        print(f"ERROR: repo directory not found: {repo_root}", file=sys.stderr)
        return 2

    findings = audit_repo(
        repo_root=repo_root,
        docs=args.docs or None,
        site_url=args.site_url or None,
        expected_version=args.version or None,
        hf_catalogs=args.hf_catalogs or None,
        check_network=not args.offline,
        timeout=args.timeout,
    )
    if args.pr_title:
        findings.extend(check_public_text_discipline(args.pr_title, "pr:title"))
    if args.pr_body_file is not None:
        if not args.pr_body_file.is_file():
            print(f"ERROR: PR body file not found: {args.pr_body_file}", file=sys.stderr)
            return 2
        findings.extend(
            check_public_text_discipline(args.pr_body_file.read_text(encoding="utf-8", errors="replace"), str(args.pr_body_file))
        )
    if args.commit_range:
        proc = subprocess.run(
            ["git", "-C", str(repo_root), "log", "--format=%H%x1f%B%x1e", args.commit_range],
            capture_output=True,
            text=True,
            timeout=30,
        )
        if proc.returncode != 0:
            print(f"ERROR: git log failed for range {args.commit_range}: {proc.stderr.strip()}", file=sys.stderr)
            return 2
        for rec in proc.stdout.split("\x1e"):
            rec = rec.strip()
            if not rec or "\x1f" not in rec:
                continue
            sha, msg = rec.split("\x1f", 1)
            findings.extend(check_public_text_discipline(msg, f"commit:{sha[:8]}"))
    failed = [f for f in findings if not f.ok]
    warns = [f for f in findings if f.ok and f.severity == "WARN"]

    if args.json:
        print(
            json.dumps(
                {
                    "ok": len(failed) == 0,
                    "repo": str(repo_root),
                    "checked": len(findings),
                    "failed": len(failed),
                    "warnings": len(warns),
                    "findings": [asdict(f) for f in findings],
                },
                indent=2,
            )
        )
    else:
        for f in sorted(findings, key=lambda x: (x.ok, x.severity, x.kind, x.claim)):
            if not f.ok:
                print(f"[FAIL {f.severity}] {f.kind}: {f.claim} ({f.source}) -> {f.status}: {f.detail}")
            elif f.severity == "WARN":
                print(f"[WARN] {f.kind}: {f.claim} ({f.source}) -> {f.status}: {f.detail}")
        print(
            f"public-claims-gate: checked={len(findings)} failed={len(failed)} warnings={len(warns)}"
        )
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
