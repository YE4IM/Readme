"""Regression checks for rendering bilingual release templates."""

import os
import re
import runpy
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


TEMPLATE_DIR = Path(__file__).resolve().parents[1]
CHECK = runpy.run_path(str(TEMPLATE_DIR / "scripts" / "check-release-docs.py"))
COMMENTS = re.compile(r"<!--(.*?)-->", re.DOTALL)
PLACEHOLDERS = re.compile(r"\{\{([A-Z0-9_]+)\}\}")
TEMPLATE = (TEMPLATE_DIR / "release-template.md").read_text(encoding="utf-8")
SHARED_FACTS = {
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


class ReleaseTemplateTests(unittest.TestCase):
    def assert_has_error(self, errors, expected, msg=None):
        self.assertTrue(
            any(expected in err for err in errors),
            msg or f"expected error containing {expected!r}, got {errors!r}",
        )

    def assert_example(self, name, english, chinese, *, prerelease=False):
        halves = [
            render_template(template, facts)
            for template, facts in zip(TEMPLATE.split("\n---\n"), (english, chinese))
        ]
        rendered = "\n\n---\n\n".join(halves)
        sample = (TEMPLATE_DIR / "examples" / f"{name}.md").read_text(encoding="utf-8")
        self.assertEqual(rendered, sample.strip())
        self.assertEqual(CHECK["check_release"](sample, prerelease=prerelease), [])
        if prerelease:
            self.assertIn("[!WARNING]", rendered)
        else:
            self.assertNotIn("[!WARNING]", rendered)
        self.assertNotIn("{{", rendered)
        self.assertNotIn("<!--", rendered)

    def test_prerelease_example_renders_warning_and_passes_prerelease_check(self):
        compare = "https://example.com/example/compare/v1.9.3...v2.0.0-rc.1"
        self.assert_example(
            "prerelease",
            {
                "RELEASE_SUMMARY": "The CLI introduces a new output flag.",
                "IMPORTANT_WARNING": "This pre-release is for testing and feedback. Avoid production use.",
                "BREAKING_CHANGE_AREA": "CLI",
                "BREAKING_CHANGE": "Scripts using the removed output flag must switch flags.",
                "MIGRATION_STEPS": "1. Replace `--format` with `--output` in scripts that select JSON output.",
                "COMPARE_URL": compare,
            },
            {
                "RELEASE_SUMMARY": "CLI 引入新的输出参数。",
                "IMPORTANT_WARNING": "本预发布版用于测试与反馈，不建议在生产环境使用。",
                "BREAKING_CHANGE_AREA": "CLI",
                "BREAKING_CHANGE": "使用已移除输出参数的脚本需要更换参数。",
                "MIGRATION_STEPS": "1. 在选择 JSON 输出的脚本中，将 `--format` 替换为 `--output`。",
                "COMPARE_URL": compare,
            },
            prerelease=True,
        )
        sample = (TEMPLATE_DIR / "examples" / "prerelease.md").read_text(encoding="utf-8")
        without_warning = re.sub(r"> \[!WARNING\]\n> [^\n]+\n\n", "", sample)
        errors = CHECK["check_release"](without_warning, prerelease=True)
        self.assertEqual(len(errors), 2)
        self.assert_has_error(errors, "English: expected a visible, nonempty WARNING")
        self.assert_has_error(errors, "Chinese: expected a visible, nonempty WARNING")

    def test_stable_patch_only_enables_fixed_and_real_compare(self):
        compare = "https://example.com/example/compare/v1.9.3...v1.9.4"
        self.assert_example(
            "patch",
            {"RELEASE_SUMMARY": "CSV exports now finish when a row contains an empty field.",
             "FIXED_1": "Keep empty fields in the exported row without stopping the export.",
             "COMPARE_URL": compare},
            {"RELEASE_SUMMARY": "行内存在空字段时，CSV 导出现在也能完成。",
             "FIXED_1": "导出保留行内空字段，并继续处理剩余数据。",
             "COMPARE_URL": compare},
        )

    def test_initial_release_uses_visible_download_steps_without_compare(self):
        download = "https://example.com/example/releases/v1.9.3/example-installer"
        self.assert_example(
            "initial",
            {"RELEASE_SUMMARY": "The first desktop release opens CSV files for preview.",
             "ADDED_1": "Preview local CSV files in a desktop window.",
             "INSTALLATION_INSTRUCTIONS": (
                 f"1. [Download the desktop installer]({download}).\n"
                 "2. Open the installer and follow the prompts."
             )},
            {"RELEASE_SUMMARY": "首个桌面版本支持打开并预览 CSV 文件。",
             "ADDED_1": "在桌面窗口中预览本地 CSV 文件。",
             "INSTALLATION_INSTRUCTIONS": (
                 f"1. [下载桌面安装包]({download})。\n"
                 "2. 打开安装包并按提示安装。"
             )},
        )
        text = (TEMPLATE_DIR / "examples" / "initial.md").read_text(encoding="utf-8")
        self.assertNotIn("/compare/", text)
        self.assertNotIn("<details>", text)
        self.assertNotIn("```", text)

    def test_prerelease_warning_and_migration_precede_release_screenshot(self):
        english_release, chinese_release = TEMPLATE.split("\n---\n")
        for language, template, heading, summary, warning, change, steps in (
            (
                "en", english_release, "Breaking Changes",
                "The CLI now uses the new output flag.",
                "This pre-release is for testing and feedback. Avoid production use.",
                "Scripts using `--format` must switch flags.",
                ("Rename `--format` to `--output`.", "Run `example --output json`."),
            ),
            (
                "zh-CN", chinese_release, "破坏性变更",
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
                screenshot = "https://example.com/example/blob/v2.0.0-rc.1/docs/output-preview.png"
                facts.update(DEMO_ALT_TEXT=summary, DEMO_IMAGE_PATH_OR_URL=screenshot)
                rendered = render_template(template, facts)
                expected = [
                    summary,
                    f"> [!WARNING]\n> {warning}",
                    f"## {heading}",
                    change,
                    f"1. {steps[0]}",
                    f"2. {steps[1]}",
                ]
                expected.append(f"![{summary}]({screenshot})")
                positions = [rendered.index(item) for item in expected]
                self.assertEqual(positions, sorted(positions))
                headings = re.findall(r"^#{2,3} .+$", rendered, re.MULTILINE)
                highlight = "## Highlights" if language == "en" else "## 亮点展示"
                expected_headings = [f"## {heading}", highlight]
                self.assertEqual(headings, expected_headings)
                self.assertLess(rendered.index(f"## {heading}"), rendered.index(highlight))
                for residue in ("<!--", "{{", "OPTIONAL:", "[!IMPORTANT]"):
                    self.assertNotIn(residue, rendered)

    def test_stable_alert_single_step_and_pending_migration(self):
        en_template, zh_template = TEMPLATE.split("\n---\n")
        for is_todo, en_migration, zh_migration in (
            (False, "1. Use the new option.", "1. 改用新参数。"),
            (True, "{{TODO: Verify the replacement option.}}", "{{TODO: 核实替代参数。}}"),
        ):
            with self.subTest(is_todo=is_todo):
                en_rendered = render_template(en_template, {
                    "RELEASE_SUMMARY": "The CLI uses a new flag.",
                    "IMPORTANT_NOTE": "Review the CLI flags before upgrading.",
                    "BREAKING_CHANGE_AREA": "CLI",
                    "BREAKING_CHANGE": "Existing scripts need an update.",
                    "MIGRATION_STEPS": en_migration,
                })
                zh_rendered = render_template(zh_template, {
                    "RELEASE_SUMMARY": "CLI 改用新的参数。",
                    "IMPORTANT_NOTE": "升级前请先核对 CLI 参数。",
                    "BREAKING_CHANGE_AREA": "CLI",
                    "BREAKING_CHANGE": "既有脚本需要同步更新。",
                    "MIGRATION_STEPS": zh_migration,
                })
                for rendered, migration in ((en_rendered, en_migration), (zh_rendered, zh_migration)):
                    self.assertIn("> [!IMPORTANT]", rendered)
                    self.assertNotIn("[!WARNING]", rendered)
                    self.assertIn(migration, rendered)
                combined = en_rendered + "\n\n---\n\n" + zh_rendered
                if is_todo:
                    self.assertEqual(CHECK["check_release"](combined, draft=True), [])
                    errors = CHECK["check_release"](combined, draft=False)
                    self.assert_has_error(errors, "unresolved editorial TODO")
                    self.assert_has_error(errors, "needs numbered migration steps or a draft TODO")
                else:
                    self.assertEqual(CHECK["check_release"](combined, draft=False), [])

    def test_stable_release_uses_stable_baseline_and_keeps_rc_migration(self):
        sample = (TEMPLATE_DIR / "examples" / "stable-after-rc.md").read_text(encoding="utf-8")
        halves = sample.split("\n---\n")
        self.assertEqual(len(halves), 2)
        for half in halves:
            self.assertIn("/compare/v1.9.3...v2.0.0)", half)
            self.assertNotIn("/compare/v1.9.4...v2.0.0)", half)
            self.assertNotIn("/compare/v2.0.0-rc.1...v2.0.0)", half)
            self.assertIn("1. ", half)
            self.assertIn("--format", half)
            self.assertIn("--output", half)
        self.assertEqual(CHECK["check_release"](sample), [])
        without_migration = re.sub(r"(?m)^1\. .*$", "", sample)
        mig_errors = CHECK["check_release"](without_migration)
        self.assertEqual(len(mig_errors), 2)
        self.assert_has_error(mig_errors, "English: Breaking Changes needs numbered migration steps")
        self.assert_has_error(mig_errors, "Chinese: 破坏性变更 needs numbered migration steps")
        pre_errors = CHECK["check_release"](sample, prerelease=True)
        self.assert_has_error(pre_errors, "English: expected a visible, nonempty WARNING")
        self.assert_has_error(pre_errors, "Chinese: expected a visible, nonempty WARNING")

    def test_equivalent_links_guidance_preserves_the_language_switch_rule(self):
        guide = (TEMPLATE_DIR / "release-agent-instructions.md").read_text(encoding="utf-8")
        rule = next(line for line in guide.splitlines() if "等价地址" in line)
        self.assertNotIn("语言切换", rule)
        self.assertIn("本页锚点", rule)
        self.assertIn("本地化文档", rule)

    def test_wrong_heading_levels_cannot_hide_missing_migration(self):
        sample = (TEMPLATE_DIR / "examples" / "stable-after-rc.md").read_text(encoding="utf-8")
        invalid = re.sub(r"(?m)^1\. .*$", "", sample.replace("## ", "### "))
        errors = CHECK["check_release"](invalid)
        for language in ("English", "Chinese"):
            self.assertIn(f"{language} release sections must use level-two headings", errors)

    def test_code_examples_allow_literal_fields_and_check_editorial_fields(self):
        check = CHECK["check_release"]
        for example in ("`{{USER_ID}}`", "```text\n{{USER_ID}}\n```"):
            half = "Summary.\n\n" + example
            body = half + "\n\n---\n\n" + half
            self.assertEqual(check(body), [])
            self.assert_has_error(
                check(body.replace("USER_ID", "ADDED_1"), draft=True),
                "unresolved template field",
            )
            todo = body.replace("USER_ID", "TODO: verify")
            self.assert_has_error(check(todo), "unresolved editorial TODO")
            self.assertEqual(check(todo, draft=True), [])
        self.assert_has_error(
            check("Summary {{USER_ID}}\n\n---\n\n摘要"),
            "unresolved template field (line 1)",
        )

    def test_visible_warning_immediately_follows_summary(self):
        check = CHECK["check_release"]
        warning = "> [!WARNING]\n> Testing only."
        for block in (warning, "<!--\n" + warning + "\n-->", "> [!WARNING]\n>", "## Added\n\n- Item\n\n" + warning,
                      "```md\n" + warning + "\n```", "```sh\necho ok\n```\n\n" + warning):
            half = "Summary.\n\n" + block
            errors = check(half + "\n---\n" + half, prerelease=True)
            if block == warning:
                self.assertEqual(errors, [], block)
            else:
                self.assert_has_error(errors, "WARNING", block)

    def test_inline_literals_and_chinese_issue_boundaries(self):
        en = "Fixed `<!--` handling.\n\n## Fixed\n\n- Fix #12 in parser."
        zh = "改进行内标记解析。\n\n## 问题修复\n\n- 修复#12中的问题。"
        check = CHECK["check_release"]
        self.assertEqual(check(en + "\n---\n" + zh), [])
        self.assert_has_error(
            check(en + "\n---\n" + zh.replace("#12", "#13")),
            "English and Chinese release categories, item counts, references, shared links or alerts differ",
        )
        self.assertEqual(check(en.replace("#12", "team/repo#12") + "\n---\n" + zh.replace("#12", "team/repo#12")), [])

    def test_bilingual_categories_counts_references_and_assets(self):
        en = "Fixed export.\n\n## Fixed\n\n- Export. #12\n\n## Installation & Upgrade\n\n1. [Download](https://host/v1/tool.zip)"
        zh = "修复导出。\n\n## 问题修复\n\n- 导出。 #12\n\n## 安装与升级\n\n1. [下载](https://host/v1/tool.zip)"
        check = lambda chinese: CHECK["check_release"](en + "\n---\n" + chinese)
        self.assertEqual(check(zh), [])
        for bad in (zh.replace("问题修复", "新增功能"), zh.replace("#12", "#39"),
                    zh.replace("#12", "#12\n- 其他"), zh.replace("/v1/", "/v2/")):
            self.assert_has_error(
                check(bad),
                "English and Chinese release categories, item counts, references, shared links or alerts differ",
                bad,
            )
        en += "\n\n[Migration](https://host/docs/en/guide)"
        self.assertEqual(check(zh + "\n\n[迁移](https://host/docs/zh/guide)"), [])

    def test_highlights_follow_breaking_changes_when_both_are_present(self):
        def release(order):
            parts = []
            for summary, highlights, breaking in (("Summary.", "Highlights", "Breaking Changes"),
                                                  ("摘要。", "亮点展示", "破坏性变更")):
                fixed = "Fixed" if highlights == "Highlights" else "问题修复"
                blocks = {"highlight": f"## {highlights}\n\n![CLI](https://host/demo.png)",
                          "breaking": f"## {breaking}\n\n1. Update the flag.",
                          "fixed": f"## {fixed}\n\n- CLI."}
                parts.append("\n\n".join([summary] + [blocks[key] for key in order]))
            return CHECK["check_release"]("\n\n---\n\n".join(parts))

        self.assertEqual(release(["highlight"]), [])
        self.assertEqual(release(["breaking", "highlight"]), [])
        self.assert_has_error(
            release(["highlight", "breaking"]),
            "Breaking Changes must precede Highlights and other categories",
        )
        self.assert_has_error(
            release(["fixed", "highlight"]),
            "Highlights must follow the summary, alerts and any Breaking Changes",
        )
        self.assertEqual(release(["breaking", "highlight", "fixed"]), [])

    def test_localized_install_guides_and_extensionless_downloads(self):
        def check(en_url, zh_url, labels):
            en = f"Summary.\n\n## Installation & Upgrade\n\n1. [{labels[0]}]({en_url})."
            zh = f"摘要。\n\n## 安装与升级\n\n1. [{labels[1]}]({zh_url})。"
            return CHECK["check_release"](en + "\n\n---\n\n" + zh)

        guides = ("Installation guide", "安装指南")
        self.assertEqual(check("https://host/en/install", "https://host/zh/install", guides), [])
        self.assertEqual(check("https://host/en/install", "https://host/zh/install", ("Install", "安装")), [])
        self.assertEqual(check("https://host/docs/en/install", "https://host/docs/zh/install", ("Download", "下载")), [])
        installer = "https://host/releases/v2/example-installer"
        self.assert_has_error(
            check(installer, installer.replace("/v2/", "/v1/"), ("Linux", "Linux")),
            "shared links or alerts differ",
        )
        for url in ("https://host/releases/v2/example-installer", "https://host/v2/cli", "https://host/v2/app.zip"):
            with self.subTest(url=url):
                labels = ("Download", "下载")
                self.assertEqual(check(url, url, labels), [])
                self.assert_has_error(
                    check(url, url.replace("/v2/", "/v1/"), labels),
                    "shared links or alerts differ",
                )

    def test_highlight_image_must_match_on_both_sides(self):
        en = "Shipped.\n\n## Highlights\n\n![Demo](https://host/demo.png)\n\n## Fixed\n\n- Export."
        zh = "已发布。\n\n## 亮点展示\n\n![演示](https://host/demo.png)\n\n## 问题修复\n\n- 导出。"
        check = CHECK["check_release"]
        self.assertEqual(check(en + "\n---\n" + zh), [])
        empty_img_errors = check(en + "\n---\n" + zh.replace("https://host/demo.png", ""))
        self.assert_has_error(empty_img_errors, "empty link destination")
        self.assert_has_error(empty_img_errors, "shared links or alerts differ")
        self.assert_has_error(
            check(en + "\n---\n" + "已发布。\n\n## 问题修复\n\n- 导出。"),
            "shared links or alerts differ",
        )

    def test_version_heading_accepts_a_label_after_either_date_style(self):
        entries = CHECK["changelog_entries"]
        expected = ([("v2.0.0", "2026-11-26")], [])
        for heading in ("## v2.0.0 - 2026-11-26 Stable", "## v2.0.0 (2026-11-26) Stable",
                        "## v2.0.0 (2026-11-26)", "## v2.0.0 - 2026-11-26"):
            with self.subTest(heading=heading):
                self.assertEqual(entries(heading + "\nSummary.", draft=False), expected)
        self.assertIn("invalid calendar date",
                      entries("## v2.0.0 (2026-02-30) Stable\nSummary.", draft=False)[1][0])

    def test_note_alerts_are_compared_between_languages(self):
        check = CHECK["check_release"]
        note = "Summary.\n\n> [!NOTE]\n> Read this first.\n\n## Fixed\n\n- Export."
        plain = "摘要。\n\n## 问题修复\n\n- 导出。"
        self.assert_has_error(check(note + "\n---\n" + plain), "shared links or alerts differ")
        both = note + "\n---\n" + "摘要。\n\n> [!NOTE]\n> 请先阅读。\n\n## 问题修复\n\n- 导出。"
        self.assertEqual(check(both), [])
        entries = CHECK["changelog_entries"]
        changelog = "## v2 - 2026-11-26\nSummary.\n\n### Fixed\n\n- Export."
        with_note = changelog.replace("Summary.", "Summary.\n\n> [!NOTE]\n> Read this first.")
        self.assertEqual(entries(with_note, draft=False), entries(changelog, draft=False))
        self.assert_has_error(
            CHECK["check_changelog"]([("en", with_note), ("zh", changelog)]),
            "shared links or alerts differ",
        )

    def test_contributor_handles_must_match(self):
        en = "Summary.\n\n## Contributors\n\nThanks to @alice and @bob for contributing to this release."
        zh = "摘要。\n\n## 贡献者\n\n感谢 @alice、@bob 对本版本的贡献。"
        check = lambda other: CHECK["check_release"](en + "\n---\n" + other)
        self.assertEqual(check(zh), [])
        self.assertEqual(check(zh.replace("@alice", "@Alice")), [])
        self.assert_has_error(check(zh.replace("@bob", "@bob、@carol")), "references, shared links or alerts differ")
        self.assert_has_error(check(zh.replace("、@bob", "")), "references, shared links or alerts differ")
        with_mail = en.replace("@alice and @bob", "@alice, @bob (dev@example.com)")
        with_mail_zh = zh.replace("@alice、@bob", "@alice、@bob（dev@example.com）")
        self.assertEqual(CHECK["check_release"](with_mail + "\n---\n" + with_mail_zh), [])
        entry = "## v2 - 2026-11-26\nSummary.\n\n### Contributors\n\nThanks to @alice for contributing to this release."
        self.assert_has_error(
            CHECK["check_changelog"]([("en", entry), ("zh", entry.replace("@alice", "@alice and @bob"))]),
            "references, shared links or alerts differ",
        )

    def test_template_instruction_comments_cannot_remain(self):
        check = CHECK["check_release"]
        template = (TEMPLATE_DIR / "release-template.md").read_text(encoding="utf-8")
        comments = COMMENTS.findall(template)
        # The header comments carry no OPTIONAL marker; the verbatim match must still catch them.
        headers = [comment for comment in comments if not comment.strip().startswith(("OPTIONAL:", "<!--"))]
        self.assertGreaterEqual(len(headers), 4)
        body = "Summary.\n\n---\n\n摘要。"
        for comment in comments:
            with self.subTest(comment=comment[:40]):
                self.assert_has_error(
                    check(f"<!--{comment}-->\n\n{body}"),
                    "template instructions remain (line 1)",
                )
        for comment in headers:
            with self.subTest(rewrapped=comment[:40]):
                rewrapped = "<!--\n  " + comment.strip().replace("\n", " \n") + "  \n-->\n\n"
                self.assert_has_error(
                    check(rewrapped + body),
                    "template instructions remain (line 1)",
                )
        self.assertEqual(check("Summary.\n\n<!-- Internal note: reviewed on 2026-11-26. -->\n\n---\n\n摘要。"), [])

    def test_issue_references_ignore_quoted_hex_colors(self):
        en = "Fixed.\n\n## Fixed\n\n- Use fill=\"#333\" for the icon."
        zh = "修复。\n\n## 问题修复\n\n- 图标使用 fill=\"#333\"。"
        check = lambda other: CHECK["check_release"](en + "\n---\n" + other)
        self.assertEqual(check(zh), [])
        self.assertEqual(check(zh.replace("fill=\"#333\"", "fill=#333")), [])
        self.assertEqual(check(zh.replace("fill=\"#333\"", "深灰色")), [])
        self.assertEqual(check("修复。\n\n## 问题修复\n\n- 标题里的 ##333 不是事项编号。"), [])
        self.assert_has_error(
            check("修复。\n\n## 问题修复\n\n- 修复 #12。"),
            "references, shared links or alerts differ",
        )

    def test_residue_and_parsing_edge_cases(self):
        check = CHECK["check_release"]
        # Prose "Optional:" and code-block/inline comments do not trigger residue errors.
        prose_opt = (
            "Summary.\n\n## Installation & Upgrade\n\nOptional: restart the daemon.\n\n"
            "## Added\n\n- Support `<!-- OPTIONAL: custom -->`.\n\n```html\n<!-- required -->\n```\n\n"
            "---\n\n摘要。\n\n## 安装与升级\n\n可选：重启服务。\n\n"
            "## 新增功能\n\n- 支持 `<!-- OPTIONAL: custom -->`。\n\n```html\n<!-- required -->\n```"
        )
        self.assertEqual(check(prose_opt), [])
        # Uncommented uppercase OPTIONAL: in prose is still caught with line number.
        self.assert_has_error(
            check("Summary.\n\nOPTIONAL: Added.\n\n---\n\n摘要。"),
            "template instructions remain (line 3)",
        )
        # Inline triple-backtick span at start of line does not swallow the separator.
        inline_bt = (
            "Summary.\n\n## Added\n\n```foo``` is supported.\n\n---\n\n"
            "摘要。\n\n## 新增功能\n\n支持 ```foo```。"
        )
        self.assertEqual(check(inline_bt), [])
        # UTF-8 BOM at file start does not break release parsing.
        self.assertEqual(check("\ufeffSummary.\n\n---\n\n摘要。"), [])
        # **Migration**: (colon outside bold) still requires numbered steps after it.
        bad_migration = (
            "Summary.\n\n## Breaking Changes\n\n1. **CLI**: Flag removed.\n\n**Migration**:\n\n"
            "---\n\n摘要。\n\n## 破坏性变更\n\n1. **CLI**：移除参数。\n\n**迁移步骤**："
        )
        errors = check(bad_migration)
        self.assertEqual(len(errors), 2)
        self.assert_has_error(errors, "English: Breaking Changes needs numbered migration steps")
        self.assert_has_error(errors, "Chinese: 破坏性变更 needs numbered migration steps")

    def test_release_subsection_hierarchy(self):
        check = CHECK["check_release"]
        valid = (
            "Summary.\n\n## Installation & Upgrade\n\n### macOS\n\n- `brew install tool`\n\n"
            "### Linux\n\n- `apt install tool`\n\n---\n\n"
            "摘要。\n\n## 安装与升级\n\n### macOS\n\n- `brew install tool`\n\n"
            "### Linux\n\n- `apt install tool`"
        )
        self.assertEqual(check(valid), [])
        # Bilingual subheading mismatch fails.
        self.assert_has_error(
            check(valid.replace("\n\n### Linux\n\n- `apt install tool`", "", 1)),
            "categories, item counts, references, shared links or alerts differ",
        )
        # H1 heading, orphan H3 before H2, and demoted standard category all fail.
        for bad in (
            "# Title\n\n" + valid,
            "Summary.\n\n### Notes\n\n- Note.\n\n## Added\n\n- Feature.\n\n---\n\n摘要。\n\n### 说明\n\n- 说明。\n\n## 新增功能\n\n- 功能。",
            "Summary.\n\n## Added\n\n### Breaking Changes\n\n- Removed.\n\n---\n\n摘要。\n\n## 新增功能\n\n### 破坏性变更\n\n- 移除。",
        ):
            self.assertIn("English release sections must use level-two headings", check(bad))
        # Skipping H2 to H4 fails.
        skipped = valid.replace("### macOS", "#### macOS", 1)
        self.assertIn("English release subheadings must not skip heading levels", check(skipped))

    def test_issue_inline_code_and_extended_assets_and_prerelease_patterns(self):
        check = CHECK["check_release"]
        # Inline code #333 is ignored, while real #12 is still compared.
        code_en = "Summary.\n\n## Fixed\n\n- Set `color: #333` in theme. #12"
        code_zh = "摘要。\n\n## 问题修复\n\n- 修复主题颜色。 #12"
        self.assertEqual(check(code_en + "\n---\n" + code_zh), [])
        self.assert_has_error(
            check(code_en + "\n---\n" + code_zh.replace("#12", "#13")),
            "references, shared links or alerts differ",
        )
        # Extended asset extensions (.appimage, .sha512) are compared across languages.
        asset_en = "Summary.\n\n## Installation & Upgrade\n\n1. [AppImage](https://host/v1/app.AppImage) ([SHA512](https://host/v1/app.sha512))"
        asset_zh = "摘要。\n\n## 安装与升级\n\n1. [AppImage](https://host/v1/app.AppImage)（[SHA512](https://host/v1/app.sha512)）"
        self.assertEqual(check(asset_en + "\n---\n" + asset_zh), [])
        self.assert_has_error(
            check(asset_en + "\n---\n" + asset_zh.replace("app.AppImage", "app-other.AppImage")),
            "shared links or alerts differ",
        )
        self.assert_has_error(
            check(asset_en + "\n---\n" + asset_zh.replace("app.sha512", "other.sha512")),
            "shared links or alerts differ",
        )
        # PEP 440 and SemVer prerelease identifiers trigger warning requirement; non-prerelease suffixes do not.
        entries = CHECK["changelog_entries"]
        for ver in ("2.0.0rc1", "v2.0.0a1", "v2.0.0b2", "v2.0.0-preview.1", "v2.0.0-dev",
                    "pkg@2.0.0rc1", "core@v2.0.0a1", "@scope/pkg@2.0.0b2"):
            self.assert_has_error(
                entries(f"## {ver} - 2026-11-26\nSummary.", draft=False)[1],
                "expected a visible, nonempty WARNING",
                ver,
            )
        for ver in ("v2.0.0-basic", "v1.0.0-g1a2", "pkg@2.0.0", "core@v1.0.0-basic"):
            self.assertEqual(entries(f"## {ver} - 2026-11-26\nSummary.", draft=False)[1], [], ver)

    def test_body_undefined_reference_links(self):
        check = CHECK["check_release"]
        for ref in ("[Full Changelog][missing]", "[missing][]"):
            body = f"Summary.\n\n{ref}\n\n---\n\n摘要。"
            self.assertIn("missing link definition for missing", check(body))
        valid = (
            "Summary.\n\n> [!NOTE]\n> Keep reading [plain].\n\n"
            "`[code][missing]`\n\n~~~md\n[also][missing]\n~~~\n\n"
            "[Full Changelog][cmp] and [cmp][]\n\n---\n\n摘要。\n\n> [!NOTE]\n> 说明。\n\n"
            "[完整变更日志][cmp] 与 [cmp][]\n\n[cmp]: https://host/compare/v1...v2"
        )
        self.assertEqual(check(valid), [])

    def test_version_heading_guard_anchors_highlights_and_relative_links(self):
        check = CHECK["check_release"]
        # Legitimate numbered or bitness subheadings are allowed; real version headings fail.
        subheadings = (
            "Summary.\n\n## Installation & Upgrade\n\n### 64-bit Windows\n\n1. Run installer.\n\n### 1. Upgrade\n\n- Keep config.\n\n"
            "---\n\n"
            "摘要。\n\n## 安装与升级\n\n### 64-bit Windows\n\n1. 运行安装包。\n\n### 1. 升级\n\n- 保留配置。"
        )
        self.assertEqual(check(subheadings), [])
        for bad_heading in ("## Release v2.0.0", "## Version 2.0.0", "## [v2.0.0](https://host/tag/v2.0.0)"):
            with self.subTest(bad_heading=bad_heading):
                bad = f"Summary.\n\n{bad_heading}\n\n- Item.\n\n---\n\n摘要。\n\n{bad_heading}\n\n- 条目。"
                self.assertIn("English release notes contain a language or version heading", check(bad))
        # In-page numeric anchors do not act as issue refs, while prose (#12) still matches.
        self.assertEqual(check("Summary [step](#1).\n\n---\n\n摘要 [步骤](#步骤1)。"), [])
        self.assert_has_error(
            check("Fixed (#12).\n\n---\n\n已修复 (#13)。"),
            "references, shared links or alerts differ",
        )
        # Highlights mixing Markdown image and HTML img for the same asset URL do not double count.
        mixed = (
            "Summary.\n\n## Highlights\n\n![Demo](https://host/releases/download/v1/demo.png)\n\n"
            "---\n\n"
            "摘要。\n\n## 亮点展示\n\n<img src=\"https://host/releases/download/v1/demo.png\" alt=\"演示\">"
        )
        self.assertEqual(check(mixed), [])
        # Relative links and images are forbidden in Release Notes.
        for bad_link in ("[Guide](./docs/guide.md)", "![Demo](./assets/demo.png)", "![Demo](demo.png)", "<img src=\"/a.png\" alt=\"a\">"):
            with self.subTest(bad_link=bad_link):
                self.assert_has_error(
                    check(f"Summary.\n\n{bad_link}\n\n---\n\n摘要。\n\n{bad_link}"),
                    "must not use relative link or image paths",
                    bad_link,
                )

    def test_secrets_folding_commands_checksums_alerts_and_split_categories(self):
        check = CHECK["check_release"]
        # Secrets and connection string credentials are rejected (including prefixed vars and username-less URLs).
        for secret, expected_err in (
            ("API_KEY=sk-live-abcdefghijklmnop", "matches a live-secret pattern"),
            ("OPENAI_API_KEY=actualSecretValue12345", "matches a possible secret assignment"),
            ("DB_PASSWORD=superSecretDbPass99", "matches a possible secret assignment"),
            ("STRIPE_SECRET_KEY=sk_live_abcdefghijklmnop", "matches a live-secret pattern"),
            ("postgres://admin:SuperSecretPass99@db.example.com/app", "connection string with embedded credentials"),
            ("redis://:RealSecret123@redis.example.com:6379", "connection string with embedded credentials"),
            ("ASIA1234567890ABCDEF", "matches a live-secret pattern"),
            ("glpat-abcdefghijklmnopqrst", "matches a live-secret pattern"),
            ("npm_1234567890123456789012345678901234", "matches a live-secret pattern"),
            (
                "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.dozjgNryP4J3jVmNHl0w5N_XgL0n3I9PlFUP0THsR8U",
                "matches a live-secret pattern",
            ),
        ):
            with self.subTest(secret=secret):
                errors = check(f"Summary.\n\n```sh\n{secret}\n```\n\n---\n\n摘要。\n\n```sh\n{secret}\n```")
                self.assert_has_error(errors, expected_err, secret)
                self.assert_has_error(errors, "(line 4)", secret)
        for safe in ("API_KEY=YOUR_OPENAI_API_KEY", "api_key=your_api_key", "API_KEY=xxxxxxxxxxxx"):
            with self.subTest(safe=safe):
                self.assertEqual(check(f"Summary.\n\n```sh\n{safe}\n```\n\n---\n\n摘要。\n\n```sh\n{safe}\n```"), [])
        # Folding core categories or all install steps into <details> fails, while secondary assets <details> passes.
        folded_added = (
            "Summary.\n\n## Added\n\n<details><summary>All</summary>\n\n- Item.\n\n</details>\n\n"
            "---\n\n摘要。\n\n## 新增功能\n\n<details><summary>全部</summary>\n\n- 条目。\n\n</details>"
        )
        self.assert_has_error(check(folded_added), "folds core items or primary steps into <details>")
        folded_install = (
            "Summary.\n\n## Installation & Upgrade\n\n1. [Installer](https://host/app.exe)\n\n"
            "<details>\n<summary>SHA256</summary>\n\n| File | SHA256 |\n|---|---|\n| app.exe | `deadbeef1234` |\n\n</details>\n\n"
            "---\n\n"
            "摘要。\n\n## 安装与升级\n\n1. [安装包](https://host/app.exe)\n\n"
            "<details>\n<summary>校验和</summary>\n\n| 文件 | SHA256 |\n|---|---|\n| app.exe | `deadbeef1234` |\n\n</details>"
        )
        self.assertEqual(check(folded_install), [])
        self.assert_has_error(
            check(folded_install.replace("deadbeef1234", "000000000000", 1)),
            "shared links or alerts differ",
        )
        # Shell command and language mismatch fail, while localized comments pass.
        cmd_en = "Summary.\n\n## Installation & Upgrade\n\n```bash\n# Install\nnpm i pkg@2.0.0\n```"
        cmd_zh = "摘要。\n\n## 安装与升级\n\n```bash\n# 安装\nnpm i pkg@2.0.0\n```"
        self.assertEqual(check(cmd_en + "\n---\n" + cmd_zh), [])
        self.assert_has_error(
            check(cmd_en + "\n---\n" + cmd_zh.replace("2.0.0", "1.0.0")),
            "shared links or alerts differ",
        )
        self.assert_has_error(
            check(cmd_en + "\n---\n" + cmd_zh.replace("bash", "powershell")),
            "shared links or alerts differ",
        )
        # Lowercase Breaking changes (with Chinese side having valid migration so English case-insensitivity is truly tested).
        lowercase_errors = check(
            "Summary.\n\n## Breaking changes\n\n- Removed flag.\n\n---\n\n"
            "摘要。\n\n## 破坏性变更\n\n- 移除参数。\n\n**迁移步骤：**\n\n1. 替换为新参数。"
        )
        self.assert_has_error(
            lowercase_errors,
            "English: Breaking changes needs numbered migration steps or a draft TODO",
        )
        self.assertFalse(
            any("Chinese: 破坏性变更 needs numbered migration steps" in err for err in lowercase_errors),
            lowercase_errors,
        )
        # Second WARNING, list-only opening, directives, split Deprecated/Removed, bare URLs.
        second_warning_errors = check(
            "Summary.\n\n> [!WARNING]\n> Pre.\n\n## Fixed\n\n> [!WARNING]\n> Extra.\n\n- A.\n\n"
            "---\n\n摘要。\n\n> [!WARNING]\n> 预。\n\n## 问题修复\n\n> [!WARNING]\n> 多余。\n\n- A。",
            prerelease=True,
        )
        self.assert_has_error(second_warning_errors, "only one WARNING alert is allowed")
        self.assertIn("English release notes must begin with a summary", check("- Fixed bug.\n\n---\n\n- 修复问题。"))
        for residue, expected in (
            ("REQUIRED: Title.", "template instructions remain (line 1)"),
            ("To enable: strip.", "template instructions remain (line 1)"),
            ("启用：去掉。", "template instructions remain (line 1)"),
            ("Summary {{version}}.", "unresolved template field (line 1)"),
        ):
            self.assert_has_error(check(f"{residue}\n\n---\n\n摘要。"), expected, residue)
        self.assert_has_error(check("Summary `{{todo: verify}}`.\n\n---\n\n摘要。"), "unresolved editorial TODO (line 1)")
        self.assertEqual(check("Summary `{{todo: verify}}`.\n\n---\n\n摘要。", draft=True), [])
        split = (
            "Summary.\n\n## Deprecated\n\n- Old flag. https://host/org/repo/pull/10\n\n## Removed\n\n- Legacy mode.\n\n"
            "---\n\n摘要。\n\n## 已弃用\n\n- 旧参数。 https://host/org/repo/pull/10\n\n## 已移除\n\n- 旧模式。"
        )
        self.assertEqual(check(split), [])
        self.assert_has_error(
            check(split.replace("pull/10", "pull/11", 1)),
            "shared links or alerts differ",
        )
        # Reference syntax in inline code is not expanded.
        self.assertEqual(check("Summary `[foo][missing]`.\n\n---\n\n摘要 `[foo][missing]`。\n\n[foo]: https://host/foo"), [])

    def test_release_template_en_zh_optional_blocks_and_placeholders_match(self):
        halves = TEMPLATE.split("\n---\n")
        self.assertEqual(len(halves), 2)
        en_half, zh_half = halves
        self.assertEqual(PLACEHOLDERS.findall(en_half), PLACEHOLDERS.findall(zh_half))

        def block_signatures(half):
            sigs = []
            for comment in COMMENTS.findall(half):
                if not comment.strip().startswith("OPTIONAL:"):
                    continue
                body = comment.partition("\n\n")[2]
                headings = [
                    (len(m[1]), CHECK["canonical_category"](m[2]))
                    for m in CHECK["HEADING"].finditer(body)
                ]
                alerts = CHECK["ALERT"].findall(body)
                details = (
                    len(re.findall(r"<details\b", body, re.I)),
                    len(re.findall(r"</details\s*>", body, re.I)),
                    len(re.findall(r"<summary\b", body, re.I)),
                )
                sigs.append((PLACEHOLDERS.findall(body), headings, alerts, details))
            return sigs

        en_sigs = block_signatures(en_half)
        zh_sigs = block_signatures(zh_half)
        self.assertGreaterEqual(len(en_sigs), 10)
        self.assertEqual(en_sigs, zh_sigs)
        self.assertTrue(any(alerts == ["WARNING"] for _, _, alerts, _ in en_sigs))
        self.assertTrue(any(alerts == ["IMPORTANT"] for _, _, alerts, _ in en_sigs))
        self.assertTrue(any(details == (1, 1, 1) for _, _, _, details in en_sigs))

    def test_release_cli_smoke(self):
        script = TEMPLATE_DIR / "scripts" / "check-release-docs.py"
        prerelease_example = TEMPLATE_DIR / "examples" / "prerelease.md"
        patch_example = TEMPLATE_DIR / "examples" / "patch.md"

        def run_cli(*args, env=None, text=True):
            kwargs = {"capture_output": True, "env": env}
            if text:
                kwargs.update(text=True, encoding="utf-8")
            return subprocess.run([sys.executable, str(script), "release", *args], **kwargs)

        ok = run_cli(str(patch_example))
        self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)
        self.assertEqual(ok.stdout.strip(), "OK")

        pre_ok = run_cli(str(prerelease_example), "--prerelease")
        self.assertEqual(pre_ok.returncode, 0, pre_ok.stdout + pre_ok.stderr)

        pre_fail = run_cli(str(patch_example), "--prerelease")
        self.assertEqual(pre_fail.returncode, 1)
        self.assertIn("FAIL English: expected a visible, nonempty WARNING", pre_fail.stdout)

        with tempfile.TemporaryDirectory() as tmp:
            draft_path = Path(tmp) / "draft.md"
            draft_path.write_text(
                "Summary {{TODO: verify}}.\n\n---\n\n摘要 {{TODO: 核实}}。\n",
                encoding="utf-8",
            )
            draft_fail = run_cli(str(draft_path))
            self.assertEqual(draft_fail.returncode, 1)
            self.assertIn("unresolved editorial TODO", draft_fail.stdout)
            self.assertEqual(run_cli(str(draft_path), "--draft").returncode, 0)

            missing = run_cli(str(Path(tmp) / "missing.md"))
            self.assertEqual(missing.returncode, 1)
            self.assertIn("FAIL", missing.stdout)

            # Non-UTF-8 file fails cleanly with FAIL prefix and exit code 1.
            non_utf8 = Path(tmp) / "non-utf8.md"
            non_utf8.write_bytes(b"\xff\xfe\x00\x80invalid utf-8")
            bad_enc = run_cli(str(non_utf8))
            self.assertEqual(bad_enc.returncode, 1)
            self.assertTrue(bad_enc.stdout.startswith("FAIL "), bad_enc.stdout)
            self.assertEqual(bad_enc.stderr, "")

            # Chinese failure output in explicit UTF-8 mode and C locale (P0-1).
            zh_fail_path = Path(tmp) / "zh-fail.md"
            zh_fail_path.write_text(
                "Summary.\n\n## Breaking Changes\n\n1. Update `--output`.\n\n---\n\n"
                "摘要。\n\n## 破坏性变更\n\n- 缺少迁移步骤。\n",
                encoding="utf-8",
            )
            utf8_env = dict(os.environ)
            utf8_env["PYTHONUTF8"] = "1"
            zh_res = run_cli(str(zh_fail_path), env=utf8_env)
            self.assertEqual(zh_res.returncode, 1)
            self.assertIn("FAIL Chinese: 破坏性变更 needs numbered migration steps", zh_res.stdout)

            c_env = dict(os.environ)
            c_env.update({
                "LC_ALL": "C",
                "LANG": "C",
                "PYTHONUTF8": "0",
                "PYTHONCOERCECLOCALE": "0",
            })
            c_res = run_cli(str(zh_fail_path), env=c_env, text=False)
            self.assertEqual(c_res.returncode, 1, c_res.stdout + c_res.stderr)
            self.assertEqual(c_res.stderr, b"")
            self.assertIn(b"FAIL Chinese:", c_res.stdout)
            self.assertIn(b"needs numbered migration steps", c_res.stdout)

    def test_secret_detection_p0_1_parity(self):
        check = CHECK["check_release"]
        for secret, expected in (
            ("sk_live_AbCdEf1234567890", "live-secret"),
            ("sk_test_AbCdEf1234567890", "live-secret"),
            ("sk-proj-AbCdEf1234567890", "live-secret"),
            ("sk-ant-api03-AbCdEf1234567890", "live-secret"),
            ("sk-AbCdEf1234567890GhIj", "live-secret"),
            ('API_KEY="p@ss!w0rd#1234"', "possible secret assignment"),
            ('{"api_key": "r3al$ecret!9999"}', "possible secret assignment"),
            ("API_KEY=realSecret12345.", "possible secret assignment"),
            ("postgres://user:RealPass99!@db.example.com/app", "connection string"),
            ('{"token": "/wJalrXUtnFEMI/K7MDENG/bPxRfiCY"}', "possible secret assignment"),
        ):
            with self.subTest(secret=secret):
                body = f"Summary.\n\n```text\n{secret}\n```\n\n---\n\n摘要。\n\n```text\n{secret}\n```"
                errors = check(body)
                self.assert_has_error(errors, expected, secret)
                self.assert_has_error(errors, "(line 4)", secret)
        for safe in (
            "sk-live-placeholder12345678",
            "sk_test_xxxxxxxxxxxxxxxx",
            "sk-hyphen-identifier-name-here",
            "API_KEY=YOUR_API_KEY_1",
            "postgres://user:example_pass@db.example.com/app",
            "postgres://user:placeholder_pwd@db.example.com/app",
            "API_KEY=https://example.com/docs/auth",
            "API_KEY=./config/key.txt",
            "token: authentication",
            "- token: 用于身份验证的访问令牌，可在后台生成。",
            "- password: 数据库登录密码（默认为空，首次启动前请修改）",
            "http://localhost:8080?email=alice@example.com",
            "http://localhost:3000#section@2",
            '{"token": "https://example.com/oauth/token"}',
            '{"token": "./config/token.json"}',
            '{"token": "../config/token.json"}',
            "API_KEY=$env:MY_API_TOKEN",
            "set API_KEY=%MY_API_TOKEN%",
            "postgres://user:$env:DB_PASS@localhost/app",
            "API_KEY=${{secrets.API_KEY}}",
            "API_KEY=sk-your_api_key_here",
            "token=short123456。",
            "token=http://localhost:8080?email=alice@example.com",
        ):
            with self.subTest(safe=safe):
                body = f"Summary.\n\n```text\n{safe}\n```\n\n---\n\n摘要。\n\n```text\n{safe}\n```"
                self.assertEqual(check(body), [], safe)

    def test_separator_inside_fence_and_indented_fences_and_fenced_checksums(self):
        check = CHECK["check_release"]
        # --- inside a fenced block must not disable fenced command or folded checks.
        with_fence_hr = (
            "Summary.\n\n## Installation & Upgrade\n\n"
            "```yaml\n---\nkey: value\n```\n\n"
            "```bash\nnpm i pkg@2.0.0\n```\n\n"
            "---\n\n"
            "摘要。\n\n## 安装与升级\n\n"
            "```yaml\n---\nkey: value\n```\n\n"
            "```bash\nnpm i pkg@2.0.0\n```"
        )
        self.assertEqual(check(with_fence_hr), [])
        self.assert_has_error(
            check(with_fence_hr.replace("pkg@2.0.0", "pkg@1.0.0", 1)),
            "shared links or alerts differ",
        )
        folded_with_hr = (
            "Summary.\n\n## Added\n\n<details><summary>Items</summary>\n\n"
            "```yaml\n---\na: 1\n```\n\n</details>\n\n"
            "---\n\n"
            "摘要。\n\n## 新增功能\n\n<details><summary>条目</summary>\n\n"
            "```yaml\n---\na: 1\n```\n\n</details>"
        )
        self.assert_has_error(check(folded_with_hr), "folds core items")

        # 4-space list-indented fences hide --- and comment directives inside examples.
        indented_fence = (
            "Summary.\n\n## Added\n\n- Example:\n\n"
            "    ```md\n    ---\n    <!-- OPTIONAL: demo -->\n    ```\n\n"
            "---\n\n"
            "摘要。\n\n## 新增功能\n\n- 示例：\n\n"
            "    ```md\n    ---\n    <!-- OPTIONAL: demo -->\n    ```"
        )
        self.assertEqual(check(indented_fence), [])

        # SHA256 checksums inside fenced blocks are compared across EN and ZH.
        sha_a = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
        sha_b = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"
        fenced_sha = (
            "Summary.\n\n## Installation & Upgrade\n\n1. [Download](https://host/v1/app.zip)\n\n"
            f"<details><summary>SHA256</summary>\n\n```text\n{sha_a}  app.zip\n```\n\n</details>\n\n"
            "---\n\n"
            "摘要。\n\n## 安装与升级\n\n1. [下载](https://host/v1/app.zip)\n\n"
            f"<details><summary>校验和</summary>\n\n```text\n{sha_a}  app.zip\n```\n\n</details>"
        )
        self.assertEqual(check(fenced_sha), [])
        self.assert_has_error(
            check(fenced_sha.replace(sha_a, sha_b, 1)),
            "shared links or alerts differ",
        )

    def test_urls_html_openings_and_linked_language_headings(self):
        check = CHECK["check_release"]
        # Balanced parens in Markdown URLs.
        paren_url = "https://host/releases/download/v1.0/app_(x64).zip"
        paren_doc = (
            f"Summary.\n\n## Installation & Upgrade\n\n1. [Windows]({paren_url})\n\n"
            f"---\n\n摘要。\n\n## 安装与升级\n\n1. [Windows]({paren_url})"
        )
        self.assertEqual(check(paren_doc), [])
        self.assert_has_error(
            check(paren_doc.replace("app_(x64).zip", "app_(arm64).zip", 1)),
            "shared links or alerts differ",
        )
        self.assert_has_error(
            check("Summary.\n\n[Win](app_(x64).zip)\n\n---\n\n摘要。\n\n[Win](app_(x64).zip)"),
            "must not use relative link or image paths",
        )

        # <a href> asset/shared links are extracted in section_facts.
        html_a = (
            'Summary.\n\n## Installation & Upgrade\n\n<a href="https://host/releases/download/v1/app.zip">Download</a>\n\n'
            '---\n\n摘要。\n\n## 安装与升级\n\n<a href="https://host/releases/download/v1/app.zip">下载</a>'
        )
        self.assertEqual(check(html_a), [])
        self.assert_has_error(
            check(html_a.replace("v1/app.zip", "v2/app.zip", 1)),
            "shared links or alerts differ",
        )

        # Unquoted HTML attrs and <video> src/poster are checked for relative paths.
        for bad_html in (
            "<img src=assets/demo.png alt=demo>",
            "<a href=docs/guide.md>Guide</a>",
            '<video src="demo.mp4" poster="https://host/thumb.png"></video>',
            '<video src="https://host/demo.mp4" poster=thumb.png></video>',
        ):
            with self.subTest(bad_html=bad_html):
                self.assert_has_error(
                    check(f"Summary.\n\n{bad_html}\n\n---\n\n摘要。\n\n{bad_html}"),
                    "must not use relative link or image paths",
                    bad_html,
                )
        abs_video = '<video src="https://host/demo.mp4" poster="https://host/thumb.png"></video>'
        self.assertEqual(check(f"Summary.\n\n{abs_video}\n\n---\n\n摘要。\n\n{abs_video}"), [])

        # Opening image, opening language switch, and linked language heading are rejected.
        self.assertIn(
            "English release notes must begin with a summary",
            check("![Demo](https://host/demo.png)\n\n---\n\n摘要。"),
        )
        for switch in (
            "[English](#english) | [中文](#中文)",
            "[**English**](#english) | [中文](#中文)",
            "[English](#english) | [**中文**](#中文)",
            "**English** · [简体中文](#简体中文)",
            "[中文](#中文)",
            "[**中文**](#中文)",
        ):
            with self.subTest(switch=switch):
                self.assert_has_error(check(f"{switch}\n\nSummary.\n\n---\n\n摘要。"), "language switch")
        self.assertIn(
            "English release notes contain a language or version heading",
            check("Summary.\n\n## [English](https://host/en)\n\n- A.\n\n---\n\n摘要。\n\n## 概述\n\n- A。"),
        )

    def test_p2_parser_hardening_and_release_specific_fixes(self):
        check = CHECK["check_release"]
        # CRLF normalization.
        crlf = "Summary.\r\n\r\n## Fixed\r\n\r\n- Fix #1.\r\n\r\n---\r\n\r\n摘要。\r\n\r\n## 问题修复\r\n\r\n- 修复 #1。\r\n"
        self.assertEqual(check(crlf), [])

        # Unclosed HTML comment is reported explicitly.
        unclosed = "Summary.\n\n<!-- unclosed comment\n\n---\n\n摘要。"
        self.assert_has_error(check(unclosed), "unclosed HTML comment (line 3)")

        # Multiline PowerShell backtick continuation inside ```console keeps ps_mode across lines.
        ps_en = (
            "Summary.\n\n## Installation & Upgrade\n\n```console\n"
            "PS> Invoke-WebRequest `\n  -Uri https://host/install.ps1 `\n  -OutFile install.ps1\n```"
        )
        ps_zh = (
            "摘要。\n\n## 安装与升级\n\n```console\n"
            "PS> Invoke-WebRequest `\n  -Uri https://host/install.ps1 `\n  -OutFile install.ps1\n```"
        )
        self.assertEqual(check(ps_en + "\n---\n" + ps_zh), [])
        self.assert_has_error(
            check(ps_en + "\n---\n" + ps_zh.replace("install.ps1", "other.ps1", 2)),
            "shared links or alerts differ",
        )

        # folded_section_errors recognizes fence language first token (```text title="...").
        folded_text_title = (
            'Summary.\n\n## Added\n\n```text title="preview"\nhello\n```\n\n'
            "<details><summary>Details</summary>\n\n- Real item.\n\n</details>\n\n"
            '---\n\n摘要。\n\n## 新增功能\n\n```text title="preview"\nhello\n```\n\n'
            "<details><summary>详情</summary>\n\n- 实际条目。\n\n</details>"
        )
        self.assert_has_error(check(folded_text_title), "folds core items")

        # Reference link label whitespace normalization.
        ref_ws = (
            "Summary.\n\n## Full Changelog\n\n- [Full Changelog][full   changelog]\n\n"
            "---\n\n摘要。\n\n## 完整变更日志\n\n- [完整变更日志][Full Changelog]\n\n"
            "[  full   changelog ]: https://host/compare/v1...v2"
        )
        self.assertEqual(check(ref_ws), [])

        # Normal HTML comments mentioning optional/required do not trigger template residue.
        normal_comment = (
            "Summary.\n\n<!-- This flag is optional for users; required only in legacy mode. -->\n\n"
            "---\n\n摘要。"
        )
        self.assertEqual(check(normal_comment), [])
        self.assert_has_error(
            check("Summary.\n\n<!-- OPTIONAL: remove before publishing -->\n\n---\n\n摘要。"),
            "template instructions remain (line 3)",
        )

        # warning_errors allows whitespace-only blank lines before WARNING.
        ws_warning = "Summary.\n\n   \n> [!WARNING]\n> Pre-release.\n\n---\n\n摘要。\n\n\t\n> [!WARNING]\n> 预发布。"
        self.assertEqual(check(ws_warning, prerelease=True), [])

        # Breaking Changes inspects ALL **Migration:** blocks and supports 4-space indented steps.
        multi_mig_ok = (
            "Summary.\n\n## Breaking Changes\n\n"
            "- First change.\n\n  **Migration:**\n\n    1. Step A.\n\n"
            "- Second change.\n\n  **Migration:**\n\n    1. Step B.\n\n"
            "---\n\n摘要。\n\n## 破坏性变更\n\n"
            "- 变更一。\n\n  **迁移步骤：**\n\n    1. 步骤 A。\n\n"
            "- 变更二。\n\n  **迁移步骤：**\n\n    1. 步骤 B。"
        )
        self.assertEqual(check(multi_mig_ok), [])
        multi_mig_bad = multi_mig_ok.replace("    1. Step B.", "    Just update config.")
        self.assert_has_error(check(multi_mig_bad), "needs numbered migration steps")

        # Duplicate standard category headings are flagged (including Chinese aliases).
        dup_en = (
            "Summary.\n\n## Fixed\n\n- A.\n\n## Fixed\n\n- B.\n\n"
            "---\n\n摘要。\n\n## 问题修复\n\n- A。\n\n## 问题修复\n\n- B。"
        )
        self.assert_has_error(check(dup_en), "duplicate category heading")
        dup_alias = (
            "Summary.\n\n## Changed\n\n- A.\n\n## Fixed\n\n- B.\n\n"
            "---\n\n摘要。\n\n## 行为变更\n\n- A。\n\n## 优化与改进\n\n- B。"
        )
        self.assert_has_error(check(dup_alias), "duplicate category heading")

    def test_p0_url_validation_html_comment_masking_and_language_titles(self):
        check = CHECK["check_release"]
        # P0-2: invalid port, IPv6, and empty hostname URLs.
        for bad_url in (
            "https://:80/foo",
            "http://[invalid",
            "https://example.com:99999/foo",
            "https://example.com:abc/foo",
        ):
            with self.subTest(bad_url=bad_url):
                errors = check(f"Summary [x]({bad_url}).\n\n---\n\n摘要 [x]({bad_url})。")
                self.assert_has_error(errors, f"invalid link destination: {bad_url}")

        # P0-4: comments on separator line and 4-space indented separator are rejected.
        for bad_sep in (
            "Summary.\n\n<!-- c -->---\n\n摘要。",
            "Summary.\n\n---<!-- c -->\n\n摘要。",
            "Summary.\n\n    ---\n\n摘要。",
            "Summary.\n\n<!--\nmulti\n-->---\n\n摘要。",
        ):
            with self.subTest(bad_sep=bad_sep):
                self.assert_has_error(check(bad_sep), "separated by one --- line")

        # P0-4: same-line comments cannot forge headings, alerts, or fences, and inline comments do not glue tokens.
        for forged in (
            "Summary.\n\n<!-- c -->> [!WARNING]\n> Fake.\n\n---\n\n摘要。\n\n<!-- c -->> [!WARNING]\n> 假。",
            "Summary.\n\n<!--\nmulti\n-->> [!WARNING]\n> Fake.\n\n---\n\n摘要。\n\n<!--\nmulti\n-->> [!WARNING]\n> 假。",
        ):
            with self.subTest(forged=forged):
                self.assert_has_error(check(forged, prerelease=True), "expected a visible, nonempty WARNING")

        # Comment before ## prevents it from being parsed as a real heading (causing bilingual structure mismatch).
        comment_heading = (
            "Summary.\n\n<!-- c -->## Added\n\n- A.\n\n---\n\n摘要。\n\n## 新增功能\n\n- A。"
        )
        self.assert_has_error(check(comment_heading), "categories, item counts, references, shared links or alerts differ")
        multiline_comment_heading = (
            "Summary.\n\n<!--\nmultiline\n-->## Added\n\n- A.\n\n---\n\n摘要。\n\n## 新增功能\n\n- A。"
        )
        self.assert_has_error(check(multiline_comment_heading), "categories, item counts, references, shared links or alerts differ")

        # Same-line complete comment followed by a multiline comment opener does not fake visible content.
        empty_comment_section = (
            "Summary.\n\n## Added\n\n<!-- a --><!-- b\nmultiline -->\n\n---\n\n"
            "摘要。\n\n## 新增功能\n\n<!-- a --><!-- b\nmultiline -->\n"
        )
        ec_errors = check(empty_comment_section)
        self.assert_has_error(ec_errors, "English: Added has no visible content")
        self.assert_has_error(ec_errors, "Chinese: 新增功能 has no visible content")
        cl_ec_errors = CHECK["check_changelog"]([
            ("CL.md", "# Changelog\n\n## v1.0.0 - 2026-01-01\n\n### Added\n\n<!-- a --><!-- b\nmultiline -->\n"),
        ])
        self.assert_has_error(cl_ec_errors, "CL.md: Added has no visible content")

        # Inline comments separate tokens instead of gluing them.
        self.assert_has_error(
            check("Summary.\n\n## Contributors\n\nThanks a<!-- c -->@alice.\n\n---\n\n摘要。\n\n## 贡献者\n\n感谢 @bob。"),
            "references, shared links or alerts differ",
        )
        self.assertEqual(
            check("Summary.\n\n## Fixed\n\n- Fixed #<!-- c -->12.\n\n---\n\n摘要。\n\n## 问题修复\n\n- 修复问题。"),
            [],
        )

        # P0-5: language title variants are blocked.
        for en_title, zh_title in (
            ("English Version", "中文版"),
            ("Chinese Version", "简体中文版"),
        ):
            with self.subTest(en_title=en_title):
                errors = check(f"Summary.\n\n## {en_title}\n\n- A.\n\n---\n\n摘要。\n\n## {zh_title}\n\n- A。")
                self.assert_has_error(errors, "English release notes contain a language or version heading")
                self.assert_has_error(errors, "Chinese release notes contain a language or version heading")

    def test_p0_reference_links_commands_and_version_headings(self):
        check = CHECK["check_release"]
        # P0-6: angle-bracket definition with spaces stays wrapped so relative link check catches it.
        errors = check("Summary [guide][g].\n\n[g]: <./my guide.md>\n\n---\n\n摘要 [指南][g]。")
        self.assert_has_error(errors, "must not use relative link or image paths: ./my guide.md")

        # P0-6: nested linked image reference preserves alt text for download parity and detects missing defs.
        nested_ok = (
            "Summary.\n\n## Installation & Upgrade\n\n"
            "[![Download the installer](https://example.com/btn.png)][inst]\n\n"
            "---\n\n摘要。\n\n## 安装与升级\n\n"
            "[![下载安装包](https://example.com/btn.png)][inst_zh]\n\n"
            "[inst]: https://example.com/v2/cli\n[inst_zh]: https://example.com/v2/cli"
        )
        self.assertEqual(check(nested_ok), [])
        self.assert_has_error(
            check(nested_ok.replace("[inst_zh]: https://example.com/v2/cli", "[inst_zh]: https://example.com/v1/cli")),
            "shared links or alerts differ",
        )
        self.assert_has_error(
            check("Summary.\n\n[![Demo](https://host/a.png)][missing]\n\n---\n\n摘要。"),
            "missing link definition for missing",
        )

        # P0-6: nested reference image inside reference link.
        nested_both = (
            "Summary.\n\n## Installation & Upgrade\n\n[![Download][btn]][inst]\n\n"
            "---\n\n摘要。\n\n## 安装与升级\n\n[![下载][btn]][inst]\n\n"
            "[btn]: https://example.com/btn.png\n[inst]: https://example.com/v2/cli"
        )
        self.assertEqual(check(nested_both), [])

        # P0-6: empty-alt image reference preserves Highlights parity AND triggers empty alt error.
        empty_alt_ref = (
            "Summary.\n\n## Highlights\n\n![][img1]\n\n---\n\n摘要。\n\n## 亮点展示\n\n![][img2]\n\n"
            "[img1]: https://host/a.png\n[img2]: https://host/b.png"
        )
        ref_errors = check(empty_alt_ref)
        self.assert_has_error(ref_errors, "shared links or alerts differ")
        self.assert_has_error(ref_errors, "image needs a descriptive alt text")

        # P0-6: multiline inline code containing [a]: url is neither extracted nor corrupted.
        self.assertEqual(CHECK["link_definitions"]("Summary `foo\n[a]: https://example.com`."), ({}, []))
        multiline_def_code = (
            "Summary `foo\n[a]: https://example.com`.\n\n---\n\n"
            "摘要 `foo\n[a]: https://example.com`。"
        )
        self.assertEqual(check(multiline_def_code), [])

        # P0-6: --draft TODO definitions are not truncated, and duplicate definitions keep first-definition-wins.
        draft_ref = (
            "Summary.\n\n## Full Changelog\n\n- [Full Changelog][cmp]\n\n"
            "---\n\n摘要。\n\n## 完整变更日志\n\n- [完整变更日志][cmp_zh]\n\n"
            "[cmp]: {{TODO: verify url}}\n[cmp_zh]: {{TODO: 核实链接}}"
        )
        self.assertEqual(check(draft_ref, draft=True), [])
        defs, dup_errs = CHECK["link_definitions"]("[a]: https://host/first\n[A]: https://host/second")
        self.assertEqual(defs, {"a": "https://host/first"})
        self.assert_has_error(dup_errs, "duplicate link definition: A")

        # P0-8: promptless console/shell-session and unlabeled fences are compared.
        self.assert_has_error(
            check("Summary.\n\n```console\nnpm i pkg@2.0.0\n```\n\n---\n\n摘要。\n\n```console\nnpm i pkg@1.0.0\n```"),
            "shared links or alerts differ",
        )
        self.assert_has_error(
            check("Summary.\n\n```\nnpm i pkg@2.0.0\n```\n\n---\n\n摘要。\n\n```\nnpm i pkg@1.0.0\n```"),
            "shared links or alerts differ",
        )

        # P0-9: extended version heading detection.
        for bad_ver in (
            "Release v2.0.0-rc.1",
            "Version 2.0.0-beta.1",
            "版本 v2.0.0-rc.1",
            "v2.0.0rc1",
            "v2.0.0 (Stable)",
            "Release Notes v2.0.0",
            "更新日志 v2.0.0",
            "发布说明 v2.0.0",
        ):
            with self.subTest(bad_ver=bad_ver):
                self.assertTrue(CHECK["is_version_heading"](bad_ver), bad_ver)
                errors = check(f"Summary.\n\n## {bad_ver}\n\n- A.\n\n---\n\n摘要。\n\n## {bad_ver}\n\n- A。")
                self.assert_has_error(errors, "contain a language or version heading", bad_ver)

    def test_p1_fences_html_setext_folding_links_and_entities(self):
        check = CHECK["check_release"]
        # P1-1: unclosed fenced code block is reported with line number.
        unclosed_fence = "Summary.\n\n---\n\n摘要。\n\n```bash\necho hi"
        self.assert_has_error(check(unclosed_fence), "unclosed fenced code block (line 7)")

        # P1-5: quote-aware HTML tags, adjacent attrs, = in unquoted attrs, first-attr-wins, Highlights media.
        self.assertEqual(
            CHECK["html_attributes"]('<img alt="A -> B" src="./missing.png">'),
            {"alt": "A -> B", "src": "./missing.png"},
        )
        self.assertEqual(
            CHECK["html_attributes"]('<img alt="Demo"src="./missing.png">'),
            {"alt": "Demo", "src": "./missing.png"},
        )
        self.assertEqual(
            CHECK["html_attributes"]("<img src=https://img.shields.io/badge/CI-ok-green?style=flat alt=CI>"),
            {"src": "https://img.shields.io/badge/CI-ok-green?style=flat", "alt": "CI"},
        )
        self.assertEqual(
            CHECK["html_attributes"]('<img src="https://host/a.png" src="https://host/b.png" alt="" alt="Bypass">'),
            {"src": "https://host/a.png", "alt": ""},
        )
        gt_img_errs = check(
            'Summary.\n\n<img alt="A -> B" src="./missing.png">\n\n---\n\n'
            '摘要。\n\n<img alt="A -> B" src="./missing.png">'
        )
        self.assert_has_error(gt_img_errs, "must not use relative link or image paths: ./missing.png")
        self.assertFalse(any("descriptive alt text" in err for err in gt_img_errs), gt_img_errs)

        # Highlights <source srcset>, <img srcset>, and <video src/poster> parity.
        for en_media, zh_media in (
            (
                '<picture><source srcset="https://host/dark1.png"><img src="https://host/light.png" alt="Demo"></picture>',
                '<picture><source srcset="https://host/dark2.png"><img src="https://host/light.png" alt="演示"></picture>',
            ),
            (
                '<img src="https://host/light.png" srcset="https://host/1x.png 1x, https://host/2x.png 2x" alt="Demo">',
                '<img src="https://host/light.png" srcset="https://host/1x.png 1x, https://host/other.png 2x" alt="演示">',
            ),
            (
                '<video src="https://host/demo1.mp4" poster="https://host/thumb.png"></video>',
                '<video src="https://host/demo2.mp4" poster="https://host/thumb.png"></video>',
            ),
        ):
            with self.subTest(en_media=en_media[:40]):
                doc = f"Summary.\n\n## Highlights\n\n{en_media}\n\n---\n\n摘要。\n\n## 亮点展示\n\n{zh_media}"
                self.assert_has_error(check(doc), "shared links or alerts differ")

        # P1-6: Setext headings are detected after splitting on ---.
        setext_breaking = (
            "Summary.\n\nBreaking Changes\n----------------\n\n- Flag removed.\n\n"
            "---\n\n摘要。\n\n破坏性变更\n----------\n\n- 移除参数。"
        )
        sb_errors = check(setext_breaking)
        self.assert_has_error(sb_errors, "English: Breaking Changes needs numbered migration steps")
        self.assert_has_error(sb_errors, "Chinese: 破坏性变更 needs numbered migration steps")

        setext_lang = "English\n=======\n\nSummary.\n\n---\n\n中文\n====\n\n摘要。"
        sl_errors = check(setext_lang)
        self.assert_has_error(sl_errors, "English release notes contain a language or version heading")
        self.assert_has_error(sl_errors, "English release sections must use level-two headings")

        setext_ver = "Release v2.0.0\n==============\n\nSummary.\n\n---\n\n发布 v2.0.0\n===========\n\n摘要。"
        self.assert_has_error(check(setext_ver), "contain a language or version heading")

        # P1-7: prose cannot disguise folded code blocks; migration steps cannot be folded in <details>; 5 GFM alerts + indent.
        prose_folded_code = (
            "Summary.\n\n## Installation & Upgrade\n\nSupports macOS and Linux.\n\n"
            "<details><summary>Install</summary>\n\n```bash\nnpm i pkg\n```\n\n</details>\n\n"
            "---\n\n摘要。\n\n## 安装与升级\n\n支持 macOS 和 Linux。\n\n"
            "<details><summary>安装</summary>\n\n```bash\nnpm i pkg\n```\n\n</details>"
        )
        self.assert_has_error(check(prose_folded_code), "folds core items or primary steps into <details>")

        folded_migration = (
            "Summary.\n\n## Breaking Changes\n\n- Removed flag.\n\n"
            "<details><summary>Migration</summary>\n\n**Migration:**\n\n1. Use --output.\n\n</details>\n\n"
            "---\n\n摘要。\n\n## 破坏性变更\n\n- 移除参数。\n\n"
            "<details><summary>迁移</summary>\n\n**迁移步骤：**\n\n1. 使用 --output。\n\n</details>"
        )
        self.assert_has_error(check(folded_migration), "needs numbered migration steps or a draft TODO")

        for alert_type in ("TIP", "CAUTION"):
            with self.subTest(alert_type=alert_type):
                self.assert_has_error(
                    check(f"Summary.\n\n > [!{alert_type}]\n > Notice.\n\n---\n\n摘要。"),
                    "shared links or alerts differ",
                )
        indented_warn = "Summary.\n\n   > [!WARNING]\n   > Testing.\n\n---\n\n摘要。\n\n > [!WARNING]\n > 测试。"
        self.assertEqual(check(indented_warn, prerelease=True), [])

        # P1-9: nested brackets in link text, angle-bracket relative links, balanced bare URL parens, draft TODO links.
        nested_rel = check("Summary [[v2]](./rel.md) and [Fix [1]](./rel2.md) and <./foo.md>.\n\n---\n\n摘要。")
        self.assert_has_error(nested_rel, "./rel.md")
        self.assert_has_error(nested_rel, "./rel2.md")
        self.assert_has_error(nested_rel, "./foo.md")
        self.assert_has_error(
            check("Summary.\n\n## Installation & Upgrade\n\n(https://host/v1/app_(x64).zip).\n\n---\n\n摘要。\n\n## 安装与升级\n\nhttps://host/v1/app_(arm64).zip"),
            "shared links or alerts differ",
        )
        self.assertEqual(
            check(
                "Summary.\n\n## Full Changelog\n\n- [Full Changelog](<{{TODO: verify url}}>)\n\n"
                "---\n\n摘要。\n\n## 完整变更日志\n\n- [完整变更日志](<{{TODO: 核实链接}}>)",
                draft=True,
            ),
            [],
        )

        # P1-10: empty subheadings and empty fences are rejected.
        self.assert_has_error(
            check("Summary.\n\n## Added\n\n### Sub\n\n---\n\n摘要。\n\n## 新增功能\n\n### 子节"),
            "Sub has no visible content",
        )
        self.assert_has_error(
            check("Summary.\n\n## Fixed\n\n```\n```\n\n---\n\n摘要。\n\n## 问题修复\n\n```\n```"),
            "Fixed has no visible content",
        )

        # P1-11: HTML numeric entity &#39; and @handle inside URL do not false-positive.
        self.assertEqual(
            check("Summary.\n\n## Fixed\n\n- Don&#39;t crash.\n\n---\n\n摘要。\n\n## 问题修复\n\n- 不再崩溃。"),
            [],
        )
        self.assertEqual(
            check(
                "Summary.\n\n## Contributors\n\nThanks [Alice](https://example.com/?u=@alice).\n\n"
                "---\n\n摘要。\n\n## 贡献者\n\n感谢 [Alice](https://example.com/alice)。"
            ),
            [],
        )
        self.assertEqual(
            check(
                "Summary.\n\n## Contributors\n\nThanks [@alice](https://github.com/alice).\n\n"
                "---\n\n摘要。\n\n## 贡献者\n\n感谢 [@alice](https://github.com/alice)。"
            ),
            [],
        )

        # P1-12: escaped backticks and `--flag` OPTIONAL: non-false-positive.
        self.assert_has_error(
            check("Summary. Escaped \\` and [Broken](./does-not-exist.md) and \\`code\\`.\n\n---\n\n摘要。"),
            "./does-not-exist.md",
        )
        self.assertEqual(check("Summary. Double \\\\`[Ignored](./not-a-link.md)`.\n\n---\n\n摘要。"), [])
        self.assertEqual(check("Summary.\n\n`--flag` OPTIONAL: enable extra output.\n\n---\n\n摘要。"), [])

    def test_p2_precision_empty_alt_and_dead_code_cleanup(self):
        check = CHECK["check_release"]
        # Expanded FIELD (non-ASCII, hyphens, colon-less TODO) while ignoring ${{...}}.
        for field_text, expected in (
            ("{{项目名称}}", "unresolved template field (line 1)"),
            ("{{RELEASE-DATE}}", "unresolved template field (line 1)"),
            ("{{TODO verify}}", "unresolved editorial TODO (line 1)"),
        ):
            with self.subTest(field_text=field_text):
                self.assert_has_error(check(f"Summary {field_text}.\n\n---\n\n摘要。"), expected)
        self.assertEqual(check("Summary {{TODO verify}}.\n\n---\n\n摘要。", draft=True), [])

        # warning_errors block_summary rejects images and tab-indented lists as summary.
        for bad_summary in ("![Demo](https://host/demo.png)", "-\tItem.", "1.\tStep."):
            with self.subTest(bad_summary=bad_summary):
                doc = f"{bad_summary}\n\n> [!WARNING]\n> Testing.\n\n---\n\n摘要。\n\n> [!WARNING]\n> 测试。"
                self.assert_has_error(check(doc, prerelease=True), "English: expected a visible, nonempty WARNING")

        # 2-space vs 4-space nested list indentation parity.
        nested_lists = (
            "Summary.\n\n## Fixed\n\n- Top\n  - Nested\n\n---\n\n"
            "摘要。\n\n## 问题修复\n\n- 顶层\n    - 嵌套"
        )
        self.assertEqual(check(nested_lists), [])

        # Shell double-quoted escaped quote, full-width colon directive, empty inline links, multiline inline code.
        self.assertEqual(
            CHECK["shell_commands"](['echo "5\\" # keep" # strip'], "bash"),
            ('echo "5\\" # keep"',),
        )
        self.assert_has_error(
            check("Summary.\n\nOPTIONAL：删除。\n\n---\n\n摘要。"),
            "template instructions remain (line 3)",
        )
        for empty_link in ("[Broken]()", "[Broken](<>)", '[Broken](<> "title")', "[Broken](<> 'title')", "[Broken](<> (title))"):
            with self.subTest(empty_link=empty_link):
                rel_errs = check(f"Summary {empty_link}.\n\n---\n\n摘要。")
                self.assert_has_error(rel_errs, "empty link destination (line 1)")
                self.assertFalse(any("relative link or image paths" in err for err in rel_errs), rel_errs)
                cl_errs = CHECK["changelog_entries"](f"## v1.0.0 - 2026-01-01\n\nSummary {empty_link}.", draft=False)[1]
                self.assert_has_error(cl_errs, "empty link destination (line 3)")
        cl_ver_empty = CHECK["changelog_entries"]('## [v2.0.0](<> "title") - 2026-01-01\n\nSummary.', draft=False)[1]
        self.assert_has_error(cl_ver_empty, "empty link destination (line 1)")
        self.assertFalse(any("missing link definition" in err for err in cl_ver_empty), cl_ver_empty)
        self.assertEqual(
            check("Summary `foo\n---\nbar`.\n\n---\n\n摘要 `foo\n---\nbar`。"),
            [],
        )

        # Empty image alt text is enforced on both Markdown and HTML images.
        empty_alt_doc = (
            "Summary.\n\n## Highlights\n\n![](https://host/demo.png)\n\n"
            '---\n\n摘要。\n\n## 亮点展示\n\n<img src="https://host/demo.png" alt="">'
        )
        alt_errors = check(empty_alt_doc)
        self.assert_has_error(alt_errors, "English: image needs a descriptive alt text (line 5)")
        self.assert_has_error(alt_errors, "Chinese: image needs a descriptive alt text (line 13)")

        # Dead code removed.
        for removed in ("CATEGORY_TITLES", "document_views", "unclosed_comment_errors"):
            self.assertNotIn(removed, CHECK)


if __name__ == "__main__":
    unittest.main()
