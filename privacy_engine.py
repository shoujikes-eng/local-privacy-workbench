from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterable


APP_DIR = Path(__file__).resolve().parent
RUNTIME_DIR = APP_DIR / "runtime"


ENTITY_LABELS = {
    "CN_ID_CARD": "身份证号",
    "CN_MOBILE": "手机号码",
    "LANDLINE": "固定电话",
    "EMAIL": "电子邮箱",
    "BANK_CARD": "银行卡号",
    "BANK_ACCOUNT": "银行账号",
    "USCC": "统一社会信用代码",
    "PASSPORT": "护照号码",
    "PLATE_NUMBER": "车牌号码",
    "PERSON": "人员姓名",
    "COMPANY": "公司机构",
    "ADDRESS": "详细地址",
    "PROJECT": "项目名称",
    "PROPERTY_UNIT": "铺号或房产单元",
    "BUSINESS_PARTY": "往来主体",
    "SUSPECTED_ENTITY": "疑似姓名或机构",
    "SHEET_NAME": "工作表页签",
    "FILE_NAME": "文件名称",
    "SEAL": "印章或签章",
    "DOCUMENT_NUMBER": "业务单号",
    "SECRET": "密码或密钥",
    "DATE": "日期",
    "AMOUNT": "金额",
}

DEFAULT_DISABLED_TYPES = {"DATE", "AMOUNT"}

REPLACEMENT_PREFIX = {
    "CN_ID_CARD": "身份证",
    "CN_MOBILE": "手机号",
    "LANDLINE": "电话",
    "EMAIL": "邮箱",
    "BANK_CARD": "银行卡",
    "BANK_ACCOUNT": "银行账号",
    "USCC": "企业代码",
    "PASSPORT": "护照",
    "PLATE_NUMBER": "车牌",
    "PERSON": "人员",
    "COMPANY": "公司",
    "ADDRESS": "地址",
    "PROJECT": "项目",
    "PROPERTY_UNIT": "铺位",
    "BUSINESS_PARTY": "主体",
    "SUSPECTED_ENTITY": "主体",
    "SHEET_NAME": "页签",
    "FILE_NAME": "文件",
    "SEAL": "印章",
    "DOCUMENT_NUMBER": "单号",
    "SECRET": "密钥",
    "DATE": "日期",
    "AMOUNT": "金额",
}


def _digits(value: str) -> str:
    return re.sub(r"\D", "", value)


def valid_cn_id(value: str) -> bool:
    value = value.upper()
    if not re.fullmatch(r"[1-9]\d{16}[\dX]", value):
        return False
    try:
        dt.date(int(value[6:10]), int(value[10:12]), int(value[12:14]))
    except ValueError:
        return False
    weights = [7, 9, 10, 5, 8, 4, 2, 1, 6, 3, 7, 9, 10, 5, 8, 4, 2]
    checks = "10X98765432"
    return checks[sum(int(number) * weight for number, weight in zip(value[:17], weights)) % 11] == value[-1]


def valid_luhn(value: str) -> bool:
    value = _digits(value)
    if not 16 <= len(value) <= 19 or len(set(value)) == 1:
        return False
    total = 0
    parity = len(value) % 2
    for index, char in enumerate(value):
        number = int(char)
        if index % 2 == parity:
            number *= 2
            if number > 9:
                number -= 9
        total += number
    return total % 10 == 0


def valid_phone(value: str) -> bool:
    number = _digits(value)
    if number.startswith("86") and len(number) == 13:
        number = number[2:]
    return bool(re.fullmatch(r"1[3-9]\d{9}", number))


def valid_date(value: str) -> bool:
    groups = re.search(r"(20\d{2})[年/.\-](\d{1,2})[月/.\-](\d{1,2})日?", value)
    if not groups:
        return False
    try:
        dt.date(*(int(part) for part in groups.groups()))
        return True
    except ValueError:
        return False


Validator = Callable[[str], bool]


@dataclass(frozen=True)
class Detector:
    entity_type: str
    pattern: re.Pattern[str]
    confidence: float
    priority: int
    group: str | int = 0
    validator: Validator | None = None
    detector: str = "规则与校验"


