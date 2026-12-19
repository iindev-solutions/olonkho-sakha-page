from __future__ import annotations

import argparse
import functools
import http.server
import json
import os
import re
import sys
import threading
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright

sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
SHOTS = ROOT / "work" / "shots"
DIST = ROOT / "dist"
CHROME_CANDIDATES = (
    os.environ.get("CHROME_PATH", ""),
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/usr/bin/google-chrome",
    "/usr/bin/chromium",
)
DEV_URL = "http://127.0.0.1:5179/"
EXPECTED_SITE = "https://iindev-solutions.github.io/olonkho-sakha-page/"
LANGUAGES = (
    {
        "code": "ru",
        "path": "",
        "html_lang": "ru",
        "title": "Олонхо — сказ о богатырях трёх миров",
        "sakha_font": False,
        "uppercase": True,
        "worlds": {
            "upper": "Үөһээ Дойду",
            "middle": "Орто Дойду",
            "lower": "Аллараа Дойду",
        },
    },
    {
        "code": "en",
        "path": "en/",
        "html_lang": "en",
        "title": "Olonkho — a tale of heroes of three worlds",
        "sakha_font": False,
        "uppercase": True,
        "worlds": {
            "upper": "Üöhee Doydu",
            "middle": "Orto Doydu",
            "lower": "Allaraa Doydu",
        },
    },
    {
        "code": "sah",
        "path": "sah/",
        "html_lang": "sah-Latn",
        "title": "ɔlɔŋqɔ — ys dɔjdu buqatɯ:rdarɯn tuhunan ɔstuɔruja",
        "sakha_font": True,
        "uppercase": False,
        "worlds": {
            "upper": "whe: dɔjdu",
            "middle": "ɔrtɔ dɔjdu",
            "lower": "al:ara: dɔjdu",
        },
    },
)
FORBIDDEN_ASCII_MARKERS = (
    "art-ascii",
    "render-toggle",
    "render-option",
    "data-render",
    "ascii.json",
    "build_ascii",
    "initAsciiToggle",
)
CYRILLIC_PATTERN = re.compile(r"[А-Яа-яЁё]")
LANGUAGE_SWITCH_PATTERN = re.compile(
    r'<nav class="lang-switch".*?</nav>', re.S
)


class QuietStaticHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args) -> None:
        return


def resolve_chrome_path() -> str | None:
    for candidate in CHROME_CANDIDATES:
        if candidate and Path(candidate).exists():
            return candidate
    return None


def start_dist_server():
    directory = DIST
    if not (directory / "index.html").exists():
        raise SystemExit("dist is missing: run npm run build first")
    handler = functools.partial(QuietStaticHandler, directory=str(directory))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, f"http://127.0.0.1:{server.server_address[1]}/"


def check_forbidden_markers() -> None:
    targets = [
        ROOT / "index.html",
        ROOT / "src" / "main.js",
        ROOT / "src" / "styles.css",
        ROOT / "tools" / "build_art.py",
        ROOT / "tools" / "build_i18n.py",
    ]
    for path in targets:
        text = path.read_text(encoding="utf-8").lower()
        for marker in FORBIDDEN_ASCII_MARKERS:
            assert marker.lower() not in text, f"{marker} found in {path.name}"
    assert not (ROOT / "src" / "data").exists(), "src/data must not exist"


def check_generated_page(page_path: Path, code: str, html_lang: str) -> None:
    assert page_path.exists(), f"missing generated page {page_path}"
    markup = page_path.read_text(encoding="utf-8")
    assert f'<html lang="{html_lang}"' in markup, f"{page_path}: wrong lang"
    assert (
        f'<link rel="canonical" href="{EXPECTED_SITE}{code}/"' in markup
    ), f"{page_path}: wrong canonical"
    assert (
        f'<meta property="og:url" content="{EXPECTED_SITE}{code}/"' in markup
    ), f"{page_path}: wrong og:url"
    alternates = {
        "ru": EXPECTED_SITE,
        "en": f"{EXPECTED_SITE}en/",
        "sah": f"{EXPECTED_SITE}sah/",
    }
    for alternate_code, alternate_url in alternates.items():
        pattern = (
            r'<link rel="alternate" hreflang="'
            + alternate_code
            + r'" href="'
            + re.escape(alternate_url)
            + r'"'
        )
        assert re.search(pattern, markup), f"{page_path}: missing hreflang {alternate_code}"
    assert 'hreflang="x-default"' in markup, f"{page_path}: missing x-default"
    assert markup.count('aria-current="true"') == 1, f"{page_path}: active language count"
    active_pattern = (
        r'<a [^>]*data-lang="' + code + r'"[^>]*aria-current="true"[^>]*>'
    )
    assert re.search(active_pattern, markup), f"{page_path}: wrong active language"
    without_switch = LANGUAGE_SWITCH_PATTERN.sub("", markup)
    cyrillic = set(CYRILLIC_PATTERN.findall(without_switch))
    if code == "en":
        assert not cyrillic, f"{page_path}: unexpected Cyrillic {sorted(cyrillic)}"
    if code == "sah":
        assert cyrillic <= {"з"}, f"{page_path}: unexpected Cyrillic {sorted(cyrillic)}"


