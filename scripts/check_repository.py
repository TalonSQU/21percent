#!/usr/bin/env python3
"""Offline checks for tracked documentation and SVG assets."""
from pathlib import Path
import re
import subprocess
import sys
import xml.etree.ElementTree as ET

from resource_inventory import tracked_root_violations, tracked_ignore_violations

ROOT = Path(__file__).resolve().parents[1]
TRACKED = set(subprocess.check_output(
    ["git", "ls-files", "-z"], cwd=ROOT
).decode("utf-8").rstrip("\0").split("\0"))
root_violations = tracked_root_violations(TRACKED)
if root_violations:
    print(f"ROOT_LAYOUT_REVIEW: {root_violations} tracked paths outside canonical root; "
          "review resource_inventory.py root contract", file=sys.stderr)
    sys.exit(1)
ignored_violations = tracked_ignore_violations(ROOT)
if ignored_violations:
    print(f"TRACKED_IGNORE_REVIEW: {ignored_violations} indexed paths match "
          "repository root .gitignore; review before reading file contents", file=sys.stderr)
    sys.exit(1)
print("PASS: canonical tracked root layout and repository ignore policy")

REQUIRED = {
    "README.md", "VERSION", "CHANGELOG.md", "ROADMAP.md", "AGENTS.md", "assets/README.md", "assets/catalog.json", "scripts/asset_catalog.py", "scripts/test_asset_catalog.py",
    "CONTRIBUTING.md", "CODE_OF_CONDUCT.md", "SECURITY.md",
    "docs/PUBLISHING.md", "docs/DESIGN.md", "docs/VERSIONING.md", "docs/ECOSYSTEM.md", "docs/MAXIMUS.md", "docs/EASTER_EGGS.md", "docs/portal/ecosystem.json", "docs/portal/easter-eggs.json", "scripts/build_ecosystem.mjs", "docs/portal/maximus.json", "scripts/build_maximus.mjs", "docs/universe/index.html", "docs/404.html", "docs/portal/universe.mjs", "docs/oasis/index.html", "docs/portal/oasis.mjs", "docs/portal/oasis-model.mjs", "docs/portal/theme-controls.mjs", "bot/maximus.mjs", "bot/telegram.mjs", "scripts/maximus.test.mjs",
    "research/METHOD.md", "research/README.md", "research/ruble-version.txt", "practice/README.md", "practice/04-deposit.md", "practice/05-loan.md", "practice/06-financial-goal.md", "practice/07-savings-scenarios.md", "events/README.md",
    "projects/README.md", "assets/brand/hero.svg", "assets/brand/atlas.svg",
    "assets/brand/mark.svg", "assets/brand/signature.svg",
    "assets/brand/research.svg", "assets/brand/practice.svg",
    "assets/brand/experiments.svg", "assets/brand/community.svg",
    ".github/workflows/quality.yml", "scripts/build_signal_motion.mjs",
    "assets/brand/signal-motion.gif", "assets/brand/signal-motion-light.gif", "assets/brand/portal-entry.svg",
    "docs/index.html", "docs/.nojekyll", "docs/PORTAL.md",
    "scripts/check_public_portal.py", ".github/workflows/portal-public.yml",
    "docs/portal/style.css", "docs/portal/content.mjs", "docs/portal/calculations.mjs",
    "docs/portal/app.mjs", "docs/portal/previews.mjs", "scripts/build_portal_previews.mjs", "scripts/build_research_catalog.mjs", "scripts/build_practice_index.mjs", "scripts/practice_exercises.mjs", "docs/portal/icon.svg", "docs/portal/club-icon.svg", "docs/portal/brand.css", "docs/portal/brand-motion.css", "docs/portal/brand-icons.mjs", "docs/portal/icon-paths.mjs",
    "docs/portal/mascot.svg", "docs/portal/maximus-poster.webp", "docs/portal/maximus-icon.webp", "docs/portal/maximus-avatar.png", "docs/portal/maximus-welcome.png", "design/references/mascots/raccoon.webp", "design/references/mascots/squirrel.webp", "design/references/mascots/legacy-avatar.png", "design/references/mascots/legacy-welcome.png", "design/references/mascots/README.md", "scripts/build_maximus_assets.py", "docs/portal/pixel-pattern.svg", "docs/portal/achievements/first-investment.svg", "docs/portal/achievements/portfolio-strategist.svg", "docs/portal/achievements/club-member.svg", "docs/portal/achievements/ai-practitioner.svg", "docs/portal/achievements/hackathon.svg", "docs/portal/achievements/initiative-leader.svg", "docs/portal/theme.js", "scripts/build_brand_icons.mjs", "assets/brand/logo-dark.svg", "assets/brand/logo-light.svg", "assets/brand/logo-mono.svg", "assets/brand/mark-light.svg", "assets/brand/hero-dark.svg", "scripts/portal.test.mjs",
    "scripts/build_social_preview.mjs", "scripts/check_social_preview.py", "docs/portal/social-preview.png", "docs/portal/social-preview-dark.png", "docs/portal/avatar-light.png", "docs/portal/avatar-dark.png", "scripts/import_design_references.py", "design/references/pixel-signal/SHA256SUMS.txt",
    "design/references/signal-room/SHA256SUMS.txt", "design/references/signal-room/signal-room-light.webp", "design/references/signal-room/signal-room-dark.webp",
    "design/references/pixel-signal/light.png", "design/references/pixel-signal/dark.png",
    "scripts/repository_maintenance.py", "scripts/test_repository_maintenance.py", ".github/workflows/repository-maintenance.yml",
    "scripts/check_portal_browser.py", "scripts/check_portal_visual.py", "scripts/build_design_review.py", "scripts/portal_browser_test.html",
    "scripts/build_ruble_offline.mjs", "scripts/check_ruble_offline.py", "docs/ruble/offline.html",
}
LINKS = re.compile(r'\]\(([^)\s]+)\)|\b(?:src|href)="([^"]+)"')
ERRORS = []
# Reject stale owner references across the tracked tree, including generated files.
# The single historical attribution is factual evidence, not an active URL.
legacy = b"sashido" + b"01"
for name in sorted(TRACKED):
    data = (ROOT / name).read_bytes().lower()
    if name == "reports/DAILY-2026-12-04.md":
        data = data.replace("аккаунт ".encode("utf-8") + legacy, b"", 1)
    if legacy in data:
        ERRORS.append(f"{name}: obsolete repository owner reference")
