from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from openpyxl import Workbook, load_workbook

from privacy_engine import (
    _redact_raster,
    apply_findings,
    assign_replacements,
    detect_text,
    export_file,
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


class FileTests(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