def check_generated_pages(use_dist: bool) -> None:
    for language in LANGUAGES:
        if not language["path"]:
            continue
        targets = [ROOT / language["path"] / "index.html"]
        if use_dist:
            targets.append(DIST / language["path"] / "index.html")
        for target in targets:
            check_generated_page(target, language["code"], language["html_lang"])


def collect_errors(page, bucket: list[str], label: str) -> None:
    page.on(
        "console",
        lambda message: bucket.append(f"[{label}] console.{message.type}: {message.text}")
        if message.type in ("error", "warning")
        else None,
    )
    page.on("pageerror", lambda error: bucket.append(f"[{label}] pageerror: {error}"))


def page_url(base_url: str, language: dict) -> str:
    return f"{base_url}{language['path']}"


def open_page(context, url: str, label: str, errors: list[str]):
    page = context.new_page()
    collect_errors(page, errors, label)
    response = page.goto(url, wait_until="networkidle")
    assert response is not None and response.ok, f"{label}: bad response {response}"
    page.evaluate("document.fonts.ready")
    page.wait_for_timeout(1400)
    return page


def reveal_all(page) -> None:
    page.evaluate(
        "document.querySelectorAll('[data-reveal]').forEach(e => e.classList.add('is-visible'))"
    )
    page.wait_for_timeout(400)


def scroll_through(page) -> None:
    height = page.evaluate("document.documentElement.scrollHeight")
    position = 0
    while position < height:
        page.evaluate("(y) => window.scrollTo(0, y)", position)
        page.wait_for_timeout(100)
        position += 700
        height = page.evaluate("document.documentElement.scrollHeight")
    page.evaluate("window.scrollTo(0, 0)")
    page.wait_for_timeout(250)


def collect_metrics(page, language: dict, base_url: str) -> dict:
    metrics = page.evaluate(
        """() => {
            const styleOf = (selector) => getComputedStyle(document.querySelector(selector));
            const isVisible = (element) => element.getClientRects().length > 0;
            const activeLanguage = document.querySelector('.lang-switch a[aria-current="true"]');
            const secondaryTabs = Array.from(document.querySelectorAll('.world-tab-ru'));
            const secondaryReadout = document.querySelector('.sigil-readout-ru');
            return {
                scrollWidth: document.documentElement.scrollWidth,
                innerWidth: window.innerWidth,
                scrollHeight: document.documentElement.scrollHeight,
                lang: document.documentElement.lang,
                title: document.title,
                activeLanguages: Array.from(document.querySelectorAll('.lang-switch a[aria-current="true"]')).map(a => a.dataset.lang),
                switchLinks: Array.from(document.querySelectorAll('.lang-switch a')).map(a => a.getAttribute('href')),
                activeLinkPath: activeLanguage ? new URL(activeLanguage.href).pathname : null,
                fonts: {
                    onest: document.fonts.check('16px Onest', 'Олонхо'),
                    mono: document.fonts.check('16px "JetBrains Mono"', 'Олонхо'),
                    sakhaFont: document.fonts.check('16px "Noto Sans Sakha"', 'ŋɔɕɟɯɲʃʎʒʦ'),
                },
                sakhaFontLoaded: Array.from(document.fonts)
                    .filter(font => font.family.includes('Noto Sans Sakha') && font.status === 'loaded')
                    .map(font => font.weight)
                    .sort(),
                eyebrowTransform: styleOf('.eyebrow').textTransform,
                secondaryTabs: secondaryTabs.map(element => ({
                    text: element.textContent.trim(),
                    visible: isVisible(element),
                })),
                secondaryReadout: {
                    text: secondaryReadout ? secondaryReadout.textContent.trim() : null,
                    visible: secondaryReadout ? isVisible(secondaryReadout) : false,
                },
                renderOptions: document.querySelectorAll('[data-render-option]').length,
                asciiBlocks: document.querySelectorAll('.art-ascii').length,
            };
        }"""
    )
    metrics["expectedActivePath"] = (
        urlparse(base_url).path
        + language["path"]
    )
    return metrics


