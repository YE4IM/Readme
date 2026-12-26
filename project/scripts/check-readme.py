#!/usr/bin/env python3
"""Check README pairs and the bilingual templates in this repository.

Usage:
  python3 project/scripts/check-readme.py all
  python3 project/scripts/check-readme.py templates
  python3 project/scripts/check-readme.py pair README.md README-zh-CN.md --signature remote [--draft] [--fork]
  python3 project/scripts/check-readme.py pair /path/to/README.md /path/to/README-zh-CN.md --signature local [--draft] [--fork]
  python3 project/scripts/check-readme.py badge License MIT [--href <url>]
"""

from __future__ import annotations

import argparse
import html
import os
import re
import sys
import unicodedata
from collections import Counter
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit, urlunsplit

ROOT = Path(__file__).resolve().parents[1]
REMOTE_LIGHT = (
    "https://raw.githubusercontent.com/YE4IM/Readme/main/project/assets/"
    "opc-fish-project-signature.svg"
)
REMOTE_DARK = (
    "https://raw.githubusercontent.com/YE4IM/Readme/main/project/assets/"
    "opc-fish-project-signature-dark.svg"
)
PLACEHOLDER = re.compile(r"\{\{([^{}]+)\}\}")
FENCE_START = re.compile(r"^[ \t]*(?:(`{3,})([^`\n]*)|(~{3,})([^\n]*))$")
SECTION_HEADING = re.compile(r"^ {0,3}(#{1,6})[ \t]+(.+?)(?:[ \t]+#+)?[ \t]*$")
COMMAND_HEADINGS = {
    "installation": "installation",
    "install": "installation",
    "安装": "installation",
    "安装方式": "installation",
    "安装说明": "installation",
    "安装指南": "installation",
    "quick start": "quick start",
    "quickstart": "quick start",
    "getting started": "quick start",
    "快速开始": "quick start",
    "快速上手": "quick start",
}
PAIR_EXTRA_COMMAND_HEADINGS = {
    "usage": "usage",
    "用法": "usage",
    "使用": "usage",
    "使用说明": "usage",
    "使用方法": "usage",
    "tests": "tests",
    "test": "tests",
    "testing": "tests",
    "测试": "tests",
    "deployment": "deployment",
    "deploy": "deployment",
    "部署": "deployment",
    "development": "development",
    "local development": "development",
    "build and development": "development",
    "开发": "development",
    "本地开发": "development",
    "构建与开发": "development",
}
PAIR_COMMAND_HEADINGS = {
    **COMMAND_HEADINGS,
    **PAIR_EXTRA_COMMAND_HEADINGS,
}
SECTION_ALIASES = {
    **COMMAND_HEADINGS,
    **PAIR_EXTRA_COMMAND_HEADINGS,
    "overview": "overview",
    "概述": "overview",
    "status": "status",
    "状态": "status",
    "requirements": "requirements",
    "prerequisites": "requirements",
    "环境要求": "requirements",
    "要求": "requirements",
    "先决条件": "requirements",
    "前置条件": "requirements",
    "features": "features",
    "功能": "features",
    "contents": "contents",
    "table of contents": "contents",
    "目录": "contents",
    "configuration": "configuration",
    "配置": "configuration",
    "documentation": "documentation",
    "文档": "documentation",
    "examples": "examples",
    "示例": "examples",
    "troubleshooting": "troubleshooting",
    "faq": "troubleshooting",
    "frequently asked questions": "troubleshooting",
    "故障排除": "troubleshooting",
    "常见问题": "troubleshooting",
    "security": "security",
    "安全": "security",
    "contributing": "contributing",
    "贡献": "contributing",
    "roadmap": "roadmap",
    "路线图": "roadmap",
    "changelog": "changelog",
    "变更日志": "changelog",
    "community": "community",
    "社区": "community",
    "acknowledgments": "acknowledgments",
    "acknowledgements": "acknowledgments",
    "credits": "acknowledgments",
    "citation": "acknowledgments",
    "acknowledgments and citation": "acknowledgments",
    "致谢": "acknowledgments",
    "鸣谢": "acknowledgments",
    "致谢与引用": "acknowledgments",
    "引用": "acknowledgments",
    "related projects": "related projects",
    "相关项目": "related projects",
    "license": "license",
    "许可证": "license",
    "开源协议": "license",
    "许可协议": "license",
}
SHELL_LANGUAGES = {
    "bash", "sh", "shell", "zsh", "fish", "ksh", "shell-session", "console",
    "powershell", "pwsh", "ps1", "cmd", "bat", "batch", "dos",
}
PROMPT = re.compile(r"^(?:\$ |>>> |PS(?: [^>]+)?> )")
ALERT = re.compile(r"(?m)^ {0,3}> \[!(NOTE|TIP|IMPORTANT|WARNING|CAUTION)\][ \t]*$")
TODO_PATTERN = r"\{\{\s*todo(?:\s*[:：][^{}\n]*)?\s*\}\}"
MARKDOWN_DESTINATION = r"(?:<([^<>\n]+)>|((?:[^\s()<>]|\([^\s()<>]*\))+))"
REFERENCE_DESTINATION = r"(?:<([^<>\n]+)>|(" + TODO_PATTERN + r"|(?:[^\s()<>]|\([^\s()<>]*\))+))"
MARKDOWN_TITLE = r"""(?:[ \t]+(?:"[^"\n]*"|'[^'\n]*'|\([^)\n]*\)))?"""
HTML_TAG_BODY = r"""(?:[^>"']|"[^"]*"|'[^']*')*"""
CONTENT_IMAGE = re.compile(
    r"!\[([^\]\n]*)\]\(\s*" + MARKDOWN_DESTINATION + MARKDOWN_TITLE + r"\s*\)"
)
UNCOMMENTED_DIRECTIVE = re.compile(
    r"(?m)^[ \t]*(?:OPTIONAL[:：]|REQUIRED[:：]|必需[:：]|To enable[:：]|启用[:：]|Otherwise delete this entire block\.|不需要则整块删除。)"
)
SIGNATURE_LINK = re.compile(
    r"\A\s*<a\b(" + HTML_TAG_BODY + r")>\s*(<picture\b" + HTML_TAG_BODY + r">.*?</picture>)\s*</a>",
    re.S | re.I,
)
SIGNATURE_LINK_IN_P = re.compile(SIGNATURE_LINK.pattern + r"\s*\Z", re.S | re.I)
_HTML_OPEN_TAG = re.compile(r"\A\s*<[A-Za-z][A-Za-z0-9:-]*(?=\s|/?>|\Z)")
HTML_ATTRIBUTE = re.compile(
    r"""([^\s=/>]+)\s*=\s*(?:"([^"]*)"|'([^']*)'|((?:[^\s"'<>`/]|/(?!>))+))"""
)
TEMPLATE_TOKEN = re.compile(
    r"<!--(.*?)-->|^(#{1,6}[ \t]+[^\n]+)|^[ \t]*(`{3,}|~{3,})[^\n]*|\{\{([A-Z0-9_]+)\}\}",
    re.S | re.M,
)
COMMENT = re.compile(r"<!--(.*?)-->", re.S)
_SAME_LINE_COMMENT = re.compile(r"<!--[^\n]*?-->")
TEMPLATE_COMMENT_DIRECTIVE = re.compile(
    r"(?m)^[ \t]*(?:OPTIONAL[:：]|REQUIRED[:：]|必需[:：]|To enable[:：]|启用[:：])"
    r"|Otherwise delete this entire block\.|不需要则整块删除。|整块删除"
)
BADGE_EXAMPLE_HEADERS = {
    "## badge color examples",
    "## 徽章配色示例",
    "**badge color examples**",
    "**徽章配色示例**",
}
FORK_NON_UPSTREAM_HOSTS = {
    "opc.fish", "www.opc.fish",
    "opensource.org", "www.opensource.org",
    "spdx.org", "www.spdx.org",
    "choosealicense.com", "www.choosealicense.com",
    "creativecommons.org", "www.creativecommons.org",
    "img.shields.io", "shields.io",
}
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


# Insertion order is the display order. Source is the exclusive fallback.
BADGE_COLORS = {
    "License": "2563EB",
    "Version": "D9381E",
    "Language": "0E8274",
    "Platform": "C6286B",
    "Source": "555555",
}
PLATFORMS = {
    "Browser Extension", "Web", "Windows", "macOS", "Linux", "Desktop", "iOS",
    "Android", "Mobile", "CLI", "Editor Extension", "IDE Plugin", "Design Tool Plugin",
    "Office Add-in", "Server", "Embedded",
}


