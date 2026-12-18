from __future__ import annotations

import html as html_module
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
I18N_DIR = ROOT / "i18n"
sys.path.insert(0, str(I18N_DIR))

import novgorodov

SOURCE_PAGE = ROOT / "index.html"
SITE_URL = "https://iindev-solutions.github.io/olonkho-sakha-page/"
LANGUAGES = (
    {"code": "ru", "directory": "", "html_lang": "ru", "og_locale": "ru_RU"},
    {"code": "en", "directory": "en", "html_lang": "en", "og_locale": "en_US"},
    {"code": "sah", "directory": "sah", "html_lang": "sah-Latn", "og_locale": "sah_RU"},
)
TRANSLATED_ATTRIBUTES = ("aria-label", "alt", "title", "placeholder")
SKIPPED_TAGS = {"script", "style", "title"}
VOID_TAGS = {
    "area",
    "base",
    "br",
    "col",
    "embed",
    "hr",
    "img",
    "input",
    "link",
    "meta",
    "param",
    "source",
    "track",
    "wbr",
}
UNTRANSLATED_TEXT = {"↗", "↑"}
TOKEN_PATTERN = re.compile(r"(<[^>]+>)")
NUMERIC_TEXT_PATTERN = re.compile(r"^[\d\s.,:;—–\-−/×·+]+$")
ATTRIBUTE_PATTERN = re.compile(
    r'(\s(?:' + "|".join(TRANSLATED_ATTRIBUTES) + r')=")([^"]*)(")'
)


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def page_url(language: dict[str, str]) -> str:
    if not language["directory"]:
        return SITE_URL
    return f"{SITE_URL}{language['directory']}/"


def replace_once(source: str, pattern: str, value: str, label: str) -> str:
    updated, count = re.subn(
        pattern,
        lambda match: match.group(1) + value + match.group(2),
        source,
        count=1,
        flags=re.S,
    )
    if count != 1:
        raise SystemExit(f"cannot update {label}: expected one match, got {count}")
    return updated


def render_world_data(worlds: dict[str, dict[str, str]]) -> str:
    payload = json.dumps(worlds, ensure_ascii=False, indent=2)
    indented = "\n".join("      " + line for line in payload.splitlines())
    return (
        '<script type="application/json" id="world-data">\n'
        f"{indented}\n"
        "    </script>"
    )


def translate_attributes(
    token: str, text_map: dict[str, str], missing_attributes: list[str]
) -> str:
    def replace_attribute(match: re.Match[str]) -> str:
        value = match.group(2)
        if not value:
            return match.group(0)
        translated = text_map.get(value)
        if translated is None:
            missing_attributes.append(value)
            return match.group(0)
        escaped = html_module.escape(translated, quote=True)
        return match.group(1) + escaped + match.group(3)

    return ATTRIBUTE_PATTERN.sub(replace_attribute, token)


def translate_markup(
    source_html: str, text_map: dict[str, str]
) -> tuple[str, list[str], list[str]]:
    output: list[str] = []
    skip_stack: list[str] = []
    missing_text: list[str] = []
    missing_attributes: list[str] = []

    for token in TOKEN_PATTERN.split(source_html):
        if not token:
            continue
        if token.startswith("<") and token.endswith(">"):
            closing_match = re.match(r"</\s*([a-zA-Z][\w-]*)\s*>", token)
            if closing_match:
                tag = closing_match.group(1).lower()
                if skip_stack and skip_stack[-1] == tag:
                    skip_stack.pop()
                output.append(token)
                continue
            opening_match = re.match(r"<\s*([a-zA-Z][\w-]*)", token)
            if opening_match:
                tag = opening_match.group(1).lower()
                if not skip_stack:
                    token = translate_attributes(token, text_map, missing_attributes)
                is_self_closing = token.rstrip().endswith("/>") or tag in VOID_TAGS
                hides_text = tag in SKIPPED_TAGS or 'translate="no"' in token
                if not is_self_closing and hides_text:
                    skip_stack.append(tag)
            output.append(token)
            continue
        if skip_stack:
            output.append(token)
            continue
        normalized = " ".join(token.split())
        if (
            not normalized
            or normalized in UNTRANSLATED_TEXT
            or NUMERIC_TEXT_PATTERN.fullmatch(normalized)
        ):
            output.append(token)
            continue
        translated = text_map.get(normalized)
        if translated is None:
            missing_text.append(normalized)
            output.append(token)
            continue
        leading = token[: len(token) - len(token.lstrip())]
        trailing = token[len(token.rstrip()) :]
        output.append(f"{leading}{translated}{trailing}")

    return "".join(output), missing_text, missing_attributes


def clear_secondary_labels(page_html: str) -> str:
    page_html, tab_count = re.subn(
        r'(<span class="world-tab-ru">)[^<]*(</span>)', r"\1\2", page_html
    )
    page_html, readout_count = re.subn(
        r'(<span class="sigil-readout-ru" data-sigil-ru>)[^<]*(</span>)',
        r"\1\2",
        page_html,
    )
    if tab_count != 3 or readout_count != 1:
        raise SystemExit(
            f"secondary labels not found: tabs={tab_count}, readouts={readout_count}"
        )
    return page_html


