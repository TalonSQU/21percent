#!/usr/bin/env python3
"""Check the deployed public portal, including module MIME and release consistency."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import time
from urllib.parse import urljoin, urlsplit
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from social_metadata import check_share_metadata

ROOT = Path(__file__).resolve().parents[1]
BASE = "https://talonsqu.github.io/21percent/"
ASSETS = {
    "": {"text/html"},
    "portal/style.css": {"text/css"},
    "portal/app.mjs": {"text/javascript", "application/javascript", "application/ecmascript", "text/ecmascript"},
    "portal/content.mjs": {"text/javascript", "application/javascript", "application/ecmascript", "text/ecmascript"},
    "portal/calculations.mjs": {"text/javascript", "application/javascript", "application/ecmascript", "text/ecmascript"},
    "portal/icon.svg": {"image/svg+xml"},
}
def check(condition, message):
    if not condition:
        raise ValueError(message)

def fetch(path, nonce=None, *, user_agent="21percent-public-portal-qa", expected_media=None):
    url = urljoin(BASE, path)
    headers = {"User-Agent": user_agent}
    if nonce is not None:
        url += ("&" if "?" in url else "?") + "qa=" + str(nonce)
        headers["Cache-Control"] = "no-cache"
    request = Request(url, headers=headers)
    with urlopen(request, timeout=12) as response:
        final = urlsplit(response.geturl())
        check(final.scheme == "https" and final.hostname == urlsplit(BASE).hostname
              and final.path.startswith("/21percent/"), "Unexpected redirect: " + response.geturl())
        check(response.status == 200, f"{path or '/'}: HTTP {response.status}")
        media = response.headers.get_content_type()
        check(media in (expected_media if expected_media is not None else ASSETS[urlsplit(path).path]), f"{path or '/'}: unexpected MIME {media}")
        body = response.read(2_000_001)
        check(0 < len(body) <= 2_000_000, f"{path or '/'}: invalid size")
        return body, media

# Test only the published portal; never fetch arbitrary URLs or send credentials.
SHARE_ROUTES = ("", "universe/", "oasis/")
SHARE_AGENTS = ("21percent-public-portal-qa", "TelegramBot (like TwitterBot)")
SHARE_IMAGE = "portal/social-preview-dark.png"


def share_targets(extra_url=None):
    targets = [(route, route) for route in SHARE_ROUTES]
    targets.append(("", "?utm_source=chatgpt.com"))
    if extra_url:
        parsed = urlsplit(extra_url)
        base = urlsplit(BASE)
        routes = {base.path + route: route for route in SHARE_ROUTES}
        check(parsed.scheme == base.scheme and parsed.netloc == base.netloc
              and parsed.path in routes and not parsed.fragment
              and len(parsed.query) <= 1024 and not any(ord(c) < 32 or ord(c) == 127 for c in extra_url),
              "Share URL must be a public canonical portal route with optional query and no fragment")
        route = routes[parsed.path]
        path = route + ("?" + parsed.query if parsed.query else "")
        if (route, path) not in targets:
            targets.append((route, path))
    return targets


def probe_share(extra_url=None):
    targets = share_targets(extra_url)
    expected_dark = (ROOT / "docs" / SHARE_IMAGE).read_bytes()
    legacy_light = (ROOT / "docs/portal/social-preview.png").read_bytes()
    check(expected_dark != legacy_light, "Dark and light covers must differ")
    for agent in SHARE_AGENTS:
        for route, path in targets:
            body, _ = fetch(path, user_agent=agent, expected_media={"text/html"})
            expected = (ROOT / "docs" / route / "index.html").read_bytes()
            check(body == expected, "Share HTML differs from current checkout: " + (route or "/"))
            check_share_metadata(body.decode("utf-8"), BASE, route)
            print("SHARE_PAGE " + json.dumps({"route": route or "/", "query": "?" in path,
                "ua": agent, "sha256": hashlib.sha256(body).hexdigest(), "exact": True}), flush=True)
        body, _ = fetch(SHARE_IMAGE, user_agent=agent, expected_media={"image/png"})
        check(body == expected_dark and body != legacy_light, "Dark cover differs from current checkout")
        print("SHARE_IMAGE " + json.dumps({"ua": agent, "bytes": len(body),
            "sha256": hashlib.sha256(body).hexdigest(), "exact_dark": True}), flush=True)
    print("PASS: share HTTP readback; external service rendering requires separate acceptance", flush=True)


def check_home_contract(html):
    """The opening scene is navigation; approved lectures retain their permanent anchor."""
    check(re.search(r'<main id="main" class="shell">\s*<!-- signal-home:start -->\s*<section id="constellation" class="section signal-home"', html)
          and '<h1 id="signal-home-title">' in html, "Missing opening SIGNAL ROOM scene")
    check('<section id="research" class="section lecture-index"' in html
          and '<h2 id="research-title">Лекции</h2>' in html
          and 'id="research-catalog"' in html and 'id="research-feed"' in html and 'href="ruble/"' in html,
          "Missing permanent lecture contents")
    scene = re.search(r'<!-- signal-home:start -->(.*?)<!-- signal-home:end -->', html, re.S)
    check(scene is not None, "Missing generated home scene")
    scene = scene.group(1)
    check('id="signal-home-map"' in scene and 'data-layout="signal-room"' in scene
          and 'class="constellation-core"' in scene, "Missing home map")
    check('class="constellation-core-art" src="portal/signal-room/core-concept.webp" alt="" width="320" height="400"' in scene,
          "Missing approved concept core")
    links = re.findall(r'<a class="constellation-node" data-component="([^"]+)" href="([^"]+)"', scene)
    check(links == [("maximus", "#mascot"), ("arena", "universe/#component-arena"),
                    ("endurance", "#research"), ("matrix", "#practice"),
                    ("zion", "universe/#component-zion"), ("oasis", "oasis/")],
          "Public map destinations differ")
    check(all('id="' + target[1:] + '"' in html for _, target in links if target.startswith("#")),
          "Missing local map target")
    check(scene.count('class="signal-shortcut"') == 4, "Missing home shortcuts")
    check('<a class="button primary" href="#feed">Открыть ленту ↗</a>' in scene
          and '<strong>Лента клуба</strong><span>Анонсы и лекции</span>' in scene,
          "Missing direct feed access")
    feed = re.search(r'<!-- club-feed:start -->(.*?)<!-- club-feed:end -->', html, re.S)
    check(feed is not None, "Missing unified club feed")
    records = re.findall(r'data-feed-id="([^"]+)" data-feed-kind="([^"]+)" data-published="(\d{4}-\d{2}-\d{2})"', feed.group(1))
    check(len(records) == len({row[0] for row in records})
          and [row[2] for row in records] == sorted((row[2] for row in records), reverse=True)
          and all(row[1] in ("event", "lecture") for row in records)
          and ('lecture:ruble', 'lecture', '2026-11-28') in records
          and ('event:skills-business-2026-12-13', 'event', '2026-12-07') in records,
          "Public chronological feed differs")
    dates = re.findall(r'data-published="(\d{4}-\d{2}-\d{2})"[^>]*><time class="research-glyph feed-date" datetime="([^"]+)"', feed.group(1))
    check(len(dates) == len(records) and all(a == b for a,b in dates), "Public feed publication date tiles differ")
    archive = re.search(r'<!-- club-event-archive:start -->(.*?)<!-- club-event-archive:end -->', html, re.S)
    check(archive is not None and 'id="event-archive"' in html
          and 'id="feed-archive-link" class="button secondary" href="#event-archive"' in html,
          "Missing public event archive")
    rows = re.findall(r'data-archive-id="([^"]+)" data-archive-status="([^"]+)"', archive.group(1))
    check(len(rows) == len({row[0] for row in rows})
          and all(row[1] in ("held", "cancelled") and 'id="' + row[0] + '"' in html for row in rows),
          "Unexpected unconfirmed or duplicate archive records")
    check('class="signal-shortcut-mascot"' in scene and 'href="portal/maximus-poster.webp"' in scene
          and 'clip-path="url(#signal-maximus-silhouette)"' in scene, "Missing approved MAXIMUS full-body shortcut")
    mascot_actions = re.search(r'<span class="signal-mascot-actions">(.*?)</span></span></div>', scene, re.S)
    check(mascot_actions and re.findall(r'<a href="([^"]+)"', mascot_actions.group(1)) == ["#signal-home-map", "#mascot"], "Missing MAXIMUS quick actions")
    discover = re.findall(r'<a class="signal-discover-link" data-discover="([^"]+)" href="([^"]+)"', scene)
    check(discover == [("achievements", "#achievements"), ("materials", "#feed"), ("events", "#club-events")]
          and all('id="' + target[1:] + '"' in html for _, target in discover)
          and 'class="signal-scroll-cue" href="#signal-home-discover"' in scene
          and 'id="signal-home-discover"' in scene and '<a href="universe/">Дальше во вселенной ↗</a>' in scene,
          "Public discover destinations differ")
    nav = re.search(r'<!-- ecosystem-nav:start -->(.*?)<!-- ecosystem-nav:end -->', html, re.S)
    labels = re.findall(r'<a href="(#[a-z-]+)"><span class="nav-label">([^<]+)</span></a>', nav.group(1)) if nav else []
    check(labels == [("#constellation","Главная"),("#research","Лекции"),("#feed","Лента"),
                     ("#library","Библиотека"),("#practice","Практикум"),("#projects","Проекты"),
                     ("#community","Сообщество"),("#mascot","Помощник")], "Public navigation labels differ")
    check(nav.group(1).count("<a ") == 8 and "<small" not in nav.group(1), "Unexpected public menu markup")


def probe(expect_current):
    nonce = time.time_ns()
    if expect_current:
        ASSETS['portal/brand.css'] = {'text/css'}
        ASSETS['portal/brand-home.css'] = {'text/css'}
        ASSETS['portal/brand-motion.css'] = {'text/css'}
        ASSETS['portal/club-icon.svg'] = {'image/svg+xml'}
        ASSETS['portal/brand-icons.mjs'] = ASSETS['portal/app.mjs']
        ASSETS['portal/icon-paths.mjs'] = ASSETS['portal/app.mjs']
        ASSETS['portal/theme-controls.mjs'] = ASSETS['portal/app.mjs']
        ASSETS['portal/universe.mjs'] = ASSETS['portal/app.mjs']
        for name in ('ecosystem.json','maximus.json','easter-eggs.json'):
            ASSETS['portal/'+name] = {'application/json'}
        ASSETS['universe/'] = {'text/html'}
        ASSETS['oasis/'] = {'text/html'}
        ASSETS['portal/oasis.mjs'] = ASSETS['portal/app.mjs']
        ASSETS['portal/oasis-model.mjs'] = ASSETS['portal/app.mjs']
        ASSETS['404.html'] = {'text/html'}
        ASSETS['portal/theme.js'] = ASSETS['portal/app.mjs']
        for name in ('research', 'practice', 'community', 'projects', 'library', 'invest', 'finplay', 'cash404', 'auction', 'moneyhub', 'tax', 'real', 'reserve', 'compound'):
            ASSETS['portal/icons/'+name+'.svg'] = {'image/svg+xml'}
        for name in ('first-investment', 'portfolio-strategist', 'club-member', 'ai-practitioner', 'hackathon', 'initiative-leader'):
            ASSETS['portal/achievements/'+name+'.svg'] = {'image/svg+xml'}
        for name in ('mascot.svg', 'pixel-pattern.svg'):
            ASSETS['portal/'+name] = {'image/svg+xml'}
        ASSETS['portal/previews.mjs'] = ASSETS['portal/app.mjs']
        for name in ('social-preview.png', 'social-preview-dark.png', 'avatar-light.png', 'avatar-dark.png', 'maximus-avatar.png', 'maximus-welcome.png'):
            ASSETS['portal/'+name] = {'image/png'}
        for name in ('event-schedule.mjs','publications.mjs'):
            ASSETS['portal/'+name] = ASSETS['portal/app.mjs']
        ASSETS['axentor/index.html'] = {'text/html'}
        ASSETS['axentor/'] = {'text/html'}
        ASSETS['ruble/index.html'] = {'text/html'}
        ASSETS['ruble/offline.html'] = {'text/html'}
        ASSETS['ruble/detail.html'] = {'text/html'}
        ASSETS['ruble/visuals.mjs'] = ASSETS['portal/app.mjs']
        ASSETS['portal/research-visuals.mjs'] = ASSETS['portal/app.mjs']
        ASSETS['ruble/ruble.css'] = {'text/css'}
        ASSETS['ruble/opening.css'] = {'text/css'}
        ASSETS['ruble/responsive.css'] = {'text/css'}
        ASSETS['ruble/research-qr.svg'] = {'image/svg+xml'}
        ASSETS['ruble/'] = {'text/html'}
        ASSETS['ruble/ruble.mjs'] = ASSETS['portal/app.mjs']
        ASSETS['portal/research-route.mjs'] = ASSETS['portal/app.mjs']
        ASSETS['portal/research-canvas.css'] = {'text/css'}
        ASSETS['portal/research-search.mjs'] = ASSETS['portal/app.mjs']
        ASSETS['ruble/questions/index.html'] = {'text/html'}
        ASSETS['ruble/questions/questions.css'] = {'text/css'}
        ASSETS['ruble/questions/questions.mjs'] = ASSETS['portal/app.mjs']
        # Check every catalogued graphic in the published tree, including new ecosystem symbols.
        catalog = json.loads((ROOT / 'assets/catalog.json').read_text(encoding='utf-8'))
        media = {'.svg':'image/svg+xml','.png':'image/png','.gif':'image/gif','.webp':'image/webp','.jpg':'image/jpeg','.jpeg':'image/jpeg','.ico':'image/x-icon','.avif':'image/avif'}
        for entry in catalog['assets']:
            path = entry['path']
            if path.startswith('docs/'):
                ASSETS[path.removeprefix('docs/')] = {media[Path(path).suffix.lower()]}
    paths = list(ASSETS)
    assets = {path: fetch(path, nonce) for path in paths}
    html = assets[""][0].decode("utf-8")
    for marker in ['id="research"', 'id="practice"', 'id="projects"', 'id="community"',
                   'id="motion-toggle"', 'href="portal/style.css"']:
        check(marker in html, "HTML marker missing: " + marker)
    check(re.search(r'src="portal/app\.mjs(?:\?v=\d+\.\d+\.\d+)?"', html), "Portal module link missing")
    html_version = re.search(r'id="version">(\d+\.\d+\.\d+)<', html)
    js_version = re.search(r"export const VERSION = '(\d+\.\d+\.\d+)';",
                           assets["portal/content.mjs"][0].decode("utf-8"))
    check(html_version and js_version and html_version.group(1) == js_version.group(1),
          "Inconsistent deployed versions")
    if expect_current:
        check_home_contract(html)
        guest = assets['axentor/index.html'][0].decode('utf-8')
        check('name="club-guest-lecture" content="axentor"' in guest and '<b>Олеся Шатова</b>' in guest
              and guest.count('<section class="slide') == 23 and '<aside class="notes">' not in guest
              and 'href="../#research"' in guest, 'Guest lecture content mismatch')
        check('data-feed-id="lecture:axentor"' in html and 'href="axentor/"' in html, 'Missing guest lecture in feed/catalog')
        check('href="../#research"' in assets['ruble/index.html'][0].decode('utf-8'), 'Missing return to root lecture contents')
        check(re.search(r'<html[^>]+data-theme="dark"', html) and '<meta name="theme-color" content="#0B1016">' in html, 'Missing static dark default')
        check('<h2 id="mascot-title">MAXIMUS</h2>' in html and '@MaximusMD_bot' in html, 'Missing mascot identity or registered username')
        check('src="portal/maximus-poster.webp"' in html and 'src="portal/maximus-icon.webp"' in html and 'src="portal/mascot.svg"' not in html, 'Missing active MAXIMUS on public home')
        universe_html = assets['universe/'][0].decode('utf-8')
        check(universe_html.count('src="../portal/maximus-icon.webp"') == 2 and 'src="../portal/mascot.svg"' not in universe_html, 'Missing active MAXIMUS on public universe')
        check('id="community-idea"' in html and 'href="https://github.com/TalonSQU/21percent/issues/new?template=idea.md"' in html and 'href="https://t.me/MaximusMD_bot"' in html, 'Missing community entry links')
        for route in ("", "universe/", "oasis/"):
            check_share_metadata(assets[route][0].decode("utf-8"), BASE, route)
        check('id="live-text"' in assets['ruble/index.html'][0].decode('utf-8') and 'data-faq-item' in assets['ruble/index.html'][0].decode('utf-8') and 'data-presentation-mode="living-canvas"' in assets['ruble/index.html'][0].decode('utf-8'), 'Missing single visual-first living map or full content')
        check('href="universe/"' in html and 'id="constellation"' in assets['universe/'][0].decode('utf-8'), 'Missing universe route')
        check('href="oasis/"' in html and 'id="oasis-form"' in assets['oasis/'][0].decode('utf-8'), 'Missing OASIS route')
        missing = BASE + 'qa-missing-' + str(nonce)
        try:
            with urlopen(Request(missing, headers={'User-Agent':'21percent-public-portal-qa'}), timeout=12) as response:
                raise ValueError('Missing route returned HTTP '+str(response.status))
        except HTTPError as exc:
            try:
                check(exc.code == 404 and b'id="matrix-not-found"' in exc.read(100000), 'Custom 404 not served')
            finally:
                exc.close()
        expected = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
        ruble_version = (ROOT / "research/ruble-version.txt").read_text(encoding="utf-8").strip()
        check(re.fullmatch(r"\d+\.\d+\.\d+", ruble_version), "Invalid research version")
        check('download="digital-ruble.html"' in assets["ruble/index.html"][0].decode("utf-8") and f'name="offline-version" content="{ruble_version}"' in assets["ruble/offline.html"][0].decode("utf-8"), "Offline version mismatch")
        check(html_version.group(1) == expected,
              f"Deployment still serves {html_version.group(1)}, expected {expected}")
        # A cache-busting probe alone cannot establish what an ordinary URL serves.
        ordinary_html, _ = fetch("")
        check(ordinary_html == assets[""][0], "Canonical portal differs from fresh probe")
        css_path = "portal/brand-home.css?v=" + expected
        check('href="' + css_path + '"' in html, "Versioned CSS link missing")
        ordinary_css, _ = fetch(css_path)
        check(ordinary_css == assets["portal/brand-home.css"][0], "Linked CSS differs from fresh probe")
        universe_html, _ = fetch("universe/")
        check(universe_html == assets["universe/"][0], "Canonical universe differs from fresh probe")
        universe_css_path = "portal/brand.css?v=" + expected
        check(('href="../' + universe_css_path + '"').encode("utf-8") in universe_html, "Versioned universe CSS link missing")
        universe_css, _ = fetch(universe_css_path)
        check(universe_css == assets["portal/brand.css"][0], "Linked universe CSS differs from fresh probe")
        check(b'data-layout="signal-room"' in universe_html and b'class="constellation-core"' in universe_html,
              "Missing SIGNAL ROOM layout")
        app_path = "portal/app.mjs?v=" + expected
        content_path = "portal/content.mjs?v=" + expected
        check('src="' + app_path + '"' in html, "Versioned app link missing")
        ordinary_app, _ = fetch(app_path)
        check(ordinary_app == assets["portal/app.mjs"][0], "Linked app differs from fresh probe")
        check(("from './content.mjs?v=" + expected + "';").encode("utf-8") in ordinary_app, "Versioned content import missing")
        ordinary_content, _ = fetch(content_path)
        check(ordinary_content == assets["portal/content.mjs"][0], "Linked content differs from fresh probe")
        publication_path = "portal/publications.mjs?v=" + expected
        ordinary_publications, _ = fetch(publication_path)
        check(("from './publications.mjs?v=" + expected + "';").encode("utf-8") in ordinary_content, "Versioned publications import missing")
        check(ordinary_publications == assets["portal/publications.mjs"][0], "Linked publications differ from fresh probe")
        for path in ("oasis/", "portal/social-preview-dark.png"):
            ordinary, _ = fetch(path)
            check(ordinary == assets[path][0], "Canonical preview resource differs from fresh probe: " + path)
        print("PASS: dark social metadata and ordinary preview URL match fresh bytes", flush=True)
        print("PASS: canonical portal and exact linked CSS/app/content match fresh bytes; eight Russian menu labels", flush=True)
        for path, (body, _) in assets.items():
            local = ROOT / "docs" / (path or "index.html")
            if local.is_dir():
                local = local / "index.html"
            check(hashlib.sha256(body).digest() == hashlib.sha256(local.read_bytes()).digest(),
                  f"Published bytes differ: {path or 'index.html'}")
    for path, (body, media) in assets.items():
        print(f"HTTP 200 / {media} / {len(body)} bytes / {path or '/'}")
    print("PASS: public HTTPS portal, " + str(len(assets)) + " resources, consistent version " + html_version.group(1))
    if expect_current:
        probe_share()
        print("PASS: published files match the current commit byte-for-byte")

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--expect-current", action="store_true")
    parser.add_argument("--attempts", type=int, default=1)
    parser.add_argument("--share-preview-only", action="store_true", help="Read back published preview HTML and PNG only")
    parser.add_argument("--share-url", help="Additional public canonical portal URL including its query")
    args = parser.parse_args()
    if args.share_url and not args.share_preview_only:
        parser.error("--share-url requires --share-preview-only")
    if args.share_preview_only and args.expect_current:
        parser.error("Choose either --share-preview-only or --expect-current")
    check(1 <= args.attempts <= 40, "Invalid attempts")
    for attempt in range(1, args.attempts + 1):
        try:
            if args.share_preview_only:
                probe_share(args.share_url)
            else:
                probe(args.expect_current)
            return
        except (OSError, ValueError) as exc:
            print(f"Attempt {attempt}/{args.attempts}: {exc}", flush=True)
            if attempt == args.attempts:
                raise SystemExit("Public portal verification failed") from exc
            time.sleep(12)
if __name__ == "__main__":
    main()