def _normalize_newlines(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _normalize_ref_label(label: str) -> str:
    return re.sub(r"\s+", " ", label.strip()).casefold()


def _read_utf8(path: Path) -> tuple[str | None, str | None]:
    try:
        return path.read_text(encoding="utf-8"), None
    except (OSError, UnicodeError) as error:
        return None, f"unreadable or non-UTF-8 file {path}: {error}"


def _parse_url(raw: str):
    """Parse a URL and validate its port and http/https hostname; return None if invalid."""
    try:
        parts = urlsplit(raw)
        _ = parts.port
    except ValueError:
        return None
    if parts.scheme.lower() in {"http", "https"} and not parts.hostname:
        return None
    return parts


def _safe_relative_path(base_dir: Path, raw_url_path: str) -> Path | None:
    decoded = unquote(raw_url_path)
    if "\x00" in decoded or "\\" in decoded or decoded.startswith("/") or re.match(r"^[A-Za-z]:", decoded):
        return None
    relative = Path(decoded)
    if relative.is_absolute() or bool(relative.drive):
        return None
    try:
        return (base_dir / relative).resolve()
    except (OSError, ValueError, RuntimeError):
        return None


def _safe_exists(path: Path) -> bool:
    try:
        return path.exists()
    except (OSError, ValueError, RuntimeError):
        return False


def _safe_is_file(path: Path) -> bool:
    try:
        return path.is_file()
    except (OSError, ValueError, RuntimeError):
        return False


def badge_url(kind: str, value: str) -> str:
    if (not value.strip() or value != value.strip() or not value.isprintable()
            or any(char in value for char in "[]`") or value.endswith("\\")):
        raise ValueError("badge values must be printable text suitable for Markdown alt text")
    if kind == "Version" and re.match(r"^[vV]\d", value):
        raise ValueError("Version badge must omit a leading 'v' (e.g. 1.0.0 instead of v1.0.0)")
    if kind == "Platform" and value not in PLATFORMS:
        raise ValueError("unsupported Platform value: " + value)
    if kind == "Source" and value != "Repository":
        raise ValueError("Source must display Repository")
    message = quote(value.replace("-", "--").replace("_", "__"), safe="")
    return f"https://img.shields.io/badge/{kind}-{message}-{BADGE_COLORS[kind]}?style=flat&labelColor=1F2A37"


def _validate_badge_target(kind: str, target: str) -> None:
    if not target or any(ch in target for ch in "<>\r\n\x00\\`") or "\x00" in unquote(target):
        raise ValueError("invalid badge destination")
    dest = _parse_url(target)
    if dest is None:
        raise ValueError("invalid badge destination")
    if not dest.scheme and dest.netloc:
        raise ValueError("invalid badge destination")
    if dest.scheme:
        if dest.scheme.lower() not in {"https", "http"} or not dest.hostname:
            raise ValueError("invalid badge destination")
    else:
        decoded_path = unquote(dest.path)
        if "\x00" in decoded_path or "\\" in decoded_path or decoded_path.startswith("/") or re.match(r"^[A-Za-z]:", decoded_path):
            raise ValueError("invalid badge destination")
        if dest.path:
            rel = Path(decoded_path)
            if rel.is_absolute() or bool(rel.drive):
                raise ValueError("invalid badge destination")
    if kind == "Source" and not (dest.scheme.lower() == "https" and dest.hostname and dest.path.strip("/")):
        raise ValueError("Source must link to the repository homepage")


def badge_markdown(kind: str, value: str, href: str) -> str:
    url = badge_url(kind, value)
    if "\r" in href or "\n" in href:
        raise ValueError("invalid badge destination")
    target = href.strip()
    if not target:
        raise ValueError("badge href must not be empty")
    _validate_badge_target(kind, target)
    bare_ok = bool(re.fullmatch(r"(?:[^\s()<>]|\([^\s()<>]*\))+", target)) and not target.endswith("\\")
    formatted = target if bare_ok else f"<{target}>"
    return f"[![{kind}: {value}]({url})]({formatted})"


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure") and getattr(stream, "errors", None) in {"strict", "surrogateescape"}:
            stream.reconfigure(errors="backslashreplace")
    parser = argparse.ArgumentParser(description="Check README template output.")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("templates", help="compare the English and Chinese templates")
    sub.add_parser("all", help="check templates, bundled examples and the repository README pair")

    pair = sub.add_parser("pair", help="check a delivered README pair")
    pair.add_argument("english")
    pair.add_argument("chinese")
    pair.add_argument("--signature", choices=("local", "remote"), required=True)

    pair.add_argument("--draft", action="store_true", help="allow editorial TODO markers")
    pair.add_argument(
        "--fork",
        action="store_true",
        help="require Acknowledgments/致谢 with a shared external upstream link",
    )
    pair.add_argument(
        "--switch-filenames",
        nargs=2,
        metavar=("EN", "ZH"),
        default=("README.md", "README-zh-CN.md"),
        help="expected filenames in the language switch line (default: README.md README-zh-CN.md)",
    )

    badge = sub.add_parser("badge", help="print the static Shields.io image URL or full Markdown badge")
    badge.add_argument("kind", choices=BADGE_COLORS)
    badge.add_argument("value")
    badge.add_argument("--href", help="optional click destination to print a full Markdown badge")

    args = parser.parse_args()
    if args.command == "badge":
        try:
            output = badge_markdown(args.kind, args.value, args.href) if args.href is not None else badge_url(args.kind, args.value)
        except ValueError as error:
            parser.error(str(error))
        print(output)
        return 0
    errors: list[str] = []
    if args.command == "templates":
        errors.extend(check_templates())
    elif args.command == "all":
        errors.extend(check_templates())
        errors.extend(check_pair(ROOT.parent / "README.md", ROOT.parent / "README-zh-CN.md", "remote"))
        errors.extend(
            check_pair(
                ROOT / "docs" / "project.md",
                ROOT / "docs" / "project-zh-CN.md",
                "local",
                switch_filenames=("project.md", "project-zh-CN.md"),
            )
        )
        errors.extend(
            check_pair(
                ROOT / "examples" / "cli-tool" / "README.md",
                ROOT / "examples" / "cli-tool" / "README-zh-CN.md",
                "remote",
            )
        )
        errors.extend(
            check_pair(
                ROOT / "examples" / "fork-project" / "README.md",
                ROOT / "examples" / "fork-project" / "README-zh-CN.md",
                "remote",
                fork=True,
            )
        )
    else:
        errors.extend(
            check_pair(
                Path(args.english),
                Path(args.chinese),
                args.signature,
                switch_filenames=tuple(args.switch_filenames),
                draft=args.draft,
                fork=args.fork,
            )
        )

    if errors:
        for error in errors:
            print(f"FAIL {error}")
        return 1
    print("OK")
    return 0


def check_templates(directory: Path = ROOT / "templates") -> list[str]:
    english_path = directory / "readme-template.md"
    chinese_path = directory / "readme-zh-CN-template.md"
    english, en_err = _read_utf8(english_path)
    chinese, zh_err = _read_utf8(chinese_path)
    read_errors = [err for err in (en_err, zh_err) if err]
    if read_errors:
        return read_errors
    english = _normalize_newlines(english)
    chinese = _normalize_newlines(chinese)
    errors = template_alignment_errors(english, chinese)
    expected_switch = {
        "English": "[**English**](./README.md) | [中文](./README-zh-CN.md)",
        "Chinese": "[English](./README.md) | [**中文**](./README-zh-CN.md)",
    }
    for lang, label, text, path in (
        ("English", "English template", english, english_path),
        ("Chinese", "Chinese template", chinese, chinese_path),
    ):
        prose, visible, _, unclosed_comments, unclosed_fences = _scan_document_views(text)
        for line_no in unclosed_comments:
            errors.append(f"{label} contains an unclosed HTML comment (line {line_no})")
        for line_no in unclosed_fences:
            errors.append(f"{label} contains an unclosed fenced code block (line {line_no})")
        errors.extend(signature_errors(label, text, "remote", path))
        lines = [line for line in visible.lstrip("\ufeff").splitlines() if line.strip()]
        title = next((i for i, line in enumerate(lines) if re.match(r"^ {0,3}#[ \t]+\S", line)), None)
        switch_line = lines[title + 1].strip() if title is not None and title + 1 < len(lines) else ""
        if switch_line != expected_switch[lang]:
            errors.append(
                f"{label} needs the exact language switch immediately after its title: {expected_switch[lang]}"
            )
        if not re.search(
            r"(?m)^[ \t]*\{\{ONE_LINE_DESCRIPTION\}\}[ \t]*\n(?:[ \t]*\n)+[ \t]*\{\{BADGE_ROW\}\}[ \t]*$",
            visible,
        ):
            errors.append(f"{label} needs a visible badge row after its description")
        comments = COMMENT.findall(prose)
        note_indices = [i for i, c in enumerate(comments) if re.search(r"(?m)^ {0,3}> \[!NOTE\][ \t]*$", c)]
        warning_indices = [i for i, c in enumerate(comments) if re.search(r"(?m)^ {0,3}> \[!WARNING\][ \t]*$", c)]
        if (
            text.count("> [!NOTE]") != 1
            or text.count("> [!WARNING]") != 1
            or len(note_indices) != 1
            or len(warning_indices) != 1
            or note_indices[0] == warning_indices[0]
        ):
            errors.append(f"{label} should keep NOTE and WARNING in separate blocks")
    return errors


def template_structure(text: str) -> list:
    """Keep headings, fences, comments and fields in order, ignoring translated prose."""
    text = _normalize_newlines(text)
    structure = []
    for token in TEMPLATE_TOKEN.finditer(text):
        comment, heading, fence, field = token.groups()
        if comment is not None:
            structure.append(("comment", template_structure(comment)))
        elif heading:
            structure.append(("heading", len(heading.split()[0]), tuple(PLACEHOLDER.findall(heading))))
        elif fence:
            structure.append(("fence", fence[0], tuple(PLACEHOLDER.findall(token[0]))))
        else:
            structure.append(("field", field))
    return structure


def template_alignment_errors(english: str, chinese: str) -> list[str]:
    if template_structure(english) != template_structure(chinese):
        return ["template section levels, block order or fields differ between English and Chinese"]
    return []


def check_pair(
    english_path: Path,
    chinese_path: Path,
    signature: str,
    *,
    switch_filenames: tuple[str, str] = ("README.md", "README-zh-CN.md"),
    draft: bool = False,
    fork: bool = False,
) -> list[str]:
    errors: list[str] = []
    files = {"English": english_path, "Chinese": chinese_path}
    texts: dict[str, str] = {}
    for label, path in files.items():
        if not _safe_is_file(path):
            errors.append(f"missing {label} file: {path}")
            continue
        content, read_err = _read_utf8(path)
        if read_err:
            errors.append(read_err)
            continue
        texts[label] = _normalize_newlines(content)
    if len(texts) != 2:
        return errors

    fields = set()
    instructions = set()
    for template in (ROOT / "templates").glob("readme*-template.md"):
        source, read_err = _read_utf8(template)
        if read_err:
            errors.append(read_err)
            continue
        source = _normalize_newlines(source)
        fields.update(placeholder_names(source))
        for comment in COMMENT.findall(source):
            instructions.add(normalize_comment(comment))
    errors.extend(command_errors(texts["English"], texts["Chinese"], PAIR_COMMAND_HEADINGS))

    badge_rows = []
    visible_by_lang = []
    heading_layouts = []
    alerts_by_lang = []
    images_by_lang = []
    mermaid_counts = []
    local_signatures: dict[str, tuple[Path | None, Path | None]] = {}
    for label, text in texts.items():
        prose, visible, uncommented, unclosed_comments, unclosed_fences = _scan_document_views(text)
        for line_no in unclosed_comments:
            errors.append(f"{label} contains an unclosed HTML comment (line {line_no})")
        for line_no in unclosed_fences:
            errors.append(f"{label} contains an unclosed fenced code block (line {line_no})")
        visible_by_lang.append(visible)
        errors.extend(language_switch_errors(label, visible, files, switch_filenames))
        errors.extend(link_errors(files[label], visible, draft=draft))
        errors.extend(placeholder_errors(label, _mask_inline_code(visible), draft=draft))
        for comment_match in COMMENT.finditer(prose):
            line_offset = prose.count("\n", 0, comment_match.start())
            errors.extend(placeholder_errors(label, comment_match.group(1), fields=fields, draft=draft, line_offset=line_offset))
        for start, end, _ in _iter_inline_code(visible):
            line_offset = visible.count("\n", 0, start)
            errors.extend(placeholder_errors(label, visible[start:end], fields=fields, draft=draft, line_offset=line_offset))
        for start_line, _, language, lines in fenced_blocks(uncommented):
            snippet = "\n".join([language, *lines])
            errors.extend(placeholder_errors(label, snippet, fields=fields, draft=draft, line_offset=start_line))
        errors.extend(comment_errors(label, prose, instructions, _mask_inline_code(visible, "⟦code⟧")))
        errors.extend(secret_errors(label, text))
        errors.extend(signature_errors(label, text, signature, files[label]))
        if signature == "local":
            local_signatures[label] = resolved_local_signatures(text, files[label])
        row, badge_span, problems = _check_badges_with_span(label, visible, draft=draft)
        badge_rows.append(row)
        errors.extend(problems)
        errors.extend(empty_heading_errors(label, uncommented))
        errors.extend(folded_section_errors(label, uncommented))
        errors.extend(empty_alt_errors(label, visible, row, badge_span=badge_span))
        heading_layouts.append(document_headings(uncommented))
        alerts_by_lang.append(ALERT.findall(visible))
        images_by_lang.append(content_images(visible, row, badge_span=badge_span))
        mermaid_counts.append(mermaid_count(uncommented))
    errors.extend(
        badge_pair_errors(
            badge_rows[0], badge_rows[1],
            visible_by_lang[0], visible_by_lang[1],
            files,
            draft=draft,
        )
    )
    if heading_layouts[0] != heading_layouts[1]:
        errors.append(
            f"section count, heading levels, or standard section order differ between English and Chinese "
            f"({heading_diff_detail(heading_layouts[0], heading_layouts[1])})"
        )
    if alerts_by_lang[0] != alerts_by_lang[1]:
        errors.append(
            f"alert blocks differ between English and Chinese "
            f"(English {alerts_by_lang[0]} vs Chinese {alerts_by_lang[1]})"
        )
    if images_by_lang[0] != images_by_lang[1]:
        en_only = sorted((images_by_lang[0] - images_by_lang[1]).elements())
        zh_only = sorted((images_by_lang[1] - images_by_lang[0]).elements())
        detail_parts = []
        if en_only:
            detail_parts.append(f"only in English: {', '.join(en_only)}")
        if zh_only:
            detail_parts.append(f"only in Chinese: {', '.join(zh_only)}")
        errors.append(
            f"content images differ between English and Chinese ({'; '.join(detail_parts)})"
        )
    if mermaid_counts[0] != mermaid_counts[1]:
        errors.append(
            f"mermaid diagram block count differs between English ({mermaid_counts[0]}) and Chinese ({mermaid_counts[1]})"
        )
    if signature == "local" and len(local_signatures) == 2:
        en_light, en_dark = local_signatures["English"]
        zh_light, zh_dark = local_signatures["Chinese"]
        if en_light and zh_light and en_light != zh_light:
            errors.append("local signature light asset differs between English and Chinese")
        if en_dark and zh_dark and en_dark != zh_dark:
            errors.append("local signature dark asset differs between English and Chinese")
    if fork:
        errors.extend(fork_acknowledgment_errors(texts, draft=draft))
    return errors


BLANK_LINE = re.compile(r"\n[ \t]*\n")
SWITCH = {
    "English": re.compile(r"\[\*\*English\*\*\]\(([^)]+)\) \| \[中文\]\(([^)]+)\)"),
    "Chinese": re.compile(r"\[English\]\(([^)]+)\) \| \[\*\*中文\*\*\]\(([^)]+)\)"),
}
MARKDOWN_LINK = re.compile(
    r"(?<!\\)\]\(\s*" + REFERENCE_DESTINATION + MARKDOWN_TITLE + r"\s*\)",
    re.I,
)
FULL_INLINE_LINK = re.compile(
    r"(?<!\\)\[(?:[^\[\]\n]|\[[^\[\]\n]*\])*\]\(\s*" + REFERENCE_DESTINATION + MARKDOWN_TITLE + r"\s*\)",
    re.I,
)
REFERENCE_DEFINITION = re.compile(
    r"(?m)^ {0,3}\[([^\]\n]+)\]:[ \t]*" + REFERENCE_DESTINATION + MARKDOWN_TITLE + r"[ \t]*$",
    re.I,
)
SETEXT = re.compile(
    r"(?m)^ {0,3}(?!(?:[-+*]|\d{1,9}[.)])[ \t]|`{3}|~{3}|(?:[-*_][ \t]*){3,}$|⟦comment⟧)"
    r"([^\s#<>][^\n]*)\n {0,3}(=+|-+)[ \t]*$"
)
NONEMPTY_PARAGRAPH = re.compile(r"(?m)^[ \t]*\S[^\n]*(?:\n[ \t]*\S[^\n]*)*")


def mask(match: re.Match) -> str:
    return re.sub(r"[^\n]", " ", match[0])


def _has_odd_backslashes(text: str, pos: int) -> bool:
    count = 0
    while pos > 0 and text[pos - 1] == "\\":
        count += 1
        pos -= 1
    return bool(count % 2)


def _inline_code_match_at(text: str, idx: int) -> tuple[int, int, int] | None:
    length = len(text)
    if idx >= length or text[idx] != "`" or _has_odd_backslashes(text, idx):
        return None
    end_ticks = idx + 1
    while end_ticks < length and text[end_ticks] == "`":
        end_ticks += 1
    ticks = text[idx:end_ticks]
    blank = BLANK_LINE.search(text, end_ticks)
    limit = blank.start() if blank else length
    search_pos = end_ticks
    while search_pos < limit:
        close_idx = text.find(ticks, search_pos, limit)
        if close_idx == -1:
            break
        after_close = close_idx + len(ticks)
        if (close_idx == end_ticks or text[close_idx - 1] != "`") and (
            after_close == length or text[after_close] != "`"
        ):
            return idx, after_close, len(ticks)
        while after_close < limit and text[after_close] == "`":
            after_close += 1
        search_pos = after_close
    return None


def _iter_inline_code(text: str):
    pos = 0
    length = len(text)
    while pos < length:
        idx = text.find("`", pos)
        if idx == -1:
            break
        if _has_odd_backslashes(text, idx):
            pos = idx + 1
            continue
        matched = _inline_code_match_at(text, idx)
        if matched is not None:
            yield matched
            pos = matched[1]
        else:
            end_ticks = idx + 1
            while end_ticks < length and text[end_ticks] == "`":
                end_ticks += 1
            pos = end_ticks


def _mask_inline_code(text: str, sentinel: str | None = None) -> str:
    out: list[str] = []
    pos = 0
    for start, end, _ in _iter_inline_code(text):
        out.append(text[pos:start])
        span = text[start:end]
        if sentinel is None:
            out.append(re.sub(r"[^\n]", " ", span))
        else:
            newlines = span.count("\n")
            out.append(sentinel + "\n" * newlines + sentinel if newlines else sentinel)
        pos = end
    if pos == 0:
        return text
    out.append(text[pos:])
    return "".join(out)


def _sub_inline_code_with_ticks(text: str, repl) -> str:
    out: list[str] = []
    pos = 0
    for start, end, tick_len in _iter_inline_code(text):
        out.append(text[pos:start])
        out.append(repl(text[start:end], tick_len))
        pos = end
    if pos == 0:
        return text
    out.append(text[pos:])
    return "".join(out)


def language_switch_errors(
    label: str, text: str, files: dict[str, Path], filenames: tuple[str, str]
) -> list[str]:
    text = _normalize_newlines(text).lstrip("\ufeff")
    raw_lines = text.splitlines()
    after_title: int | None = None
    i = 0
    while i < len(raw_lines):
        if re.match(r"^ {0,3}#[ \t]+\S", raw_lines[i]):
            after_title = i + 1
            break
        if (
            i + 1 < len(raw_lines)
            and SETEXT.fullmatch(raw_lines[i] + "\n" + raw_lines[i + 1])
            and raw_lines[i + 1].strip().startswith("=")
        ):
            after_title = i + 2
            break
        i += 1
    switch_line = (
        next((line for line in raw_lines[after_title:] if line.strip()), "")
        if after_title is not None
        else ""
    )
    switch = SWITCH[label].fullmatch(switch_line.strip()) if switch_line else None
    if not switch:
        return [f"{files[label]} needs a visible {label} language switch immediately after its title"]
    for target, filename, path in zip(switch.groups(), filenames, files.values()):
        parts = _parse_url(target)
        if parts is not None and not (parts.scheme or parts.netloc or parts.query or parts.fragment):
            resolved = _safe_relative_path(files[label].parent, parts.path)
            decoded = unquote(parts.path)
            try:
                expected = path.resolve()
            except (OSError, ValueError, RuntimeError):
                expected = None
            if (
                resolved is not None
                and expected is not None
                and Path(decoded).name == filename
                and resolved == expected
            ):
                continue
        return [f"{files[label]} language switch must link relatively to both README files"]
    return []


def heading_anchor_id(title: str) -> str:
    code_spans: list[str] = []

    def save_code(span_text: str, tick_len: int) -> str:
        idx = len(code_spans)
        inner = span_text[tick_len:-tick_len]
        if len(inner) >= 2 and inner[0] == " " and inner[-1] == " " and inner.strip():
            inner = inner[1:-1]
        code_spans.append(inner)
        return f"\x00CODE{idx}\x00"

    title = _sub_inline_code_with_ticks(title, save_code)
    title = CONTENT_IMAGE.sub("", title)
    title = REF_IMAGE.sub("", title)
    title = re.sub(
        r"\[([^\]]*)\]\(\s*" + MARKDOWN_DESTINATION + MARKDOWN_TITLE + r"\s*\)",
        r"\1",
        title,
    )
    title = re.sub(r"\[([^\]]*)\]\[[^\]]*\]", r"\1", title)
    title = re.sub(r"</?[A-Za-z]" + HTML_TAG_BODY + r">", "", title)
    title = html.unescape(title)
    title = re.sub(r"(\*\*|__)(?=\S)(.+?)(?<=\S)\1", r"\2", title)
    title = re.sub(r"(?<!\w)([*_])(?=\S)(.+?)(?<=\S)\1(?!\w)", r"\2", title)
    title = re.sub(r"\x00CODE(\d+)\x00", lambda m: code_spans[int(m[1])], title)
    title = title.replace("`", "").strip()
    title = title.lower().replace(" ", "-")
    return "".join(
        char for char in title
        if char in "_-" or unicodedata.category(char)[0] in "LMN"
    )


def heading_anchor_map(text: str) -> dict[str, tuple[int, str]]:
    text = _normalize_newlines(text)
    headings = extract_headings(text.splitlines())
    anchor_map: dict[str, tuple[int, str]] = {}
    for index, (_, _, title) in enumerate(headings):
        base = heading_anchor_id(title)
        candidate = base
        suffix = 1
        while candidate in anchor_map:
            candidate = f"{base}-{suffix}"
            suffix += 1
        canonical = SECTION_ALIASES.get(title.strip().casefold(), "custom")
        anchor_map[candidate] = (index, canonical)
    return anchor_map


def heading_anchors(text: str) -> set[str]:
    text = _normalize_newlines(text)
    anchors = set()
    for tag in re.findall(r"<[A-Za-z]" + HTML_TAG_BODY + r">", _mask_inline_code(text)):
        attrs = html_attributes(tag)
        if attrs.get("id"):
            anchors.add(attrs["id"])
        if re.match(r"<a\b", tag, re.I) and attrs.get("name"):
            anchors.add(attrs["name"])
    return anchors | set(heading_anchor_map(text).keys())


_INNER_IMAGE_NONCAP = (
    r"!\[[^\]\n]*\](?:\(\s*(?:<[^<>\n]+>|(?:[^\s()<>]|\([^\s()<>]*\))+)"
    r"""(?:[ \t]+(?:"[^"\n]*"|'[^'\n]*'|\([^)\n]*\)))?\s*\)|\[[^\]\n]*\])"""
)
EXPLICIT_REFERENCE = re.compile(
    r"(?<!\\)\[((?:" + _INNER_IMAGE_NONCAP + r"|[^\[\]\n])+)\]\[([^\]\n]*)\](?![(:\[])"
)
EMPTY_INLINE_LINK = re.compile(
    r"(?<!\\)!?\[(?:" + _INNER_IMAGE_NONCAP + r"|[^\[\]\n]*)(?<!\\)\]\(\s*(?:<>" + MARKDOWN_TITLE + r")?\s*\)"
)


def srcset_urls(srcset: str) -> list[str]:
    """Extract candidate URLs from an HTML srcset without splitting commas inside URLs."""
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
        url = srcset[start:pos]
        if url.endswith(","):
            url = url.rstrip(",")
        else:
            comma = srcset.find(",", pos)
            pos = comma + 1 if comma != -1 else length
        if url:
            urls.append(url)
    return urls


def link_errors(path: Path, visible: str, *, draft: bool = False) -> list[str]:
    visible = _normalize_newlines(visible)
    markdown = _mask_inline_code(visible)
    destinations_with_lines: list[tuple[str, int]] = []
    errors: list[str] = []
    for empty_match in EMPTY_INLINE_LINK.finditer(markdown):
        line_no = markdown.count("\n", 0, empty_match.start()) + 1
        errors.append(f"{path} has an empty link destination (line {line_no})")
    for match in MARKDOWN_LINK.finditer(markdown):
        line_no = markdown.count("\n", 0, match.start()) + 1
        destinations_with_lines.append((match[1] or match[2], line_no))
    for tag_match in re.finditer(r"<(?:img|source|a)\b" + HTML_TAG_BODY + r">", markdown, re.I):
        line_no = markdown.count("\n", 0, tag_match.start()) + 1
        attrs = html_attributes(tag_match[0])
        if attrs.get("src"):
            destinations_with_lines.append((attrs["src"], line_no))
        if attrs.get("href"):
            destinations_with_lines.append((attrs["href"], line_no))
        if attrs.get("srcset"):
            for url in srcset_urls(attrs["srcset"]):
                destinations_with_lines.append((url, line_no))
    definitions = list(REFERENCE_DEFINITION.finditer(markdown))
    defined_map: dict[str, tuple[str, int]] = {}
    for def_match in definitions:
        label, angle, plain = def_match.groups()
        norm_label = _normalize_ref_label(label)
        line_no = markdown.count("\n", 0, def_match.start()) + 1
        if norm_label in defined_map:
            errors.append(f"{path} duplicate reference link definition: {label.strip()} (line {line_no})")
            continue
        dest = angle or plain
        defined_map[norm_label] = (dest, line_no)
        label_pattern = r"\s+".join(re.escape(part) for part in label.strip().split())
        if label_pattern and re.search(r"\[\s*" + label_pattern + r"\s*\](?![(:])", markdown, re.I):
            destinations_with_lines.append((dest, line_no))
    defined = set(defined_map)
    seen_missing: set[str] = set()
    ref_scan = REFERENCE_DEFINITION.sub(mask, markdown)
    for match in EXPLICIT_REFERENCE.finditer(ref_scan):
        if match[2] and not match[2].strip():
            continue
        ref = (match[2] or match[1]).strip()
        norm_ref = _normalize_ref_label(ref)
        if norm_ref and norm_ref not in defined and norm_ref not in seen_missing:
            seen_missing.add(norm_ref)
            line_no = ref_scan.count("\n", 0, match.start()) + 1
            errors.append(f"{path} missing reference link definition: {ref} (line {line_no})")
    for match in REF_IMAGE.finditer(ref_scan):
        if match[2] and not match[2].strip():
            continue
        ref = (match[2] or match[1]).strip()
        norm_ref = _normalize_ref_label(ref)
        if norm_ref and norm_ref not in defined and norm_ref not in seen_missing:
            seen_missing.add(norm_ref)
            line_no = ref_scan.count("\n", 0, match.start()) + 1
            errors.append(f"{path} missing reference link definition: {ref} (line {line_no})")
    try:
        self_key = path.resolve()
    except (OSError, ValueError, RuntimeError):
        self_key = path
    anchors_by_file = {self_key: heading_anchors(visible)}
    first_line: dict[str, int] = {}
    for dest, line_no in destinations_with_lines:
        first_line.setdefault(dest, line_no)
    for destination, line_no in first_line.items():
        if draft and re.fullmatch(TODO_PATTERN, destination.strip(), re.I):
            continue
        parts = _parse_url(destination)
        if parts is None:
            errors.append(f"{path} links to invalid URL: {destination} (line {line_no})")
            continue
        if parts.scheme:
            if len(parts.scheme) == 1 and parts.scheme.isascii():
                errors.append(f"{path} links to invalid path: {destination} (line {line_no})")
            continue
        if parts.netloc or parts.path.startswith("/"):
            continue
        if parts.path:
            target = _safe_relative_path(path.parent, parts.path)
            if target is None:
                errors.append(f"{path} links to invalid path: {destination} (line {line_no})")
                continue
        else:
            target = self_key
        if not _safe_exists(target):
            errors.append(f"{path} links to missing path: {destination} (line {line_no})")
        elif parts.fragment and target.suffix.lower() in {".md", ".markdown"} and _safe_is_file(target):
            key = target
            if key not in anchors_by_file:
                target_text, read_err = _read_utf8(target)
                if read_err:
                    errors.append(f"{path} links to {read_err} (line {line_no})")
                    continue
                anchors_by_file[key] = heading_anchors(document_views(target_text)[1])
            if unquote(parts.fragment) not in anchors_by_file[key]:
                errors.append(f"{path} links to missing heading or HTML anchor: {destination} (line {line_no})")
    return errors


LINKED_IMAGE = re.compile(
    r"\[!\[([^\]\n]*)\]\(\s*" + MARKDOWN_DESTINATION + MARKDOWN_TITLE + r"\s*\)\]\(\s*"
    + REFERENCE_DESTINATION + MARKDOWN_TITLE + r"\s*\)",
    re.I,
)
BADGE_ALT = re.compile(r"(License|Version|Language|Platform|Source): (.+)")


def _badge_image(match: re.Match) -> str:
    return (match[2] or match[3] or "").strip()


def _badge_target(match: re.Match) -> str:
    return (match[4] or match[5] or "").strip()


def _is_badge_example_line(markdown: str, position: int) -> bool:
    line_start = markdown.rfind("\n", 0, position) + 1
    prev_lines = markdown[:line_start].splitlines()
    for prev in reversed(prev_lines):
        stripped = prev.strip()
        if stripped:
            return stripped.casefold() in BADGE_EXAMPLE_HEADERS
    return False


def _check_badges_with_span(
    label: str, visible: str, *, draft: bool = False
) -> tuple[str, tuple[int, int] | None, list[str]]:
    # The first prose paragraph after the switch is the project description.
    # A logo can precede it; linked screenshots elsewhere are ordinary exhibits.
    visible = _normalize_newlines(visible).lstrip("\ufeff")
    markdown = _mask_inline_code(visible)
    switch = SWITCH[label].search(markdown)
    search_from = switch.end() if switch else 0
    para_matches = list(NONEMPTY_PARAGRAPH.finditer(markdown, search_from))
    intro = 0
    if para_matches and re.match(
        r"(?:<[A-Za-z/]" + HTML_TAG_BODY + r">\s*)*<img\b|\[?!\[",
        para_matches[0].group(0).lstrip(),
        re.I,
    ):
        intro = 1
    row_match = None
    if intro + 1 < len(para_matches):
        intro_text = para_matches[intro].group(0).lstrip()
        if not SECTION_HEADING.match(intro_text) and not SETEXT.match(intro_text):
            row_match = para_matches[intro + 1]
    row_text = row_match.group(0) if row_match else ""
    raw_span = row_match.span() if row_match else None
    is_draft_todo = bool(draft and row_match and re.fullmatch(TODO_PATTERN, row_text.strip(), re.I))
    errors: list[str] = []
    badge_span: tuple[int, int] | None = None
    returned_row = ""
    if is_draft_todo:
        returned_row = row_text.strip()
        badge_span = raw_span
    else:
        badges = list(LINKED_IMAGE.finditer(row_text))
        if not 1 <= len(badges) <= 4:
            errors.append(f"{label} needs 1–4 badges after its description (found {len(badges)})")
        if badges:
            returned_row = row_text
            badge_span = raw_span
            if row_text != " ".join(m[0] for m in badges):
                errors.append(f"{label} badges must share one line separated by single spaces")
            kinds = []
            for match in badges:
                alt = match[1]
                image = _badge_image(match)
                target = _badge_target(match)
                field = BADGE_ALT.fullmatch(alt)
                if not field:
                    errors.append(f"{label} invalid badge label: {alt}")
                    continue
                kind, value = field.groups()
                kinds.append(kind)
                try:
                    expected = badge_url(kind, value)
                    if image != expected:
                        raise ValueError(f"expected static Shields.io URL {expected}")
                    if not target:
                        raise ValueError("invalid badge destination")
                    if draft and re.fullmatch(TODO_PATTERN, target, re.I):
                        continue
                    _validate_badge_target(kind, target)
                except ValueError as error:
                    errors.append(f"{label} {kind} badge: {error}")
            if kinds != sorted(set(kinds), key=list(BADGE_COLORS).index):
                errors.append(f"{label} badge categories must be unique and in standard order")
            if "Source" in kinds and len(badges) != 1:
                errors.append(f"{label} Source must be the only badge")
    if badge_span is not None:
        b_start, b_end = badge_span
        outside = markdown[:b_start] + mask_text(markdown[b_start:b_end]) + markdown[b_end:]
    else:
        outside = markdown
    for match in LINKED_IMAGE.finditer(outside):
        if BADGE_ALT.fullmatch(match[1]) or "shields.io/" in _badge_image(match).lower():
            line_no = outside.count("\n", 0, match.start()) + 1
            errors.append(f"{label} badge outside the required row: {match[1]} (line {line_no})")
    outside_no_linked = LINKED_IMAGE.sub(mask, outside)
    for img_match in CONTENT_IMAGE.finditer(outside_no_linked):
        img_url = img_match[2] or img_match[3]
        if "shields.io/" in img_url.lower() and not _is_badge_example_line(outside_no_linked, img_match.start()):
            line_no = outside_no_linked.count("\n", 0, img_match.start()) + 1
            errors.append(f"{label} unlinked Shields.io badge outside the required row: {img_match[1]} (line {line_no})")
    ref_defs: dict[str, str] = {}
    for def_match in REFERENCE_DEFINITION.finditer(markdown):
        ref_defs.setdefault(_normalize_ref_label(def_match[1]), def_match[2] or def_match[3])
    outside_ref_scan = REFERENCE_DEFINITION.sub(mask, outside_no_linked)
    for ref_match in REF_IMAGE.finditer(outside_ref_scan):
        key = _normalize_ref_label(ref_match[2] or ref_match[1])
        ref_url = ref_defs.get(key, "")
        if "shields.io/" in ref_url.lower() and not _is_badge_example_line(outside_ref_scan, ref_match.start()):
            line_no = outside_ref_scan.count("\n", 0, ref_match.start()) + 1
            errors.append(
                f"{label} reference-style Shields.io badge outside the required row: {ref_match[1] or key} (line {line_no})"
            )
    outside_no_ref_img = REF_IMAGE.sub(mask, outside_ref_scan)
    for short_match in re.finditer(r"(?<!\\)!\[([^\]\n]+)\](?![(\[:])", outside_no_ref_img):
        key = _normalize_ref_label(short_match[1])
        ref_url = ref_defs.get(key, "")
        if "shields.io/" in ref_url.lower() and not _is_badge_example_line(outside_no_ref_img, short_match.start()):
            line_no = outside_no_ref_img.count("\n", 0, short_match.start()) + 1
            errors.append(
                f"{label} reference-style Shields.io badge outside the required row: {short_match[1]} (line {line_no})"
            )
    for tag_match in re.finditer(r"<(?:img|source)\b" + HTML_TAG_BODY + r">", outside, re.I):
        attrs = html_attributes(tag_match[0])
        candidate_urls: list[str] = []
        if attrs.get("src"):
            candidate_urls.append(attrs["src"])
        if attrs.get("srcset"):
            candidate_urls.extend(srcset_urls(attrs["srcset"]))
        shields_url = next((u for u in candidate_urls if "shields.io/" in u.lower()), None)
        if shields_url and not _is_badge_example_line(outside, tag_match.start()):
            line_no = outside.count("\n", 0, tag_match.start()) + 1
            errors.append(
                f"{label} HTML Shields.io badge outside the required row: {attrs.get('alt', shields_url)} (line {line_no})"
            )
    return returned_row, badge_span, errors


def check_badges(label: str, visible: str, *, draft: bool = False) -> tuple[str, list[str]]:
    row, _, errors = _check_badges_with_span(label, visible, draft=draft)
    return row, errors


def mask_text(text: str) -> str:
    return re.sub(r"[^\n]", " ", text)


def badge_pair_errors(
    en_row: str,
    zh_row: str,
    en_visible: str,
    zh_visible: str,
    files: dict[str, Path],
    *,
    draft: bool = False,
) -> list[str]:
    en_row = _normalize_newlines(en_row)
    zh_row = _normalize_newlines(zh_row)
    en_visible = _normalize_newlines(en_visible)
    zh_visible = _normalize_newlines(zh_visible)
    if draft and re.fullmatch(TODO_PATTERN, en_row.strip(), re.I) and re.fullmatch(TODO_PATTERN, zh_row.strip(), re.I):
        return []
    en_badges = list(LINKED_IMAGE.finditer(en_row))
    zh_badges = list(LINKED_IMAGE.finditer(zh_row))
    if not en_badges and not zh_badges:
        return [] if en_row == zh_row else ["badge Markdown differs between English and Chinese"]
    if len(en_badges) != len(zh_badges):
        return [
            f"badge Markdown differs between English and Chinese "
            f"(English has {len(en_badges)} badge(s), Chinese has {len(zh_badges)})"
        ]
    en_anchors = heading_anchor_map(en_visible)
    zh_anchors = heading_anchor_map(zh_visible)
    errors: list[str] = []
    for idx, (en_b, zh_b) in enumerate(zip(en_badges, zh_badges), 1):
        en_alt, en_img = en_b[1], _badge_image(en_b)
        zh_alt, zh_img = zh_b[1], _badge_image(zh_b)
        if (en_alt, en_img) != (zh_alt, zh_img):
            errors.append(
                f"badge Markdown differs between English and Chinese "
                f"(badge {idx}: {en_alt} vs {zh_alt})"
            )
            continue
        en_t = _badge_target(en_b)
        zh_t = _badge_target(zh_b)
        if en_t == zh_t:
            continue
        if draft and re.fullmatch(TODO_PATTERN, en_t, re.I) and re.fullmatch(TODO_PATTERN, zh_t, re.I):
            continue
        if en_t.startswith("#") and zh_t.startswith("#"):
            en_info = en_anchors.get(unquote(en_t[1:]))
            zh_info = zh_anchors.get(unquote(zh_t[1:]))
            if en_info and zh_info and (en_info == zh_info or (en_info[1] != "custom" and en_info[1] == zh_info[1])):
                continue
        field = BADGE_ALT.fullmatch(en_alt)
        kind = field[1] if field else ""
        if kind == "Platform":
            en_parts = _parse_url(en_t)
            zh_parts = _parse_url(zh_t)
            if en_parts is not None and zh_parts is not None:
                if (
                    en_parts.scheme.lower() in {"http", "https"}
                    and zh_parts.scheme.lower() in {"http", "https"}
                    and en_parts.hostname
                    and zh_parts.hostname
                    and en_parts.hostname.lower() == zh_parts.hostname.lower()
                ):
                    continue
                if (
                    not en_parts.scheme and not en_parts.netloc
                    and not zh_parts.scheme and not zh_parts.netloc
                    and en_parts.path and zh_parts.path
                ):
                    en_doc = _safe_relative_path(files["English"].parent, en_parts.path)
                    zh_doc = _safe_relative_path(files["Chinese"].parent, zh_parts.path)
                    if (
                        en_doc is not None and zh_doc is not None
                        and (en_doc != zh_doc or (bool(en_parts.fragment) and bool(zh_parts.fragment) and en_parts.fragment != zh_parts.fragment))
                        and en_doc.suffix.lower() in {".md", ".markdown"}
                        and zh_doc.suffix.lower() in {".md", ".markdown"}
                        and _safe_is_file(en_doc) and _safe_is_file(zh_doc)
                    ):
                        continue
        errors.append(
            f"badge Markdown differs between English and Chinese "
            f"(badge {idx} destination: {en_t} vs {zh_t})"
        )
    return errors


def heading_diff_detail(en_layout: list[tuple[int, str]], zh_layout: list[tuple[int, str]]) -> str:
    for idx, (en_h, zh_h) in enumerate(zip(en_layout, zh_layout), 1):
        if en_h != zh_h:
            return f"heading #{idx}: English (H{en_h[0]}, {en_h[1]}) vs Chinese (H{zh_h[0]}, {zh_h[1]})"
    return f"English {len(en_layout)} headings vs Chinese {len(zh_layout)} headings"


def placeholder_names(text: str) -> set[str]:
    names = set()
    for match in PLACEHOLDER.finditer(text):
        body = match.group(1).strip()
        if re.fullmatch(r"[A-Z0-9_]+", body):
            names.add(body)
    return names


def placeholder_errors(
    label: str, text: str, *, fields: set[str] | None = None, draft: bool = False, line_offset: int = 0
) -> list[str]:
    text = _normalize_newlines(text)
    errors = []
    for match in PLACEHOLDER.finditer(text):
        body = match[1].strip()
        line_no = line_offset + text.count("\n", 0, match.start()) + 1
        if re.match(r"^TODO(?:\s*[:：]|$)", body, re.I):
            if not draft:
                errors.append(f"{label} still has an editorial TODO (line {line_no})")
        elif fields is None or body in fields:
            errors.append(f"{label} still has placeholder {match[0]} (line {line_no})")
    return errors


def normalize_comment(comment: str) -> str:
    return re.sub(r"\s+", " ", comment).strip()


def comment_errors(label: str, prose: str, instructions: set[str], visible_prose: str = "") -> list[str]:
    """Flag instruction comments copied from the templates, matched verbatim or by directive."""
    prose = _normalize_newlines(prose)
    visible_prose = _normalize_newlines(visible_prose)
    for match in COMMENT.finditer(prose):
        comment = match.group(1)
        if normalize_comment(comment) in instructions or TEMPLATE_COMMENT_DIRECTIVE.search(comment):
            line_no = prose.count("\n", 0, match.start()) + 1
            return [f"{label} still contains a template instruction comment (line {line_no})"]
    if visible_prose:
        directive = UNCOMMENTED_DIRECTIVE.search(visible_prose)
        if directive:
            line_no = visible_prose.count("\n", 0, directive.start()) + 1
            return [f"{label} still contains uncommented template instructions (line {line_no})"]
    return []


def normalized_lines_for_headings(uncommented: str, *, include_output_fences: bool = False) -> list[str]:
    uncommented = _normalize_newlines(uncommented)
    lines = uncommented.splitlines()
    for start, end, language, body in reversed(list(fenced_blocks(uncommented))):
        lang = language.lower().split(maxsplit=1)[0] if language else ""
        has_step = (
            include_output_fences or lang not in {"text", "plaintext", "output"}
        ) and any(line.strip() for line in body)
        lines[start:end] = ["code step" if has_step else ""] + [""] * (end - start - 1)
    return lines


def extract_headings(lines: list[str]) -> list[tuple[int, int, str]]:
    headings = []
    i = 0
    while i < len(lines):
        heading = SECTION_HEADING.match(lines[i])
        if heading:
            headings.append((i, len(heading[1]), heading[2]))
            i += 1
        elif i + 1 < len(lines) and SETEXT.fullmatch(lines[i] + "\n" + lines[i + 1]):
            headings.append((i, 1 if lines[i + 1].strip().startswith("=") else 2, lines[i].strip()))
            i += 2
        else:
            i += 1
    return headings


def document_headings(uncommented: str) -> list[tuple[int, str]]:
    lines = normalized_lines_for_headings(uncommented)
    return [
        (depth, SECTION_ALIASES.get(title.strip().casefold(), "custom"))
        for _, depth, title in extract_headings(lines)
    ]


def normalize_external_url(raw: str) -> str | None:
    parts = _parse_url(raw.strip())
    if parts is None:
        return None
    scheme = parts.scheme.lower()
    if scheme not in {"http", "https"} or not parts.hostname:
        return None
    host = parts.hostname.lower()
    if ":" in host:
        host = f"[{host}]"
    netloc = f"{host}:{parts.port}" if parts.port is not None else host
    if parts.username is not None:
        userinfo = parts.username if parts.password is None else f"{parts.username}:{parts.password}"
        netloc = f"{userinfo}@{netloc}"
    return urlunsplit((scheme, netloc, parts.path.rstrip("/"), parts.query, parts.fragment))


def extract_section_body(visible: str, canonical_section: str) -> str | None:
    visible = _normalize_newlines(visible)
    lines = visible.splitlines()
    headings = extract_headings(lines)
    for index, (start, depth, title) in enumerate(headings):
        if SECTION_ALIASES.get(title.strip().casefold()) != canonical_section:
            continue
        step = 2 if not SECTION_HEADING.match(lines[start]) else 1
        end = next(
            (i for i, next_depth, _ in headings[index + 1:] if next_depth <= depth),
            len(lines),
        )
        return "\n".join(lines[start + step:end])
    return None


def _strip_bare_url_trailing(url: str) -> str:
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


def section_external_links(section_body: str, full_visible: str) -> set[str]:
    section_body = _normalize_newlines(section_body)
    full_visible = _normalize_newlines(full_visible)
    ref_defs: dict[str, str] = {}
    for label, angle, plain in REFERENCE_DEFINITION.findall(_mask_inline_code(full_visible)):
        ref_defs.setdefault(_normalize_ref_label(label), angle or plain)
    masked = _mask_inline_code(section_body)
    candidates: list[str] = []
    for tag in re.findall(r"<a\b" + HTML_TAG_BODY + r">", masked, re.I):
        href = html_attributes(tag).get("href")
        if href:
            candidates.append(href)
    cleaned = re.sub(r"<(?:img|source)\b" + HTML_TAG_BODY + r">", "", masked, flags=re.I)
    cleaned = CONTENT_IMAGE.sub(" ", cleaned)
    cleaned = REF_IMAGE.sub(" ", cleaned)
    candidates.extend(angle or plain for angle, plain in MARKDOWN_LINK.findall(cleaned))
    no_defs = REFERENCE_DEFINITION.sub("", cleaned)
    for match in EXPLICIT_REFERENCE.finditer(no_defs):
        if match[2] and not match[2].strip():
            continue
        key = _normalize_ref_label(match[2] or match[1])
        if key in ref_defs:
            candidates.append(ref_defs[key])
    no_explicit = EXPLICIT_REFERENCE.sub(" ", no_defs)
    for match in re.finditer(r"(?<![!\\])\[([^\]\n]+)\](?![(:\[])", no_explicit):
        key = _normalize_ref_label(match[1])
        if key in ref_defs:
            candidates.append(ref_defs[key])
    candidates.extend(re.findall(r"<(https?://[^<>\s]+)>", no_defs, re.I))
    bare_scan = FULL_INLINE_LINK.sub(" ", no_explicit)
    bare_scan = MARKDOWN_LINK.sub(" ", bare_scan)
    bare_scan = re.sub(r"<a\b" + HTML_TAG_BODY + r">.*?</a\s*>", " ", bare_scan, flags=re.S | re.I)
    bare_scan = re.sub(r"<https?://[^<>\s]+>", "", bare_scan, flags=re.I)
    bare_scan = re.sub(r"</?[A-Za-z]" + HTML_TAG_BODY + r">", "", bare_scan)
    for url in re.findall(r"https?://[^\s<>]+", bare_scan, re.I):
        candidates.append(_strip_bare_url_trailing(url))
    urls: set[str] = set()
    for candidate in candidates:
        normalized = normalize_external_url(candidate)
        if normalized:
            urls.add(normalized)
    return urls


def fork_acknowledgment_errors(texts: dict[str, str], *, draft: bool = False) -> list[str]:
    errors: list[str] = []
    urls: dict[str, set[str]] = {}
    for label, text in texts.items():
        visible = document_views(text)[1]
        body = extract_section_body(visible, "acknowledgments")
        if body is None:
            errors.append(f"{label} must include an Acknowledgments/致谢 section when --fork is set")
            continue
        urls[label] = {
            url for url in section_external_links(body, visible)
            if (urlsplit(url).hostname or "").lower() not in FORK_NON_UPSTREAM_HOSTS
        }
        has_todo = bool(
            re.search(TODO_PATTERN, _mask_inline_code(body), re.I)
        )
        if not urls[label] and not (draft and has_todo):
            errors.append(f"{label} Acknowledgments/致谢 section needs an external upstream link when --fork is set")
    if (
        "English" in urls
        and "Chinese" in urls
        and urls["English"]
        and urls["Chinese"]
        and not (urls["English"] & urls["Chinese"])
    ):
        errors.append(
            "Acknowledgments/致谢 sections must share at least one external upstream link "
            "between English and Chinese when --fork is set"
        )
    return errors


def empty_heading_errors(label: str, uncommented: str) -> list[str]:
    lines = normalized_lines_for_headings(uncommented, include_output_fences=True)
    headings = extract_headings(lines)
    errors = []
    for index, (start, depth, title) in enumerate(headings):
        step = 2 if not SECTION_HEADING.match(lines[start]) else 1
        end = next(
            (i for i, next_depth, _ in headings[index + 1:] if next_depth <= depth),
            len(lines),
        )
        if not any(line.strip() for line in lines[start + step:end]):
            errors.append(f"{label} heading has no visible content: {title} (line {start + 1})")
    return errors


def _normalize_image_ref(raw: str) -> str:
    try:
        parts = urlsplit(raw.strip())
    except ValueError:
        return raw.strip()
    if parts.scheme or parts.netloc or parts.path.startswith("/"):
        return raw.strip()
    norm_path = Path(os.path.normpath(parts.path)).as_posix() if parts.path else ""
    return urlunsplit(("", "", norm_path, parts.query, parts.fragment))


def _strip_signature_and_badge_row(
    visible: str, badge_row: str, *, badge_span: tuple[int, int] | None = None
) -> str:
    visible = _normalize_newlines(visible).lstrip("\ufeff")
    markdown = _mask_inline_code(visible)
    leading = re.match(r"\A(?:\s|<!--.*?-->|⟦comment⟧)*", markdown, flags=re.S)
    offset = leading.end() if leading else 0
    paragraph, anchor = signature_elements(markdown[offset:])
    if paragraph and anchor:
        start = offset + paragraph.start()
        end = offset + paragraph.end()
        markdown = markdown[:start] + mask_text(markdown[start:end]) + markdown[end:]
    elif anchor:
        start = offset + anchor.start()
        end = offset + anchor.end()
        markdown = markdown[:start] + mask_text(markdown[start:end]) + markdown[end:]
    if badge_span is not None:
        b_start, b_end = badge_span
        markdown = markdown[:b_start] + mask_text(markdown[b_start:b_end]) + markdown[b_end:]
    elif badge_row:
        pos = markdown.find(badge_row)
        if pos != -1:
            markdown = markdown[:pos] + mask_text(badge_row) + markdown[pos + len(badge_row):]
    return markdown


REF_IMAGE = re.compile(r"(?<!\\)!\[([^\]\n]*)\]\[([^\]\n]*)\]")


def content_images(
    visible: str, badge_row: str, *, badge_span: tuple[int, int] | None = None
) -> Counter[str]:
    markdown = _strip_signature_and_badge_row(visible, badge_row, badge_span=badge_span)
    images = [_normalize_image_ref(angle or plain) for _, angle, plain in CONTENT_IMAGE.findall(markdown)]
    ref_defs: dict[str, str] = {}
    for label, angle, plain in REFERENCE_DEFINITION.findall(markdown):
        ref_defs.setdefault(_normalize_ref_label(label), angle or plain)
    no_defs = REFERENCE_DEFINITION.sub(mask, markdown)
    for match in REF_IMAGE.finditer(no_defs):
        key = _normalize_ref_label(match[2] or match[1])
        if key in ref_defs:
            images.append(_normalize_image_ref(ref_defs[key]))
    for tag in re.findall(r"<(?:img|source)\b" + HTML_TAG_BODY + r">", markdown, re.I):
        attrs = html_attributes(tag)
        if attrs.get("src"):
            images.append(_normalize_image_ref(attrs["src"]))
        if attrs.get("srcset"):
            images.extend(_normalize_image_ref(url) for url in srcset_urls(attrs["srcset"]))
    return Counter(images)


def empty_alt_errors(
    label: str, visible: str, badge_row: str, *, badge_span: tuple[int, int] | None = None
) -> list[str]:
    markdown = _strip_signature_and_badge_row(visible, badge_row, badge_span=badge_span)
    errors: list[str] = []
    for match in CONTENT_IMAGE.finditer(markdown):
        if not match[1].strip():
            line_no = markdown.count("\n", 0, match.start()) + 1
            errors.append(f"{label} image needs a descriptive alt text (line {line_no})")
    no_defs = REFERENCE_DEFINITION.sub(mask, markdown)
    for match in REF_IMAGE.finditer(no_defs):
        if not match[1].strip():
            line_no = no_defs.count("\n", 0, match.start()) + 1
            errors.append(f"{label} image needs a descriptive alt text (line {line_no})")
    for tag_match in re.finditer(r"<img\b" + HTML_TAG_BODY + r">", markdown, re.I):
        attrs = html_attributes(tag_match[0])
        if not attrs.get("alt", "").strip():
            line_no = markdown.count("\n", 0, tag_match.start()) + 1
            errors.append(f"{label} image needs a descriptive alt text (line {line_no})")
    return errors


def mermaid_count(uncommented: str) -> int:
    count = 0
    for _, _, info, _ in fenced_blocks(uncommented):
        language = info.lower().split(maxsplit=1)[0] if info else ""
        if language == "mermaid":
            count += 1
    return count


DETAILS_TAG = re.compile(r"(<details\b" + HTML_TAG_BODY + r">|</details\s*>)", re.I)
STEP_INTRO = re.compile(r"[:：]$|\b(?:steps? below|command below|as follows|the following command)[.!]?$|(?:步骤如下|命令如下|以下命令)[。！]?$", re.I)
ACTIONABLE_STEP = re.compile(r"^(?:\d+[.)]|[-+*])\s+\S")


def folded_section_errors(label: str, uncommented: str) -> list[str]:
    """Check core headings and the content a reader can see before opening details."""
    uncommented = _normalize_newlines(uncommented)
    lines = uncommented.splitlines()
    for start, end, language, body in reversed(list(fenced_blocks(uncommented))):
        # Preserve evidence of a visible code step without treating its contents as HTML.
        lang = language.lower().split(maxsplit=1)[0] if language else ""
        has_step = lang not in {"text", "plaintext", "output"} and any(line.strip() for line in body)
        lines[start:end] = ["⟦code step⟧" if has_step else ""] + [""] * (end - start - 1)
    source = _mask_inline_code("\n".join(lines), "⟦inline code⟧")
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
    headings = extract_headings(lines)
    for index, (start, level, title) in enumerate(headings):
        if title.strip().casefold() not in COMMAND_HEADINGS:
            continue
        if not expanded[start].strip():
            return [f"{label} folds {title} into <details>; Installation and Quick Start must stay expanded"]
        step = 2 if not SECTION_HEADING.match(lines[start]) else 1
        end = next((i for i, next_level, _ in headings[index + 1:]
                    if next_level <= level and expanded[i].strip()), len(lines))
        if not DETAILS_TAG.search("\n".join(lines[start + step:end])):
            continue
        # A subheading, divider or introductory line does not supply a step.
        visible_lines = [line.replace("⟦comment⟧", "").strip() for line in expanded[start + step:end]]
        if not any(line and not SECTION_HEADING.match(line) and not re.fullmatch(r"[-=* _]+", line)
                   and not STEP_INTRO.search(line) for line in visible_lines):
            return [f"{label} folds the steps under {title} into <details>"]
        has_folded_code = any(
            lines[i].strip() == "⟦code step⟧" and not expanded[i].strip()
            for i in range(start + step, end)
        )
        if has_folded_code and not any(
            line == "⟦code step⟧"
            or "⟦inline code⟧" in line
            or ACTIONABLE_STEP.match(line)
            or MARKDOWN_LINK.search(line)
            or EXPLICIT_REFERENCE.search(line)
            or re.search(r"<a\b", line, re.I)
            for line in visible_lines
            if line and not SECTION_HEADING.match(line) and not STEP_INTRO.search(line)
        ):
            return [f"{label} folds the steps under {title} into <details>"]
    return []


def secret_errors(label: str, text: str) -> list[str]:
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
            line_no = text.count("\n", 0, match.start()) + 1
            errors.append(f"{label} matches a live-secret pattern (line {line_no}): {pattern.pattern}")
            break
    for match in assigned_value.finditer(text):
        sep = match[2]
        if match[4] is not None:
            value = match[4]
            if (
                (re.match(r"(?i)^https?://", value) and "@" not in value)
                or value.startswith(("./", "../"))
            ):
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
            line_no = text.count("\n", 0, match.start(1)) + 1
            errors.append(f"{label} matches a possible secret assignment (line {line_no})")
            break
    for match in CONNECTION_SECRET.finditer(text):
        if not SECRET_PLACEHOLDERS.fullmatch(match[1]):
            line_no = text.count("\n", 0, match.start()) + 1
            errors.append(f"{label} matches a connection string with embedded credentials (line {line_no})")
            break
    return errors


def is_spec_repo_path(readme_path: Path) -> bool:
    try:
        parent = readme_path.resolve().parent
        root = ROOT.resolve()
    except (OSError, ValueError, RuntimeError):
        return False
    return parent == root or root in parent.parents


def local_asset(readme_path: Path, filename: str) -> str:
    parent = readme_path.resolve().parent
    return Path(os.path.relpath(ROOT.resolve() / "assets" / filename, parent)).as_posix()


def valid_local_signature_path(readme_path: Path, raw_path: str, filename: str) -> Path | None:
    parts = _parse_url(raw_path)
    if parts is None:
        return None
    if parts.scheme or parts.netloc or parts.query or parts.fragment:
        return None
    decoded = unquote(parts.path)
    if "\x00" in decoded or "\\" in decoded or decoded.startswith("/") or re.match(r"^[A-Za-z]:", decoded):
        return None
    relative = Path(decoded)
    if relative.is_absolute() or bool(relative.drive):
        return None
    normalized = Path(os.path.normpath(decoded))
    if normalized.parts[-2:] != ("assets", filename):
        return None
    return _safe_relative_path(readme_path.parent, parts.path)


def html_attributes(tag: str) -> dict[str, str]:
    open_match = _HTML_OPEN_TAG.match(tag)
    body = tag[open_match.end():] if open_match else tag
    attrs: dict[str, str] = {}
    for match in HTML_ATTRIBUTE.finditer(body):
        name = match[1].lower()
        value = match[2] if match[2] is not None else match[3] if match[3] is not None else match[4]
        attrs.setdefault(name, value)
    return attrs


def signature_elements(text: str):
    text = re.sub(r"\A(?:\s|<!--.*?-->)*", "", _normalize_newlines(text).lstrip("\ufeff"), flags=re.S)
    paragraph = re.match(r"\A<p(\s" + HTML_TAG_BODY + r")?>(.*?)</p>", text, re.S | re.I)
    anchor = SIGNATURE_LINK_IN_P.match(paragraph[2]) if paragraph else SIGNATURE_LINK.match(text)
    return paragraph, anchor


def resolved_local_signatures(text: str, readme_path: Path) -> tuple[Path | None, Path | None]:
    _, anchor = signature_elements(text)
    if not anchor:
        return None, None
    picture = COMMENT.sub("", anchor[2])
    sources = [html_attributes(tag) for tag in re.findall(r"<source\b" + HTML_TAG_BODY + r">", picture, re.I)]
    images = re.findall(r"<img\b" + HTML_TAG_BODY + r">", picture, re.I)
    light_src = html_attributes(images[0]).get("src", "") if len(images) == 1 else ""
    light = valid_local_signature_path(readme_path, light_src, "opc-fish-project-signature.svg") if light_src else None
    dark = next(
        (
            valid_local_signature_path(readme_path, source.get("srcset", ""), "opc-fish-project-signature-dark.svg")
            for source in sources
            if source.get("media") == "(prefers-color-scheme: dark)"
            and valid_local_signature_path(readme_path, source.get("srcset", ""), "opc-fish-project-signature-dark.svg")
        ),
        None,
    )
    return light, dark


def signature_errors(label: str, text: str, signature: str, readme_path: Path) -> list[str]:
    paragraph, anchor = signature_elements(text)
    if not anchor or html_attributes(anchor[1]).get("href") != "https://opc.fish":
        return [f"{label} must begin with the signature picture linked to https://opc.fish"]
    errors = []
    if not paragraph or html_attributes(paragraph[1] or "").get("align", "").lower() != "center":
        errors.append(f'{label} signature must be centered in <p align="center">')
    if html_attributes(anchor[1]).get("title") != "OPC.FISH Project.":
        errors.append(f"{label} signature needs the OPC.FISH Project. link title")
    picture = COMMENT.sub("", anchor[2])
    sources = [html_attributes(tag) for tag in re.findall(r"<source\b" + HTML_TAG_BODY + r">", picture, re.I)]
    images = re.findall(r"<img\b" + HTML_TAG_BODY + r">", picture, re.I)
    exact_expected = signature == "remote" or is_spec_repo_path(readme_path)
    if exact_expected:
        if signature == "remote":
            light, dark = REMOTE_LIGHT, REMOTE_DARK
        else:
            light = local_asset(readme_path, "opc-fish-project-signature.svg")
            dark = local_asset(readme_path, "opc-fish-project-signature-dark.svg")
            for path in (light, dark):
                if not _safe_is_file(readme_path.parent / path):
                    errors.append(f"{label} local signature asset is missing: {path}")
        if not any(
            source.get("media") == "(prefers-color-scheme: dark)" and source.get("srcset") == dark
            for source in sources
        ):
            errors.append(f"{label} is missing the dark signature source")
    else:
        dark_matches = [
            (
                source.get("srcset", ""),
                valid_local_signature_path(
                    readme_path, source.get("srcset", ""), "opc-fish-project-signature-dark.svg"
                ),
            )
            for source in sources
            if source.get("media") == "(prefers-color-scheme: dark)"
        ]
        valid_dark = [(raw, resolved) for raw, resolved in dark_matches if resolved is not None]
        if not valid_dark:
            errors.append(f"{label} is missing the dark signature source")
        elif not any(_safe_is_file(resolved) for _, resolved in valid_dark):
            errors.append(f"{label} local signature asset is missing: {valid_dark[0][0]}")
    if len(images) != 1:
        return errors + [f"{label} signature needs one fallback img"]
    attrs = html_attributes(images[0])
    if exact_expected:
        if attrs.get("src") != light:
            errors.append(f"{label} is missing the light signature src")
    else:
        raw_light = attrs.get("src", "")
        resolved_light = valid_local_signature_path(readme_path, raw_light, "opc-fish-project-signature.svg")
        if resolved_light is None:
            errors.append(f"{label} is missing the light signature src")
        elif not _safe_is_file(resolved_light):
            errors.append(f"{label} local signature asset is missing: {raw_light}")
    if attrs.get("width") != "720":
        errors.append(f"{label} signature width must be 720")
    if not attrs.get("alt", "").strip():
        errors.append(f"{label} signature needs a descriptive alt")
    return errors


def fenced_blocks(text: str):
    """Yield line bounds, info strings, and content for backtick and tilde fences."""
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


def _mask_html_comment(text: str, start: int, end: int) -> str:
    block = text[start:end]
    newlines = block.count("\n")
    line_start = text.rfind("\n", 0, start) + 1
    line_end = text.find("\n", end)
    if line_end == -1:
        line_end = len(text)
    before_raw = text[line_start:start]
    after_raw = text[end:line_end]
    before_clean = _SAME_LINE_COMMENT.sub("", before_raw)
    after_clean = re.sub(r"<!--.*$", "", _SAME_LINE_COMMENT.sub("", after_raw))
    has_before = bool(before_clean.strip())
    has_after = bool(after_clean.strip())
    if newlines == 0:
        if not has_before:
            return "⟦comment⟧" if has_after else re.sub(r"[^\n]", " ", block)
        return " "
    if has_after:
        return (" " if has_before else "") + "\n" * newlines + "⟦comment⟧"
    if has_before:
        return " " + "\n" * newlines
    return re.sub(r"[^\n]", " ", block)


def _scan_document_views(text: str) -> tuple[str, str, str, list[int], list[int]]:
    """Return source without fences, visible Markdown, source without comments, unclosed comments, and unclosed fences."""
    text = _normalize_newlines(text).lstrip("\ufeff")
    prose, visible, uncommented = [], [], []
    unclosed_comments: list[int] = []
    unclosed_fences: list[int] = []
    # Scan the two block types together, ignoring their markers inside each other.
    token = re.compile(r"(?m)^[ \t]*(?:(\x60{3,})[^\x60\n]*|(~{3,})[^\n]*)$|<!--|\x60+")
    position = 0
    while match := token.search(text, position):
        prefix = text[position:match.start()]
        for view in (prose, visible, uncommented):
            view.append(prefix)
        end = match.end()
        fence = match[1] or match[2]
        if not fence and match[0] != "<!--":
            if _has_odd_backslashes(text, match.start()):
                literal = text[match.start():match.start() + 1]
                for view in (prose, visible, uncommented):
                    view.append(literal)
                position = match.start() + 1
                continue
            span = _inline_code_match_at(text, match.start())
            if span is not None:
                end = span[1]
                span_text = text[match.start():end]
                prose.append(re.sub(r"[^\n]", " ", span_text))
                visible.append(span_text)
                uncommented.append(span_text)
            else:
                literal = text[match.start():end]
                for view in (prose, visible, uncommented):
                    view.append(literal)
            position = end
            continue
        if fence:
            closing_re = re.compile(r"(?m)^[ \t]*" + re.escape(fence[0]) + rf"{{{len(fence)},}}[ \t]*$")
            closing = closing_re.search(text, end + 1) if end < len(text) else None
            if closing is None:
                unclosed_fences.append(text.count("\n", 0, match.start()) + 1)
                end = len(text)
            else:
                end = closing.end()
            block = text[match.start():end]
            blank = re.sub(r"[^\n]", " ", block)
            prose.append(blank)
            visible.append(blank)
            uncommented.append(block)
        else:
            closing = text.find("-->", end)
            if closing == -1:
                unclosed_comments.append(text.count("\n", 0, match.start()) + 1)
                end = len(text)
            else:
                end = closing + 3
            block = text[match.start():end]
            masked_comment = _mask_html_comment(text, match.start(), end)
            prose.append(block)
            visible.append(masked_comment)
            uncommented.append(masked_comment)
        position = end
    tail = text[position:]
    return "".join(prose) + tail, "".join(visible) + tail, "".join(uncommented) + tail, unclosed_comments, unclosed_fences


def document_views(text: str) -> tuple[str, str, str]:
    """Return source without fences, visible Markdown, and source without comments."""
    return _scan_document_views(text)[:3]


def unclosed_comment_errors(label: str, text: str) -> list[str]:
    return [
        f"{label} contains an unclosed HTML comment (line {line_no})"
        for line_no in _scan_document_views(text)[3]
    ]


def unclosed_fence_errors(label: str, text: str) -> list[str]:
    return [
        f"{label} contains an unclosed fenced code block (line {line_no})"
        for line_no in _scan_document_views(text)[4]
    ]


def shell_commands(lines: list[str], language: str) -> list[str]:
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
        # Comments separated by whitespace on the same line may be localized.
        line = re.split(r'(\x22(?:\\.|[^\x22\\])*\x22|\x27[^\x27]*\x27)', line)
        command = ""
        for part in line:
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
    return commands


def section_commands(text: str, heading_map: dict[str, str] = COMMAND_HEADINGS) -> dict[str, list[tuple[str, list[str]]]]:
    text = document_views(text)[2]
    blocks = {start: (end, info, lines) for start, end, info, lines in fenced_blocks(text)}
    commands: dict[str, list[tuple[str, list[str]]]] = {}
    scope: list[tuple[int, str | None]] = []
    index = 0
    source = text.splitlines()
    while index < len(source):
        if index in blocks:
            index, info, lines = blocks[index]
            language = info.lower().split(maxsplit=1)[0] if info else ""
            section = next((name for _, name in reversed(scope) if name is not None), None)
            if section and language not in {"text", "plaintext", "output"}:
                extracted = shell_commands(lines, language) if (language in SHELL_LANGUAGES or language == "") else []
                commands.setdefault(section, []).append((language, extracted))
            continue
        heading = SECTION_HEADING.match(source[index])
        if heading:
            depth, title, step = len(heading[1]), heading[2], 1
        elif (
            index + 1 < len(source)
            and (index + 1) not in blocks
            and SETEXT.fullmatch(source[index] + "\n" + source[index + 1])
        ):
            depth = 1 if source[index + 1].strip().startswith("=") else 2
            title, step = source[index].strip(), 2
        else:
            depth, title, step = 0, "", 1
        if depth:
            while scope and scope[-1][0] >= depth:
                scope.pop()
            scope.append((depth, heading_map.get(title.strip().casefold())))
        index += step
    return commands


def _command_diff_detail(
    en_blocks: list[tuple[str, list[str]]], zh_blocks: list[tuple[str, list[str]]]
) -> str:
    for idx, ((en_lang, en_cmds), (zh_lang, zh_cmds)) in enumerate(zip(en_blocks, zh_blocks), 1):
        if en_lang != zh_lang:
            return f"block #{idx} language: {en_lang or 'none'} vs {zh_lang or 'none'}"
        if en_cmds != zh_cmds:
            return f"block #{idx} commands differ"
    return f"English {len(en_blocks)} block(s) vs Chinese {len(zh_blocks)} block(s)"


def command_errors(
    english: str, chinese: str, heading_map: dict[str, str] = COMMAND_HEADINGS
) -> list[str]:
    en_commands = section_commands(english, heading_map)
    zh_commands = section_commands(chinese, heading_map)
    errors = []
    for section in sorted(en_commands.keys() | zh_commands.keys()):
        en_blocks = en_commands.get(section, [])
        zh_blocks = zh_commands.get(section, [])
        if en_blocks != zh_blocks:
            errors.append(
                f"{section} commands differ between English and Chinese ({_command_diff_detail(en_blocks, zh_blocks)})"
            )
    return errors


if __name__ == "__main__":
    sys.exit(main())