def assert_page_basics(metrics: dict, language: dict) -> None:
    assert metrics["scrollWidth"] == metrics["innerWidth"], f"{language['code']}: horizontal overflow"
    assert metrics["lang"] == language["html_lang"], f"{language['code']}: wrong html lang"
    assert metrics["title"] == language["title"], f"{language['code']}: wrong title"
    assert metrics["activeLanguages"] == [language["code"]], f"{language['code']}: active language"
    expected_links = ["./", "en/", "sah/"] if not language["path"] else ["../", "../en/", "../sah/"]
    assert metrics["switchLinks"] == expected_links, f"{language['code']}: switch links {metrics['switchLinks']}"
    assert (
        metrics["activeLinkPath"] == metrics["expectedActivePath"]
    ), f"{language['code']}: active link resolves to {metrics['activeLinkPath']} instead of {metrics['expectedActivePath']}"
    assert metrics["fonts"]["onest"] and metrics["fonts"]["mono"], f"{language['code']}: core fonts missing"
    if language["sakha_font"]:
        assert metrics["fonts"]["sakhaFont"], "sah: Sakha glyphs not available"
        assert metrics["sakhaFontLoaded"] == ["400", "500 900"], f"sah: Sakha font weights {metrics['sakhaFontLoaded']}"
    else:
        assert not metrics["sakhaFontLoaded"], f"{language['code']}: Sakha font should not load"
    expected_transform = "none" if not language["uppercase"] else "uppercase"
    assert (
        metrics["eyebrowTransform"] == expected_transform
    ), f"{language['code']}: eyebrow transform {metrics['eyebrowTransform']}"
    assert metrics["renderOptions"] == 0 and metrics["asciiBlocks"] == 0, "ASCII markup is still present"
    if language["code"] == "sah":
        assert all(tab["text"] == "" and not tab["visible"] for tab in metrics["secondaryTabs"]), "sah: secondary tab labels must be hidden"
        assert (
            metrics["secondaryReadout"]["text"] == ""
            and not metrics["secondaryReadout"]["visible"]
        ), "sah: secondary readout must be hidden"
    else:
        assert all(tab["text"] and tab["visible"] for tab in metrics["secondaryTabs"]), f"{language['code']}: secondary tab labels missing"
        assert (
            metrics["secondaryReadout"]["text"]
            and metrics["secondaryReadout"]["visible"]
        ), f"{language['code']}: secondary readout missing"


def find_broken_images(page) -> list[str]:
    return page.evaluate(
        "() => Array.from(document.images).filter(i => !i.complete || i.naturalWidth === 0).map(i => i.src)"
    )


def check_sigil_switcher(page, language: dict, label: str) -> None:
    switcher = page.locator(".card--worlds")
    switcher.scroll_into_view_if_needed()
    page.wait_for_timeout(300)
    for key in ("upper", "lower", "middle"):
        page.locator(f"[data-sigil-option='{key}']").click()
        page.wait_for_timeout(700)
        shown_name = page.locator("[data-sigil-name]").inner_text()
        assert shown_name == language["worlds"][key], f"{label}: sigil {key} shows {shown_name!r}"
        assert page.locator("[data-sigil-line]").inner_text().strip(), f"{label}: empty sigil line"
        assert page.locator("[data-sigil-option='{0}']".format(key)).get_attribute("aria-pressed") == "true"
        assert "is-fading" not in (switcher.get_attribute("class") or ""), f"{label}: sigil still fading"
    if language["code"] == "sah":
        assert page.locator("[data-sigil-ru]").inner_text() == "", "sah: sigil secondary readout not empty"
        assert not page.locator("[data-sigil-ru]").is_visible(), "sah: sigil secondary readout visible"
    else:
        assert page.locator("[data-sigil-ru]").inner_text().strip(), f"{label}: sigil secondary readout empty"


