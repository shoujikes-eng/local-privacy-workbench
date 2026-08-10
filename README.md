# 隐私闸门 · Local Privacy Workbench

[![Tests](https://github.com/shoujikes-eng/local-privacy-workbench/actions/workflows/tests.yml/badge.svg)](https://github.com/shoujikes-eng/local-privacy-workbench/actions/workflows/tests.yml)
[![License](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB.svg)](https://www.python.org/)
[![Platform](https://img.shields.io/badge/platform-macOS%2013%2B-black.svg)](#系统要求)

**[English](README_EN.md) | 简体中文**

隐私闸门是一个中文优先、可审计、运行时完全本地的文档脱敏工作台。它放在 ChatGPT、大模型、办公软件或其他外部服务之前，先在本机生成可复核的脱敏副本。

> 自动脱敏无法保证 100% 无漏检。本项目不是“一键合规”工具；向外部发送前必须人工复核。

![隐私闸门工作台（纯合成演示数据）](docs/assets/workbench.png)

## 为什么做这个项目

“把文件发给云端 AI 脱敏”本身就已经向外部交付了原文。隐私闸门把识别、OCR、人工复核和安全副本导出留在本机，适合财务、合同、客户资料、项目台账等办公文档在外发前的预处理。

```mermaid
flowchart LR
    A["本机原始文件"] --> B["规则、校验码与本地 OCR"]
    B --> C["人工复核与稳定化名"]
    C --> D["安全副本导出"]
    D --> E["导出后本地复检"]
    E --> F["外部 AI / 办公软件 / 第三方"]
```

## 核心能力

- **多格式本地处理**：TXT、Markdown、CSV、JSON、XML、HTML、LOG、XLS、XLSX、XLSM、DOC、DOCX、PDF 和常见图片。
- **中文敏感信识别**：身份证、手机号、座机、邮箱、银行卡、账号、企业代码、护照、车牌、姓名、机构、地址、项目、单号、密钥等。
- **Excel 语义扫描**：识别非首行表头、姓名/租户/客户列、铺号/房号/车位号、高密度疑似主体列、项目名、工作表页签和文件名。
- **稳定化名**：同一任务中的相同原文使用同一替代值，例如 `[人员A]`、`[主体A]`。
- **可视复核**：每个命中项都可启用/禁用或修改替代值。
- **安全副本**：PDF/图片把遮罩烧入像素；DOCX 重建可见内容；XLSX 清理批注、图片、外链和主要元数据。
- **导出后复检**：安全副本自动再扫描一次，对明显残留进行提示。
- **无外部 API**：前端无 CDN、无遥测，HTTP 服务强制绑定 `127.0.0.1`。

## 系统要求

- macOS 13 或更高版本
- Python 3.10+
- Xcode Command Line Tools（编译 Apple Vision OCR）
- Poppler（仅 PDF 转换需要）
- LibreOffice（仅旧版 DOC/XLS 本地转换需要）

> 当前扫描件 OCR 使用 macOS Apple Vision，Windows/Linux 尚未支持。文本、XLSX 和 DOCX 引擎的代码是跨平台的，但 v0.1 的完整运行路径仅在 macOS 上验证。

## 快速开始

```bash
git clone https://github.com/shoujikes-eng/local-privacy-workbench.git
cd local-privacy-workbench
./setup.command
./run.command
```

如需处理 PDF：

```bash
brew install poppler
```

如需处理旧版 Word/Excel：

```bash
brew install --cask libreoffice
```

然后打开 [http://127.0.0.1:4180](http://127.0.0.1:4180)。

也可手动安装：

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
./scripts/build_ocr.command
LPW_PYTHON="$PWD/.venv/bin/python" ./run.command
```

## 使用方法

1. 拖入文件，等待本地扫描。
2. 复核命中类型、原文、替换值和置信度。
3. 对疑似项逐条确认；日期和金额默认只提示、不替换。
4. 生成安全副本，检查导出后复检结果；PDF 会在生成后立即下载。
5. 人工打开副本做最终检查，再交给外部系统。

> PDF 会被重建为页面图像并将遮罩烧入像素。为避免大文件被第二次整份 OCR 阻塞，PDF 下载后不自动执行完整复检，必须人工逐页检查。

## 数据与网络边界

- 原文：`data/originals/`
- 脱敏副本：`data/sanitized/`
- 任务、命中项和本地审计日志：`data/local_privacy.sqlite3`
- 这些路径均被 `.gitignore` 排除。
- 运行时不请求云端模型或第三方服务。

默认数据目录未另行加密；请开启 FileVault，并将 `LPW_DATA_DIR` 设置到不受 iCloud/OneDrive 同步的目录。完整边界见 [SECURITY.md](SECURITY.md) 和 [docs/PRIVACY.md](docs/PRIVACY.md)。

## 配置

| 环境变量 | 默认值 | 用途 |
| --- | --- | --- |
| `LPW_PORT` | `4180` | 本地 HTTP 端口 |
| `LPW_HOST` | `127.0.0.1` | 只允许回环地址；非回环地址会拒绝启动 |
| `LPW_DATA_DIR` | `./data` | 原文、副本和 SQLite 的本地位置 |
| `LPW_PYTHON` | 自动检测 | 指定 Python 解释器 |
| `LPW_PDFTOPPM` | 自动检测 | 指定 Poppler 的 `pdftoppm` 可执行文件 |
| `LPW_SOFFICE` | 自动检测 | 指定 LibreOffice 的 `soffice` 可执行文件（DOC/XLS 转换） |

## 文档

- [架构与数据流](docs/ARCHITECTURE.md)
- [识别策略与文件处理](docs/DETECTION.md)
- [隐私与本地数据边界](docs/PRIVACY.md)
- [路线图](docs/ROADMAP.md)
- [安全政策](SECURITY.md)
- [第三方生态和许可边界](THIRD_PARTY.md)

## 开发与测试

```bash
.venv/bin/python -m unittest discover -s tests -v
```

所有测试数据都是合成数据。贡献代码前请阅读 [CONTRIBUTING.md](CONTRIBUTING.md)，不要在 Issue、PR、截图或测试样本中提交真实敏感数据。

## 开源许可

代码使用 [Apache License 2.0](LICENSE)。项目为独立实现，未复制 AGPL 项目代码。
