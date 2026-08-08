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
        self.assertEqual(LocalPrivacyHandler._safe_output_filename(task), "脱敏副本_文件A.xlsx")
