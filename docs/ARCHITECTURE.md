# 架构与数据流

## 设计目标

隐私闸门的首要目标是：原始文件在脱敏之前不离开本机。因此 v0.1 使用少依赖架构，不需要前端构建器、容器、外部数据库或云端模型。

```mermaid
flowchart TD
    UI["web/ 本地复核界面"] --> HTTP["app.py 本地 HTTP 边界"]
    HTTP --> STORE["store.py 任务、存储与审计"]
    STORE --> ENGINE["privacy_engine.py 识别与导出"]
    ENGINE --> OCR["runtime/local_ocr · Apple Vision"]
    ENGINE --> OFFICE["LibreOffice · DOC/XLS 本地转换"]
    STORE --> SQLITE["data/local_privacy.sqlite3"]
    STORE --> ORIGINALS["data/originals/"]
    ENGINE --> SANITIZED["data/sanitized/"]
```

## 组件

### `app.py`

- 使用 Python 标准库 `ThreadingHTTPServer`。
- 只允许 `127.0.0.1`、`localhost` 或 `::1`。
- 提供上传、复核、重新扫描、导出和文件下载接口。
- 设置 CSP、`no-store`、`X-Content-Type-Options` 和禁止嵌入等安全响应头。

### `store.py`

- 使用 SHA-256 防止重复上传。
- 保存原始文件、脱敏副本、扫描结果和最小化审计日志。
- 审计日志主动剔除 `original`、`text`、`content` 和 `preview` 等字段。
- 导出完成后先登记安全副本，确保文件立即可下载。
- 文本、表格、文档和图片调用引擎再扫描副本；PDF 采用逐页人工复核，避免整份 OCR 阻塞下载。

### `privacy_engine.py`

- 确定性规则：正则、上下文、身份证校验码、Luhn 校验等。
- 结构化推断：Excel 多行表头、主体列、项目标题和铺号/房号列。
- 稳定化名：同一任务中 `(entity_type, original)` 一致。
- 不同格式的扫描和安全导出适配器。
- 旧版 DOC/XLS 通过独立的临时 LibreOffice 配置目录转成 DOCX/XLSX；临时转换件随任务步骤删除。

### `scripts/ocr.m`

- 使用 Apple Vision `VNRecognizeTextRequest`。
- 输出文本、置信度和归一化边界框 JSON。
- 不传输图片或 OCR 结果到外部服务。

## 任务生命周期

1. 前端在浏览器中读取文件，通过回环 HTTP 发送给本地服务。
2. `store.py` 将文件存入 `data/originals/`并创建本地任务。
3. 引擎扫描可见文本、表头、页签、文件名或 OCR 结果。
4. 用户在 UI 中复核并修改命中项。
5. 引擎生成新文件，不覆盖原件。
6. 引擎对副本再扫描，任务标记为“已生成”或“需再次检查”。

## 扩展点

- 新实体类型：在 `ENTITY_LABELS`、`REPLACEMENT_PREFIX` 和检测器中注册。
- 新文件格式：实现 `scan_*` 和 `export_*`，并在 `scan_file`/`export_file` 路由。
- 新 OCR：保持 `run_vision_ocr` 返回的 `text/confidence/bbox` 契约，或在后续版本中抽象独立 OCR 接口。
- 本地模型：应作为可选的高召回二次扫描，不应取代校验码和人工复核。
