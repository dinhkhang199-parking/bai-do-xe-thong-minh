import json
import sqlite3
from contextlib import closing

import pytest

from scripts.backup_runtime import create_runtime_backup
from scripts.restore_runtime import restore_runtime_backup, validate_backup_archive

pytestmark = pytest.mark.integration


def test_restore_runtime_backup_roundtrip(tmp_path):
    source_dir = tmp_path / "source"
    source_dir.mkdir()
    db_path = source_dir / "parking_system.db"
    conn = sqlite3.connect(db_path)
    conn.execute("CREATE TABLE sample(id INTEGER PRIMARY KEY)")
    conn.execute("INSERT INTO sample(id) VALUES (1)")
    conn.commit()
    conn.close()

    uploads_dir = source_dir / "uploads"
    uploads_dir.mkdir()
    (uploads_dir / "entry_1.jpg").write_text("img", encoding="utf-8")

    backup_zip = tmp_path / "backup.zip"
    create_runtime_backup(backup_zip, db_path=db_path, uploads_dir=uploads_dir)

    target_dir = tmp_path / "target"
    target_dir.mkdir()
    target_db = target_dir / "parking_system.db"
    target_uploads = target_dir / "uploads"

    result = restore_runtime_backup(
        backup_zip,
        base_dir=target_dir,
        db_path=target_db,
        uploads_dir=target_uploads,
    )

    assert result["db_restored"] is True
    assert result["uploads_restored"] == 1
    assert target_db.exists()
    assert (target_uploads / "entry_1.jpg").exists()

    conn = sqlite3.connect(target_db)
    rows = conn.execute("SELECT id FROM sample").fetchall()
    conn.close()
    assert rows == [(1,)]


def test_validate_backup_archive_rejects_missing_manifest(tmp_path):
    bad_zip = tmp_path / "bad.zip"
    import zipfile

    with zipfile.ZipFile(bad_zip, "w") as archive:
        archive.writestr("somefile.txt", "x")

    with pytest.raises(ValueError, match="manifest.json"):
        validate_backup_archive(bad_zip)


def test_restore_to_new_directory_relocates_only_archived_ticket_images(tmp_path):
    source = tmp_path / "source"
    uploads = source / "uploads"
    (uploads / "lane").mkdir(parents=True)
    photo = uploads / "lane/plate.png"
    photo.write_bytes(b"fixture")
    unrelated = str(source / "other/plate.png")
    db = source / "parking_system.db"
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute("CREATE TABLE parking_logs(entry_image_path TEXT, exit_plate_path TEXT)")
        conn.execute("INSERT INTO parking_logs VALUES (?,?)", (str(photo), unrelated))
        conn.execute("CREATE TABLE rejected_exit_attempts(snapshot_json TEXT)")
        conn.execute(
            "INSERT INTO rejected_exit_attempts VALUES (?)",
            (json.dumps({"exit_image_path": str(photo), "resolution_note": "kept"}),),
        )
    backup = create_runtime_backup(tmp_path / "demo.zip", db_path=db, uploads_dir=uploads)
    target = tmp_path / "restored"
    restore_runtime_backup(backup, db_path=target / db.name, uploads_dir=target / "uploads")
    restored_photo = target / "uploads/lane/plate.png"
    with closing(sqlite3.connect(target / db.name)) as conn:
        assert conn.execute("SELECT * FROM parking_logs").fetchone() == (
            str(restored_photo),
            unrelated,
        )
        snapshot = json.loads(
            conn.execute("SELECT snapshot_json FROM rejected_exit_attempts").fetchone()[0]
        )
    assert snapshot == {"exit_image_path": str(restored_photo), "resolution_note": "kept"}
    assert restored_photo.read_bytes() == photo.read_bytes()