def apply_head(
    page_html: str,
    language: dict[str, str],
    meta: dict[str, str],
    worlds: dict[str, dict[str, str]],
) -> str:
    escaped_title = html_module.escape(meta["title"], quote=False)
    escaped_title_attribute = html_module.escape(meta["title"], quote=True)
    escaped_description = html_module.escape(meta["description"], quote=True)
    page_html = replace_once(
        page_html,
        r'(<html\s+lang=")[^"]*(")',
        language["html_lang"],
        "html lang",
    )
    page_html = replace_once(
        page_html,
        r"(<title>).*?(</title>)",
        escaped_title,
        "title",
    )
    page_html = replace_once(
        page_html,
        r'(<meta\s+name="description"\s+content=")[^"]*(")',
        escaped_description,
        "meta description",
    )
    page_html = replace_once(
        page_html,
        r'(<meta\s+property="og:title"\s+content=")[^"]*(")',
        escaped_title_attribute,
        "og:title",
    )
    page_html = replace_once(
        page_html,
        r'(<meta\s+property="og:description"\s+content=")[^"]*(")',
        escaped_description,
        "og:description",
    )
    page_html = replace_once(
        page_html,
        r'(<meta\s+property="og:locale"\s+content=")[^"]*(")',
        language["og_locale"],
        "og:locale",
    )
    page_html = replace_once(
        page_html,
        r'(<meta\s+property="og:url"\s+content=")[^"]*(")',
        page_url(language),
        "og:url",
    )
    page_html = replace_once(
        page_html,
        r'(<link\s+rel="canonical"\s+href=")[^"]*(")',
        page_url(language),
        "canonical",
    )
    world_pattern = re.compile(
        r'<script type="application/json" id="world-data">.*?</script>', re.S
    )
    page_html, world_count = world_pattern.subn(
        lambda _match: render_world_data(worlds), page_html, count=1
    )
    if world_count != 1:
        raise SystemExit(f"world-data block not found: {world_count}")
    return page_html


def set_language_links(page_html: str, current_language: dict[str, str]) -> str:
    prefix = "../" if current_language["directory"] else ""
    for language in LANGUAGES:
        code = language["code"]
        href = prefix + (f"{language['directory']}/" if language["directory"] else "")
        pattern = re.compile(
            r'<a\s+href="[^"]*"\s+data-lang="' + re.escape(code) + r'"[^>]*>[^<]*</a>'
        )

        def replace_link(match: re.Match[str]) -> str:
            anchor = match.group(0)
            anchor = re.sub(r'href="[^"]*"', f'href="{href}"', anchor, count=1)
            anchor = re.sub(r'\s+aria-current="true"', "", anchor)
            if code == current_language["code"]:
                anchor = anchor.replace(
                    f'data-lang="{code}"', f'data-lang="{code}" aria-current="true"', 1
                )
            return anchor

        page_html, count = pattern.subn(replace_link, page_html)
        if count != 1:
            raise SystemExit(
                f"language link {code} not found: expected one match, got {count}"
            )
    return page_html


def transliterate_map(values: dict[str, str]) -> dict[str, str]:
    return {key: novgorodov.translit(value) for key, value in values.items()}


def transliterate_worlds(
    worlds: dict[str, dict[str, str]]
) -> dict[str, dict[str, str]]:
    return {
        world_key: transliterate_map(world) for world_key, world in worlds.items()
    }


def build_language(
    language: dict[str, str],
    source_html: str,
    meta_data: dict[str, dict[str, str]],
    runtime_data: dict[str, dict[str, dict[str, str]]],
) -> None:
    code = language["code"]
    text_map = load_json(I18N_DIR / f"text.{code}.json")
    meta = dict(meta_data[code])
    worlds = {key: dict(value) for key, value in runtime_data[code].items()}

    if code == "sah":
        text_map = transliterate_map(text_map)
        meta = transliterate_map(meta)
        worlds = transliterate_worlds(worlds)

    page_html, missing_text, missing_attributes = translate_markup(
        source_html, text_map
    )
    if missing_text or missing_attributes:
        details = []
        if missing_text:
            details.append("text=" + repr(missing_text))
        if missing_attributes:
            details.append("attributes=" + repr(missing_attributes))
        raise SystemExit(f"[{code}] missing translations: " + "; ".join(details))
    if code == "sah":
        page_html = clear_secondary_labels(page_html)

    page_html = apply_head(page_html, language, meta, worlds)
    page_html = set_language_links(page_html, language)

    output_dir = ROOT / language["directory"]
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / "index.html"
    output_path.write_text(page_html, encoding="utf-8", newline="\n")
    relative_path = output_path.relative_to(ROOT).as_posix()
    print(f"{code}: {relative_path} ({len(page_html.encode('utf-8'))} bytes)")


def main() -> None:
    source_html = SOURCE_PAGE.read_text(encoding="utf-8")
    meta_data = load_json(I18N_DIR / "meta.json")
    runtime_data = load_json(I18N_DIR / "runtime.json")

    for language in LANGUAGES:
        if not language["directory"]:
            continue
        build_language(language, source_html, meta_data, runtime_data)


if __name__ == "__main__":
    main()
