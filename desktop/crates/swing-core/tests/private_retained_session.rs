use std::env;
use std::fs;
use swing_core::export::{ExportFormat, ExportOptions, write_export};
use swing_core::{ReaderOptions, StorageRoot};

#[test]
#[ignore = "requires owner-private retained data via SWING_DESKTOP_STORAGE_ROOT"]
fn reads_the_latest_owner_session_and_exports_it() {
    let root_path = env::var("SWING_DESKTOP_STORAGE_ROOT")
        .expect("set SWING_DESKTOP_STORAGE_ROOT to the owner-private data root");
    let root = StorageRoot::open(&root_path).expect("storage root");
    let session = root
        .sessions()
        .expect("sessions")
        .into_iter()
        .next()
        .expect("at least one retained session");
    let view = root
        .load_session(&session, &ReaderOptions::default())
        .expect("session view");
    assert!(
        view.scan.is_available(),
        "scan unavailable: {:?}",
        view.scan
    );
    assert!(
        view.analysis.is_available(),
        "analysis unavailable: {:?}",
        view.analysis
    );

    let out = tempfile::tempdir().expect("export dir");
    #[cfg(unix)]
    {
        use std::os::unix::fs::PermissionsExt;
        fs::set_permissions(out.path(), fs::Permissions::from_mode(0o700)).expect("export mode");
    }
    let paths = write_export(
        &view,
        ExportFormat::Json,
        out.path(),
        "2026-12-01T00:00:00Z",
        &ExportOptions::default(),
    )
    .expect("export");
    let text = fs::read_to_string(&paths[0]).expect("read export");
    assert!(text.contains("swing-desktop-session-export@v1"));
    assert!(text.contains(&session));
    assert!(!text.contains(&root_path));

    for symbol in view
        .scan
        .available()
        .expect("scan")
        .candidates
        .iter()
        .map(|candidate| candidate.symbol.as_str())
    {
        assert!(
            view.candidate(symbol).is_some(),
            "candidate {symbol} missing after join"
        );
    }

    println!(
        "owner session {session}: {} candidates, {} artifacts, export {} bytes",
        view.scan
            .available()
            .map(|scan| scan.candidates.len())
            .unwrap_or(0),
        view.artifacts.len(),
        text.len()
    );
}