def check_world_tabs(page, label: str, shots_prefix: str, language_code: str) -> None:
    page.locator("#worlds").scroll_into_view_if_needed()
    page.wait_for_timeout(300)
    page.locator("#world-tab-upper").click()
    page.wait_for_timeout(650)
    assert page.locator("[data-world-visual]").get_attribute("data-world-visual") == "upper", f"{label}: upper tab visual"
    assert page.locator("#world-panel-upper").is_visible(), f"{label}: upper panel hidden"
    assert not page.locator("#world-panel-middle").is_visible(), f"{label}: middle panel visible"
    assert page.locator("#world-tab-upper").get_attribute("aria-selected") == "true"
    page.locator(".worlds-layout").screenshot(
        path=str(SHOTS / f"{shots_prefix}-{language_code}-worlds-upper.png")
    )

    page.locator("#world-tab-upper").focus()
    page.keyboard.press("ArrowDown")
    page.wait_for_timeout(350)
    assert page.evaluate("document.activeElement.id") == "world-tab-middle", f"{label}: ArrowDown focus"
    assert page.locator("[data-world-visual]").get_attribute("data-world-visual") == "middle", f"{label}: ArrowDown visual"
    page.keyboard.press("End")
    page.wait_for_timeout(350)
    assert page.evaluate("document.activeElement.id") == "world-tab-lower", f"{label}: End focus"
    assert page.locator("[data-world-visual]").get_attribute("data-world-visual") == "lower", f"{label}: End visual"
    page.keyboard.press("Home")
    page.wait_for_timeout(350)
    assert page.evaluate("document.activeElement.id") == "world-tab-upper", f"{label}: Home focus"
    page.keyboard.press("ArrowUp")
    page.wait_for_timeout(350)
    assert page.evaluate("document.activeElement.id") == "world-tab-lower", f"{label}: ArrowUp focus"
    assert page.locator("[data-world-visual]").get_attribute("data-world-visual") == "lower", f"{label}: ArrowUp visual"
    assert page.locator("#world-tab-lower").get_attribute("aria-selected") == "true", f"{label}: lower aria-selected"
    assert not page.locator("#world-panel-middle").is_visible(), f"{label}: middle panel still visible"
    page.locator("#world-tab-middle").click()
    page.wait_for_timeout(300)


def check_skip_link(page, url: str, label: str, shots_prefix: str, take_shot: bool) -> None:
    page.goto(url, wait_until="networkidle")
    page.evaluate("document.fonts.ready")
    page.wait_for_timeout(900)
    page.keyboard.press("Tab")
    page.wait_for_timeout(350)
    skip_state = page.evaluate(
        """() => {
            const link = document.querySelector('.skip-link');
            const rect = link.getBoundingClientRect();
            return { text: link.textContent.trim(), top: Math.round(rect.top), active: document.activeElement === link };
        }"""
    )
    assert skip_state["active"] and skip_state["top"] >= 0, f"{label}: skip link not focused {skip_state}"
    if take_shot:
        page.screenshot(path=str(SHOTS / f"{shots_prefix}-{label}-skip-focus.png"))
    page.keyboard.press("Enter")
    page.wait_for_timeout(500)
    assert page.evaluate("location.hash") == "#bento", f"{label}: skip link target hash"


def check_page_desktop(browser, base_url: str, language: dict, errors: list[str], shots_prefix: str) -> None:
    code = language["code"]
    label = f"{code}-desktop"
    context = browser.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
    url = page_url(base_url, language)
    page = open_page(context, url, label, errors)
    metrics = collect_metrics(page, language, base_url)
    print(label, "metrics:", {key: metrics[key] for key in ("scrollWidth", "innerWidth", "scrollHeight", "sakhaFontLoaded", "eyebrowTransform")})
    assert_page_basics(metrics, language)
    page.screenshot(path=str(SHOTS / f"{shots_prefix}-{code}-desktop-fold.png"))

    reveal_all(page)
    scroll_through(page)
    broken = find_broken_images(page)
    assert not broken, f"{label}: broken images {broken}"
    page.screenshot(path=str(SHOTS / f"{shots_prefix}-{code}-desktop-full.png"), full_page=True)

    check_sigil_switcher(page, language, label)
    check_world_tabs(page, label, shots_prefix, code)

    wave_bars = page.locator("[data-wave] .wave-bar").count()
    assert wave_bars == 72, f"{label}: wave bars {wave_bars}"

    check_skip_link(page, url, label, shots_prefix, take_shot=(code == "ru"))
    try:
        context.close()
    except Exception:
        pass