print(f"Checked {len(TRACKED)} tracked files for obsolete owner references")
for missing in sorted(REQUIRED - TRACKED):
    ERRORS.append(f"Missing tracked path: {missing}")
for name in sorted(TRACKED):
    if not name.endswith((".md", ".svg")):
        continue
    path = ROOT / name
    try:
        content = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        ERRORS.append(f"{name}: {exc}")
        continue
    if name.endswith(".md"):
        for match in LINKS.finditer(content):
            target = match.group(1) or match.group(2)
            if target.startswith(("#", "https://", "http://", "mailto:")):
                continue
            relative = target.split("#", 1)[0]
            try:
                resolved = (path.parent / relative).resolve().relative_to(ROOT)
            except ValueError:
                ERRORS.append(f"{name}: link escapes repository: {target}")
                continue
            if resolved.as_posix() not in TRACKED:
                ERRORS.append(f"{name}: unresolved link: {target}")
    else:
        try:
            root = ET.fromstring(content)
            if root.tag != "{http://www.w3.org/2000/svg}svg":
                ERRORS.append(f"{name}: missing SVG namespace")
            if not root.get("viewBox"):
                ERRORS.append(f"{name}: missing viewBox")
            if root.find("{http://www.w3.org/2000/svg}title") is None:
                ERRORS.append(f"{name}: missing title")
            if name.startswith("assets/brand/"):
                if root.find("{http://www.w3.org/2000/svg}desc") is None:
                    ERRORS.append(f"{name}: missing description")
                if root.get("role") != "img" or not root.get("aria-labelledby"):
                    ERRORS.append(f"{name}: missing accessible name metadata")
                if path.stat().st_size > 250_000:
                    ERRORS.append(f"{name}: SVG exceeds 250 kB budget")
                if "animation:" in content and "prefers-reduced-motion" not in content:
                    ERRORS.append(f"{name}: animation has no reduced-motion fallback")
            for node in root.iter():
                if node.tag.rsplit("}", 1)[-1] in {"script", "foreignObject"}:
                    ERRORS.append(f"{name}: forbidden SVG element")
                for key, value in node.attrib.items():
                    if key.rsplit("}", 1)[-1].lower().startswith("on"):
                        ERRORS.append(f"{name}: forbidden event handler")
                    if key.rsplit("}", 1)[-1] == "href" and not value.startswith("#"):
                        ERRORS.append(f"{name}: external SVG reference")
        except ET.ParseError as exc:
            ERRORS.append(f"{name}: invalid XML: {exc}")

