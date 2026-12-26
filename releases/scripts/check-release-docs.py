#!/usr/bin/env python3
"""Check the Markdown structure of delivered Release and CHANGELOG files."""

import argparse
import re
import sys
from collections import Counter
from datetime import date
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit


TODO_PATTERN = r"\{\{\s*todo(?:\s*[:：][^{}\n]*|\s+[^{}\n]+)?\s*\}\}"
TODO_FULL = re.compile(rf"^{TODO_PATTERN}$", re.I)

HEADING = re.compile(r"^ {0,3}(#{1,6})[ \t]+(.+?)(?:[ \t]+#+)?[ \t]*$", re.M)
SETEXT = re.compile(
    r"(?m)^ {0,3}(?!(?:[-+*]|\d{1,9}[.)])[ \t]|`{3}|~{3}|(?:[-*_][ \t]*){3,}$)"
    r"([^\s#<>⟦][^\n]*)\n {0,3}(=+|-+)[ \t]*$"
)
ALERT = re.compile(r"^ {0,3}> \[!(WARNING|IMPORTANT|NOTE|TIP|CAUTION)\][ \t]*$", re.M)
FIELD = re.compile(
    r"(?<!\$)\{\{\s*(TODO(?:\s*[:：][^{}\n]*|\s+[^{}\n]+)?|[^\s{}\n](?:[^{}\n]*[^\s{}\n])?)\s*\}\}",
    re.I,
)
MIGRATION = re.compile(r"(?im)^[ \t]*\*\*(?:Migration|迁移步骤)(?:[:：]\*\*|\*\*[:：])[ \t]*$")
DATE_VALUE = rf"(?:\d{{4}}-\d{{2}}-\d{{2}}|{TODO_PATTERN})"
VERSION_DATE = re.compile(
    rf"^(?P<version>.+?)(?:"
    rf"[ \t]+(?:[-–—][ \t]+(?P<date>{DATE_VALUE})|\((?P<parenthesized>{DATE_VALUE})\))(?:[ \t]+(?P<status>.+))?"
    rf"|[ \t]*（(?P<fullwidth>{DATE_VALUE})）(?:[ \t]*(?P<fw_status>.+))?"
    rf")$",
    re.I,
)
_VER_SUFFIX = r"(?:(?:a|b|rc)\d+)?(?:[+-][A-Za-z0-9.-]+)?"
_STATUS_TAIL = (
    r"(?:\s*(?:[-–—]\s*)?"
    r"(?:[\[(（]?(?:pre[- ]?release|prerelease|stable|预发布版?|正式版|稳定版)[\])）]?))?"
)
VERSION_HEADING_PREFIX = re.compile(
    rf"^(?:(?:release(?:\s+notes)?|version|changelog\s+for)\s+|(?:版本|发布(?:说明)?|更新日志)\s*)"
    rf"(?:v?\d+(?:\.\d+)*{_VER_SUFFIX}|(?:@[A-Za-z0-9_.-]+/)?[A-Za-z0-9_.-]+@v?\d+(?:\.\d+)*{_VER_SUFFIX})"
    r"(?:$|\s|[-–—(\[（])",
    re.I,
)
VERSION_HEADING_PATTERNS = (
    re.compile(rf"^v\d+(?:\.\d+)*{_VER_SUFFIX}{_STATUS_TAIL}$", re.I),
    re.compile(rf"^\d+\.\d+(?:\.\d+)*{_VER_SUFFIX}{_STATUS_TAIL}$", re.I),
    re.compile(
        rf"^(?:@[A-Za-z0-9_.-]+/)?[A-Za-z0-9_.-]+@v?\d+(?:\.\d+)*{_VER_SUFFIX}{_STATUS_TAIL}$",
        re.I,
    ),
    re.compile(rf"^\d{{4}}-\d{{2}}-\d{{2}}{_STATUS_TAIL}$", re.I),
)
PRERELEASE_VERSION = re.compile(
    r"(?:[-.](?:alpha|beta|rc|dev|preview|pre|canary|nightly)(?:[.\d+-]|$)"
    r"|(?:^|[/@-])v?\d+(?:\.\d+)*(?:a|b|rc)\d+(?:[.\d+-]|$))",
    re.I,
)
PRERELEASE_LABELS = {"pre-release", "prerelease", "pre release", "预发布", "预发布版"}
STABLE_LABELS = {"stable", "正式版", "稳定版"}
UNRELEASED = {"unreleased", "未发布"}
LANGUAGE_TITLE = {
    "english", "english version", "chinese", "chinese version",
    "中文", "中文版", "简体中文", "简体中文版",
}
_LANG_LABEL = r"(?:english(?:\s+version)?|中文版?|简体中文版?|chinese(?:\s+version)?|en|zh(?:-cn)?)"
_LANG_LINK = (
    r"(?:\*{1,2}|_{1,2})?"
    rf"\[(?:\*{{1,2}}|_{{1,2}})?{_LANG_LABEL}(?:\*{{1,2}}|_{{1,2}})?\]"
    r"(?:\([^)\n]*\)|\[[^\]\n]*\])"
    r"(?:\*{1,2}|_{1,2})?"
)
_LANG_SWITCH_TOKEN = rf"(?:{_LANG_LINK}|(?:\*{{1,2}}|_{{1,2}})?{_LANG_LABEL}(?:\*{{1,2}}|_{{1,2}})?)"
LANGUAGE_SWITCH = re.compile(
    rf"^(?:{_LANG_SWITCH_TOKEN}(?:\s*[|·•/—-]\s*{_LANG_SWITCH_TOKEN})+|{_LANG_LINK})$",
    re.I,
)

HTML_TAG_BODY = r"""(?:[^>"']|"[^"]*"|'[^']*')*"""
_SEPARATOR_LINE = re.compile(r" {0,3}---[ \t]*")