def check_page_mobile(browser, base_url: str, language: dict, errors: list[str], shots_prefix: str) -> None:
    code = language["code"]
    label = f"{code}-mobile"
    context = browser.new_context(
        viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True
    )
    url = page_url(base_url, language)
    page = open_page(context, url, label, errors)
    metrics = collect_metrics(page, language, base_url)
    print(label, "metrics:", {key: metrics[key] for key in ("scrollWidth", "innerWidth", "scrollHeight")})
    assert_page_basics(metrics, language)
    page.screenshot(path=str(SHOTS / f"{shots_prefix}-{code}-mobile-fold.png"))

    reveal_all(page)
    scroll_through(page)
    broken = find_broken_images(page)
    assert not broken, f"{label}: broken images {broken}"
    page.locator("#bento").screenshot(path=str(SHOTS / f"{shots_prefix}-{code}-mobile-bento.png"))

    page.locator(".card--worlds").scroll_into_view_if_needed()
    page.wait_for_timeout(300)
    page.locator("[data-sigil-option='lower']").tap()
    page.wait_for_timeout(700)
    shown_name = page.locator("[data-sigil-name]").inner_text()
    assert shown_name == language["worlds"]["lower"], f"{label}: sigil lower shows {shown_name!r}"
    page.locator(".card--worlds").screenshot(
        path=str(SHOTS / f"{shots_prefix}-{code}-mobile-sigil-lower.png")
    )

    page.locator("#world-tab-upper").tap()
    page.wait_for_timeout(650)
    assert page.locator("[data-world-visual]").get_attribute("data-world-visual") == "upper", f"{label}: mobile upper tab"
    page.locator(".worlds-layout").screenshot(
        path=str(SHOTS / f"{shots_prefix}-{code}-mobile-worlds-upper.png")
    )

    page.locator("#voice").scroll_into_view_if_needed()
    page.wait_for_timeout(400)
    page.locator(".voice-panel").screenshot(
        path=str(SHOTS / f"{shots_prefix}-{code}-mobile-voice.png")
    )
    page.locator("#about").scroll_into_view_if_needed()
    page.wait_for_timeout(400)
    page.screenshot(path=str(SHOTS / f"{shots_prefix}-{code}-mobile-footer.png"))
    context.close()


def check_responsive(browser, base_url: str, language: dict, errors: list[str], shots_prefix: str) -> None:
    code = language["code"]
    viewports = [
        (360, 740, "small", True),
        (768, 1024, "tablet-portrait", False),
        (1024, 768, "tablet-landscape", False),
        (1920, 1080, "wide", False),
    ]
    for width, height, name, mobile in viewports:
        label = f"{code}-{name}"
        context = browser.new_context(
            viewport={"width": width, "height": height},
            device_scale_factor=1,
            is_mobile=mobile,
            has_touch=mobile,
        )
        page = open_page(context, page_url(base_url, language), label, errors)
        metrics = collect_metrics(page, language, base_url)
        print(label, "metrics:", {key: metrics[key] for key in ("scrollWidth", "innerWidth", "scrollHeight")})
        assert_page_basics(metrics, language)
        page.screenshot(path=str(SHOTS / f"{shots_prefix}-{code}-{name}-fold.png"))
        if name in ("small", "tablet-portrait"):
            reveal_all(page)
            page.locator("#bento").scroll_into_view_if_needed()
            page.wait_for_timeout(300)
            page.locator("#bento").screenshot(
                path=str(SHOTS / f"{shots_prefix}-{code}-{name}-bento.png")
            )
        scroll_through(page)
        broken = find_broken_images(page)
        assert not broken, f"{label}: broken images {broken}"
        context.close()