DETECTORS = [
    Detector(
        "CN_ID_CARD",
        re.compile(r"(?<!\d)(?P<value>[1-9]\d{5}(?:18|19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}[\dXx])(?!\d)"),
        1.0,
        5,
        "value",
        valid_cn_id,
    ),
    Detector(
        "EMAIL",
        re.compile(r"(?<![\w.+-])(?P<value>[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,})(?![\w.-])", re.I),
        0.99,
        10,
        "value",
    ),
    Detector(
        "CN_MOBILE",
        re.compile(r"(?<!\d)(?P<value>(?:\+?86[-\s]?)?1[3-9]\d[-\s]?\d{4}[-\s]?\d{4})(?!\d)"),
        0.99,
        10,
        "value",
        valid_phone,
    ),
    Detector(
        "BANK_CARD",
        re.compile(r"(?<!\d)(?P<value>(?:\d[ -]?){15,18}\d)(?!\d)"),
        0.98,
        15,
        "value",
        valid_luhn,
    ),
    Detector(
        "USCC",
        re.compile(r"(?<![0-9A-Z])(?P<value>[159Y][1239][0-9ABCDEFGHJKLMNPQRTUWXY]{16})(?![0-9A-Z])", re.I),
        0.95,
        20,
        "value",
    ),
    Detector(
        "PASSPORT",
        re.compile(r"(?:(?:护照|Passport|证件号)\s*[号码No.：:#-]*\s*)(?P<value>[EeGgPpSsDd]\d{7,8}|[Ee][Aa]\d{7})"),
        0.93,
        22,
        "value",
    ),
    Detector(
        "PLATE_NUMBER",
        re.compile(r"(?<![\u4e00-\u9fffA-Z0-9])(?P<value>[京津沪渝冀豫云辽黑湘皖鲁新苏浙赣鄂桂甘晋蒙陕吉闽贵粤青藏川宁琼][A-Z][·\- ]?[A-Z0-9]{5,6})(?![A-Z0-9])", re.I),
        0.96,
        25,
        "value",
    ),
    Detector(
        "LANDLINE",
        re.compile(r"(?:固定电话|座机|联系电话|电话|Tel)\s*[：:]*\s*(?P<value>0\d{2,3}[-\s]?\d{7,8}(?:[-转]\d{1,6})?)", re.I),
        0.94,
        25,
        "value",
    ),
    Detector(
        "LANDLINE",
        re.compile(r"(?<!\d)(?P<value>0\d{2,3}[-\s]\d{7,8}(?:[-转]\d{1,6})?)(?!\d)"),
        0.96,
        26,
        "value",
        detector="固定号码结构规则",
    ),
    Detector(
        "SECRET",
        re.compile(r"(?:密码|口令|Password|API[ _-]?Key|Secret|Token)\s*[：:=#]*\s*(?P<value>[^\s,，;；]{4,128})", re.I),
        0.97,
        28,
        "value",
    ),
    Detector(
        "DOCUMENT_NUMBER",
        re.compile(
            r"(?:订单号|单据号|单号|合同编号|合同号|协议编号|收据编号|收据号|发票号码|发票号|"
            r"票据号码|凭证号|流水号|交易号|业务编号|客户编号|项目编号|租赁编号|快递单号|运单号|"
            r"房号|车位号|N[o0eº°]\.?)\s*[：:#-]*\s*(?P<value>[A-Z0-9][A-Z0-9_.\-/]{2,48})",
            re.I,
        ),
        0.95,
        30,
        "value",
    ),
    Detector(
        "BANK_ACCOUNT",
        re.compile(r"(?:银行账号|账户号|付款账号|收款账号|账号|Account)\s*[：:#-]*\s*(?P<value>[A-Z0-9][A-Z0-9 -]{5,31})", re.I),
        0.91,
        32,
        "value",
    ),
    Detector(
        "BANK_ACCOUNT",
        re.compile(r"(?<!\d)(?P<value>\d{12,24})(?!\d)"),
        0.84,
        33,
        "value",
        detector="长数字账号高召回规则",
    ),
    Detector(
        "COMPANY",
        re.compile(r"(?P<value>[\u4e00-\u9fffA-Z0-9（）()·&]{2,48}(?:有限责任公司|股份有限公司|有限公司|集团有限公司|集团|公司))", re.I),
        0.88,
        40,
        "value",
        detector="中文机构后缀规则",
    ),
    Detector(
        "PERSON",
        re.compile(r"(?:今收到|收到|姓名|联系人|经办人|收款人|付款人|客户|承租人|出租人|法定代表人|负责人|签字人|签章人)\s*[：:]*\s*(?P<value>[\u4e00-\u9fff·]{2,12})"),
        0.87,
        42,
        "value",
        detector="中文上下文规则",
    ),
    Detector(
        "PROPERTY_UNIT",
        re.compile(r"(?P<value>[A-Z0-9一二三四五六七八九十百千栋幢座区\-]{1,16}号?(?:车位|商铺|铺位|房间|房|室))(?![A-Z0-9])", re.I),
        0.88,
        43,
        "value",
        detector="房产单元结构规则",
    ),
    Detector(
        "ADDRESS",
        re.compile(
            r"(?:合同订立地点|订立地点|联系地址|开户地址|注册地址|项目地址|地址|住址|地点)"
            r"\s*[：:]*\s*(?![：:\s]*\[)(?P<value>[^\n,，;；]{6,90})"
        ),
        0.84,
        44,
        "value",
        detector="中文地址上下文",
    ),
    Detector(
        "PROJECT",
        re.compile(r"(?:项目名称|项目|楼盘|小区|工程名称)\s*[：:]*\s*(?P<value>[\u4e00-\u9fffA-Z0-9（）()·\-]{2,40})", re.I),
        0.84,
        46,
        "value",
        detector="业务上下文规则",
    ),
    Detector(
        "PROJECT",
        re.compile(r"(?<![\u4e00-\u9fffA-Z0-9])(?P<value>[\u4e00-\u9fff]{2,20}(?:小区|花园|华庭|广场|大厦|中心|园区|商场|公寓|社区|苑|城)\d*)(?![\u4e00-\u9fffA-Z0-9])", re.I),
        0.82,
        47,
        "value",
        detector="中文项目后缀规则",
    ),
    Detector(
        "DATE",
        re.compile(r"(?<!\d)(?P<value>20\d{2}[年/.\-]\d{1,2}[月/.\-]\d{1,2}日?)(?!\d)"),
        0.93,
        70,
        "value",
        valid_date,
    ),
    Detector(
        "AMOUNT",
        re.compile(r"(?P<value>(?:人民币|RMB|￥|¥)\s*[0-9][0-9,]*(?:\.\d{1,2})?|[0-9][0-9,]*(?:\.\d{1,2})?\s*元)"),
        0.88,
        75,
        "value",
    ),
]


HEADER_TYPES = {
    "姓名": "PERSON",
    "联系人": "PERSON",
    "客户名称": "PERSON",
    "身份证": "CN_ID_CARD",
    "证件号码": "CN_ID_CARD",
    "手机号": "CN_MOBILE",
    "手机号码": "CN_MOBILE",
    "联系电话": "CN_MOBILE",
    "邮箱": "EMAIL",
    "银行卡": "BANK_CARD",
    "银行账号": "BANK_ACCOUNT",
    "账号": "BANK_ACCOUNT",
    "公司名称": "COMPANY",
    "单位名称": "COMPANY",
    "机构名称": "COMPANY",
    "详细地址": "ADDRESS",
    "联系地址": "ADDRESS",
    "地址": "ADDRESS",
    "项目名称": "PROJECT",
    "项目": "PROJECT",
    "订单号": "DOCUMENT_NUMBER",
    "单据号": "DOCUMENT_NUMBER",
    "合同编号": "DOCUMENT_NUMBER",
    "合同号": "DOCUMENT_NUMBER",
    "发票号码": "DOCUMENT_NUMBER",
    "发票号": "DOCUMENT_NUMBER",
    "凭证号": "DOCUMENT_NUMBER",
    "流水号": "DOCUMENT_NUMBER",
    "交易号": "DOCUMENT_NUMBER",
    "车牌号": "PLATE_NUMBER",
    "统一社会信用代码": "USCC",
    "租户": "BUSINESS_PARTY",
    "承租人": "BUSINESS_PARTY",
    "承租方": "BUSINESS_PARTY",
    "出租人": "BUSINESS_PARTY",
    "出租方": "BUSINESS_PARTY",
    "租赁方": "BUSINESS_PARTY",
    "客户": "BUSINESS_PARTY",
    "供应商": "BUSINESS_PARTY",
    "商户": "BUSINESS_PARTY",
    "往来单位": "BUSINESS_PARTY",
    "往来方": "BUSINESS_PARTY",
    "收款单位": "BUSINESS_PARTY",
    "付款单位": "BUSINESS_PARTY",
    "对方户名": "BUSINESS_PARTY",
    "户名": "BUSINESS_PARTY",
    "单位": "BUSINESS_PARTY",
    "公司": "BUSINESS_PARTY",
    "铺号": "PROPERTY_UNIT",
    "商铺号": "PROPERTY_UNIT",
    "铺位": "PROPERTY_UNIT",
    "房号": "PROPERTY_UNIT",
    "房屋号": "PROPERTY_UNIT",
    "房间号": "PROPERTY_UNIT",
    "单元号": "PROPERTY_UNIT",
    "室号": "PROPERTY_UNIT",
    "车位号": "PROPERTY_UNIT",
    "楼栋": "PROPERTY_UNIT",
    "栋号": "PROPERTY_UNIT",
    "幢号": "PROPERTY_UNIT",
}


