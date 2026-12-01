mod support;

use support::*;
use swing_core::ReaderOptions;
use swing_core::StorageRoot;
use swing_core::export::{ExportFormat, ExportOptions, markdown_export, write_export};

fn load(fixture: &Fixture) -> swing_core::SessionView {
    StorageRoot::open(fixture.path())
        .expect("root")
        .load_session(SESSION, &ReaderOptions::default())
        .expect("session")
}

#[test]
fn symlinked_published_report_is_rejected() {
    #[cfg(unix)]
    {
        use std::os::unix::fs::symlink;
        let fixture = Fixture::full();
        let target = fixture.daily().join("report-target.md");
        fixture.write_text("report-target.md", "# target\n");
        let link = fixture.daily().join("report-2026-11-30.md");
        std::fs::remove_file(&link).expect("remove");
        symlink(&target, &link).expect("symlink");

        let session = load(&fixture);
        assert!(matches!(
            session.report,
            swing_core::Availability::InsecurePath { .. }
        ));
    }
}

#[test]
fn invalid_utf8_report_is_corrupt() {
    let fixture = Fixture::full();
    fixture.write_bytes("report-2026-11-30.md", &[0xff, 0xfe, 0x00]);
    let session = load(&fixture);
    assert!(matches!(
        session.report,
        swing_core::Availability::Corrupt { .. }
    ));
}

#[test]
fn exported_files_are_owner_only() {
    #[cfg(unix)]
    {
        use std::os::unix::fs::PermissionsExt;
        let fixture = Fixture::full();
        let session = load(&fixture);
        let out = secure_tempdir();
        let paths = write_export(
            &session,
            ExportFormat::Json,
            out.path(),
            "2026-12-01T00:00:00Z",
            &ExportOptions::default(),
        )
        .expect("export");
        let mode = std::fs::metadata(&paths[0])
            .expect("metadata")
            .permissions()
            .mode()
            & 0o777;
        assert_eq!(mode, 0o600);
    }
}

#[test]
fn markdown_export_has_no_absolute_path() {
    let fixture = Fixture::full();
    let session = load(&fixture);
    let text = markdown_export(&session);
    assert!(!text.contains(&fixture.path().to_string_lossy().to_string()));
}

#[test]
fn export_target_must_be_a_directory() {
    let fixture = Fixture::full();
    let session = load(&fixture);
    let out = secure_tempdir();
    let file = out.path().join("not-a-dir");
    std::fs::write(&file, "x").expect("file");
    let error = write_export(
        &session,
        ExportFormat::Json,
        &file,
        "2026-12-01T00:00:00Z",
        &ExportOptions::default(),
    )
    .expect_err("must reject");
    assert!(error.to_string().contains("directory"));
}

#[test]
fn missing_daily_scan_directory_is_reported() {
    let fixture = Fixture::empty();
    std::fs::remove_dir(fixture.daily()).expect("remove daily");
    let root = StorageRoot::open(fixture.path()).expect("root");
    let error = root.sessions().expect_err("must report");
    assert!(error.to_string().contains("daily-scan"));
}

#[test]
fn report_is_not_loaded_from_an_unexpected_file_name() {
    let fixture = Fixture::full();
    fixture.remove("report-2026-11-30.md");
    fixture.write_text("report-2026-11-30.md.bak", "# backup\n");
    let session = load(&fixture);
    assert!(matches!(
        session.report,
        swing_core::Availability::Missing { .. }
    ));
}

#[test]
fn export_rejects_a_target_inside_a_missing_directory() {
    let fixture = Fixture::full();
    let session = load(&fixture);
    let out = secure_tempdir();
    let missing = out.path().join("missing").join("deeper");
    let error = write_export(
        &session,
        ExportFormat::Json,
        &missing,
        "2026-12-01T00:00:00Z",
        &ExportOptions::default(),
    )
    .expect_err("must reject");
    assert!(error.to_string().contains("directory"));
}

#[test]
fn symlinked_daily_scan_directory_is_rejected() {
    #[cfg(unix)]
    {
        use std::os::unix::fs::symlink;
        let fixture = Fixture::full();
        let external = tempfile::tempdir().expect("external");
        std::fs::copy(
            fixture.daily().join("scan-2026-11-30.json"),
            external.path().join("scan-2026-11-30.json"),
        )
        .expect("copy");
        let daily = fixture.daily();
        std::fs::remove_dir_all(&daily).expect("remove daily");
        symlink(external.path(), &daily).expect("symlink daily");

        let session = load(&fixture);
        assert!(matches!(
            session.scan,
            swing_core::Availability::InsecurePath { .. }
        ));
    }
}

#[test]
fn hard_linked_artifact_is_rejected() {
    #[cfg(unix)]
    {
        let fixture = Fixture::full();
        let target = fixture.daily().join("scan-2026-11-27.json");
        let link = fixture.daily().join("scan-2026-11-30.json");
        std::fs::remove_file(&link).expect("remove");
        std::fs::hard_link(&target, &link).expect("hard link");

        let session = load(&fixture);
        assert!(matches!(
            session.scan,
            swing_core::Availability::InsecurePath { .. }
        ));
    }
}

#[test]
fn symlinked_export_file_is_rejected_and_target_is_unchanged() {
    #[cfg(unix)]
    {
        use std::os::unix::fs::symlink;
        let fixture = Fixture::full();
        let session = load(&fixture);
        let out = secure_tempdir();
        let outside = out.path().join("outside.txt");
        std::fs::write(&outside, "SAFE").expect("outside");
        let link = out.path().join("swing-research-2026-11-30.json");
        symlink(&outside, &link).expect("symlink");

        let error = write_export(
            &session,
            ExportFormat::Json,
            out.path(),
            "2026-12-01T00:00:00Z",
            &ExportOptions { overwrite: true },
        )
        .expect_err("must reject symlink");
        assert!(matches!(
            error,
            swing_core::export::ExportError::InsecurePath(_)
        ));
        assert_eq!(std::fs::read_to_string(&outside).expect("read"), "SAFE");
    }
}

#[test]
fn symlinked_csv_bundle_directory_is_rejected() {
    #[cfg(unix)]
    {
        use std::os::unix::fs::symlink;
        let fixture = Fixture::full();
        let session = load(&fixture);
        let out = secure_tempdir();
        let outside = tempfile::tempdir().expect("outside");
        let link = out.path().join("swing-research-2026-11-30-csv");
        symlink(outside.path(), &link).expect("symlink");

        let error = write_export(
            &session,
            ExportFormat::Csv,
            out.path(),
            "2026-12-01T00:00:00Z",
            &ExportOptions { overwrite: true },
        )
        .expect_err("must reject symlinked bundle");
        assert!(matches!(
            error,
            swing_core::export::ExportError::InsecurePath(_)
        ));
    }
}

#[test]
fn csv_bundle_directory_is_owner_only() {
    #[cfg(unix)]
    {
        use std::os::unix::fs::PermissionsExt;
        let fixture = Fixture::full();
        let session = load(&fixture);
        let out = secure_tempdir();
        let paths = write_export(
            &session,
            ExportFormat::Csv,
            out.path(),
            "2026-12-01T00:00:00Z",
            &ExportOptions::default(),
        )
        .expect("export");
        let directory = paths[0].parent().expect("bundle");
        let mode = std::fs::metadata(directory)
            .expect("metadata")
            .permissions()
            .mode()
            & 0o777;
        assert_eq!(mode, 0o700);
    }
}
