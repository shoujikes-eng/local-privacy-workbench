from __future__ import annotations

import base64
import importlib
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


class StoreIntegrationTests(unittest.TestCase):
    def test_pdf_export_is_registered_without_blocking_on_second_ocr(self) -> None:
        import store

        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            originals = root / "originals"
            sanitized = root / "sanitized"
            pdf_scan = {
                "kind": "pdf",
                "findings": [],
                "preview": "",
                "warnings": [],
                "metadata": {"pages": 2},
            }

            def fake_export(_source: Path, output_dir: Path, task_id: str, _scan: dict) -> Path:
                output = output_dir / f"sanitized_{task_id}.pdf"
                output.write_bytes(b"%PDF-1.4\nsynthetic\n%%EOF")
                return output

            with (
                patch.object(store, "DATA_DIR", root),
                patch.object(store, "UPLOAD_DIR", originals),
                patch.object(store, "EXPORT_DIR", sanitized),
                patch.object(store, "scan_file", return_value=pdf_scan) as scan_mock,
                patch.object(store, "export_file", side_effect=fake_export),
            ):
                service = store.PrivacyStore(root / "privacy.sqlite3")
                task, _ = service.save_upload(
                    "synthetic-contract.pdf",
                    "application/pdf",
                    base64.b64encode(b"synthetic input").decode("ascii"),
                )
                result = service.export_task(task["id"])

            self.assertEqual(scan_mock.call_count, 1)
            self.assertTrue(result["output_url"].endswith("/output"))
            self.assertEqual(result["status"], "需再次检查")
            self.assertTrue(result["verification"]["manual_review_required"])
            self.assertTrue((sanitized / result["output_name"]).is_file())

    def test_upload_review_export_verify_with_isolated_data_dir(self) -> None:
        sample = "联系人：王五，手机号：13900139000，单据号：DOC-2026-0099"
        with tempfile.TemporaryDirectory() as raw:
            os.environ["LPW_DATA_DIR"] = raw
            import store

            importlib.reload(store)
            service = store.PrivacyStore(Path(raw) / "test.sqlite3")
            encoded = base64.b64encode(sample.encode("utf-8")).decode("ascii")
            task, duplicate = service.save_upload("sample.txt", "text/plain", encoded)
            self.assertFalse(duplicate)
            self.assertGreaterEqual(task["finding_count"], 3)
            self.assertTrue(any(item["entity_type"] == "FILE_NAME" for item in task["scan"]["findings"]))
            exported = service.export_task(task["id"])
            self.assertEqual(exported["status"], "已生成")
            output = (store.EXPORT_DIR / exported["output_name"]).read_text(encoding="utf-8")
            self.assertNotIn("王五", output)
            self.assertNotIn("13900139000", output)
            self.assertEqual(exported["verification"]["remaining_count"], 0)


if __name__ == "__main__":
    unittest.main()
