<p align="center">
<a href="https://opc.fish" title="OPC.FISH Project."><picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/YE4IM/Readme/main/project/assets/opc-fish-project-signature-dark.svg"><img src="https://raw.githubusercontent.com/YE4IM/Readme/main/project/assets/opc-fish-project-signature.svg" alt="OPC.FISH Project" width="720"></picture></a>
</p>

# edge-proxy

[**English**](./README.md) | [中文](./README-zh-CN.md)

Lightweight reverse proxy fork adding per-route rate limits and structured audit logs.

[![License: MIT](https://img.shields.io/badge/License-MIT-2563EB?style=flat&labelColor=1F2A37)](#license) [![Version: 2.1.0](https://img.shields.io/badge/Version-2.1.0-D9381E?style=flat&labelColor=1F2A37)](https://github.com/example/edge-proxy/releases/tag/v2.1.0) [![Language: Go](https://img.shields.io/badge/Language-Go-0E8274?style=flat&labelColor=1F2A37)](https://github.com/example/edge-proxy/tree/main/cmd) [![Platform: Server](https://img.shields.io/badge/Platform-Server-C6286B?style=flat&labelColor=1F2A37)](https://github.com/example/edge-proxy/blob/main/docs/en/deploy.md)

## Overview

`edge-proxy` is a long-term maintained fork of [upstream-proxy](https://github.com/example/upstream-proxy), focused on per-route rate limiting and JSON audit logging for small deployments.

## Requirements

- Go 1.22 or later.

## Installation

```bash
go install github.com/example/edge-proxy/cmd/edge-proxy@v2.1.0
```

## Quick Start

Start the proxy with a config file:

```bash
edge-proxy --config ./proxy.yaml
```

## Usage

```bash
edge-proxy --config ./proxy.yaml --log-format json
```

## Acknowledgments

This project builds on [upstream-proxy](https://github.com/example/upstream-proxy) (forked from `v1.8.0`). Thank you to the upstream project and its authors and maintainers for the core HTTP forwarding engine and configuration model.

The original MIT license and copyright notices from upstream are retained alongside our additions.

## License

[MIT License](../../../LICENSE). Upstream code remains covered by the original MIT License notice.
