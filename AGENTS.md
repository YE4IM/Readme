# AGENTS.md

Repository routing guide for agents working with the writing specifications, templates, and checkers in this repo.

## Deliverable Routing

| Deliverable | Guide | Template(s) | Examples |
| --- | --- | --- | --- |
| Project README (`README.md` + `README-zh-CN.md`, mandatory bilingual) | [project/project-agent-instructions.md](./project/project-agent-instructions.md) | [EN](./project/templates/readme-template.md) · [ZH](./project/templates/readme-zh-CN-template.md) | [project/docs/](./project/docs/) · [project/examples/](./project/examples/) |
| GitHub Release notes (single bilingual body separated by `---`) | [releases/release-agent-instructions.md](./releases/release-agent-instructions.md) | [Bilingual](./releases/release-template.md) | [releases/examples/](./releases/examples/) |
| Project CHANGELOG (version entries) | [changelog/changelog-agent-instructions.md](./changelog/changelog-agent-instructions.md) | [EN](./changelog/changelog-version-template.md) · [ZH](./changelog/changelog-version-zh-CN-template.md) | [changelog/examples/](./changelog/examples/) |

## Core Rules

1. **Verify facts from the target repository first.** Never invent commands, versions, licenses, links, outputs, screenshots, or upstream origins.
2. **Never include secrets.** Use obvious placeholders (such as `YOUR_API_KEY` or `$API_TOKEN`).
3. **Never perform unauthorized actions.** Do not edit unrelated files, create/push Git commits, branches, or tags, open/merge PRs, or publish externally unless explicitly requested in the current task.
4. **Follow each deliverable's exact language and formatting rules** in its guide above (do not mix README, Release Notes, and CHANGELOG layouts).

## Verification Commands

Run from the repository root (Python 3.8+, stdlib only):

```bash
python3 project/scripts/check-readme.py all
python3 project/scripts/test-readme-checks.py
python3 releases/scripts/test-release-templates.py
python3 changelog/scripts/test-changelog-templates.py
```

Common flags for checking generated artifacts:

- README pair: `python3 project/scripts/check-readme.py pair <README.md> <README-zh-CN.md> --signature <remote|local> [--fork] [--draft]`
- Badge helper: `python3 project/scripts/check-readme.py badge <License|Version|Language|Platform|Source> <value> [--href <url>]`
- Release notes: `python3 releases/scripts/check-release-docs.py release <release.md> [--prerelease] [--draft]`
- Changelog: `python3 changelog/scripts/check-release-docs.py changelog <CHANGELOG.md> [CHANGELOG-zh-CN.md | --bilingual] [--draft]`
