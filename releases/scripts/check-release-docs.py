#!/usr/bin/env python3
"""Check the Markdown structure of delivered Release and CHANGELOG files."""

import argparse
import re
from collections import Counter
from datetime import date
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit


HEADING = re.compile(r"^ {0,3}(#{1,6})[ \t]+(.+?)(?:[ \t]+#+)?[ \t]*$", re.M)
ALERT = re.compile(r"^> \[!(WARNING|IMPORTANT|NOTE)\][ \t]*$", re.M)
FIELD = re.compile(r"\{\{\s*(TODO(?:\s*[:：][^{}]*)?|[A-Za-z][A-Za-z0-9_]*)\s*\}\}", re.I)
MIGRATION = re.compile(r"(?im)^[ \t]*\*\*(?:Migration|迁移步骤)(?:[:：]\*\*|\*\*[:：])[ \t]*$")
DATE_VALUE = r"(?:\d{4}-\d{2}-\d{2}|\{\{\s*TODO(?:\s*[:：][^{}\n]*)?\s*\}\})"
VERSION_DATE = re.compile(
    rf"^(?P<version>.+?)[ \t]+(?:[-–—][ \t]+(?P<date>{DATE_VALUE})"
    rf"|\((?P<parenthesized>{DATE_VALUE})\))(?:[ \t]+(?P<status>.+))?$",
    re.I,
)
VERSION_HEADING_PATTERNS = (
    re.compile(r"^(?:release|version|changelog\s+for|版本|发布)\s+(?:v?\d+(?:\.\d+)*|(?:@[A-Za-z0-9_.-]+/)?[A-Za-z0-9_.-]+@v?\d+(?:\.\d+)*)\b", re.I),
    re.compile(r"^v\d+(?:\.\d+)*(?:[+-][A-Za-z0-9.-]+)?$", re.I),
    re.compile(r"^\d+\.\d+(?:\.\d+)*(?:[+-][A-Za-z0-9.-]+)?$", re.I),
    re.compile(r"^(?:@[A-Za-z0-9_.-]+/)?[A-Za-z0-9_.-]+@v?\d+(?:\.\d+)*(?:[+-][A-Za-z0-9.-]+)?$", re.I),
    re.compile(r"^\d{4}-\d{2}-\d{2}$"),
)
PRERELEASE_VERSION = re.compile(
    r"(?:[-.](?:alpha|beta|rc|dev|preview|pre|canary|nightly)(?:[.\d+-]|$)"
    r"|(?:^|[/@-])v?\d+(?:\.\d+)*(?:a|b|rc)\d+(?:[.\d+-]|$))",
    re.I,
)
PRERELEASE_LABELS = {"pre-release", "prerelease", "pre release", "预发布", "预发布版"}
STABLE_LABELS = {"stable", "正式版", "稳定版"}
UNRELEASED = {"unreleased", "未发布"}
LANGUAGE_TITLE = {"english", "中文", "简体中文", "chinese"}
_LANG_SWITCH_TOKEN = (
    r"(?:\*{1,2}|_{1,2})?"
    r"(?:\[(?:english(?:\s+version)?|中文版?|简体中文版?|chinese(?:\s+version)?|en|zh(?:-cn)?)\](?:\([^)\n]*\)|\[[^\]\n]*\])"
    r"|(?:english(?:\s+version)?|中文版?|简体中文版?|chinese(?:\s+version)?|en|zh(?:-cn)?))"
    r"(?:\*{1,2}|_{1,2})?"
)
LANGUAGE_SWITCH = re.compile(
    rf"^(?:{_LANG_SWITCH_TOKEN}(?:\s*[|·•/—-]\s*{_LANG_SWITCH_TOKEN})+|"
    r"(?:\*{1,2}|_{1,2})?\[(?:english(?:\s+version)?|中文版?|简体中文版?|chinese(?:\s+version)?|en|zh(?:-cn)?)\](?:\([^)\n]*\)|\[[^\]\n]*\])(?:\*{1,2}|_{1,2})?)$",
    re.I,
)

