<p align="center">
<a href="https://opc.fish" title="OPC.FISH Project."><picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/YE4IM/Readme/main/project/assets/opc-fish-project-signature-dark.svg"><img src="https://raw.githubusercontent.com/YE4IM/Readme/main/project/assets/opc-fish-project-signature.svg" alt="OPC.FISH Project" width="720"></picture></a>
</p>

# csvcheck

[**English**](./README.md) | [中文](./README-zh-CN.md)

Validate CSV headers, column types, and required values from the command line.

[![License: MIT](https://img.shields.io/badge/License-MIT-2563EB?style=flat&labelColor=1F2A37)](../../../LICENSE) [![Version: 1.4.0](https://img.shields.io/badge/Version-1.4.0-D9381E?style=flat&labelColor=1F2A37)](https://example.com/csvcheck/releases/tag/v1.4.0) [![Language: Python](https://img.shields.io/badge/Language-Python-0E8274?style=flat&labelColor=1F2A37)](https://example.com/csvcheck/src) [![Platform: CLI](https://img.shields.io/badge/Platform-CLI-C6286B?style=flat&labelColor=1F2A37)](https://example.com/csvcheck/en/cli)

[Go to Quick Start](#quick-start)

```console
$ csvcheck orders.csv --schema orders.json
OK orders.csv (128 rows)
```

## Overview

`csvcheck` catches missing columns and malformed records before CSV imports reach downstream jobs.

```mermaid
flowchart LR
    A["Input CSV"] --> B["Load schema"]
    B --> C["Validate rows"]
    C --> D["Report exit code"]
```

## Requirements

- Python 3.10 or later.

## Installation

```bash
pip install csvcheck
```

<details>
<summary>Install from source</summary>

```bash
git clone https://github.com/example/csvcheck.git
cd csvcheck
pip install .
```

</details>

## Quick Start

1. Run validation against a sample file and schema:

```bash
csvcheck orders.csv --schema orders.json
```

2. Check the exit code (`0` means valid; `1` means one or more rows failed validation).

## Features

- Check multiple CSV files in a single command without shell loops.
- Emit concise line-and-column diagnostics suitable for CI logs.
- Support optional remote schema lookup when `CSVCHECK_API_KEY` is configured.

## Usage

```bash
csvcheck data/*.csv --schema orders.json --format json
```

## Configuration

| Variable | Description | Default |
|---|---|---|
| `CSVCHECK_API_KEY` | Token for optional remote schema registry lookup (for example, `YOUR_API_KEY`). | Unset |
| `CSVCHECK_MAX_ERRORS` | Maximum errors printed per file before stopping. | `50` |

## Tests

```bash
pytest -q
```

## License

[MIT License](../../../LICENSE).