def check_reduced_motion(browser, base_url: str, language: dict, errors: list[str]) -> None:
    code = language["code"]
    label = f"{code}-reduced-motion"
    context = browser.new_context(
        viewport={"width": 1280, "height": 800}, reduced_motion="reduce", device_scale_factor=1
    )
    page = open_page(context, page_url(base_url, language), label, errors)
    state = page.evaluate(
        """() => {
            const card = document.querySelector('.card');
            const bar = document.querySelector('.wave-bar');
            const reveal = document.querySelectorAll('[data-reveal]');
            const hidden = Array.from(reveal).filter(element => {
                const style = getComputedStyle(element);
                const rect = element.getBoundingClientRect();
                const shifted = style.transform !== 'none' && style.transform !== 'matrix(1, 0, 0, 1, 0, 0)';
                return rect.top > innerHeight && (style.opacity !== '1' || shifted);
            });
            return {
                cardAnimation: getComputedStyle(card).animationName,
                barAnimation: getComputedStyle(bar).animationName,
                hiddenRevealCount: hidden.length,
            };
        }"""
    )
    print(label, "state:", state)
    assert state["cardAnimation"] == "none", f"{label}: card animation still runs"
    assert state["barAnimation"] == "none", f"{label}: wave animation still runs"
    assert state["hiddenRevealCount"] == 0, f"{label}: reveal elements stay hidden"
    page.locator("[data-sigil-option='upper']").click()
    page.wait_for_timeout(80)
    shown_name = page.locator("[data-sigil-name]").inner_text()
    assert shown_name == language["worlds"]["upper"], f"{label}: sigil did not switch immediately"
    context.close()


def check_language_navigation(browser, base_url: str, errors: list[str]) -> None:
    context = browser.new_context(viewport={"width": 1280, "height": 800}, device_scale_factor=1)
    page = context.new_page()
    collect_errors(page, errors, "language-navigation")
    expected_sequence = [
        ("en", "en/", "en"),
        ("sah", "sah/", "sah-Latn"),
        ("ru", "", "ru"),
    ]
    page.goto(base_url, wait_until="networkidle")
    page.evaluate("document.fonts.ready")
    for code, path, html_lang in expected_sequence:
        page.locator(f".lang-switch a[data-lang='{code}']").click()
        page.wait_for_load_state("networkidle")
        page.evaluate("document.fonts.ready")
        page.wait_for_timeout(350)
        state = page.evaluate(
            """() => ({
                path: new URL(location.href).pathname,
                lang: document.documentElement.lang,
                active: Array.from(document.querySelectorAll('.lang-switch a[aria-current="true"]')).map(a => a.dataset.lang),
            })"""
        )
        expected_path = urlparse(base_url).path + path
        print("language navigation:", code, state)
        assert state["path"] == expected_path, f"language navigation path {state['path']} != {expected_path}"
        assert state["lang"] == html_lang, f"language navigation html lang {state['lang']}"
        assert state["active"] == [code], f"language navigation active {state['active']}"
    context.close()


def parse_arguments():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dist", action="store_true")
    parser.add_argument("--base-url")
    parser.add_argument("--prefix", default="final")
    return parser.parse_args()


def main() -> None:
    arguments = parse_arguments()
    SHOTS.mkdir(parents=True, exist_ok=True)
    check_forbidden_markers()
    server = None
    if arguments.base_url:
        base_url = arguments.base_url.rstrip("/") + "/"
    elif arguments.dist:
        server, base_url = start_dist_server()
    else:
        base_url = DEV_URL
    check_generated_pages(use_dist=arguments.dist)
    errors: list[str] = []
    print("testing:", base_url)
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(
                executable_path=resolve_chrome_path(),
                headless=True,
                args=["--force-color-profile=srgb"],
            )
            try:
                check_language_navigation(browser, base_url, errors)
                for language in LANGUAGES:
                    check_page_desktop(browser, base_url, language, errors, arguments.prefix)
                    check_page_mobile(browser, base_url, language, errors, arguments.prefix)
                    check_responsive(browser, base_url, language, errors, arguments.prefix)
                    check_reduced_motion(browser, base_url, language, errors)
            finally:
                browser.close()
    finally:
        if server:
            server.shutdown()
            server.server_close()
    print("errors:", json.dumps(errors, ensure_ascii=False))
    assert not errors, f"console/page errors: {errors}"
    print("ALL CHECKS PASSED")


if __name__ == "__main__":
    main()