FENCE_START = re.compile(r"^[ \t]*(?:(`{3,})([^`\n]*)|(~{3,})([^\n]*))$")
SHELL_LANGUAGES = {
    "bash", "sh", "shell", "zsh", "fish", "ksh", "shell-session", "console",
    "powershell", "pwsh", "ps1", "cmd", "bat", "batch", "dos",
}
IGNORED_FENCE_LANGUAGES = {"text", "plaintext", "output", "md", "markdown"}
PROMPT = re.compile(r"^(?:\$ |>>> |PS(?: [^>]+)?> )")
DETAILS_TAG = re.compile(r"(<details\b[^>]*>|</details\s*>)", re.I)
STEP_INTRO = re.compile(
    r"[:：]$|\b(?:steps? below|command below|as follows|the following command)[.!]?$|(?:步骤如下|命令如下|以下命令)[。！]?$",
    re.I,
)
UNCOMMENTED_DIRECTIVE = re.compile(
    r"(?m)^[ \t]*(?:OPTIONAL:|REQUIRED:|必需[:：]|To enable:|启用[:：]|Otherwise delete this entire block\.|不需要则整块删除。)"
)
TEMPLATE_COMMENT_DIRECTIVE = re.compile(
    r"(?m)^[ \t]*(?:OPTIONAL[:：]|REQUIRED[:：]|必需[:：]|To enable[:：]|启用[:：])"
    r"|Otherwise delete this entire block\.|不需要则整块删除。|整块删除"
)
SK_SECRET_PATTERNS = (
    re.compile(r"\bsk_(?:live|test)_[A-Za-z0-9]{16,}\b"),
    re.compile(r"\bsk-(?:proj-|live-|test-|ant-api\d+-)[A-Za-z0-9_-]{16,}\b"),
    re.compile(r"\bsk-(?=[A-Za-z0-9]*[A-Z])(?=[A-Za-z0-9]*[a-z])(?=[A-Za-z0-9]*\d)[A-Za-z0-9]{20,}\b"),
)
SK_PREFIX = re.compile(r"^sk(?:_(?:live|test)_|-(?:proj-|live-|test-|ant-api\d+-)?)")
SK_PLACEHOLDER_SUFFIX = re.compile(r"(?i)(?:placeholder|example|dummy|your[_-]|^x{8,}$)")
SECRET_PATTERNS = (
    re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9_]{20,}\b"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b"),
    re.compile(r"\bglpat-[A-Za-z0-9_-]{20,}\b"),
    re.compile(r"\bnpm_[A-Za-z0-9]{30,}\b"),
    re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}"),
    *SK_SECRET_PATTERNS,
    re.compile(r"\bAIza[0-9A-Za-z_-]{30,}\b"),
    re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"),
    re.compile(r"-----BEGIN [A-Z ]*(?:PRIVATE KEY|CERTIFICATE)-----"),
    re.compile(
        r"""(?i)(?:^|[^A-Za-z0-9_-])"""
        r"""((?:[A-Za-z0-9_-]*[_-])?(?:api[_-]?key|access[_-]?key|secret(?:[_-]?key)?|token|password|passwd|pwd))"""
        r"""['"]?\s*([:=])\s*(?:(['"])([^\s'"\n]{12,})\3|([^\s'"`<>(),;]{12,}))"""
    ),
)
CONNECTION_SECRET = re.compile(r"\b[a-z][a-z0-9+.-]*://[^/\s:@]*:([^/\s@]{3,})@[^\s/]+", re.I)
SECRET_PLACEHOLDERS = re.compile(
    r"^(?:pass(?:word)?|pwd|secret|token|changeme|redacted|none|null|empty"
    r"|your(?:[_-][a-z0-9]+)+"
    r"|(?:example|placeholder|dummy|test)(?:[_-][a-z0-9_-]+)?"
    r"|sk[-_](?:proj|live|test|ant-api\d+)[-_](?:x{8,}|(?:placeholder|example|dummy|your[_-])\S*)"
    r"|x+|[*]+|<[^>]+>|\{\{[^{}]+\}\}|\$\{?[\w]+\}?)$",
    re.I,
)


def _normalize_newlines(text):
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _normalize_ref_label(label):
    return re.sub(r"\s+", " ", label.strip()).casefold()


INLINE_CODE = re.compile(r"(?<!\x60)(\x60+)(?!\x60)(?:(?!\n[ \t]*\n).)*?(?<!\x60)\1(?!\x60)", re.S)
MARKER = re.compile(r"(?m)^[ \t]*(?:(?P<bt>\x60{3,})[^\x60\n]*|(?P<tilde>~{3,})[^\n]*)$|<!--|\x60+")


def _scan_markdown(text, *, keep_comments=False):
    """Scan fences, HTML comments, and inline code while preserving source line positions."""
    text = _normalize_newlines(text).lstrip("\ufeff")
    visible, uncommented = [], []
    unclosed_comments = []
    start = 0
    while marker := MARKER.search(text, start):
        prefix = text[start:marker.start()]
        visible.append(prefix)
        uncommented.append(prefix)
        end = marker.end()
        fence = marker["bt"] or marker["tilde"]
        if fence:
            closing = re.compile(r"(?m)^[ \t]*" + re.escape(fence[0]) + rf"{{{len(fence)},}}[ \t]*$")
            close = closing.search(text, end)
            end = close.end() if close else len(text)
            blank = "\n" * text.count("\n", marker.start(), end)
            visible.append(blank if keep_comments else "⟦code block⟧" + blank)
            uncommented.append(text[marker.start():end])
        elif marker[0] == "<!--":
            close = text.find("-->", end)
            if close < 0:
                unclosed_comments.append(text.count("\n", 0, marker.start()) + 1)
                end = len(text)
            else:
                end = close + 3
            block = text[marker.start():end]
            blank = "\n" * text.count("\n", marker.start(), end)
            visible.append(block if keep_comments else blank)
            uncommented.append(blank)
        else:
            span = INLINE_CODE.match(text, marker.start())
            end = span.end() if span else end
            span_text = text[marker.start():end]
            if keep_comments:
                visible.append(" " if "\n" not in span_text else "\n" * text.count("\n", marker.start(), end))
            else:
                visible.append(span_text)
            uncommented.append(span_text)
        start = end
    tail = text[start:]
    return "".join(visible) + tail, "".join(uncommented) + tail, unclosed_comments


def document_views(text):
    """Keep source line positions while building visible and uncommented views."""
    return _scan_markdown(text, keep_comments=False)[:2]


def visible_markdown(text, *, keep_comments=False):
    """Keep source line positions while hiding comments and fenced examples."""
    return _scan_markdown(text, keep_comments=keep_comments)[0]


def unclosed_comment_errors(text):
    return [f"unclosed HTML comment (line {line_no})" for line_no in _scan_markdown(text)[2]]


ROOT = Path(__file__).resolve().parents[2]


def normalize_comment(comment):
    return re.sub(r"\s+", " ", comment).strip()


@lru_cache(maxsize=None)
def template_fields(template):
    return set(FIELD.findall((ROOT / template).read_text(encoding="utf-8")))


@lru_cache(maxsize=None)
def template_comments(template):
    """Instruction comments from the template; any of them left in a delivery is residue."""
    text = (ROOT / template).read_text(encoding="utf-8")
    return {normalize_comment(comment) for comment in re.findall(r"<!--(.*?)-->", text, re.S)}


