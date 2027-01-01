import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import loader


class ArchiveInventoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "EPSTEIN"
        loader.initialize_layout(self.root)
        self.db = loader.connect_db(self.root)

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def test_incremental_inventory_add_change_and_missing(self):
        folder = self.root / "01_RAW_OFFICIAL"
        file_path = folder / "sample.txt"
        file_path.write_text("alpha record", encoding="utf-8")

        first = loader.inventory(self.root, self.db)
        self.assertEqual(first["new"], 1)
        old = self.db.execute(
            "SELECT sha256 FROM files WHERE path='01_RAW_OFFICIAL/sample.txt'"
        ).fetchone()["sha256"]

        file_path.write_text("beta record changed", encoding="utf-8")
        second = loader.inventory(self.root, self.db)
        self.assertEqual(second["changed"], 1)
        new = self.db.execute(
            "SELECT sha256 FROM files WHERE path='01_RAW_OFFICIAL/sample.txt'"
        ).fetchone()["sha256"]
        self.assertNotEqual(old, new)

        versions = self.db.execute("SELECT COUNT(*) FROM file_versions").fetchone()[0]
        self.assertEqual(versions, 1)

        # A deep re-hash must not erase the fact that the file changed from
        # the previously indexed version.
        loader.verify_inventory(self.root, self.db)
        state = self.db.execute(
            "SELECT verification_status FROM files WHERE path='01_RAW_OFFICIAL/sample.txt'"
        ).fetchone()["verification_status"]
        self.assertEqual(state, "CHANGED")

        file_path.unlink()
        third = loader.inventory(self.root, self.db)
        self.assertEqual(third["missing"], 1)

    def test_control_directories_are_not_indexed(self):
        control_file = self.root / "00_ADMIN" / "notes.txt"
        control_file.write_text("not archive content", encoding="utf-8")
        content_file = self.root / "01_RAW_OFFICIAL" / "record.txt"
        content_file.write_text("archive content", encoding="utf-8")

        result = loader.inventory(self.root, self.db)
        self.assertEqual(result["new"], 1)
        paths = [row["path"] for row in self.db.execute("SELECT path FROM files")]
        self.assertEqual(paths, ["01_RAW_OFFICIAL/record.txt"])

    def test_unique_path_never_overwrites_prior_download(self):
        folder = self.root / "01_RAW_OFFICIAL"
        first = loader.unique_path(folder, "document.pdf", "https://example.org/file")
        first.write_bytes(b"first")
        second = loader.unique_path(folder, "document.pdf", "https://example.org/file")
        second.write_bytes(b"second")
        third = loader.unique_path(folder, "document.pdf", "https://example.org/file")
        self.assertNotEqual(first, second)
        self.assertNotEqual(second, third)
        self.assertEqual(first.read_bytes(), b"first")
        self.assertEqual(second.read_bytes(), b"second")

    def test_download_plan_excludes_existing_verified_file(self):
        self.db.execute(
            """INSERT INTO sources(name,url,source_type,trust_level,auto_download)
               VALUES(?,?,?,?,1)""",
            ("Test Source", "https://example.org", "official", "primary"),
        )
        source_id = self.db.execute(
            "SELECT id FROM sources WHERE name='Test Source'"
        ).fetchone()[0]
        file_path = self.root / "01_RAW_OFFICIAL" / "known.pdf"
        file_path.write_bytes(b"already present")
        digest = loader.sha256_file(file_path)
        self.db.execute(
            """INSERT INTO candidates
               (url,source_id,status,content_type,expected_size,filename,
                download_enabled,download_approved)
               VALUES(?,?,?,?,?,?,1,1)""",
            ("https://example.org/known.pdf", source_id, 200,
             "application/pdf", file_path.stat().st_size, "known.pdf"),
        )
        self.db.execute(
            """INSERT INTO files
               (url,path,filename,size,sha256,verification_status)
               VALUES(?,?,?,?,?,'VERIFIED')""",
            ("https://example.org/known.pdf",
             "01_RAW_OFFICIAL/known.pdf", "known.pdf",
             file_path.stat().st_size, digest),
        )
        self.db.commit()

        plan = loader.plan_downloads(self.db, self.root)
        self.assertEqual(plan["already_present"], 1)
        self.assertEqual(plan["rows"], [])
        self.assertEqual(plan["known_bytes"], 0)

    def test_changed_file_is_not_reacquired_without_explicit_recovery_approval(self):
        self.db.execute(
            """INSERT INTO sources(name,url,source_type,trust_level,auto_download)
               VALUES(?,?,?,?,1)""",
            ("Recovery Source", "https://example.org", "official", "primary"),
        )
        source_id = self.db.execute(
            "SELECT id FROM sources WHERE name='Recovery Source'"
        ).fetchone()[0]
        file_path = self.root / "01_RAW_OFFICIAL" / "changed.pdf"
        file_path.write_bytes(b"changed local copy")
        digest = loader.sha256_file(file_path)
        self.db.execute(
            """INSERT INTO candidates
               (url,source_id,status,content_type,expected_size,filename,
                download_enabled,download_approved,recovery_approved)
               VALUES(?,?,?,?,?,?,1,1,0)""",
            ("https://example.org/changed.pdf", source_id, 200,
             "application/pdf", 1000, "changed.pdf"),
        )
        self.db.execute(
            """INSERT INTO files
               (url,path,filename,size,sha256,verification_status)
               VALUES(?,?,?,?,?,'CHANGED')""",
            ("https://example.org/changed.pdf", "01_RAW_OFFICIAL/changed.pdf",
             "changed.pdf", file_path.stat().st_size, digest),
        )
        self.db.commit()

        blocked = loader.plan_downloads(self.db, self.root)
        self.assertEqual(blocked["conflicts"], 1)
        self.assertEqual(blocked["rows"], [])

        self.db.execute(
            "UPDATE candidates SET recovery_approved=1 WHERE url=?",
            ("https://example.org/changed.pdf",),
        )
        self.db.commit()
        approved = loader.plan_downloads(self.db, self.root)
        self.assertEqual(approved["repair_or_update"], 1)
        self.assertEqual(len(approved["rows"]), 1)

    def test_remote_size_change_requires_recovery_approval(self):
        self.db.execute(
            """INSERT INTO sources(name,url,source_type,trust_level,auto_download)
               VALUES(?,?,?,?,1)""",
            ("Versioned Source", "https://example.org", "official", "primary"),
        )
        source_id = self.db.execute(
            "SELECT id FROM sources WHERE name='Versioned Source'"
        ).fetchone()[0]
        path = self.root / "01_RAW_OFFICIAL" / "report.pdf"
        path.write_bytes(b"%PDF-1.7 original")
        self.db.execute(
            """INSERT INTO candidates
               (url,source_id,status,content_type,expected_size,filename,
                download_enabled,download_approved,recovery_approved)
               VALUES(?,?,?,?,?,?,1,1,0)""",
            ("https://example.org/report.pdf", source_id, 200,
             "application/pdf", 1000, "report.pdf"),
        )
        self.db.execute(
            """INSERT INTO files
               (url,path,filename,size,sha256,verification_status)
               VALUES(?,?,?,?,?,'VERIFIED')""",
            ("https://example.org/report.pdf",
             "01_RAW_OFFICIAL/report.pdf", "report.pdf",
             path.stat().st_size, loader.sha256_file(path)),
        )
        self.db.commit()

        blocked = loader.plan_downloads(self.db, self.root)
        self.assertEqual(blocked["conflicts"], 1)
        self.assertEqual(blocked["rows"], [])

        self.db.execute(
            "UPDATE candidates SET recovery_approved=1 WHERE url=?",
            ("https://example.org/report.pdf",),
        )
        self.db.commit()
        approved = loader.plan_downloads(self.db, self.root)
        self.assertEqual(approved["repair_or_update"], 1)
        self.assertEqual(len(approved["rows"]), 1)

    def test_deep_hash_keeps_superseded_state(self):
        path = self.root / "01_RAW_OFFICIAL" / "old-version.txt"
        path.write_text("old version", encoding="utf-8")
        loader.inventory(self.root, self.db)
        self.db.execute(
            "UPDATE files SET verification_status='SUPERSEDED' WHERE path=?",
            ("01_RAW_OFFICIAL/old-version.txt",),
        )
        self.db.commit()
        loader.verify_inventory(self.root, self.db)
        state = self.db.execute(
            "SELECT verification_status FROM files WHERE path=?",
            ("01_RAW_OFFICIAL/old-version.txt",),
        ).fetchone()["verification_status"]
        self.assertEqual(state, "SUPERSEDED")

    def test_full_text_index_and_search(self):
        path = self.root / "01_RAW_OFFICIAL" / "deposition.txt"
        path.write_text(
            "This deposition contains a distinctive evidence phrase.",
            encoding="utf-8",
        )
        loader.inventory(self.root, self.db)
        loader.index_search_content(self.root, self.db)
        results = loader.search_content(self.db, "distinctive evidence")
        self.assertEqual(len(results), 1)
        self.assertIn("deposition.txt", results[0]["path"])

    def test_content_index_checkpoints_each_file_and_resumes(self):
        folder = self.root / "01_RAW_OFFICIAL"
        (folder / "a.txt").write_text("first searchable record", encoding="utf-8")
        (folder / "b.txt").write_text("second searchable record", encoding="utf-8")
        loader.inventory(self.root, self.db)

        first = loader.index_search_content(self.root, self.db, max_files=1, max_seconds=30)
        self.assertEqual(first["processed_this_batch"], 1)
        self.assertEqual(first["pending"], 1)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM file_text").fetchone()[0], 1)

        # A fresh connection must see the completed checkpoint.
        self.db.close()
        self.db = loader.connect_db(self.root)
        saved = self.db.execute("SELECT COUNT(*) FROM file_text_status WHERE status='INDEXED'").fetchone()[0]
        self.assertEqual(saved, 1)

        second = loader.index_search_content(self.root, self.db, max_files=1, max_seconds=30)
        self.assertEqual(second["indexed_total"], 2)
        self.assertEqual(second["pending"], 0)

    def test_unsupported_file_is_not_retried_until_ocr_is_enabled(self):
        path = self.root / "01_RAW_OFFICIAL" / "scan.jpg"
        path.write_bytes(b"fake image payload")
        loader.inventory(self.root, self.db)

        with patch("loader.extract_text_for_search", return_value=(None, "ocr-disabled")) as extractor:
            loader.index_search_content(self.root, self.db, max_files=10, max_seconds=30)
            self.assertEqual(loader.content_index_status(self.db)["ocr_pending"], 1)
            loader.index_search_content(self.root, self.db, max_files=10, max_seconds=30)
            self.assertEqual(extractor.call_count, 1)

        with patch("loader.extract_text_for_search", return_value=("recognized words", "tesseract-ocr")) as extractor:
            result = loader.index_search_content(
                self.root, self.db, max_files=10, max_seconds=30, allow_ocr=True
            )
            self.assertEqual(extractor.call_count, 1)
            self.assertEqual(result["indexed_total"], 1)
            self.assertEqual(loader.content_index_status(self.db)["ocr_pending"], 0)

    def test_content_search_does_not_trigger_indexing(self):
        path = self.root / "01_RAW_OFFICIAL" / "not-indexed.txt"
        path.write_text("search phrase", encoding="utf-8")
        loader.inventory(self.root, self.db)

        with patch("builtins.input", side_effect=["2", "search phrase", "0"]):
            with patch("loader.index_search_content", side_effect=AssertionError("search must not index")):
                loader.search_menu(self.root, self.db)

        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM file_text").fetchone()[0], 0)

    def test_fts_is_rebuilt_from_existing_text_rows(self):
        path = self.root / "01_RAW_OFFICIAL" / "saved.txt"
        path.write_text("persisted searchable phrase", encoding="utf-8")
        loader.inventory(self.root, self.db)
        file_row = self.db.execute(
            "SELECT id,sha256 FROM files WHERE path='01_RAW_OFFICIAL/saved.txt'"
        ).fetchone()
        self.db.execute(
            """INSERT INTO file_text
               (file_id,path,sha256,extraction_method,extracted_at,character_count,content)
               VALUES(?,?,?,?,?,?,?)""",
            (file_row["id"], "01_RAW_OFFICIAL/saved.txt", file_row["sha256"],
             "test", loader.utc_now(), 28, "persisted searchable phrase"),
        )
        self.db.commit()
        self.db.execute("DROP TABLE file_text_fts")
        self.db.commit()
        self.db.close()

        self.db = loader.connect_db(self.root)
        migrated = self.db.execute(
            "SELECT status FROM file_text_status WHERE file_id=?", (file_row["id"],)
        ).fetchone()
        self.assertEqual(migrated["status"], "INDEXED")
        results = loader.search_content(self.db, "persisted searchable")
        self.assertEqual(len(results), 1)

    def test_database_is_backed_up_before_checkpoint_schema_migration(self):
        self.db.close()
        db_path = self.root / "06_DATABASE" / loader.DATABASE_NAME
        import sqlite3
        raw = sqlite3.connect(db_path)
        raw.execute("DROP TABLE file_text_status")
        raw.commit()
        raw.close()

        self.db = loader.connect_db(self.root)
        backups = list((self.root / "00_ADMIN" / "db_backups").glob("archive_*.sqlite"))
        self.assertGreaterEqual(len(backups), 1)
        table = self.db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='file_text_status'"
        ).fetchone()
        self.assertIsNotNone(table)

    def test_declined_assistant_action_is_not_repeated_for_same_context(self):
        context = {"files": 5, "bytes": 100}
        with patch("builtins.input", return_value="n") as mocked:
            first = loader.assistant_prompt(
                self.db, "test_action", context,
                "A test recommendation", "Run it?"
            )
            second = loader.assistant_prompt(
                self.db, "test_action", context,
                "A test recommendation", "Run it?"
            )
        self.assertFalse(first)
        self.assertFalse(second)
        self.assertEqual(mocked.call_count, 1)

    def test_registry_is_embedded_and_has_sources(self):
        self.assertGreaterEqual(len(loader.load_external_sources()), 50)
        self.assertFalse((Path(loader.__file__).with_name("sources_2027.json")).exists())


if __name__ == "__main__":
    unittest.main()
