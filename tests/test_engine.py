from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from openpyxl import Workbook, load_workbook

from privacy_engine import (
    _find_pdftoppm,
    _find_soffice,
    _redact_raster,
    apply_findings,
    assign_replacements,
    detect_text,
    export_file,
    scan_image,
    scan_file,
    valid_cn_id,
    valid_luhn,
)


SAMPLE = (
    "联系人：张三，手机号：13800138000，"
    "身份证：11010519491231002X，邮箱：zhangsan@example.com，"
    "合同编号：HT-2026-00088，公司：汕头市测试科技有限公司，"
    "地址：广东省汕头市龙湖区测试路88号，车牌：粤D12345，"
    "金额：￥12,345.67，日期：2026-08-08。联系人：张三。"
)


class DetectorTests(unittest.TestCase):
    def test_validators(self) -> None:
        self.assertTrue(valid_cn_id("11010519491231002X"))
        self.assertFalse(valid_cn_id("110105194912310021"))
        self.assertTrue(valid_luhn("4111111111111111"))
        self.assertFalse(valid_luhn("4111111111111112"))

    def test_common_chinese_entities_and_consistent_aliases(self) -> None:
        findings = assign_replacements(detect_text(SAMPLE))
        types = {item["entity_type"] for item in findings}
        expected = {
            "PERSON", "CN_MOBILE", "CN_ID_CARD", "EMAIL", "DOCUMENT_NUMBER",
            "COMPANY", "ADDRESS", "PLATE_NUMBER", "AMOUNT", "DATE",
        }
        self.assertTrue(expected.issubset(types))
        names = [item for item in findings if item["entity_type"] == "PERSON"]
        self.assertEqual(len(names), 2)
        self.assertEqual({item["replacement"] for item in names}, {"[人员A]"})
        for item in findings:
            if item["entity_type"] in {"AMOUNT", "DATE"}:
                self.assertFalse(item["enabled"])
        redacted = apply_findings(SAMPLE, findings)
        for value in ["张三", "13800138000", "11010519491231002X", "HT-2026-00088"]:
            self.assertNotIn(value, redacted)
        self.assertIn("￥12,345.67", redacted)

    def test_receipt_ocr_context(self) -> None:
        receipt_text = "\n".join(
            [
                "富誉华庭1",
                "今收到点沛虹郑景中",
                "在地味乌盐军和021号车位款",
                "Ne 0003465",
            ]
        )
        findings = detect_text(receipt_text)
        types = {item["entity_type"] for item in findings}
        self.assertTrue({"PROJECT", "PERSON", "PROPERTY_UNIT", "DOCUMENT_NUMBER"}.issubset(types))

    def test_contract_location_and_split_landline(self) -> None:
        text = "本合同订立地点：广东省汕头市澄海区\n话：0754-85339888\n帐号：44001650101050418669"
        findings = detect_text(text)
        values = {(item["entity_type"], item["original"]) for item in findings}
        self.assertIn(("ADDRESS", "广东省汕头市澄海区"), values)
        self.assertIn(("LANDLINE", "0754-85339888"), values)
        self.assertIn(("BANK_ACCOUNT", "44001650101050418669"), values)


