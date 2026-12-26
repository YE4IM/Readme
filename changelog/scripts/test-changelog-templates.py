"""Regression checks for rendering bilingual changelog templates and cross-script contracts."""

import importlib.util
import os
import re
import runpy
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory


REPO_ROOT = Path(__file__).resolve().parents[2]
TEMPLATE_DIR = Path(__file__).resolve().parents[1]
WRAPPER_SCRIPT = TEMPLATE_DIR / "scripts" / "check-release-docs.py"
RELEASE_SCRIPT = REPO_ROOT / "releases" / "scripts" / "check-release-docs.py"
README_SCRIPT = REPO_ROOT / "project" / "scripts" / "check-readme.py"
CHECK = runpy.run_path(str(WRAPPER_SCRIPT))
COMMENTS = re.compile(r"<!--(.*?)-->", re.DOTALL)
PLACEHOLDERS = re.compile(r"\{\{([A-Z0-9_]+)\}\}")
SHARED_FACTS = {
    "VERSION": "v2.0.0-rc.1",
    "RELEASE_DATE": "2026-11-24",
    "BREAKING_CHANGE_AREA": "CLI",
}
C_LOCALE_ENV = {
    **os.environ,
    "LC_ALL": "C",
    "LANG": "C",
    "PYTHONUTF8": "0",
    "PYTHONCOERCECLOCALE": "0",
}
REMOTE_SIGNATURE_EN = (
    '<p align="center">\n'
    '<a href="https://opc.fish" title="OPC.FISH Project."><picture>'
    '<source media="(prefers-color-scheme: dark)" '
    'srcset="https://raw.githubusercontent.com/YE4IM/Readme/main/project/assets/opc-fish-project-signature-dark.svg">'
    '<img src="https://raw.githubusercontent.com/YE4IM/Readme/main/project/assets/opc-fish-project-signature.svg" '
    'alt="OPC.FISH Project" width="720"></picture></a>\n'
    "</p>"
)
REMOTE_SIGNATURE_ZH = REMOTE_SIGNATURE_EN.replace('alt="OPC.FISH Project"', 'alt="OPC.FISH 项目署名"')
SAMPLE_BADGE = (
    "[![License: MIT](https://img.shields.io/badge/License-MIT-2563EB?style=flat&labelColor=1F2A37)]"
    "(https://example.com/LICENSE)"
)


def render_template(template, facts):
    def render_comment(match):
        comment = match[1].strip()
        if not comment.startswith("OPTIONAL:"):
            return ""
        _, _, body = comment.partition("\n\n")
        names = PLACEHOLDERS.findall(body)
        return body if names and facts.keys() >= set(names) else ""

    document = COMMENTS.sub(render_comment, template)
    document = PLACEHOLDERS.sub(lambda match: facts[match[1]], document)
    return re.sub(r"\n{3,}", "\n\n", document).strip()


def classify_optional_block(block):
    if block.startswith("> [!WARNING]\n"):
        return "alert:WARNING"
    if block.startswith("> [!IMPORTANT]\n"):
        return "alert:IMPORTANT"
    if block.startswith("<details>\n") and block.rstrip().endswith("</details>"):
        return "details"
    if block.startswith("### "):
        return "h3"
    return "other"


