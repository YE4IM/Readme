"""Regression checks for rendering bilingual changelog templates."""

import re
import runpy
import unittest
from pathlib import Path


TEMPLATE_DIR = Path(__file__).resolve().parents[1]
CHECK = runpy.run_path(str(TEMPLATE_DIR / "scripts" / "check-release-docs.py"))
COMMENTS = re.compile(r"<!--(.*?)-->", re.DOTALL)
PLACEHOLDERS = re.compile(r"\{\{([A-Z0-9_]+)\}\}")
SHARED_FACTS = {
    "VERSION": "v2.0.0-rc.1",
    "RELEASE_DATE": "2026-11-24",
    "BREAKING_CHANGE_AREA": "CLI",
}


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


class ChangelogTemplateTests(unittest.TestCase):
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
                self.assertTrue(blocks[0].startswith("> [!WARNING]\n"))
                self.assertTrue(blocks[1].startswith("> [!IMPORTANT]\n"))
                self.assertTrue(blocks[10].startswith("<details>\n"))
                self.assertTrue(all(block.startswith("### ") for idx, block in enumerate(blocks[2:], 2) if idx != 10))
                self.assertTrue(all(PLACEHOLDERS.search(block) for block in blocks))
                signatures.append([PLACEHOLDERS.findall(block) for block in blocks])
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
        templates = [path.read_text(encoding="utf-8") for path in sorted(TEMPLATE_DIR.glob("changelog-version*-template.md"))]
        for template in templates:
            for migration in ("1. Use the new option.", "{{TODO: Verify the replacement option.}}"):
                with self.subTest(migration=migration):
                    rendered = render_template(template, {
                        "VERSION": "v2.0.0", "RELEASE_DATE": "2026-11-26", "RELEASE_SUMMARY": "The CLI uses a new flag.",
                        "IMPORTANT_NOTE": "Review the CLI flags before upgrading.",
                        "BREAKING_CHANGE_AREA": "CLI",
                        "BREAKING_CHANGE": "Existing scripts need an update.",
                        "MIGRATION_STEPS": migration,
                    })
                    self.assertIn("> [!IMPORTANT]", rendered)
                    self.assertNotIn("[!WARNING]", rendered)
                    self.assertIn("Existing scripts need an update.", rendered)
                    self.assertIn(migration, rendered)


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
        self.assertTrue(CHECK["changelog_entries"](broken_date, draft=False)[1])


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
        self.assertTrue(any("duplicate" in error for error in errors))

    def test_linked_unreleased_must_come_first(self):
        published = "## v1 - 2026-11-25\nFix.\n"
        for name in ("Unreleased", "未发布"):
            pending = f"## [{name}](https://example.com/compare/v1...main)\nChanges.\n"
            check = CHECK["changelog_entries"]
            self.assertEqual(check(pending + published, draft=False),
                             (["Unreleased", ("v1", "2026-11-25")], []))
            self.assertIn("Unreleased must be the first CHANGELOG entry",
                          check(published + pending, draft=False)[1])

    def test_changelog_example_fields_use_the_changelog_template(self):
        sample = "## Unreleased\n\n~~~text\n{{USER_ID}}\n~~~"
        check = CHECK["changelog_entries"]
        self.assertEqual(check(sample, draft=False)[1], [])
        self.assertTrue(check(sample.replace("USER_ID", "RELEASE_DATE"), draft=True)[1])
        self.assertTrue(check(sample.replace("USER_ID", "TODO"), draft=False)[1])


    def test_bilingual_version_content(self):
        en = "## v2 (2026-01-01)\n\nChange.\n\n### Changed\n\n- Default changed. #22"
        zh = "## v2 - 2026-01-01\n\n变更。\n\n### 行为变更\n\n- 默认值调整。 #22"
        check = lambda other: CHECK["check_changelog"]([("en", en), ("zh", other)])
        self.assertEqual(check(zh), [])
        self.assertEqual(check(zh.replace("行为变更", "优化与改进")), [])
        for bad in (zh.split("###")[0], zh.split("\n")[0], zh.replace("#22", "#21"), zh + "\n- 更多"):
            self.assertTrue(check(bad))

    def test_nested_standard_category_must_use_expected_level(self):
        for name in ("Breaking Changes", "破坏性变更"):
            source = f"## v1 - 2026-01-01\nSummary.\n\n#### {name}\n\n- API removed."
            self.assertTrue(CHECK["changelog_entries"](source, draft=False)[1])
            correct = source.replace("####", "###") + "\n\n1. Replace the removed method."
            self.assertFalse(CHECK["changelog_entries"](correct, draft=False)[1])

    def test_date_order_and_formats(self):
        check = lambda text: CHECK["changelog_entries"](text, draft=False)[1]
        first = "## [v2](url) (2026-02-01)\nSummary.\n"
        older = "## v1 - 2026-01-31\nSummary.\n"
        self.assertFalse(check(first + older))
        self.assertFalse(check(first + older.replace("01-31", "02-01")))
        self.assertTrue(check(older + first))
        self.assertTrue(check(first.replace("02-01", "02-30")))
        self.assertIn("unrecognized", check(first.replace("(2026-02-01)", "on 2026-02-01"))[0])
        self.assertIn("needs a version", check(first.replace("(2026-02-01)", ""))[0])
        self.assertIn("needs a version", check(first.replace("(2026-02-01)", "(Feb 1)"))[0])

    def test_version_heading_label_after_either_date_style(self):
        entries = CHECK["changelog_entries"]
        expected = [("v2.0.0-rc.1", "2026-11-24")]
        for heading in ("## v2.0.0-rc.1 - 2026-11-24 Pre-release", "## v2.0.0-rc.1 (2026-11-24) Pre-release",
                        "## [v2.0.0-rc.1](url) (2026-11-24) Pre-release"):
            with self.subTest(heading=heading):
                labels, errors = entries(heading + "\nSummary.", draft=False)
                self.assertEqual(labels, expected)
                # The label is parsed; the only complaint is the missing pre-release warning.
                self.assertEqual(len(errors), 1, errors)
                self.assertTrue(errors[0].startswith(heading[3:]), errors)
        documents = [("en", "## v1 (2026-01-01) Stable\nSummary."), ("zh", "## v1 (2026-01-01) 稳定版\n摘要。")]
        self.assertEqual(CHECK["check_changelog"](documents), [])

    def test_explicit_prerelease_status_requires_warnings_and_bilingual_agreement(self):
        warning = "\n\n> [!WARNING]\n> Testing only."
        for date in ("- 2026-11-25", "(2026-11-25)"):
            en = f"## train-42 {date} Pre-release\n\nSummary."
            zh = f"## train-42 {date} 预发布版\n\n摘要。"
            with self.subTest(date=date):
                self.assertTrue(CHECK["check_changelog"]([("en", en)]))
                self.assertEqual(CHECK["check_changelog"]([("en", en + warning), ("zh", zh + warning)]), [])
                stable = zh.replace("预发布版", "稳定版")
                self.assertTrue(CHECK["check_changelog"]([("en", en + warning), ("zh", stable + warning)]))
                contradictory = en.replace("train-42", "v2.0.0-rc.1").replace("Pre-release", "Stable")
                self.assertTrue(CHECK["check_changelog"]([("en", contradictory + warning)]))
                pending = en.replace("2026-11-25", "{{TODO: verify publication date}}")
                self.assertTrue(CHECK["check_changelog"]([("en", pending)], draft=True))
                self.assertFalse(CHECK["check_changelog"]([("en", pending + warning)], draft=True))
                self.assertTrue(CHECK["check_changelog"]([("en", pending + warning)]))

    def test_unreleased_rejects_a_date_in_plain_and_linked_headings(self):
        for title in ("Unreleased", "未发布", "[Unreleased](https://host/compare/v1...main)"):
            self.assertEqual(CHECK["check_changelog"]([("file", f"## {title}\n\nPending.")]), [])
            for date in ("- 2026-11-25", "(2026-11-25)"):
                with self.subTest(title=title, date=date):
                    source = f"## {title} {date}\n\nPending."
                    self.assertTrue(CHECK["check_changelog"]([("file", source)]))

    def test_template_header_comments_cannot_remain(self):
        for filename in ("changelog-version-template.md", "changelog-version-zh-CN-template.md"):
            template = (TEMPLATE_DIR / filename).read_text(encoding="utf-8")
            comments = COMMENTS.findall(template)
            for comment in comments:
                with self.subTest(filename=filename, comment=comment[:40]):
                    body = f"<!--\n{comment.strip()}\n-->\n\n## v1.9.3 - 2026-11-20\nSummary."
                    self.assertIn("template instructions remain", CHECK["changelog_entries"](body, draft=False)[1])
        self.assertFalse(CHECK["changelog_entries"](
            "## v1.9.3 - 2026-11-20\n<!-- Internal note. -->\nSummary.", draft=False)[1])

    def test_reference_destinations_and_empty_referenced_version(self):
        en = "## [v2] - 2026-01-01\nSummary.\n### Fixed\n- [Patch][file]\n\n[v2]: https://host/compare/a...b\n[file]: https://host/a.zip"
        zh = en.replace("Fixed", "问题修复").replace("Patch", "修复").replace("[file]:", "[FILE]:")
        check = lambda text: CHECK["check_changelog"]([("en", en), ("zh", text)])
        self.assertFalse(check(zh))
        for bad in (zh.replace("a.zip", "b.zip"), zh.replace("/a...b", "/a...c"), zh.replace("[v2]:", "[unused]:"),
                    zh + "\n[V2]: https://host/other"):
            self.assertTrue(check(bad))
        empty = "## [v2] - 2026-01-01\n\n[v2]: https://host/v2"
        self.assertTrue(CHECK["check_changelog"]([("en", empty)]))

    def test_cli_single_pair_and_combined(self):
        import subprocess
        import sys
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as tmp:
            en, zh, combined = [Path(tmp) / name for name in ("en.md", "zh.md", "both.md")]
            source = "## v2 - 2026-02-01\n\nSummary.\n\n~~~md\n---\n~~~"
            en.write_text(source, encoding="utf-8")
            zh.write_text(source.replace("Summary.", "摘要。"), encoding="utf-8")
            combined.write_text(
                en.read_text(encoding="utf-8") + "\n\n---\n\n" + zh.read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            def run(*args):
                return subprocess.run(
                    [sys.executable, "-B", str(TEMPLATE_DIR / "scripts/check-release-docs.py"),
                     "changelog", *args],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                )
            for args in ((en,), (en, zh), (combined, "--bilingual")):
                result = run(*args)
                self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
            combined.write_text(
                en.read_text(encoding="utf-8") + "\n---\n" + zh.read_text(encoding="utf-8").replace("v2", "v3"),
                encoding="utf-8",
            )
            self.assertNotEqual(run(combined, "--bilingual").returncode, 0)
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
            self.assertNotEqual(run(combined, "--bilingual").returncode, 0)
            # Missing or extra --- separators and language headings fail with exit code 1 and FAIL prefix.
            for invalid in (
                en.read_text(encoding="utf-8"),
                en.read_text(encoding="utf-8") + "\n---\n" + zh.read_text(encoding="utf-8") + "\n---\nExtra.",
                "# English\n\n" + en.read_text(encoding="utf-8") + "\n---\n# 中文\n\n" + zh.read_text(encoding="utf-8"),
            ):
                combined.write_text(invalid, encoding="utf-8")
                res = run(combined, "--bilingual")
                self.assertEqual(res.returncode, 1)
                self.assertTrue(res.stdout.startswith("FAIL "), res.stdout)
            # --bilingual with a second file fails argument validation BEFORE reading nonexistent files.
            mutual = run(Path(tmp) / "nonexistent-en.md", Path(tmp) / "nonexistent-zh.md", "--bilingual")
            self.assertEqual(mutual.returncode, 2)
            self.assertIn("--bilingual accepts a single file", mutual.stderr)

    def test_utf8_bom_and_zh_template_comments_and_prose_optional(self):
        # UTF-8 BOM does not hide the first version heading.
        self.assertEqual(CHECK["changelog_entries"]("\ufeff## v1.0.0 - 2026-11-26\n\nSummary.", draft=False)[1], [])
        # Normal prose starting with "Optional:" is allowed, while Chinese template comments are loaded.
        self.assertEqual(
            CHECK["changelog_entries"]("## v1.0.0 - 2026-11-26\n\nOptional: run cleanup.", draft=False)[1],
            [],
        )
        zh_comments = CHECK["template_comments"]("changelog/changelog-version-zh-CN-template.md")
        self.assertTrue(zh_comments)
        # Ensure inspect_changelog uses both English and Chinese template comment sets.
        self.assertIn(
            "template instructions remain",
            CHECK["changelog_entries"](
                f"<!-- {next(iter(zh_comments))} -->\n\n## v1.0.0 - 2026-11-26\n\n摘要。",
                draft=False,
            )[1],
        )

    def test_draft_todo_date_empty_body_and_body_reference_links(self):
        entries = CHECK["changelog_entries"]
        # Empty draft version with TODO date must still report missing visible content.
        self.assertIn(
            "v2.0.0 - {{TODO: verify publication date}} has no visible content",
            entries("## v2.0.0 - {{TODO: verify publication date}}\n", draft=True)[1],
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
        self.assertTrue(entries("## pkg@2.0.0rc1 - 2026-01-01\nSummary.", draft=False)[1])
        self.assertEqual(entries("## pkg@2.0.0 - 2026-01-01\nSummary.", draft=False)[1], [])
        # Body explicit reference links without definitions fail; alerts and plain brackets pass.
        for ref in ("[Full Changelog][missing]", "[missing][]"):
            errs = entries(f"## v2 - 2026-01-01\n\nSummary.\n\n{ref}", draft=False)[1]
            self.assertIn("missing link definition for missing", errs)
        ok = (
            "## v2 - 2026-01-01\n\nSummary.\n\n> [!NOTE]\n> Keep [plain].\n\n"
            "[Full Changelog][cmp]\n\n[cmp]: https://host/compare/v1...v2"
        )
        self.assertEqual(entries(ok, draft=False)[1], [])

    def test_changelog_highlights_h1_skip_secrets_folding_commands_and_split_categories(self):
        entries = CHECK["changelog_entries"]
        # Highlights after Added fails in level-3 CHANGELOG sections; after Breaking Changes passes.
        bad_hl = "## v1.0.0 - 2026-11-26\n\nSummary.\n\n### Added\n\n- A.\n\n### Highlights\n\n![Demo](./demo.png)"
        self.assertTrue(entries(bad_hl, draft=False)[1])
        ok_hl = (
            "## v1.0.0 - 2026-11-26\n\nSummary.\n\n### Breaking Changes\n\n1. Update CLI.\n\n"
            "### Highlights\n\n![Demo](./demo.png)"
        )
        self.assertEqual(entries(ok_hl, draft=False)[1], [])
        # Lowercase Breaking changes requires migration; second WARNING inside section fails.
        self.assertTrue(entries("## v1.0.0 - 2026-11-26\n\nSummary.\n\n### Breaking changes\n\n- Removed.", draft=False)[1])
        self.assertTrue(entries(
            "## v1.0.0-rc.1 - 2026-11-26\n\nSummary.\n\n> [!WARNING]\n> Pre.\n\n### Fixed\n\n> [!WARNING]\n> Extra.\n\n- A.",
            draft=False,
        )[1])
        # H1 after version section and skipped heading levels fail.
        self.assertTrue(entries("## v1.0.0 - 2026-11-26\n\nSummary.\n\n# Stray H1\n\n- Hidden.", draft=False)[1])
        self.assertTrue(entries("## v1.0.0 - 2026-11-26\n\nSummary.\n\n#### Deep\n\n- Text.", draft=False)[1])
        # Secrets and folded core sections fail.
        self.assertTrue(entries("## v1.0.0 - 2026-11-26\n\nSummary.\n\n```sh\nAPI_KEY=sk-live-abcdefghijklmnop\n```", draft=False)[1])
        self.assertTrue(entries(
            "## v1.0.0 - 2026-11-26\n\nSummary.\n\n### Added\n\n<details><summary>All</summary>\n\n- A.\n\n</details>",
            draft=False,
        )[1])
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
        self.assertTrue(CHECK["check_changelog"]([("en", en), ("zh", zh.replace("pull/5", "pull/6"))]))
        self.assertTrue(CHECK["check_changelog"]([("en", en), ("zh", zh.replace("2.0.0\n", "1.0.0\n"))]))
        self.assertTrue(CHECK["check_changelog"]([("en", en), ("zh", zh.replace("deadbeef1234", "000000000000"))]))
        self.assertTrue(entries("## v1.0.0 - 2026-11-26\n\nSummary {{todo: check}}.", draft=False)[1])
        self.assertEqual(entries("## v1.0.0 - 2026-11-26\n\nSummary {{todo: check}}.", draft=True)[1], [])
        self.assertTrue(entries("## v1.0.0 - 2026-11-26\n\n启用：去掉注释。", draft=False)[1])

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
        self.assertTrue(any("unclosed HTML comment" in err for err in errs), errs)
        self.assertTrue(any("template instructions remain" in err for err in errs), errs)
        self.assertTrue(any("live-secret" in err for err in errs), errs)
        self.assertTrue(any("duplicate link definition" in err for err in errs), errs)
        self.assertTrue(any("one --- separator" in err for err in errs), errs)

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
                self.assertTrue(any("before first version section" in err for err in errs), errs)

        # Duplicate standard category headings in the same version fail; across versions pass.
        dup_same = "## v1.0.0 - 2026-01-01\n\nSummary.\n\n### Fixed\n\n- A.\n\n### Fixed\n\n- B."
        self.assertTrue(any("duplicate category heading" in err for err in entries(dup_same, draft=False)[1]))
        dup_alias = "## v1.0.0 - 2026-01-01\n\n摘要。\n\n### 行为变更\n\n- A。\n\n### 优化与改进\n\n- B。"
        self.assertTrue(any("duplicate category heading" in err for err in entries(dup_alias, draft=False)[1]))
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
                self.assertTrue(any("WARNING" in err for err in errs), errs)

        # Status labels with brackets or leading hyphens are parsed properly.
        warning = "\n\n> [!WARNING]\n> Pre-release."
        for status in ("[Pre-release]", "- Pre-release", "— [预发布]", "（预发布）"):
            with self.subTest(status=status):
                heading = f"## train-42 - 2026-02-01 {status}\n\nSummary."
                self.assertTrue(entries(heading, draft=False)[1])
                self.assertEqual(entries(heading + warning, draft=False)[1], [])
        for bad_stable in ("[Stable]", "- Stable", "— 稳定版"):
            with self.subTest(bad_stable=bad_stable):
                heading = f"## v2.0.0-rc.1 - 2026-02-01 {bad_stable}\n\nSummary.{warning}"
                errs = entries(heading, draft=False)[1]
                self.assertTrue(any("stable label" in err for err in errs), errs)

    def test_p2_crlf_unclosed_comment_powershell_checksums_and_migrations(self):
        entries = CHECK["changelog_entries"]
        # CRLF and unclosed HTML comment.
        self.assertEqual(entries("## v1.0.0 - 2026-02-01\r\n\r\nSummary.\r\n", draft=False)[1], [])
        self.assertTrue(
            any("unclosed HTML comment" in err for err in entries("## v1.0.0 - 2026-02-01\n\nSummary.\n\n<!-- open", draft=False)[1])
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
        self.assertEqual(CHECK["check_changelog"]([("en", ps_en), ("zh", ps_zh)]), [])
        self.assertTrue(CHECK["check_changelog"]([("en", ps_en), ("zh", ps_zh.replace("install.ps1", "other.ps1", 2))]))
        # Fenced SHA256 checksums are compared across languages.
        sha_a = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
        sha_b = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"
        cs_en = f"## v1.0.0 - 2026-02-01\n\nSummary.\n\n### Installation & Upgrade\n\n```text\n{sha_a}  app.zip\n```"
        cs_zh = f"## v1.0.0 - 2026-02-01\n\n摘要。\n\n### 安装与升级\n\n```text\n{sha_a}  app.zip\n```"
        self.assertEqual(CHECK["check_changelog"]([("en", cs_en), ("zh", cs_zh)]), [])
        self.assertTrue(CHECK["check_changelog"]([("en", cs_en), ("zh", cs_zh.replace(sha_a, sha_b))]))
        # Multiple **Migration:** blocks + 4-space indented numbered steps.
        mig_ok = (
            "## v2.0.0 - 2026-02-01\n\nSummary.\n\n### Breaking Changes\n\n"
            "- First.\n\n  **Migration:**\n\n    1. Step A.\n\n"
            "- Second.\n\n  **Migration:**\n\n    1. Step B."
        )
        self.assertEqual(entries(mig_ok, draft=False)[1], [])
        self.assertTrue(entries(mig_ok.replace("    1. Step B.", "    No step."), draft=False)[1])


if __name__ == "__main__":
    unittest.main()
