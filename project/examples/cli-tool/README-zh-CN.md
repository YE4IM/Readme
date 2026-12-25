<p align="center">
<a href="https://opc.fish" title="OPC.FISH Project."><picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/YE4IM/Readme/main/project/assets/opc-fish-project-signature-dark.svg"><img src="https://raw.githubusercontent.com/YE4IM/Readme/main/project/assets/opc-fish-project-signature.svg" alt="OPC.FISH 项目署名" width="720"></picture></a>
</p>

# csvcheck

[English](./README.md) | [**中文**](./README-zh-CN.md)

在命令行中校验 CSV 表头、列类型与必填字段。

[![License: MIT](https://img.shields.io/badge/License-MIT-2563EB?style=flat&labelColor=1F2A37)](../../../LICENSE) [![Version: 1.4.0](https://img.shields.io/badge/Version-1.4.0-D9381E?style=flat&labelColor=1F2A37)](https://example.com/csvcheck/releases/tag/v1.4.0) [![Language: Python](https://img.shields.io/badge/Language-Python-0E8274?style=flat&labelColor=1F2A37)](https://example.com/csvcheck/src) [![Platform: CLI](https://img.shields.io/badge/Platform-CLI-C6286B?style=flat&labelColor=1F2A37)](https://example.com/csvcheck/zh/cli)

[跳转到快速开始](#快速开始)

```console
$ csvcheck orders.csv --schema orders.json
OK orders.csv (128 rows)
```

## 概述

`csvcheck` 在 CSV 导入进入下游任务前拦截缺列与格式异常记录。

```mermaid
flowchart LR
    A["输入 CSV"] --> B["加载 Schema"]
    B --> C["逐行校验"]
    C --> D["输出退出码"]
```

## 环境要求

- Python 3.10 或更高版本。

## 安装

```bash
pip install csvcheck
```

<details>
<summary>从源码安装</summary>

```bash
git clone https://github.com/example/csvcheck.git
cd csvcheck
pip install .
```

</details>

## 快速开始

1. 使用示例文件和 Schema 运行校验：

```bash
csvcheck orders.csv --schema orders.json
```

2. 检查退出码（`0` 表示通过，`1` 表示存在校验失败的行）。

## 功能

- 单条命令批量校验多个 CSV 文件，无需手写循环脚本。
- 输出精简的行列诊断信息，便于直接查看 CI 日志。
- 配置 `CSVCHECK_API_KEY` 后可从远程 Schema 仓库拉取规则。

## 用法

```bash
csvcheck data/*.csv --schema orders.json --format json
```

## 配置

| 环境变量 | 说明 | 默认值 |
|---|---|---|
| `CSVCHECK_API_KEY` | 可选的远程 Schema 仓库凭证（示例占位符：`YOUR_API_KEY`）。 | 未设置 |
| `CSVCHECK_MAX_ERRORS` | 单文件停止前输出的最大错误数。 | `50` |

## 测试

```bash
pytest -q
```

## 许可证

[MIT 许可证](../../../LICENSE)。
