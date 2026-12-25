<p align="center">
<a href="https://opc.fish" title="OPC.FISH Project."><picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/YE4IM/Readme/main/project/assets/opc-fish-project-signature-dark.svg"><img src="https://raw.githubusercontent.com/YE4IM/Readme/main/project/assets/opc-fish-project-signature.svg" alt="OPC.FISH 项目署名" width="720"></picture></a>
</p>

# edge-proxy

[English](./README.md) | [**中文**](./README-zh-CN.md)

在轻量反向代理基础上增加按路由限流与结构化审计日志的派生版本。

[![License: MIT](https://img.shields.io/badge/License-MIT-2563EB?style=flat&labelColor=1F2A37)](#许可证) [![Version: 2.1.0](https://img.shields.io/badge/Version-2.1.0-D9381E?style=flat&labelColor=1F2A37)](https://github.com/example/edge-proxy/releases/tag/v2.1.0) [![Language: Go](https://img.shields.io/badge/Language-Go-0E8274?style=flat&labelColor=1F2A37)](https://github.com/example/edge-proxy/tree/main/cmd) [![Platform: Server](https://img.shields.io/badge/Platform-Server-C6286B?style=flat&labelColor=1F2A37)](https://github.com/example/edge-proxy/blob/main/docs/zh/deploy.md)

## 概述

`edge-proxy` 是基于 [upstream-proxy](https://github.com/example/upstream-proxy) 长期独立维护的派生项目，重点面向小型部署增加按路由限流与 JSON 审计日志。

## 环境要求

- Go 1.22 或更高版本。

## 安装

```bash
go install github.com/example/edge-proxy/cmd/edge-proxy@v2.1.0
```

## 快速开始

使用配置文件启动代理：

```bash
edge-proxy --config ./proxy.yaml
```

## 用法

```bash
edge-proxy --config ./proxy.yaml --log-format json
```

## 致谢

本项目基于 [upstream-proxy](https://github.com/example/upstream-proxy)（派生自 `v1.8.0`）演进而来。衷心感谢上游项目及其原作者与维护者提供核心 HTTP 转发引擎与配置模型。

项目保留了上游原有的 MIT 许可证与版权声明。

## 许可证

[MIT 许可证](../../../LICENSE)。上游代码继续适用原 MIT 许可证声明。