def load_module_from_path(name, path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def write_minimal_readme_pair(tmp_dir, en_body="Works.", zh_body="可用。"):
    en_path = Path(tmp_dir) / "README.md"
    zh_path = Path(tmp_dir) / "README-zh-CN.md"
    en_text = (
        f"{REMOTE_SIGNATURE_EN}\n\n"
        "# Demo\n\n"
        "[**English**](./README.md) | [中文](./README-zh-CN.md)\n\n"
        "Demo tool.\n\n"
        f"{SAMPLE_BADGE}\n\n"
        "## Overview\n\n"
        f"{en_body}\n"
    )
    zh_text = (
        f"{REMOTE_SIGNATURE_ZH}\n\n"
        "# Demo\n\n"
        "[English](./README.md) | [**中文**](./README-zh-CN.md)\n\n"
        "演示工具。\n\n"
        f"{SAMPLE_BADGE}\n\n"
        "## 概述\n\n"
        f"{zh_body}\n"
    )
    en_path.write_text(en_text, encoding="utf-8")
    zh_path.write_text(zh_text, encoding="utf-8")
    return en_path, zh_path


class ErrorAssertMixin:
    def assertHasError(self, errors, *needles):
        self.assertTrue(errors, f"expected error matching {needles!r}, got []")
        for needle in needles:
            self.assertTrue(
                any(needle in err for err in errors),
                f"expected substring {needle!r} in errors: {errors!r}",
            )

    def assertNoErrorContaining(self, errors, needle):
        self.assertFalse(
            any(needle in err for err in errors),
            f"did not expect substring {needle!r} in errors: {errors!r}",
        )


class ChangelogTemplateTests(ErrorAssertMixin, unittest.TestCase):
    def test_changelog_optional_sections_are_paired_and_self_contained(self):
        signatures = []
        for filename in ("changelog-version-template.md", "changelog-version-zh-CN-template.md"):
            with self.subTest(filename=filename):
                template = (TEMPLATE_DIR / filename).read_text(encoding="utf-8")
                visible = COMMENTS.sub("", template)
                self.assertEqual(
                    visible.strip(),
                    "## {{VERSION}} - {{RELEASE_DATE}}\n\n{{RELEASE_SUMMARY}}",
                )
                blocks = [
                    comment.strip().partition("\n\n")[2]
                    for comment in COMMENTS.findall(template)
                    if comment.strip().startswith("OPTIONAL:")
                ]
                self.assertEqual(len(blocks), 14)
                kinds = [classify_optional_block(block) for block in blocks]
                self.assertEqual(kinds[:2], ["alert:WARNING", "alert:IMPORTANT"])
                self.assertEqual(kinds.count("details"), 1)
                self.assertTrue(
                    all(kind in {"h3", "details"} for kind in kinds[2:]),
                    f"unexpected optional block kinds: {kinds}",
                )
                self.assertTrue(
                    all(PLACEHOLDERS.search(block) for block in blocks),
                    "every optional template block must contain at least one placeholder",
                )
                signatures.append(
                    [(kind, PLACEHOLDERS.findall(block)) for kind, block in zip(kinds, blocks)]
                )
        self.assertEqual(*signatures)

    def test_optional_details_assets_block_renders_bilingually_and_passes(self):
        rendered_docs = []
        for lang, filename, instructions, summary, platform in (
            (
                "en",
                "changelog-version-template.md",
                "1. [Download installer](https://example.com/app.exe).",
                "Checksums",
                "Windows",
            ),
            (
                "zh",
                "changelog-version-zh-CN-template.md",
                "1. [下载安装包](https://example.com/app.exe)。",
                "校验和",
                "Windows",
            ),
        ):
            rendered = render_template((TEMPLATE_DIR / filename).read_text(encoding="utf-8"), {
                "VERSION": "v1.2.0",
                "RELEASE_DATE": "2026-11-25",
                "RELEASE_SUMMARY": "Desktop build." if lang == "en" else "桌面构建。",
                "INSTALLATION_INSTRUCTIONS": instructions,
                "DETAILS_SUMMARY": summary,
                "ASSET_FILE": "app.exe",
                "ASSET_DOWNLOAD_URL": "https://example.com/app.exe",
                "ASSET_PLATFORM": platform,
                "ASSET_SHA256": "deadbeef1234",
            })
            self.assertIn("<details>", rendered)
            self.assertIn("`deadbeef1234`", rendered)
            rendered_docs.append((lang, rendered))
        self.assertEqual(CHECK["check_changelog"](rendered_docs), [])

    def test_bundled_bilingual_changelog_examples_pass_pair_checks(self):
        for en_name, zh_name in (
            ("CHANGELOG.md", "CHANGELOG-zh-CN.md"),
            ("CHANGELOG-rc-history.md", "CHANGELOG-rc-history-zh-CN.md"),
        ):
            with self.subTest(pair=(en_name, zh_name)):
                docs = [
                    (en_name, (TEMPLATE_DIR / "examples" / en_name).read_text(encoding="utf-8")),
                    (zh_name, (TEMPLATE_DIR / "examples" / zh_name).read_text(encoding="utf-8")),
                ]
                self.assertEqual(CHECK["check_changelog"](docs), [])

    def test_patch_and_first_release_match_the_bilingual_examples(self):
        cases = (
            (
                "changelog-version-template.md", "CHANGELOG.md",
                "CSV exports now finish when a row contains an empty field.",
                "Keep empty fields in the exported row without stopping the export.",
                "The initial release opens local CSV files for preview in a desktop window.",
                "Preview local CSV files in a desktop window.",
            ),
            (
                "changelog-version-zh-CN-template.md", "CHANGELOG-zh-CN.md",
                "行内存在空字段时，CSV 导出现在也能完成。",
                "导出保留行内空字段，并继续处理剩余数据。",
                "首次发布支持在桌面窗口中打开并预览本地 CSV 文件。",
                "在桌面窗口中预览本地 CSV 文件。",
            ),
        )
        compare = "https://example.com/example/compare/v1.9.3...v1.9.4"
        for template_name, sample_name, patch_summary, fix, initial_summary, addition in cases:
            with self.subTest(sample=sample_name):
                template = (TEMPLATE_DIR / template_name).read_text(encoding="utf-8")
                sample = (TEMPLATE_DIR / "examples" / sample_name).read_text(encoding="utf-8")
                patch = render_template(template, {
                    "VERSION": "v1.9.4", "RELEASE_DATE": "2026-11-25",
                    "RELEASE_SUMMARY": patch_summary, "FIXED_1": fix, "COMPARE_URL": compare,
                })
                initial = render_template(template, {
                    "VERSION": "v1.9.3", "RELEASE_DATE": "2026-11-20",
                    "RELEASE_SUMMARY": initial_summary, "ADDED_1": addition,
                })
                unreleased, published = sample.split("## v1.9.4", 1)
                self.assertEqual("## v1.9.4" + published.strip("\n"), f"{patch}\n\n{initial}")
                self.assertIn("## Unreleased\n", unreleased)
                self.assertNotIn(fix, unreleased)
                self.assertNotIn("/compare/", initial)
                self.assertNotIn("[!WARNING]", published)
                self.assertFalse(any(token in sample for token in ("{{", "<!--")))

    def test_prerelease_warning_and_migration_order(self):
        for language, filename, heading, summary, warning, change, steps in (
            (
                "en", "changelog-version-template.md", "Breaking Changes",
                "The CLI now uses the new output flag.",
                "This pre-release is for testing and feedback. Avoid production use.",
                "Scripts using `--format` must switch flags.",
                ("Rename `--format` to `--output`.", "Run `example --output json`."),
            ),
            (
                "zh-CN", "changelog-version-zh-CN-template.md", "破坏性变更",
                "CLI 现已使用新的输出参数。",
                "本预发布版用于测试与反馈，不建议在生产环境使用。",
                "使用 `--format` 的脚本需要更换参数。",
                ("将 `--format` 改为 `--output`。", "运行 `example --output json`。"),
            ),
        ):
            facts = {
                **SHARED_FACTS,
                "RELEASE_SUMMARY": summary,
                "IMPORTANT_WARNING": warning,
                "BREAKING_CHANGE": change,
                "MIGRATION_STEPS": "\n".join(f"{n}. {step}" for n, step in enumerate(steps, 1)),
            }
            with self.subTest(language=language):
                template = (TEMPLATE_DIR / filename).read_text(encoding="utf-8")
                rendered = render_template(template, facts)
                expected = [
                    summary,
                    f"> [!WARNING]\n> {warning}",
                    f"### {heading}",
                    change,
                    f"1. {steps[0]}",
                    f"2. {steps[1]}",
                ]
                positions = [rendered.index(item) for item in expected]
                self.assertEqual(positions, sorted(positions))
                headings = re.findall(r"^#{2,3} .+$", rendered, re.MULTILINE)
                expected_headings = [f"### {heading}"]
                expected_headings.insert(
                    0, f'## {facts["VERSION"]} - {facts["RELEASE_DATE"]}'
                )
                self.assertEqual(headings, expected_headings)
                for residue in ("<!--", "{{", "OPTIONAL:", "[!IMPORTANT]"):
                    self.assertNotIn(residue, rendered)

    def test_installation_accepts_download_steps_without_a_shell(self):
        for path in sorted(TEMPLATE_DIR.glob("changelog-version*-template.md")):
            steps = "1. [Download the installer](https://example.com/installer).\n2. Open it."
            rendered = render_template(path.read_text(encoding="utf-8"), {
                "VERSION": "v1.0.0", "RELEASE_DATE": "2026-11-25",
                "RELEASE_SUMMARY": "The desktop app is available.",
                "INSTALLATION_INSTRUCTIONS": steps,
            })
            self.assertIn(steps, rendered)
            self.assertNotIn(chr(96) * 3, rendered)

    def test_stable_alert_single_step_and_pending_migration(self):
        en_template = (TEMPLATE_DIR / "changelog-version-template.md").read_text(encoding="utf-8")
        zh_template = (TEMPLATE_DIR / "changelog-version-zh-CN-template.md").read_text(encoding="utf-8")
        cases = (
            ("1. Use the new option.", "1. 使用新参数。", False),
            ("{{TODO: Verify the replacement option.}}", "{{TODO: 核实替代参数。}}", True),
        )
        for en_migration, zh_migration, is_draft in cases:
            with self.subTest(migration=en_migration, draft=is_draft):
                rendered_en = render_template(en_template, {
                    "VERSION": "v2.0.0",
                    "RELEASE_DATE": "2026-11-26",
                    "RELEASE_SUMMARY": "The CLI uses a new flag.",
                    "IMPORTANT_NOTE": "Review the CLI flags before upgrading.",
                    "BREAKING_CHANGE_AREA": "CLI",
                    "BREAKING_CHANGE": "Existing scripts need an update.",
                    "MIGRATION_STEPS": en_migration,
                })
                rendered_zh = render_template(zh_template, {
                    "VERSION": "v2.0.0",
                    "RELEASE_DATE": "2026-11-26",
                    "RELEASE_SUMMARY": "CLI 改用新参数。",
                    "IMPORTANT_NOTE": "升级前请核对 CLI 参数。",
                    "BREAKING_CHANGE_AREA": "CLI",
                    "BREAKING_CHANGE": "既有脚本需要更新。",
                    "MIGRATION_STEPS": zh_migration,
                })
                for rendered, migration in ((rendered_en, en_migration), (rendered_zh, zh_migration)):
                    self.assertIn("> [!IMPORTANT]", rendered)
                    self.assertNotIn("[!WARNING]", rendered)
                    self.assertIn(migration, rendered)
                pair = [("en", rendered_en), ("zh", rendered_zh)]
                self.assertEqual(CHECK["check_changelog"](pair, draft=is_draft), [])
                if is_draft:
                    self.assertHasError(
                        CHECK["check_changelog"](pair, draft=False),
                        "unresolved editorial TODO",
                    )

    def test_rc_history_preserves_maintenance_range_and_uses_rc_delta(self):
        documents = [
            (TEMPLATE_DIR / "examples" / name).read_text(encoding="utf-8")
            for name in ("CHANGELOG-rc-history.md", "CHANGELOG-rc-history-zh-CN.md")
        ]
        self.assertEqual(
            CHECK["changelog_entries"](documents[0], draft=False),
            CHECK["changelog_entries"](documents[1], draft=False),
        )
        labels, errors = CHECK["changelog_entries"](documents[0], draft=False)
        self.assertEqual(errors, [])
        self.assertEqual(labels[0], ("v2.0.0", "2026-11-26"))
        for document in documents:
            stable, patch, rc, _ = re.split(r"(?m)^## ", document)[1:]
            self.assertIn("/compare/v2.0.0-rc.1...v2.0.0)", stable)
            self.assertIn("/releases/tag/v2.0.0)", stable)
            self.assertNotIn("--format", stable)
            self.assertIn("/compare/v1.9.3...v1.9.4)", patch)
            self.assertIn("--format", rc)
        broken_date = documents[0].replace("2026-11-26", "2026-11-31")
        self.assertHasError(
            CHECK["changelog_entries"](broken_date, draft=False)[1],
            "invalid calendar date",
        )

    def test_rc_examples_link_to_each_other_below_the_title(self):
        names = ("CHANGELOG-rc-history.md", "CHANGELOG-rc-history-zh-CN.md")
        for name, labels in zip(names, (("**English**", "中文"), ("English", "**中文**"))):
            lines = (TEMPLATE_DIR / "examples" / name).read_text(encoding="utf-8").splitlines()
            switch = " | ".join(f"[{label}](./{target})" for label, target in zip(labels, names))
            self.assertEqual(next(line for line in lines[1:] if line.strip()), switch)

    def test_duplicate_version_with_different_date_and_heading_style(self):
        text = "## [v1](url) - 2026-11-25\nA\n## v1 - 2026-11-24\nB"
        entries, errors = CHECK["changelog_entries"](text, draft=False)
        self.assertEqual(entries, [("v1", "2026-11-25"), ("v1", "2026-11-24")])
        self.assertHasError(errors, "duplicate CHANGELOG entry")

    def test_linked_unreleased_must_come_first(self):
        published = "## v1 - 2026-11-25\nFix.\n"
        for name in ("Unreleased", "未发布"):
            pending = f"## [{name}](https://example.com/compare/v1...main)\nChanges.\n"
            check = CHECK["changelog_entries"]
            self.assertEqual(
                check(pending + published, draft=False),
                (["Unreleased", ("v1", "2026-11-25")], []),
            )
            self.assertHasError(
                check(published + pending, draft=False)[1],
                "Unreleased must be the first CHANGELOG entry",
            )

    def test_changelog_example_fields_use_the_changelog_template(self):
        sample = "## Unreleased\n\n~~~text\n{{USER_ID}}\n~~~"
        check = CHECK["changelog_entries"]
        self.assertEqual(check(sample, draft=False)[1], [])
        self.assertHasError(
            check(sample.replace("USER_ID", "RELEASE_DATE"), draft=True)[1],
            "unresolved template field",
        )
        self.assertHasError(
            check(sample.replace("USER_ID", "TODO"), draft=False)[1],
            "unresolved editorial TODO",
        )

    def test_bilingual_version_content(self):
        en = "## v2 (2026-01-01)\n\nChange.\n\n### Changed\n\n- Default changed. #22"
        zh = "## v2 - 2026-01-01\n\n变更。\n\n### 行为变更\n\n- 默认值调整。 #22"
        check = lambda other: CHECK["check_changelog"]([("en", en), ("zh", other)])
        self.assertEqual(check(zh), [])
        self.assertEqual(check(zh.replace("行为变更", "优化与改进")), [])
        diff_msg = "CHANGELOG release status, categories, item counts, references, shared links or alerts differ"
        for bad, expected in (
            (zh.split("###")[0], diff_msg),
            (zh.split("\n")[0], "has no visible content"),
            (zh.replace("#22", "#21"), diff_msg),
            (zh + "\n- 更多", diff_msg),
        ):
            with self.subTest(bad=bad):
                self.assertHasError(check(bad), expected)

    def test_nested_standard_category_must_use_expected_level(self):
        for name in ("Breaking Changes", "破坏性变更"):
            source = f"## v1 - 2026-01-01\nSummary.\n\n#### {name}\n\n- API removed."
            self.assertHasError(
                CHECK["changelog_entries"](source, draft=False)[1],
                f"{name} must use a level-three heading",
            )
            correct = source.replace("####", "###") + "\n\n1. Replace the removed method."
            self.assertEqual(CHECK["changelog_entries"](correct, draft=False)[1], [])

    def test_date_order_and_formats(self):
        check = lambda text: CHECK["changelog_entries"](text, draft=False)[1]
        first = "## [v2](url) (2026-02-01)\nSummary.\n"
        older = "## v1 - 2026-01-31\nSummary.\n"
        self.assertEqual(check(first + older), [])
        self.assertEqual(check(first + older.replace("01-31", "02-01")), [])
        self.assertHasError(check(older + first), "out of newest-first order")
        self.assertHasError(check(first.replace("02-01", "02-30")), "invalid calendar date")
        self.assertHasError(
            check(first.replace("(2026-02-01)", "on 2026-02-01")),
            "unrecognized version heading format",
        )
        self.assertHasError(
            check(first.replace("(2026-02-01)", "")),
            "needs a version and a YYYY-MM-DD date",
        )
        self.assertHasError(
            check(first.replace("(2026-02-01)", "(Feb 1)")),
            "needs a version and a YYYY-MM-DD date",
        )

    def test_version_heading_label_after_either_date_style(self):
        entries = CHECK["changelog_entries"]
        expected = [("v2.0.0-rc.1", "2026-11-24")]
        for heading in (
            "## v2.0.0-rc.1 - 2026-11-24 Pre-release",
            "## v2.0.0-rc.1 (2026-11-24) Pre-release",
            "## [v2.0.0-rc.1](url) (2026-11-24) Pre-release",
        ):
            with self.subTest(heading=heading):
                labels, errors = entries(heading + "\nSummary.", draft=False)
                self.assertEqual(labels, expected)
                # The label is parsed; the only complaint is the missing pre-release warning.
                self.assertEqual(len(errors), 1, errors)
                self.assertTrue(errors[0].startswith(heading[3:]), errors)
                self.assertIn("expected a visible, nonempty WARNING immediately after the summary", errors[0])
        documents = [("en", "## v1 (2026-01-01) Stable\nSummary."), ("zh", "## v1 (2026-01-01) 稳定版\n摘要。")]
        self.assertEqual(CHECK["check_changelog"](documents), [])

    def test_explicit_prerelease_status_requires_warnings_and_bilingual_agreement(self):
        warning = "\n\n> [!WARNING]\n> Testing only."
        for date_part in ("- 2026-11-25", "(2026-11-25)"):
            en = f"## train-42 {date_part} Pre-release\n\nSummary."
            zh = f"## train-42 {date_part} 预发布版\n\n摘要。"
            with self.subTest(date=date_part):
                self.assertHasError(
                    CHECK["check_changelog"]([("en", en)]),
                    "expected a visible, nonempty WARNING immediately after the summary",
                )
                self.assertEqual(CHECK["check_changelog"]([("en", en + warning), ("zh", zh + warning)]), [])
                stable = zh.replace("预发布版", "稳定版")
                self.assertHasError(
                    CHECK["check_changelog"]([("en", en + warning), ("zh", stable + warning)]),
                    "CHANGELOG release status",
                )
                contradictory = en.replace("train-42", "v2.0.0-rc.1").replace("Pre-release", "Stable")
                self.assertHasError(
                    CHECK["check_changelog"]([("en", contradictory + warning)]),
                    "pre-release version has a stable label",
                )
                pending = en.replace("2026-11-25", "{{TODO: verify publication date}}")
                self.assertHasError(
                    CHECK["check_changelog"]([("en", pending)], draft=True),
                    "expected a visible, nonempty WARNING immediately after the summary",
                )
                self.assertEqual(CHECK["check_changelog"]([("en", pending + warning)], draft=True), [])
                self.assertHasError(
                    CHECK["check_changelog"]([("en", pending + warning)]),
                    "unresolved editorial TODO",
                )

    def test_unreleased_rejects_a_date_in_plain_and_linked_headings(self):
        for title in ("Unreleased", "未发布", "[Unreleased](https://host/compare/v1...main)"):
            self.assertEqual(CHECK["check_changelog"]([("file", f"## {title}\n\nPending.")]), [])
            for date_part in ("- 2026-11-25", "(2026-11-25)"):
                with self.subTest(title=title, date=date_part):
                    source = f"## {title} {date_part}\n\nPending."
                    self.assertHasError(
                        CHECK["check_changelog"]([("file", source)]),
                        "Unreleased cannot have a publication date",
                    )

    def test_template_header_comments_cannot_remain(self):
        for filename in ("changelog-version-template.md", "changelog-version-zh-CN-template.md"):
            template = (TEMPLATE_DIR / filename).read_text(encoding="utf-8")
            comments = COMMENTS.findall(template)
            for comment in comments:
                with self.subTest(filename=filename, comment=comment[:40]):
                    body = f"<!--\n{comment.strip()}\n-->\n\n## v1.9.3 - 2026-11-20\nSummary."
                    self.assertHasError(
                        CHECK["changelog_entries"](body, draft=False)[1],
                        "template instructions remain",
                    )
        self.assertEqual(
            CHECK["changelog_entries"](
                "## v1.9.3 - 2026-11-20\n<!-- Internal note. -->\nSummary.", draft=False
            )[1],
            [],
        )

    def test_reference_destinations_and_empty_referenced_version(self):
        en = (
            "## [v2] - 2026-01-01\nSummary.\n### Fixed\n- [Patch][file]\n\n"
            "[v2]: https://host/compare/a...b\n[file]: https://host/a.zip"
        )
        zh = en.replace("Fixed", "问题修复").replace("Patch", "修复").replace("[file]:", "[FILE]:")
        check = lambda text: CHECK["check_changelog"]([("en", en), ("zh", text)])
        self.assertEqual(check(zh), [])
        for bad, expected in (
            (zh.replace("a.zip", "b.zip"), "shared links or alerts differ"),
            (zh.replace("/a...b", "/a...c"), "shared links or alerts differ"),
            (zh.replace("[v2]:", "[unused]:"), "missing link definition for v2"),
            (zh + "\n[V2]: https://host/other", "duplicate link definition: V2"),
        ):
            with self.subTest(expected=expected):
                self.assertHasError(check(bad), expected)
        empty = "## [v2] - 2026-01-01\n\n[v2]: https://host/v2"
        self.assertHasError(
            CHECK["check_changelog"]([("en", empty)]),
            "has no visible content",
        )

    def test_cli_single_pair_and_combined(self):
        with TemporaryDirectory() as tmp:
            en, zh, combined = [Path(tmp) / name for name in ("en.md", "zh.md", "both.md")]
            source = "## v2 - 2026-02-01\n\nSummary.\n\n~~~md\n---\n~~~"
            en.write_text(source, encoding="utf-8")
            zh.write_text(source.replace("Summary.", "摘要。"), encoding="utf-8")
            combined.write_text(
                en.read_text(encoding="utf-8") + "\n\n---\n\n" + zh.read_text(encoding="utf-8"),
                encoding="utf-8",
            )

            def run(*args, env=None):
                return subprocess.run(
                    [sys.executable, "-B", str(WRAPPER_SCRIPT), "changelog", *args],
                    capture_output=True,
                    env=env,
                )

            for args in ((en,), (en, zh), (combined, "--bilingual")):
                result = run(*args)
                self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8", "replace") + result.stdout.decode("utf-8", "replace"))
                self.assertEqual(result.stdout.decode("utf-8").strip(), "OK")

            combined.write_text(
                en.read_text(encoding="utf-8") + "\n---\n" + zh.read_text(encoding="utf-8").replace("v2", "v3"),
                encoding="utf-8",
            )
            mismatch = run(combined, "--bilingual")
            self.assertEqual(mismatch.returncode, 1)
            self.assertIn("CHANGELOG versions, dates or order differ", mismatch.stdout.decode("utf-8"))

            # Markdown reference labels are shared by the entire bilingual document.
            release = "## [v2] - 2026-02-01\nSummary.\n"
            combined.write_text(
                release + "\n---\n" + release + "\n[v2]: https://host/tag/v2",
                encoding="utf-8",
            )
            self.assertEqual(run(combined, "--bilingual").returncode, 0)
            combined.write_text(
                combined.read_text(encoding="utf-8").replace("---", "[V2]: https://host/other\n\n---"),
                encoding="utf-8",
            )
            dup_ref = run(combined, "--bilingual")
            self.assertEqual(dup_ref.returncode, 1)
            self.assertIn("duplicate link definition", dup_ref.stdout.decode("utf-8"))

            # Missing or extra --- separators and language headings fail with exit code 1 and FAIL prefix.
            for invalid, expected in (
                (en.read_text(encoding="utf-8"), "one --- separator"),
                (
                    en.read_text(encoding="utf-8") + "\n---\n" + zh.read_text(encoding="utf-8") + "\n---\nExtra.",
                    "one --- separator",
                ),
                (
                    "# English\n\n" + en.read_text(encoding="utf-8") + "\n---\n# 中文\n\n" + zh.read_text(encoding="utf-8"),
                    "bilingual changelog must not use language headings",
                ),
            ):
                combined.write_text(invalid, encoding="utf-8")
                res = run(combined, "--bilingual")
                self.assertEqual(res.returncode, 1)
                stdout = res.stdout.decode("utf-8")
                self.assertTrue(stdout.startswith("FAIL "), stdout)
                self.assertIn(expected, stdout)

            # --bilingual with a second file fails argument validation BEFORE reading nonexistent files.
            mutual = run(Path(tmp) / "nonexistent-en.md", Path(tmp) / "nonexistent-zh.md", "--bilingual")
            self.assertEqual(mutual.returncode, 2)
            self.assertIn("--bilingual accepts a single file", mutual.stderr.decode("utf-8"))

            # --draft allows editorial TODOs; without --draft it fails.
            draft_file = Path(tmp) / "draft.md"
            draft_file.write_text(
                "## v2.1.0 - {{TODO: verify publication date}}\n\nSummary {{TODO: confirm scope}}.\n",
                encoding="utf-8",
            )
            res_draft_ok = run(draft_file, "--draft")
            self.assertEqual(res_draft_ok.returncode, 0, res_draft_ok.stdout.decode("utf-8", "replace"))
            res_draft_fail = run(draft_file)
            self.assertEqual(res_draft_fail.returncode, 1)
            self.assertIn("unresolved editorial TODO", res_draft_fail.stdout.decode("utf-8"))

            # Nonexistent files fail cleanly with exit code 1 and FAIL prefix (no traceback).
            missing = Path(tmp) / "does-not-exist.md"
            for args in ((missing,), (en, missing), (missing, "--bilingual")):
                with self.subTest(missing_args=args):
                    res = run(*args)
                    self.assertEqual(res.returncode, 1)
                    self.assertNotIn(b"Traceback", res.stderr)
                    self.assertTrue(res.stdout.startswith(b"FAIL "), res.stdout)

            # Non-UTF-8 files fail cleanly with exit code 1 and FAIL prefix (no traceback).
            bad_utf8 = Path(tmp) / "bad-utf8.md"
            bad_utf8.write_bytes(b"\xff\xfe## v1.0.0 - 2026-01-01\n\nSummary.\n")
            for args in ((bad_utf8,), (en, bad_utf8), (bad_utf8, "--bilingual")):
                with self.subTest(bad_utf8_args=args):
                    res = run(*args)
                    self.assertEqual(res.returncode, 1)
                    self.assertNotIn(b"Traceback", res.stderr)
                    self.assertTrue(res.stdout.startswith(b"FAIL "), res.stdout)

            # Chinese failure messages render cleanly in UTF-8 and under C locale without UnicodeEncodeError.
            zh_unreleased = Path(tmp) / "zh-unreleased.md"
            zh_unreleased.write_text("## 未发布 - 2026-01-01\n\n待发布变更。\n", encoding="utf-8")
            utf8_env = {**os.environ, "PYTHONUTF8": "1"}
            res_zh_utf8 = run(zh_unreleased, env=utf8_env)
            self.assertEqual(res_zh_utf8.returncode, 1)
            zh_out = res_zh_utf8.stdout.decode("utf-8")
            self.assertTrue(zh_out.startswith("FAIL "), zh_out)
            self.assertIn("未发布", zh_out)
            self.assertIn("Unreleased cannot have a publication date", zh_out)

            res_zh_c = run(zh_unreleased, env=C_LOCALE_ENV)
            self.assertEqual(res_zh_c.returncode, 1)
            self.assertNotIn(b"UnicodeEncodeError", res_zh_c.stderr)
            self.assertNotIn(b"Traceback", res_zh_c.stderr)
            self.assertTrue(res_zh_c.stdout.startswith(b"FAIL "), res_zh_c.stdout)
            self.assertIn(b"Unreleased cannot have a publication date", res_zh_c.stdout)

    def test_utf8_bom_and_zh_template_comments_and_prose_optional(self):
        # UTF-8 BOM does not hide the first version heading.
        self.assertEqual(CHECK["changelog_entries"]("\ufeff## v1.0.0 - 2026-11-26\n\nSummary.", draft=False)[1], [])
        # Normal prose starting with "Optional:" is allowed, while Chinese template comments are loaded.
        self.assertEqual(
            CHECK["changelog_entries"]("## v1.0.0 - 2026-11-26\n\nOptional: run cleanup.", draft=False)[1],
            [],
        )
        zh_comments = CHECK["template_comments"]("changelog/changelog-version-zh-CN-template.md")
        self.assertGreater(len(zh_comments), 0)
        # Ensure inspect_changelog uses both English and Chinese template comment sets.
        self.assertHasError(
            CHECK["changelog_entries"](
                f"<!-- {next(iter(zh_comments))} -->\n\n## v1.0.0 - 2026-11-26\n\n摘要。",
                draft=False,
            )[1],
            "template instructions remain",
        )

    def test_draft_todo_date_empty_body_and_body_reference_links(self):
        entries = CHECK["changelog_entries"]
        # Empty draft version with TODO date must still report missing visible content.
        self.assertHasError(
            entries("## v2.0.0 - {{TODO: verify publication date}}\n", draft=True)[1],
            "v2.0.0 - {{TODO: verify publication date}} has no visible content",
        )
        # Empty Unreleased remains valid.
        self.assertEqual(entries("## Unreleased\n", draft=False)[1], [])
        # Missing reference link in heading does not duplicate errors or corrupt version label extraction.
        for heading, ref_name in (
            ("## [v2] - 2026-01-01\nSummary.", "v2"),
            ("## [v2][] - 2026-01-01\nSummary.", "v2"),
            ("## [v2][ref] - 2026-01-01\nSummary.", "ref"),
        ):
            labels, errs = entries(heading, draft=False)
            self.assertEqual(labels, [("v2", "2026-01-01")], heading)
            self.assertEqual(errs, [f"missing link definition for {ref_name}"], heading)
        bilingual_errs = CHECK["check_changelog"]([
            ("en", "## [v2][] - 2026-01-01\nSummary."),
            ("zh", "## v2 - 2026-01-01\n摘要。"),
        ])
        self.assertEqual(bilingual_errs, ["en: missing link definition for v2"])
        # Monorepo @-separated PEP 440 prerelease tags trigger warning requirement, while normal @ tags do not.
        self.assertHasError(
            entries("## pkg@2.0.0rc1 - 2026-01-01\nSummary.", draft=False)[1],
            "expected a visible, nonempty WARNING immediately after the summary",
        )
        self.assertEqual(entries("## pkg@2.0.0 - 2026-01-01\nSummary.", draft=False)[1], [])
        # Body explicit reference links without definitions fail; alerts and plain brackets pass.
        for ref in ("[Full Changelog][missing]", "[missing][]"):
            errs = entries(f"## v2 - 2026-01-01\n\nSummary.\n\n{ref}", draft=False)[1]
            self.assertHasError(errs, "missing link definition for missing")
        ok = (
            "## v2 - 2026-01-01\n\nSummary.\n\n> [!NOTE]\n> Keep [plain].\n\n"
            "[Full Changelog][cmp]\n\n[cmp]: https://host/compare/v1...v2"
        )
        self.assertEqual(entries(ok, draft=False)[1], [])

    def test_changelog_highlights_h1_skip_secrets_folding_commands_and_split_categories(self):
        entries = CHECK["changelog_entries"]
        # Highlights after Added fails in level-3 CHANGELOG sections; after Breaking Changes passes.
        bad_hl = "## v1.0.0 - 2026-11-26\n\nSummary.\n\n### Added\n\n- A.\n\n### Highlights\n\n![Demo](./demo.png)"
        self.assertHasError(
            entries(bad_hl, draft=False)[1],
            "Highlights must follow the summary, alerts and any Breaking Changes",
        )
        ok_hl = (
            "## v1.0.0 - 2026-11-26\n\nSummary.\n\n### Breaking Changes\n\n1. Update CLI.\n\n"
            "### Highlights\n\n![Demo](./demo.png)"
        )
        self.assertEqual(entries(ok_hl, draft=False)[1], [])
        # Lowercase Breaking changes requires migration; second WARNING inside section fails.
        self.assertHasError(
            entries("## v1.0.0 - 2026-11-26\n\nSummary.\n\n### Breaking changes\n\n- Removed.", draft=False)[1],
            "Breaking changes needs numbered migration steps or a draft TODO",
        )
        self.assertHasError(
            entries(
                "## v1.0.0-rc.1 - 2026-11-26\n\nSummary.\n\n> [!WARNING]\n> Pre.\n\n### Fixed\n\n> [!WARNING]\n> Extra.\n\n- A.",
                draft=False,
            )[1],
            "only one WARNING alert is allowed",
        )
        # H1 after version section and skipped heading levels fail.
        self.assertHasError(
            entries("## v1.0.0 - 2026-11-26\n\nSummary.\n\n# Stray H1\n\n- Hidden.", draft=False)[1],
            "unexpected level-one heading after version section",
        )
        self.assertHasError(
            entries("## v1.0.0 - 2026-11-26\n\nSummary.\n\n#### Deep\n\n- Text.", draft=False)[1],
            "subheadings must not skip heading levels",
        )
        # Secrets and folded core sections fail.
        self.assertHasError(
            entries("## v1.0.0 - 2026-11-26\n\nSummary.\n\n```sh\nAPI_KEY=sk-live-abcdefghijklmnop\n```", draft=False)[1],
            "matches a live-secret pattern",
        )
        self.assertHasError(
            entries(
                "## v1.0.0 - 2026-11-26\n\nSummary.\n\n### Added\n\n<details><summary>All</summary>\n\n- A.\n\n</details>",
                draft=False,
            )[1],
            "Added folds core items or primary steps into <details>",
        )
        # Split Deprecated / Removed, bare URLs, shell commands, checksums, and inline-code reference protection work.
        en = (
            "## v2.0.0 - 2026-11-26\n\nSummary `[ref][missing]`.\n\n### Deprecated\n\n- Old flag. https://host/org/repo/pull/5\n\n"
            "### Removed\n\n- Legacy mode.\n\n### Installation & Upgrade\n\n```bash\n# Install\npip install pkg==2.0.0\n```\n\n`deadbeef1234`\n\n[ref]: https://host/ref"
        )
        zh = (
            "## v2.0.0 - 2026-11-26\n\n摘要 `[ref][missing]`。\n\n### 已弃用\n\n- 旧参数。 https://host/org/repo/pull/5\n\n"
            "### 已移除\n\n- 旧模式。\n\n### 安装与升级\n\n```bash\n# 安装\npip install pkg==2.0.0\n```\n\n`deadbeef1234`\n\n[ref]: https://host/ref"
        )
        self.assertEqual(CHECK["check_changelog"]([("en", en), ("zh", zh)]), [])
        diff_msg = "CHANGELOG release status, categories, item counts, references, shared links or alerts differ"
        self.assertHasError(CHECK["check_changelog"]([("en", en), ("zh", zh.replace("pull/5", "pull/6"))]), diff_msg)
        self.assertHasError(CHECK["check_changelog"]([("en", en), ("zh", zh.replace("2.0.0\n", "1.0.0\n"))]), diff_msg)
        self.assertHasError(CHECK["check_changelog"]([("en", en), ("zh", zh.replace("deadbeef1234", "000000000000"))]), diff_msg)
        self.assertHasError(
            entries("## v1.0.0 - 2026-11-26\n\nSummary {{todo: check}}.", draft=False)[1],
            "unresolved editorial TODO",
        )
        self.assertEqual(entries("## v1.0.0 - 2026-11-26\n\nSummary {{todo: check}}.", draft=True)[1], [])
        self.assertHasError(
            entries("## v1.0.0 - 2026-11-26\n\n启用：去掉注释。", draft=False)[1],
            "template instructions remain",
        )

    def test_bilingual_changelog_helper_and_error_preservation(self):
        check_bi = CHECK["check_bilingual_changelog"]
        valid = (
            "## v2.0.0 - 2026-02-01\n\nSummary.\n\n```yaml\n---\na: 1\n```\n\n"
            "---\n\n"
            "## v2.0.0 - 2026-02-01\n\n摘要。\n\n```yaml\n---\na: 1\n```"
        )
        self.assertEqual(check_bi(valid), [])
        # CRLF works in single-file bilingual changelogs.
        self.assertEqual(check_bi(valid.replace("\n", "\r\n")), [])
        # Wrong --- count still preserves residue, secret, ref, and unclosed comment errors.
        broken = (
            "<!-- OPTIONAL: remove -->\n"
            "## [v2] - 2026-02-01\n\n"
            "API_KEY=sk-proj-AbCdEf1234567890\n\n"
            "[v2]: https://host/a\n"
            "[V2]: https://host/b\n"
            "<!-- unclosed"
        )
        errs = check_bi(broken)
        self.assertHasError(
            errs,
            "unclosed HTML comment",
            "template instructions remain",
            "live-secret",
            "duplicate link definition",
            "one --- separator",
        )

    def test_orphan_headings_duplicate_categories_monorepo_prerelease_and_status(self):
        entries = CHECK["changelog_entries"]
        # Orphan ### or #### before first ## version heading fails.
        for orphan in (
            "# Changelog\n\n### Stray\n\n- A.\n\n## v1.0.0 - 2026-01-01\n\nSummary.",
            "# Changelog\n\n#### Deep Stray\n\n- A.\n\n## v1.0.0 - 2026-01-01\n\nSummary.",
            "### Only Orphan\n\n- A.",
        ):
            with self.subTest(orphan=orphan):
                errs = entries(orphan, draft=False)[1]
                self.assertHasError(errs, "before first version section")

        # Duplicate standard category headings in the same version fail; across versions pass.
        dup_same = "## v1.0.0 - 2026-01-01\n\nSummary.\n\n### Fixed\n\n- A.\n\n### Fixed\n\n- B."
        self.assertHasError(entries(dup_same, draft=False)[1], "duplicate category heading")
        dup_alias = "## v1.0.0 - 2026-01-01\n\n摘要。\n\n### 行为变更\n\n- A。\n\n### 优化与改进\n\n- B。"
        self.assertHasError(entries(dup_alias, draft=False)[1], "duplicate category heading")
        across_versions = (
            "## v1.1.0 - 2026-02-01\n\nSummary.\n\n### Fixed\n\n- B.\n\n"
            "## v1.0.0 - 2026-01-01\n\nSummary.\n\n### Fixed\n\n- A."
        )
        self.assertEqual(entries(across_versions, draft=False)[1], [])

        # Monorepo package names with dev/beta/preview do not falsely trigger prerelease; pre token does.
        for stable_pkg in (
            "@scope/dev-tools@1.2.3",
            "my-beta-pkg@1.0.0",
            "acme-preview@2.0.0",
            "@org/nightly-runner@3.1.0",
        ):
            with self.subTest(stable_pkg=stable_pkg):
                self.assertEqual(entries(f"## {stable_pkg} - 2026-02-01\n\nSummary.", draft=False)[1], [])
        for pre_ver in (
            "v2.0.0-pre.1",
            "v2.0.0-pre",
            "@scope/dev-tools@1.2.3-rc.1",
            "my-beta-pkg@2.0.0-pre.1",
        ):
            with self.subTest(pre_ver=pre_ver):
                errs = entries(f"## {pre_ver} - 2026-02-01\n\nSummary.", draft=False)[1]
                self.assertHasError(errs, "expected a visible, nonempty WARNING immediately after the summary")

        # Status labels with brackets or leading hyphens are parsed properly.
        warning = "\n\n> [!WARNING]\n> Pre-release."
        for status in ("[Pre-release]", "- Pre-release", "— [预发布]", "（预发布）"):
            with self.subTest(status=status):
                heading = f"## train-42 - 2026-02-01 {status}\n\nSummary."
                self.assertHasError(
                    entries(heading, draft=False)[1],
                    "expected a visible, nonempty WARNING immediately after the summary",
                )
                self.assertEqual(entries(heading + warning, draft=False)[1], [])
        for bad_stable in ("[Stable]", "- Stable", "— 稳定版"):
            with self.subTest(bad_stable=bad_stable):
                heading = f"## v2.0.0-rc.1 - 2026-02-01 {bad_stable}\n\nSummary.{warning}"
                errs = entries(heading, draft=False)[1]
                self.assertHasError(errs, "pre-release version has a stable label")

    def test_p2_crlf_unclosed_comment_powershell_checksums_and_migrations(self):
        entries = CHECK["changelog_entries"]
        # CRLF and unclosed HTML comment.
        self.assertEqual(entries("## v1.0.0 - 2026-02-01\r\n\r\nSummary.\r\n", draft=False)[1], [])
        self.assertHasError(
            entries("## v1.0.0 - 2026-02-01\n\nSummary.\n\n<!-- open", draft=False)[1],
            "unclosed HTML comment (line 5)",
        )
        # Normal comment mentioning optional/required does not false-positive.
        self.assertEqual(
            entries("## v1.0.0 - 2026-02-01\n\n<!-- This entry is optional; required by CI. -->\n\nSummary.", draft=False)[1],
            [],
        )
        # Multiline PowerShell continuation inside ```console is compared across languages.
        ps_en = (
            "## v1.0.0 - 2026-02-01\n\nSummary.\n\n### Installation & Upgrade\n\n```console\n"
            "PS> Invoke-WebRequest `\n  -Uri https://host/install.ps1 `\n  -OutFile install.ps1\n```"
        )
        ps_zh = (
            "## v1.0.0 - 2026-02-01\n\n摘要。\n\n### 安装与升级\n\n```console\n"
            "PS> Invoke-WebRequest `\n  -Uri https://host/install.ps1 `\n  -OutFile install.ps1\n```"
        )
        diff_msg = "CHANGELOG release status, categories, item counts, references, shared links or alerts differ"
        self.assertEqual(CHECK["check_changelog"]([("en", ps_en), ("zh", ps_zh)]), [])
        self.assertHasError(
            CHECK["check_changelog"]([("en", ps_en), ("zh", ps_zh.replace("install.ps1", "other.ps1", 2))]),
            diff_msg,
        )
        # Fenced SHA256 checksums are compared across languages.
        sha_a = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
        sha_b = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"
        cs_en = f"## v1.0.0 - 2026-02-01\n\nSummary.\n\n### Installation & Upgrade\n\n```text\n{sha_a}  app.zip\n```"
        cs_zh = f"## v1.0.0 - 2026-02-01\n\n摘要。\n\n### 安装与升级\n\n```text\n{sha_a}  app.zip\n```"
        self.assertEqual(CHECK["check_changelog"]([("en", cs_en), ("zh", cs_zh)]), [])
        self.assertHasError(
            CHECK["check_changelog"]([("en", cs_en), ("zh", cs_zh.replace(sha_a, sha_b))]),
            diff_msg,
        )
        # Multiple **Migration:** blocks + 4-space indented numbered steps.
        mig_ok = (
            "## v2.0.0 - 2026-02-01\n\nSummary.\n\n### Breaking Changes\n\n"
            "- First.\n\n  **Migration:**\n\n    1. Step A.\n\n"
            "- Second.\n\n  **Migration:**\n\n    1. Step B."
        )
        self.assertEqual(entries(mig_ok, draft=False)[1], [])
        self.assertHasError(
            entries(mig_ok.replace("    1. Step B.", "    No step."), draft=False)[1],
            "Breaking Changes needs numbered migration steps or a draft TODO",
        )

    def test_p0_1_c_locale_cli_chinese_changelog_failures(self):
        with TemporaryDirectory() as tmp:
            cases = (
                (
                    "unreleased-zh.md",
                    "## 未发布 - 2026-01-01\n\n待发布。\n",
                    (),
                    b"Unreleased cannot have a publication date",
                ),
                (
                    "breaking-zh.md",
                    "## v2.0.0 - 2026-01-01\n\n摘要。\n\n### 破坏性变更\n\n- 移除旧参数。\n",
                    (),
                    b"needs numbered migration steps or a draft TODO",
                ),
                (
                    "bilingual-zh-fail.md",
                    (
                        "## v2.0.0 - 2026-01-01\n\nSummary.\n\n---\n\n"
                        "## 未发布 - 2026-01-01\n\n待发布。\n"
                    ),
                    ("--bilingual",),
                    b"Unreleased cannot have a publication date",
                ),
            )
            for filename, content, extra_args, expected_bytes in cases:
                with self.subTest(filename=filename):
                    path = Path(tmp) / filename
                    path.write_text(content, encoding="utf-8")
                    res = subprocess.run(
                        [sys.executable, "-B", str(WRAPPER_SCRIPT), "changelog", str(path), *extra_args],
                        capture_output=True,
                        env=C_LOCALE_ENV,
                    )
                    self.assertEqual(res.returncode, 1, res.stderr.decode("utf-8", "replace"))
                    self.assertNotIn(b"UnicodeEncodeError", res.stderr)
                    self.assertNotIn(b"Traceback", res.stderr)
                    self.assertTrue(res.stdout.startswith(b"FAIL "), res.stdout)
                    self.assertIn(expected_bytes, res.stdout)

    def test_p0_4_separator_secret_bypass_same_line_comments_and_non_gluing(self):
        check_bi = CHECK["check_bilingual_changelog"]
        entries = CHECK["changelog_entries"]

        # Secret hidden inside a comment glued to the --- separator must be caught AND separator rejected.
        secret_sep = (
            "## v1.0.0 - 2026-01-01\n\nSummary.\n\n"
            "<!-- AKIA1234567890123456 -->---\n\n"
            "## v1.0.0 - 2026-01-01\n\n摘要。"
        )
        errs = check_bi(secret_sep)
        self.assertHasError(errs, "matches a live-secret pattern", "one --- separator")

        # Trailing comment or 4-space indentation on --- is not a valid bilingual separator.
        for bad_sep in ("---<!-- c -->", "    ---"):
            with self.subTest(bad_sep=bad_sep):
                doc = (
                    f"## v1.0.0 - 2026-01-01\n\nSummary.\n\n{bad_sep}\n\n"
                    "## v1.0.0 - 2026-01-01\n\n摘要。"
                )
                self.assertHasError(check_bi(doc), "one --- separator")

        # Same-line comment before heading / multiline comment closing before heading do not forge headings.
        for fake_heading in (
            "<!-- c -->## v1.0.0 - 2026-01-01\n\nSummary.",
            "<!--\nmultiline\n-->## v1.0.0 - 2026-01-01\n\nSummary.",
        ):
            with self.subTest(fake_heading=fake_heading):
                self.assertHasError(
                    entries(fake_heading, draft=False)[1],
                    "expected at least one level-two version or Unreleased heading",
                )

        # Same-line comment before fence does not open a fenced code block (neither unclosed nor extracting commands).
        fake_fence = "## v1.0.0 - 2026-01-01\n\nSummary.\n\n<!-- c -->```bash\nnot a fence"
        self.assertEqual(entries(fake_fence, draft=False)[1], [])

        # Same-line comment before WARNING alert does not satisfy pre-release warning.
        fake_alert = "## v1.0.0-rc.1 - 2026-01-01\n\nSummary.\n\n<!-- c -->> [!WARNING]\n> Fake."
        self.assertHasError(
            entries(fake_alert, draft=False)[1],
            "expected a visible, nonempty WARNING immediately after the summary",
        )

        # Inline comments do not glue adjacent tokens into hidden handles or fake issue numbers.
        en_handle = "## v1.0.0 - 2026-01-01\n\nSummary.\n\n### Contributors\n\n- Thanks a<!-- c -->@alice."
        zh_handle = "## v1.0.0 - 2026-01-01\n\n摘要。\n\n### 贡献者\n\n- 感谢 @alice。"
        self.assertEqual(CHECK["check_changelog"]([("en", en_handle), ("zh", zh_handle)]), [])

        en_issue = "## v1.0.0 - 2026-01-01\n\nSummary.\n\n### Fixed\n\n- Fixed #<!-- c -->12."
        zh_issue = "## v1.0.0 - 2026-01-01\n\n摘要。\n\n### 问题修复\n\n- 已修复。"
        self.assertEqual(CHECK["check_changelog"]([("en", en_issue), ("zh", zh_issue)]), [])

    def test_p0_5_bilingual_rejects_language_switch_and_language_title_variants(self):
        check_bi = CHECK["check_bilingual_changelog"]

        for switch_line in (
            "[English](#english) | [中文](#中文)",
            "[**English**](#english) | [中文](#中文)",
            "[English](./CHANGELOG.md) | [**中文**](./CHANGELOG-zh-CN.md)",
            "[**中文**](#中文)",
        ):
            with self.subTest(switch_line=switch_line):
                doc = (
                    f"# Changelog\n\n{switch_line}\n\n## v1.0.0 - 2026-01-01\n\nSummary.\n\n"
                    "---\n\n"
                    "# 变更日志\n\n## v1.0.0 - 2026-01-01\n\n摘要。"
                )
                self.assertHasError(check_bi(doc), "bilingual changelog must not contain a language switch line")

        # Also rejected in the Chinese half.
        zh_switch_doc = (
            "# Changelog\n\n## v1.0.0 - 2026-01-01\n\nSummary.\n\n"
            "---\n\n"
            "# 变更日志\n\n[English](#english) | [**中文**](#中文)\n\n## v1.0.0 - 2026-01-01\n\n摘要。"
        )
        self.assertHasError(check_bi(zh_switch_doc), "bilingual changelog must not contain a language switch line")

        # Two-file pair (bilingual=False) still allows the standard language switch line.
        en_pair = "# Changelog\n\n[**English**](./CHANGELOG.md) | [中文](./CHANGELOG-zh-CN.md)\n\n## v1.0.0 - 2026-01-01\n\nSummary."
        zh_pair = "# 变更日志\n\n[English](./CHANGELOG.md) | [**中文**](./CHANGELOG-zh-CN.md)\n\n## v1.0.0 - 2026-01-01\n\n摘要。"
        self.assertEqual(CHECK["check_changelog"]([("en", en_pair), ("zh", zh_pair)]), [])

        # LANGUAGE_TITLE variants (ATX and Setext) are rejected in --bilingual.
        for en_title, zh_title in (
            ("# English Version", "# 中文版"),
            ("# Chinese Version", "# 简体中文版"),
            ("English Version\n===============", "中文版\n======"),
        ):
            with self.subTest(en_title=en_title):
                doc = (
                    f"{en_title}\n\n## v1.0.0 - 2026-01-01\n\nSummary.\n\n"
                    "---\n\n"
                    f"{zh_title}\n\n## v1.0.0 - 2026-01-01\n\n摘要。"
                )
                self.assertHasError(check_bi(doc), "bilingual changelog must not use language headings")

    def test_p0_6_angle_bracket_defs_draft_todo_defs_multiline_inline_code_and_nested_refs(self):
        entries = CHECK["changelog_entries"]

        # Angle-bracket reference definition containing spaces works in heading and body.
        angle_en = (
            "## [v2.0.0] - 2026-01-01\n\nSummary.\n\n"
            "### Installation & Upgrade\n\n- [Download installer][dl]\n\n"
            "[v2.0.0]: <https://example.com/my tag>\n"
            "[dl]: <https://example.com/downloads/my app.exe>"
        )
        angle_zh = (
            "## [v2.0.0] - 2026-01-01\n\n摘要。\n\n"
            "### 安装与升级\n\n- [下载安装包][dl]\n\n"
            "[v2.0.0]: <https://example.com/my tag>\n"
            "[dl]: <https://example.com/downloads/my app.exe>"
        )
        self.assertEqual(entries(angle_en, draft=False)[1], [])
        self.assertEqual(CHECK["check_changelog"]([("en", angle_en), ("zh", angle_zh)]), [])
        self.assertHasError(
            CHECK["check_changelog"]([("en", angle_en), ("zh", angle_zh.replace("my tag", "other tag"))]),
            "shared links or alerts differ",
        )

        # --draft TODO reference definitions are not truncated at spaces and match across localized TODOs.
        todo_en = "## [v2.0.0] - 2026-01-01\n\nSummary.\n\n[v2.0.0]: {{TODO: verify tag url}}"
        todo_zh = "## [v2.0.0] - 2026-01-01\n\n摘要。\n\n[v2.0.0]: {{TODO: 核实标签链接}}"
        self.assertEqual(entries(todo_en, draft=True)[1], [])
        self.assertEqual(CHECK["check_changelog"]([("en", todo_en), ("zh", todo_zh)], draft=True), [])
        todo_non_draft = entries(todo_en, draft=False)[1]
        self.assertHasError(todo_non_draft, "unresolved editorial TODO")
        self.assertNoErrorContaining(todo_non_draft, "missing link definition")

        # Multiline inline code containing `[a]: url` is neither extracted as a definition nor corrupted.
        inline_def = "## v2.0.0 - 2026-01-01\n\nSummary `foo\n[a]: https://example.com` end."
        defs, def_errs = CHECK["link_definitions"](inline_def)
        self.assertEqual(defs, {})
        self.assertEqual(def_errs, [])
        self.assertEqual(entries(inline_def, draft=False)[1], [])
        inline_def_plus_ref = inline_def + "\n\nSee [Guide][a]."
        self.assertHasError(entries(inline_def_plus_ref, draft=False)[1], "missing link definition for a")

        # Nested linked image references preserve structure and detect missing definitions.
        nested_en = (
            "## v2.0.0 - 2026-01-01\n\nSummary.\n\n### Installation & Upgrade\n\n"
            "[![Download installer](https://example.com/btn.png)][inst]\n\n"
            "[inst]: https://example.com/downloads/app.exe"
        )
        nested_zh = (
            "## v2.0.0 - 2026-01-01\n\n摘要。\n\n### 安装与升级\n\n"
            "[![下载安装包](https://example.com/btn.png)][inst]\n\n"
            "[inst]: https://example.com/downloads/app.exe"
        )
        self.assertEqual(CHECK["check_changelog"]([("en", nested_en), ("zh", nested_zh)]), [])
        self.assertHasError(
            CHECK["check_changelog"]([("en", nested_en), ("zh", nested_zh.replace("app.exe", "other.exe"))]),
            "shared links or alerts differ",
        )
        nested_missing = (
            "## v2.0.0 - 2026-01-01\n\nSummary.\n\n"
            "[![Demo](https://example.com/a.png)][missing]"
        )
        self.assertHasError(entries(nested_missing, draft=False)[1], "missing link definition for missing")

    def test_p0_7_secret_scanner_non_false_positives_and_line_numbered_detections(self):
        entries = CHECK["changelog_entries"]

        safe_samples = (
            "- token: 用于身份验证的访问令牌，可在后台生成。",
            "- password: 数据库登录密码（默认为空，首次启动前请修改）",
            "- Endpoint: http://localhost:8080?email=alice@example.com",
            "- Anchor: http://localhost:3000#section@2",
            '```json\n{"token": "https://example.com/oauth/token"}\n```',
            '```json\n{"token": "./config/token.json", "password": "../secrets/dev.json"}\n```',
            "```powershell\n$API_KEY=$env:MY_API_TOKEN\n```",
            "```bat\nset API_KEY=%MY_API_TOKEN%\n```",
            "```powershell\nDB_URL=postgres://user:$env:DB_PASS@localhost/app\n```",
            "```yaml\nAPI_KEY: ${{secrets.API_KEY}}\n```",
            "```sh\nAPI_KEY=sk-your_api_key_here\n```",
        )
        for sample in safe_samples:
            with self.subTest(safe=sample):
                doc = f"## v1.0.0 - 2026-01-01\n\nSummary.\n\n{sample}"
                self.assertEqual(entries(doc, draft=False)[1], [])

        # Real secrets are still caught with exact line numbers.
        real_cases = (
            ("AWS_KEY=AKIA1234567890123456", "matches a live-secret pattern (line 5)"),
            ('{"token": "/AbCdEfGhIjKlMnOpQrStUvWx"}', "matches a possible secret assignment (line 5)"),
            ("API_KEY=sk-live-AbCdEf1234567890", "matches a live-secret pattern (line 5)"),
            ("postgres://admin:RealPass123@db.example.com/app", "matches a connection string with embedded credentials (line 5)"),
            ('{"token": "https://user:RealPass123@example.com/api"}', "(line 5)"),
        )
        for secret_line, expected in real_cases:
            with self.subTest(secret=secret_line):
                # Line 1: heading, 2: blank, 3: Summary., 4: blank, 5: secret_line
                doc = f"## v1.0.0 - 2026-01-01\n\nSummary.\n\n{secret_line}"
                self.assertHasError(entries(doc, draft=False)[1], expected)

    def test_p0_8_promptless_console_and_unlabeled_fences_command_parity(self):
        diff_msg = "CHANGELOG release status, categories, item counts, references, shared links or alerts differ"
        for fence_lang in ("console", "shell-session", ""):
            with self.subTest(fence_lang=fence_lang):
                en = (
                    "## v2.0.0 - 2026-01-01\n\nSummary.\n\n### Installation & Upgrade\n\n"
                    f"```{fence_lang}\nnpm i pkg@2.0.0\n```"
                )
                zh = (
                    "## v2.0.0 - 2026-01-01\n\n摘要。\n\n### 安装与升级\n\n"
                    f"```{fence_lang}\nnpm i pkg@2.0.0\n```"
                )
                self.assertEqual(CHECK["check_changelog"]([("en", en), ("zh", zh)]), [])
                self.assertHasError(
                    CHECK["check_changelog"]([("en", en), ("zh", zh.replace("2.0.0\n", "1.0.0\n"))]),
                    diff_msg,
                )

    def test_p0_9_and_p1_6_prerelease_version_headings_and_setext_headings(self):
        is_ver = CHECK["is_version_heading"]
        for title in (
            "Release v2.0.0-rc.1",
            "Version 2.0.0-beta.1",
            "版本 v2.0.0-rc.1",
            "v2.0.0rc1",
            "v2.0.0 (Stable)",
            "Release Notes v2.0.0",
            "更新日志 v2.0.0",
            "发布说明 v2.0.0",
        ):
            with self.subTest(version_title=title):
                self.assertTrue(is_ver(title), f"expected is_version_heading({title!r}) to be True")
        for non_ver in ("Breaking Changes", "Added", "Highlights", "破坏性变更"):
            with self.subTest(non_version_title=non_ver):
                self.assertFalse(is_ver(non_ver), f"expected is_version_heading({non_ver!r}) to be False")

        entries = CHECK["changelog_entries"]
        # Setext H2 version heading is recognized and enforced.
        setext_ok = "v1.0.0 - 2026-01-01\n-------------------\n\nSummary."
        labels, errs = entries(setext_ok, draft=False)
        self.assertEqual(labels, [("v1.0.0", "2026-01-01")])
        self.assertEqual(errs, [])

        # Setext H2 pre-release requires WARNING.
        setext_pre = "v2.0.0-rc.1 - 2026-01-01\n------------------------\n\nSummary."
        self.assertHasError(
            entries(setext_pre, draft=False)[1],
            "expected a visible, nonempty WARNING immediately after the summary",
        )

        # Setext stray H1 after version section is rejected.
        setext_stray_h1 = "## v1.0.0 - 2026-01-01\n\nSummary.\n\nStray H1\n========\n\nText."
        self.assertHasError(
            entries(setext_stray_h1, draft=False)[1],
            "unexpected level-one heading after version section",
        )

        # Setext duplicate H1 before first version section is rejected.
        setext_dup_h1 = "# Changelog\n\nChangelog Copy\n==============\n\n## v1.0.0 - 2026-01-01\n\nSummary."
        self.assertHasError(
            entries(setext_dup_h1, draft=False)[1],
            "duplicate level-one heading before first version section",
        )

        # Setext underline line does not create a ghost H2 heading.
        setext_underline_safe = "Changelog\n=========\n---------\n\n## v1.0.0 - 2026-01-01\n\nSummary."
        labels, errs = entries(setext_underline_safe, draft=False)
        self.assertEqual(labels, [("v1.0.0", "2026-01-01")])
        self.assertEqual(errs, [])

    def test_p1_1_unclosed_fenced_code_block_detected(self):
        entries = CHECK["changelog_entries"]
        for fence in ("```bash", "~~~yaml"):
            with self.subTest(fence=fence):
                doc = (
                    "## v2.0.0 - 2026-11-26\n\n"
                    "Summary.\n\n"
                    f"{fence}\n"
                    "echo hi\n\n"
                    "## v1.0.0 - 2026-99-99\n\n"
                    "Invalid entry after unclosed fence."
                )
                self.assertHasError(
                    entries(doc, draft=False)[1],
                    "unclosed fenced code block (line 5)",
                )

    def test_p1_7_folded_code_folded_migration_and_all_five_indented_alerts(self):
        entries = CHECK["changelog_entries"]

        # Prose-only outside <details> cannot bypass folded installation code block check.
        folded_code = (
            "## v1.0.0 - 2026-01-01\n\nSummary.\n\n### Installation & Upgrade\n\n"
            "Supports macOS and Linux.\n\n"
            "<details>\n<summary>Install</summary>\n\n```bash\npip install pkg\n```\n\n</details>"
        )
        self.assertHasError(
            entries(folded_code, draft=False)[1],
            "Installation & Upgrade folds core items or primary steps into <details>",
        )
        unfolded_code = (
            "## v1.0.0 - 2026-01-01\n\nSummary.\n\n### Installation & Upgrade\n\n"
            "```bash\npip install pkg\n```\n\n"
            "<details>\n<summary>From source</summary>\n\n```bash\npip install .\n```\n\n</details>"
        )
        self.assertEqual(entries(unfolded_code, draft=False)[1], [])

        # Migration steps hidden inside <details> do not satisfy Breaking Changes.
        folded_migration = (
            "## v2.0.0 - 2026-01-01\n\nSummary.\n\n### Breaking Changes\n\n"
            "- Flag `--format` was removed.\n\n"
            "<details>\n<summary>Migration</summary>\n\n**Migration:**\n\n1. Use `--output`.\n\n</details>"
        )
        self.assertHasError(
            entries(folded_migration, draft=False)[1],
            "Breaking Changes needs numbered migration steps or a draft TODO",
        )
        visible_migration = (
            "## v2.0.0 - 2026-01-01\n\nSummary.\n\n### Breaking Changes\n\n"
            "- Flag `--format` was removed.\n\n**Migration:**\n\n1. Use `--output`.\n\n"
            "<details>\n<summary>Extra examples</summary>\n\n- Legacy config reference.\n\n</details>"
        )
        self.assertEqual(entries(visible_migration, draft=False)[1], [])

        # All 5 GFM alert types with 0-3 leading spaces are tracked and compared across languages.
        diff_msg = "CHANGELOG release status, categories, item counts, references, shared links or alerts differ"
        for alert_type, indent in (
            ("IMPORTANT", ""),
            ("NOTE", " "),
            ("TIP", "  "),
            ("CAUTION", "   "),
        ):
            with self.subTest(alert_type=alert_type, indent=len(indent)):
                en = f"## v1.0.0 - 2026-01-01\n\nSummary.\n\n{indent}> [!{alert_type}]\n{indent}> Details."
                zh_match = f"## v1.0.0 - 2026-01-01\n\n摘要。\n\n{indent}> [!{alert_type}]\n{indent}> 详情。"
                zh_missing = "## v1.0.0 - 2026-01-01\n\n摘要。"
                self.assertEqual(CHECK["check_changelog"]([("en", en), ("zh", zh_match)]), [])
                self.assertHasError(CHECK["check_changelog"]([("en", en), ("zh", zh_missing)]), diff_msg)

        # Indented (0-3 spaces) WARNING satisfies pre-release check.
        indented_warn = "## v1.0.0-rc.1 - 2026-01-01\n\nSummary.\n\n   > [!WARNING]\n   > Pre-release testing."
        self.assertEqual(entries(indented_warn, draft=False)[1], [])

    def test_p1_9_draft_localized_todo_versions_and_todo_version_links(self):
        # Localized TODO version headings align in draft mode and fail in non-draft mode.
        en_single = "## {{TODO: version}} - {{TODO: date}}\n\nSummary."
        zh_single = "## {{TODO: 版本}} - {{TODO: 日期}}\n\n摘要。"
        self.assertEqual(CHECK["check_changelog"]([("en", en_single), ("zh", zh_single)], draft=True), [])
        self.assertHasError(
            CHECK["check_changelog"]([("en", en_single), ("zh", zh_single)], draft=False),
            "unresolved editorial TODO",
        )

        # Multiple TODO versions do not collide as duplicate entries.
        en_multi = (
            "## {{TODO: next version}} - {{TODO: next date}}\n\nSecond draft.\n\n"
            "## {{TODO: prev version}} - {{TODO: prev date}}\n\nFirst draft."
        )
        zh_multi = (
            "## {{TODO: 下一版本}} - {{TODO: 下一日期}}\n\n第二条草稿。\n\n"
            "## {{TODO: 上一版本}} - {{TODO: 上一日期}}\n\n第一条草稿。"
        )
        self.assertEqual(CHECK["changelog_entries"](en_multi, draft=True)[1], [])
        self.assertEqual(CHECK["check_changelog"]([("en", en_multi), ("zh", zh_multi)], draft=True), [])

        # Localized TODO version link URLs align in draft mode.
        en_link = "## [v2.0.0](<{{TODO: verify tag URL}}>) - 2026-01-01\n\nSummary."
        zh_link = "## [v2.0.0](<{{TODO: 核实标签链接}}>) - 2026-01-01\n\n摘要。"
        self.assertEqual(CHECK["check_changelog"]([("en", en_link), ("zh", zh_link)], draft=True), [])

        # Balanced parentheses in bare URLs are not truncated during bilingual comparison.
        en_paren = "## v2.0.0 - 2026-01-01\n\nSummary.\n\n### Installation & Upgrade\n\nhttps://example.com/v1/app_(x64).zip"
        zh_paren = "## v2.0.0 - 2026-01-01\n\n摘要。\n\n### 安装与升级\n\nhttps://example.com/v1/app_(arm64).zip"
        self.assertHasError(
            CHECK["check_changelog"]([("en", en_paren), ("zh", zh_paren)]),
            "shared links or alerts differ",
        )

    def test_p1_10_empty_subheadings_and_empty_fences_rejected(self):
        entries = CHECK["changelog_entries"]

        empty_sub = "## v1.0.0 - 2026-01-01\n\nSummary.\n\n### Added\n\n#### Empty Sub\n"
        self.assertHasError(entries(empty_sub, draft=False)[1], "Empty Sub has no visible content")

        trailing_empty_sub = (
            "## v1.0.0 - 2026-01-01\n\nSummary.\n\n### Added\n\n"
            "#### Populated\n\n- Item.\n\n#### Trailing Empty\n"
        )
        self.assertHasError(entries(trailing_empty_sub, draft=False)[1], "Trailing Empty has no visible content")

        for empty_fence in ("```\n```", "```bash\n   \n```"):
            with self.subTest(empty_fence=empty_fence):
                doc = f"## v1.0.0 - 2026-01-01\n\nSummary.\n\n### Fixed\n\n{empty_fence}\n"
                self.assertHasError(entries(doc, draft=False)[1], "Fixed has no visible content")

    def test_p1_11_semver_build_metadata_html_entities_and_url_handles(self):
        entries = CHECK["changelog_entries"]

        # SemVer build metadata (+...) is NOT treated as pre-release.
        for stable_build in ("v1.0.0+2026.dev.1", "v1.0.0+build.alpha.1"):
            with self.subTest(stable_build=stable_build):
                self.assertEqual(entries(f"## {stable_build} - 2026-01-01\n\nSummary.", draft=False)[1], [])

        # True pre-release with build metadata still requires WARNING.
        self.assertHasError(
            entries("## v1.0.0-alpha.1+2026.1 - 2026-01-01\n\nSummary.", draft=False)[1],
            "expected a visible, nonempty WARNING immediately after the summary",
        )

        # HTML numeric entity &#39; is not extracted as issue #39.
        en_entity = "## v1.0.0 - 2026-01-01\n\nSummary.\n\n### Fixed\n\n- Don&#39;t crash on startup."
        zh_entity = "## v1.0.0 - 2026-01-01\n\n摘要。\n\n### 问题修复\n\n- 启动时不再崩溃。"
        self.assertEqual(CHECK["check_changelog"]([("en", en_entity), ("zh", zh_entity)]), [])

        # @handle inside a link destination URL is not extracted as a contributor handle.
        en_url_handle = "## v1.0.0 - 2026-01-01\n\nSummary.\n\n### Contributors\n\n- [Alice](https://example.com/?u=@alice)"
        zh_url_handle = "## v1.0.0 - 2026-01-01\n\n摘要。\n\n### 贡献者\n\n- [Alice](https://example.com/alice)"
        self.assertEqual(CHECK["check_changelog"]([("en", en_url_handle), ("zh", zh_url_handle)]), [])

        # Real contributor handle mismatch is still caught.
        en_real_handle = "## v1.0.0 - 2026-01-01\n\nSummary.\n\n### Contributors\n\n- Thanks @alice."
        zh_real_handle = "## v1.0.0 - 2026-01-01\n\n摘要。\n\n### 贡献者\n\n- 感谢 @bob。"
        self.assertHasError(
            CHECK["check_changelog"]([("en", en_real_handle), ("zh", zh_real_handle)]),
            "references, shared links or alerts differ",
        )

    def test_p1_12_escaped_backticks_and_inline_code_before_optional_directive(self):
        entries = CHECK["changelog_entries"]

        # Odd-escaped backtick does not open an inline code span and cannot hide empty links or TODOs.
        escaped_link = "## v1.0.0 - 2026-01-01\n\nSummary.\n\n### Fixed\n\n- Escaped \\` and [Broken]() and \\`code\\`."
        self.assertHasError(entries(escaped_link, draft=False)[1], "empty link destination")

        escaped_todo = "## v1.0.0 - 2026-01-01\n\nEscaped \\` and {{TODO: check}} and \\`code\\`."
        self.assertHasError(entries(escaped_todo, draft=False)[1], "unresolved editorial TODO")

        # Even backslashes before backtick still open a real inline code span.
        double_escaped = "## v1.0.0 - 2026-01-01\n\nPath \\\\`[Broken]()` stays inline code."
        self.assertEqual(entries(double_escaped, draft=False)[1], [])

        # Inline code at start of line followed by OPTIONAL: is not a false-positive directive.
        inline_opt = "## v1.0.0 - 2026-01-01\n\n`--flag` OPTIONAL: enable extra output."
        self.assertEqual(entries(inline_opt, draft=False)[1], [])

    def test_p2_2_duplicate_h1_field_variants_fullwidth_parens_empty_version_link_and_line_numbers(self):
        entries = CHECK["changelog_entries"]

        # Duplicate H1 before first ## is rejected; single H1 passes.
        dup_h1 = "# Changelog\n# 变更日志\n\n## v1.0.0 - 2026-01-01\n\nSummary."
        self.assertHasError(entries(dup_h1, draft=False)[1], "duplicate level-one heading before first version section")
        self.assertEqual(entries("# Changelog\n\n## v1.0.0 - 2026-01-01\n\nSummary.", draft=False)[1], [])

        # Non-ASCII, hyphenated, and colon-less TODO fields are detected with line numbers.
        self.assertHasError(
            entries("## v1.0.0 - 2026-01-01\n\n摘要 {{项目名称}}。", draft=False)[1],
            "unresolved template field (line 3)",
        )
        self.assertHasError(
            entries("## v1.0.0 - 2026-01-01\n\nDate {{RELEASE-DATE}}.", draft=False)[1],
            "unresolved template field (line 3)",
        )
        self.assertHasError(
            entries("## v1.0.0 - 2026-01-01\n\nPending {{TODO verify}}.", draft=False)[1],
            "unresolved editorial TODO (line 3)",
        )
        self.assertEqual(entries("## v1.0.0 - 2026-01-01\n\nPending {{TODO verify}}.", draft=True)[1], [])

        # Full-width Chinese parentheses in VERSION_DATE are supported.
        zh_fullwidth = "## v2.0.0（2026-11-25）\n\n摘要。"
        labels, errs = entries(zh_fullwidth, draft=False)
        self.assertEqual(labels, [("v2.0.0", "2026-11-25")])
        self.assertEqual(errs, [])
        self.assertEqual(
            CHECK["check_changelog"]([("en", "## v2.0.0 (2026-11-25)\n\nSummary."), ("zh", zh_fullwidth)]),
            [],
        )

        # Empty inline version link reports empty link destination, NOT missing link definition.
        empty_ver_link = "## [v2.0.0]() - 2026-01-01\n\nSummary."
        errs = entries(empty_ver_link, draft=False)[1]
        self.assertHasError(errs, "empty link destination")
        self.assertNoErrorContaining(errs, "missing link definition for v2.0.0")

        # Bilingual Chinese-half unclosed comment reports full-file line number (line 9, not slice-relative line 4).
        bi_unclosed = (
            "## v1.0.0 - 2026-01-01\n"   # line 1
            "\n"                          # line 2
            "Summary.\n"                  # line 3
            "\n"                          # line 4
            "---\n"                       # line 5
            "## v1.0.0 - 2026-01-01\n"   # line 6
            "\n"                          # line 7
            "摘要。\n"                    # line 8
            "<!-- unclosed comment"       # line 9
        )
        self.assertHasError(CHECK["check_bilingual_changelog"](bi_unclosed), "unclosed HTML comment (line 9)")

        # warning_errors rejects images and tab-indented lists masquerading as the summary before WARNING.
        for bad_summary in (
            "![Banner](./banner.png)\n\n> [!WARNING]\n> Testing only.",
            "\t- Item\n\n> [!WARNING]\n> Testing only.",
        ):
            with self.subTest(bad_summary=bad_summary):
                doc = f"## v1.0.0-rc.1 - 2026-01-01\n\n{bad_summary}"
                self.assertHasError(
                    entries(doc, draft=False)[1],
                    "expected a visible, nonempty WARNING immediately after the summary",
                )

    def test_p2_3_and_empty_alt_nested_lists_escaped_shell_quotes_fullwidth_directives_and_images(self):
        entries = CHECK["changelog_entries"]
        diff_msg = "CHANGELOG release status, categories, item counts, references, shared links or alerts differ"

        # Nested list indentation parity (2 spaces vs 4 spaces) passes; differing item counts still fail.
        en_nested = "## v1.0.0 - 2026-01-01\n\nSummary.\n\n### Added\n\n- Parent.\n  - Child."
        zh_nested = "## v1.0.0 - 2026-01-01\n\n摘要。\n\n### 新增功能\n\n- 父项。\n    - 子项。"
        self.assertEqual(CHECK["check_changelog"]([("en", en_nested), ("zh", zh_nested)]), [])
        self.assertHasError(
            CHECK["check_changelog"]([("en", en_nested), ("zh", zh_nested.replace("\n    - 子项。", ""))]),
            diff_msg,
        )

        # Shell escaped quote \" inside double quotes does not truncate the command at #.
        self.assertEqual(
            CHECK["shell_commands"](['echo "5\\" # keep" # strip comment'], "bash"),
            ('echo "5\\" # keep"',),
        )
        en_quote = '## v1.0.0 - 2026-01-01\n\nSummary.\n\n### Installation & Upgrade\n\n```bash\necho "5\\" # keep" # english\n```'
        zh_quote = '## v1.0.0 - 2026-01-01\n\n摘要。\n\n### 安装与升级\n\n```bash\necho "5\\" # keep" # 中文注释\n```'
        self.assertEqual(CHECK["check_changelog"]([("en", en_quote), ("zh", zh_quote)]), [])
        self.assertHasError(
            CHECK["check_changelog"]([("en", en_quote), ("zh", zh_quote.replace("# keep", "# diff"))]),
            diff_msg,
        )

        # Full-width colon directives are caught.
        for directive in ("OPTIONAL：删除此块。", "REQUIRED：必填项。", "To enable：去掉注释。"):
            with self.subTest(directive=directive):
                doc = f"## v1.0.0 - 2026-01-01\n\n{directive}"
                self.assertHasError(entries(doc, draft=False)[1], "template instructions remain")

        # Empty inline links [Broken]() and [Broken](   ) are rejected.
        for broken_link in ("[Broken]()", "[Broken](   )"):
            with self.subTest(broken_link=broken_link):
                doc = f"## v1.0.0 - 2026-01-01\n\nSee {broken_link}."
                self.assertHasError(entries(doc, draft=False)[1], "empty link destination")

        # Multiline inline code containing standalone --- or ## does not split bilingual docs or forge headings.
        multiline_code_bi = (
            "## v1.0.0 - 2026-01-01\n\nExample `a\n---\n## Fake\nb` here.\n\n"
            "---\n\n"
            "## v1.0.0 - 2026-01-01\n\n示例 `a\n---\n## Fake\nb` 结束。"
        )
        self.assertEqual(CHECK["check_bilingual_changelog"](multiline_code_bi), [])

        # Empty image alt text (Markdown, reference image, and HTML <img>) is rejected; descriptive alt passes.
        for bad_img in (
            "![](./demo.png)",
            "![   ](./demo.png)",
            '<img src="./demo.png">',
            '<img src="./demo.png" alt="   ">',
            "![][demo]\n\n[demo]: ./demo.png",
        ):
            with self.subTest(bad_img=bad_img):
                doc = f"## v1.0.0 - 2026-01-01\n\nSummary.\n\n### Highlights\n\n{bad_img}"
                self.assertHasError(entries(doc, draft=False)[1], "image needs a descriptive alt text")

        for good_img in (
            "![Demo screenshot](./demo.png)",
            '<img src="./demo.png" alt="Demo screenshot">',
            "![Demo screenshot][demo]\n\n[demo]: ./demo.png",
        ):
            with self.subTest(good_img=good_img):
                doc = f"## v1.0.0 - 2026-01-01\n\nSummary.\n\n### Highlights\n\n{good_img}"
                self.assertEqual(entries(doc, draft=False)[1], [])

    def test_wrapper_single_namespace_and_consistency(self):
        wrapper = load_module_from_path("_changelog_wrapper_test", WRAPPER_SCRIPT)
        release_mod = load_module_from_path("_release_checker_test", RELEASE_SCRIPT)

        exported_funcs = (
            "check_changelog",
            "check_bilingual_changelog",
            "changelog_entries",
            "inspect_changelog",
            "check_release",
            "secret_errors",
            "shell_commands",
            "html_attributes",
            "template_comments",
            "main",
        )
        for name in exported_funcs:
            with self.subTest(symbol=name):
                self.assertTrue(hasattr(wrapper, name), f"wrapper missing {name}")
                self.assertTrue(hasattr(release_mod, name), f"release checker missing {name}")
                func = getattr(wrapper, name)
                underlying = getattr(func, "__wrapped__", func)
                self.assertIs(
                    underlying.__globals__,
                    wrapper.__dict__,
                    f"wrapper.{name}.__globals__ must share the wrapper module namespace",
                )

        valid = "## v1.0.0 - 2026-01-01\n\nSummary."
        invalid = "## v1.0.0 - 2026-02-30\n\nSummary.\n\n[Broken]()"
        self.assertEqual(
            wrapper.check_changelog([("en", valid)]),
            release_mod.check_changelog([("en", valid)]),
        )
        self.assertEqual(
            wrapper.check_changelog([("en", invalid)]),
            release_mod.check_changelog([("en", invalid)]),
        )
        self.assertEqual(
            wrapper.check_bilingual_changelog(valid + "\n\n---\n\n## v1.0.0 - 2026-01-01\n\n摘要。"),
            release_mod.check_bilingual_changelog(valid + "\n\n---\n\n## v1.0.0 - 2026-01-01\n\n摘要。"),
        )


class CrossScriptConsistencyContractTests(ErrorAssertMixin, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.readme = runpy.run_path(str(README_SCRIPT))
        cls.release = runpy.run_path(str(RELEASE_SCRIPT))

    def test_secret_errors_contract(self):
        safe_samples = (
            "- token: 用于身份验证的访问令牌，可在后台生成。",
            "- password: 数据库登录密码（默认为空，首次启动前请修改）",
            "http://localhost:8080?email=alice@example.com",
            "http://localhost:3000#section@2",
            '{"token": "https://example.com/oauth/token"}',
            '{"token": "./config/token.json"}',
            '{"password": "../secrets/dev.json"}',
            "API_KEY=$env:MY_API_TOKEN",
            "set API_KEY=%MY_API_TOKEN%",
            "postgres://user:$env:DB_PASS@localhost/app",
            "API_KEY=${{secrets.API_KEY}}",
            "API_KEY=sk-your_api_key_here",
            "API_KEY=sk-proj-placeholder1234567890",
        )
        for sample in safe_samples:
            with self.subTest(safe=sample):
                self.assertEqual(self.readme["secret_errors"]("English", sample), [])
                self.assertEqual(self.release["secret_errors"](sample), [])

        real_samples = (
            ("\nAWS_KEY=AKIA1234567890123456", "live-secret pattern", "(line 2)"),
            ("API_KEY=sk-live-AbCdEf1234567890", "live-secret pattern", "(line 1)"),
            ('{"token": "/AbCdEfGhIjKlMnOpQrStUvWx"}', "possible secret assignment", "(line 1)"),
            ('API_SECRET="superSecretValue123456"', "possible secret assignment", "(line 1)"),
            ("postgres://admin:RealPass123@db.example.com/app", "connection string with embedded credentials", "(line 1)"),
            ('{"token": "https://user:RealPass123@example.com/api"}', "(line 1)", "(line 1)"),
        )
        for sample, needle_a, needle_b in real_samples:
            with self.subTest(real=sample):
                readme_errs = self.readme["secret_errors"]("English", sample)
                release_errs = self.release["secret_errors"](sample)
                self.assertHasError(readme_errs, needle_a, needle_b)
                self.assertHasError(release_errs, needle_a, needle_b)

    def test_same_line_html_comment_masking_and_non_gluing_contract(self):
        # Same-line comment before heading blocks heading syntax in both checkers.
        for sample in (
            "<!-- c -->## Fake Heading\n",
            "<!--\nmulti\n-->## Fake Heading\n",
        ):
            with self.subTest(heading_sample=sample):
                readme_vis = self.readme["document_views"](sample)[1]
                release_vis = self.release["visible_markdown"](sample)
                self.assertEqual(readme_vis.count("\n"), sample.count("\n"))
                self.assertEqual(release_vis.count("\n"), sample.count("\n"))
                self.assertIn("⟦comment⟧", readme_vis)
                self.assertIn("⟦comment⟧", release_vis)
                self.assertIsNone(re.search(self.readme["SECTION_HEADING"].pattern, readme_vis, re.M))
                self.assertIsNone(self.release["HEADING"].search(release_vis))

        # Same-line comment before fence blocks fenced block parsing in both checkers.
        fence_sample = "<!-- c -->```bash\necho hi\n"
        readme_uncommented = self.readme["document_views"](fence_sample)[2]
        release_uncommented = self.release["_scan_markdown"](fence_sample, keep_comments=False)[1]
        self.assertEqual(list(self.readme["fenced_blocks"](readme_uncommented)), [])
        self.assertEqual(list(self.release["fenced_blocks"](release_uncommented)), [])

        # Same-line comment before alert blocks GFM alert parsing in both checkers.
        alert_sample = "<!-- c -->> [!WARNING]\n> Alert text\n"
        self.assertEqual(self.readme["ALERT"].findall(self.readme["document_views"](alert_sample)[1]), [])
        self.assertEqual(self.release["ALERT"].findall(self.release["visible_markdown"](alert_sample)), [])

        # Inline comment between tokens inserts a space instead of gluing tokens together.
        inline_sample = "foo<!-- c -->bar\n"
        readme_inline = self.readme["document_views"](inline_sample)[1]
        release_inline = self.release["visible_markdown"](inline_sample)
        self.assertNotIn("foobar", readme_inline)
        self.assertNotIn("foobar", release_inline)
        self.assertIn("foo bar", readme_inline)
        self.assertIn("foo bar", release_inline)

        # Standalone whole-line comment produces no sentinel on that line in either checker.
        standalone = "<!-- standalone -->\nText\n"
        self.assertNotIn("⟦comment⟧", self.readme["document_views"](standalone)[1])
        self.assertNotIn("⟦comment⟧", self.release["visible_markdown"](standalone))

    def test_unclosed_fenced_code_block_contract(self):
        with TemporaryDirectory() as tmp:
            for fence in ("```bash", "~~~yaml"):
                with self.subTest(fence=fence):
                    en_path, zh_path = write_minimal_readme_pair(
                        tmp,
                        en_body=f"{fence}\necho hi",
                        zh_body="可用。",
                    )
                    # Line 15 is the first line of en_body in write_minimal_readme_pair.
                    readme_errs = self.readme["check_pair"](en_path, zh_path, "remote")
                    self.assertHasError(readme_errs, "unclosed fenced code block (line 15)")

                    cl_doc = f"## v1.0.0 - 2026-01-01\n\nSummary.\n\n{fence}\necho hi"
                    release_errs = self.release["changelog_entries"](cl_doc, draft=False)[1]
                    self.assertHasError(release_errs, "unclosed fenced code block (line 5)")

    def test_html_tag_quote_aware_and_attribute_parsing_contract(self):
        attr_cases = (
            (
                '<img alt="Demo"src="./demo.png"width="720">',
                {"alt": "Demo", "src": "./demo.png", "width": "720"},
            ),
            (
                "<img src=https://img.shields.io/badge/CI-ok-green?style=flat alt=CI>",
                {"src": "https://img.shields.io/badge/CI-ok-green?style=flat", "alt": "CI"},
            ),
            (
                '<img src="./first.png" alt="First" src="./second.png" alt="Second">',
                {"src": "./first.png", "alt": "First"},
            ),
            (
                '<img alt="A -> B" src="./demo.png">',
                {"alt": "A -> B", "src": "./demo.png"},
            ),
            (
                """<img alt='A -> "B"' src='./demo.png'>""",
                {"alt": 'A -> "B"', "src": "./demo.png"},
            ),
        )
        for tag, expected in attr_cases:
            with self.subTest(tag=tag):
                readme_attrs = self.readme["html_attributes"](tag)
                release_attrs = self.release["html_attributes"](tag)
                self.assertEqual(readme_attrs, expected)
                self.assertEqual(release_attrs, expected)

        # End-to-end quote-aware `>` and no-space attribute scanning in both checkers.
        with TemporaryDirectory() as tmp:
            dummy_readme = Path(tmp) / "README.md"
            dummy_readme.write_text("", encoding="utf-8")
            for img_tag in (
                '<img alt="A -> B" src="./missing.png">',
                '<img alt="A -> B"src="./missing.png">',
            ):
                with self.subTest(img_tag=img_tag):
                    readme_link_errs = self.readme["link_errors"](dummy_readme, img_tag)
                    self.assertHasError(readme_link_errs, "./missing.png")
                    release_link_errs = self.release["relative_link_errors"]("English", img_tag, draft=False)
                    self.assertHasError(release_link_errs, "./missing.png")

                    # Verify alt="A -> B" is NOT truncated into an empty-alt false positive in either checker.
                    (Path(tmp) / "present.png").write_bytes(b"PNG")
                    present_tag = img_tag.replace("./missing.png", "./present.png")
                    en_path, zh_path = write_minimal_readme_pair(tmp, en_body=present_tag, zh_body=present_tag)
                    self.assertEqual(self.readme["check_pair"](en_path, zh_path, "remote"), [])
                    cl_doc = f"## v1.0.0 - 2026-01-01\n\nSummary.\n\n### Highlights\n\n{present_tag}"
                    self.assertEqual(self.release["changelog_entries"](cl_doc, draft=False)[1], [])

    def test_escaped_backticks_inline_code_optional_and_fullwidth_directive_contract(self):
        # Odd-escaped backtick does not swallow subsequent links; even-escaped backtick opens inline code.
        escaped_link = r"Escaped \` and [Broken]() and \`code\`."
        double_escaped = r"Keep \\`[Broken]()` here."
        with TemporaryDirectory() as tmp:
            dummy_readme = Path(tmp) / "README.md"
            dummy_readme.write_text("", encoding="utf-8")
            self.assertHasError(self.readme["link_errors"](dummy_readme, escaped_link), "empty link destination")
            self.assertEqual(self.readme["link_errors"](dummy_readme, double_escaped), [])
        self.assertHasError(
            self.release["changelog_entries"](f"## v1.0.0 - 2026-01-01\n\n{escaped_link}", draft=False)[1],
            "empty link destination",
        )
        self.assertEqual(
            self.release["changelog_entries"](f"## v1.0.0 - 2026-01-01\n\n{double_escaped}", draft=False)[1],
            [],
        )

        # `--flag` OPTIONAL: ... is NOT a false positive in either checker.
        with TemporaryDirectory() as tmp:
            en_path, zh_path = write_minimal_readme_pair(
                tmp,
                en_body="`--flag` OPTIONAL: enable extra output.",
                zh_body="`--flag` OPTIONAL: 启用额外输出。",
            )
            self.assertEqual(self.readme["check_pair"](en_path, zh_path, "remote"), [])
        self.assertEqual(
            self.release["changelog_entries"](
                "## v1.0.0 - 2026-01-01\n\n`--flag` OPTIONAL: enable extra output.",
                draft=False,
            )[1],
            [],
        )

        # Full-width colon directives are caught identically in both checkers.
        with TemporaryDirectory() as tmp:
            for directive in ("OPTIONAL：删除此块。", "REQUIRED：必填项。", "To enable：去掉注释。"):
                with self.subTest(directive=directive):
                    self.assertIsNotNone(self.readme["UNCOMMENTED_DIRECTIVE"].search(directive))
                    self.assertIsNotNone(self.release["UNCOMMENTED_DIRECTIVE"].search(directive))
                    en_path, zh_path = write_minimal_readme_pair(tmp, en_body=directive, zh_body="可用。")
                    self.assertHasError(
                        self.readme["check_pair"](en_path, zh_path, "remote"),
                        "uncommented template instructions",
                    )
                    self.assertHasError(
                        self.release["changelog_entries"](f"## v1.0.0 - 2026-01-01\n\n{directive}", draft=False)[1],
                        "template instructions remain",
                    )

    def test_shell_commands_escaped_quotes_and_console_contract(self):
        cases = (
            (['echo "5\\" # keep" # strip'], "bash", ['echo "5\\" # keep"']),
            (['echo "a\\\\" # strip'], "bash", ['echo "a\\\\"']),
            (["npm install pkg@2.0.0"], "console", ["npm install pkg@2.0.0"]),
            (["$ npm install pkg@2.0.0", "added 1 package"], "console", ["npm install pkg@2.0.0"]),
            (
                ["PS> Invoke-WebRequest `", "  -Uri https://example.com"],
                "console",
                ["Invoke-WebRequest `", "-Uri https://example.com"],
            ),
        )
        for lines, lang, expected in cases:
            with self.subTest(lines=lines, lang=lang):
                readme_cmds = list(self.readme["shell_commands"](lines, lang))
                release_cmds = list(self.release["shell_commands"](lines, lang))
                self.assertEqual(readme_cmds, expected)
                self.assertEqual(release_cmds, expected)

    def test_empty_inline_links_contract(self):
        with TemporaryDirectory() as tmp:
            dummy_readme = Path(tmp) / "README.md"
            dummy_readme.write_text("", encoding="utf-8")
            readme_errs = self.readme["link_errors"](dummy_readme, "See [Broken]().\n")
            self.assertHasError(readme_errs, "empty link destination")

        cl_errs = self.release["changelog_entries"]("## v1.0.0 - 2026-01-01\n\nSee [Broken]().", draft=False)[1]
        self.assertHasError(cl_errs, "empty link destination")

        rel_errs = self.release["check_release"]("Summary [Broken]().\n\n---\n\n摘要 [损坏]()。")
        self.assertHasError(rel_errs, "empty link destination")

    def test_c_locale_non_ascii_cli_failure_contract(self):
        with TemporaryDirectory() as tmp:
            # 1. check-readme.py pair failure containing non-ASCII en-dash (1–4) and Chinese text.
            en_path, zh_path = write_minimal_readme_pair(tmp)
            en_path.write_text(
                en_path.read_text(encoding="utf-8").replace(SAMPLE_BADGE, ""),
                encoding="utf-8",
            )
            zh_path.write_text(
                zh_path.read_text(encoding="utf-8").replace(SAMPLE_BADGE, ""),
                encoding="utf-8",
            )
            res_readme = subprocess.run(
                [sys.executable, "-B", str(README_SCRIPT), "pair", str(en_path), str(zh_path), "--signature", "remote"],
                capture_output=True,
                env=C_LOCALE_ENV,
            )
            self.assertEqual(res_readme.returncode, 1, res_readme.stderr.decode("utf-8", "replace"))
            self.assertNotIn(b"UnicodeEncodeError", res_readme.stderr)
            self.assertNotIn(b"Traceback", res_readme.stderr)
            self.assertTrue(res_readme.stdout.startswith(b"FAIL "), res_readme.stdout)

            # 2. check-readme.py badge with non-ASCII Chinese value must exit 0 (not swallowed as exit 2).
            res_badge = subprocess.run(
                [sys.executable, "-B", str(README_SCRIPT), "badge", "Language", "中文", "--href", "./中文.md"],
                capture_output=True,
                env=C_LOCALE_ENV,
            )
            self.assertEqual(res_badge.returncode, 0, res_badge.stderr.decode("utf-8", "replace"))
            self.assertNotIn(b"UnicodeEncodeError", res_badge.stderr)
            self.assertNotIn(b"Traceback", res_badge.stderr)

            # 3. releases/scripts/check-release-docs.py release with Chinese failure output.
            rel_file = Path(tmp) / "release-fail.md"
            rel_file.write_text(
                "Summary.\n\n## Breaking Changes\n\n1. Update.\n\n---\n\n摘要。\n\n## 破坏性变更\n\n- 移除旧接口。\n",
                encoding="utf-8",
            )
            res_rel = subprocess.run(
                [sys.executable, "-B", str(RELEASE_SCRIPT), "release", str(rel_file)],
                capture_output=True,
                env=C_LOCALE_ENV,
            )
            self.assertEqual(res_rel.returncode, 1, res_rel.stderr.decode("utf-8", "replace"))
            self.assertNotIn(b"UnicodeEncodeError", res_rel.stderr)
            self.assertNotIn(b"Traceback", res_rel.stderr)
            self.assertTrue(res_rel.stdout.startswith(b"FAIL "), res_rel.stdout)
            self.assertIn(b"needs numbered migration steps or a draft TODO", res_rel.stdout)

            # 4. changelog/scripts/check-release-docs.py changelog with Chinese failure output.
            cl_file = Path(tmp) / "changelog-fail.md"
            cl_file.write_text("## 未发布 - 2026-01-01\n\n待发布。\n", encoding="utf-8")
            res_cl = subprocess.run(
                [sys.executable, "-B", str(WRAPPER_SCRIPT), "changelog", str(cl_file)],
                capture_output=True,
                env=C_LOCALE_ENV,
            )
            self.assertEqual(res_cl.returncode, 1, res_cl.stderr.decode("utf-8", "replace"))
            self.assertNotIn(b"UnicodeEncodeError", res_cl.stderr)
            self.assertNotIn(b"Traceback", res_cl.stderr)
            self.assertTrue(res_cl.stdout.startswith(b"FAIL "), res_cl.stdout)
            self.assertIn(b"Unreleased cannot have a publication date", res_cl.stdout)


if __name__ == "__main__":
    unittest.main()