def classify_header(value: Any) -> str | None:
    text = re.sub(r"\s+", "", str(value or ""))
    if not text:
        return None
    if any(keyword in text for keyword in ("姓名", "联系人", "经办人", "法定代表人", "负责人")):
        return "PERSON"
    if text in {
        "铺号", "商铺号", "铺位", "房号", "房屋号", "房间号", "单元号", "室号",
        "车位号", "楼栋", "栋号", "幢号",
    }:
        return "PROPERTY_UNIT"
    if text in {"项目", "项目名称", "楼盘", "小区", "园区", "物业名称", "广场名称"}:
        return "PROJECT"
    if any(
        keyword in text
        for keyword in (
            "租户", "承租", "出租", "租赁方", "客户", "供应商", "商户", "往来",
            "收款单位", "付款单位", "对方户名", "户名", "单位名称", "公司名称",
        )
    ):
        return "BUSINESS_PARTY"
    for keyword, entity_type in HEADER_TYPES.items():
        if keyword in text:
            return entity_type
    return None


def _stable_finding_id(entity_type: str, location: str, start: int, end: int, original: str) -> str:
    raw = f"{entity_type}|{location}|{start}|{end}|{original}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:16]


def _alias(index: int) -> str:
    if index <= 26:
        return chr(ord("A") + index - 1)
    return str(index)


def assign_replacements(findings: list[dict[str, Any]]) -> list[dict[str, Any]]:
    mapping: dict[tuple[str, str], str] = {}
    counters: dict[str, int] = {}
    for finding in findings:
        key = (finding["entity_type"], finding["original"])
        if key not in mapping:
            entity_type = finding["entity_type"]
            counters[entity_type] = counters.get(entity_type, 0) + 1
            prefix = REPLACEMENT_PREFIX.get(entity_type, "敏感信息")
            mapping[key] = (
                f"工作表{_alias(counters[entity_type])}"
                if entity_type == "SHEET_NAME"
                else f"[{prefix}{_alias(counters[entity_type])}]"
            )
        finding["replacement"] = mapping[key]
    return findings


