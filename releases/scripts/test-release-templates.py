"""Regression checks for rendering bilingual release templates."""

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
        self.assertEqual(len(CHECK["check_release"](without_warning, prerelease=True)), 2)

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
        templates = TEMPLATE.split("\n---\n")
        for template in templates:
            for migration in ("1. Use the new option.", "{{TODO: Verify the replacement option.}}"):
                with self.subTest(migration=migration):
                    rendered = render_template(template, {
                        "RELEASE_SUMMARY": "The CLI uses a new flag.",
                        "IMPORTANT_NOTE": "Review the CLI flags before upgrading.",
                        "BREAKING_CHANGE_AREA": "CLI",
                        "BREAKING_CHANGE": "Existing scripts need an update.",
                        "MIGRATION_STEPS": migration,
                    })
                    self.assertIn("> [!IMPORTANT]", rendered)
                    self.assertNotIn("[!WARNING]", rendered)
                    self.assertIn("Existing scripts need an update.", rendered)
                    self.assertIn(migration, rendered)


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
        self.assertEqual(len(CHECK["check_release"](without_migration)), 2)
        self.assertTrue(CHECK["check_release"](sample, prerelease=True))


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
        for example in ("`{{USER_ID}}`", "```text\n{{USER_ID}}\n```"):
            half = "Summary.\n\n" + example
            body = half + "\n\n---\n\n" + half
            check = CHECK["check_release"]
            self.assertEqual(check(body), [])
            self.assertTrue(check(body.replace("USER_ID", "ADDED_1"), draft=True))
            todo = body.replace("USER_ID", "TODO: verify")
            self.assertTrue(check(todo))
            self.assertEqual(check(todo, draft=True), [])
        self.assertTrue(check("Summary {{USER_ID}}\n\n---\n\n摘要"))


    def test_visible_warning_immediately_follows_summary(self):
        check = CHECK["check_release"]
        warning = "> [!WARNING]\n> Testing only."
        for block in (warning, "<!--\n" + warning + "\n-->", "> [!WARNING]\n>", "## Added\n\n- Item\n\n" + warning,
                      "```md\n" + warning + "\n```", "```sh\necho ok\n```\n\n" + warning):
            half = "Summary.\n\n" + block
            self.assertEqual(bool(check(half + "\n---\n" + half, prerelease=True)), block != warning, block)

    def test_inline_literals_and_chinese_issue_boundaries(self):
        en = "Fixed `<!--` handling.\n\n## Fixed\n\n- Fix #12 in parser."
        zh = "改进行内标记解析。\n\n## 问题修复\n\n- 修复#12中的问题。"
        check = CHECK["check_release"]
        self.assertFalse(check(en + "\n---\n" + zh))
        self.assertTrue(check(en + "\n---\n" + zh.replace("#12", "#13")))
        self.assertFalse(check(en.replace("#12", "team/repo#12") + "\n---\n" + zh.replace("#12", "team/repo#12")))

    def test_bilingual_categories_counts_references_and_assets(self):
        en = "Fixed export.\n\n## Fixed\n\n- Export. #12\n\n## Installation & Upgrade\n\n1. [Download](https://host/v1/tool.zip)"
        zh = "修复导出。\n\n## 问题修复\n\n- 导出。 #12\n\n## 安装与升级\n\n1. [下载](https://host/v1/tool.zip)"
        check = lambda chinese: CHECK["check_release"](en + "\n---\n" + chinese)
        self.assertEqual(check(zh), [])
        for bad in (zh.replace("问题修复", "新增功能"), zh.replace("#12", "#39"),
                    zh.replace("#12", "#12\n- 其他"), zh.replace("/v1/", "/v2/")):
            self.assertTrue(check(bad), bad)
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
        self.assertTrue(release(["highlight", "breaking"]))
        self.assertTrue(release(["fixed", "highlight"]))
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
        self.assertTrue(check(installer, installer.replace("/v2/", "/v1/"), ("Linux", "Linux")))
        for url in ("https://host/releases/v2/example-installer", "https://host/v2/cli", "https://host/v2/app.zip"):
            with self.subTest(url=url):
                labels = ("Download", "下载")
                self.assertEqual(check(url, url, labels), [])
                self.assertTrue(check(url, url.replace("/v2/", "/v1/"), labels))

    def test_highlight_image_must_match_on_both_sides(self):
        en = "Shipped.\n\n## Highlights\n\n![Demo](https://host/demo.png)\n\n## Fixed\n\n- Export."
        zh = "已发布。\n\n## 亮点展示\n\n![演示](https://host/demo.png)\n\n## 问题修复\n\n- 导出。"
        check = CHECK["check_release"]
        self.assertEqual(check(en + "\n---\n" + zh), [])
        self.assertTrue(check(en + "\n---\n" + zh.replace("https://host/demo.png", "")))
        self.assertTrue(check(en + "\n---\n" + "已发布。\n\n## 问题修复\n\n- 导出。"))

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
        self.assertTrue(check(note + "\n---\n" + plain))
        both = note + "\n---\n" + "摘要。\n\n> [!NOTE]\n> 请先阅读。\n\n## 问题修复\n\n- 导出。"
        self.assertEqual(check(both), [])
        entries = CHECK["changelog_entries"]
        changelog = "## v2 - 2026-11-26\nSummary.\n\n### Fixed\n\n- Export."
        with_note = changelog.replace("Summary.", "Summary.\n\n> [!NOTE]\n> Read this first.")
        self.assertEqual(entries(with_note, draft=False), entries(changelog, draft=False))
        self.assertTrue(CHECK["check_changelog"]([("en", with_note), ("zh", changelog)]))

    def test_contributor_handles_must_match(self):
        en = "Summary.\n\n## Contributors\n\nThanks to @alice and @bob for contributing to this release."
        zh = "摘要。\n\n## 贡献者\n\n感谢 @alice、@bob 对本版本的贡献。"
        check = lambda other: CHECK["check_release"](en + "\n---\n" + other)
        self.assertEqual(check(zh), [])
        self.assertEqual(check(zh.replace("@alice", "@Alice")), [])
        self.assertTrue(check(zh.replace("@bob", "@bob、@carol")))
        self.assertTrue(check(zh.replace("、@bob", "")))
        with_mail = en.replace("@alice and @bob", "@alice, @bob (dev@example.com)")
        with_mail_zh = zh.replace("@alice、@bob", "@alice、@bob（dev@example.com）")
        self.assertEqual(CHECK["check_release"](with_mail + "\n---\n" + with_mail_zh), [])
        entry = "## v2 - 2026-11-26\nSummary.\n\n### Contributors\n\nThanks to @alice for contributing to this release."
        self.assertTrue(CHECK["check_changelog"]([("en", entry), ("zh", entry.replace("@alice", "@alice and @bob"))]))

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
                self.assertIn("template instructions remain", check(f"<!--{comment}-->\n\n{body}"))
        for comment in headers:
            with self.subTest(rewrapped=comment[:40]):
                rewrapped = "<!--\n  " + comment.strip().replace("\n", " \n") + "  \n-->\n\n"
                self.assertIn("template instructions remain", check(rewrapped + body))
        self.assertEqual(check("Summary.\n\n<!-- Internal note: reviewed on 2026-11-26. -->\n\n---\n\n摘要。"), [])

    def test_issue_references_ignore_quoted_hex_colors(self):
        en = "Fixed.\n\n## Fixed\n\n- Use fill=\"#333\" for the icon."
        zh = "修复。\n\n## 问题修复\n\n- 图标使用 fill=\"#333\"。"
        check = lambda other: CHECK["check_release"](en + "\n---\n" + other)
        self.assertEqual(check(zh), [])
        self.assertEqual(check(zh.replace("fill=\"#333\"", "fill=#333")), [])
        self.assertEqual(check(zh.replace("fill=\"#333\"", "深灰色")), [])
        self.assertEqual(check("修复。\n\n## 问题修复\n\n- 标题里的 ##333 不是事项编号。"), [])
        self.assertTrue(check("修复。\n\n## 问题修复\n\n- 修复 #12。"))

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
        # Uncommented uppercase OPTIONAL: in prose is still caught.
        self.assertIn("template instructions remain", check("Summary.\n\nOPTIONAL: Added.\n\n---\n\n摘要。"))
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
        self.assertEqual(len(check(bad_migration)), 2)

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
        self.assertTrue(check(valid.replace("\n\n### Linux\n\n- `apt install tool`", "", 1)))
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
        self.assertTrue(check(code_en + "\n---\n" + code_zh.replace("#12", "#13")))
        # Extended asset extensions (.appimage, .sha512) are compared across languages.
        asset_en = "Summary.\n\n## Installation & Upgrade\n\n1. [AppImage](https://host/v1/app.AppImage) ([SHA512](https://host/v1/app.sha512))"
        asset_zh = "摘要。\n\n## 安装与升级\n\n1. [AppImage](https://host/v1/app.AppImage)（[SHA512](https://host/v1/app.sha512)）"
        self.assertEqual(check(asset_en + "\n---\n" + asset_zh), [])
        self.assertTrue(check(asset_en + "\n---\n" + asset_zh.replace("app.AppImage", "app-other.AppImage")))
        self.assertTrue(check(asset_en + "\n---\n" + asset_zh.replace("app.sha512", "other.sha512")))
        # PEP 440 and SemVer prerelease identifiers trigger warning requirement; non-prerelease suffixes do not.
        entries = CHECK["changelog_entries"]
        for ver in ("2.0.0rc1", "v2.0.0a1", "v2.0.0b2", "v2.0.0-preview.1", "v2.0.0-dev",
                    "pkg@2.0.0rc1", "core@v2.0.0a1", "@scope/pkg@2.0.0b2"):
            self.assertTrue(entries(f"## {ver} - 2026-11-26\nSummary.", draft=False)[1], ver)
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
        self.assertTrue(check("Fixed (#12).\n\n---\n\n已修复 (#13)。"))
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
                self.assertTrue(
                    any("must not use relative link or image paths" in err for err in check(f"Summary.\n\n{bad_link}\n\n---\n\n摘要。\n\n{bad_link}")),
                    bad_link,
                )

    def test_secrets_folding_commands_checksums_alerts_and_split_categories(self):
        check = CHECK["check_release"]
        # Secrets and connection string credentials are rejected (including prefixed vars and username-less URLs).
        for secret in (
            "API_KEY=sk-live-abcdefghijklmnop",
            "OPENAI_API_KEY=actualSecretValue12345",
            "DB_PASSWORD=superSecretDbPass99",
            "STRIPE_SECRET_KEY=sk_live_abcdefghijklmnop",
            "postgres://admin:SuperSecretPass99@db.example.com/app",
            "redis://:RealSecret123@redis.example.com:6379",
            "ASIA1234567890ABCDEF",
            "glpat-abcdefghijklmnopqrst",
            "npm_1234567890123456789012345678901234",
            "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.dozjgNryP4J3jVmNHl0w5N_XgL0n3I9PlFUP0THsR8U",
        ):
            with self.subTest(secret=secret):
                self.assertTrue(check(f"Summary.\n\n```sh\n{secret}\n```\n\n---\n\n摘要。\n\n```sh\n{secret}\n```"))
        for safe in ("API_KEY=YOUR_OPENAI_API_KEY", "api_key=your_api_key", "API_KEY=xxxxxxxxxxxx"):
            with self.subTest(safe=safe):
                self.assertEqual(check(f"Summary.\n\n```sh\n{safe}\n```\n\n---\n\n摘要。\n\n```sh\n{safe}\n```"), [])
        # Folding core categories or all install steps into <details> fails, while secondary assets <details> passes.
        folded_added = (
            "Summary.\n\n## Added\n\n<details><summary>All</summary>\n\n- Item.\n\n</details>\n\n"
            "---\n\n摘要。\n\n## 新增功能\n\n<details><summary>全部</summary>\n\n- 条目。\n\n</details>"
        )
        self.assertTrue(check(folded_added))
        folded_install = (
            "Summary.\n\n## Installation & Upgrade\n\n1. [Installer](https://host/app.exe)\n\n"
            "<details>\n<summary>SHA256</summary>\n\n| File | SHA256 |\n|---|---|\n| app.exe | `deadbeef1234` |\n\n</details>\n\n"
            "---\n\n"
            "摘要。\n\n## 安装与升级\n\n1. [安装包](https://host/app.exe)\n\n"
            "<details>\n<summary>校验和</summary>\n\n| 文件 | SHA256 |\n|---|---|\n| app.exe | `deadbeef1234` |\n\n</details>"
        )
        self.assertEqual(check(folded_install), [])
        self.assertTrue(check(folded_install.replace("deadbeef1234", "000000000000", 1)))
        # Shell command and language mismatch fail, while localized comments pass.
        cmd_en = "Summary.\n\n## Installation & Upgrade\n\n```bash\n# Install\nnpm i pkg@2.0.0\n```"
        cmd_zh = "摘要。\n\n## 安装与升级\n\n```bash\n# 安装\nnpm i pkg@2.0.0\n```"
        self.assertEqual(check(cmd_en + "\n---\n" + cmd_zh), [])
        self.assertTrue(check(cmd_en + "\n---\n" + cmd_zh.replace("2.0.0", "1.0.0")))
        self.assertTrue(check(cmd_en + "\n---\n" + cmd_zh.replace("bash", "powershell")))
        # Lowercase Breaking changes, second WARNING, list-only opening, directives, split Deprecated/Removed, bare URLs.
        self.assertTrue(check("Summary.\n\n## Breaking changes\n\n- Removed flag.\n\n---\n\n摘要。\n\n## 破坏性变更\n\n- 移除参数。"))
        self.assertTrue(check(
            "Summary.\n\n> [!WARNING]\n> Pre.\n\n## Fixed\n\n> [!WARNING]\n> Extra.\n\n- A.\n\n"
            "---\n\n摘要。\n\n> [!WARNING]\n> 预。\n\n## 问题修复\n\n> [!WARNING]\n> 多余。\n\n- A。",
            prerelease=True,
        ))
        self.assertIn("English release notes must begin with a summary", check("- Fixed bug.\n\n---\n\n- 修复问题。"))
        for residue in ("REQUIRED: Title.", "To enable: strip.", "启用：去掉。", "Summary {{version}}."):
            self.assertTrue(check(f"{residue}\n\n---\n\n摘要。"), residue)
        self.assertTrue(check("Summary `{{todo: verify}}`.\n\n---\n\n摘要。"))
        self.assertEqual(check("Summary `{{todo: verify}}`.\n\n---\n\n摘要。", draft=True), [])
        split = (
            "Summary.\n\n## Deprecated\n\n- Old flag. https://host/org/repo/pull/10\n\n## Removed\n\n- Legacy mode.\n\n"
            "---\n\n摘要。\n\n## 已弃用\n\n- 旧参数。 https://host/org/repo/pull/10\n\n## 已移除\n\n- 旧模式。"
        )
        self.assertEqual(check(split), [])
        self.assertTrue(check(split.replace("pull/10", "pull/11", 1)))
        # Reference syntax in inline code is not expanded.
        self.assertEqual(check("Summary `[foo][missing]`.\n\n---\n\n摘要 `[foo][missing]`。\n\n[foo]: https://host/foo"), [])

    def test_release_template_en_zh_optional_blocks_and_placeholders_match(self):
        halves = TEMPLATE.split("\n---\n")
        self.assertEqual(len(halves), 2)
        en_half, zh_half = halves
        self.assertEqual(PLACEHOLDERS.findall(en_half), PLACEHOLDERS.findall(zh_half))
        en_optionals = [
            PLACEHOLDERS.findall(comment.partition("\n\n")[2])
            for comment in COMMENTS.findall(en_half)
            if comment.strip().startswith("OPTIONAL:")
        ]
        zh_optionals = [
            PLACEHOLDERS.findall(comment.partition("\n\n")[2])
            for comment in COMMENTS.findall(zh_half)
            if comment.strip().startswith("OPTIONAL:")
        ]
        self.assertGreaterEqual(len(en_optionals), 10)
        self.assertEqual(en_optionals, zh_optionals)

    def test_release_cli_smoke(self):
        script = TEMPLATE_DIR / "scripts" / "check-release-docs.py"
        prerelease_example = TEMPLATE_DIR / "examples" / "prerelease.md"
        patch_example = TEMPLATE_DIR / "examples" / "patch.md"

        def run_cli(*args):
            return subprocess.run(
                [sys.executable, str(script), "release", *args],
                capture_output=True,
                text=True,
                encoding="utf-8",
            )

        ok = run_cli(str(patch_example))
        self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)
        self.assertEqual(ok.stdout.strip(), "OK")

        pre_ok = run_cli(str(prerelease_example), "--prerelease")
        self.assertEqual(pre_ok.returncode, 0, pre_ok.stdout + pre_ok.stderr)

        pre_fail = run_cli(str(patch_example), "--prerelease")
        self.assertEqual(pre_fail.returncode, 1)
        self.assertIn("FAIL", pre_fail.stdout)

        with tempfile.TemporaryDirectory() as tmp:
            draft_path = Path(tmp) / "draft.md"
            draft_path.write_text(
                "Summary {{TODO: verify}}.\n\n---\n\n摘要 {{TODO: 核实}}。\n",
                encoding="utf-8",
            )
            self.assertEqual(run_cli(str(draft_path)).returncode, 1)
            self.assertEqual(run_cli(str(draft_path), "--draft").returncode, 0)

            missing = run_cli(str(Path(tmp) / "missing.md"))
            self.assertEqual(missing.returncode, 1)
            self.assertIn("FAIL", missing.stdout)

    def test_secret_detection_p0_1_parity(self):
        check = CHECK["check_release"]
        for secret in (
            "sk_live_AbCdEf1234567890",
            "sk_test_AbCdEf1234567890",
            "sk-proj-AbCdEf1234567890",
            "sk-ant-api03-AbCdEf1234567890",
            "sk-AbCdEf1234567890GhIj",
            'API_KEY="p@ss!w0rd#1234"',
            '{"api_key": "r3al$ecret!9999"}',
            "API_KEY=realSecret12345.",
            "postgres://user:RealPass99!@db.example.com/app",
        ):
            with self.subTest(secret=secret):
                body = f"Summary.\n\n```text\n{secret}\n```\n\n---\n\n摘要。\n\n```text\n{secret}\n```"
                self.assertTrue(check(body), secret)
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
        ):
            with self.subTest(safe=safe):
                body = f"Summary.\n\n```text\n{safe}\n```\n\n---\n\n摘要。\n\n```text\n{safe}\n```"
                self.assertEqual(check(body), [], safe)

    def test_separator_inside_fence_and_indented_fences_and_fenced_checksums(self):
        check = CHECK["check_release"]
        # P0-2: --- inside a fenced block must not disable fenced command or folded checks.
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
        self.assertTrue(check(with_fence_hr.replace("pkg@2.0.0", "pkg@1.0.0", 1)))
        folded_with_hr = (
            "Summary.\n\n## Added\n\n<details><summary>Items</summary>\n\n"
            "```yaml\n---\na: 1\n```\n\n</details>\n\n"
            "---\n\n"
            "摘要。\n\n## 新增功能\n\n<details><summary>条目</summary>\n\n"
            "```yaml\n---\na: 1\n```\n\n</details>"
        )
        self.assertTrue(any("folds core items" in err for err in check(folded_with_hr)))

        # P1-4: 4-space list-indented fences hide --- and comment directives inside examples.
        indented_fence = (
            "Summary.\n\n## Added\n\n- Example:\n\n"
            "    ```md\n    ---\n    <!-- OPTIONAL: demo -->\n    ```\n\n"
            "---\n\n"
            "摘要。\n\n## 新增功能\n\n- 示例：\n\n"
            "    ```md\n    ---\n    <!-- OPTIONAL: demo -->\n    ```"
        )
        self.assertEqual(check(indented_fence), [])

        # P1-5: SHA256 checksums inside fenced blocks are compared across EN and ZH.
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
        self.assertTrue(check(fenced_sha.replace(sha_a, sha_b, 1)))

    def test_urls_html_openings_and_linked_language_headings(self):
        check = CHECK["check_release"]
        # Balanced parens in Markdown URLs.
        paren_url = "https://host/releases/download/v1.0/app_(x64).zip"
        paren_doc = (
            f"Summary.\n\n## Installation & Upgrade\n\n1. [Windows]({paren_url})\n\n"
            f"---\n\n摘要。\n\n## 安装与升级\n\n1. [Windows]({paren_url})"
        )
        self.assertEqual(check(paren_doc), [])
        self.assertTrue(check(paren_doc.replace("app_(x64).zip", "app_(arm64).zip", 1)))
        self.assertTrue(
            any(
                "must not use relative link or image paths" in err
                for err in check("Summary.\n\n[Win](app_(x64).zip)\n\n---\n\n摘要。\n\n[Win](app_(x64).zip)")
            )
        )

        # <a href> asset/shared links are extracted in section_facts.
        html_a = (
            'Summary.\n\n## Installation & Upgrade\n\n<a href="https://host/releases/download/v1/app.zip">Download</a>\n\n'
            '---\n\n摘要。\n\n## 安装与升级\n\n<a href="https://host/releases/download/v1/app.zip">下载</a>'
        )
        self.assertEqual(check(html_a), [])
        self.assertTrue(check(html_a.replace("v1/app.zip", "v2/app.zip", 1)))

        # Unquoted HTML attrs and <video> src/poster are checked for relative paths.
        for bad_html in (
            "<img src=assets/demo.png alt=demo>",
            "<a href=docs/guide.md>Guide</a>",
            '<video src="demo.mp4" poster="https://host/thumb.png"></video>',
            '<video src="https://host/demo.mp4" poster=thumb.png></video>',
        ):
            with self.subTest(bad_html=bad_html):
                self.assertTrue(
                    any(
                        "must not use relative link or image paths" in err
                        for err in check(f"Summary.\n\n{bad_html}\n\n---\n\n摘要。\n\n{bad_html}")
                    ),
                    bad_html,
                )
        abs_video = '<video src="https://host/demo.mp4" poster="https://host/thumb.png"></video>'
        self.assertEqual(check(f"Summary.\n\n{abs_video}\n\n---\n\n摘要。\n\n{abs_video}"), [])

        # Opening image, opening language switch, and linked language heading are rejected.
        self.assertIn(
            "English release notes must begin with a summary",
            check("![Demo](https://host/demo.png)\n\n---\n\n摘要。"),
        )
        for switch in ("[English](#english) | [中文](#中文)", "**English** · [简体中文](#简体中文)", "[中文](#中文)"):
            with self.subTest(switch=switch):
                errors = check(f"{switch}\n\nSummary.\n\n---\n\n摘要。")
                self.assertTrue(any("language switch" in err for err in errors), errors)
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
        self.assertTrue(any("unclosed HTML comment" in err for err in check(unclosed)))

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
        self.assertTrue(check(ps_en + "\n---\n" + ps_zh.replace("install.ps1", "other.ps1", 2)))

        # folded_section_errors recognizes fence language first token (```text title="...").
        folded_text_title = (
            'Summary.\n\n## Added\n\n```text title="preview"\nhello\n```\n\n'
            "<details><summary>Details</summary>\n\n- Real item.\n\n</details>\n\n"
            '---\n\n摘要。\n\n## 新增功能\n\n```text title="preview"\nhello\n```\n\n'
            "<details><summary>详情</summary>\n\n- 实际条目。\n\n</details>"
        )
        self.assertTrue(any("folds core items" in err for err in check(folded_text_title)))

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
        self.assertIn(
            "template instructions remain",
            check("Summary.\n\n<!-- OPTIONAL: remove before publishing -->\n\n---\n\n摘要。"),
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
        self.assertTrue(any("needs numbered migration steps" in err for err in check(multi_mig_bad)))

        # Duplicate standard category headings are flagged (including Chinese aliases).
        dup_en = (
            "Summary.\n\n## Fixed\n\n- A.\n\n## Fixed\n\n- B.\n\n"
            "---\n\n摘要。\n\n## 问题修复\n\n- A。\n\n## 问题修复\n\n- B。"
        )
        self.assertTrue(any("duplicate category heading" in err for err in check(dup_en)))
        dup_alias = (
            "Summary.\n\n## Changed\n\n- A.\n\n## Fixed\n\n- B.\n\n"
            "---\n\n摘要。\n\n## 行为变更\n\n- A。\n\n## 优化与改进\n\n- B。"
        )
        self.assertTrue(any("duplicate category heading" in err for err in check(dup_alias)))


if __name__ == "__main__":
    unittest.main()