class FileTests(unittest.TestCase):
    def test_pdftoppm_can_be_configured_outside_shell_path(self) -> None:
        import os

        with tempfile.TemporaryDirectory() as raw:
            executable = Path(raw) / "pdftoppm"
            executable.write_text("synthetic", encoding="utf-8")
            executable.chmod(0o755)
            with patch.dict(os.environ, {"LPW_PDFTOPPM": str(executable)}), patch(
                "privacy_engine.shutil.which", return_value=None
            ):
                self.assertEqual(_find_pdftoppm(), str(executable))

    def test_soffice_can_be_configured_outside_shell_path(self) -> None:
        import os

        with tempfile.TemporaryDirectory() as raw:
            executable = Path(raw) / "soffice"
            executable.write_text("synthetic", encoding="utf-8")
            executable.chmod(0o755)
            with patch.dict(os.environ, {"LPW_SOFFICE": str(executable)}), patch(
                "privacy_engine.shutil.which", return_value=None
            ):
                self.assertEqual(_find_soffice(), str(executable))

    def test_text_export_and_rescan(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            source = root / "sample.txt"
            source.write_text(SAMPLE, encoding="utf-8")
            scan = scan_file(source)
            output = export_file(source, root, "test", scan)
            result = output.read_text(encoding="utf-8")
            self.assertNotIn("13800138000", result)
            self.assertNotIn("张三", result)
            remaining = [item for item in scan_file(output)["findings"] if item["enabled"]]
            self.assertEqual(remaining, [])

    def test_file_name_is_a_reviewable_sensitive_item(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            source = Path(raw) / "source.txt"
            source.write_text("联系人：张三", encoding="utf-8")
            scan = scan_file(source, display_name="星河华庭客户名单.txt")
            filename = [item for item in scan["findings"] if item["entity_type"] == "FILE_NAME"]
            self.assertEqual(len(filename), 1)
            self.assertEqual(filename[0]["original"], "星河华庭客户名单")
            self.assertTrue(filename[0]["enabled"])
            self.assertEqual(filename[0]["replacement"], "[文件A]")

    def test_xlsx_header_semantics_and_cleanup(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            source = root / "contacts.xlsx"
            workbook = Workbook()
            sheet = workbook.active
            sheet.title = "客户"
            sheet.append(["姓名", "身份证号", "合同编号", "备注"])
            sheet.append(["李四", "11010519491231002X", "HT-2026-00099", "电话13800138000"])
            sheet["D2"].comment = __import__("openpyxl").comments.Comment("内部敏感备注", "tester")
            workbook.properties.creator = "Sensitive Author"
            workbook.save(source)

            scan = scan_file(source)
            findings = scan["findings"]
            self.assertTrue(any(item["entity_type"] == "PERSON" and item["original"] == "李四" for item in findings))
            self.assertTrue(any(item["entity_type"] == "DOCUMENT_NUMBER" for item in findings))
            output = export_file(source, root, "xlsx", scan)
            result = load_workbook(output)
            self.assertEqual(result.sheetnames, ["工作表A"])
            self.assertEqual(result.active["A2"].value, "[人员A]")
            self.assertNotEqual(result.active["B2"].value, "11010519491231002X")
            self.assertIsNone(result.active["D2"].comment)
            self.assertEqual(result.properties.creator, "Local Privacy Workbench")

    def test_legacy_xls_uses_xlsx_rules_and_exports_xlsx(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            source = root / "contacts.xls"
            source.write_bytes(b"synthetic legacy placeholder")
            converted = root / "contacts.xlsx"
            workbook = Workbook()
            workbook.active.append(["姓名", "电话"])
            workbook.active.append(["李四", "13800138000"])
            workbook.save(converted)

            with patch("privacy_engine._convert_legacy_office", return_value=converted):
                scan = scan_file(source)
                self.assertEqual(scan["kind"], "xls")
                self.assertEqual(scan["metadata"]["working_format"], "XLSX")
                output = export_file(source, root, "legacy-xls", scan)

            self.assertEqual(output.suffix, ".xlsx")
            result = load_workbook(output)
            self.assertEqual(result.active["A2"].value, "[人员A]")
            self.assertNotEqual(result.active["B2"].value, "13800138000")
            remaining = [item for item in scan_file(output)["findings"] if item["enabled"]]
            self.assertEqual(remaining, [])

    def test_legacy_doc_uses_docx_rules_and_exports_docx(self) -> None:
        from docx import Document

        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            source = root / "contract.doc"
            source.write_bytes(b"synthetic legacy placeholder")
            converted = root / "contract.docx"
            document = Document()
            document.add_paragraph("联系人：张三，电话：0754-85339888")
            document.save(converted)

            with patch("privacy_engine._convert_legacy_office", return_value=converted):
                scan = scan_file(source)
                self.assertEqual(scan["kind"], "doc")
                self.assertEqual(scan["metadata"]["working_format"], "DOCX")
                output = export_file(source, root, "legacy-doc", scan)

            self.assertEqual(output.suffix, ".docx")
            result = Document(output)
            text = "\n".join(paragraph.text for paragraph in result.paragraphs)
            self.assertNotIn("张三", text)
            self.assertNotIn("0754-85339888", text)
            self.assertEqual(result.styles["Normal"]._element.rPr.rFonts.get("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}eastAsia"), "STHeiti")

    def test_xlsx_infers_dense_unheaded_entity_column(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            source = root / "unheaded.xlsx"
            workbook = Workbook()
            sheet = workbook.active
            for index, value in enumerate(["星河商行", "新华家具", "远山装饰", "公园咖啡", "草木设计", "海岸餐饮"], 1):
                sheet.cell(index, 1).value = value
                sheet.cell(index, 2).value = index * 100
            workbook.save(source)
            scan = scan_file(source)
            inferred = [item for item in scan["findings"] if item["entity_type"] == "SUSPECTED_ENTITY"]
            self.assertEqual(len(inferred), 6)
            self.assertTrue(all(item["enabled"] for item in inferred))
            output = export_file(source, root, "dense", scan)
            result = load_workbook(output)
            self.assertNotEqual(result.active["A1"].value, "星河商行")

    def test_xlsx_redacts_property_units_and_repeated_project_titles(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            source = root / "property.xlsx"
            workbook = Workbook()
            first = workbook.active
            first.title = "一月收租"
            second = workbook.create_sheet("二月收租")
            for sheet, unit, title in (
                (first, "A-102", "2026年1月星河华庭商铺租金明细"),
                (second, "B-203", "2026年2月星河华庭商铺收款情况"),
            ):
                sheet["A1"] = title
                sheet["B2"] = "铺号"
                sheet["B3"] = unit
            workbook.save(source)
            scan = scan_file(source)
            types = {item["entity_type"] for item in scan["findings"]}
            self.assertIn("PROPERTY_UNIT", types)
            project_values = {item["original"] for item in scan["findings"] if item["entity_type"] == "PROJECT"}
            self.assertEqual(project_values, {"星河华庭"})
            output = export_file(source, root, "property", scan)
            result = load_workbook(output)
            self.assertNotIn("A-102", [sheet["B3"].value for sheet in result.worksheets])

    def test_raster_redaction_burns_pixels(self) -> None:
        from PIL import Image

        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            source = root / "source.png"
            output = root / "output.png"
            Image.new("RGB", (200, 100), "white").save(source)
            _redact_raster(
                source,
                output,
                [{"enabled": True, "bbox": {"x": .1, "y": .4, "width": .5, "height": .2}}],
            )
            result = Image.open(output).convert("RGB")
            self.assertLess(sum(result.getpixel((25, 45))), 150)
            self.assertEqual(result.getpixel((190, 90)), (255, 255, 255))

    def test_jpeg_export_has_matching_extension_and_content(self) -> None:
        from PIL import Image

        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            source = root / "receipt.jpg"
            Image.new("RGB", (200, 100), "white").save(source, format="JPEG")
            scan = {"kind": "image", "findings": []}
            output = export_file(source, root, "receipt", scan)
            self.assertEqual(output.suffix, ".jpg")
            with Image.open(output) as result:
                self.assertEqual(result.format, "JPEG")

    def test_receipt_surfaces_detached_names_and_stamp_fragments(self) -> None:
        lines = [
            {"text": "收款收據", "confidence": 1, "bbox": {"x": .7, "y": .4, "width": .1, "height": .2}},
            {"text": "會計：", "confidence": 1, "bbox": {"x": .1, "y": .7, "width": .1, "height": .1}},
            {"text": "陈英娟", "confidence": .8, "bbox": {"x": .1, "y": .6, "width": .1, "height": .1}},
            {"text": "汕头", "confidence": .5, "bbox": {"x": .2, "y": .5, "width": .1, "height": .1}},
            {"text": "开发有限公司", "confidence": .5, "bbox": {"x": .2, "y": .4, "width": .1, "height": .1}},
            {"text": "陈燕燕", "confidence": .8, "bbox": {"x": .1, "y": .3, "width": .1, "height": .1}},
        ]
        with patch("privacy_engine.run_vision_ocr", return_value=lines):
            result = scan_image(Path("synthetic-receipt.jpg"))

        suspected = {
            item["original"]
            for item in result["findings"]
            if item["entity_type"] == "SUSPECTED_ENTITY"
        }
        self.assertEqual(suspected, {"陈英娟", "汕头", "陈燕燕"})
        self.assertFalse(any(item["original"] == "會計" for item in result["findings"]))
        self.assertTrue(all(item["enabled"] for item in result["findings"] if item["original"] in suspected))

    def test_contract_signature_page_adds_complete_seal_regions(self) -> None:
        lines = [
            {"text": "发包人承包人约定本合同自双方签字盖章于当日生效。", "confidence": 1, "bbox": {"x": .2, "y": .64, "width": .5, "height": .02}},
            {"text": "发包人：测试房地产开发有限公司", "confidence": 1, "bbox": {"x": .2, "y": .58, "width": .25, "height": .02}},
            {"text": "承包人：测试建筑有限公司", "confidence": 1, "bbox": {"x": .55, "y": .58, "width": .25, "height": .02}},
            {"text": "法定代表人：", "confidence": 1, "bbox": {"x": .17, "y": .47, "width": .09, "height": .02}},
            {"text": "法定代表人：", "confidence": 1, "bbox": {"x": .54, "y": .47, "width": .09, "height": .02}},
        ]
        with patch("privacy_engine.run_vision_ocr", return_value=lines):
            result = scan_image(Path("synthetic-contract-page.png"), location_prefix="page:3")

        seals = [item for item in result["findings"] if item["entity_type"] == "SEAL"]
        self.assertEqual(len(seals), 4)
        self.assertTrue(all(item["enabled"] for item in seals))
        self.assertTrue(all(float(item["bbox"]["height"]) >= 0.12 for item in seals))


if __name__ == "__main__":
    unittest.main()
