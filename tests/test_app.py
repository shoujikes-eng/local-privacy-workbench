from __future__ import annotations

import unittest

from app import LocalPrivacyHandler


class AppTests(unittest.TestCase):
    def test_safe_output_filename_does_not_include_original_stem(self) -> None:
        task = {
            "filename": "星河华庭合同清单.xlsx",
            "scan": {
                "findings": [
                    {
                        "entity_type": "FILE_NAME",
                        "location": "file:name",
                        "enabled": True,
                        "replacement": "[文件A]",
                    }
                ]
            },
        }
        self.assertEqual(LocalPrivacyHandler._safe_output_filename(task), "脱敏副本_合同_文件A.xlsx")

    def test_safe_output_filename_uses_actual_export_extension(self) -> None:
        task = {
            "filename": "收款收据照片.heic",
            "output_name": "sanitized_task.png",
            "scan": {
                "findings": [
                    {
                        "entity_type": "FILE_NAME",
                        "location": "file:name",
                        "enabled": True,
                        "replacement": "[文件A]",
                    }
                ]
            },
        }
        self.assertEqual(LocalPrivacyHandler._safe_output_filename(task), "脱敏副本_收款收据_文件A.png")

    def test_legacy_xls_download_name_uses_xlsx_extension(self) -> None:
        task = {
            "filename": "租金台账.xls",
            "output_name": "sanitized_task.xlsx",
            "scan": {
                "kind": "xls",
                "findings": [
                    {
                        "entity_type": "FILE_NAME",
                        "location": "file:name",
                        "enabled": True,
                        "replacement": "[文件A]",
                    }
                ],
            },
        }
        self.assertEqual(LocalPrivacyHandler._safe_output_filename(task), "脱敏副本_租金管理表_文件A.xlsx")

    def test_safe_output_filename_uses_generic_kind_without_business_keyword(self) -> None:
        task = {
            "filename": "scan-001.pdf",
            "output_name": "sanitized_task.pdf",
            "scan": {
                "kind": "pdf",
                "findings": [
                    {
                        "entity_type": "FILE_NAME",
                        "location": "file:name",
                        "enabled": True,
                        "replacement": "[文件B]",
                    }
                ],
            },
        }
        self.assertEqual(LocalPrivacyHandler._safe_output_filename(task), "脱敏副本_PDF文档_文件B.pdf")

    def test_rent_table_filename_wins_over_contract_words_in_preview(self) -> None:
        task = {
            "filename": "项目商铺租金管理表.xlsx",
            "output_name": "sanitized_task.xlsx",
            "scan": {
                "kind": "xlsx",
                "preview": "租赁合同编号 | 承租人 | 本月租金",
                "findings": [
                    {
                        "entity_type": "FILE_NAME",
                        "location": "file:name",
                        "enabled": True,
                        "replacement": "[文件A]",
                    }
                ],
            },
        }
        self.assertEqual(LocalPrivacyHandler._safe_output_filename(task), "脱敏副本_租金管理表_文件A.xlsx")
