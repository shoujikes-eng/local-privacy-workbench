# 参考生态与许可边界

本项目的功能边界参考了以下公开产品与项目，但当前代码为独立实现：

- [Microsoft Presidio](https://github.com/microsoft/presidio) — MIT，可扩展 PII 识别引擎。
- [CN PII Anonymization](https://github.com/neednlab/cn_pii_anonymization) — MIT，中文 PII 和 Paddle 生态。
- [AIguard PII Detection Fast](https://huggingface.co/ZJUICSR/AIguard-pii-detection-fast) — Apache-2.0，可选的中文小模型方向。
- [OpenAI Privacy Filter](https://github.com/openai/privacy-filter) — Apache-2.0，英文文本 PII 小模型。
- [Philter](https://github.com/philterd/philter) — Apache-2.0，离线文档过滤引擎。
- [doc_redaction](https://github.com/seanpedrick-case/doc_redaction) — AGPL-3.0，用于产品功能对照；本项目不复制其代码。

若后续引入上述任何代码或模型权重，必须在发行前增加对应的版权文件、模型卡、来源和许可证。

## 可选的外部系统工具

- [LibreOffice](https://www.libreoffice.org/) 用于在本机将旧版 DOC/XLS 转为 DOCX/XLSX。项目只调用用户本机安装的 `soffice`，不分发 LibreOffice 二进制文件。
- [Poppler](https://poppler.freedesktop.org/) 用于在本机渲染 PDF 页面。项目只调用用户本机安装的 `pdftoppm`，不分发 Poppler 二进制文件。
