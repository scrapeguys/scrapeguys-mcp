#!/usr/bin/env python3
"""Validate the ChatGPT plugin package in chatgpt-plugin/ and build its ZIP.

    python3 scripts/build_chatgpt_plugin.py               # validate, then write the ZIP
    python3 scripts/build_chatgpt_plugin.py --check-urls  # also fetch the listing URLs and
                                                          # compare mcp.json with the live
                                                          # OAuth metadata (needs network)

Writes dist/scrapeguys-chatgpt-plugin.zip, with plugin.json, mcp.json, skills/ and assets/ at
the root of the ZIP (not inside a folder), which is the Agent Plugins layout OpenAI's plugin
submission expects (https://developers.openai.com/plugins/deploy/submission). SUBMISSION.md
stays out of the ZIP: it is the owner's checklist for the submission portal.

The checks follow the limits in OpenAI's submission guide. Standard library only.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import http.client
import json
import posixpath
import re
import struct
import sys
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "chatgpt-plugin"
DEFAULT_OUT = ROOT / "dist" / "scrapeguys-chatgpt-plugin.zip"

PLUGIN_SCHEMA = "https://agent-plugins.org/schemas/1.0.0/plugin.schema.json"
MCP_SCHEMA = "https://agent-plugins.org/schemas/1.0.0/mcp.schema.json"
MCP_URL = "https://api.scrapeguys.com/mcp"
OAUTH_METADATA = "https://api.scrapeguys.com/.well-known/oauth-authorization-server"

#: What goes in the ZIP: these files and directories of chatgpt-plugin/, nothing else.
PACKAGE = ("plugin.json", "mcp.json", "skills", "assets")

#: The tools the hosted server offers. A test case naming any other is a typo.
KNOWN_TOOLS = {
    "list_sources", "get_account_context", "check_usage", "search_flights",
    "get_fare_families", "get_flight_checkout_breakdown", "get_hotel_rates", "get_google_hotel_prices", "rate_shop",
    "search_destination", "get_hotel_details", "resolve_hotel", "scrape_url",
    "get_pending_result", "list_models", "describe_model", "query_records", "get_record",
    "aggregate_records",
}

#: Text that must not appear in the package or SUBMISSION.md (case-insensitive): plan pricing
#: and promotions (plugin guidelines 1.3).
FORBIDDEN = [
    r"free\s+credits", r"/\s*month", r"per\s+month",
    r"\bupgrade", r"free\s+trial", r"\bdiscount", r"\$\s*\d", r"plans?\s+from",
]

#: Terms the listing must not use, as the SHA-256 of a lowercased word, or of two adjacent words
#: joined by one space. Words are runs of [a-z0-9] in the lowercased text, so punctuation between
#: two words (a hyphen, an underscore) still makes them a pair.
FORBIDDEN_WORD_HASHES = {
    "dfc08cef155ec0da9e4d2fc9543b12e2a7ab5995cb6196fb5c7bdd22192a96db",
    "9ed142d60c4571b67f1468ef4f75950a60a1d8dc1c38075cd0d13c80fea7aba5",
    "e931aac0a6a734c2d522d6379346d0855b738bf40bca4aee33f0aa0c82a34851",
    "e31ab643c44f7a0ec824b59d1194d60dac334200d845e61d2d289daa0f087ea4",
    "17373ca1c7634a4be4a13861a891abd975ec916caab8f3dcf5142fa4997d0b96",
    "1f841473cc885fc3f30036020f0d534e0b0d2aac32498b4238620ad6ea46b9a9",
    "6870a6e8236ad6249035fc2db70144410ea94f77aacbb16faff14512928ab9cb",
    "44dab8e5b4d0dd17c6cb306c9ad015f96633dce8157a7998e7c75150cd57e2c1",
    "2ed0da8c7434a130f7092703c761b03b03e60037becc31db89662a966e9c64e0",
    "e29ccc00b2e54f1d65d04843248a339769f4cab7a452ae21eab581b4e2e08b60",
    "db5c59b93f6cd5ed10e26b490d241c69ea98f854a3d0b8cfdbbda843b6148007",
}

MONTHS = {m: i for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july", "august", "september",
     "october", "november", "december"], start=1)}
#: "15 March 2027" or "12-13 March 2027" (the first day of a range is checked).
DATED = re.compile(r"\b(\d{1,2})(?:\s*[-–]\s*\d{1,2})?\s+([A-Za-z]+)\s+(\d{4})\b")

errors: list[str] = []
warnings: list[str] = []


def error(msg: str) -> None:
    errors.append(msg)


def check_text(where: str, value, limit: int, *, required: bool = True) -> None:
    if value is None:
        if required:
            error(f"{where}: missing")
        return
    if not isinstance(value, str) or not value.strip():
        error(f"{where}: must be a non-empty string")
    elif len(value) > limit:
        error(f"{where}: {len(value)} characters, at most {limit}")


def check_https(where: str, value, limit: int = 1024) -> None:
    check_text(where, value, limit)
    if isinstance(value, str) and (not value.startswith("https://") or "@" in value.split("/")[2]
                                   or "#" in value):
        error(f"{where}: must be an https URL without credentials or a fragment: {value!r}")


def png_size(path: Path) -> tuple[int, int]:
    head = path.read_bytes()[:24]
    if head[:8] != b"\x89PNG\r\n\x1a\n" or head[12:16] != b"IHDR":
        raise ValueError("not a PNG")
    return struct.unpack(">II", head[16:24])


def packed_ref(rel: str, packed: set[str]) -> str | None:
    """The packed file a ./ reference names (its path in the ZIP), or None if it names none.

    A reference with a `..` part is never resolved, even one that would land back inside."""
    if not rel.startswith("./") or "\\" in rel:
        return None
    parts = rel[2:].split("/")
    if ".." in parts:
        return None
    norm = posixpath.normpath(rel[2:])
    return norm if norm in packed else None


def check_refs(name: str, node, packed: set[str], path: str = "") -> None:
    """Every ./ (or ../) path in a manifest must be one of the files that go in the ZIP."""
    if isinstance(node, dict):
        for key, value in node.items():
            check_refs(name, value, packed, f"{path}.{key}" if path else key)
    elif isinstance(node, list):
        for i, value in enumerate(node):
            check_refs(name, value, packed, f"{path}[{i}]")
    elif isinstance(node, str) and node.startswith(("./", "../")):
        if packed_ref(node, packed) is None:
            error(f"{name} {path}: {node!r} is not a file in the package")


def check_icon(where: str, rel, packed: set[str]) -> None:
    if not isinstance(rel, str) or not rel.startswith(("./", "../")):
        error(f"{where}: must be a ./-relative path, got {rel!r}")
        return
    ref = packed_ref(rel, packed)
    if ref is None:
        return  # check_refs reports it
    path = PLUGIN / ref
    if path.stat().st_size > 5 * 1024 * 1024:
        error(f"{where}: {rel} is over 5 MiB")
    try:
        w, h = png_size(path)
    except ValueError:
        error(f"{where}: {rel} is not a PNG (this script only measures PNGs)")
        return
    if w != h or w < 48 or w > 4096:
        error(f"{where}: {rel} is {w}x{h}; it must be square, 48 to 4096 px")


def luminance(hex_color: str) -> float:
    def channel(c: int) -> float:
        c = c / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (int(hex_color[i:i + 2], 16) for i in (1, 3, 5))
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def contrast(a: str, b: str) -> float:
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def check_color(where: str, value, against: str) -> None:
    if value is None:
        return
    if not isinstance(value, str) or not re.fullmatch(r"#[0-9A-Fa-f]{6}", value):
        error(f"{where}: must be #RRGGBB, got {value!r}")
    elif contrast(value, against) < 2:
        error(f"{where}: {value} has {contrast(value, against):.2f}:1 contrast against "
              f"{against}; at least 2:1 is required")


def check_dates(where: str, text: str, earliest: dt.date) -> None:
    for day, month, year in DATED.findall(text):
        if month.lower() not in MONTHS:
            continue
        try:
            date = dt.date(int(year), MONTHS[month.lower()], int(day))
        except ValueError:
            error(f"{where}: {day} {month} {year} is not a date")
            continue
        if date < earliest:
            error(f"{where}: {date} is before {earliest}. A reviewer runs this prompt after "
                  "submission, so move it later")


def frontmatter(path: Path) -> dict[str, str]:
    text = path.read_text(encoding="utf-8")
    match = re.match(r"---\n(.*?)\n---\n", text, re.S)
    if not match:
        return {}
    fields = {}
    for line in match.group(1).splitlines():
        key, sep, value = line.partition(":")
        if sep and not line.startswith(" "):
            fields[key.strip()] = value.strip().strip('"\'')
    return fields


def find_keys(node, names: set[str], path: str = "") -> list[str]:
    found = []
    if isinstance(node, dict):
        for key, value in node.items():
            here = f"{path}.{key}" if path else key
            if key in names:
                found.append(here)
            found += find_keys(value, names, here)
    elif isinstance(node, list):
        for i, value in enumerate(node):
            found += find_keys(value, names, f"{path}[{i}]")
    return found


def validate_plugin(manifest: dict, earliest: dt.date, packed: set[str]) -> None:
    if manifest.get("$schema") != PLUGIN_SCHEMA:
        error(f"plugin.json $schema: must be {PLUGIN_SCHEMA}")
    name = manifest.get("name")
    if not isinstance(name, str) or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", name) \
            or len(name) > 64:
        error("plugin.json name: lowercase letters, numbers and single hyphens, at most 64")
    if not re.fullmatch(r"\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.-]+)?", str(manifest.get("version"))):
        error("plugin.json version: a semantic version such as 1.0.0 is required to submit")
    check_text("plugin.json description", manifest.get("description"), 4000, required=False)
    if len(manifest.get("keywords") or []) > 25:
        error("plugin.json keywords: at most 25")
    author = manifest.get("author") or {}
    check_text("plugin.json author.name", author.get("name"), 120, required=False)
    if author.get("url") is not None:
        check_https("plugin.json author.url", author.get("url"), 2048)
    if manifest.get("homepage") is not None:
        check_https("plugin.json homepage", manifest.get("homepage"), 2048)

    openai = (manifest.get("extensions") or {}).get("com.openai")
    if not isinstance(openai, dict):
        error("plugin.json: extensions.com.openai is missing")
        return
    for banned in ("apps", "hooks"):
        if banned in openai:
            error(f"plugin.json extensions.com.openai.{banned}: app references and lifecycle "
                  "hooks cannot be submitted")
    for hit in find_keys(manifest, {"test_credentials", "reviewer_instructions"}):
        error(f"plugin.json {hit}: never in the ZIP; enter it in the dashboard's Review details")

    ui = openai.get("interface") or {}
    where = "plugin.json interface"
    check_text(f"{where}.displayName", ui.get("displayName"), 30)
    check_text(f"{where}.shortDescription", ui.get("shortDescription"), 30)
    check_text(f"{where}.longDescription", ui.get("longDescription"), 4000)
    check_text(f"{where}.developerName", ui.get("developerName"), 80)
    check_text(f"{where}.category", ui.get("category"), 80)
    if author.get("name") and author.get("name") != ui.get("developerName"):
        error("plugin.json author.name must equal interface.developerName")
    caps = ui.get("capabilities")
    if caps is not None:
        if not isinstance(caps, list) or len(caps) > 20:
            error(f"{where}.capabilities: a list of at most 20")
        else:
            for i, cap in enumerate(caps):
                check_text(f"{where}.capabilities[{i}]", cap, 120)
    for field in ("websiteURL", "supportURL", "privacyPolicyURL", "termsOfServiceURL"):
        check_https(f"{where}.{field}", ui.get(field))
    prompts = ui.get("defaultPrompt")
    prompts = [prompts] if isinstance(prompts, str) else (prompts or [])
    if len(prompts) > 3 or len(set(prompts)) != len(prompts):
        error(f"{where}.defaultPrompt: at most 3 unique prompts")
    for i, prompt in enumerate(prompts):
        check_text(f"{where}.defaultPrompt[{i}]", prompt, 128)
        if "@" in str(prompt):
            error(f"{where}.defaultPrompt[{i}]: no @mentions")
        check_dates(f"{where}.defaultPrompt[{i}]", str(prompt), earliest)
    check_color(f"{where}.brandColor", ui.get("brandColor"), "#FFFFFF")
    check_color(f"{where}.brandColorDark", ui.get("brandColorDark"), "#212121")
    for field in ("logo", "composerIcon"):
        if ui.get(field) is None:
            error(f"{where}.{field}: required to submit")
    for field in ("logo", "logoDark", "composerIcon", "composerIconDark"):
        if ui.get(field) is not None:
            check_icon(f"{where}.{field}", ui.get(field), packed)

    skill = openai.get("onboardingSkill")
    if skill is not None:
        ref = packed_ref(skill, packed) if isinstance(skill, str) else None
        if (ref is None and not str(skill).startswith(("./", "../"))) \
                or (ref is not None and not re.fullmatch(r"skills/[^/]+/SKILL\.md", ref)):
            # A ./ path outside the package is check_refs' to report.
            error(f"plugin.json onboardingSkill: {skill!r} is not a packaged skills/*/SKILL.md")

    review = openai.get("review") or {}
    cases = review.get("test_cases") or {}
    positive, negative = cases.get("positive") or [], cases.get("negative") or []
    if len(positive) != 5 or len(negative) != 3:
        error(f"review.test_cases: initial review needs exactly 5 positive and 3 negative "
              f"cases, found {len(positive)} and {len(negative)}")
    for kind, items in (("positive", positive), ("negative", negative)):
        for i, case in enumerate(items):
            at = f"review.test_cases.{kind}[{i}]"
            check_text(f"{at}.description", case.get("description"), 4000)
            check_text(f"{at}.prompt", case.get("prompt"), 4000)
            if kind == "positive":
                check_text(f"{at}.expected_behavior", case.get("expected_behavior"), 4000)
                check_text(f"{at}.tools_triggered", case.get("tools_triggered"), 4000)
                tools = {t.strip() for t in str(case.get("tools_triggered") or "").split(",")}
                for tool in sorted(tools - KNOWN_TOOLS - {""}):
                    error(f"{at}.tools_triggered: unknown tool {tool!r}")
                check_dates(f"{at}.prompt", str(case.get("prompt")), earliest)
    if review.get("demo_recording_url") is None:
        warnings.append("review.demo_recording_url is not in plugin.json: enter the demo "
                        "recording URL in the dashboard's Review details before submitting")
    else:
        check_https("review.demo_recording_url", review.get("demo_recording_url"), 2048)
    check_text("publication.release_notes",
               (openai.get("publication") or {}).get("release_notes"), 4000)


def validate_mcp(config: dict) -> None:
    if config.get("$schema") != MCP_SCHEMA:
        error(f"mcp.json $schema: must be {MCP_SCHEMA}")
    servers = config.get("mcpServers") or {}
    if len(servers) != 1:
        error(f"mcp.json: exactly one MCP server, found {len(servers)}")
        return
    (key, server), = servers.items()
    at = f"mcp.json mcpServers.{key}"
    if server.get("type") != "streamable-http":
        error(f"{at}.type: must be streamable-http (a remote server)")
    if server.get("url") != MCP_URL:
        error(f"{at}.url: must be {MCP_URL}")
    if server.get("headers"):
        error(f"{at}.headers: public submissions cannot send fixed headers")
    auth = ((server.get("extensions") or {}).get("com.openai") or {}).get("auth") or {}
    if auth.get("type") != "oauth":
        error(f"{at} auth.type: must be oauth (users sign in with their ScrapeGuys account)")
    for field in ("authorizationUrl", "tokenUrl", "registrationUrl"):
        check_https(f"{at} auth.{field}", auth.get(field))
    if auth.get("client") != {"mode": "dcr"}:
        error(f"{at} auth.client: must be exactly {{\"mode\": \"dcr\"}}")
    for hit in find_keys(config, {"clientSecret", "client_secret", "apiKey", "api_key", "token",
                                  "privateKey"}):
        error(f"mcp.json {hit}: no secrets in the package")


def scan_forbidden(paths: list[Path]) -> None:
    for path in paths:
        if path.suffix.lower() not in {".json", ".md", ".txt", ".yaml", ".yml"}:
            continue
        text = path.read_text(encoding="utf-8")
        for pattern in FORBIDDEN:
            for match in re.finditer(pattern, text, re.I):
                error(f"{path.relative_to(ROOT)}: forbidden text {match.group(0)!r}")
        words = re.findall(r"[a-z0-9]+", text.lower())
        terms = set(words) | {f"{a} {b}" for a, b in zip(words, words[1:])}
        for term in sorted(terms):
            if hashlib.sha256(term.encode()).hexdigest() in FORBIDDEN_WORD_HASHES:
                error(f"{path.relative_to(ROOT)}: a term the listing must not use "
                      f"({term[:2]}...)")


def check_submission_doc(manifest: dict) -> None:
    doc = PLUGIN / "SUBMISSION.md"
    if not doc.is_file():
        error("chatgpt-plugin/SUBMISSION.md is missing")
        return
    text = doc.read_text(encoding="utf-8")
    openai = (manifest.get("extensions") or {}).get("com.openai") or {}
    cases = (openai.get("review") or {}).get("test_cases") or {}
    for kind in ("positive", "negative"):
        for i, case in enumerate(cases.get(kind) or []):
            if case.get("prompt") and case["prompt"] not in text:
                error(f"SUBMISSION.md does not show test_cases.{kind}[{i}].prompt as it is in "
                      "plugin.json; keep the two in step")


def fetch(url: str) -> tuple[int | None, bytes, str]:
    """(HTTP status, body, what happened): status None when no HTTP answer came back."""
    request = urllib.request.Request(url, headers={"User-Agent": "plugin-package-check"})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.status, response.read(), f"HTTP {response.status}"
    except urllib.error.HTTPError as exc:
        return exc.code, b"", f"HTTP {exc.code}"
    except urllib.error.URLError as exc:
        return None, b"", f"no answer ({exc.reason})"
    except (TimeoutError, OSError, ValueError, http.client.HTTPException) as exc:
        return None, b"", f"no answer ({type(exc).__name__}: {exc})"


def check_urls(manifest: dict, config: dict) -> None:
    openai = (manifest.get("extensions") or {}).get("com.openai") or {}
    ui = openai.get("interface") or {}
    for field in ("websiteURL", "supportURL", "privacyPolicyURL", "termsOfServiceURL"):
        url = ui.get(field)
        if not isinstance(url, str) or not url:
            print(f"  {field:18} missing")
            error(f"{field} is missing from plugin.json; nothing to fetch")
            continue
        status, _, outcome = fetch(url)
        print(f"  {field:18} {url}  {outcome}")
        if status != 200:
            error(f"{field} {url}: {outcome}")
    status, body, outcome = fetch(OAUTH_METADATA)
    if status != 200:
        error(f"{OAUTH_METADATA}: {outcome}")
        return
    try:
        meta = json.loads(body)
    except ValueError:
        error(f"{OAUTH_METADATA} did not answer JSON")
        return
    if not isinstance(meta, dict):
        error(f"{OAUTH_METADATA} did not answer a JSON object")
        return
    servers = list((config.get("mcpServers") or {}).values())
    if len(servers) != 1 or not isinstance(servers[0], dict):
        return  # validate_mcp reports it
    auth = ((servers[0].get("extensions") or {}).get("com.openai") or {}).get("auth") or {}
    for field, key in (("authorizationUrl", "authorization_endpoint"),
                       ("tokenUrl", "token_endpoint"),
                       ("registrationUrl", "registration_endpoint")):
        ok = auth.get(field) == meta.get(key)
        print(f"  {field:18} {auth.get(field)}  {'matches' if ok else 'DIFFERS from'} {key}")
        if not ok:
            error(f"mcp.json auth.{field} is {auth.get(field)!r}; the server's metadata says "
                  f"{meta.get(key)!r}")


def package_files() -> list[Path]:
    """The regular files that go in the ZIP. A symlink anywhere under the package is an error
    and is left out, with whatever is under it."""
    files = []
    for name in PACKAGE:
        path = PLUGIN / name
        if path.is_symlink():
            error(f"chatgpt-plugin/{name}: a symlink; the package takes regular files only")
        elif path.is_file():
            files.append(path)
        elif path.is_dir():
            for p in sorted(path.rglob("*")):
                rel = p.relative_to(PLUGIN)
                if p.is_symlink():
                    error(f"chatgpt-plugin/{rel.as_posix()}: a symlink; the package takes "
                          "regular files only")
                elif p.is_file() and not any(part.startswith(".") for part in rel.parts) \
                        and not any((PLUGIN / parent).is_symlink() for parent in rel.parents):
                    files.append(p)
        else:
            error(f"chatgpt-plugin/{name} is missing")
    return files


def write_zip(files: list[Path], out: Path) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in files:
            info = zipfile.ZipInfo(path.relative_to(PLUGIN).as_posix(), (2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            archive.writestr(info, path.read_bytes())


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--check-urls", action="store_true",
                        help="fetch the listing URLs and the server's OAuth metadata")
    parser.add_argument("--min-lead-days", type=int, default=14,
                        help="dated test prompts must be at least this many days ahead "
                             "(default 14), so they are still in the future during review")
    args = parser.parse_args()

    files = package_files()
    packed = {path.relative_to(PLUGIN).as_posix() for path in files}
    manifest = json.loads((PLUGIN / "plugin.json").read_text(encoding="utf-8"))
    config = json.loads((PLUGIN / "mcp.json").read_text(encoding="utf-8"))
    earliest = dt.date.today() + dt.timedelta(days=args.min_lead_days)

    validate_plugin(manifest, earliest, packed)
    validate_mcp(config)
    check_refs("plugin.json", manifest, packed)
    check_refs("mcp.json", config, packed)
    skills = sorted((PLUGIN / "skills").glob("*/SKILL.md"))
    if not skills:
        error("skills/: no SKILL.md")
    for skill in skills:
        fields = frontmatter(skill)
        for field in ("name", "description"):
            if not fields.get(field):
                error(f"{skill.relative_to(ROOT)}: YAML header needs {field}")
    doc = PLUGIN / "SUBMISSION.md"
    scan_forbidden(files + ([doc] if doc.is_file() else []))
    check_submission_doc(manifest)
    if args.check_urls:
        print("URL checks:")
        check_urls(manifest, config)

    for msg in warnings:
        print(f"warning: {msg}")
    if errors:
        for msg in errors:
            print(f"error: {msg}", file=sys.stderr)
        print(f"{len(errors)} error(s); no ZIP written.", file=sys.stderr)
        return 1
    write_zip(files, args.out)
    print(f"wrote {args.out.relative_to(ROOT) if args.out.is_relative_to(ROOT) else args.out}:")
    with zipfile.ZipFile(args.out) as archive:
        for info in archive.infolist():
            print(f"  {info.file_size:8}  {info.filename}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