def residue_errors(text, visible, templates, *, draft):
    text = _normalize_newlines(text)
    visible = _normalize_newlines(visible)
    if isinstance(templates, str):
        templates = (templates,)
    errors = []
    expected_comments = set().union(*(template_comments(t) for t in templates))
    expected_fields = set().union(*(template_fields(t) for t in templates))
    prose = INLINE_CODE.sub(" ", visible)
    unquoted = visible_markdown(text, keep_comments=True)
    comments = re.findall(r"<!--(.*?)-->", unquoted, re.S)
    comment_residue = any(
        TEMPLATE_COMMENT_DIRECTIVE.search(comment)
        or normalize_comment(comment) in expected_comments
        for comment in comments
    )
    uncommented_directive = bool(UNCOMMENTED_DIRECTIVE.search(prose))
    if comment_residue or uncommented_directive:
        errors.append("template instructions remain")
    prose_fields = {match[1].strip() for match in FIELD.finditer(prose)}
    for field in FIELD.finditer(text):
        raw = field[1].strip()
        todo = bool(re.match(r"^todo(?:\s*[:：]|$)", raw, re.I))
        if todo:
            if not draft:
                errors.append("unresolved editorial TODO")
        elif raw in expected_fields or raw in prose_fields:
            errors.append("unresolved template field")
    return list(dict.fromkeys(errors))


def secret_errors(text):
    text = _normalize_newlines(text)
    *formats, assigned_value = SECRET_PATTERNS
    errors = []
    for pattern in formats:
        is_sk = pattern in SK_SECRET_PATTERNS
        for match in pattern.finditer(text):
            if is_sk:
                suffix = SK_PREFIX.sub("", match[0], count=1)
                if SK_PLACEHOLDER_SUFFIX.search(suffix):
                    continue
            errors.append(f"matches a live-secret pattern: {pattern.pattern}")
            break
    for match in assigned_value.finditer(text):
        sep = match[2]
        if match[4] is not None:
            value = match[4]
        else:
            value = match[5].rstrip(".,;:!?")
            if len(value) < 12:
                continue
            if re.match(r"(?i)^(?:https?://|\.\.?/|/)", value):
                continue
            if sep == ":" and re.fullmatch(r"[A-Za-z][a-z]+", value):
                continue
        if not SECRET_PLACEHOLDERS.fullmatch(value):
            errors.append("matches a possible secret assignment")
            break
    if any(not SECRET_PLACEHOLDERS.fullmatch(match[1]) for match in CONNECTION_SECRET.finditer(text)):
        errors.append("matches a connection string with embedded credentials")
    return errors


def sections(visible, level):
    headings = [m for m in HEADING.finditer(visible) if len(m[1]) <= level]
    for index, heading in enumerate(headings):
        if len(heading[1]) == level:
            end = headings[index + 1].start() if index + 1 < len(headings) else len(visible)
            yield heading[2], visible[heading.end():end].strip()


def section_ranges(visible, level):
    headings = [m for m in HEADING.finditer(visible) if len(m[1]) <= level]
    for index, heading in enumerate(headings):
        if len(heading[1]) == level:
            end = headings[index + 1].start() if index + 1 < len(headings) else len(visible)
            yield heading[2], heading.end(), end


def canonical_category(heading):
    cf = heading.strip().casefold()
    return CATEGORY_CF.get(cf, heading.strip())


def section_errors(visible, level, *, draft):
    errors = []
    headings = list(sections(visible, level))
    seen_categories = set()
    for index, (heading, body) in enumerate(headings):
        category = canonical_category(heading)
        if category in KNOWN_CATEGORIES:
            if category in seen_categories:
                errors.append(f"duplicate category heading: {heading}")
            seen_categories.add(category)
        if not body:
            errors.append(f"{heading} has no visible content")
        if category == "Breaking Changes":
            if index:
                errors.append(f"{heading} must precede Highlights and other categories")
            migrations = list(MIGRATION.finditer(body))
            if migrations:
                migration_blocks = []
                for m_idx, match in enumerate(migrations):
                    block = body[match.end():migrations[m_idx + 1].start() if m_idx + 1 < len(migrations) else len(body)]
                    next_heading = HEADING.search(block)
                    if next_heading:
                        block = block[:next_heading.start()]
                    migration_blocks.append(block)
            else:
                migration_blocks = [body]
            for block in migration_blocks:
                if not re.search(r"(?m)^[ \t]*1[.)][ \t]+\S", block) and not (
                    draft and re.search(r"(?i)\{\{\s*todo(?:\s*[:：][^{}]*|\s*)\}\}", block)
                ):
                    errors.append(f"{heading} needs numbered migration steps or a draft TODO")
                    break
        if category == "Highlights" and index:
            if index > 1 or canonical_category(headings[0][0]) != "Breaking Changes":
                errors.append(f"{heading} must follow the summary, alerts and any Breaking Changes")
    return errors


CATEGORY = {
    "破坏性变更": "Breaking Changes", "亮点展示": "Highlights",
    "新增功能": "Added", "行为变更": "Changed",
    "优化与改进": "Changed", "问题修复": "Fixed", "安全修复": "Security",
    "弃用与移除": "Deprecated & Removed", "已弃用": "Deprecated", "已移除": "Removed",
    "维护与依赖更新": "Maintenance & Dependencies",
    "安装与升级": "Installation & Upgrade", "已知问题": "Known Issues",
    "贡献者": "Contributors", "完整变更日志": "Full Changelog",
}
EXTRA_ENGLISH_CATEGORIES = {"Deprecated", "Removed"}
KNOWN_CATEGORIES = set(CATEGORY.values()) | EXTRA_ENGLISH_CATEGORIES
CATEGORY_TITLES = KNOWN_CATEGORIES | set(CATEGORY)
CATEGORY_CF = {title.casefold(): canonical for title, canonical in CATEGORY.items()}
for _canonical in KNOWN_CATEGORIES:
    CATEGORY_CF.setdefault(_canonical.casefold(), _canonical)
