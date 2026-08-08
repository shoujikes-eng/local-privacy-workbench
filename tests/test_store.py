from __future__ import annotations

import base64
import importlib
import os
import tempfile
import unittest
from pathlib import Path


class StoreIntegrationTests(unittest.TestCase):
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