def detect_text(text: str, *, location: str = "text", extra: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []
    for rule in DETECTORS:
        for match in rule.pattern.finditer(text):
            try:
                start, end = match.span(rule.group)
                original = match.group(rule.group)
            except (IndexError, KeyError):
                continue
            original = original.strip()
            while start < end and text[start].isspace():
                start += 1
            while end > start and text[end - 1].isspace():
                end -= 1
            original = text[start:end]
            if not original or (rule.validator and not rule.validator(original)):
                continue
            finding = {
                "id": _stable_finding_id(rule.entity_type, location, start, end, original),
                "entity_type": rule.entity_type,
                "label": ENTITY_LABELS[rule.entity_type],
                "original": original,
                "replacement": "",
                "confidence": rule.confidence,
                "detector": rule.detector,
                "location": location,
                "start": start,
                "end": end,
                "enabled": rule.entity_type not in DEFAULT_DISABLED_TYPES,
                "priority": rule.priority,
            }
            if extra:
                finding.update(extra)
            candidates.append(finding)

    candidates.sort(key=lambda item: (item["start"], item["priority"], -(item["end"] - item["start"])))
    selected: list[dict[str, Any]] = []
    for candidate in candidates:
        overlap = next(
            (
                existing
                for existing in selected
                if candidate["start"] < existing["end"] and candidate["end"] > existing["start"]
            ),
            None,
        )
        if overlap is None:
            selected.append(candidate)
        elif candidate["priority"] < overlap["priority"]:
            selected.remove(overlap)
            selected.append(candidate)
    return sorted(selected, key=lambda item: (item["start"], item["end"]))


def make_whole_value_finding(
    text: str,
    entity_type: str,
    location: str,
    *,
    detector: str,
    confidence: float = 0.94,
) -> dict[str, Any]:
    return {
        "id": _stable_finding_id(entity_type, location, 0, len(text), text),
        "entity_type": entity_type,
        "label": ENTITY_LABELS[entity_type],
        "original": text,
        "replacement": "",
        "confidence": confidence,
        "detector": detector,
        "location": location,
        "start": 0,
        "end": len(text),
        "enabled": entity_type not in DEFAULT_DISABLED_TYPES,
        "priority": 3,
    }


def make_span_finding(
    text: str,
    entity_type: str,
    location: str,
    start: int,
    end: int,
    *,
    detector: str,
    confidence: float = 0.82,
) -> dict[str, Any]:
    value = text[start:end]
    return {
        "id": _stable_finding_id(entity_type, location, start, end, value),
        "entity_type": entity_type,
        "label": ENTITY_LABELS[entity_type],
        "original": value,
        "replacement": "",
        "confidence": confidence,
        "detector": detector,
        "location": location,
        "start": start,
        "end": end,
        "enabled": entity_type not in DEFAULT_DISABLED_TYPES,
        "priority": 4,
    }


def apply_findings(text: str, findings: Iterable[dict[str, Any]]) -> str:
    output = text
    active = [item for item in findings if item.get("enabled")]
    for finding in sorted(active, key=lambda item: (int(item["start"]), int(item["end"])), reverse=True):
        start, end = int(finding["start"]), int(finding["end"])
        if 0 <= start <= end <= len(output):
            output = output[:start] + str(finding.get("replacement") or "[已脱敏]") + output[end:]
    return output


def _read_text(path: Path) -> tuple[str, str]:
    payload = path.read_bytes()
    for encoding in ("utf-8-sig", "utf-8", "gb18030", "big5"):
        try:
            return payload.decode(encoding), encoding
        except UnicodeDecodeError:
            continue
    return payload.decode("utf-8", errors="replace"), "utf-8-replace"


def run_vision_ocr(image_path: Path) -> list[dict[str, Any]]:
    binary = RUNTIME_DIR / "local_ocr"
    if not binary.exists():
        raise RuntimeError("本地OCR尚未构建")
    process = subprocess.run(
        [str(binary), "--json", str(image_path)],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    if process.returncode != 0:
        raise RuntimeError(process.stderr.strip() or "本地OCR失败")
    payload = json.loads(process.stdout)
    return list(payload.get("lines", []))


def scan_plain_text(path: Path) -> dict[str, Any]:
    text, encoding = _read_text(path)
    findings = detect_text(text, location="text")
    return {
        "kind": "text",
        "findings": assign_replacements(findings),
        "preview": text[:12_000],
        "warnings": [],
        "metadata": {"encoding": encoding, "characters": len(text)},
    }


def scan_image(path: Path, *, location_prefix: str = "image") -> dict[str, Any]:
    lines = run_vision_ocr(path)
    findings: list[dict[str, Any]] = []
    preview_lines: list[str] = []
    for index, line in enumerate(lines):
        text = str(line.get("text", ""))
        preview_lines.append(text)
        extra = {
            "bbox": line.get("bbox", {}),
            "ocr_confidence": round(float(line.get("confidence", 0)), 4),
            "line_index": index,
        }
        findings.extend(detect_text(text, location=f"{location_prefix}:line:{index}", extra=extra))

    # Receipts commonly contain short handwritten names and company-stamp text
    # that Vision returns as detached fragments.  They have no nearby field
    # label, so the general context rules cannot classify them.  In a confirmed
    # receipt, surface these unmatched short Chinese fragments as reviewable,
    # enabled suspected entities.  This favors privacy recall while keeping
    # obvious form labels out of the findings list.
    preview_text = "\n".join(preview_lines)
    compact_preview = re.sub(r"\s+", "", preview_text)
    is_receipt = any(marker in compact_preview for marker in ("收款收据", "收款收據")) or (
        "今收到" in compact_preview and "收款人" in compact_preview
    )
    if is_receipt:
        receipt_labels = {
            "会计", "會計", "单位盖", "單位蓋", "单位盖章", "單位蓋章",
            "人民币", "人民幣", "收款收据", "收款收據", "收款人",
            "经收人盖章", "經收人蓋章", "财务专用章", "財務專用章",
            "财务专用草", "零元零角",
        }
        occupied_locations = {str(item.get("location")) for item in findings}
        for index, line in enumerate(lines):
            location = f"{location_prefix}:line:{index}"
            text = re.sub(r"\s+", "", str(line.get("text", ""))).strip("：:，,。.")
            if location in occupied_locations or text in receipt_labels:
                continue
            if not re.fullmatch(r"[\u4e00-\u9fff·]{2,6}", text):
                continue
            finding = make_whole_value_finding(
                text,
                "SUSPECTED_ENTITY",
                location,
                detector="收据短文本高召回（请复核）",
                confidence=0.68,
            )
            finding.update(
                {
                    "bbox": line.get("bbox", {}),
                    "ocr_confidence": round(float(line.get("confidence", 0)), 4),
                    "line_index": index,
                }
            )
            findings.append(finding)

    # Contract signature pages need region-level redaction. OCR often sees the
    # company name printed through a round seal, but a text-line mask leaves the
    # rest of the stamp visible. Representative name seals may be recognized as
    # isolated single characters. Use stable layout anchors on confirmed
    # signature pages to expose complete seal regions for review and masking.
    is_signature_page = "签字盖章" in compact_preview and "法定代表人" in compact_preview
    if is_signature_page:
        seal_index = 0

        def add_seal_finding(original: str, location: str, bbox: dict[str, float], detector: str) -> None:
            nonlocal seal_index
            seal_index += 1
            finding = make_whole_value_finding(
                original,
                "SEAL",
                location,
                detector=detector,
                confidence=0.9,
            )
            finding.update({"bbox": bbox, "ocr_confidence": 0.0, "line_index": 10_000 + seal_index})
            findings.append(finding)

        for finding in list(findings):
            if finding.get("entity_type") != "COMPANY" or not finding.get("bbox"):
                continue
            bbox = finding["bbox"]
            y = float(bbox.get("y", 0))
            if not 0.52 <= y <= 0.66:
                continue
            x = max(0.0, float(bbox.get("x", 0)) - 0.01)
            seal_y = max(0.0, y - 0.08)
            width = min(1.0 - x, float(bbox.get("width", 0)) + 0.02)
            height = min(1.0 - seal_y, 0.18)
            add_seal_finding(
                "公司公章",
                f"{location_prefix}:seal:company:{seal_index + 1}",
                {"x": x, "y": seal_y, "width": width, "height": height},
                "合同签章页公司公章区域",
            )

        for index, line in enumerate(lines):
            text = re.sub(r"\s+", "", str(line.get("text", "")))
            if "法定代表人" not in text:
                continue
            bbox = line.get("bbox", {})
            x = min(0.9, float(bbox.get("x", 0)) + float(bbox.get("width", 0)) + 0.02)
            y = max(0.0, float(bbox.get("y", 0)) - 0.07)
            add_seal_finding(
                "法定代表人印章",
                f"{location_prefix}:seal:representative:{index}",
                {"x": x, "y": y, "width": min(0.12, 1.0 - x), "height": min(0.12, 1.0 - y)},
                "合同签章页法定代表人印章区域",
            )
    return {
        "kind": "image",
        "findings": assign_replacements(findings),
        "preview": "\n".join(preview_lines)[:12_000],
        "warnings": [],
        "metadata": {"ocr_lines": len(lines)},
    }


def _find_pdftoppm() -> str | None:
    configured = os.environ.get("LPW_PDFTOPPM", "").strip()
    candidates = [
        Path(configured).expanduser() if configured else None,
        Path("/opt/homebrew/bin/pdftoppm"),
        Path("/usr/local/bin/pdftoppm"),
        Path.home() / ".cache/codex-runtimes/codex-primary-runtime/dependencies/bin/override/pdftoppm",
    ]
    discovered = shutil.which("pdftoppm")
    if discovered:
        candidates.insert(0, Path(discovered))
    for candidate in candidates:
        if candidate and candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    return None


def _find_soffice() -> str | None:
    """Find a local LibreOffice command, including the bundled Codex runtime."""
    configured = os.environ.get("LPW_SOFFICE", "").strip()
    candidates = [
        Path(configured).expanduser() if configured else None,
        Path("/Applications/LibreOffice.app/Contents/MacOS/soffice"),
        Path("/Applications/LibreOfficeDev.app/Contents/MacOS/soffice"),
        Path("/opt/homebrew/bin/soffice"),
        Path("/usr/local/bin/soffice"),
        Path.home() / ".cache/codex-runtimes/codex-primary-runtime/dependencies/bin/override/soffice",
    ]
    discovered = shutil.which("soffice") or shutil.which("libreoffice")
    if discovered:
        candidates.insert(0, Path(discovered))
    for candidate in candidates:
        if candidate and candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    return None


def _convert_legacy_office(path: Path, output_dir: Path, target_suffix: str) -> Path:
    """Convert a legacy Office file to a macro-free OOXML working copy locally."""
    executable = _find_soffice()
    if not executable:
        raise RuntimeError(
            "处理DOC/XLS需要本机安装LibreOffice，或设置LPW_SOFFICE指向soffice可执行文件"
        )
    filters = {
        ".docx": "docx:Office Open XML Text",
        ".xlsx": "xlsx:Calc MS Excel 2007 XML",
    }
    if target_suffix not in filters:
        raise ValueError(f"不支持的旧版Office转换目标：{target_suffix}")
    output_dir.mkdir(parents=True, exist_ok=True)
    profile_dir = output_dir / "libreoffice-profile"
    profile_dir.mkdir(parents=True, exist_ok=True)
    process = subprocess.run(
        [
            executable,
            f"-env:UserInstallation={profile_dir.resolve().as_uri()}",
            "--headless",
            "--nologo",
            "--nodefault",
            "--nofirststartwizard",
            "--norestore",
            "--convert-to",
            filters[target_suffix],
            "--outdir",
            str(output_dir),
            str(path),
        ],
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )
    expected = output_dir / f"{path.stem}{target_suffix}"
    if process.returncode != 0 or not expected.is_file():
        detail = (process.stderr or process.stdout).strip()
        raise RuntimeError(f"旧版Office文件本地转换失败：{detail or '未生成转换文件'}")
    return expected


def _render_pdf(path: Path, output_dir: Path) -> list[Path]:
    executable = _find_pdftoppm()
    if not executable:
        raise RuntimeError("处理PDF需要本机安装Poppler（pdftoppm），或设置LPW_PDFTOPPM")
    prefix = output_dir / "page"
    process = subprocess.run(
        [executable, "-png", "-r", "144", str(path), str(prefix)],
        capture_output=True,
        text=True,
        timeout=600,
        check=False,
    )
    if process.returncode != 0:
        raise RuntimeError(process.stderr.strip() or "PDF页面渲染失败")

    def page_number(item: Path) -> int:
        match = re.search(r"-(\d+)\.png$", item.name)
        return int(match.group(1)) if match else 0

    return sorted(output_dir.glob("page-*.png"), key=page_number)


def scan_pdf(path: Path) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []
    previews: list[str] = []
    pages = 0
    with tempfile.TemporaryDirectory(prefix="lpw_pdf_scan_") as temp_dir:
        page_paths = _render_pdf(path, Path(temp_dir))
        pages = len(page_paths)
        for page_index, page_path in enumerate(page_paths, 1):
            result = scan_image(page_path, location_prefix=f"page:{page_index}")
            findings.extend(result["findings"])
            previews.append(f"第{page_index}页\n{result['preview']}")
    return {
        "kind": "pdf",
        "findings": assign_replacements(findings),
        "preview": "\n\n".join(previews)[:12_000],
        "warnings": ["PDF导出时会重建为页面图像，确保遮盖区域不存在隐藏文字层。"],
        "metadata": {"pages": pages},
    }


def _iter_docx_text(document: Any) -> Iterable[tuple[str, str]]:
    for index, paragraph in enumerate(document.paragraphs):
        if paragraph.text:
            yield f"paragraph:{index}", paragraph.text
    for table_index, table in enumerate(document.tables):
        for row_index, row in enumerate(table.rows):
            for cell_index, cell in enumerate(row.cells):
                for paragraph_index, paragraph in enumerate(cell.paragraphs):
                    if paragraph.text:
                        yield (
                            f"table:{table_index}:row:{row_index}:cell:{cell_index}:paragraph:{paragraph_index}",
                            paragraph.text,
                        )
    for section_index, section in enumerate(document.sections):
        for area_name, area in (("header", section.header), ("footer", section.footer)):
            for paragraph_index, paragraph in enumerate(area.paragraphs):
                if paragraph.text:
                    yield f"section:{section_index}:{area_name}:{paragraph_index}", paragraph.text


def _is_probable_entity_cell(text: str) -> bool:
    """High-recall fallback for dense Excel columns with no usable header.

    This deliberately does not run on free-form documents. It is only used when
    a whole spreadsheet column looks like a list of short Chinese names/subjects.
    Findings are labelled as suspected so the reviewer can opt out per cell.
    """
    compact = re.sub(r"\s+", "", text)
    if not 2 <= len(compact) <= 40:
        return False
    if re.search(r"\d", compact):
        return False
    chinese = sum("\u4e00" <= char <= "\u9fff" for char in compact)
    return chinese >= 2 and bool(re.fullmatch(r"[\u4e00-\u9fffA-Za-z·（）()&－-]+", compact))


def _is_generated_replacement(text: str) -> bool:
    """Return true for aliases created by this workbench during export."""
    compact = re.sub(r"\s+", "", text)
    if re.fullmatch(r"工作表(?:[A-Z]|\d+)", compact):
        return True
    prefixes = "|".join(re.escape(value) for value in sorted(set(REPLACEMENT_PREFIX.values()), key=len, reverse=True))
    return bool(re.fullmatch(rf"\[(?:{prefixes})(?:[A-Z]|\d+)\]", compact))


def _infer_entity_columns(sheet: Any, semantic_columns: set[int]) -> set[int]:
    """Infer unheaded, dense name/company columns in structured spreadsheets."""
    inferred: set[int] = set()
    for column in range(1, sheet.max_column + 1):
        if column in semantic_columns:
            continue
        values: list[str] = []
        probable: list[str] = []
        for row in range(1, sheet.max_row + 1):
            value = sheet.cell(row, column).value
            if value in (None, ""):
                continue
            text = str(value).strip()
            values.append(text)
            if _is_probable_entity_cell(text):
                probable.append(text)
        if len(values) < 6 or len(probable) < 6:
            continue
        if len(probable) / len(values) < 0.80:
            continue
        if len(set(probable)) < 3:
            continue
        inferred.add(column)
    return inferred


def _title_project_prefix(text: str) -> str | None:
    """Extract a likely project/park name from a business-sheet title.

    A prefix becomes eligible only when it repeats across multiple title cells in
    the same workbook, which avoids redacting one-off generic headings.
    """
    compact = re.sub(r"\s+", "", text)
    project_suffixes = ("小区", "花园", "华庭", "广场", "大厦", "中心", "园区", "商场", "公寓", "社区", "苑", "城")
    for marker in project_suffixes:
        index = compact.find(marker)
        if 2 <= index <= 18:
            prefix = compact[: index + len(marker)]
            if (
                re.fullmatch(r"[\u4e00-\u9fffA-Za-z0-9（）()·-]{2,18}", prefix)
                and not any(token in prefix for token in ("对外", "内部", "租赁", "管理", "明细", "数据", "台账"))
            ):
                return prefix
    for marker in ("商铺", "租金", "租赁", "收租", "物业"):
        index = compact.find(marker)
        if 2 <= index <= 18:
            prefix = compact[:index]
            if (
                re.fullmatch(r"[\u4e00-\u9fffA-Za-z0-9（）()·-]{2,18}", prefix)
                and not any(token in prefix for token in ("对外", "内部", "租赁", "管理", "明细", "数据", "台账"))
            ):
                return prefix
    return None


def _repeated_title_project_prefixes(workbook: Any) -> set[str]:
    occurrences: dict[str, int] = {}
    for sheet in workbook.worksheets:
        for row in sheet.iter_rows(min_row=1, max_row=min(sheet.max_row, 10)):
            for cell in row:
                if isinstance(cell.value, str):
                    prefix = _title_project_prefix(cell.value)
                    if prefix:
                        occurrences[prefix] = occurrences.get(prefix, 0) + 1
    prefixes = {prefix for prefix, count in occurrences.items() if count >= 2}

    # 很多办公表的标题会在项目名前面加上月份、序号或表单说明。除了前缀规则，再从各个标题的中文连续片段中寻找跨标题重复的“名称核心”。
    # 过滤掉租金、明细、表等通用业务词，避免把通用标题当作项目名。
    generic_tokens = ("年", "月", "租", "收", "表", "明细", "情况", "管理", "对外", "出租", "铺", "房", "物业", "数据", "台账", "客户", "合同", "项目", "名称")
    title_terms: dict[str, set[tuple[str, str]]] = {}
    for sheet in workbook.worksheets:
        for row in sheet.iter_rows(min_row=1, max_row=min(sheet.max_row, 10)):
            for cell in row:
                if not isinstance(cell.value, str):
                    continue
                for sequence in re.findall(r"[\u4e00-\u9fff]{4,24}", re.sub(r"\s+", "", cell.value)):
                    for size in range(4, min(12, len(sequence)) + 1):
                        for start in range(0, len(sequence) - size + 1):
                            term = sequence[start : start + size]
                            if any(token in term for token in generic_tokens):
                                continue
                            # 避免截断在“商铺/租金/明细”等通用词的前一个字，例如不把“星河华庭商”当作名称。
                            if start + size < len(sequence) and sequence[start + size] in "铺租收表明情管物房":
                                continue
                            title_terms.setdefault(term, set()).add((sheet.title, cell.coordinate))
    repeated_terms = {term for term, locations in title_terms.items() if len(locations) >= 2}
    # 只保留最长的重复名称，例如保留“星河华庭”而不同时生成“星河华”。
    maximal_terms = {
        term
        for term in repeated_terms
        if not any(term != other and term in other for other in repeated_terms)
    }
    return prefixes | maximal_terms


def scan_docx(path: Path) -> dict[str, Any]:
    try:
        from docx import Document
    except ImportError as exc:
        raise RuntimeError("处理DOCX需要安装python-docx") from exc
    document = Document(path)
    findings: list[dict[str, Any]] = []
    preview: list[str] = []
    for location, text in _iter_docx_text(document):
        preview.append(text)
        findings.extend(detect_text(text, location=location))
    warnings = ["DOCX导出将重建可见文本和表格，清除图片、批注、修订记录及文档元数据。"]
    return {
        "kind": "docx",
        "findings": assign_replacements(findings),
        "preview": "\n".join(preview)[:12_000],
        "warnings": warnings,
        "metadata": {"paragraphs": len(document.paragraphs), "tables": len(document.tables)},
    }


def scan_xlsx(path: Path) -> dict[str, Any]:
    try:
        from openpyxl import load_workbook
    except ImportError as exc:
        raise RuntimeError("处理XLSX需要安装openpyxl") from exc
    workbook = load_workbook(path, read_only=False, data_only=False, keep_links=False)
    findings: list[dict[str, Any]] = []
    preview: list[str] = []
    images = 0
    repeated_title_projects = _repeated_title_project_prefixes(workbook)
    generic_sheet_names = {"数据", "明细", "汇总", "首页", "目录", "空白表"}
    for sheet in workbook.worksheets:
        images += len(getattr(sheet, "_images", []))
        # 实际办公表常有标题行、合并行，表头并不一定在第 1 行。
        # 扫描前 60 行的每一个语义表头，同一列以最近的表头为准。
        headers_by_column: dict[int, list[tuple[int, str, str]]] = {}
        for header_row in range(1, min(sheet.max_row, 60) + 1):
            for cell in sheet[header_row]:
                header_type = classify_header(cell.value)
                if header_type:
                    headers_by_column.setdefault(cell.column, []).append((header_row, str(cell.value), header_type))
        inferred_entity_columns = _infer_entity_columns(sheet, set(headers_by_column))

        normalized_sheet_name = re.sub(r"\s+", "", sheet.title)
        if (
            normalized_sheet_name
            and normalized_sheet_name not in generic_sheet_names
            and not re.fullmatch(r"Sheet\d*", normalized_sheet_name, re.I)
            and not _is_generated_replacement(normalized_sheet_name)
        ):
            findings.append(
                make_whole_value_finding(
                    sheet.title,
                    "SHEET_NAME",
                    f"sheet:{sheet.title}",
                    detector="工作表页签名称",
                    confidence=0.93,
                )
            )
        preview.append(f"工作表：{sheet.title}")
        for row_index, row in enumerate(sheet.iter_rows(), 1):
            row_values = []
            for cell in row:
                if cell.value in (None, ""):
                    continue
                text = str(cell.value)
                location = f"{sheet.title}!{cell.coordinate}"
                row_values.append(text)
                if _is_generated_replacement(text):
                    continue
                nearest_header: tuple[int, str, str] | None = None
                for candidate in headers_by_column.get(cell.column, []):
                    if candidate[0] < row_index and row_index - candidate[0] <= 200:
                        nearest_header = candidate
                header_type = nearest_header[2] if nearest_header else None
                cell_findings = detect_text(text, location=location)
                # 名称是在多个标题中确认出来的，因此可安全地应用到同一工作表中稍靠后的重复表头和正文单元格。
                for matching_project in sorted(repeated_title_projects, key=len, reverse=True):
                    start = text.find(matching_project)
                    if start < 0:
                        continue
                    end = start + len(matching_project)
                    if any(start < item["end"] and end > item["start"] for item in cell_findings):
                        continue
                    cell_findings.append(
                        make_span_finding(
                            text,
                            "PROJECT",
                            location,
                            start,
                            end,
                            detector="结构推断：跨表重复的标题项目名",
                            confidence=0.87,
                        )
                    )
                if header_type and not cell_findings and len(text.strip()) >= 2:
                    cell_findings = [
                        make_whole_value_finding(
                            text,
                            header_type,
                            location,
                            detector=f"表头语义：{nearest_header[1] if nearest_header else ''}",
                        )
                    ]
                if (
                    cell.column in inferred_entity_columns
                    and not cell_findings
                    and _is_probable_entity_cell(text)
                ):
                    cell_findings = [
                        make_whole_value_finding(
                            text,
                            "SUSPECTED_ENTITY",
                            location,
                            detector="结构推断：高密度姓名/机构列（请复核）",
                            confidence=0.60,
                        )
                    ]
                findings.extend(cell_findings)
            if row_values and row_index <= 30:
                preview.append(" | ".join(row_values[:20]))
    warnings = ["导出副本会清除批注、外部链接、内嵌图片和文档作者信息。"]
    if images:
        warnings.append(f"检测到{images}个内嵌图片；为避免图片泄露，脱敏XLSX副本会移除这些图片。")
    return {
        "kind": "xlsx",
        "findings": assign_replacements(findings),
        "preview": "\n".join(preview)[:12_000],
        "warnings": warnings,
        "metadata": {"sheets": len(workbook.sheetnames), "embedded_images": images},
    }


def scan_file(path: Path, *, display_name: str | None = None, include_filename: bool = False) -> dict[str, Any]:
    suffix = path.suffix.lower()
    if suffix in {".txt", ".md", ".csv", ".json", ".xml", ".html", ".log"}:
        result = scan_plain_text(path)
    elif suffix in {".xlsx", ".xlsm"}:
        result = scan_xlsx(path)
    elif suffix == ".xls":
        with tempfile.TemporaryDirectory(prefix="lpw_xls_scan_") as temp_dir:
            converted = _convert_legacy_office(path, Path(temp_dir), ".xlsx")
            result = scan_xlsx(converted)
        result["kind"] = "xls"
        result.setdefault("metadata", {}).update({"source_format": "XLS", "working_format": "XLSX"})
        result.setdefault("warnings", []).append(
            "旧版XLS已在本机转换为XLSX后扫描；安全副本将输出为XLSX，宏和嵌入对象不保留。"
        )
    elif suffix == ".docx":
        result = scan_docx(path)
    elif suffix == ".doc":
        with tempfile.TemporaryDirectory(prefix="lpw_doc_scan_") as temp_dir:
            converted = _convert_legacy_office(path, Path(temp_dir), ".docx")
            result = scan_docx(converted)
        result["kind"] = "doc"
        result.setdefault("metadata", {}).update({"source_format": "DOC", "working_format": "DOCX"})
        result.setdefault("warnings", []).append(
            "旧版DOC已在本机转换为DOCX后扫描；安全副本将输出为DOCX，宏和嵌入对象不保留。"
        )
    elif suffix == ".pdf":
        result = scan_pdf(path)
    elif suffix in {".jpg", ".jpeg", ".png", ".webp", ".heic", ".tiff", ".bmp"}:
        result = scan_image(path)
    else:
        raise ValueError("当前支持 TXT/MD/CSV/JSON/XML/HTML/XLS/XLSX/XLSM/DOC/DOCX/PDF/JPG/PNG/WEBP/HEIC/TIFF/BMP")

    candidate_name = Path(display_name or path.name).name
    stem = Path(candidate_name).stem
    if (include_filename or display_name is not None) and stem:
        result["findings"].append(
            make_whole_value_finding(
                stem,
                "FILE_NAME",
                "file:name",
                detector="对外导出文件名",
                confidence=1.0,
            )
        )
        result["findings"] = assign_replacements(result["findings"])
        result.setdefault("warnings", []).append("脱敏副本的下载文件名将默认使用安全化名。")
    return result


def _findings_by_location(findings: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    result: dict[str, list[dict[str, Any]]] = {}
    for finding in findings:
        result.setdefault(str(finding["location"]), []).append(finding)
    return result


def export_text(path: Path, output: Path, findings: list[dict[str, Any]]) -> None:
    text, _ = _read_text(path)
    output.write_text(apply_findings(text, _findings_by_location(findings).get("text", [])), encoding="utf-8")


def export_xlsx(path: Path, output: Path, findings: list[dict[str, Any]]) -> None:
    from openpyxl import load_workbook

    workbook = load_workbook(path, read_only=False, data_only=False, keep_links=False)
    grouped = _findings_by_location(findings)
    used_sheet_names: set[str] = set()
    for sheet in workbook.worksheets:
        source_sheet_name = sheet.title
        for row in sheet.iter_rows():
            for cell in row:
                location = f"{source_sheet_name}!{cell.coordinate}"
                active = grouped.get(location, [])
                if active and cell.value not in (None, ""):
                    cell.value = apply_findings(str(cell.value), active)
                if cell.comment:
                    cell.comment = None
        if hasattr(sheet, "_images"):
            sheet._images = []
        sheet_name_finding = grouped.get(f"sheet:{source_sheet_name}", [])
        if sheet_name_finding:
            replacement = str(sheet_name_finding[0].get("replacement") or "工作表")
            cleaned_name = re.sub(r"[\\[\\]:*?/\\\\]", "", replacement).strip()[:31] or "工作表"
            base_name = cleaned_name
            suffix = 2
            while cleaned_name in used_sheet_names:
                tail = f"_{suffix}"
                cleaned_name = f"{base_name[:31-len(tail)]}{tail}"
                suffix += 1
            sheet.title = cleaned_name
        used_sheet_names.add(sheet.title)
    properties = workbook.properties
    properties.creator = "Local Privacy Workbench"
    properties.lastModifiedBy = "Local Privacy Workbench"
    properties.title = "脱敏副本"
    properties.subject = ""
    properties.description = ""
    properties.keywords = ""
    properties.category = ""
    try:
        workbook.defined_names.clear()
    except AttributeError:
        pass
    workbook.save(output)


def export_docx(path: Path, output: Path, findings: list[dict[str, Any]]) -> None:
    from docx import Document
    from docx.oxml.ns import qn

    source = Document(path)
    target = Document()
    target.core_properties.creator = "Local Privacy Workbench"
    target.core_properties.last_modified_by = "Local Privacy Workbench"
    target.core_properties.title = "脱敏副本"
    for style_name in ("Normal", "Title"):
        style = target.styles[style_name]
        style.font.name = "STHeiti"
        style._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "STHeiti")
    grouped = _findings_by_location(findings)
    first = target.add_paragraph()
    first.text = "本地脱敏副本"
    first.style = target.styles["Title"]
    for index, paragraph in enumerate(source.paragraphs):
        text = apply_findings(paragraph.text, grouped.get(f"paragraph:{index}", []))
        if text:
            target.add_paragraph(text)
    for table_index, table in enumerate(source.tables):
        new_table = target.add_table(rows=len(table.rows), cols=len(table.columns))
        new_table.style = "Table Grid"
        for row_index, row in enumerate(table.rows):
            for cell_index, cell in enumerate(row.cells):
                pieces = []
                for paragraph_index, paragraph in enumerate(cell.paragraphs):
                    location = f"table:{table_index}:row:{row_index}:cell:{cell_index}:paragraph:{paragraph_index}"
                    pieces.append(apply_findings(paragraph.text, grouped.get(location, [])))
                new_table.cell(row_index, cell_index).text = "\n".join(pieces)
    for section_index, section in enumerate(source.sections):
        for area_name, area in (("header", section.header), ("footer", section.footer)):
            for paragraph_index, paragraph in enumerate(area.paragraphs):
                location = f"section:{section_index}:{area_name}:{paragraph_index}"
                text = apply_findings(paragraph.text, grouped.get(location, []))
                if text:
                    target.add_paragraph(text)
    target.save(output)


def _redact_raster(source: Path, output: Path, findings: list[dict[str, Any]]) -> None:
    from PIL import Image, ImageDraw, ImageFont

    image = Image.open(source).convert("RGB")
    draw = ImageDraw.Draw(image)
    width, height = image.size
    seen: set[tuple[int, int, int, int]] = set()
    for finding in findings:
        if not finding.get("enabled") or not finding.get("bbox"):
            continue
        bbox = finding["bbox"]
        x1 = max(0, int(float(bbox.get("x", 0)) * width) - 4)
        y1 = max(0, int((1 - float(bbox.get("y", 0)) - float(bbox.get("height", 0))) * height) - 3)
        x2 = min(width, int((float(bbox.get("x", 0)) + float(bbox.get("width", 0))) * width) + 4)
        y2 = min(height, int((1 - float(bbox.get("y", 0))) * height) + 3)
        box = (x1, y1, x2, y2)
        if box in seen:
            continue
        seen.add(box)
        draw.rectangle(box, fill=(20, 27, 38))
        label = "LOCAL REDACTED"
        try:
            font = ImageFont.load_default(size=max(10, min(16, y2 - y1 - 4)))
        except TypeError:
            font = ImageFont.load_default()
        draw.text((x1 + 4, y1 + 2), label, fill=(255, 255, 255), font=font)
    if output.suffix.lower() in {".jpg", ".jpeg"}:
        image.save(output, format="JPEG", quality=92, optimize=True)
    else:
        image.save(output, format="PNG", optimize=True)


def export_image(path: Path, output: Path, findings: list[dict[str, Any]]) -> None:
    _redact_raster(path, output, findings)


def export_pdf(path: Path, output: Path, findings: list[dict[str, Any]]) -> None:
    from PIL import Image

    with tempfile.TemporaryDirectory(prefix="lpw_pdf_export_") as temp_dir:
        temp = Path(temp_dir)
        pages = _render_pdf(path, temp)
        redacted_pages: list[Image.Image] = []
        for page_index, page in enumerate(pages, 1):
            page_findings = [item for item in findings if str(item["location"]).startswith(f"page:{page_index}:")]
            redacted = temp / f"redacted-{page_index}.png"
            _redact_raster(page, redacted, page_findings)
            redacted_pages.append(Image.open(redacted).convert("RGB"))
        if not redacted_pages:
            raise RuntimeError("PDF没有可导出的页面")
        first, rest = redacted_pages[0], redacted_pages[1:]
        first.save(output, "PDF", resolution=144.0, save_all=True, append_images=rest)
        for image in redacted_pages:
            image.close()


def export_file(path: Path, output_dir: Path, task_id: str, scan: dict[str, Any]) -> Path:
    findings = list(scan.get("findings", []))
    suffix = path.suffix.lower()
    if scan["kind"] == "text":
        output = output_dir / f"sanitized_{task_id}{suffix or '.txt'}"
        export_text(path, output, findings)
    elif scan["kind"] == "xlsx":
        output = output_dir / f"sanitized_{task_id}.xlsx"
        export_xlsx(path, output, findings)
    elif scan["kind"] == "xls":
        output = output_dir / f"sanitized_{task_id}.xlsx"
        with tempfile.TemporaryDirectory(prefix="lpw_xls_export_") as temp_dir:
            converted = _convert_legacy_office(path, Path(temp_dir), ".xlsx")
            export_xlsx(converted, output, findings)
    elif scan["kind"] == "docx":
        output = output_dir / f"sanitized_{task_id}.docx"
        export_docx(path, output, findings)
    elif scan["kind"] == "doc":
        output = output_dir / f"sanitized_{task_id}.docx"
        with tempfile.TemporaryDirectory(prefix="lpw_doc_export_") as temp_dir:
            converted = _convert_legacy_office(path, Path(temp_dir), ".docx")
            export_docx(converted, output, findings)
    elif scan["kind"] == "image":
        image_suffix = ".jpg" if suffix in {".jpg", ".jpeg"} else ".png"
        output = output_dir / f"sanitized_{task_id}{image_suffix}"
        export_image(path, output, findings)
    elif scan["kind"] == "pdf":
        output = output_dir / f"sanitized_{task_id}.pdf"
        export_pdf(path, output, findings)
    else:
        raise ValueError("不支持导出此文件类型")
    return output


def summarize_findings(findings: list[dict[str, Any]]) -> dict[str, int]:
    summary: dict[str, int] = {}
    for item in findings:
        label = item.get("label") or item.get("entity_type") or "其他"
        summary[str(label)] = summary.get(str(label), 0) + 1
    return summary
