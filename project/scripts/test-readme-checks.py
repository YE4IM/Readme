"""Regression tests for the README checker."""

import os
import runpy
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory


SCRIPTS = Path(__file__).resolve().parent
CHECK = runpy.run_path(str(SCRIPTS / "check-readme.py"))
ROOT = SCRIPTS.parent
ENGLISH = (ROOT / "docs" / "project.md").read_text(encoding="utf-8")
CHINESE = (ROOT / "docs" / "project-zh-CN.md").read_text(encoding="utf-8")
SWITCH_NAMES = ("project.md", "project-zh-CN.md")


class ReadmeCheckTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._fixture = TemporaryDirectory()
        kit = Path(cls._fixture.name) / "project"
        kit.mkdir()
        (kit.parent / "LICENSE").write_bytes((ROOT.parent / "LICENSE").read_bytes())
        cls._docs_dir = kit / "docs"
        cls._docs_dir.mkdir()
        (kit / "templates").mkdir()
        for source in (ROOT / "templates").glob("*.md"):
            (kit / "templates" / source.name).write_bytes(source.read_bytes())
        guide = ROOT / "project-agent-instructions.md"
        if guide.exists():
            (kit / guide.name).write_bytes(guide.read_bytes())
        examples = ROOT / "examples"
        if examples.exists():
            for src in examples.rglob("*"):
                if src.is_file():
                    dest = kit / "examples" / src.relative_to(examples)
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    dest.write_bytes(src.read_bytes())
        (cls._docs_dir / "assets").mkdir()
        for asset in (ROOT / "assets").glob("*.svg"):
            (cls._docs_dir / "assets" / asset.name).write_bytes(asset.read_bytes())

    @classmethod
    def tearDownClass(cls):
        cls._fixture.cleanup()

    def assertHasError(self, errors, substring):
        self.assertTrue(
            any(substring in error for error in errors),
            f"expected error containing {substring!r}, got {errors!r}",
        )

    def check_pair(self, english, chinese, *, draft=False, fork=False):
        for name, text in zip(SWITCH_NAMES, (english, chinese)):
            (self._docs_dir / name).write_text(text, encoding="utf-8")
        return CHECK["check_pair"](
            self._docs_dir / SWITCH_NAMES[0], self._docs_dir / SWITCH_NAMES[1], "local",
            switch_filenames=SWITCH_NAMES, draft=draft, fork=fork,
        )

    def test_signature_ignores_other_pictures(self):
        example = ROOT / "docs" / "project.md"
        with_picture = ENGLISH + '\n<picture><img src="demo.png" alt="Demo"></picture>\n'
        self.assertEqual(CHECK["signature_errors"]("English", with_picture, "local", example), [])

    def test_signature_picture_must_be_inside_first_link(self):
        example = ROOT / "docs" / "project.md"
        unlinked = ENGLISH.replace("><picture>", "></a><picture>", 1).replace("</picture></a>", "</picture>", 1)
        self.assertHasError(
            CHECK["signature_errors"]("English", unlinked, "local", example),
            "must begin with the signature picture linked to https://opc.fish",
        )

    def test_signature_requires_a_centered_paragraph(self):
        en = ENGLISH.replace("../assets/", "./assets/")
        zh = CHINESE.replace("../assets/", "./assets/")
        unwrapped = en.replace('<p align="center">\n', "", 1).replace("\n</p>", "", 1)
        left_aligned = en.replace('align="center"', 'align="left"', 1)
        self.assertEqual(self.check_pair(en, zh), [])
        for variant in (unwrapped, left_aligned):
            with self.subTest(opening_line=variant.splitlines()[0]):
                self.assertEqual(self.check_pair(variant, zh), [
                    'English signature must be centered in <p align="center">',
                ])

    def test_local_signature_files_must_exist(self):
        with TemporaryDirectory() as directory:
            example = Path(directory) / "README.md"
            errors = CHECK["signature_errors"](
                "English", ENGLISH.replace("../assets/", "./assets/"), "local", example,
            )
        self.assertEqual(len(errors), 2)
        self.assertTrue(all("local signature asset is missing" in error for error in errors))

    def test_signature_source_requires_matching_dark_media(self):
        example = ROOT / "docs" / "project.md"
        broken = ENGLISH.replace("(prefers-color-scheme: dark)", "(prefers-color-scheme: light)", 1)
        self.assertIn("English is missing the dark signature source",
                      CHECK["signature_errors"]("English", broken, "local", example))

    def test_signature_source_cannot_be_commented_out(self):
        example = ROOT / "docs" / "project.md"
        broken = ENGLISH.replace("<source ", "<!-- <source ", 1).replace("><img", "> --><img", 1)
        self.assertIn("English is missing the dark signature source",
                      CHECK["signature_errors"]("English", broken, "local", example))

    def test_templates_reject_incorrect_signature_links(self):
        with TemporaryDirectory() as directory:
            templates = Path(directory)
            for filename in ("readme-template.md", "readme-zh-CN-template.md"):
                original = (ROOT / "templates" / filename).read_text(encoding="utf-8")
                broken = original.replace('href="https://opc.fish"', 'href="https://example.org"', 1)
                (templates / filename).write_text(broken, encoding="utf-8")
            self.assertCountEqual(CHECK["check_templates"](templates), [
                f"{label} template must begin with the signature picture linked to https://opc.fish"
                for label in ("English", "Chinese")
            ])

    def test_template_fields_cannot_swap_sections_or_change_heading_levels(self):
        english = (ROOT / "templates" / "readme-template.md").read_text(encoding="utf-8")
        chinese = (ROOT / "templates" / "readme-zh-CN-template.md").read_text(encoding="utf-8")
        self.assertEqual(CHECK["template_alignment_errors"](english, chinese), [])
        swapped = chinese.replace("{{INSTALL_COMMAND}}", "@@TEMP@@").replace(
            "{{USAGE_SNIPPET}}", "{{INSTALL_COMMAND}}"
        ).replace("@@TEMP@@", "{{USAGE_SNIPPET}}")
        self.assertHasError(
            CHECK["template_alignment_errors"](english, swapped),
            "template section levels, block order or fields differ",
        )
        self.assertHasError(
            CHECK["template_alignment_errors"](english, chinese.replace("## 快速开始", "### 快速开始", 1)),
            "template section levels, block order or fields differ",
        )
        lower = chinese.replace("{{INSTALL_SNIPPET_LANGUAGE}}", "bash", 1)
        self.assertHasError(
            CHECK["template_alignment_errors"](english, lower),
            "template section levels, block order or fields differ",
        )

    def test_code_fences_catch_template_fields_but_allow_foreign_syntax(self):
        en = ENGLISH.replace("../assets/", "./assets/") + "\n~~~~jinja\n{{ item }}\n~~~~\n"
        zh = CHINESE.replace("../assets/", "./assets/")
        self.assertEqual(self.check_pair(en, zh), [])
        invalid = en.replace("{{ item }}", "{{QUICK_START_COMMANDS}}")
        self.assertTrue(any("{{QUICK_START_COMMANDS}}" in error for error in self.check_pair(invalid, zh)))

    def test_editorial_todos_require_draft_mode(self):
        en = ENGLISH.replace("../assets/", "./assets/") + "\n~~~text\n{{TODO: verify}}\n~~~\n"
        zh = CHINESE.replace("../assets/", "./assets/") + "\n{{TODO: 核实}}\n"
        self.assertEqual(len(self.check_pair(en, zh)), 2)
        self.assertEqual(self.check_pair(en, zh, draft=True), [])

    def test_bilingual_commands_allow_local_comments_and_prompt_output(self):
        english = """## Installation

~~~bash
# Install the package
example install --profile "a # b" # Keep defaults
~~~

## Quick Start

~~~console
$ example --output json
Wrote a report
~~~
"""
        chinese = """## 安装

~~~bash
# 安装包
example install --profile "a # b" # 保留默认值
~~~

## 快速开始

~~~console
$ example --output json
已写出报告
~~~
"""
        self.assertEqual(CHECK["command_errors"](english, chinese), [])
        changed = chinese.replace("--output json", "--output text").replace("--profile", "--mode")
        errors = CHECK["command_errors"](english, changed)
        self.assertEqual(len(errors), 2)
        self.assertTrue(errors[0].startswith("installation commands differ between English and Chinese (block #1"))
        self.assertTrue(errors[1].startswith("quick start commands differ between English and Chinese (block #1"))

    def test_fenced_example_headings_do_not_change_section(self):
        english = "## Quick Start\n~~~text\n## Output\n~~~\n~~~sh\nexample run\n~~~"
        chinese = "## 快速开始\n~~~sh\nexample run\n~~~\n## 用法\n~~~sh\nexample info\n~~~"
        self.assertEqual(CHECK["command_errors"](english, chinese), [])
        self.assertHasError(
            CHECK["command_errors"](english, chinese.replace("example run\n", "")),
            "quick start commands differ",
        )

    def test_language_switch_must_be_visible_immediately_after_title(self):
        en = ENGLISH.replace("../assets/", "./assets/")
        zh = CHINESE.replace("../assets/", "./assets/")
        line = "[**English**](./project.md) | [中文](./project-zh-CN.md)"
        for replacement in (f"<!-- {line} -->", f"~~~md\n{line}\n~~~", f"An introduction.\n\n{line}"):
            with self.subTest(replacement=replacement):
                self.assertTrue(any("visible English language switch" in error
                                    for error in self.check_pair(en.replace(line, replacement), zh)))
        self.assertTrue(any("link relatively to both README files" in error for error in
                            self.check_pair(en.replace("./project-zh-CN.md", "./project.md", 1), zh)))

    def test_inline_comment_delimiters_do_not_hide_following_links(self):
        en = ENGLISH.replace("../assets/", "./assets/")
        zh = CHINESE.replace("../assets/", "./assets/")
        text = en + "\nWrite `<!--` to begin a comment.\n\n[Guide](./missing.md)"
        self.assertTrue(any("missing path" in error for error in self.check_pair(text, zh)))
        self.assertFalse(self.check_pair(text.replace("./missing.md", "./project.md"), zh))

    def test_navigation_checks_relative_files_and_localized_anchors(self):
        en = ENGLISH.replace("../assets/", "./assets/")
        zh = CHINESE.replace("../assets/", "./assets/")
        en += "\n[Start](#quick-start) · [Chinese](./project-zh-CN.md#快速开始)\n"
        self.assertEqual(self.check_pair(en, zh), [])
        broken = en.replace("#quick-start", "#no-such-heading")
        broken += "\n[missing][doc]\n\n[doc]: ../missing%20file.md\n"
        errors = self.check_pair(broken, zh)
        self.assertTrue(any("missing heading" in error for error in errors))
        self.assertTrue(any("missing path" in error for error in errors))

    def test_fence_languages_and_command_block_boundaries_must_match(self):
        english = "## Installation\n~~~bash\necho ok\n~~~"
        chinese = "## 安装\n~~~pwsh\necho ok\n~~~"
        self.assertHasError(
            CHECK["command_errors"](english, chinese),
            "installation commands differ between English and Chinese (block #1 language: bash vs pwsh)",
        )
        self.assertHasError(
            CHECK["command_errors"](english.replace("bash", "python"), chinese.replace("pwsh", "ruby")),
            "installation commands differ between English and Chinese (block #1 language: python vs ruby)",
        )
        one_block = english.replace("echo ok", "echo ok\necho again")
        two_blocks = english + "\n~~~bash\necho again\n~~~"
        self.assertHasError(
            CHECK["command_errors"](one_block, two_blocks),
            "installation commands differ between English and Chinese (block #1 commands differ)",
        )
        self.assertHasError(
            CHECK["command_errors"](english, two_blocks),
            "installation commands differ between English and Chinese (English 1 block(s) vs Chinese 2 block(s))",
        )

    def test_inline_syntax_and_example_secret_values_are_allowed(self):
        en = ENGLISH.replace("../assets/", "./assets/")
        zh = CHINESE.replace("../assets/", "./assets/")
        inline = chr(96) + "{{ item }}" + chr(96)
        example = '\n~~~bash\nTOKEN="YOUR_API_TOKEN"\n~~~\n'
        en += f"\nUse {inline}.\n" + example
        self.assertEqual(self.check_pair(en, zh), [])
        self.assertHasError(self.check_pair(en.replace("{{ item }}", "{{QUICK_START_COMMANDS}}"), zh), "{{QUICK_START_COMMANDS}}")
        self.assertHasError(self.check_pair(en.replace("{{ item }}", "{{TODO: verify}}"), zh), "editorial TODO")
        self.assertHasError(self.check_pair(en.replace("YOUR_API_TOKEN", "live_private_token_123"), zh), "possible secret assignment")
        fake_token = "ghp_" + "X" * 36
        self.assertHasError(CHECK["secret_errors"]("English", fake_token), "matches a live-secret pattern")


    def test_templates_use_the_actual_shell_for_command_examples(self):
        for path in sorted((ROOT / "templates").glob("readme*-template.md")):
            template = path.read_text(encoding="utf-8")
            for field in ("INSTALL_SNIPPET_LANGUAGE", "QUICK_START_SNIPPET_LANGUAGE"):
                guidance = next(line for line in template.splitlines() if line.startswith(field))
                self.assertIn("powershell", guidance, path.name)
            self.assertIn("```{{TEST_SNIPPET_LANGUAGE}}\n{{TEST_COMMAND}}", template)
        snippet = "\n\n```powershell\nGet-Item .\n```"
        english, chinese = "## Quick Start" + snippet, "## 快速开始" + snippet
        self.assertEqual(CHECK["command_errors"](english, chinese), [])
        self.assertHasError(
            CHECK["command_errors"](english, chinese.replace("powershell", "bash")),
            "quick start commands differ between English and Chinese (block #1 language: powershell vs bash)",
        )


    def test_template_logo_with_real_local_image(self):
        rendered = []
        for path, example in zip(("readme-template.md", "readme-zh-CN-template.md"), (ENGLISH, CHINESE)):
            source = (ROOT / "templates" / path).read_text(encoding="utf-8")
            switch = next(line for line in source.splitlines() if "./README-zh-CN.md)" in line)
            self.assertLess(source.index(switch), source.index("{{LOGO_PATH}}"))
            logo = next(line for line in source.splitlines() if "{{LOGO_PATH}}" in line)
            image = logo.replace("{{LOGO_PATH}}", "./assets/opc-fish-project-signature.svg").replace("{{PROJECT_NAME}}", "Example")
            header = example.replace("../assets/", "./assets/").split("\n\n", 3)
            rendered.append("\n\n".join([*header[:3], image, header[3]]))
        self.assertEqual(self.check_pair(*rendered), [])
        missing_en = rendered[0].replace('src="./assets/opc-fish-project-signature.svg" alt="Example', 'src="missing.svg" alt="Example')
        missing_zh = rendered[1].replace('src="./assets/opc-fish-project-signature.svg" alt="Example', 'src="missing.svg" alt="Example')
        missing_errs = self.check_pair(missing_en, missing_zh)
        self.assertHasError(missing_errs, "links to missing path: missing.svg")
        self.assertFalse(any("content images differ" in e for e in missing_errs), missing_errs)

    def test_core_sections_cannot_be_folded_into_details(self):
        en = ENGLISH.replace("../assets/", "./assets/")
        zh = CHINESE.replace("../assets/", "./assets/")
        folded = "<details>\n<summary>Steps</summary>\n\n## Quick Start\n\n1. Run it.\n\n</details>\n\n"
        errors = self.check_pair(en.replace("## Quick Start", folded.rstrip("\n"), 1), zh)
        self.assertEqual(errors, ["English folds Quick Start into <details>; Installation and Quick Start must stay expanded"])
        folded_zh = "<details>\n<summary>安装步骤</summary>\n\n### 安装\n\nRun it.\n\n</details>\n\n"
        self.assertIn("Chinese folds 安装 into <details>; Installation and Quick Start must stay expanded",
                      self.check_pair(en, zh.replace("## 检查", folded_zh + "## 检查", 1)))
        secondary = (
            "\n<details>\n<summary>Extra platforms</summary>\n\n### Notes\n\n- a\n\n</details>\n"
            "\n```html\n<details>\n## Quick Start\n</details>\n```\n"
            "\nUse `<details>` for secondary material.\n"
        )
        self.assertEqual(self.check_pair(en + secondary, zh + secondary), [])

    def test_primary_steps_must_be_visible_under_an_expanded_heading(self):
        en = ENGLISH.replace("../assets/", "./assets/").split("## Quick Start")[0]
        zh = CHINESE.replace("../assets/", "./assets/").split("## 快速开始")[0]
        command = "~~~sh\ntool run\n~~~"
        steps = "<details>\n<summary>Steps</summary>\n\n" + command + "\n\n</details>"
        for heading, translation in (("Quick Start", "快速开始"), ("Installation", "安装")):
            for outside in ("", "Follow these steps:\n", "Run the following command.\n", "<!-- internal note -->\n"):
                with self.subTest(heading=heading, outside=outside):
                    result = self.check_pair(en + f"## {heading}\n\n{outside}{steps}",
                                             zh + f"## {translation}\n\n{outside}{steps}")
                    self.assertTrue(any("fold" in error for error in result), result)
            for outside in (command, "1. Open the guide.", "[Open the guide](./project.md)"):
                with self.subTest(heading=heading, outside=outside):
                    self.assertEqual(self.check_pair(en + f"## {heading}\n\n{outside}\n\n{steps}",
                                                     zh + f"## {translation}\n\n{outside}\n\n{steps}"), [])
        setext_folded = self.check_pair(en + "Quick Start\n-----------\n\n" + steps,
                                        zh + "快速开始\n--------\n\n" + steps)
        self.assertHasError(setext_folded, "English folds the steps under Quick Start into <details>")
        self.assertHasError(setext_folded, "Chinese folds the steps under 快速开始 into <details>")

    def test_template_instruction_comments_cannot_remain(self):
        en = ENGLISH.replace("../assets/", "./assets/")
        zh = CHINESE.replace("../assets/", "./assets/")
        for template in sorted((ROOT / "templates").glob("readme*-template.md")):
            comments = CHECK["COMMENT"].findall(template.read_text(encoding="utf-8"))
            for comment in comments:
                with self.subTest(template=template.name, comment=comment[:40]):
                    left = f"<!--\n{comment.strip()}\n-->\n\n"
                    self.assertTrue(any("still contains a template instruction comment" in error
                                        for error in self.check_pair(left + en, zh)))
        self.assertEqual(self.check_pair(en + "\n<!-- Reviewed on 2026-11-26. -->\n", zh), [])
        self.assertEqual(self.check_pair(en + "\nWrite `<!--` to open a comment.\n", zh), [])

    def test_unquoted_secret_assignments_are_caught(self):
        en = ENGLISH.replace("../assets/", "./assets/")
        zh = CHINESE.replace("../assets/", "./assets/")
        for snippet in ("~~~bash\nAPI_KEY=sk-live-abcdefghijklmnop\n~~~", "~~~bash\nTOKEN='abcdefgh12345678'\n~~~",
                        "~~~bash\npassword: hunter2-hunter2-hunter2\n~~~"):
            with self.subTest(snippet=snippet):
                errors = self.check_pair(en + "\n" + snippet, zh)
                self.assertTrue(any("English matches a possible secret assignment (line " in e for e in errors), errors)
        allowed = "~~~bash\nAPI_KEY=YOUR_API_KEY\nexport TOKEN=$API_TOKEN\nPASSWORD=\n~~~"
        self.assertEqual(self.check_pair(en + "\n" + allowed, zh), [])
        self.assertEqual(CHECK["secret_errors"]("English", "The token is read from the environment. secret: none"), [])

    def test_badge_rows(self):
        rows = {}
        for kind, value in (("License", "MIT"), ("Version", "1.5.0-rc.1"),
                            ("Language", "TypeScript"), ("Platform", "Browser Extension"),
                            ("Source", "Repository")):
            image = CHECK["badge_url"](kind, value)
            rows[kind] = f"[![{kind}: {value}]({image})](https://example.org/repo)"
        license, version, language, platform, source = rows.values()
        four = " ".join([license, version, language, platform])
        header = "# Example\n\n[**English**](./README.md) | [中文](./README-zh-CN.md)\n\nDescription.\n\n"

        def problems(row):
            return CHECK["check_badges"]("English", header + row)[1]

        for row in (license, source, four, version + " " + platform,
                    license + "\n\n[![Demo](demo.png)](demo.html)"):
            self.assertEqual(problems(row), [])
        invalid = [
            ("", "needs 1–4 badges after its description (found 0)"),
            (four + " " + source, "needs 1–4 badges after its description (found 5)"),
            (license + " " + license, "badge categories must be unique and in standard order"),
            (language + " " + version, "badge categories must be unique and in standard order"),
            (license + " " + source, "Source must be the only badge"),
            (license + "  " + version, "badges must share one line separated by single spaces"),
            (license + "\n" + version, "badges must share one line separated by single spaces"),
            (license + "\n\n" + version, "badge outside the required row"),
            (platform.replace("Browser Extension", "Chrome"), "unsupported Platform value: Chrome"),
            (license.replace("License:", "CI:"), "invalid badge label: CI: MIT"),
            (source.replace("Repository", "Repo"), "Source must display Repository"),
            (source.replace("https://example.org/repo", "./"), "Source must link to the repository homepage"),
            ("<!-- " + license + " -->", "badges must share one line separated by single spaces"),
            (chr(96) + license + chr(96), "needs 1–4 badges after its description (found 0)"),
            ("## Overview\n\n" + license, "needs 1–4 badges after its description (found 0)"),
            (license.replace(CHECK["badge_url"]("License", "MIT"), "./badges/license.svg"), "expected static Shields.io URL"),
            (license.replace("img.shields.io", "example.org"), "expected static Shields.io URL"),
            (license.replace("-MIT-", "-ISC-"), "expected static Shields.io URL"),
            (license.replace("2563EB", "000000"), "expected static Shields.io URL"),
            (license.replace("1F2A37", "ffffff"), "expected static Shields.io URL"),
            (license.replace("style=flat", "style=plastic"), "expected static Shields.io URL"),
            (license.replace("?style", "?logo=git&style"), "expected static Shields.io URL"),
        ]
        for row, expected_err in invalid:
            with self.subTest(row=row):
                self.assertHasError(problems(row), expected_err)

    def test_static_badge_urls(self):
        for kind, value, expected in (
            ("License", "Apache-2.0", "License-Apache--2.0-2563EB"),
            ("Version", "1.0-rc.1+test_2", "Version-1.0--rc.1%2Btest__2-D9381E"),
            ("Language", "C#", "Language-C%23-0E8274"),
            ("Platform", "Browser Extension", "Platform-Browser%20Extension-C6286B"),
            ("Source", "Repository", "Source-Repository-555555"),
        ):
            with self.subTest(kind=kind):
                self.assertEqual(CHECK["badge_url"](kind, value),
                                 f"https://img.shields.io/badge/{expected}?style=flat&labelColor=1F2A37")

    def test_bilingual_badge_markdown_and_hidden_examples(self):
        en = ENGLISH.replace("../assets/", "./assets/")
        zh = CHINESE.replace("../assets/", "./assets/")
        row = next(line for line in en.splitlines() if line.startswith("[![License:"))
        mismatch = zh.replace(row, row.replace("../../LICENSE", "../.././LICENSE"))
        self.assertTrue(
            any(e.startswith("badge Markdown differs between English and Chinese") for e in self.check_pair(en, mismatch))
        )
        for example in ("<!-- " + row + " -->", chr(96) + row + chr(96), "~~~md\n" + row + "\n~~~"):
            self.assertTrue(any("found 0" in e for e in self.check_pair(en.replace(row, example), zh)))
            self.assertEqual(self.check_pair(en + "\n" + example, zh), [])

    def test_setext_commands_and_shell_continuation_and_inline_fences(self):
        en = ENGLISH.replace("../assets/", "./assets/")
        zh = CHINESE.replace("../assets/", "./assets/")
        # Setext headings are tracked by section_commands (both entering and closing sections).
        setext_en = "Quick Start\n-----------\n\n~~~bash\necho a\n~~~\n"
        setext_zh = "快速开始\n--------\n\n~~~bash\necho b\n~~~\n"
        setext_errors = CHECK["command_errors"](setext_en, setext_zh)
        self.assertEqual(len(setext_errors), 1)
        self.assertTrue(setext_errors[0].startswith("quick start commands differ between English and Chinese ("))
        closed_en = "## Quick Start\n\n~~~bash\necho ok\n~~~\n\nUsage\n-----\n\n~~~bash\necho en\n~~~\n"
        closed_zh = "## 快速开始\n\n~~~bash\necho ok\n~~~\n\n用法\n----\n\n~~~bash\necho zh\n~~~\n"
        self.assertEqual(CHECK["command_errors"](closed_en, closed_zh), [])
        # Backticks in POSIX console commands are command substitution, not line continuation.
        bt_en = "## Quick Start\n\n~~~console\n$ echo `whoami`\nhello\n~~~\n"
        bt_zh = "## 快速开始\n\n~~~console\n$ echo `whoami`\n你好\n~~~\n"
        self.assertEqual(CHECK["command_errors"](bt_en, bt_zh), [])
        # Inline triple-backtick code span at start of line does not swallow following content.
        inline_bt = en + "\n```foo``` is inline.\n\n[Broken](./missing.md)\n"
        self.assertTrue(any("missing path" in e for e in self.check_pair(inline_bt, zh)))
        # Inline code HTML comments and non-template HTML comments with foreign {{ syntax }} do not false-positive.
        allowed = en + "\nUse `<!-- OPTIONAL: custom -->`.\n\n<!-- Jinja {{ item }} -->\n"
        self.assertEqual(self.check_pair(allowed, zh), [])
        # Setext heading immediately after switch cannot pose as the description before badges.
        header = "# Example\n\n[**English**](./README.md) | [中文](./README-zh-CN.md)\n\nOverview\n--------\n\n"
        badge = f"[![License: MIT]({CHECK['badge_url']('License', 'MIT')})](./LICENSE)"
        self.assertHasError(
            CHECK["check_badges"]("English", header + badge)[1],
            "needs 1–4 badges after its description (found 0)",
        )

    def test_subdirectory_local_signature_paths(self):
        badge = f"[![License: MIT]({CHECK['badge_url']('License', 'MIT')})](../../LICENSE)"
        en = (
            '<p align="center">\n'
            '<a href="https://opc.fish" title="OPC.FISH Project."><picture>'
            '<source media="(prefers-color-scheme: dark)" srcset="../../assets/opc-fish-project-signature-dark.svg">'
            '<img src="../../assets/opc-fish-project-signature.svg" alt="OPC.FISH Project" width="720">'
            '</picture></a>\n</p>\n\n'
            '# cli\n\n[**English**](./README.md) | [中文](./README-zh-CN.md)\n\n'
            f'CLI package.\n\n{badge}\n'
        )
        zh = (
            '<p align="center">\n'
            '<a href="https://opc.fish" title="OPC.FISH Project."><picture>'
            '<source media="(prefers-color-scheme: dark)" srcset="../../assets/opc-fish-project-signature-dark.svg">'
            '<img src="../../assets/opc-fish-project-signature.svg" alt="OPC.FISH 项目署名" width="720">'
            '</picture></a>\n</p>\n\n'
            '# cli\n\n[English](./README.md) | [**中文**](./README-zh-CN.md)\n\n'
            f'命令行包。\n\n{badge}\n'
        )
        with TemporaryDirectory() as directory:
            repo = Path(directory)
            (repo / "LICENSE").write_text("MIT", encoding="utf-8")
            (repo / "assets").mkdir()
            for asset in (ROOT / "assets").glob("*.svg"):
                (repo / "assets" / asset.name).write_bytes(asset.read_bytes())
            sub = repo / "packages" / "cli"
            sub.mkdir(parents=True)
            en_path = sub / "README.md"
            zh_path = sub / "README-zh-CN.md"
            en_path.write_text(en, encoding="utf-8")
            zh_path.write_text(zh, encoding="utf-8")
            self.assertEqual(CHECK["check_pair"](en_path, zh_path, "local"), [])
            # Non-assets directory is rejected.
            (repo / "images").mkdir()
            for asset in (ROOT / "assets").glob("*.svg"):
                (repo / "images" / asset.name).write_bytes(asset.read_bytes())
            en_path.write_text(en.replace("../../assets/", "../../images/"), encoding="utf-8")
            self.assertTrue(any("missing the light signature src" in e for e in CHECK["check_pair"](en_path, zh_path, "local")))
            # Bilingual mismatch when both paths exist locally in different directories is caught.
            (sub / "assets").mkdir()
            for asset in (ROOT / "assets").glob("*.svg"):
                (sub / "assets" / asset.name).write_bytes(asset.read_bytes())
            en_path.write_text(en, encoding="utf-8")
            zh_path.write_text(zh.replace("../../assets/", "./assets/"), encoding="utf-8")
            errors = CHECK["check_pair"](en_path, zh_path, "local")
            self.assertIn("local signature light asset differs between English and Chinese", errors)
            self.assertIn("local signature dark asset differs between English and Chinese", errors)
            # Missing target file in ../../assets/ fails.
            (repo / "assets" / "opc-fish-project-signature.svg").unlink()
            zh_path.write_text(zh, encoding="utf-8")
            missing_errors = CHECK["check_pair"](en_path, zh_path, "local")
            self.assertTrue(any("local signature asset is missing" in e for e in missing_errors), missing_errors)

    def test_source_srcset_and_explicit_reference_link_definitions(self):
        en = ENGLISH.replace("../assets/", "./assets/")
        zh = CHINESE.replace("../assets/", "./assets/")
        # <source srcset> checks relative paths with 1x/2x descriptors, including comma-tight candidates and comma-bearing URLs.
        zh_pic = (
            '\n<picture><source media="(prefers-color-scheme: dark)" '
            'srcset="./assets/opc-fish-project-signature-dark.svg 1x, ./assets/opc-fish-project-signature-dark.svg 2x">'
            '<img src="./assets/opc-fish-project-signature.svg" alt="演示"></picture>\n'
        )
        bad_srcset = en + '\n<picture><source media="(prefers-color-scheme: dark)" srcset="./assets/opc-fish-project-signature-dark.svg 1x, ./missing-2x.png 2x"><img src="./assets/opc-fish-project-signature.svg" alt="Demo"></picture>\n'
        self.assertTrue(any("missing path: ./missing-2x.png" in e for e in self.check_pair(bad_srcset, zh + zh_pic)))
        tight_bad_srcset = bad_srcset.replace(" 1x, ./missing-2x.png", " 1x,./missing-2x.png")
        self.assertTrue(any("missing path: ./missing-2x.png" in e for e in self.check_pair(tight_bad_srcset, zh + zh_pic)))
        good_srcset = bad_srcset.replace("./missing-2x.png", "./assets/opc-fish-project-signature-dark.svg")
        self.assertEqual(self.check_pair(good_srcset, zh + zh_pic), [])
        comma_url_srcset = (
            en
            + '\n<picture><source srcset="https://example.com/w_400,c_scale/demo.png 1x, ./assets/opc-fish-project-signature-dark.svg 2x">'
            '<source srcset="https://example.com/w_400,c_scale/demo.png, ./assets/opc-fish-project-signature-dark.svg">'
            '<img src="./assets/opc-fish-project-signature.svg" alt="Demo"></picture>\n'
        )
        zh_comma_pic = (
            '\n<picture><source srcset="https://example.com/w_400,c_scale/demo.png 1x, ./assets/opc-fish-project-signature-dark.svg 2x">'
            '<source srcset="https://example.com/w_400,c_scale/demo.png, ./assets/opc-fish-project-signature-dark.svg">'
            '<img src="./assets/opc-fish-project-signature.svg" alt="演示"></picture>\n'
        )
        self.assertEqual(self.check_pair(comma_url_srcset, zh + zh_comma_pic), [])
        # Explicit full and collapsed reference links without definitions fail.
        for link in ("[Guide][missing]", "[missing][]", "[![Badge](./assets/opc-fish-project-signature.svg)][missing]"):
            with self.subTest(link=link):
                errors = self.check_pair(en + f"\n{link}\n", zh)
                self.assertTrue(any("missing reference link definition: missing" in e for e in errors), errors)
        # Defined references, adjacent inline links, shortcut brackets, alerts, task lists, and code examples do not fail.
        valid_en = en + (
            "\n[Guide][doc] and [doc][] and [plain] and [Section 1][Guide](./project.md).\n\n"
            "> [!NOTE]\n> Keep reading.\n\n- [ ] Task item\n\n"
            "`[Guide][missing]`\n\n~~~md\n[missing][]\n~~~\n\n[doc]: ./project.md\n"
        )
        valid_zh = zh + "\n> [!NOTE]\n> 继续阅读。\n"
        self.assertEqual(self.check_pair(valid_en, valid_zh), [])

    def test_bash_append_redirect_and_batch_comments(self):
        self.assertEqual(
            CHECK["shell_commands"](["echo start", "cat <<EOF \\", "  >> out.txt"], "bash"),
            ["echo start", "cat <<EOF \\", ">> out.txt"],
        )
        en = "## Quick Start\n\n```bat\nREM Install deps\n:: Check version\ntool --version\n```"
        zh = "## 快速开始\n\n```bat\nREM 安装依赖\n:: 检查版本\ntool --version\n```"
        self.assertEqual(CHECK["command_errors"](en, zh), [])
        self.assertHasError(
            CHECK["command_errors"](en, zh.replace("tool --version", "tool --help")),
            "quick start commands differ",
        )

    def test_bilingual_structure_alerts_images_empty_headings_and_extra_commands(self):
        en = ENGLISH.replace("../assets/", "./assets/")
        zh = CHINESE.replace("../assets/", "./assets/")
        self.assertTrue(any("English heading has no visible content: Empty (line " in e for e in self.check_pair(en + "\n## Empty\n", zh + "\n## 空节\n")))
        self.assertEqual(
            self.check_pair(en + "\n## Parent\n\n### Child\n\nText.\n", zh + "\n## 父节\n\n### 子节\n\n正文。\n"),
            [],
        )
        self.assertTrue(
            any(
                e.startswith("section count, heading levels, or standard section order differ between English and Chinese (")
                for e in self.check_pair(en + "\n## Features\n\n- Fast.\n", zh)
            )
        )
        self.assertTrue(
            any(
                e.startswith("alert blocks differ between English and Chinese (")
                for e in self.check_pair(en + "\n> [!NOTE]\n> Caution.\n", zh)
            )
        )
        self.assertTrue(
            any(
                e.startswith("content images differ between English and Chinese (")
                for e in self.check_pair(en + "\n![Demo](./assets/opc-fish-project-signature.svg)\n", zh)
            )
        )
        usage_en = en + "\n## Usage\n\n```bash\ntool run --ok\n```\n"
        usage_zh = zh + "\n## 用法\n\n```bash\ntool run --bad\n```\n"
        self.assertTrue(any("usage commands differ between English and Chinese (" in e for e in self.check_pair(usage_en, usage_zh)))
        tests_en = en + "\n## Tests\n\n```bash\npytest -q\n```\n"
        tests_zh = zh + "\n## 测试\n\n```bash\npytest -v\n```\n"
        self.assertTrue(any("tests commands differ between English and Chinese (" in e for e in self.check_pair(tests_en, tests_zh)))

    def test_uncommented_directives_and_expanded_secrets(self):
        en = ENGLISH.replace("../assets/", "./assets/")
        zh = CHINESE.replace("../assets/", "./assets/")
        for directive in ("OPTIONAL: Features.", "REQUIRED: Signature.", "To enable: remove markers.", "启用：去掉标记。"):
            with self.subTest(directive=directive):
                self.assertTrue(
                    any("English still contains uncommented template instructions (line " in e for e in self.check_pair(en + f"\n{directive}\n", zh))
                )
        self.assertEqual(self.check_pair(en + "\nOptional: extra step.\n", zh), [])
        for secret, expected_err in (
            ("DATABASE_URL=postgres://admin:SuperSecretPass99@db.example.com/app", "connection string with embedded credentials"),
            ("-----BEGIN CERTIFICATE-----", "live-secret pattern"),
            ("gho_" + "A" * 30, "live-secret pattern"),
            ("sk-live-" + "B" * 24, "live-secret pattern"),
            ("AIza" + "C" * 35, "live-secret pattern"),
        ):
            with self.subTest(secret=secret[:20]):
                self.assertHasError(CHECK["secret_errors"]("English", secret), expected_err)
        self.assertEqual(
            CHECK["secret_errors"]("English", "DATABASE_URL=postgres://user:YOUR_PASSWORD@localhost/app"),
            [],
        )

    def test_draft_badge_todos_setext_list_guard_and_command_aliases(self):
        en = ENGLISH.replace("../assets/", "./assets/")
        zh = CHINESE.replace("../assets/", "./assets/")
        en_row = next(line for line in en.splitlines() if line.startswith("[![License:"))
        zh_row = next(line for line in zh.splitlines() if line.startswith("[![License:"))
        en_draft_slot = en.replace(en_row, "{{TODO: verify badges}}", 1)
        zh_draft_slot = zh.replace(zh_row, "{{TODO: 核实徽章}}", 1)
        draft_slot_errs = self.check_pair(en_draft_slot, zh_draft_slot, draft=False)
        self.assertHasError(draft_slot_errs, "editorial TODO")
        self.assertHasError(draft_slot_errs, "needs 1–4 badges")
        self.assertEqual(self.check_pair(en_draft_slot, zh_draft_slot, draft=True), [])

        badge_todo_en = f"[![License: MIT]({CHECK['badge_url']('License', 'MIT')})]" + "({{TODO: verify license}})"
        badge_todo_zh = f"[![License: MIT]({CHECK['badge_url']('License', 'MIT')})]" + "({{TODO: 核实许可证}})"
        badge_todo_errs = self.check_pair(en.replace(en_row, badge_todo_en, 1), zh.replace(zh_row, badge_todo_zh, 1), draft=False)
        self.assertHasError(badge_todo_errs, "editorial TODO")
        self.assertEqual(self.check_pair(en.replace(en_row, badge_todo_en, 1), zh.replace(zh_row, badge_todo_zh, 1), draft=True), [])

        # List item before --- is not a Setext heading.
        with_hr = en + "\n- First item\n---\n"
        self.assertNotIn("first-item", CHECK["heading_anchors"](with_hr))
        # Command heading aliases work for both command parity and folding checks.
        self.assertHasError(
            CHECK["command_errors"](
                "## Install\n```sh\npip install x\n```\n## Getting Started\n```sh\nx run\n```",
                "## 安装方式\n```sh\npip install x\n```\n## 快速上手\n```sh\nx fail\n```",
            ),
            "quick start commands differ",
        )
        self.assertHasError(
            CHECK["folded_section_errors"](
                "English",
                "## Getting Started\n\n<details>\n<summary>Steps</summary>\n\n```sh\nx run\n```\n\n</details>",
            ),
            "folds the steps under Getting Started into <details>",
        )

    def test_fork_requires_acknowledgments_with_shared_external_upstream_link(self):
        en = ENGLISH.replace("../assets/", "./assets/")
        zh = CHINESE.replace("../assets/", "./assets/")
        # Missing Acknowledgments/致谢 fails only when --fork is set.
        self.assertEqual(self.check_pair(en, zh, fork=False), [])
        missing = self.check_pair(en, zh, fork=True)
        self.assertIn("English must include an Acknowledgments/致谢 section when --fork is set", missing)
        self.assertIn("Chinese must include an Acknowledgments/致谢 section when --fork is set", missing)

        # Valid inline Markdown link (including trailing-slash and case normalization + extra localized link).
        en_ok = en + "\n## Acknowledgments\n\nThanks to [Upstream](https://GITHUB.com/example/upstream/) and [docs](https://example.org/en).\n"
        zh_ok = zh + "\n## 致谢\n\n感谢 [Upstream](https://github.com/example/upstream) 及其作者与维护者，参考[文档](https://example.org/zh)。\n"
        self.assertEqual(self.check_pair(en_ok, zh_ok, fork=True), [])

        # British spelling, Setext heading, subheading, HTML <a>, autolink, reference-style links, and linked images.
        zh_sub = zh + "\n## 致谢\n\n### 上游项目\n\n感谢 [Upstream](https://github.com/example/upstream)。\n"
        zh_notes = zh + "\n## 致谢\n\n感谢 [Upstream](https://github.com/example/upstream)。\n\n## 说明\n\n补充说明。\n"
        zh_img = zh + "\n## 致谢\n\n感谢 [![Upstream](https://example.com/badge.png)](https://github.com/example/upstream)。\n"
        variants = (
            (en + "\n## Acknowledgements\n\nThanks to [Upstream](https://github.com/example/upstream).\n", zh_ok),
            (en + "\nAcknowledgments\n---------------\n\nThanks to [Upstream](https://github.com/example/upstream).\n", zh_ok),
            (en + "\n## Acknowledgments\n\n### Upstream\n\nThanks to [Upstream](https://github.com/example/upstream).\n", zh_sub),
            (en + '\n## Acknowledgments\n\nThanks to <a href="https://github.com/example/upstream">Upstream</a>.\n', zh_ok),
            (en + "\n## Acknowledgments\n\nThanks to <https://github.com/example/upstream>.\n", zh_ok),
            (en + "\n## Acknowledgments\n\nThanks to [Upstream][up].\n\n## Notes\n\nExtra info.\n\n[up]: https://github.com/example/upstream\n", zh_notes),
            (en + "\n## Acknowledgments\n\nThanks to [up].\n\n[up]: https://github.com/example/upstream\n", zh_ok),
            (en + "\n## Acknowledgments\n\nThanks to [![Upstream](https://example.com/badge.png)](https://github.com/example/upstream).\n", zh_img),
            (en + "\n## Acknowledgments\n\nThanks to [![Upstream](https://example.com/badge.png)][up].\n\n[up]: https://github.com/example/upstream\n", zh_img),
        )
        for variant, target_zh in variants:
            with self.subTest(variant=variant.splitlines()[-1]):
                self.assertEqual(self.check_pair(variant, target_zh, fork=True), [])

        # Reject relative links, anchors, image-only external URLs, comments, inline code, and fenced code.
        non_links = (
            "See [license](../../LICENSE).",
            "See [overview](#overview).",
            "![Logo](https://github.com/example/upstream/logo.png)",
            '<img src="https://github.com/example/upstream/logo.png" alt="Logo">',
            "<!-- https://github.com/example/upstream -->\nThanks.",
            "See `https://github.com/example/upstream`.",
            "```text\nhttps://github.com/example/upstream\n```",
            "Thanks to the upstream project.\n\n[up]: https://github.com/example/upstream",
        )
        for content in non_links:
            with self.subTest(content=content):
                errors = self.check_pair(
                    en + f"\n## Acknowledgments\n\n{content}\n",
                    zh + "\n## 致谢\n\n感谢 [Upstream](https://github.com/example/upstream)。\n",
                    fork=True,
                )
                self.assertIn(
                    "English Acknowledgments/致谢 section needs an external upstream link when --fork is set",
                    errors,
                )

        # Reject mismatched upstream URLs between English and Chinese.
        en_mismatch = en + "\n## Acknowledgments\n\nThanks to [Upstream](https://github.com/example/alpha).\n"
        zh_mismatch = zh + "\n## 致谢\n\n感谢 [Upstream](https://github.com/example/beta)。\n"
        self.assertIn(
            "Acknowledgments/致谢 sections must share at least one external upstream link "
            "between English and Chinese when --fork is set",
            self.check_pair(en_mismatch, zh_mismatch, fork=True),
        )
        # Disjoint non-empty URLs still fail even in --draft mode.
        self.assertIn(
            "Acknowledgments/致谢 sections must share at least one external upstream link "
            "between English and Chinese when --fork is set",
            self.check_pair(en_mismatch, zh_mismatch, fork=True, draft=True),
        )

    def test_fork_draft_mode_allows_todos_but_still_requires_section(self):
        en = ENGLISH.replace("../assets/", "./assets/")
        zh = CHINESE.replace("../assets/", "./assets/")
        # Missing section still fails even with --draft.
        missing_draft = self.check_pair(en, zh, fork=True, draft=True)
        self.assertIn("English must include an Acknowledgments/致谢 section when --fork is set", missing_draft)
        self.assertIn("Chinese must include an Acknowledgments/致谢 section when --fork is set", missing_draft)

        # TODO in prose or link destination is allowed with --fork --draft, rejected without --draft.
        en_todo = en + "\n## Acknowledgments\n\nThanks to Upstream ({{TODO: verify upstream URL}}).\n"
        zh_todo = zh + "\n## 致谢\n\n感谢 [Upstream]({{TODO: 核实上游链接}})。\n"
        self.assertEqual(self.check_pair(en_todo, zh_todo, fork=True, draft=True), [])
        errors = self.check_pair(en_todo, zh_todo, fork=True, draft=False)
        self.assertIn("English Acknowledgments/致谢 section needs an external upstream link when --fork is set", errors)
        self.assertIn("Chinese Acknowledgments/致谢 section needs an external upstream link when --fork is set", errors)

        # Asymmetric case: one side verified URL, other side TODO in draft mode.
        zh_real = zh + "\n## 致谢\n\n感谢 [Upstream](https://github.com/example/upstream)。\n"
        self.assertEqual(self.check_pair(en_todo, zh_real, fork=True, draft=True), [])

    def test_localized_badge_targets_and_badge_markdown_helper(self):
        en = ENGLISH.replace("../assets/", "./assets/")
        zh = CHINESE.replace("../assets/", "./assets/")
        en_row = next(line for line in en.splitlines() if line.startswith("[![License:"))
        zh_row = next(line for line in zh.splitlines() if line.startswith("[![License:"))
        # Localized in-page License anchors pass when pointing to the same canonical section.
        self.assertEqual(
            self.check_pair(
                en.replace(en_row, en_row.replace("../../LICENSE", "#license")),
                zh.replace(zh_row, zh_row.replace("../../LICENSE", "#许可证")),
            ),
            [],
        )
        # Mismatched in-page anchors fail.
        self.assertTrue(
            any(
                "badge Markdown differs" in e
                for e in self.check_pair(
                    en.replace(en_row, en_row.replace("../../LICENSE", "#license")),
                    zh.replace(zh_row, zh_row.replace("../../LICENSE", "#概述")),
                )
            )
        )
        # Platform badges allow localized official documentation links on the same domain.
        plat_en = CHECK["badge_markdown"]("Platform", "CLI", "https://example.com/docs/en/cli")
        plat_zh = CHECK["badge_markdown"]("Platform", "CLI", "https://example.com/docs/zh/cli")
        self.assertEqual(
            self.check_pair(
                en.replace(en_row, f"{en_row} {plat_en}"),
                zh.replace(zh_row, f"{zh_row} {plat_zh}"),
            ),
            [],
        )
        self.assertEqual(
            CHECK["badge_markdown"]("License", "MIT", "./LICENSE"),
            "[![License: MIT](https://img.shields.io/badge/License-MIT-2563EB?style=flat&labelColor=1F2A37)](./LICENSE)",
        )

    def test_draft_spaceless_and_angle_bracket_todo_links_and_case_insensitive_todo(self):
        en = ENGLISH.replace("../assets/", "./assets/")
        zh = CHINESE.replace("../assets/", "./assets/")
        en_row = next(line for line in en.splitlines() if line.startswith("[![License:"))
        zh_row = next(line for line in zh.splitlines() if line.startswith("[![License:"))
        # Spaceless TODO links in Fork Acknowledgments pass under --fork --draft.
        en_fork = en + "\n## Acknowledgments\n\nThanks to [Upstream]({{TODO:verify}}).\n"
        zh_fork = zh + "\n## 致谢\n\n感谢 [Upstream]({{TODO：核实上游链接}})。\n"
        self.assertEqual(self.check_pair(en_fork, zh_fork, fork=True, draft=True), [])
        # Angle-bracketed TODO badge target passes under --draft.
        en_angle = en.replace(en_row, f"[![License: MIT]({CHECK['badge_url']('License', 'MIT')})]" + "(<{{TODO: verify license}}>)")
        zh_angle = zh.replace(zh_row, f"[![License: MIT]({CHECK['badge_url']('License', 'MIT')})]" + "(<{{TODO: 核实许可证}}>)")
        self.assertEqual(self.check_pair(en_angle, zh_angle, draft=True), [])
        # Case-insensitive {{todo: ...}} works consistently with --draft.
        self.assertEqual(self.check_pair(en + "\n{{todo: confirm}}\n", zh, draft=True), [])
        self.assertTrue(any("editorial TODO" in e for e in self.check_pair(en + "\n{{todo: confirm}}\n", zh, draft=False)))

    def test_expanded_secret_detection_and_safe_placeholders(self):
        real_secrets = (
            ("OPENAI_API_KEY=actualSecretValue12345", "possible secret assignment"),
            ("GEMINI_API_KEY=actualSecretValue12345", "possible secret assignment"),
            ("DB_PASSWORD=superSecretDbPass99", "possible secret assignment"),
            ("DATABASE_PASSWORD=superSecretDbPass99", "possible secret assignment"),
            ("STRIPE_SECRET_KEY=sk_live_abcdefghijklmnop", "live-secret pattern"),
            ("AWS_SECRET_ACCESS_KEY=wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY", "possible secret assignment"),
            ("export MY_TOKEN=superSecretTokenValue123", "possible secret assignment"),
            ("redis://:RealSecret123@redis.example.com:6379", "connection string with embedded credentials"),
            ("ASIA1234567890ABCDEF", "live-secret pattern"),
            ("glpat-abcdefghijklmnopqrst", "live-secret pattern"),
            ("npm_1234567890123456789012345678901234", "live-secret pattern"),
            ("eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.dozjgNryP4J3jVmNHl0w5N_XgL0n3I9PlFUP0THsR8U", "live-secret pattern"),
        )
        for sample, expected_err in real_secrets:
            with self.subTest(sample=sample[:24]):
                self.assertHasError(CHECK["secret_errors"]("English", sample), expected_err)
        safe_values = (
            "API_KEY=YOUR_OPENAI_API_KEY",
            "api_key=your_api_key",
            "API_KEY=xxxxxxxxxxxx",
            "API_KEY=YOUR_API_TOKEN",
            "TOKEN=placeholder_token",
            "PASSWORD=changeme",
        )
        for sample in safe_values:
            with self.subTest(safe=sample):
                self.assertEqual(CHECK["secret_errors"]("English", sample), [], sample)

    def test_empty_heading_allows_output_fence_and_comments_avoid_false_positives(self):
        en = ENGLISH.replace("../assets/", "./assets/")
        zh = CHINESE.replace("../assets/", "./assets/")
        arch_en = en + "\n## Architecture\n\n```text\nclient -> server -> db\n```\n"
        arch_zh = zh + "\n## 架构\n\n```text\n客户端 -> 服务端 -> 数据库\n```\n"
        self.assertEqual(self.check_pair(arch_en, arch_zh), [])
        # Normal maintainer comments mentioning REQUIRED/OPTIONAL words do not false-positive.
        self.assertEqual(self.check_pair(en + "\n<!-- API_KEY is REQUIRED in prod -->\n", zh), [])
        # Line-start directives with half-width colon still fail.
        for bad in ("<!-- OPTIONAL: extra -->", "<!-- 启用: 去掉注释 -->", "<!-- 整块删除 -->"):
            with self.subTest(bad=bad):
                self.assertTrue(
                    any("template instruction comment" in e for e in self.check_pair(en + f"\n{bad}\n", zh))
                )

    def test_badge_syntax_scheme_bypass_and_bare_shields(self):
        header = "# Example\n\n[**English**](./README.md) | [中文](./README-zh-CN.md)\n\nDescription.\n\n"
        img = CHECK["badge_url"]("License", "MIT")
        # Link title, balanced-paren URL, and angle-bracketed https URL are accepted.
        for target in ('./LICENSE "MIT License"', "https://en.wikipedia.org/wiki/Web_application_(software)", "<https://example.com/repo>"):
            with self.subTest(target=target):
                row = f"[![License: MIT]({img})]({target})"
                self.assertEqual(CHECK["check_badges"]("English", header + row)[1], [])
        # Angle-bracketed javascript: scheme cannot bypass validation.
        bypass = f"[![License: MIT]({img})](<javascript:void+0>)"
        self.assertHasError(CHECK["check_badges"]("English", header + bypass)[1], "invalid badge destination")
        # Bare unlinked Shields.io badge outside badge-color-examples fails.
        bare = f"\n\n![Build](https://img.shields.io/badge/Build-passing-green)\n"
        self.assertHasError(
            CHECK["check_badges"]("English", header + f"[![License: MIT]({img})](./LICENSE)" + bare)[1],
            "unlinked Shields.io badge",
        )
        # Showcased bare Shields.io badges immediately below the standard label pass.
        showcase = f"\n\n**Badge color examples**\n\n![License: MIT]({img})\n"
        self.assertEqual(CHECK["check_badges"]("English", header + f"[![License: MIT]({img})](./LICENSE)" + showcase)[1], [])

    def test_command_checker_unlabeled_promptless_console_and_nested_sections(self):
        # Unlabeled fenced blocks are checked.
        self.assertHasError(
            CHECK["command_errors"]("## Installation\n```\nnpm install a\n```", "## 安装\n```\nnpm install b\n```"),
            "installation commands differ",
        )
        # Promptless console blocks are checked instead of dropping all lines.
        self.assertHasError(
            CHECK["command_errors"]("## Quick Start\n```console\nnpm run build\n```", "## 快速开始\n```console\nnpm run dev\n```"),
            "quick start commands differ",
        )
        # Nested ### Tests inside ## Usage does not silence a following ### Advanced block.
        en = "## Usage\n\n### Tests\n\n```bash\npytest\n```\n\n### Advanced\n\n```bash\ntool adv-en\n```\n"
        zh = "## 用法\n\n### 测试\n\n```bash\npytest\n```\n\n### 高级\n\n```bash\ntool adv-zh\n```\n"
        self.assertHasError(
            CHECK["command_errors"](en, zh, CHECK["PAIR_EXTRA_COMMAND_HEADINGS"]),
            "usage commands differ",
        )

    def test_expanded_aliases_images_links_anchors_mermaid_fork_and_folding(self):
        en = ENGLISH.replace("../assets/", "./assets/")
        zh = CHINESE.replace("../assets/", "./assets/")
        # Expanded section and command aliases.
        self.assertEqual(
            self.check_pair(
                en + "\n## Prerequisites\n\nPython.\n\n## Frequently Asked Questions\n\nFAQ.\n\n## Credits\n\nThanks.\n",
                zh + "\n## 前置条件\n\nPython。\n\n## 常见问题\n\n问答。\n\n## 鸣谢\n\n谢谢。\n",
            ),
            [],
        )
        self.assertHasError(
            CHECK["command_errors"](
                "## Build and Development\n```bash\nmake dev\n```",
                "## 构建与开发\n```bash\nmake prod\n```",
                CHECK["PAIR_EXTRA_COMMAND_HEADINGS"],
            ),
            "development commands differ",
        )
        # Reference-style content images and relative path normalization.
        ref_en = en + "\n![Demo][demo]\n\n[demo]: ./assets/opc-fish-project-signature.svg\n"
        ref_zh = zh + "\n![演示](assets/opc-fish-project-signature.svg)\n"
        self.assertEqual(self.check_pair(ref_en, ref_zh), [])
        # Empty alt text is flagged.
        self.assertTrue(any("descriptive alt text" in e for e in self.check_pair(en + "\n![](./assets/opc-fish-project-signature.svg)\n", zh + "\n![图](./assets/opc-fish-project-signature.svg)\n")))
        self.assertTrue(any("descriptive alt text" in e for e in self.check_pair(en + '\n<img src="./assets/opc-fish-project-signature.svg" alt="">\n', zh + "\n![图](./assets/opc-fish-project-signature.svg)\n")))
        # Unquoted HTML attribute, balanced-paren missing link, and <a href> missing path are caught.
        self.assertTrue(any("missing path: ./missing.png" in e for e in self.check_pair(en + "\n<img src=./missing.png alt=demo>\n", zh)))
        self.assertTrue(any("missing path: ./docs/foo_(bar).md" in e for e in self.check_pair(en + "\n[Spec](./docs/foo_(bar).md)\n", zh)))
        self.assertTrue(any("missing path: ./does-not-exist.md" in e for e in self.check_pair(en + '\n<a href="./does-not-exist.md">Docs</a>\n', zh)))
        # Underlined bold heading anchor strips underscores.
        self.assertIn("bold-heading", CHECK["heading_anchors"]("## __Bold__ Heading\n"))
        # Mermaid block count parity across Overview.
        en_mermaid = en.replace("## Overview\n", "## Overview\n\n```mermaid\ngraph LR\n  A-->B\n```\n", 1)
        self.assertTrue(any("mermaid diagram block count differs" in e for e in self.check_pair(en_mermaid, zh)))
        # Fork rejects maintainer/license domains as the sole upstream link.
        self.assertTrue(
            any(
                "needs an external upstream link" in e
                for e in self.check_pair(
                    en + "\n## Acknowledgments\n\n[OPC](https://opc.fish) [MIT](https://opensource.org/licenses/MIT)\n",
                    zh + "\n## 致谢\n\n[OPC](https://opc.fish) [MIT](https://opensource.org/licenses/MIT)\n",
                    fork=True,
                )
            )
        )
        # Folded core code step cannot be bypassed by unrelated prose.
        bypass = "## Quick Start\n\nSupports macOS and Linux.\n\n<details>\n<summary>Steps</summary>\n\n```bash\ntool run\n```\n\n</details>\n"
        self.assertTrue(any("fold" in e for e in CHECK["folded_section_errors"]("English", bypass)))

    def test_p0_overhauled_secret_patterns_and_placeholders(self):
        # 1. Split sk live-key patterns: positive catches.
        live_sk = (
            "sk_live_abcdefghijklmnop",
            "sk_test_1234567890abcdef",
            "sk-proj-AbCdEf1234567890",
            "sk-live-" + "B" * 24,
            "sk-test-AbCdEf1234567890",
            "sk-ant-api03-AbCdEf1234567890",
            "sk-AbCdEf1234567890GhIj",
        )
        for sample in live_sk:
            with self.subTest(live_sk=sample):
                self.assertHasError(CHECK["secret_errors"]("English", sample), "matches a live-secret pattern")
        # Non-secret sk_* / sk-* identifiers and lowercase-only legacy strings pass.
        benign_sk = (
            "sk_translations_bundle",
            "sk_configuration_file",
            "sk-documentation-build",
            "sk-abcdefghijklmnopqrstuv",
            "sk-test-placeholder-value",
            "sk-proj-xxxxxxxxxxxxxxxx",
            "sk_test_example1234567890",
            "API_KEY=sk-test-placeholder-value",
            "API_KEY=sk-proj-xxxxxxxxxxxxxxxx",
        )
        for sample in benign_sk:
            with self.subTest(benign_sk=sample):
                self.assertEqual(CHECK["secret_errors"]("English", sample), [], sample)
        # Non-sk placeholder-like tokens (ghp_XXXX...) and sk-live-BBBB... still fail.
        self.assertHasError(CHECK["secret_errors"]("English", "ghp_" + "X" * 36), "matches a live-secret pattern")
        self.assertHasError(CHECK["secret_errors"]("English", "sk-live-" + "B" * 24), "matches a live-secret pattern")
        # A placeholder sk- followed by a real sk- on a later line still catches the real one.
        mixed = "sk-test-placeholder-value\nsk-live-" + "B" * 24
        errs = CHECK["secret_errors"]("English", mixed)
        self.assertTrue(any("line 2" in e for e in errs), errs)

        # 2. Assignment regex: quoted special chars & JSON caught; multi-word UI strings & prose/URLs/paths allowed.
        caught_assignments = (
            'AWS_SECRET_ACCESS_KEY="wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY"',
            'DB_PASSWORD="MyP@ssw0rd!2026"',
            'API_KEY="abc/def/ghi/jkl/mno"',
            '{"api_key": "actualSecretValue12345"}',
            "password: hunter2-hunter2-hunter2",
            "token: abcdefgh1234.",
        )
        for sample in caught_assignments:
            with self.subTest(caught_assignment=sample):
                errs = CHECK["secret_errors"]("English", sample)
                self.assertTrue(any("possible secret assignment" in e for e in errs), errs)
        safe_assignments = (
            'password: "Enter your password here"',
            "Invalid token: authentication failed.",
            "Reset password: verification required.",
            "Bearer token: Authorization header.",
            "token: https://example.com/oauth/token",
            "token: ./config/token.json",
            "token: ../secrets/token.json",
            "token: /var/run/secrets/token",
            "token: abcdefg1234.",
            "OAUTH_TOKEN=YOUR_OAUTH2_TOKEN",
            "DB_PASSWORD=YOUR_DB_PASS_1",
            "S3_ACCESS_KEY=YOUR_S3_KEY",
            "DATABASE_URL=postgres://user:example_password@localhost/app",
            "DATABASE_URL=postgres://user:placeholder_pwd@localhost/app",
            "DATABASE_URL=postgres://user:YOUR_DB_PASS_1@localhost/app",
        )
        for sample in safe_assignments:
            with self.subTest(safe_assignment=sample):
                self.assertEqual(CHECK["secret_errors"]("English", sample), [], sample)

    def test_p1_line_numbers_unreadable_files_version_badge_and_fork_ref_images(self):
        # empty_heading_errors preserves exact line numbers after multi-line fences.
        doc = "## Intro\n\n```bash\necho 1\necho 2\necho 3\n```\n\n## Empty\n"
        self.assertEqual(
            CHECK["empty_heading_errors"]("English", doc),
            ["English heading has no visible content: Empty (line 9)"],
        )

        # Graceful non-UTF-8 / unreadable file handling in check_pair, check_templates, and link_errors.
        with TemporaryDirectory() as directory:
            tmp = Path(directory)
            bad = tmp / "README.md"
            good = tmp / "README-zh-CN.md"
            bad.write_bytes(b"\xff\xfe\x00\x00invalid utf-8")
            good.write_text("# Good\n", encoding="utf-8")
            pair_errs = CHECK["check_pair"](bad, good, "remote")
            self.assertTrue(any("unreadable or non-UTF-8 file" in e for e in pair_errs), pair_errs)

            tpl_dir = tmp / "templates"
            tpl_dir.mkdir()
            (tpl_dir / "readme-template.md").write_bytes(b"\x80\x81")
            (tpl_dir / "readme-zh-CN-template.md").write_text("# ok\n", encoding="utf-8")
            tpl_errs = CHECK["check_templates"](tpl_dir)
            self.assertTrue(any("unreadable or non-UTF-8 file" in e for e in tpl_errs), tpl_errs)

            bad_doc = tmp / "broken.md"
            bad_doc.write_bytes(b"\xff\xfe")
            link_src = tmp / "index.md"
            link_src.write_text("[Bad](./broken.md#sec)\n", encoding="utf-8")
            link_errs = CHECK["link_errors"](link_src, link_src.read_text(encoding="utf-8"))
            self.assertTrue(any("unreadable or non-UTF-8 file" in e for e in link_errs), link_errs)

        # Version badge rejects leading v/V followed by digit, accepts semver without v.
        for bad_ver in ("v1.0.0", "V2.1.0-rc.1"):
            with self.subTest(bad_ver=bad_ver):
                with self.assertRaises(ValueError):
                    CHECK["badge_url"]("Version", bad_ver)
        self.assertIn("Version-1.0.0-D9381E", CHECK["badge_url"]("Version", "1.0.0"))

        # --fork: reference-style image ![Logo][up] is NOT an external link; linked ref image IS.
        en = ENGLISH.replace("../assets/", "./assets/")
        zh = CHINESE.replace("../assets/", "./assets/")
        en_ref_img = en + "\n## Acknowledgments\n\n![Logo][up]\n\n[up]: https://github.com/example/upstream\n"
        zh_real = zh + "\n## 致谢\n\n感谢 [Upstream](https://github.com/example/upstream)。\n"
        self.assertIn(
            "English Acknowledgments/致谢 section needs an external upstream link when --fork is set",
            self.check_pair(en_ref_img, zh_real, fork=True),
        )
        en_linked_ref_img = (
            en + "\n## Acknowledgments\n\n[![Logo][img]][up]\n\n"
            "[img]: ./assets/opc-fish-project-signature.svg\n"
            "[up]: https://github.com/example/upstream\n"
        )
        zh_linked_img = (
            zh + "\n## 致谢\n\n[![标志](./assets/opc-fish-project-signature.svg)](https://github.com/example/upstream)\n"
        )
        self.assertEqual(self.check_pair(en_linked_ref_img, zh_linked_img, fork=True), [])

        # FORK_NON_UPSTREAM_HOSTS excludes www.choosealicense.com and www.creativecommons.org.
        for host in ("www.choosealicense.com", "www.creativecommons.org"):
            with self.subTest(host=host):
                errs = self.check_pair(
                    en + f"\n## Acknowledgments\n\n[License](https://{host}/licenses/mit/)\n",
                    zh + f"\n## 致谢\n\n[协议](https://{host}/licenses/mit/)\n",
                    fork=True,
                )
                self.assertIn(
                    "English Acknowledgments/致谢 section needs an external upstream link when --fork is set",
                    errs,
                )

    def test_p1_badge_hardening_signature_tail_unified_commands_and_platform_anchors(self):
        # badge_markdown rejects <, >, newlines, scheme-relative //host, empty, bad Source.
        for kind, val, href in (
            ("License", "MIT", ""),
            ("License", "MIT", "   "),
            ("License", "MIT", "//example.com/LICENSE"),
            ("License", "MIT", "https://example.com/<bad>"),
            ("License", "MIT", "https://example.com/a\nb"),
            ("License", "MIT", "javascript:alert(1)"),
            ("Source", "Repository", "http://example.com/org/repo"),
            ("Source", "Repository", "https://example.com"),
            ("Platform", "UnsupportedOS", "https://example.com/docs"),
            ("Version", "v1.2.3", "https://example.com/releases"),
        ):
            with self.subTest(kind=kind, val=val, href=href):
                with self.assertRaises(ValueError):
                    CHECK["badge_markdown"](kind, val, href)

        # badge_markdown wraps whitespace, nested parens, and unbalanced parens in <...>.
        for href in (
            "https://example.com/my docs",
            "https://example.com/a((b))",
            "https://example.com/a)(b",
            "https://example.com/a(b",
        ):
            with self.subTest(wrapped_href=href):
                md = CHECK["badge_markdown"]("License", "MIT", href)
                self.assertTrue(md.endswith(f"(<{href}>)"), md)

        # check_badges rejects scheme-relative //host, case-insensitive SHIELDS.IO, and HTML <img src=...shields.io/>.
        header = "# Example\n\n[**English**](./README.md) | [中文](./README-zh-CN.md)\n\nDescription.\n\n"
        img = CHECK["badge_url"]("License", "MIT")
        valid_row = f"[![License: MIT]({img})](./LICENSE)"
        self.assertHasError(
            CHECK["check_badges"]("English", header + f"[![License: MIT]({img})](//example.com/LICENSE)")[1],
            "invalid badge destination",
        )
        self.assertHasError(
            CHECK["check_badges"](
                "English", header + valid_row + "\n\n[![CI](https://IMG.SHIELDS.IO/badge/CI-ok-green)](https://example.com)\n"
            )[1],
            "badge outside the required row",
        )
        self.assertHasError(
            CHECK["check_badges"](
                "English", header + valid_row + '\n\n<img src="https://IMG.SHIELDS.IO/badge/CI-ok-green" alt="CI">\n'
            )[1],
            "HTML Shields.io badge outside the required row",
        )

        # Signature <p align="center"> rejects trailing elements / empty-alt <img> inside <p>.
        en = ENGLISH.replace("../assets/", "./assets/")
        zh = CHINESE.replace("../assets/", "./assets/")
        trailing_sig = en.replace("</picture></a>\n</p>", '</picture></a><img src="./assets/opc-fish-project-signature.svg" alt="">\n</p>', 1)
        sig_errs = self.check_pair(trailing_sig, zh)
        self.assertHasError(sig_errs, "must begin with the signature picture")
        self.assertHasError(sig_errs, "descriptive alt text")

        # Remote signature validation (pass + failure branches for dark/light/title/width/alt).
        remote_sig = (
            '<p align="center">\n'
            '<a href="https://opc.fish" title="OPC.FISH Project."><picture>'
            f'<source media="(prefers-color-scheme: dark)" srcset="{CHECK["REMOTE_DARK"]}">'
            f'<img src="{CHECK["REMOTE_LIGHT"]}" alt="OPC.FISH Project" width="720">'
            '</picture></a>\n</p>\n'
        )
        with TemporaryDirectory() as tmp_dir:
            dummy_path = Path(tmp_dir) / "README.md"
            self.assertEqual(CHECK["signature_errors"]("English", remote_sig, "remote", dummy_path), [])
            for bad_sig, expected_msg in (
                (remote_sig.replace(CHECK["REMOTE_DARK"], "https://example.com/dark.svg"), "missing the dark signature source"),
                (remote_sig.replace(CHECK["REMOTE_LIGHT"], "https://example.com/light.svg"), "missing the light signature src"),
                (remote_sig.replace('title="OPC.FISH Project."', 'title="Wrong"'), "needs the OPC.FISH Project. link title"),
                (remote_sig.replace('width="720"', 'width="640"'), "signature width must be 720"),
                (remote_sig.replace('alt="OPC.FISH Project"', 'alt=""'), "signature needs a descriptive alt"),
            ):
                with self.subTest(expected_msg=expected_msg):
                    self.assertHasError(CHECK["signature_errors"]("English", bad_sig, "remote", dummy_path), expected_msg)

        # Unified command_errors catches nested ### Usage inside ## Quick Start without bleeding.
        nested_en = en + "\n## Usage\n\n### Quick Start\n\n```bash\ntool quick\n```\n\n### Extra\n\n```bash\ntool en-only\n```\n"
        nested_zh = zh + "\n## 用法\n\n### 快速开始\n\n```bash\ntool quick\n```\n\n### 扩展\n\n```bash\ntool zh-only\n```\n"
        nested_errs = self.check_pair(nested_en, nested_zh)
        self.assertTrue(any("usage commands differ" in e for e in nested_errs), nested_errs)

        # Platform badge allows same local .md file with different localized anchors, while License does not.
        with TemporaryDirectory() as directory:
            tmp = Path(directory)
            (tmp / "LICENSE").write_text("MIT\n", encoding="utf-8")
            (tmp / "cli.md").write_text("# CLI\n\n## English\n\nEn.\n\n## 中文\n\nZh.\n", encoding="utf-8")
            en_doc = tmp / "README.md"
            zh_doc = tmp / "README-zh-CN.md"
            plat_en = CHECK["badge_markdown"]("Platform", "CLI", "./cli.md#english")
            plat_zh = CHECK["badge_markdown"]("Platform", "CLI", "./cli.md#中文")
            lic = CHECK["badge_markdown"]("License", "MIT", "./LICENSE")
            sig_en = (
                '<p align="center">\n'
                '<a href="https://opc.fish" title="OPC.FISH Project."><picture>'
                f'<source media="(prefers-color-scheme: dark)" srcset="{CHECK["REMOTE_DARK"]}">'
                f'<img src="{CHECK["REMOTE_LIGHT"]}" alt="OPC.FISH Project" width="720">'
                '</picture></a>\n</p>\n\n'
            )
            en_doc.write_text(
                sig_en + f"# Demo\n\n[**English**](./README.md) | [中文](./README-zh-CN.md)\n\nDesc.\n\n{lic} {plat_en}\n",
                encoding="utf-8",
            )
            zh_doc.write_text(
                sig_en + f"# Demo\n\n[English](./README.md) | [**中文**](./README-zh-CN.md)\n\n描述。\n\n{lic} {plat_zh}\n",
                encoding="utf-8",
            )
            self.assertEqual(CHECK["check_pair"](en_doc, zh_doc, "remote"), [])
            # Non-Platform badge (License) linking to different localized files fails.
            (tmp / "LICENSE-zh.md").write_text("# 许可\n", encoding="utf-8")
            (tmp / "LICENSE-en.md").write_text("# License\n", encoding="utf-8")
            en_doc.write_text(
                sig_en + f"# Demo\n\n[**English**](./README.md) | [中文](./README-zh-CN.md)\n\nDesc.\n\n"
                f'{CHECK["badge_markdown"]("License", "MIT", "./LICENSE-en.md")}\n',
                encoding="utf-8",
            )
            zh_doc.write_text(
                sig_en + f"# Demo\n\n[English](./README.md) | [**中文**](./README-zh-CN.md)\n\n描述。\n\n"
                f'{CHECK["badge_markdown"]("License", "MIT", "./LICENSE-zh.md")}\n',
                encoding="utf-8",
            )
            self.assertTrue(
                any("badge Markdown differs" in e for e in CHECK["check_pair"](en_doc, zh_doc, "remote"))
            )

    def test_p2_parser_hardening_crlf_comments_powershell_headings_and_refs(self):
        # CRLF direct API calls work cleanly.
        en_crlf = ENGLISH.replace("\n", "\r\n")
        self.assertEqual(CHECK["signature_errors"]("English", en_crlf, "local", ROOT / "docs" / "project.md"), [])
        self.assertEqual(
            CHECK["command_errors"]("## Quick Start\r\n\r\n```bash\r\necho ok\r\n```\r\n", "## 快速开始\r\n\r\n```bash\r\necho ok\r\n```\r\n"),
            [],
        )
        self.assertIn("quick-start", CHECK["heading_anchors"]("## Quick Start\r\n"))

        # Unclosed HTML comments are explicitly reported (but code/inline `<!--` are ignored).
        en = ENGLISH.replace("../assets/", "./assets/")
        zh = CHINESE.replace("../assets/", "./assets/")
        unclosed = en + "\n<!-- forgot to close\n\n## Extra\n"
        self.assertTrue(
            any("unclosed HTML comment (line " in e for e in self.check_pair(unclosed, zh))
        )
        self.assertEqual(CHECK["unclosed_comment_errors"]("English", "Use `<!--`.\n```html\n<!-- ok\n```\n"), [])

        # Multiline PowerShell backtick continuation in ```console maintains ps_mode across lines.
        ps_en = (
            "## Quick Start\n\n```console\n"
            "PS> Get-ChildItem `\n"
            "    -Path . `\n"
            "    -Filter *.md\n"
            "README.md\n```\n"
        )
        ps_zh_same = ps_en.replace("## Quick Start", "## 快速开始").replace("README.md", "说明.md")
        ps_zh_diff = ps_zh_same.replace("*.md", "*.txt")
        self.assertEqual(CHECK["command_errors"](ps_en, ps_zh_same), [])
        self.assertHasError(CHECK["command_errors"](ps_en, ps_zh_diff), "quick start commands differ")

        # Fence info string with attributes (```text title="...") is recognized as output fence.
        folded_attr = (
            "## Quick Start\n\n```text title=\"example\"\noutput only\n```\n\n"
            "<details>\n<summary>Steps</summary>\n\n```bash\ntool run\n```\n\n</details>\n"
        )
        self.assertHasError(
            CHECK["folded_section_errors"]("English", folded_attr),
            "folds the steps under Quick Start into <details>",
        )

        # Reference link whitespace normalization.
        ref_en = en + "\nSee [Guide][my   doc].\n\n[my doc]: ./project.md\n"
        self.assertEqual(self.check_pair(ref_en, zh), [])
        ref_missing = en + "\nSee [Guide][my   missing].\n\n[my missing]: ./does-not-exist.md\n"
        self.assertHasError(self.check_pair(ref_missing, zh), "missing path: ./does-not-exist.md")

        # CommonMark closing #: ## C# stays C#, ## C# ## stays C#.
        self.assertEqual(CHECK["SECTION_HEADING"].match("## C#")[2], "C#")
        self.assertEqual(CHECK["SECTION_HEADING"].match("## C# ##")[2], "C#")

        # Glued HTML comment before heading cannot bypass check_badges.
        img = CHECK["badge_url"]("License", "MIT")
        glued = (
            "# Example\n\n[**English**](./README.md) | [中文](./README-zh-CN.md)\n\n"
            "<!-- comment -->\n## Overview\n\n"
            f"[![License: MIT]({img})](./LICENSE)\n"
        )
        self.assertHasError(
            CHECK["check_badges"]("English", CHECK["document_views"](glued)[1])[1],
            "needs 1–4 badges after its description (found 0)",
        )

        # Inline code spans in headings are protected from emphasis stripping.
        self.assertEqual(CHECK["heading_anchor_id"]("`__init__`"), "__init__")
        self.assertEqual(CHECK["heading_anchor_id"]("Using `a_b_c` with *italics*"), "using-a_b_c-with-italics")
        # Duplicate heading anchors get -1, -2 suffixes; Setext H1 works for anchors and language switch.
        anchors = CHECK["heading_anchors"]("My Title\n========\n\n## Note\n\n## Note\n\n## Note\n")
        self.assertTrue({"my-title", "note", "note-1", "note-2"}.issubset(anchors), anchors)
        setext_h1_en = en.replace("# Readme", "Readme\n======", 1)
        self.assertEqual(self.check_pair(setext_h1_en, zh), [])

        # Bare URL with balanced parens in section_external_links preserves closing ).
        links = CHECK["section_external_links"](
            "See https://en.wikipedia.org/wiki/Proxy_(computing) and (https://example.com/a_(b)).",
            "",
        )
        self.assertEqual(
            links,
            {"https://en.wikipedia.org/wiki/Proxy_(computing)", "https://example.com/a_(b)"},
        )

        # check_templates verifies template language-switch lines.
        with TemporaryDirectory() as directory:
            tpl_dir = Path(directory)
            for filename in ("readme-template.md", "readme-zh-CN-template.md"):
                content = (ROOT / "templates" / filename).read_text(encoding="utf-8")
                if filename == "readme-template.md":
                    content = content.replace("./README-zh-CN.md", "./readme-zh-CN-template.md", 1)
                (tpl_dir / filename).write_text(content, encoding="utf-8")
            errs = CHECK["check_templates"](tpl_dir)
            self.assertTrue(any("exact language switch" in e for e in errs), errs)

    def test_cli_smoke_pair_badge_and_templates(self):
        script = str(SCRIPTS / "check-readme.py")
        tpl_res = subprocess.run(
            [sys.executable, script, "templates"],
            capture_output=True, text=True, encoding="utf-8", check=False,
        )
        self.assertEqual(tpl_res.returncode, 0, tpl_res.stderr + tpl_res.stdout)
        self.assertEqual(tpl_res.stdout.strip(), "OK")

        badge_res = subprocess.run(
            [sys.executable, script, "badge", "License", "MIT", "--href", "./LICENSE"],
            capture_output=True, text=True, encoding="utf-8", check=False,
        )
        self.assertEqual(badge_res.returncode, 0, badge_res.stderr)
        self.assertIn("[![License: MIT](", badge_res.stdout)

        bad_ver_res = subprocess.run(
            [sys.executable, script, "badge", "Version", "v1.0.0"],
            capture_output=True, text=True, encoding="utf-8", check=False,
        )
        self.assertNotEqual(bad_ver_res.returncode, 0)

        pair_res = subprocess.run(
            [
                sys.executable, script, "pair",
                str(ROOT / "docs" / "project.md"),
                str(ROOT / "docs" / "project-zh-CN.md"),
                "--signature", "local",
                "--switch-filenames", "project.md", "project-zh-CN.md",
            ],
            capture_output=True, text=True, encoding="utf-8", check=False,
        )
        self.assertEqual(pair_res.returncode, 0, pair_res.stderr + pair_res.stdout)
        self.assertEqual(pair_res.stdout.strip(), "OK")

        fork_res = subprocess.run(
            [
                sys.executable, script, "pair",
                str(ROOT / "examples" / "fork-project" / "README.md"),
                str(ROOT / "examples" / "fork-project" / "README-zh-CN.md"),
                "--signature", "remote", "--fork",
            ],
            capture_output=True, text=True, encoding="utf-8", check=False,
        )
        self.assertEqual(fork_res.returncode, 0, fork_res.stderr + fork_res.stdout)
        self.assertEqual(fork_res.stdout.strip(), "OK")

        # `all` subcommand succeeds cleanly.
        all_res = subprocess.run(
            [sys.executable, script, "all"],
            capture_output=True, text=True, encoding="utf-8", check=False,
        )
        self.assertEqual(all_res.returncode, 0, all_res.stderr + all_res.stdout)
        self.assertEqual(all_res.stdout.strip(), "OK")

        # CLI failure paths: missing file, non-UTF-8 file, and C-locale non-ASCII diagnostics & badge output.
        utf8_env = dict(os.environ, PYTHONUTF8="1")
        c_env = dict(os.environ, LC_ALL="C", LANG="C", PYTHONUTF8="0", PYTHONCOERCECLOCALE="0")
        c_badge = subprocess.run(
            [sys.executable, script, "badge", "Language", "中文", "--href", "./中文.md"],
            capture_output=True, text=False, env=c_env, check=False,
        )
        self.assertEqual(c_badge.returncode, 0, c_badge.stderr + c_badge.stdout)
        self.assertIn(b"Language-%E4%B8%AD%E6%96%87-0E8274", c_badge.stdout)
        self.assertNotIn(b"UnicodeEncodeError", c_badge.stderr)

        with TemporaryDirectory() as directory:
            tmp = Path(directory)
            missing_en = tmp / "missing.md"
            good_zh = tmp / "README-zh-CN.md"
            good_zh.write_text("# 演示\n", encoding="utf-8")
            miss_res = subprocess.run(
                [sys.executable, script, "pair", str(missing_en), str(good_zh), "--signature", "remote"],
                capture_output=True, text=True, encoding="utf-8", env=utf8_env, check=False,
            )
            self.assertEqual(miss_res.returncode, 1)
            self.assertIn("FAIL missing English file:", miss_res.stdout)

            bad_utf8 = tmp / "bad.md"
            bad_utf8.write_bytes(b"\xff\xfe\x00invalid")
            utf8_res = subprocess.run(
                [sys.executable, script, "pair", str(bad_utf8), str(good_zh), "--signature", "remote"],
                capture_output=True, text=True, encoding="utf-8", env=utf8_env, check=False,
            )
            self.assertEqual(utf8_res.returncode, 1)
            self.assertIn("FAIL unreadable or non-UTF-8 file", utf8_res.stdout)

            # C-locale pair failure emitting non-ASCII en-dash (1–4) and Chinese text (致谢) must exit 1 without crashing.
            fail_en = tmp / "README.md"
            fail_en.write_text(
                "# Demo\n\n[**English**](./README.md) | [中文](./README-zh-CN.md)\n\nDesc.\n",
                encoding="utf-8",
            )
            fail_zh = tmp / "README-zh-CN.md"
            fail_zh.write_text(
                "# 演示\n\n[English](./README.md) | [**中文**](./README-zh-CN.md)\n\n描述。\n",
                encoding="utf-8",
            )
            c_pair = subprocess.run(
                [sys.executable, script, "pair", str(fail_en), str(fail_zh), "--signature", "remote", "--fork"],
                capture_output=True, text=False, env=c_env, check=False,
            )
            self.assertEqual(c_pair.returncode, 1, c_pair.stderr + c_pair.stdout)
            self.assertNotIn(b"UnicodeEncodeError", c_pair.stderr)
            self.assertIn(b"FAIL ", c_pair.stdout)
            self.assertIn(b"Acknowledgments/", c_pair.stdout)

    def test_p0_path_url_safety_and_platform_badge_boundaries(self):
        with TemporaryDirectory() as directory:
            tmp = Path(directory)
            en_p = tmp / "README.md"
            zh_p = tmp / "README-zh-CN.md"
            en_p.write_text("# Demo\n", encoding="utf-8")
            zh_p.write_text("# 演示\n", encoding="utf-8")
            files = {"English": en_p, "Chinese": zh_p}

            # 1. language_switch_errors rejects %00, backslash, host-absolute, and malformed IPv6 without crashing.
            for bad_target in ("./a%00/README.md", "./dir\\README.md", en_p.as_posix(), "http://[invalid"):
                with self.subTest(switch_target=bad_target):
                    doc = f"# Demo\n\n[**English**]({bad_target}) | [中文](./README-zh-CN.md)\n"
                    self.assertHasError(
                        CHECK["language_switch_errors"]("English", doc, files, ("README.md", "README-zh-CN.md")),
                        "language switch must link relatively to both README files",
                    )

            # 2. valid_local_signature_path & resolved_local_signatures reject %00, backslashes, and Windows drive letters.
            for bad_sig_path in (
                "./a%00/assets/opc-fish-project-signature.svg",
                "./assets\\opc-fish-project-signature.svg",
                "/assets/opc-fish-project-signature.svg",
                "C:/assets/opc-fish-project-signature.svg",
                "C%3A/assets/opc-fish-project-signature.svg",
                "http://[invalid",
            ):
                with self.subTest(sig_path=bad_sig_path):
                    self.assertIsNone(
                        CHECK["valid_local_signature_path"](en_p, bad_sig_path, "opc-fish-project-signature.svg")
                    )
                    bad_sig = (
                        '<p align="center">\n'
                        '<a href="https://opc.fish" title="OPC.FISH Project."><picture>'
                        f'<source media="(prefers-color-scheme: dark)" srcset="{bad_sig_path}">'
                        f'<img src="{bad_sig_path}" alt="OPC.FISH Project" width="720">'
                        '</picture></a>\n</p>\n'
                    )
                    self.assertEqual(CHECK["resolved_local_signatures"](bad_sig, en_p), (None, None))

            # 3. badge_pair_errors rejects invalid IPv6, invalid port, %00, and host-absolute paths for Platform.
            plat_img = CHECK["badge_url"]("Platform", "CLI")
            for en_t, zh_t in (
                ("http://[invalid", "https://example.com/zh"),
                ("https://example.com:99999/en", "https://example.com/zh"),
                ("./a%00.md", "./README-zh-CN.md"),
                ("./README.md", zh_p.as_posix()),
                ("./dir\\en.md", "./README-zh-CN.md"),
            ):
                with self.subTest(en_t=en_t, zh_t=zh_t):
                    errs = CHECK["badge_pair_errors"](
                        f"[![Platform: CLI]({plat_img})]({en_t})",
                        f"[![Platform: CLI]({plat_img})]({zh_t})",
                        "", "", files,
                    )
                    self.assertHasError(errs, "badge Markdown differs")

            # Valid Platform same-host URLs and local localized .md files still pass.
            self.assertEqual(
                CHECK["badge_pair_errors"](
                    f"[![Platform: CLI]({plat_img})](https://example.com/en/cli)",
                    f"[![Platform: CLI]({plat_img})](https://example.com/zh/cli)",
                    "", "", files,
                ),
                [],
            )
            self.assertEqual(
                CHECK["badge_pair_errors"](
                    f"[![Platform: CLI]({plat_img})](./README.md)",
                    f"[![Platform: CLI]({plat_img})](./README-zh-CN.md)",
                    "", "", files,
                ),
                [],
            )

            # 4 & 6. link_errors catches %00, backslashes, Windows drive letters, invalid IPv6, invalid port, and empty-host URLs.
            for drive_path in ("C:foo.md", "C:/foo.md", "C%3A/foo.md"):
                with self.subTest(drive_path=drive_path):
                    self.assertIsNone(CHECK["_safe_relative_path"](tmp, drive_path))
            link_errs = CHECK["link_errors"](
                en_p,
                "[null](./a%00/b.md)\n[bs](./dir\\b.md)\n[drv1](C:/foo.md)\n[drv2](C:foo.md)\n[drv3](C%3A/foo.md)\n"
                "[ipv6](http://[invalid)\n[port](https://example.com:99999/a)\n[nohost](https://:80/a)\n",
            )
            self.assertHasError(link_errs, "links to invalid path: ./a%00/b.md")
            self.assertHasError(link_errs, "links to invalid path: ./dir\\b.md")
            self.assertHasError(link_errs, "links to invalid path: C:/foo.md")
            self.assertHasError(link_errs, "links to invalid path: C:foo.md")
            self.assertHasError(link_errs, "links to invalid path: C%3A/foo.md")
            self.assertHasError(link_errs, "links to invalid URL: http://[invalid")
            self.assertHasError(link_errs, "links to invalid URL: https://example.com:99999/a")
            self.assertHasError(link_errs, "links to invalid URL: https://:80/a")

            # Symlink loop is caught safely without crashing (on platforms supporting symlinks).
            loop_a = tmp / "loop-a.md"
            loop_b = tmp / "loop-b.md"
            try:
                os.symlink(loop_b, loop_a)
                os.symlink(loop_a, loop_b)
            except OSError:
                pass
            else:
                loop_errs = CHECK["link_errors"](en_p, "[loop](./loop-a.md)\n")
                self.assertTrue(
                    any("invalid path: ./loop-a.md" in e or "missing path: ./loop-a.md" in e for e in loop_errs),
                    loop_errs,
                )

            # 5. normalize_external_url safely rejects invalid ports and missing hostnames.
            for bad_url in (
                "https://github.com:99999/org/repo",
                "https://github.com:abc/org/repo",
                "https://:80/org/repo",
                "http://[invalid",
            ):
                with self.subTest(bad_url=bad_url):
                    self.assertIsNone(CHECK["normalize_external_url"](bad_url))

            # 8. _validate_badge_target rejects invalid ports, missing hostnames, %00, abs/drive paths, backslashes, backticks.
            for bad_target in (
                "https://example.com:99999/LICENSE",
                "https://example.com:abc/LICENSE",
                "https://:80/LICENSE",
                "http://[invalid",
                "./a%00.md",
                "/abs/LICENSE",
                "C:/LICENSE",
                "C%3A/LICENSE",
                "./dir\\LICENSE",
                "https://example.com/a`b",
            ):
                with self.subTest(bad_target=bad_target):
                    with self.assertRaises(ValueError):
                        CHECK["_validate_badge_target"]("License", bad_target)

    def test_p0_comment_inline_code_isolation_and_same_line_masking(self):
        en = ENGLISH.replace("../assets/", "./assets/")
        zh = CHINESE.replace("../assets/", "./assets/")

        # P0-3: Unpaired backtick inside HTML comment + later inline code cannot bypass comment/placeholder checks.
        bypass = en + "\n<!-- OPTIONAL: Enable this when using `foo {{TODO: secret}} -->\nRun `bar` now.\n"
        errs = self.check_pair(bypass, zh)
        self.assertHasError(errs, "still contains a template instruction comment")
        self.assertHasError(errs, "still has an editorial TODO")

        # Backtick-wrapped template field and TODO inside an HTML comment are still caught.
        bt_comment = en + "\n<!-- `{{PROJECT_NAME}}` `{{TODO: check}}` -->\n"
        bt_errs = self.check_pair(bt_comment, zh)
        self.assertHasError(bt_errs, "{{PROJECT_NAME}}")
        self.assertHasError(bt_errs, "editorial TODO")

        # P0-4: Same-line and multiline closing-line HTML comments block fences, headings, Setext, alerts, and switch.
        _, v_fence, u_fence, _, uf_fence = CHECK["_scan_document_views"]("<!-- c -->```bash\necho 1\n")
        self.assertIn("⟦comment⟧", v_fence)
        self.assertEqual(uf_fence, [])
        self.assertEqual(list(CHECK["fenced_blocks"](u_fence)), [])

        _, v_multi, u_multi, _, _ = CHECK["_scan_document_views"]("<!--\nmultiline\n-->## FakeHeading\n")
        self.assertEqual(CHECK["document_headings"](u_multi), [])
        self.assertNotIn("fakeheading", CHECK["heading_anchors"](v_multi))

        _, v_setext, u_setext, _, _ = CHECK["_scan_document_views"]("<!-- c -->Title\n=====\n")
        self.assertEqual(CHECK["document_headings"](u_setext), [])
        self.assertNotIn("title", CHECK["heading_anchors"](v_setext))

        _, v_alert, _, _, _ = CHECK["_scan_document_views"]("<!-- c -->> [!WARNING]\n> text\n")
        self.assertEqual(CHECK["ALERT"].findall(v_alert), [])

        line = "[**English**](./project.md) | [中文](./project-zh-CN.md)"
        self.assertHasError(
            self.check_pair(en.replace(line, "<!-- c -->" + line, 1), zh),
            "visible English language switch",
        )

        # Inline comment after text replaces with single space (no token gluing).
        _, v_inline, _, _, _ = CHECK["_scan_document_views"]("Thanks a<!-- c -->@alice.\n")
        self.assertEqual(v_inline, "Thanks a @alice.\n")

        # Leading same-line comment before signature <p> does not leak signature images into content_images.
        same_line_sig = "<!-- note -->" + en
        _, v_sig, _, _, _ = CHECK["_scan_document_views"](same_line_sig)
        row, span, _ = CHECK["_check_badges_with_span"]("English", v_sig)
        _, v_en, _, _, _ = CHECK["_scan_document_views"](en)
        en_row, en_span, _ = CHECK["_check_badges_with_span"]("English", v_en)
        sig_images = CHECK["content_images"](v_sig, row, badge_span=span)
        self.assertEqual(sig_images, CHECK["content_images"](v_en, en_row, badge_span=en_span))
        self.assertNotIn("assets/opc-fish-project-signature.svg", sig_images)
        self.assertNotIn("assets/opc-fish-project-signature-dark.svg", sig_images)

    def test_p0_draft_reference_todo_and_secret_false_positives(self):
        en = ENGLISH.replace("../assets/", "./assets/")
        zh = CHINESE.replace("../assets/", "./assets/")

        # P0-6: --draft allows TODO_PATTERN in reference definitions without truncating at whitespace.
        ref_todo = "\nSee [comparison][cmp].\n\n[cmp]: {{TODO: verify url}}\n"
        self.assertEqual(self.check_pair(en + ref_todo, zh, draft=True), [])
        non_draft = self.check_pair(en + ref_todo, zh, draft=False)
        self.assertHasError(non_draft, "editorial TODO")

        # P0-7: Chinese prose descriptions, port+query/fragment @, quoted URLs/relative paths, and env placeholders pass.
        safe_samples = (
            "- token: 用于身份验证的访问令牌，可在后台生成。",
            "- password: 数据库登录密码（默认为空，首次启动前请修改）",
            "http://localhost:8080?email=alice@example.com",
            "http://localhost:3000#section@2",
            '{"token": "https://example.com/oauth/token"}',
            '{"token": "./config/token.json"}',
            '{"token": "../secrets/token.json"}',
            "API_KEY=$env:MY_API_TOKEN",
            "set API_KEY=%MY_API_TOKEN%",
            "postgres://user:$env:DB_PASS@localhost/app",
            "API_KEY=${{secrets.API_KEY}}",
            "API_KEY=sk-your_api_key_here",
            "API_KEY=sk-placeholder-value",
        )
        for sample in safe_samples:
            with self.subTest(safe=sample):
                self.assertEqual(CHECK["secret_errors"]("English", sample), [], sample)

        # Quoted single leading "/" and quoted credentialed URL and ASCII secret with CJK punctuation are still caught.
        caught_samples = (
            ('{"token": "/abc/def/ghi/jkl/mno"}', "possible secret assignment"),
            ('{"token": "https://user:SuperSecret123@example.com/oauth"}', "possible secret assignment"),
            ("token: actualSecret123456。", "possible secret assignment"),
        )
        for sample, expected_err in caught_samples:
            with self.subTest(caught=sample):
                self.assertHasError(CHECK["secret_errors"]("English", sample), expected_err)

    def test_p1_unclosed_fences_badges_html_folding_and_fork_bypasses(self):
        en = ENGLISH.replace("../assets/", "./assets/")
        zh = CHINESE.replace("../assets/", "./assets/")

        # P1-1: Unclosed fenced code blocks (backtick and tilde) are reported with exact line numbers.
        self.assertEqual(
            CHECK["unclosed_fence_errors"]("English", "# A\n\n```bash\necho 1\n"),
            ["English contains an unclosed fenced code block (line 3)"],
        )
        self.assertEqual(
            CHECK["unclosed_fence_errors"]("English", "# A\n~~~sh\necho 1\n"),
            ["English contains an unclosed fenced code block (line 2)"],
        )
        self.assertHasError(
            self.check_pair(en + "\n```bash\necho unclosed\n", zh),
            "English contains an unclosed fenced code block (line ",
        )
        # Closed fences and fences inside comments/inline code do not false-positive.
        self.assertEqual(CHECK["unclosed_fence_errors"]("English", "<!-- ```bash -->\nUse ```code```.\n```sh\nok\n```\n"), [])

        # P1-2: check_badges exact span, --draft outside scan, no-badge unmasked first paragraph, comment before row.
        img_lic = CHECK["badge_url"]("License", "MIT")
        badge_lic = f"[![License: MIT]({img_lic})](./LICENSE)"
        hdr = "# Example\n\n[**English**](./README.md) | [中文](./README-zh-CN.md)\n\n"

        dup_doc = hdr + f"Intro mentioning {badge_lic}.\n\n{badge_lic}\n"
        row, span, dup_errs = CHECK["_check_badges_with_span"]("English", dup_doc)
        self.assertHasError(dup_errs, "badge outside the required row: License: MIT (line 5)")
        stripped = CHECK["_strip_signature_and_badge_row"](dup_doc, row, badge_span=span)
        self.assertIn(badge_lic, stripped.splitlines()[4])
        self.assertEqual(stripped.splitlines()[6].strip(), "")

        draft_outside = hdr + "Desc.\n\n{{TODO: verify badges}}\n\n[![CI](https://img.shields.io/badge/CI-ok-green)](https://example.com)\n"
        self.assertHasError(
            CHECK["check_badges"]("English", draft_outside, draft=True)[1],
            "badge outside the required row",
        )

        no_badge_empty_alt = hdr + "Desc.\n\n![](./demo.png)\n"
        nb_row, nb_span, nb_errs = CHECK["_check_badges_with_span"]("English", no_badge_empty_alt)
        self.assertEqual(nb_row, "")
        self.assertIsNone(nb_span)
        self.assertHasError(nb_errs, "needs 1–4 badges after its description (found 0)")
        self.assertHasError(
            CHECK["empty_alt_errors"]("English", no_badge_empty_alt, nb_row, badge_span=nb_span),
            "image needs a descriptive alt text",
        )

        comment_before_badges = hdr + f"Desc.\n\n<!-- reviewed -->\n{badge_lic}\n"
        self.assertEqual(CHECK["check_badges"]("English", CHECK["document_views"](comment_before_badges)[1])[1], [])

        # P1-3: Reference-style and <img/source srcset> Shields.io badges outside badge row are caught.
        for extra, expected_err in (
            ("![Build][ci]\n\n[ci]: https://img.shields.io/badge/Build-passing-green\n", "reference-style Shields.io badge"),
            ("[![Build][ci]][u]\n\n[ci]: https://img.shields.io/badge/Build-passing-green\n[u]: https://example.com\n", "reference-style Shields.io badge"),
            ("![ci]\n\n[ci]: https://img.shields.io/badge/Build-passing-green\n", "reference-style Shields.io badge"),
            ('<picture><source srcset="https://img.shields.io/badge/Build-passing-green"><img src="./demo.png" alt="Demo"></picture>\n', "HTML Shields.io badge"),
            ('<img srcset="https://img.shields.io/badge/Build-passing-green 2x" src="./demo.png" alt="CI">\n', "HTML Shields.io badge"),
            # First-definition-wins: first [ci] is shields.io, second [ci] is benign.
            ("![Build][ci]\n\n[ci]: https://img.shields.io/badge/Build-passing-green\n[ci]: ./demo.png\n", "reference-style Shields.io badge"),
        ):
            with self.subTest(extra=extra[:40]):
                self.assertHasError(
                    CHECK["check_badges"]("English", hdr + f"Desc.\n\n{badge_lic}\n\n" + extra)[1],
                    expected_err,
                )

        # P1-4: Balanced-paren image destinations and CommonMark (title) across CONTENT_IMAGE and LINKED_IMAGE.
        self.assertNotEqual(
            CHECK["content_images"]("![Demo](./docs/shot_(dark).png)", ""),
            CHECK["content_images"]("![演示](./docs/shot_(dark)_v2.png)", ""),
        )
        self.assertHasError(
            CHECK["check_badges"](
                "English",
                hdr + f"Desc.\n\n{badge_lic}\n\n[![CI](https://img.shields.io/badge/foo_(bar)-ok-green)](https://example.com)\n",
            )[1],
            "badge outside the required row",
        )
        self.assertHasError(
            CHECK["empty_alt_errors"]("English", "![](./docs/shot_(dark).png (Dark shot))\n", ""),
            "image needs a descriptive alt text",
        )

        # P1-5: Quote-aware HTML tag parsing and html_attributes fixes.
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
            CHECK["html_attributes"]('<img src="./first.png" src="./second.png" alt="Demo">')["src"],
            "./first.png",
        )
        self.assertHasError(
            self.check_pair(en + '\n<img alt="A -> B" src="./missing.png">\n', zh + '\n<img alt="A -> B" src="./missing.png">\n'),
            "missing path: ./missing.png",
        )
        self.assertEqual(CHECK["empty_alt_errors"]("English", '<img alt="A -> B" src="./a.png">', ""), [])
        self.assertHasError(
            self.check_pair(en + '\n<img alt="Demo"src="./missing.png">\n', zh + '\n<img alt="演示"src="./missing.png">\n'),
            "missing path: ./missing.png",
        )
        self.assertIn("target", CHECK["heading_anchors"]('<a title="a -> b" id="target"></a>'))
        self.assertEqual(
            CHECK["signature_errors"](
                "English",
                ENGLISH.replace('alt="OPC.FISH Project"', 'alt="OPC -> FISH"', 1),
                "local",
                ROOT / "docs" / "project.md",
            ),
            [],
        )
        self.assertEqual(
            CHECK["section_external_links"](
                '<img title="a -> b" src="https://github.com/example/upstream/logo.png" alt="Logo">', ""
            ),
            set(),
        )
        self.assertHasError(
            CHECK["check_badges"](
                "English",
                hdr + f"Desc.\n\n{badge_lic}\n\n<img src=https://img.shields.io/badge/CI-ok-green?style=flat alt=CI>\n",
            )[1],
            "HTML Shields.io badge outside the required row",
        )

        # P1-8: folded_section_errors uses unique sentinels and preserves multiline inline code line numbers.
        for prose_bypass in ("Supports inline code highlighting.", "code step"):
            with self.subTest(prose_bypass=prose_bypass):
                doc = f"## Quick Start\n\n{prose_bypass}\n\n<details>\n<summary>Steps</summary>\n\n```bash\ntool run\n```\n\n</details>\n"
                self.assertHasError(
                    CHECK["folded_section_errors"]("English", doc),
                    "folds the steps under Quick Start into <details>",
                )
        multi_inline = "Before `line1\nline2\nline3`.\n\n<details>\n<summary>Steps</summary>\n\n## Quick Start\n\n```bash\ntool run\n```\n\n</details>\n"
        self.assertHasError(
            CHECK["folded_section_errors"]("English", multi_inline),
            "folds Quick Start into <details>",
        )

        # P1-12: Escaped backticks, UNCOMMENTED_DIRECTIVE inline code sentinel, and --fork bypasses.
        self.assertHasError(
            self.check_pair(en + "\nEscaped \\` and [Broken](./does-not-exist.md) and \\`code\\`.\n", zh),
            "missing path: ./does-not-exist.md",
        )
        self.assertEqual(
            self.check_pair(en + "\nDouble \\\\`[ignored](./does-not-exist.md)`.\n", zh),
            [],
        )
        self.assertEqual(
            self.check_pair(en + "\n`--flag` OPTIONAL: enable extra output.\n", zh),
            [],
        )
        self.assertEqual(
            self.check_pair(en + "\n`line1\nline2` OPTIONAL: enable extra output.\n", zh),
            [],
        )
        for fork_bypass in (
            "![Logo](https://github.com/example/upstream/logo.png (Logo))",
            "[https://github.com/example/upstream](https://opc.fish)",
            '<a href="https://opc.fish">https://github.com/example/upstream</a>',
            '<a href="https://opc.fish">https://github.com/example/upstream</a >',
        ):
            with self.subTest(fork_bypass=fork_bypass):
                errs = self.check_pair(
                    en + f"\n## Acknowledgments\n\n{fork_bypass}\n",
                    zh + "\n## 致谢\n\n感谢 [Upstream](https://github.com/example/upstream)。\n",
                    fork=True,
                )
                self.assertHasError(errs, "English Acknowledgments/致谢 section needs an external upstream link")
        self.assertEqual(CHECK["_strip_bare_url_trailing"]("https://example.com/a]"), "https://example.com/a")
        self.assertEqual(CHECK["_strip_bare_url_trailing"]("https://example.com/a}"), "https://example.com/a")
        self.assertEqual(CHECK["_strip_bare_url_trailing"]("https://[::1]"), "https://[::1]")

    def test_p2_anchors_setext_refs_badges_templates_shell_and_directives(self):
        # P2-1 #1: All 5 GitHub heading_anchor_id edge cases.
        for title, expected in (
            ("![Icon](icon.png) Overview", "overview"),
            ("[![Icon](icon.png)](https://example.com) Overview", "overview"),
            ('<img src="icon.png"> Overview', "overview"),
            ("Q&amp;A", "qa"),
            ("[Foo](https://en.wikipedia.org/wiki/A_(b)_c)", "foo"),
        ):
            with self.subTest(title=title):
                self.assertEqual(CHECK["heading_anchor_id"](title), expected)

        # P2-1 #2: Setext underline lines are skipped (no ghost H2 from Title\n=====\n-----).
        setext_double = "Title\n=====\n-----\n\nBody.\n"
        self.assertEqual(CHECK["extract_headings"](setext_double.splitlines()), [(0, 1, "Title")])
        self.assertEqual(CHECK["empty_heading_errors"]("English", setext_double), [])
        self.assertNotIn("", CHECK["heading_anchors"](setext_double))

        # P2-1 #3 & P2-3 #3: Nested missing ref, duplicate case-insensitive ref def, unused def + inline link, empty inline link.
        with TemporaryDirectory() as directory:
            p = Path(directory) / "README.md"
            p.write_text("# Demo\n", encoding="utf-8")
            self.assertHasError(
                CHECK["link_errors"](p, "[![Logo][img]][missing]\n\n[img]: ./README.md\n"),
                "missing reference link definition: missing",
            )
            self.assertHasError(
                CHECK["link_errors"](p, "[![Logo][missing_img]][up]\n\n[up]: ./README.md\n"),
                "missing reference link definition: missing_img",
            )
            self.assertHasError(
                CHECK["link_errors"](p, "[Guide][doc]\n\n[doc]: ./README.md\n[DOC]: ./README.md\n"),
                "duplicate reference link definition: DOC",
            )
            self.assertEqual(
                CHECK["link_errors"](p, "[doc](https://example.com)\n\n[doc]: ./missing.md\n"),
                [],
            )
            for empty_link in ("[Broken]()", "[Broken](   )", "[Broken](<>)", "![Broken]()"):
                with self.subTest(empty_link=empty_link):
                    self.assertHasError(
                        CHECK["link_errors"](p, f"{empty_link}\n"),
                        "has an empty link destination",
                    )

        # P2-1 #4: badge_url/badge_markdown reject backticks and trailing backslashes.
        with self.assertRaises(ValueError):
            CHECK["badge_url"]("Language", "`Python`")
        with self.assertRaises(ValueError):
            CHECK["badge_url"]("Language", "Foo\\")
        with self.assertRaises(ValueError):
            CHECK["badge_markdown"]("License", "MIT", "./dir\\")

        # P2-1 #5: First-definition-wins in section_external_links and content_images.
        self.assertEqual(
            CHECK["section_external_links"](
                "[Up][u]\n",
                "[u]: https://github.com/example/first\n[u]: https://github.com/example/second\n",
            ),
            {"https://github.com/example/first"},
        )
        self.assertEqual(
            CHECK["content_images"](
                "![Demo][d]\n\n[d]: ./first.png\n[d]: ./second.png\n",
                "",
            ),
            {"first.png": 1},
        )

        # P2-1 #6: check_templates rejects 4-space H1, same-line description+badge, combined NOTE+WARNING, and unclosed fence.
        with TemporaryDirectory() as directory:
            for label_case, mutate, expected_err in (
                (
                    "indented-h1",
                    lambda s: s.replace("# {{PROJECT_NAME}}", "    # {{PROJECT_NAME}}", 1),
                    "exact language switch",
                ),
                (
                    "same-line-badge",
                    lambda s: s.replace("{{ONE_LINE_DESCRIPTION}}", "{{ONE_LINE_DESCRIPTION}} {{BADGE_ROW}}", 1).replace("\n{{BADGE_ROW}}\n", "\n", 1),
                    "visible badge row after its description",
                ),
                (
                    "combined-alerts",
                    lambda s: s.replace("> {{IMPORTANT_NOTE}}\n-->\n\n<!--\n", "> {{IMPORTANT_NOTE}}\n\n", 1),
                    "keep NOTE and WARNING in separate blocks",
                ),
                (
                    "unclosed-fence",
                    lambda s: s + "\n```bash\necho unclosed\n",
                    "unclosed fenced code block",
                ),
            ):
                with self.subTest(case=label_case):
                    tpl_dir = Path(directory) / label_case
                    tpl_dir.mkdir()
                    for filename in ("readme-template.md", "readme-zh-CN-template.md"):
                        content = (ROOT / "templates" / filename).read_text(encoding="utf-8")
                        if filename == "readme-template.md":
                            content = mutate(content)
                        (tpl_dir / filename).write_text(content, encoding="utf-8")
                    self.assertHasError(CHECK["check_templates"](tpl_dir), expected_err)

        # P2-1 #7: Setext H1 followed by stray ATX H1 still locates language switch after the Setext H1.
        en = ENGLISH.replace("../assets/", "./assets/").replace("# Readme", "Readme\n======", 1) + "\n# Stray H1\n"
        zh = CHINESE.replace("../assets/", "./assets/") + "\n# 多余一级标题\n"
        en_visible = CHECK["document_views"](en)[1]
        self.assertEqual(
            CHECK["language_switch_errors"](
                "English",
                en_visible,
                {"English": self._docs_dir / SWITCH_NAMES[0], "Chinese": self._docs_dir / SWITCH_NAMES[1]},
                SWITCH_NAMES,
            ),
            [],
        )

        # P2-3 #1 & #2: shell_commands escaped double quote & full-width colon UNCOMMENTED_DIRECTIVE.
        self.assertEqual(
            CHECK["shell_commands"](['echo "5\\" # keep" # strip'], "bash"),
            ['echo "5\\" # keep"'],
        )
        for fw_directive in ("OPTIONAL：Extra.", "REQUIRED：Signature.", "To enable：remove markers."):
            with self.subTest(fw_directive=fw_directive):
                self.assertHasError(
                    CHECK["comment_errors"]("English", "", set(), fw_directive),
                    "still contains uncommented template instructions",
                )

    def test_agent_guides_have_valid_relative_links_and_anchors(self):
        repo_root = ROOT.parent
        guides = (
            repo_root / "AGENTS.md",
            repo_root / "project" / "project-agent-instructions.md",
            repo_root / "releases" / "release-agent-instructions.md",
            repo_root / "changelog" / "changelog-agent-instructions.md",
        )
        for guide in guides:
            with self.subTest(guide=guide.relative_to(repo_root).as_posix()):
                self.assertTrue(guide.is_file(), f"missing guide: {guide}")
                visible = CHECK["document_views"](guide.read_text(encoding="utf-8"))[1]
                self.assertEqual(CHECK["link_errors"](guide, visible), [])


if __name__ == "__main__":
    unittest.main()
