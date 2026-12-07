<p align="center">
<a href="https://opc.fish" title="OPC.FISH Project."><picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/YE4IM/Readme/main/project/assets/opc-fish-project-signature-dark.svg"><img src="https://raw.githubusercontent.com/YE4IM/Readme/main/project/assets/opc-fish-project-signature.svg" alt="OPC.FISH Project" width="720"></picture></a>
</p>

# Readme

[**English**](./README.md) | [中文](./README-zh-CN.md)

Writing guides and bilingual Markdown templates for agents preparing GitHub project READMEs, release notes, and changelogs.

[![License: MIT](https://img.shields.io/badge/License-MIT-2563EB?style=flat&labelColor=1F2A37)](./LICENSE)

[Go to Quick Start](#quick-start)

## Overview

Choose a guide for what you want to publish. You can read the guides and templates on GitHub or in a local checkout. No installation is required.

The README guide and templates apply to GitHub projects maintained by this repository’s owner, including projects under a personal account. Third-party projects follow their own attribution rules.

| Deliverable | Writing guide | Templates |
| --- | --- | --- |
| Project introduction in `README.md` and `README-zh-CN.md` | [Project README guide](./project/project-agent-instructions.md) | [English](./project/templates/readme-template.md) · [中文](./project/templates/readme-zh-CN-template.md) |
| A single bilingual description for one GitHub Release | [Release notes guide](./releases/release-agent-instructions.md) | [Bilingual release template](./releases/release-template.md) |
| A project-wide changelog with version entries | [Changelog guide](./changelog/changelog-agent-instructions.md) | [English](./changelog/changelog-version-template.md) · [中文](./changelog/changelog-version-zh-CN-template.md) |

## Quick Start

1. Open the guide for your deliverable and share it with an agent that can read the target repository.
2. Ask the agent to verify the project facts, use the matching template, and remove unused sections.
3. Save a project README as `README.md` and `README-zh-CN.md`, paste a single bilingual release note into GitHub Releases, or add the version entry to your project changelog.

For project READMEs, center the OPC.FISH signature above the title in both files. Below the introduction, use the same row of 1–4 clickable static Shields.io badges. Include each verified category in the order `License`, `Version`, `Language`, and `Platform`. Use `Source: Repository` only if none of those categories can be verified. Check the finished pair before publishing. [Badge rules](./project/project-agent-instructions.md#必填徽章) · [English example](./project/docs/project.md) · [中文示例](./project/docs/project-zh-CN.md)

**Badge color examples**

![License: MIT](https://img.shields.io/badge/License-MIT-2563EB?style=flat&labelColor=1F2A37) ![Version: 1.0.0](https://img.shields.io/badge/Version-1.0.0-D9381E?style=flat&labelColor=1F2A37) ![Language: JavaScript](https://img.shields.io/badge/Language-JavaScript-0E8274?style=flat&labelColor=1F2A37) ![Platform: Web](https://img.shields.io/badge/Platform-Web-C6286B?style=flat&labelColor=1F2A37)

For a GitHub Release, verify the target tag or commit and the comparison range on the same release line. Use the verified release identifier as the GitHub title unless the project has an established title convention. Start the body with a summary, then write the English and Chinese sections in that order, separated by a standalone `---`. Include the pre-release warning in both languages when applicable. [Pre-release](./releases/examples/prerelease.md) · [Stable patch](./releases/examples/patch.md) · [Initial release](./releases/examples/initial.md)

The CHANGELOG examples show an unreleased entry, a maintenance-line patch, and an initial release. [English](./changelog/examples/CHANGELOG.md) · [中文](./changelog/examples/CHANGELOG-zh-CN.md)

The same set of releases illustrates which baseline to use for the stable Release and for a changelog that records RCs individually. [Stable Release](./releases/examples/stable-after-rc.md) · [English CHANGELOG](./changelog/examples/CHANGELOG-rc-history.md) · [中文 CHANGELOG](./changelog/examples/CHANGELOG-rc-history-zh-CN.md)

## Checks

Run these commands from the repository root. They need Python 3.8 or later and no packages.

### Project README

```bash
python3 project/scripts/check-readme.py all
python3 project/scripts/test-readme-checks.py
python3 project/scripts/check-readme.py pair /path/to/README.md /path/to/README-zh-CN.md --signature remote
```

The first two commands check the templates and bundled README pairs, then run the regression tests. Project READMEs require bilingual delivery (`README.md` and `README-zh-CN.md`). For your own pair, use `--signature remote` for the shared images or `--signature local` for copies in the target repository. Add `--draft` to allow editorial TODOs (including in the badge slot or badge destinations). The checker compares section counts and heading levels, alerts, non-signature content images, and Installation, Quick Start, Usage, Tests, Deployment, and Development commands; it also checks for empty headings, relative links (including `<img src>` and `<source srcset>`), anchors, explicit reference-style link definitions (`[guide][install]` and `[install][]`), template residue, secret patterns (including connection strings), the required row of 1–4 matching badges, the signature, and folded core steps. Verify project facts, commands and rendered layout, and check that shortcut reference links such as `[install]` have definitions. For targeted edits, run the same check before and after and report existing failures separately.

To generate a badge image URL, pass its category and verified value to the `badge` subcommand. For example, `python3 project/scripts/check-readme.py badge License MIT` prints the image URL used above. Verify the chosen badge values and their link destinations against the target repository.

### Release notes

```bash
python3 releases/scripts/test-release-templates.py
python3 releases/scripts/check-release-docs.py release /path/to/release.md
```

The test renders the Release template against its fixtures. Release notes require bilingual delivery in one body separated by `---`. The checker requires Breaking Changes before Highlights and other change categories, rejects relative paths (except `#...` in-page anchors), scans for secrets and folded core items or primary steps, and compares the category set (including split `Deprecated` / `Removed`), item counts, visible alerts (at most one `WARNING`, immediately after the summary), issue references, contributor handles, fenced shell commands, checksums, and recognizable shared download, PR/issue, or comparison links (including bare URLs). It also compares images in Highlights. It does not enforce the full Added, Fixed, or Security order.

Add `--prerelease` to check for a warning after each language’s summary. Use `--draft` for editorial TODOs while facts or required upgrade steps are pending, and rerun the check without that flag for final copy. Review custom category translations, localized guides, commands and factual equivalence against the release evidence. Direct download links, including recognizable extensionless installers, must point to the same asset. Record copy readiness and publication status in the handoff.

### Changelog

```bash
python3 changelog/scripts/test-changelog-templates.py
python3 changelog/scripts/check-release-docs.py changelog /path/to/CHANGELOG.md /path/to/CHANGELOG-zh-CN.md
```

Pass one path for a single-language changelog. For one file containing both languages separated by a standalone `---`, add `--bilingual`; a bilingual changelog in one file shares one set of Markdown reference definitions across languages, so define a reused version link once. Add `--draft` to allow editorial TODOs, including a publication-date TODO that is still unverified.

The checker applies the same category, alert, secret, folding, command, checksum, contributor-handle, and shared-link comparison as the Release checker, rejects level-one headings after version sections and language headings in `--bilingual`, and does not enforce the full Added, Fixed, or Security order. Published entries support dash or parenthesized ISO dates, with an optional label such as `Pre-release` after the date, in newest-first order with ties allowed; a changelog that groups versions by release line instead of global publication date fails that check. An explicit pre-release label requires a warning even for a custom version identifier. Both languages must agree on release status. Keep `Unreleased` undated.

Verify version headings, migration steps and dates against the repository. For targeted updates, report the new entry’s result and the whole file’s result separately. Before publication, record copy readiness separately from publication status.

## License

[MIT License](./LICENSE).