CATEGORY_TITLES_CF = set(CATEGORY_CF)
CORE_UNFOLDED_CATEGORIES = {
    "Breaking Changes", "Added", "Changed", "Fixed", "Security",
    "Deprecated & Removed", "Deprecated", "Removed", "Installation & Upgrade",
}
LIST_ITEM = re.compile(r"^ {0,3}(?:[-+*]|\d+[.)])[ \t]+\S", re.M)
# A "#" after "#", a quote, or "=" (as in ##333 or fill="#333") is not an issue reference.
ISSUE = re.compile(r"(?<![A-Za-z0-9_/#\"'=])(?:[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)?#[0-9]+(?![A-Za-z0-9_])")
HANDLE = re.compile(r"(?<![A-Za-z0-9_./-])@[A-Za-z0-9-]+")
URL_DEST = r"(?:[^\s()]|\([^\s()]*\))+"
IMAGE = re.compile(
    rf"!\[[^\]\n]*\]\(\s*(?:<([^>\n]+)>|({URL_DEST}))(?:\s+(?:\"[^\"\n]*\"|'[^'\n]*'))?\s*\)"
)
LINK = re.compile(
    rf"(?:\[!\[[^\]\n]*\]\(\s*(?:<[^>\n]+>|{URL_DEST})(?:\s+(?:\"[^\"\n]*\"|'[^'\n]*'))?\s*\)\]|(?<!!)\[([^\[\]\n]*)\])"
    rf"\(\s*(?:<([^>\n]+)>|({URL_DEST}))(?:\s+(?:\"[^\"\n]*\"|'[^'\n]*'))?\s*\)"
)
HTML_ATTR = re.compile(
    r"""\s+([^\s=/>]+)\s*=\s*(?:"([^"]*)"|'([^']*)'|((?:[^\s"'=<>`/]|/(?!>))+))"""
)
BARE_URL = re.compile(r"https?://[^\s<>()\"\'\u3002\uff0c\uff1b\uff1a\uff01\uff1f\u3001\uff09\u300b\u300d\u3011]+")
CHECKSUM_INLINE = re.compile(r"\b(?:sha(?:256|512|1):)?(?=[0-9a-f]*\d)[0-9a-f]{12,128}\b", re.I)
CHECKSUM_PROSE = re.compile(
    r"\b(?:sha(?:256|512|1):)?(?:[0-9a-f]{32}|[0-9a-f]{40}|[0-9a-f]{64}|[0-9a-f]{128}|(?=[0-9a-f]*\d)(?=[0-9a-f]*[a-f])[0-9a-f]{12,})\b",
    re.I,
)
ASSET = re.compile(
    r"/(?:releases/(?:download|tag)|compare|pull|issues)/"
    r"|\.(?:zip|gz|tgz|bz2|xz|zst|exe|msi|dmg|pkg|apk|deb|rpm|whl|appimage|flatpak|snap|sha256|sha512|asc|sig)(?:[?#]|$)",
    re.I,
)


DOWNLOAD_LABEL = re.compile(r"\b(?:download|installer|binary|app store|google play)\b|下载|安装包|二进制|应用商店", re.I)
GUIDE_LABEL = re.compile(r"\b(?:guides?|docs?|documentation|instructions?|manuals?|tutorials?)\b|指南|文档|手册|教程|说明", re.I)
GUIDE_PATH = re.compile(r"(?:^|/)(?:docs?|guides?|manual|wiki)(?:/|$)|\.(?:md|html?)$", re.I)
DOWNLOAD_PATH = re.compile(r"/(?:downloads?|releases/[^/]+|artifacts|builds)/|[-/]installer$", re.I)


def html_attributes(tag):
    return {
        name.lower(): double or single or unquoted
        for name, double, single, unquoted in HTML_ATTR.findall(tag)
    }


def srcset_urls(srcset):
    urls = []
    pos = 0
    length = len(srcset)
    while pos < length:
        while pos < length and srcset[pos].isspace():
            pos += 1
        if pos >= length:
            break
        start = pos
        while pos < length and not srcset[pos].isspace():
            pos += 1
        url = srcset[start:pos].rstrip(",") if srcset[start:pos].endswith(",") else srcset[start:pos]
        if not srcset[start:pos].endswith(","):
            comma = srcset.find(",", pos)
            pos = comma + 1 if comma != -1 else length
        if url:
            urls.append(url)
    return urls


def fenced_blocks(text):
    lines = _normalize_newlines(text).splitlines()
    index = 0
    while index < len(lines):
        start = FENCE_START.match(lines[index])
        if not start:
            index += 1
            continue
        fence = start[1] or start[3]
        language = start[2] if start[1] else start[4]
        first = index
        closing = re.compile(r"^\s*" + re.escape(fence[0]) + rf"{{{len(fence)},}}\s*$")
        index += 1
        while index < len(lines) and not closing.fullmatch(lines[index]):
            index += 1
        yield first, min(index + 1, len(lines)), language.strip(), lines[first + 1:index]
        index += 1


def shell_commands(lines, language):
    commands = []
    prompt_mode = language in {"console", "shell-session"} or any(
        PROMPT.match(line.lstrip()) for line in lines
    )
    continued = False
    ps_mode = language in {"powershell", "pwsh", "ps1"}
    is_batch = language in {"cmd", "bat", "batch", "dos"}
    for raw in lines:
        line = raw.strip()
        prompt = PROMPT.match(line)
        if prompt:
            line = line[prompt.end():]
            ps_mode = language in {"powershell", "pwsh", "ps1"} or prompt[0].startswith("PS")
        elif prompt_mode and not continued:
            continue
        if not line or line.startswith("#") or (is_batch and re.match(r"^(?:rem(?:\s|$)|::)", line, re.I)):
            continue
        parts = re.split(r"(\x22[^\x22]*\x22|\x27[^\x27]*\x27)", line)
        command = ""
        for part in parts:
            if part.startswith(('"', "'")):
                command += part
                continue
            comment = re.search(r"(?<!\\)\s+#", part) if not is_batch else None
            if comment:
                command += part[:comment.start()]
                break
            command += part
        commands.append(command.rstrip())
        if ps_mode:
            continuation = "`"
        elif is_batch:
            continuation = "^"
        else:
            continuation = "\\"
        continued = command.rstrip().endswith(continuation)
    return tuple(commands)