# Check HTML navigation, including fragments; previous validator only inspected Markdown/SVG.
from html.parser import HTMLParser
from urllib.parse import urlsplit, unquote
class Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.ids = set()
        self.urls = []
    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if values.get("id"):
            self.ids.add(values["id"])
        for attr in ("href", "src"):
            if values.get(attr):
                self.urls.append(values[attr])
pages = {}
for name in sorted(TRACKED):
    if name.startswith("docs/") and name.endswith(".html"):
        page = Page()
        page.feed((ROOT / name).read_text(encoding="utf-8"))
        pages[name] = page
for name, page in pages.items():
    for url in page.urls:
        parsed = urlsplit(url)
        if parsed.scheme or parsed.netloc:
            continue
        target = (ROOT / name).parent / unquote(parsed.path) if parsed.path else ROOT / name
        if target.is_dir():
            target = target / "index.html"
        try:
            relative = target.resolve().relative_to(ROOT).as_posix()
        except ValueError:
            ERRORS.append(f"{name}: HTML link escapes repository: {url}")
            continue
        if relative not in TRACKED:
            ERRORS.append(f"{name}: unresolved HTML link: {url}")
        elif parsed.fragment and relative in pages and unquote(parsed.fragment) not in pages[relative].ids:
            redirects = {"docs/ruble/detail.html", "docs/ruble/questions/index.html"}
            if relative not in redirects or unquote(parsed.fragment) not in pages["docs/ruble/index.html"].ids:
                ERRORS.append(f"{name}: unresolved HTML fragment: {url}")
print(f"Checked {len(pages)} HTML pages, {sum(len(p.urls) for p in pages.values())} href/src references")

try:
    version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        ERRORS.append("VERSION must contain X.Y.Z")
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    first = re.search(r"^## (\d+\.\d+\.\d+)\b", changelog, re.M)
    if not first or first.group(1) != version:
        ERRORS.append("VERSION and latest CHANGELOG entry differ")
except (OSError, UnicodeError) as exc:
    ERRORS.append(str(exc))