FENCE_START = re.compile(r"^[ \t]*(?:(`{3,})([^`\n]*)|(~{3,})([^\n]*))$")
SHELL_LANGUAGES = {
    "bash", "sh", "shell", "zsh", "fish", "ksh", "shell-session", "console",
    "powershell", "pwsh", "ps1", "cmd", "bat", "batch", "dos",
}
IGNORED_FENCE_LANGUAGES = {"text", "plaintext", "output", "md", "markdown"}
PROMPT = re.compile(r"^(?:\$ |>>> |PS(?: [^>]+)?> )")
DETAILS_TAG = re.compile(rf"(<details\b{HTML_TAG_BODY}>|</details\s*>)", re.I)
STEP_INTRO = re.compile(
    r"[:：]$|\b(?:steps? below|command below|as follows|the following command)[.!]?$|(?:步骤如下|命令如下|以下命令)[。！]?$",
    re.I,
)
ACTIONABLE_STEP = re.compile(r"^(?:\d+[.)]|[-+*])[ \t]+\S")
UNCOMMENTED_DIRECTIVE = re.compile(
    r"(?m)^[ \t]*(?:OPTIONAL[:：]|REQUIRED[:：]|必需[:：]|To enable[:：]|启用[:：]|Otherwise delete this entire block\.|不需要则整块删除。)"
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
CONNECTION_SECRET = re.compile(r"\b[a-z][a-z0-9+.-]*://[^/\s:@?#]*:([^/\s@?#]{3,})@[^\s/]+", re.I)
SECRET_PLACEHOLDERS = re.compile(
    r"^(?:pass(?:word)?|pwd|secret|token|changeme|redacted|none|null|empty"
    r"|your(?:[_-][a-z0-9]+)+"
    r"|(?:example|placeholder|dummy|test)(?:[_-][a-z0-9_-]+)?"
    r"|sk[-_](?:(?:proj|live|test|ant-api\d+)[-_])?(?:x{8,}|(?:placeholder|example|dummy|your[_-])\S*)"
    r"|x+|[*]+|<[^>]+>|\{\{[^{}]+\}\}|\$\{\{[^{}]+\}\}|\$env:[\w]+|%[\w]+%|\$\{?[\w]+\}?)$",
    re.I,
)


def _normalize_newlines(text):
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _normalize_ref_label(label):
    return re.sub(r"\s+", " ", label.strip()).casefold()


def _preceded_by_odd_backslashes(text, pos):
    count = 0
    idx = pos - 1
    while idx >= 0 and text[idx] == "\\":
        count += 1
        idx -= 1
    return count % 2 == 1


_BLANK_LINE = re.compile(r"\n[ \t]*\n")


def _match_inline_code_at(text, pos):
    """Return end index of a CommonMark inline code span starting at pos, or None."""
    length = len(text)
    if pos >= length or text[pos] != "`" or _preceded_by_odd_backslashes(text, pos):
        return None
    run_end = pos + 1
    while run_end < length and text[run_end] == "`":
        run_end += 1
    tick_len = run_end - pos
    blank = _BLANK_LINE.search(text, run_end)
    limit = blank.start() if blank else length
    search_pos = run_end
    while search_pos < limit:
        c = text.find("`", search_pos, limit)
        if c < 0:
            break
        c_end = c + 1
        while c_end < length and text[c_end] == "`":
            c_end += 1
        if c_end - c == tick_len and c_end <= limit:
            return c_end
        search_pos = c_end
    return None


def _iter_inline_code_spans(text):
    """Yield (start, end) ranges of CommonMark inline code spans (skipping escaped backticks)."""
    pos = 0
    length = len(text)
    while pos < length:
        idx = text.find("`", pos)
        if idx < 0:
            break
        if _preceded_by_odd_backslashes(text, idx):
            pos = idx + 1
            continue
        end = _match_inline_code_at(text, idx)
        if end is not None:
            yield idx, end
            pos = end
        else:
            run_end = idx + 1
            while run_end < length and text[run_end] == "`":
                run_end += 1
            pos = run_end


def _sub_inline_code(repl, text):
    out = []
    pos = 0
    for start, end in _iter_inline_code_spans(text):
        out.append(text[pos:start])
        chunk = text[start:end]
        out.append(repl(chunk) if callable(repl) else repl)
        pos = end
    out.append(text[pos:])
    return "".join(out)


def _mask_inline_code_spaces(text):
    return _sub_inline_code(lambda chunk: re.sub(r"[^\n]", " ", chunk), text)


def _mask_inline_code_keep_offsets(text):
    """Replace inline code spans with same-length non-syntax sentinels preserving offsets and lines."""
    return _sub_inline_code(lambda chunk: re.sub(r"[^\n]", "▪", chunk), text)


def _mask_inline_code_sentinel(text):
    """Replace inline code spans with non-whitespace sentinels on every spanned line."""
    return _sub_inline_code(lambda chunk: "\n".join("⟦code⟧" for _ in chunk.split("\n")), text)


MARKER = re.compile(
    r"(?m)^[ \t]*(?:(?P<bt>\x60{3,})(?P<bt_info>[^\x60\n]*)|(?P<tilde>~{3,})(?P<tilde_info>[^\n]*))$|<!--|\x60+"
)


def _comment_mask(text, start, end):
    """Mask an HTML comment while preserving exact newline count and blocking same-line block syntax."""
    block = text[start:end]
    newlines = block.count("\n")
    line_start = text.rfind("\n", 0, start) + 1
    before_has_nonws = bool(re.sub(r"<!--.*?-->", "", text[line_start:start]).strip())
    line_end = text.find("\n", end)
    after_raw = text[end:] if line_end < 0 else text[end:line_end]
    after_clean = re.sub(r"<!--.*$", "", re.sub(r"<!--.*?-->", "", after_raw))
    after_has_nonws = bool(after_clean.strip())
    if newlines == 0:
        if not before_has_nonws:
            return "⟦comment⟧" if after_has_nonws else re.sub(r"[^\n]", " ", block)
        return " "
    if after_has_nonws:
        return (" " if before_has_nonws else "") + "\n" * newlines + "⟦comment⟧"
    if before_has_nonws:
        return " " + "\n" * newlines
    return re.sub(r"[^\n]", " ", block)


def _scan_markdown(text, *, keep_comments=False):
    """Scan fences, HTML comments, and inline code while preserving source line positions."""
    text = _normalize_newlines(text).lstrip("\ufeff")
    visible, uncommented = [], []
    unclosed_comments = []
    unclosed_fences = []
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
            if close:
                body_text = text[end:close.start()]
                end = close.end()
            else:
                unclosed_fences.append(text.count("\n", 0, marker.start()) + 1)
                body_text = text[end:]
                end = len(text)
            blank = "\n" * text.count("\n", marker.start(), end)
            has_body = any(line.strip() for line in body_text.splitlines())
            visible.append(blank if (keep_comments or not has_body) else "⟦code block⟧" + blank)
            uncommented.append(text[marker.start():end])
        elif marker[0] == "<!--":
            close = text.find("-->", end)
            if close < 0:
                unclosed_comments.append(text.count("\n", 0, marker.start()) + 1)
                end = len(text)
            else:
                end = close + 3
            block = text[marker.start():end]
            masked = _comment_mask(text, marker.start(), end)
            visible.append(block if keep_comments else masked)
            uncommented.append(masked)
        else:
            if _preceded_by_odd_backslashes(text, marker.start()):
                end = marker.start() + 1
                span_text = text[marker.start():end]
                visible.append(span_text)
                uncommented.append(span_text)
            else:
                span_end = _match_inline_code_at(text, marker.start())
                if span_end is not None:
                    end = span_end
                    span_text = text[marker.start():end]
                    if keep_comments:
                        visible.append(re.sub(r"[^\n]", " ", span_text))
                    else:
                        visible.append(span_text)
                    uncommented.append(span_text)
                else:
                    span_text = text[marker.start():end]
                    visible.append(span_text)
                    uncommented.append(span_text)
        start = end
    tail = text[start:]
    return "".join(visible) + tail, "".join(uncommented) + tail, unclosed_comments, unclosed_fences


def visible_markdown(text, *, keep_comments=False):
    """Keep source line positions while hiding comments and fenced examples."""
    return _scan_markdown(text, keep_comments=keep_comments)[0]


ROOT = Path(__file__).resolve().parents[2]


def normalize_comment(comment):
    return re.sub(r"\s+", " ", comment).strip()


@lru_cache(maxsize=None)
def template_fields(template):
    text = (ROOT / template).read_text(encoding="utf-8")
    return {match[1].strip() for match in FIELD.finditer(text)}


@lru_cache(maxsize=None)
def template_comments(template):
    """Instruction comments from the template; any of them left in a delivery is residue."""
    text = (ROOT / template).read_text(encoding="utf-8")
    return {normalize_comment(comment) for comment in re.findall(r"<!--(.*?)-->", text, re.S)}


def residue_errors(text, visible, templates, *, draft, line_offset=0):
    text = _normalize_newlines(text).lstrip("\ufeff")
    visible = _normalize_newlines(visible)
    if isinstance(templates, str):
        templates = (templates,)
    errors = []
    expected_comments = set().union(*(template_comments(t) for t in templates))
    expected_fields = set().union(*(template_fields(t) for t in templates))
    prose = _mask_inline_code_spaces(visible)
    directive_prose = _mask_inline_code_sentinel(visible)
    unquoted = visible_markdown(text, keep_comments=True)
    instruction_line = None
    for match in re.finditer(r"<!--(.*?)-->", unquoted, re.S):
        comment = match[1]
        if TEMPLATE_COMMENT_DIRECTIVE.search(comment) or normalize_comment(comment) in expected_comments:
            instruction_line = line_offset + unquoted.count("\n", 0, match.start()) + 1
            break
    if instruction_line is None:
        directive = UNCOMMENTED_DIRECTIVE.search(directive_prose)
        if directive:
            instruction_line = line_offset + directive_prose.count("\n", 0, directive.start()) + 1
    if instruction_line is not None:
        errors.append(f"template instructions remain (line {instruction_line})")
    prose_fields = {match[1].strip() for match in FIELD.finditer(prose)}
    reported_todo = False
    reported_field = False
    for field in FIELD.finditer(text):
        raw = field[1].strip()
        todo = bool(re.match(r"^todo(?:\s*[:：]|\s|$)", raw, re.I))
        line_no = line_offset + text.count("\n", 0, field.start()) + 1
        if todo:
            if not draft and not reported_todo:
                errors.append(f"unresolved editorial TODO (line {line_no})")
                reported_todo = True
        elif (raw in expected_fields or raw in prose_fields) and not reported_field:
            errors.append(f"unresolved template field (line {line_no})")
            reported_field = True
    return list(dict.fromkeys(errors))


def secret_errors(text, *, line_offset=0):
    text = _normalize_newlines(text).lstrip("\ufeff")
    *formats, assigned_value = SECRET_PATTERNS
    errors = []
    for pattern in formats:
        is_sk = pattern in SK_SECRET_PATTERNS
        for match in pattern.finditer(text):
            if is_sk:
                suffix = SK_PREFIX.sub("", match[0], count=1)
                if SK_PLACEHOLDER_SUFFIX.search(suffix):
                    continue
            line_no = line_offset + text.count("\n", 0, match.start()) + 1
            errors.append(f"matches a live-secret pattern (line {line_no}): {pattern.pattern}")
            break
    for match in assigned_value.finditer(text):
        sep = match[2]
        if match[4] is not None:
            value = match[4]
            if (re.match(r"(?i)^https?://", value) and "@" not in value) or value.startswith(("./", "../")):
                continue
        else:
            value = match[5].rstrip(".,;:!?。，；：！？")
            if len(value) < 12:
                continue
            if re.match(r"(?i)^(?:https?://|\.\.?/|/)", value):
                continue
            if sep == ":" and (re.fullmatch(r"[A-Za-z][a-z]+", value) or not value.isascii()):
                continue
        if not SECRET_PLACEHOLDERS.fullmatch(value):
            line_no = line_offset + text.count("\n", 0, match.start(1)) + 1
            errors.append(f"matches a possible secret assignment (line {line_no})")
            break
    for match in CONNECTION_SECRET.finditer(text):
        if not SECRET_PLACEHOLDERS.fullmatch(match[1]):
            line_no = line_offset + text.count("\n", 0, match.start()) + 1
            errors.append(f"matches a connection string with embedded credentials (line {line_no})")
            break
    return errors


def _find_headings(text):
    """Return list of (start, end, depth, title) for ATX and Setext headings in source order."""
    masked = _mask_inline_code_keep_offsets(text)
    lines = masked.split("\n")
    raw_lines = text.split("\n")
    offsets = []
    pos = 0
    for line in lines:
        offsets.append(pos)
        pos += len(line) + 1
    headings = []
    i = 0
    while i < len(lines):
        line = lines[i]
        m = HEADING.match(line)
        if m:
            raw_m = HEADING.match(raw_lines[i])
            title = raw_m[2] if raw_m else m[2]
            headings.append((offsets[i], offsets[i] + len(line), len(m[1]), title))
            i += 1
            continue
        if i + 1 < len(lines) and SETEXT.fullmatch(line + "\n" + lines[i + 1]):
            depth = 1 if lines[i + 1].strip().startswith("=") else 2
            title = raw_lines[i].strip()
            end = offsets[i + 1] + len(lines[i + 1])
            headings.append((offsets[i], end, depth, title))
            i += 2
            continue
        i += 1
    return headings


def sections(visible, level):
    for heading, start, end in section_ranges(visible, level):
        yield heading, visible[start:end].strip()


def section_ranges(visible, level):
    headings = [h for h in _find_headings(visible) if h[2] <= level]
    for index, (_, h_end, depth, title) in enumerate(headings):
        if depth == level:
            end = headings[index + 1][0] if index + 1 < len(headings) else len(visible)
            yield title, h_end, end


def canonical_category(heading):
    cf = heading.strip().casefold()
    return CATEGORY_CF.get(cf, heading.strip())


def _strip_details(text):
    """Remove <details>...</details> contents while preserving line count."""
    out = []
    depth = 0
    for fragment in DETAILS_TAG.split(text):
        if DETAILS_TAG.fullmatch(fragment):
            depth = max(depth - 1, 0) if fragment.startswith("</") else depth + 1
            out.append("\n" * fragment.count("\n"))
        elif depth == 0:
            out.append(fragment)
        else:
            out.append("\n" * fragment.count("\n"))
    return "".join(out)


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
            visible_body = _strip_details(body)
            migrations = list(MIGRATION.finditer(visible_body))
            if migrations:
                migration_blocks = []
                for m_idx, match in enumerate(migrations):
                    block = visible_body[
                        match.end():migrations[m_idx + 1].start() if m_idx + 1 < len(migrations) else len(visible_body)
                    ]
                    block_headings = _find_headings(block)
                    if block_headings:
                        block = block[:block_headings[0][0]]
                    migration_blocks.append(block)
            else:
                migration_blocks = [visible_body]
            for block in migration_blocks:
                if not re.search(r"(?m)^[ \t]*1[.)][ \t]+\S", block) and not (
                    draft and re.search(TODO_PATTERN, block, re.I)
                ):
                    errors.append(f"{heading} needs numbered migration steps or a draft TODO")
                    break
        if category == "Highlights" and index:
            if index > 1 or canonical_category(headings[0][0]) != "Breaking Changes":
                errors.append(f"{heading} must follow the summary, alerts and any Breaking Changes")
    all_headings = _find_headings(visible)
    for idx, (_, h_end, h_depth, h_title) in enumerate(all_headings):
        if h_depth > level:
            next_start = next(
                (nh_start for nh_start, _, nh_depth, _ in all_headings[idx + 1:] if nh_depth <= h_depth),
                len(visible),
            )
            if not visible[h_end:next_start].strip():
                errors.append(f"{h_title} has no visible content")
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
CATEGORY_CF = {title.casefold(): canonical for title, canonical in CATEGORY.items()}
for _canonical in KNOWN_CATEGORIES:
    CATEGORY_CF.setdefault(_canonical.casefold(), _canonical)
CATEGORY_TITLES_CF = set(CATEGORY_CF)
CORE_UNFOLDED_CATEGORIES = {
    "Breaking Changes", "Added", "Changed", "Fixed", "Security",
    "Deprecated & Removed", "Deprecated", "Removed", "Installation & Upgrade",
}
LIST_ITEM = re.compile(r"^[ \t]*(?:[-+*]|\d+[.)])[ \t]+\S", re.M)
# A "#" after "#", a quote, "=", or "&" (as in ##333, fill="#333", or &#39;) is not an issue reference.
ISSUE = re.compile(r"(?<![A-Za-z0-9_/#\"'=&])(?:[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)?#[0-9]+(?![A-Za-z0-9_])")
HANDLE = re.compile(r"(?<![A-Za-z0-9_./-])@[A-Za-z0-9-]+")
URL_DEST = r"(?:[^\s()<>]|\([^\s()<>]*\))+"
MD_TITLE = r"""(?:\s+(?:"[^"\n]*"|'[^'\n]*'|\([^)\n]*\)))?"""
IMAGE = re.compile(
    rf"(?<!\\)!\[([^\]\n]*)\]\(\s*(?:<([^<>\n]+)>|({URL_DEST})){MD_TITLE}\s*\)"
)
IMAGE_ANY = re.compile(
    rf"(?<!\\)!\[([^\]\n]*)\]\(\s*(?:<([^<>\n]*)>|({URL_DEST})|()){MD_TITLE}\s*\)"
)
LINK = re.compile(
    rf"(?:\[!\[([^\]\n]*)\]\(\s*(?:<[^<>\n]+>|{URL_DEST}){MD_TITLE}\s*\)\]|(?<!!)\[([^\[\]\n]*)\])"
    rf"\(\s*(?:<([^<>\n]+)>|({URL_DEST})){MD_TITLE}\s*\)"
)
MARKDOWN_DEST_SCAN = re.compile(
    rf"(?<!\\)\]\(\s*(?:<([^<>\n]+)>|({URL_DEST})){MD_TITLE}\s*\)"
)
EMPTY_INLINE_LINK = re.compile(
    r"(?<!\\)\[(?:!\[[^\]\n]*\]\([^)\n]*\)|!(?!\[)|\[[^\]\n]*\]|\\.|[^\[\]\n\\!])*(?<!\\)\]"
    rf"\(\s*(?:<\s*>{MD_TITLE})?\s*\)"
)
EXPLICIT_REF = re.compile(r"(?<!\\)\[[^\]\n]+\]\[[^\]\n]*\]")
HTML_ATTR = re.compile(
    r"""([^\s=/>"'`]+)\s*=\s*(?:"([^"]*)"|'([^']*)'|((?:[^\s"'<>`]|/(?!>))+))"""
)
BARE_URL = re.compile(r"https?://[^\s<>\"'\u3002\uff0c\uff1b\uff1a\uff01\uff1f\u3001\uff09\u300b\u300d\u3011]+")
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
    body = re.sub(r"^<[A-Za-z][A-Za-z0-9:-]*", "", tag.strip(), count=1)
    attrs = {}
    for name, double, single, unquoted in HTML_ATTR.findall(body):
        attrs.setdefault(name.lower(), double or single or unquoted)
    return attrs


def _strip_bare_url_trailing(url):
    punct = ".,;:!?'\"」』）】。，；：！？"
    while url:
        if url[-1] in punct:
            url = url[:-1]
        elif url[-1] == ")" and url.count(")") > url.count("("):
            url = url[:-1]
        elif url[-1] == "]" and url.count("]") > url.count("["):
            url = url[:-1]
        elif url[-1] == "}" and url.count("}") > url.count("{"):
            url = url[:-1]
        else:
            break
    return url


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
    text = _normalize_newlines(text)
    lines = text.splitlines()
    start = 0
    while marker := MARKER.search(text, start):
        fence = marker["bt"] or marker["tilde"]
        if fence:
            first = text.count("\n", 0, marker.start())
            language = (marker["bt_info"] if marker["bt"] else marker["tilde_info"]).strip()
            closing = re.compile(r"(?m)^[ \t]*" + re.escape(fence[0]) + rf"{{{len(fence)},}}[ \t]*$")
            close = closing.search(text, marker.end())
            if close:
                close_line = text.count("\n", 0, close.start())
                yield first, min(close_line + 1, len(lines)), language, lines[first + 1:close_line]
                start = close.end()
            else:
                yield first, len(lines), language, lines[first + 1:]
                break
        elif marker[0] == "<!--":
            close = text.find("-->", marker.end())
            start = close + 3 if close >= 0 else len(text)
        else:
            if _preceded_by_odd_backslashes(text, marker.start()):
                start = marker.start() + 1
            else:
                span_end = _match_inline_code_at(text, marker.start())
                start = span_end if span_end is not None else marker.end()


def shell_commands(lines, language):
    commands = []
    prompt_mode = any(PROMPT.match(line.lstrip()) for line in lines)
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
        parts = re.split(r'(\x22(?:\\.|[^\x22\\])*\x22|\x27[^\x27]*\x27)', line)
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
        lines[start:end] = ["⟦code step⟧" if has_step else ""] + [""] * (end - start - 1)
    source = _sub_inline_code(
        lambda chunk: "\n".join("⟦inline code⟧" for _ in chunk.split("\n")),
        "\n".join(lines),
    )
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
    headings = []
    i = 0
    while i < len(lines):
        m = HEADING.match(lines[i])
        if m:
            headings.append((i, len(m[1]), m[2], False))
            i += 1
            continue
        if i + 1 < len(lines) and SETEXT.fullmatch(lines[i] + "\n" + lines[i + 1]):
            h_depth = 1 if lines[i + 1].strip().startswith("=") else 2
            headings.append((i, h_depth, lines[i].strip(), True))
            i += 2
            continue
        i += 1
    errors = []
    for index, (start, h_depth, title, is_setext) in enumerate(headings):
        if canonical_category(title) not in CORE_UNFOLDED_CATEGORIES:
            continue
        if not expanded[start].strip():
            errors.append(f"{title} cannot be folded inside <details>")
            continue
        if h_depth != level:
            continue
        end = next(
            (idx for idx, next_depth, _, _ in headings[index + 1:] if next_depth <= h_depth and expanded[idx].strip()),
            len(lines),
        )
        body_start = start + 2 if is_setext else start + 1
        if not DETAILS_TAG.search("\n".join(lines[body_start:end])):
            continue
        visible_lines = [line.strip() for line in expanded[body_start:end]]
        if not any(
            line and not HEADING.match(line) and not re.fullmatch(r"[-=* _]+", line) and not STEP_INTRO.search(line)
            for line in visible_lines
        ):
            errors.append(f"{title} folds core items or primary steps into <details>")
            continue
        has_folded_code = any(
            lines[idx].strip() == "⟦code step⟧" and not expanded[idx].strip()
            for idx in range(body_start, end)
        )
        if has_folded_code and not any(
            line == "⟦code step⟧"
            or "⟦inline code⟧" in line
            or ACTIONABLE_STEP.match(line)
            or LINK.search(line)
            or EXPLICIT_REF.search(line)
            or re.search(rf"<a\b{HTML_TAG_BODY}>", line, re.I)
            for line in visible_lines
            if line and not HEADING.match(line) and not STEP_INTRO.search(line)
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


DEFINITION = re.compile(
    rf"(?m)^ {{0,3}}\[([^\]\n]+)\]:[ \t]*(?:<([^>\n]+)>|({TODO_PATTERN})|(\S+))[^\n]*$",
    re.I,
)
_INLINE_IMAGE_PAT = rf"!\[[^\]\n]*\]\(\s*(?:<[^<>\n]+>|{URL_DEST}){MD_TITLE}\s*\)"
REF_IMAGE_PAT = re.compile(r"(?<!\\)!\[([^\]\n]*)\](?:\[([^\]\n]*)\])?(?![(:\[])")
REF_LINK_PAT = re.compile(
    rf"(?<!\\)\[({_INLINE_IMAGE_PAT}|!\[[^\]\n]*\]\[[^\]\n]*\])\](?:\[([^\]\n]*)\])?(?![(:\[])"
    r"|(?<!\\)(!\[[^\]\n]*\]\[[^\]\n]*\])"
    r"|(?<![!\\])\[([^\]\n]+)\](?:\[([^\]\n]*)\])?(?![(:\[])"
)


def _format_md_url(url):
    if url and re.fullmatch(URL_DEST, url):
        return url
    return f"<{url}>"


def _definition_matches(visible):
    spans = list(_iter_inline_code_spans(visible))
    return [
        match
        for match in DEFINITION.finditer(visible)
        if not any(s <= match.start() < e for s, e in spans)
    ]


def link_definitions(visible):
    definitions = {}
    errors = []
    for match in _definition_matches(visible):
        label = _normalize_ref_label(match[1])
        if label in definitions:
            errors.append(f"duplicate link definition: {match[1]}")
        definitions.setdefault(label, match[2] or match[3] or match[4])
    return definitions, errors


def reference_links(visible, shared_definitions=None):
    """Resolve references in the namespace of the complete Markdown file."""
    if shared_definitions is None:
        definitions, errors = link_definitions(visible)
    else:
        definitions, errors = shared_definitions, []

    def_matches = _definition_matches(visible)
    if def_matches:
        out = []
        pos = 0
        for match in def_matches:
            out.append(visible[pos:match.start()])
            pos = match.end()
        out.append(visible[pos:])
        stripped = "".join(out)
    else:
        stripped = visible

    seen_missing = set()

    def record_missing(label):
        key = _normalize_ref_label(label)
        if label and key not in definitions and key not in seen_missing:
            seen_missing.add(key)
            errors.append(f"missing link definition for {label}")

    def expand_images(segment):
        def repl(match):
            alt, ref = match[1], match[2]
            if ref is not None:
                if ref and not ref.strip():
                    return match[0]
                label = (ref or alt).strip()
                url = definitions.get(_normalize_ref_label(label)) if label else None
                if url is not None:
                    return f"![{alt}]({_format_md_url(url)})"
                record_missing(label)
                return match[0]
            label = alt.strip()
            url = definitions.get(_normalize_ref_label(label)) if label else None
            return f"![{alt}]({_format_md_url(url)})" if url is not None else match[0]

        return REF_IMAGE_PAT.sub(repl, segment)

    def expand_links(segment):
        def repl(match):
            if match[3] is not None:
                return match[0]
            if match[1] is not None:
                inner, ref = match[1], match[2]
            else:
                inner, ref = match[4], match[5]
            if ref is not None:
                if ref and not ref.strip():
                    return match[0]
                label = (ref or inner).strip()
                url = definitions.get(_normalize_ref_label(label)) if label else None
                if url is not None:
                    return f"[{inner}]({_format_md_url(url)})"
                record_missing(label)
                return match[0]
            label = inner.strip()
            url = definitions.get(_normalize_ref_label(label)) if label else None
            return f"[{inner}]({_format_md_url(url)})" if url is not None else match[0]

        return REF_LINK_PAT.sub(repl, segment)

    def apply_outside_inline_code(text, fn):
        parts = []
        pos = 0
        for s, e in _iter_inline_code_spans(text):
            parts.append(fn(text[pos:s]))
            parts.append(text[s:e])
            pos = e
        parts.append(fn(text[pos:]))
        return "".join(parts)

    expanded = apply_outside_inline_code(stripped, expand_images)
    expanded = apply_outside_inline_code(expanded, expand_links)
    return expanded, errors


def extract_checksums(body):
    checksums = []
    for s, e in _iter_inline_code_spans(body):
        checksums.extend(m[0].lower() for m in CHECKSUM_INLINE.finditer(body[s:e]))
    plain = _mask_inline_code_spaces(body)
    plain = IMAGE.sub(" ", plain)
    plain = LINK.sub(" ", plain)
    plain = BARE_URL.sub(" ", plain)
    checksums.extend(m[0].lower() for m in CHECKSUM_PROSE.finditer(plain))
    return checksums


def _normalize_draft_url(url, *, draft):
    if draft and url and TODO_FULL.fullmatch(url.strip()):
        return "{{TODO}}"
    return url


def section_facts(body, category, block_commands=(), block_checksums=(), *, draft=False):
    prose = _mask_inline_code_spaces(body)
    shared = []
    for img_alt, text_label, angle, plain in LINK.findall(prose):
        url = angle or plain
        if shared_link(img_alt or text_label or "", url, category):
            shared.append(_normalize_draft_url(url, draft=draft))
    seen_a_starts = set()
    for match in re.finditer(rf"<a\b({HTML_TAG_BODY})>(.*?)</a\s*>", prose, re.I | re.S):
        seen_a_starts.add(match.start())
        href = html_attributes("<a" + match[1] + ">").get("href", "")
        label = re.sub(rf"</?[A-Za-z!]{HTML_TAG_BODY}>", "", match[2]).strip()
        if href and shared_link(label, href, category):
            shared.append(_normalize_draft_url(href, draft=draft))
    for match in re.finditer(rf"<a\b{HTML_TAG_BODY}>", prose, re.I):
        if match.start() in seen_a_starts:
            continue
        href = html_attributes(match[0]).get("href", "")
        if href and shared_link("", href, category):
            shared.append(_normalize_draft_url(href, draft=draft))
    plain_for_bare = re.sub(rf"<a\b{HTML_TAG_BODY}>.*?</a\s*>", " ", prose, flags=re.I | re.S)
    plain_for_bare = IMAGE.sub(
        " ",
        LINK.sub(" ", re.sub(rf"<(?:img|source|a|video)\b{HTML_TAG_BODY}>", " ", plain_for_bare, flags=re.I)),
    )
    for match in BARE_URL.finditer(plain_for_bare):
        url = _strip_bare_url_trailing(match[0])
        if shared_link("", url, category):
            shared.append(_normalize_draft_url(url, draft=draft))
    if category == "Highlights":
        for _, angle, plain in IMAGE.findall(prose):
            shared.append(_normalize_draft_url(angle or plain, draft=draft))
        for tag in re.findall(rf"<img\b{HTML_TAG_BODY}>", prose, re.I):
            attrs = html_attributes(tag)
            if attrs.get("src"):
                shared.append(_normalize_draft_url(attrs["src"], draft=draft))
            if attrs.get("srcset"):
                shared.extend(_normalize_draft_url(u, draft=draft) for u in srcset_urls(attrs["srcset"]))
        for tag in re.findall(rf"<source\b{HTML_TAG_BODY}>", prose, re.I):
            attrs = html_attributes(tag)
            if attrs.get("src"):
                shared.append(_normalize_draft_url(attrs["src"], draft=draft))
            if attrs.get("srcset"):
                shared.extend(_normalize_draft_url(u, draft=draft) for u in srcset_urls(attrs["srcset"]))
        for tag in re.findall(rf"<video\b{HTML_TAG_BODY}>", prose, re.I):
            attrs = html_attributes(tag)
            for key in ("src", "poster"):
                if attrs.get(key):
                    shared.append(_normalize_draft_url(attrs[key], draft=draft))
    # Mask link destinations and HTML tag attributes before scanning for #123 issue numbers and @handles.
    issue_text = LINK.sub(lambda m: f"[{m[1] or m[2] or ''}]()", prose)
    issue_text = IMAGE.sub(" ", issue_text)
    issue_text = re.sub(rf"</?[A-Za-z]{HTML_TAG_BODY}>", " ", issue_text)
    handle_text = BARE_URL.sub(" ", issue_text)
    # Contributor handles must match on both sides; GitHub usernames are case-insensitive.
    handles = [handle.lower() for handle in HANDLE.findall(handle_text)] if category == "Contributors" else []
    subheadings = tuple(depth for _, _, depth, _ in _find_headings(body))
    masked_body = _mask_inline_code_keep_offsets(body)
    return (
        category,
        len(LIST_ITEM.findall(masked_body)),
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
            cmds = shell_commands(lines, language) if (language in SHELL_LANGUAGES or language == "") else ()
            commands.append((language, cmds))
    return commands


def section_fenced_checksums(blocks, start_line, end_line):
    checksums = []
    for block_start, _, _, lines in blocks:
        if start_line <= block_start < end_line:
            checksums.extend(extract_checksums("\n".join(lines)))
    return checksums


def structure(part, level, uncommented_part=None, *, draft=False):
    blocks = list(fenced_blocks(uncommented_part)) if uncommented_part is not None else []
    total_lines = len(uncommented_part.splitlines()) if uncommented_part is not None else part.count("\n") + 1
    all_headings = _find_headings(part)
    first = all_headings[0] if all_headings else None
    summary = part[:first[0]] if first else part
    summary_end_line = part[:first[0]].count("\n") if first else total_lines
    summary_cmds = section_fenced_commands(blocks, 0, summary_end_line)
    summary_checksums = section_fenced_checksums(blocks, 0, summary_end_line)
    facts = [section_facts(summary, "summary", summary_cmds, summary_checksums, draft=draft)]
    for heading, start, end in section_ranges(part, level):
        body = part[start:end].strip()
        category = canonical_category(heading)
        start_line = part[:start].count("\n")
        end_line = part[:end].count("\n") if end < len(part) else total_lines
        cmds = section_fenced_commands(blocks, start_line, end_line)
        checksums = section_fenced_checksums(blocks, start_line, end_line)
        # Repository-specific translated titles need human review.
        facts.append(
            section_facts(
                body,
                category if category in KNOWN_CATEGORIES else "custom",
                cmds,
                checksums,
                draft=draft,
            )
        )
    return facts, ALERT.findall(_mask_inline_code_keep_offsets(part))


def warning_errors(part):
    masked = _mask_inline_code_keep_offsets(part)
    warnings = [match for match in ALERT.finditer(masked) if match[1] == "WARNING"]
    headings = _find_headings(part)
    first_heading_start = headings[0][0] if headings else None
    if len(warnings) > 1 or (
        first_heading_start is not None and any(match.start() > first_heading_start for match in warnings)
    ):
        return ["only one WARNING alert is allowed, and it must appear immediately after the summary"]
    paragraphs = re.split(r"\n[ \t]*\n", masked.strip(), maxsplit=1)
    if len(paragraphs) == 2:
        summary, remainder = paragraphs
        block_summary = bool(_find_headings(summary)) or bool(
            re.search(
                r"(?m)^[ \t]*(?:#|>|<details\b|!\[|\[!\[|<img\b|<video\b|<picture\b|[-+*][ \t]+|\d+[.)][ \t]+|⟦code block⟧)",
                summary,
                re.I,
            )
        )
        cleaned_remainder = re.sub(r"^(?:[ \t]*\n)+", "", remainder)
        warning = re.match(
            r"^ {0,3}> \[!WARNING\][ \t]*\n(?: {0,3}>[ \t]*\n)* {0,3}>[ \t]*[^\s>]",
            cleaned_remainder,
        )
        if not block_summary and warning:
            return []
    return ["expected a visible, nonempty WARNING immediately after the summary"]


def is_version_heading(title):
    stripped = title.strip()
    cleaned = heading_label(stripped).strip()
    unlinked = re.sub(r"^\[([^\]]+)\](?:\([^)\n]*\)|\[[^\]\n]*\])", r"\1", stripped).strip()
    for candidate in dict.fromkeys((stripped, cleaned, unlinked)):
        if VERSION_DATE.fullmatch(candidate):
            return True
        if VERSION_HEADING_PREFIX.match(candidate):
            return True
        if any(pattern.fullmatch(candidate) for pattern in VERSION_HEADING_PATTERNS):
            return True
    return False


_HTML_TAG_STRIP = re.compile(rf"</?[A-Za-z][A-Za-z0-9-]*(?:\s+{HTML_TAG_BODY})?/?>")
_EMAIL_AUTOLINK = re.compile(r"^[^\s<>@]+@[^\s<>@]+\.[^\s<>@]+$")


def empty_link_errors(visible, *, label="", line_offset=0):
    prose = _mask_inline_code_spaces(visible)
    prefix = f"{label}: " if label else ""
    errors = []
    for match in EMPTY_INLINE_LINK.finditer(prose):
        line_no = line_offset + prose.count("\n", 0, match.start()) + 1
        errors.append(f"{prefix}empty link destination (line {line_no})")
    return errors


def empty_alt_errors(visible, *, label="", line_offset=0):
    prose = _mask_inline_code_spaces(visible)
    prefix = f"{label}: " if label else ""
    errors = []
    for match in IMAGE_ANY.finditer(prose):
        if not match[1].strip():
            line_no = line_offset + prose.count("\n", 0, match.start()) + 1
            errors.append(f"{prefix}image needs a descriptive alt text (line {line_no})")
    for match in re.finditer(r"(?<!\\)!\[([^\]\n]*)\]\[[^\]\n]*\]", prose):
        if not match[1].strip():
            line_no = line_offset + prose.count("\n", 0, match.start()) + 1
            errors.append(f"{prefix}image needs a descriptive alt text (line {line_no})")
    for tag_match in re.finditer(rf"<img\b{HTML_TAG_BODY}>", prose, re.I):
        attrs = html_attributes(tag_match[0])
        if not attrs.get("alt", "").strip():
            line_no = line_offset + prose.count("\n", 0, tag_match.start()) + 1
            errors.append(f"{prefix}image needs a descriptive alt text (line {line_no})")
    return errors


def relative_link_errors(label, visible, *, draft):
    prose = _mask_inline_code_spaces(visible)
    destinations = [angle or plain for _, _, angle, plain in LINK.findall(prose)]
    destinations.extend(angle or plain for _, angle, plain in IMAGE.findall(prose))
    destinations.extend(angle or plain for angle, plain in MARKDOWN_DEST_SCAN.findall(prose))
    for tag in re.findall(rf"<(?:img|source|a|video)\b{HTML_TAG_BODY}>", prose, re.I):
        attrs = html_attributes(tag)
        for key in ("src", "href", "poster"):
            if attrs.get(key):
                destinations.append(attrs[key])
        if attrs.get("srcset"):
            destinations.extend(srcset_urls(attrs["srcset"]))
    cleaned_for_angle = MARKDOWN_DEST_SCAN.sub("]", prose)
    cleaned_for_angle = _HTML_TAG_STRIP.sub(" ", cleaned_for_angle)
    for angle_match in re.finditer(r"<([^<>\s]+)>", cleaned_for_angle):
        candidate = angle_match[1]
        if _EMAIL_AUTOLINK.fullmatch(candidate):
            continue
        if any(ch in candidate for ch in "./:"):
            destinations.append(candidate)
    errors = []
    for dest in dict.fromkeys(destinations):
        if dest.startswith("#"):
            continue
        if draft and TODO_FULL.fullmatch(dest.strip()):
            continue
        try:
            parts = urlsplit(dest)
            _ = parts.port
        except ValueError:
            errors.append(f"{label} release notes contain an invalid link destination: {dest}")
            continue
        scheme = parts.scheme.lower()
        if scheme in {"http", "https"}:
            if parts.hostname:
                continue
            errors.append(f"{label} release notes contain an invalid link destination: {dest}")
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
    raw_source = _normalize_newlines(text).lstrip("\ufeff")
    visible, uncommented, unclosed_comments, unclosed_fences = _scan_markdown(raw_source, keep_comments=False)
    errors = [f"unclosed HTML comment (line {line_no})" for line_no in unclosed_comments]
    errors.extend(f"unclosed fenced code block (line {line_no})" for line_no in unclosed_fences)
    errors.extend(residue_errors(raw_source, visible, "releases/release-template.md", draft=draft))
    errors.extend(secret_errors(raw_source))
    visible, reference_errors = reference_links(visible)
    errors.extend(reference_errors)
    visible_lines = visible.split("\n")
    block_visible_lines = _mask_inline_code_keep_offsets(visible).split("\n")
    raw_lines = raw_source.split("\n")
    splits = [
        i for i, (vline, rline) in enumerate(zip(block_visible_lines, raw_lines))
        if _SEPARATOR_LINE.fullmatch(vline) and _SEPARATOR_LINE.fullmatch(rline)
    ]
    if len(splits) != 1:
        return errors + ["expected English and Chinese release notes separated by one --- line"]
    cut = splits[0]
    uncommented_lines = uncommented.split("\n")
    parts = ("\n".join(visible_lines[:cut]), "\n".join(visible_lines[cut + 1:]))
    raw_parts = ("\n".join(uncommented_lines[:cut]), "\n".join(uncommented_lines[cut + 1:]))
    part_offsets = (0, cut + 1)
    if any(not part.strip() for part in parts):
        return errors + ["expected English and Chinese release notes separated by one --- line"]
    layouts = []
    for label, part_slice, raw_slice, offset in zip(("English", "Chinese"), parts, raw_parts, part_offsets):
        part, raw_part = strip_aligned(part_slice, raw_slice)
        first_line = part.splitlines()[0].strip() if part else ""
        headings = _find_headings(part)
        if (
            part.startswith(("#", ">", "<", "![", "[![", "⟦code block⟧"))
            or LIST_ITEM.match(part)
            or (headings and headings[0][0] == 0)
        ):
            errors.append(f"{label} release notes must begin with a summary")
        elif LANGUAGE_SWITCH.fullmatch(first_line):
            errors.append(f"{label} release notes must begin with a summary (not a language switch line)")
        alerts = ALERT.findall(_mask_inline_code_keep_offsets(part))
        seen_h2 = False
        prev_level = 2
        level_error = False
        skip_error = False
        for _, _, depth, title in headings:
            if depth == 1:
                level_error = True
            elif depth == 2:
                seen_h2 = True
            else:
                if not seen_h2 or title.strip().casefold() in CATEGORY_TITLES_CF:
                    level_error = True
                elif depth > prev_level + 1:
                    skip_error = True
            prev_level = depth
        if level_error:
            errors.append(f"{label} release sections must use level-two headings")
        if skip_error:
            errors.append(f"{label} release subheadings must not skip heading levels")
        if any(
            heading_label(title.strip()).strip().casefold() in LANGUAGE_TITLE or is_version_heading(title)
            for _, _, _, title in headings
        ):
            errors.append(f"{label} release notes contain a language or version heading")
        if prerelease or "WARNING" in alerts:
            errors.extend(f"{label}: {error}" for error in warning_errors(part))
        errors.extend(empty_link_errors(part_slice, label=label, line_offset=offset))
        errors.extend(empty_alt_errors(part_slice, label=label, line_offset=offset))
        errors.extend(relative_link_errors(label, part, draft=draft))
        errors.extend(f"{label}: {error}" for error in folded_section_errors(raw_part, 2))
        errors.extend(f"{label}: {error}" for error in section_errors(part, 2, draft=draft))
        layouts.append(structure(part, 2, raw_part, draft=draft))
    if layouts[0] != layouts[1]:
        errors.append("English and Chinese release categories, item counts, references, shared links or alerts differ")
    return errors


def heading_label(title):
    return re.sub(r"^\[([^\]]+)\](?:\(.*\)|\[[^\]]*\])?$", r"\1", title)


def inspect_changelog(text, *, draft, shared_definitions=None, bilingual=False, line_offset=0):
    raw_source = _normalize_newlines(text).lstrip("\ufeff")
    visible, uncommented, unclosed_comments, unclosed_fences = _scan_markdown(raw_source, keep_comments=False)
    errors = [f"unclosed HTML comment (line {line_offset + line_no})" for line_no in unclosed_comments]
    errors.extend(f"unclosed fenced code block (line {line_offset + line_no})" for line_no in unclosed_fences)
    errors.extend(
        residue_errors(
            raw_source,
            visible,
            ("changelog/changelog-version-template.md", "changelog/changelog-version-zh-CN-template.md"),
            draft=draft,
            line_offset=line_offset,
        )
    )
    errors.extend(secret_errors(raw_source, line_offset=line_offset))
    entries = []
    layout = []
    seen_versions = set()
    visible, reference_errors = reference_links(visible, shared_definitions)
    errors.extend(reference_errors)
    errors.extend(empty_link_errors(visible, line_offset=line_offset))
    errors.extend(empty_alt_errors(visible, line_offset=line_offset))
    all_headings = _find_headings(visible)
    first_h2 = next((h for h in all_headings if h[2] == 2), None)
    pre_h1s = [
        h for h in all_headings
        if h[2] == 1 and (first_h2 is None or h[0] < first_h2[0])
    ]
    if len(pre_h1s) > 1:
        errors.append(f"duplicate level-one heading before first version section: {pre_h1s[1][3]}")
    for h_start, _, depth, title in all_headings:
        if first_h2 and depth == 1 and h_start > first_h2[0]:
            errors.append(f"unexpected level-one heading after version section: {title}")
        if depth >= 3 and (first_h2 is None or h_start < first_h2[0]):
            errors.append(f"unexpected level-{depth} heading before first version section: {title}")
    if bilingual:
        for _, _, _, title in all_headings:
            if heading_label(title).strip().casefold() in LANGUAGE_TITLE:
                errors.append("bilingual changelog must not use language headings")
                break
        pre_end = first_h2[0] if first_h2 else len(visible)
        pre_masked = _mask_inline_code_keep_offsets(visible[:pre_end])
        for vline, mline in zip(visible[:pre_end].split("\n"), pre_masked.split("\n")):
            stripped_line = vline.strip()
            if stripped_line and "▪" not in mline and LANGUAGE_SWITCH.fullmatch(stripped_line):
                errors.append("bilingual changelog must not contain a language switch line")
                break
    errors.extend(folded_section_errors(uncommented, 3))
    uncommented_lines = uncommented.split("\n")
    previous_date = None
    todo_version_idx = 0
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
            if draft and TODO_FULL.fullmatch(label.strip()):
                todo_version_idx += 1
                label = f"__TODO_VERSION_{todo_version_idx}__"
            if label.casefold() in UNRELEASED:
                errors.append(f"{heading}: Unreleased cannot have a publication date")
            stamp = datestamp["date"] or datestamp["parenthesized"] or datestamp["fullwidth"]
            raw_status_field = datestamp["status"] or datestamp["fw_status"] or ""
            raw_status = re.sub(r"^[-–—]+\s*", "", raw_status_field.strip())
            status = raw_status.strip("()（）[]【】").strip().casefold()
            # The residue check already rejects a date TODO in publishable copy.
            if re.match(r"^\{\{\s*todo\b", stamp, re.I):
                if draft:
                    label = (label, "{{TODO}}")
            else:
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
        elif draft and re.search(TODO_PATTERN, heading, re.I):
            prefix = heading_label(
                re.split(r"\{\{\s*todo\b", heading, maxsplit=1, flags=re.I)[0].rstrip(" -–—")
            ).strip()
            if prefix:
                label = prefix
            else:
                todo_version_idx += 1
                label = f"__TODO_VERSION_{todo_version_idx}__"
        else:
            message = (
                "unrecognized version heading format"
                if re.search(r"\d{4}-\d{2}-\d{2}", heading)
                else "needs a version and a YYYY-MM-DD date"
            )
            errors.append(f"{heading}: {message}")
            label = heading
        version = label[0] if isinstance(label, tuple) else label
        version_key = version.casefold()
        if version_key in seen_versions:
            errors.append(f"duplicate CHANGELOG entry: {heading}")
        if version != "Unreleased" and not body:
            errors.append(f"{heading} has no visible content")
        version_part = version.rsplit("@", 1)[-1] if version.rfind("@") > 0 else version
        version_core = version_part.split("+", 1)[0]
        prerelease = bool(PRERELEASE_VERSION.search(version_core)) or status in PRERELEASE_LABELS
        if prerelease and status in STABLE_LABELS:
            errors.append(f"{heading}: pre-release version has a stable label")
        if prerelease or "WARNING" in ALERT.findall(_mask_inline_code_keep_offsets(body)):
            errors.extend(f"{heading}: {error}" for error in warning_errors(body))
        seen_versions.add(version_key)
        entries.append(label)
        if re.match(rf"^\[([^\]]+)\]\(\s*(?:<\s*>{MD_TITLE})?\s*\)", heading):
            url = None
        else:
            target = re.match(
                rf"^\[([^\]]+)\](?:\[([^\]]*)\]|\(\s*(?:<([^<>\n]+)>|({URL_DEST})){MD_TITLE}\s*\))?",
                heading,
            )
            url = (target[3] or target[4]) if target else None
            if target and not url:
                ref_name = (target[2] or target[1]).strip()
                msg = f"missing link definition for {ref_name}"
                if msg not in errors:
                    errors.append(msg)
        url = _normalize_draft_url(url, draft=draft)
        layout.append((prerelease, url, structure(body, 3, uncommented_body, draft=draft)))
        prev_level = 2
        for _, _, depth, sub_title in _find_headings(body):
            if sub_title.strip().casefold() in CATEGORY_TITLES_CF and depth != 3:
                errors.append(f"{heading}: {sub_title} must use a level-three heading")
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


def _check_changelog_with_offsets(documents, *, draft=False, shared_definitions=None, bilingual=False):
    errors = []
    versions = []
    layouts = []
    for name, text, offset in documents:
        entries, layout, found = inspect_changelog(
            text,
            draft=draft,
            shared_definitions=shared_definitions,
            bilingual=bilingual,
            line_offset=offset,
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
                    errors.append(
                        f"{version}: CHANGELOG release status, categories, item counts, references, shared links or alerts differ"
                    )
    return errors


def check_changelog(documents, *, draft=False, shared_definitions=None, bilingual=False):
    return _check_changelog_with_offsets(
        [(name, text, 0) for name, text in documents],
        draft=draft,
        shared_definitions=shared_definitions,
        bilingual=bilingual,
    )


def check_bilingual_changelog(text, *, draft=False):
    source = _normalize_newlines(text).lstrip("\ufeff")
    markdown, _, unclosed_comments, unclosed_fences = _scan_markdown(source, keep_comments=False)
    shared_definitions, reference_errors = link_definitions(markdown)
    visible_lines = _mask_inline_code_keep_offsets(markdown).split("\n")
    raw_lines = source.split("\n")
    splits = [
        i for i, (vline, rline) in enumerate(zip(visible_lines, raw_lines))
        if _SEPARATOR_LINE.fullmatch(vline) and _SEPARATOR_LINE.fullmatch(rline)
    ]
    if len(splits) != 1:
        errors = [f"unclosed HTML comment (line {line_no})" for line_no in unclosed_comments]
        errors.extend(f"unclosed fenced code block (line {line_no})" for line_no in unclosed_fences)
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
    cut = splits[0]
    documents = [
        ("English", "\n".join(raw_lines[:cut]), 0),
        ("Chinese", "\n".join(raw_lines[cut + 1:]), cut + 1),
    ]
    return reference_errors + _check_changelog_with_offsets(
        documents, draft=draft, shared_definitions=shared_definitions, bilingual=True
    )


def main():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure") and getattr(stream, "errors", None) in {"strict", "surrogateescape"}:
            stream.reconfigure(errors="backslashreplace")
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="kind", required=True)
    release = subparsers.add_parser("release", help="check one bilingual GitHub Release body")
    release.add_argument("body", type=Path)
    release.add_argument("--prerelease", action="store_true")
    changelog = subparsers.add_parser(
        "changelog", help="check a single-language file, a translated pair, or a bilingual file"
    )
    changelog.add_argument("english", type=Path, metavar="FILE")
    changelog.add_argument("chinese", type=Path, nargs="?")
    changelog.add_argument(
        "--bilingual",
        action="store_true",
        help="check one file with English and Chinese halves separated by ---",
    )
    for mode in (release, changelog):
        mode.add_argument("--draft", action="store_true", help="allow editorial TODOs")
    args = parser.parse_args()
    if args.kind == "changelog" and args.bilingual and args.chinese:
        parser.error("--bilingual accepts a single file")
    try:
        if args.kind == "release":
            errors = check_release(
                args.body.read_text(encoding="utf-8"), draft=args.draft, prerelease=args.prerelease
            )
        elif args.bilingual:
            errors = check_bilingual_changelog(args.english.read_text(encoding="utf-8"), draft=args.draft)
        else:
            paths = [args.english]
            if args.chinese:
                paths.append(args.chinese)
            documents = [(path, path.read_text(encoding="utf-8")) for path in paths]
            errors = check_changelog(documents, draft=args.draft)
    except (OSError, UnicodeError, ValueError, RuntimeError) as error:
        errors = [str(error)]
    if errors:
        for error in errors:
            print(f"FAIL {error}")
        return 1
    print("OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