def folded_section_errors(uncommented, level):
    uncommented = _normalize_newlines(uncommented)
    lines = uncommented.splitlines()
    for start, end, language, body in reversed(list(fenced_blocks(uncommented))):
        lang = language.lower().split(maxsplit=1)[0] if language else ""
        has_step = lang not in {"text", "plaintext", "output"} and any(line.strip() for line in body)
        lines[start:end] = ["code step" if has_step else ""] + [""] * (end - start - 1)
    source = INLINE_CODE.sub("inline code", "\n".join(lines))
    outside = []
    depth = 0
    for fragment in DETAILS_TAG.split(source):
        if DETAILS_TAG.fullmatch(fragment):
            depth = max(depth - 1, 0) if fragment.startswith("</") else depth + 1
        elif depth == 0:
            outside.append(fragment)
            continue
        outside.append("\n" * fragment.count("\n"))

    lines = source.split("\n")
    expanded = "".join(outside).split("\n")
    headings = [(i, len(m[1]), m[2]) for i, line in enumerate(lines) if (m := HEADING.match(line))]
    errors = []
    for index, (start, depth, title) in enumerate(headings):
        if canonical_category(title) not in CORE_UNFOLDED_CATEGORIES:
            continue
        if not expanded[start].strip():
            errors.append(f"{title} cannot be folded inside <details>")
            continue
        if depth != level:
            continue
        end = next(
            (i for i, next_depth, _ in headings[index + 1:] if next_depth <= depth and expanded[i].strip()),
            len(lines),
        )
        if not DETAILS_TAG.search("\n".join(lines[start + 1:end])):
            continue
        content = (line.strip() for line in expanded[start + 1:end])
        if not any(
            line and not HEADING.match(line) and not re.fullmatch(r"[-=* _]+", line) and not STEP_INTRO.search(line)
            for line in content
        ):
            errors.append(f"{title} folds core items or primary steps into <details>")
    return list(dict.fromkeys(errors))


def shared_link(label, url, category):
    if url.startswith("#"):
        return False
    if category == "Full Changelog" or ASSET.search(url):
        return True
    if category != "Installation & Upgrade":
        return False
    path = url.split("?", 1)[0].split("#", 1)[0]
    if GUIDE_LABEL.search(label) or GUIDE_PATH.search(path):
        return False
    return bool(DOWNLOAD_LABEL.search(label) or DOWNLOAD_PATH.search(path))


DEFINITION = re.compile(r"(?m)^ {0,3}\[([^\]\n]+)\]:[ \t]*(?:<([^>\n]+)>|(\S+))[^\n]*$")
REFERENCE = re.compile(r"(?<!\\)\[([^\]\n]+)\](?:\[([^\]\n]*)\])?(?![(:\[])")

def link_definitions(visible):
    definitions = {}
    errors = []
    for match in DEFINITION.finditer(visible):
        label = _normalize_ref_label(match[1])
        if label in definitions:
            errors.append(f"duplicate link definition: {match[1]}")
        definitions.setdefault(label, match[2] or match[3])
    return definitions, errors


def reference_links(visible, shared_definitions=None):
    """Resolve references in the namespace of the complete Markdown file."""
    if shared_definitions is None:
        definitions, errors = link_definitions(visible)
    else:
        definitions, errors = shared_definitions, []

    stripped = DEFINITION.sub("", visible)
    seen_missing = set()
    for match in REFERENCE.finditer(INLINE_CODE.sub(" ", stripped)):
        if match[2] is None:
            continue
        if match[2] and not match[2].strip():
            continue
        label = (match[2] or match[1]).strip()
        key = _normalize_ref_label(label)
        if label and key not in definitions and key not in seen_missing:
            seen_missing.add(key)
            errors.append(f"missing link definition for {label}")

    def expand(match):
        url = definitions.get(_normalize_ref_label(match[2] or match[1]))
        return f"[{match[1]}]({url})" if url else match[0]

    parts = []
    pos = 0
    for span in INLINE_CODE.finditer(stripped):
        parts.append(REFERENCE.sub(expand, stripped[pos:span.start()]))
        parts.append(span[0])
        pos = span.end()
    parts.append(REFERENCE.sub(expand, stripped[pos:]))
    return "".join(parts), errors


def extract_checksums(body):
    checksums = []
    for span in INLINE_CODE.finditer(body):
        checksums.extend(m[0].lower() for m in CHECKSUM_INLINE.finditer(span[0]))
    plain = INLINE_CODE.sub(" ", body)
    plain = IMAGE.sub(" ", plain)
    plain = LINK.sub(" ", plain)
    plain = BARE_URL.sub(" ", plain)
    checksums.extend(m[0].lower() for m in CHECKSUM_PROSE.finditer(plain))
    return checksums


def section_facts(body, category, block_commands=(), block_checksums=()):
    prose = INLINE_CODE.sub(" ", body)
    shared = [
        angle or plain
        for label, angle, plain in LINK.findall(prose)
        if shared_link(label or "", angle or plain, category)
    ]
    seen_a_starts = set()
    for match in re.finditer(r"<a\b([^>]*)>(.*?)</a\s*>", prose, re.I | re.S):
        seen_a_starts.add(match.start())
        href = html_attributes("<a" + match[1] + ">").get("href", "")
        label = re.sub(r"<[^>]+>", "", match[2]).strip()
        if href and shared_link(label, href, category):
            shared.append(href)
    for match in re.finditer(r"<a\b[^>]*>", prose, re.I):
        if match.start() in seen_a_starts:
            continue
        href = html_attributes(match[0]).get("href", "")
        if href and shared_link("", href, category):
            shared.append(href)
    plain_for_bare = re.sub(r"<a\b[^>]*>.*?</a\s*>", " ", prose, flags=re.I | re.S)
    plain_for_bare = IMAGE.sub(
        " ", LINK.sub(" ", re.sub(r"<(?:img|source|a|video)\b[^>]*>", " ", plain_for_bare, flags=re.I))
    )
    for match in BARE_URL.finditer(plain_for_bare):
        url = match[0].rstrip(".,;:!?")
        if shared_link("", url, category):
            shared.append(url)
    if category == "Highlights":
        shared.extend(angle or plain for angle, plain in IMAGE.findall(prose))
        for tag in re.findall(r"<img\b[^>]*>", prose, re.I):
            src = html_attributes(tag).get("src")
            if src:
                shared.append(src)
    # Mask link destinations and HTML tag attributes before scanning for #123 issue numbers.
    issue_text = LINK.sub(lambda m: f"[{m[1] or ''}]()", prose)
    issue_text = IMAGE.sub(" ", issue_text)
    issue_text = re.sub(r"<[A-Za-z][^>]*>", " ", issue_text)
    # Contributor handles must match on both sides; GitHub usernames are case-insensitive.
    handles = [handle.lower() for handle in HANDLE.findall(prose)] if category == "Contributors" else []
    subheadings = tuple(len(heading[1]) for heading in HEADING.finditer(body))
    return (
        category,
        len(LIST_ITEM.findall(body)),
        Counter(ISSUE.findall(issue_text)),
        Counter(shared),
        Counter(handles),
        subheadings,
        tuple(block_commands),
        Counter(extract_checksums(body) + list(block_checksums)),
    )