# Decode the fixed-width LZW independently and check the canonical final logo.
def check_motion(name, theme):
    gif = (ROOT / name).read_bytes()
    assert gif[:6] == b"GIF89a" and len(gif) < 1_800_000
    width = int.from_bytes(gif[6:8], "little")
    height = int.from_bytes(gif[8:10], "little")
    assert (width, height) == (640, 144)
    offset = 13 + 3 * (2 ** ((gif[10] & 7) + 1))
    frames = 0
    signatures = set()
    decoded_frames = []
    import hashlib
    while gif[offset] != 0x3B:
        assert gif[offset:offset+4] == bytes([0x21, 0xF9, 4, 4])
        assert int.from_bytes(gif[offset+4:offset+6], "little") == 10
        assert gif[offset+6:offset+8] == bytes([0, 0])
        offset += 8
        assert gif[offset] == 0x2C and gif[offset+9:offset+11] == bytes([0, 8])
        assert int.from_bytes(gif[offset+5:offset+7], "little") == width
        assert int.from_bytes(gif[offset+7:offset+9], "little") == height
        offset += 11
        packed = bytearray()
        while gif[offset]:
            size = gif[offset]
            offset += 1
            packed.extend(gif[offset:offset+size])
            offset += size
        offset += 1
        dictionary = {i: bytes([i]) for i in range(256)}
        previous = None
        next_code = 258
        decoded = bytearray()
        acc = bits = 0
        ended = False
        for value in packed:
            acc |= value << bits
            bits += 8
            if bits < 9:
                continue
            code = acc & 511
            acc >>= 9
            bits -= 9
            if code == 256:
                dictionary = {i: bytes([i]) for i in range(256)}
                previous = None
                next_code = 258
                continue
            if code == 257:
                ended = True
                break
            if code in dictionary:
                entry = dictionary[code]
            else:
                assert previous is not None and code == next_code
                entry = previous + previous[:1]
            decoded.extend(entry)
            if previous is not None:
                dictionary[next_code] = previous + entry[:1]
                next_code += 1
                assert next_code <= 511
            previous = entry
        assert ended and len(decoded) == width * height
        decoded_frames.append(bytes(decoded))
        signatures.add(hashlib.sha256(decoded).digest())
        frames += 1
    assert offset == len(gif) - 1 and frames == 28 and len(signatures) >= 15
    # Compare every pixel of the last frame against the actual vector mark.
    palette = {
        "dark": bytes([11,16,22,245,247,250,181,255,61]),
        "light": bytes([245,247,250,29,36,48,71,102,0]),
    }
    assert gif[13:22] == palette[theme]
    svg = ET.parse(ROOT / "assets/brand/logo-mono.svg")
    paths = svg.findall(".//{http://www.w3.org/2000/svg}path")
    assert len(paths) == 5
    expected = bytearray(width * height)
    initial = bytearray(width * height)
    for i, path in enumerate(paths):
        coords = re.findall(r"M(\d+) (\d+)h1v1h-1z", path.get("d", ""))
        assert coords
        color = 2 if i in (0,4) else 1
        for x,y in coords:
            x,y = 152+12*int(x),26+12*int(y)
            for row in range(y,y+12):
                start = row*width+x
                expected[start:start+12] = bytes([color])*12
                if i in (0,4):
                    initial[start:start+12] = bytes([color])*12
    assert decoded_frames[0] == initial
    assert decoded_frames[-1] == expected
    assert decoded_frames[10] == expected
    assert decoded_frames[16] != expected and decoded_frames[23] != expected
    print(f"PASS: {name}, 28 decoded frames, 2.8 seconds, canonical final logo")

try:
    check_motion("assets/brand/signal-motion.gif", "dark")
    check_motion("assets/brand/signal-motion-light.gif", "light")
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert readme.count("<details>") == readme.count("</details>") == 9
    assert readme.count("<summary>") == readme.count("</summary>") == 9
    print("PASS: 9 disclosure panels")
except (AssertionError, IndexError, OSError, ValueError, ET.ParseError) as exc:
    ERRORS.append(f"Motion or interactive panels invalid: {exc}")
try:
    subprocess.run([sys.executable, str(ROOT / "scripts/import_design_references.py")], cwd=ROOT, check=True)
except (OSError, subprocess.CalledProcessError) as exc:
    ERRORS.append(f"Design references invalid: {exc}")
if ERRORS:
    print("\n".join(ERRORS), file=sys.stderr)
    sys.exit(1)
print(f"PASS: {len(TRACKED)} tracked files; links, SVG, version and required paths checked")