def section_fenced_commands(blocks, start_line, end_line):
    commands = []
    for block_start, _, info, lines in blocks:
        if start_line <= block_start < end_line:
            language = info.lower().split(maxsplit=1)[0] if info else ""
            if language in IGNORED_FENCE_LANGUAGES:
                continue
            cmds = shell_commands(lines, language) if language in SHELL_LANGUAGES else ()
            commands.append((language, cmds))
    return commands


def section_fenced_checksums(blocks, start_line, end_line):
    checksums = []
    for block_start, _, _, lines in blocks:
        if start_line <= block_start < end_line:
            checksums.extend(extract_checksums("\n".join(lines)))
    return checksums


def structure(part, level, uncommented_part=None):
    blocks = list(fenced_blocks(uncommented_part)) if uncommented_part is not None else []
    total_lines = len(uncommented_part.splitlines()) if uncommented_part is not None else part.count("\n") + 1
    first = HEADING.search(part)
    summary = part[:first.start()] if first else part
    summary_end_line = part[:first.start()].count("\n") if first else total_lines
    summary_cmds = section_fenced_commands(blocks, 0, summary_end_line)
    summary_checksums = section_fenced_checksums(blocks, 0, summary_end_line)
    facts = [section_facts(summary, "summary", summary_cmds, summary_checksums)]
    for heading, start, end in section_ranges(part, level):
        body = part[start:end].strip()
        category = canonical_category(heading)
        start_line = part[:start].count("\n")
        end_line = part[:end].count("\n") if end < len(part) else total_lines
        cmds = section_fenced_commands(blocks, start_line, end_line)
        checksums = section_fenced_checksums(blocks, start_line, end_line)
        # Repository-specific translated titles need human review.
        facts.append(section_facts(body, category if category in KNOWN_CATEGORIES else "custom", cmds, checksums))
    return facts, ALERT.findall(part)


def warning_errors(part):
    warnings = [match for match in ALERT.finditer(part) if match[1] == "WARNING"]
    first_heading = HEADING.search(part)
    if len(warnings) > 1 or (first_heading and any(match.start() > first_heading.start() for match in warnings)):
        return ["only one WARNING alert is allowed, and it must appear immediately after the summary"]
    paragraphs = re.split(r"\n[ \t]*\n", part.strip(), maxsplit=1)
    if len(paragraphs) == 2:
        summary, remainder = paragraphs
        block_summary = re.search(r"(?m)^\s*(?:#|>|<details\b|[-+*] |\d+[.)] |⟦code block⟧)", summary)
        cleaned_remainder = re.sub(r"^(?:[ \t]*\n)+", "", remainder)
        warning = re.match(r"^> \[!WARNING\][ \t]*\n(?:>[ \t]*\n)*>[ \t]*[^\s>]", cleaned_remainder)
        if not block_summary and warning:
            return []
    return ["expected a visible, nonempty WARNING immediately after the summary"]


def is_version_heading(title):
    cleaned = heading_label(title.strip()).strip()
    if VERSION_DATE.fullmatch(title.strip()) or VERSION_DATE.fullmatch(cleaned):
        return True
    return any(pattern.fullmatch(candidate) for candidate in (title.strip(), cleaned) for pattern in VERSION_HEADING_PATTERNS)


def relative_link_errors(label, visible, *, draft):
    prose = INLINE_CODE.sub(" ", visible)
    destinations = [angle or plain for _, angle, plain in LINK.findall(prose)]
    destinations.extend(angle or plain for angle, plain in IMAGE.findall(prose))
    for tag in re.findall(r"<(?:img|source|a|video)\b[^>]*>", prose, re.I):
        attrs = html_attributes(tag)
        for key in ("src", "href", "poster"):
            if attrs.get(key):
                destinations.append(attrs[key])
        if attrs.get("srcset"):
            destinations.extend(srcset_urls(attrs["srcset"]))
    errors = []
    for dest in dict.fromkeys(destinations):
        if dest.startswith("#"):
            continue
        if draft and re.fullmatch(r"\{\{\s*todo(?:\s*[:：][^{}]*)?\s*\}\}", dest.strip(), re.I):
            continue
        try:
            parts = urlsplit(dest)
        except ValueError:
            errors.append(f"{label} release notes contain an invalid link destination: {dest}")
            continue
        scheme = parts.scheme.lower()
        if scheme in {"http", "https"} and parts.netloc:
            continue
        if scheme == "mailto" and parts.path:
            continue
        errors.append(f"{label} release notes must not use relative link or image paths: {dest}")
    return errors


def strip_aligned(visible_slice, uncommented_slice):
    body = visible_slice.strip()
    if not body:
        return "", ""
    leading = len(visible_slice) - len(visible_slice.lstrip())
    start_line = visible_slice[:leading].count("\n")
    lines = uncommented_slice.split("\n")
    return body, "\n".join(lines[start_line:])


def check_release(text, *, draft=False, prerelease=False):
    text = _normalize_newlines(text)
    visible, uncommented, unclosed = _scan_markdown(text, keep_comments=False)
    errors = [f"unclosed HTML comment (line {line_no})" for line_no in unclosed]
    errors.extend(residue_errors(text, visible, "releases/release-template.md", draft=draft))
    errors.extend(secret_errors(text))
    visible, reference_errors = reference_links(visible)
    errors.extend(reference_errors)
    visible_lines = visible.split("\n")
    splits = [i for i, line in enumerate(visible_lines) if re.fullmatch(r"[ \t]*---[ \t]*", line)]
    if len(splits) != 1:
        return errors + ["expected English and Chinese release notes separated by one --- line"]
    cut = splits[0]
    uncommented_lines = uncommented.split("\n")
    parts = ("\n".join(visible_lines[:cut]), "\n".join(visible_lines[cut + 1:]))
    raw_parts = ("\n".join(uncommented_lines[:cut]), "\n".join(uncommented_lines[cut + 1:]))
    if any(not part.strip() for part in parts):
        return errors + ["expected English and Chinese release notes separated by one --- line"]
    layouts = []
    for label, part_slice, raw_slice in zip(("English", "Chinese"), parts, raw_parts):
        part, raw_part = strip_aligned(part_slice, raw_slice)
        first_line = part.splitlines()[0].strip() if part else ""
        if part.startswith(("#", ">", "<", "![", "[![", "⟦code block⟧")) or LIST_ITEM.match(part):
            errors.append(f"{label} release notes must begin with a summary")
        elif LANGUAGE_SWITCH.fullmatch(first_line):
            errors.append(f"{label} release notes must begin with a summary (not a language switch line)")
        headings = list(HEADING.finditer(part))
        alerts = ALERT.findall(part)
        seen_h2 = False
        prev_level = 2
        level_error = False
        skip_error = False
        for heading in headings:
            depth = len(heading[1])
            if depth == 1:
                level_error = True
            elif depth == 2:
                seen_h2 = True
            else:
                if not seen_h2 or heading[2].strip().casefold() in CATEGORY_TITLES_CF:
                    level_error = True
                elif depth > prev_level + 1:
                    skip_error = True
            prev_level = depth
        if level_error:
            errors.append(f"{label} release sections must use level-two headings")
        if skip_error:
            errors.append(f"{label} release subheadings must not skip heading levels")
        if any(
            heading_label(heading[2].strip()).strip().casefold() in LANGUAGE_TITLE or is_version_heading(heading[2])
            for heading in headings
        ):
            errors.append(f"{label} release notes contain a language or version heading")
        if prerelease or "WARNING" in alerts:
            errors.extend(f"{label}: {error}" for error in warning_errors(part))
        errors.extend(relative_link_errors(label, part, draft=draft))
        errors.extend(f"{label}: {error}" for error in folded_section_errors(raw_part, 2))
        errors.extend(f"{label}: {error}" for error in section_errors(part, 2, draft=draft))
        layouts.append(structure(part, 2, raw_part))
    if layouts[0] != layouts[1]:
        errors.append("English and Chinese release categories, item counts, references, shared links or alerts differ")
    return errors


def heading_label(title):
    return re.sub(r"^\[([^\]]+)\](?:\(.*\)|\[[^\]]*\])?$", r"\1", title)


def inspect_changelog(text, *, draft, shared_definitions=None, bilingual=False):
    text = _normalize_newlines(text)
    visible, uncommented, unclosed = _scan_markdown(text, keep_comments=False)
    errors = [f"unclosed HTML comment (line {line_no})" for line_no in unclosed]
    errors.extend(
        residue_errors(
            text,
            visible,
            ("changelog/changelog-version-template.md", "changelog/changelog-version-zh-CN-template.md"),
            draft=draft,
        )
    )
    errors.extend(secret_errors(text))
    entries = []
    layout = []
    seen_versions = set()
    visible, reference_errors = reference_links(visible, shared_definitions)
    errors.extend(reference_errors)
    all_headings = list(HEADING.finditer(visible))
    first_h2 = next((m for m in all_headings if len(m[1]) == 2), None)
    for m in all_headings:
        depth = len(m[1])
        if first_h2 and depth == 1 and m.start() > first_h2.start():
            errors.append(f"unexpected level-one heading after version section: {m[2]}")
        if depth >= 3 and (first_h2 is None or m.start() < first_h2.start()):
            errors.append(f"unexpected level-{depth} heading before first version section: {m[2]}")
    if bilingual:
        for m in all_headings:
            if heading_label(m[2]).strip().casefold() in LANGUAGE_TITLE:
                errors.append("bilingual changelog must not use language headings")
                break
    errors.extend(folded_section_errors(uncommented, 3))
    uncommented_lines = uncommented.split("\n")
    previous_date = None
    for heading, start, end in section_ranges(visible, 2):
        raw_body = visible[start:end]
        leading = len(raw_body) - len(raw_body.lstrip())
        body = raw_body.strip()
        if body:
            body_start_line = visible[:start + leading].count("\n")
            body_end_line = visible[:end].count("\n") if end < len(visible) else len(uncommented_lines)
            uncommented_body = "\n".join(uncommented_lines[body_start_line:body_end_line])
        else:
            uncommented_body = ""
        status = ""
        datestamp = VERSION_DATE.fullmatch(heading)
        if datestamp:
            label = heading_label(datestamp["version"])
            if label.casefold() in UNRELEASED:
                errors.append(f"{heading}: Unreleased cannot have a publication date")
            stamp = datestamp["date"] or datestamp["parenthesized"]
            raw_status = re.sub(r"^[-–—]+\s*", "", (datestamp["status"] or "").strip())
            status = raw_status.strip("()（）[]【】").strip().casefold()
            # The residue check already rejects a date TODO in publishable copy.
            if not re.match(r"^\{\{\s*todo\b", stamp, re.I):
                try:
                    current_date = date.fromisoformat(stamp)
                    if previous_date and current_date > previous_date:
                        errors.append(f"{heading} is out of newest-first order")
                    previous_date = current_date
                except ValueError:
                    errors.append(f"{heading} has an invalid calendar date")
                label = (label, stamp)
        elif heading_label(heading).casefold() in UNRELEASED:
            if entries:
                errors.append("Unreleased must be the first CHANGELOG entry")
            label = "Unreleased"
        elif draft and re.search(r"\{\{\s*todo\b", heading, re.I):
            label = heading_label(re.split(r"\{\{\s*todo\b", heading, maxsplit=1, flags=re.I)[0].rstrip(" -–—"))
        else:
            message = "unrecognized version heading format" if re.search(r"\d{4}-\d{2}-\d{2}", heading) else "needs a version and a YYYY-MM-DD date"
            errors.append(f"{heading}: {message}")
            label = heading
        version = label[0] if isinstance(label, tuple) else label
        version_key = version.casefold()
        if version_key in seen_versions:
            errors.append(f"duplicate CHANGELOG entry: {heading}")
        if version != "Unreleased" and not body:
            errors.append(f"{heading} has no visible content")
        version_part = version.rsplit("@", 1)[-1] if version.rfind("@") > 0 else version
        prerelease = bool(PRERELEASE_VERSION.search(version_part)) or status in PRERELEASE_LABELS
        if prerelease and status in STABLE_LABELS:
            errors.append(f"{heading}: pre-release version has a stable label")
        if prerelease or "WARNING" in ALERT.findall(body):
            errors.extend(f"{heading}: {error}" for error in warning_errors(body))
        seen_versions.add(version_key)
        entries.append(label)
        target = re.match(
            rf"^\[([^\]]+)\](?:\[([^\]]*)\]|\(\s*(?:<([^>\n]+)>|({URL_DEST}))(?:\s+(?:\"[^\"\n]*\"|'[^'\n]*'))?\s*\))?",
            heading,
        )
        url = (target[3] or target[4]) if target else None
        if target and not url:
            ref_name = (target[2] or target[1]).strip()
            msg = f"missing link definition for {ref_name}"
            if msg not in errors:
                errors.append(msg)
        layout.append((prerelease, url, structure(body, 3, uncommented_body)))
        prev_level = 2
        for subheading in HEADING.finditer(body):
            depth = len(subheading[1])
            if subheading[2].strip().casefold() in CATEGORY_TITLES_CF and depth != 3:
                errors.append(f"{heading}: {subheading[2]} must use a level-three heading")
            elif depth > prev_level + 1:
                errors.append(f"{heading}: subheadings must not skip heading levels")
            prev_level = depth
        errors.extend(section_errors(body, 3, draft=draft))
    if not entries:
        errors.append("expected at least one level-two version or Unreleased heading")
    return entries, layout, errors


def changelog_entries(text, *, draft, shared_definitions=None):
    entries, _, errors = inspect_changelog(text, draft=draft, shared_definitions=shared_definitions)
    return entries, errors


def check_changelog(documents, *, draft=False, shared_definitions=None, bilingual=False):
    errors = []
    versions = []
    layouts = []
    for name, text in documents:
        entries, layout, found = inspect_changelog(
            text, draft=draft, shared_definitions=shared_definitions, bilingual=bilingual
        )
        errors.extend(f"{name}: {error}" for error in found)
        versions.append(entries)
        layouts.append(layout)
    if len(documents) == 2:
        if versions[0] != versions[1]:
            errors.append("CHANGELOG versions, dates or order differ between languages")
        elif layouts[0] != layouts[1]:
            for version, en, zh in zip(versions[0], *layouts):
                if en != zh:
                    errors.append(f"{version}: CHANGELOG release status, categories, item counts, references, shared links or alerts differ")
    return errors


def check_bilingual_changelog(text, *, draft=False):
    source = _normalize_newlines(text).lstrip("\ufeff")
    markdown, _, unclosed = _scan_markdown(source, keep_comments=False)
    shared_definitions, reference_errors = link_definitions(markdown)
    visible_lines = markdown.split("\n")
    splits = [i for i, line in enumerate(visible_lines) if re.fullmatch(r"[ \t]*---[ \t]*", line)]
    if len(splits) != 1:
        errors = [f"unclosed HTML comment (line {line_no})" for line_no in unclosed]
        errors.extend(
            residue_errors(
                source,
                markdown,
                ("changelog/changelog-version-template.md", "changelog/changelog-version-zh-CN-template.md"),
                draft=draft,
            )
        )
        errors.extend(secret_errors(source))
        errors.extend(reference_errors)
        errors.append("single-file bilingual format requires one --- separator between languages")
        return errors
    lines = source.split("\n")
    cut = splits[0]
    documents = [("English", "\n".join(lines[:cut])), ("Chinese", "\n".join(lines[cut + 1:]))]
    return reference_errors + check_changelog(
        documents, draft=draft, shared_definitions=shared_definitions, bilingual=True
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="kind", required=True)
    release = subparsers.add_parser("release", help="check one bilingual GitHub Release body")
    release.add_argument("body", type=Path)
    release.add_argument("--prerelease", action="store_true")
    changelog = subparsers.add_parser("changelog", help="check a single-language file, a translated pair, or a bilingual file")
    changelog.add_argument("english", type=Path, metavar="FILE")
    changelog.add_argument("chinese", type=Path, nargs="?")
    changelog.add_argument("--bilingual", action="store_true", help="check one file with English and Chinese halves separated by ---")
    for mode in (release, changelog):
        mode.add_argument("--draft", action="store_true", help="allow editorial TODOs")
    args = parser.parse_args()
    if args.kind == "changelog" and args.bilingual and args.chinese:
        parser.error("--bilingual accepts a single file")
    try:
        if args.kind == "release":
            errors = check_release(args.body.read_text(encoding="utf-8"), draft=args.draft, prerelease=args.prerelease)
        elif args.bilingual:
            errors = check_bilingual_changelog(args.english.read_text(encoding="utf-8"), draft=args.draft)
        else:
            paths = [args.english]
            if args.chinese:
                paths.append(args.chinese)
            documents = [(path, path.read_text(encoding="utf-8")) for path in paths]
            errors = check_changelog(documents, draft=args.draft)
    except (OSError, UnicodeError) as error:
        errors = [str(error)]
    if errors:
        for error in errors:
            print(f"FAIL {error}")
        return 1
    print("OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
