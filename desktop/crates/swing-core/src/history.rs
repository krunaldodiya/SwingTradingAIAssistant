//! Bounded desktop run history (`desktop-run-history@v1`).

use crate::store::{self, StoreError};
use crate::strict_json::StrictValue;
use serde::{Deserialize, Serialize};
use serde_json::Value;
use std::path::Path;
use thiserror::Error;

pub const RUN_HISTORY_SCHEMA: &str = "desktop-run-history@v1";
pub const MAX_RUN_RECORDS: usize = 200;
const MAX_FILE_BYTES: u64 = 4 * 1024 * 1024;

#[derive(Debug, Error)]
pub enum HistoryError {
    #[error("the run history file is corrupt: {0}")]
    Corrupt(String),
    #[error("the run history path is unsafe: {0}")]
    UnsafePath(String),
    #[error("could not access the run history: {0}")]
    Io(#[from] std::io::Error),
}

#[derive(Clone, Debug, Eq, PartialEq, Serialize, Deserialize)]
pub struct RunRecord {
    pub id: u64,
    pub view: String,
    pub day: String,
    pub state: String,
    pub started_at: String,
    #[serde(default)]
    pub finished_at: Option<String>,
    #[serde(default)]
    pub exit_code: Option<i32>,
    pub executable: String,
    #[serde(default)]
    pub artifact_path: Option<String>,
    #[serde(default)]
    pub reason: Option<String>,
    #[serde(default)]
    pub source_identity: Option<String>,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct RunHistory {
    records: Vec<RunRecord>,
    next_id: u64,
}

impl Default for RunHistory {
    fn default() -> Self {
        Self::new()
    }
}

impl RunHistory {
    pub fn new() -> Self {
        Self {
            records: Vec::new(),
            next_id: 1,
        }
    }

    pub fn records(&self) -> &[RunRecord] {
        &self.records
    }

    pub fn push(&mut self, mut record: RunRecord) -> u64 {
        let id = self.next_id;
        self.next_id = self.next_id.saturating_add(1);
        record.id = id;
        self.records.insert(0, record);
        self.records.truncate(MAX_RUN_RECORDS);
        id
    }

    #[allow(clippy::too_many_arguments)]
    pub fn update_finished(
        &mut self,
        id: u64,
        state: &str,
        finished_at: String,
        exit_code: Option<i32>,
        artifact_path: Option<String>,
        reason: Option<String>,
        source_identity: Option<String>,
    ) -> bool {
        let Some(record) = self.records.iter_mut().find(|record| record.id == id) else {
            return false;
        };
        record.state = state.to_string();
        record.finished_at = Some(finished_at);
        record.exit_code = exit_code;
        record.artifact_path = artifact_path;
        record.reason = reason;
        record.source_identity = source_identity;
        true
    }

    pub fn load(path: &Path) -> Result<Self, HistoryError> {
        let raw = match store::read_bounded(path, MAX_FILE_BYTES) {
            Ok(raw) => raw,
            Err(StoreError::Io(error)) if error.kind() == std::io::ErrorKind::NotFound => {
                return Ok(Self::new());
            }
            Err(error) => return Err(map_store(error)),
        };
        let value: StrictValue = serde_json::from_slice(&raw)
            .map_err(|error| HistoryError::Corrupt(error.to_string()))?;
        let Value::Object(object) = value.0 else {
            return Err(HistoryError::Corrupt(
                "top-level value is not an object".to_string(),
            ));
        };
        if object.get("schema").and_then(Value::as_str) != Some(RUN_HISTORY_SCHEMA) {
            return Err(HistoryError::Corrupt(
                "unsupported run-history schema".to_string(),
            ));
        }
        let raw_records = object
            .get("records")
            .and_then(Value::as_array)
            .ok_or_else(|| HistoryError::Corrupt("records are missing".to_string()))?;
        if raw_records.len() > MAX_RUN_RECORDS {
            return Err(HistoryError::Corrupt("too many records".to_string()));
        }
        let mut records = Vec::with_capacity(raw_records.len());
        for value in raw_records {
            let record: RunRecord = serde_json::from_value(value.clone())
                .map_err(|error| HistoryError::Corrupt(error.to_string()))?;
            if record.view.is_empty()
                || record.day.is_empty()
                || record.state.is_empty()
                || record.started_at.is_empty()
            {
                return Err(HistoryError::Corrupt(
                    "record identity fields are empty".to_string(),
                ));
            }
            records.push(record);
        }
        let next_id = records
            .iter()
            .map(|record| record.id)
            .max()
            .unwrap_or(0)
            .saturating_add(1);
        Ok(Self { records, next_id })
    }

    pub fn save(&self, path: &Path) -> Result<(), HistoryError> {
        let parent = path.parent().ok_or_else(|| {
            HistoryError::UnsafePath("run-history path has no parent".to_string())
        })?;
        store::ensure_owner_directory(parent).map_err(map_store)?;
        let payload = serde_json::json!({
            "schema": RUN_HISTORY_SCHEMA,
            "records": self.records,
        });
        let bytes = serde_json::to_vec_pretty(&payload)
            .map_err(|error| HistoryError::Corrupt(error.to_string()))?;
        store::write_atomic(path, &bytes).map_err(map_store)
    }
}

fn map_store(error: StoreError) -> HistoryError {
    match error {
        StoreError::Unsafe(detail) => HistoryError::UnsafePath(detail),
        StoreError::Corrupt(detail) => HistoryError::Corrupt(detail),
        StoreError::Io(error) => HistoryError::Io(error),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::fs;
    use std::os::unix::fs::PermissionsExt;

    fn record(view: &str, day: &str) -> RunRecord {
        RunRecord {
            id: 0,
            view: view.to_string(),
            day: day.to_string(),
            state: "QUEUED".to_string(),
            started_at: "2026-12-01T03:00:00Z".to_string(),
            finished_at: None,
            exit_code: None,
            executable: "market-data".to_string(),
            artifact_path: None,
            reason: None,
            source_identity: None,
        }
    }

    fn directory(root: &tempfile::TempDir) -> std::path::PathBuf {
        let path = root.path().join("config");
        fs::create_dir(&path).unwrap();
        fs::set_permissions(&path, fs::Permissions::from_mode(0o700)).unwrap();
        path
    }

    #[test]
    fn records_are_newest_first_and_bounded() {
        let mut history = RunHistory::new();
        for index in 0..(MAX_RUN_RECORDS + 5) {
            history.push(record("premarket", &format!("2026-12-{index:02}")));
        }
        assert_eq!(history.records().len(), MAX_RUN_RECORDS);
        assert_eq!(history.records()[0].id, MAX_RUN_RECORDS as u64 + 5);
        assert_eq!(
            history.records()[0].day,
            format!("2026-12-{}", MAX_RUN_RECORDS + 4)
        );
    }

    #[test]
    fn completion_updates_the_exact_record() {
        let mut history = RunHistory::new();
        let id = history.push(record("custom", "2026-11-30"));
        assert!(history.update_finished(
            id,
            "FAILED",
            "2026-12-01T03:00:05Z".to_string(),
            Some(3),
            None,
            Some("blocked".to_string()),
            Some("a".repeat(64)),
        ));
        let stored = &history.records()[0];
        assert_eq!(stored.state, "FAILED");
        assert_eq!(stored.exit_code, Some(3));
        assert_eq!(
            stored.source_identity.as_deref(),
            Some("a".repeat(64).as_str())
        );
        assert!(!history.update_finished(
            999,
            "FAILED",
            "2026-12-01T03:00:05Z".to_string(),
            None,
            None,
            None,
            None,
        ));
    }

    #[test]
    fn save_and_load_round_trip() {
        let root = tempfile::tempdir().unwrap();
        let directory = directory(&root);
        let path = directory.join("run-history.json");
        let mut history = RunHistory::new();
        history.push(record("premarket", "2026-12-01"));
        history.save(&path).unwrap();
        assert_eq!(
            fs::metadata(&path).unwrap().permissions().mode() & 0o777,
            0o600
        );
        let loaded = RunHistory::load(&path).unwrap();
        assert_eq!(loaded.records().len(), 1);
        assert_eq!(loaded.records()[0].view, "premarket");
        let next = loaded.next_id;
        assert_eq!(next, 2);
    }

    #[test]
    fn corrupt_and_duplicate_keys_are_rejected() {
        let root = tempfile::tempdir().unwrap();
        let directory = directory(&root);
        let path = directory.join("run-history.json");
        fs::write(
            &path,
            r#"{"schema":"desktop-run-history@v1","schema":"desktop-run-history@v1","records":[]}"#,
        )
        .unwrap();
        assert!(matches!(
            RunHistory::load(&path),
            Err(HistoryError::Corrupt(_))
        ));
    }

    #[test]
    fn loose_directory_is_rejected_on_save() {
        let root = tempfile::tempdir().unwrap();
        let directory = directory(&root);
        fs::set_permissions(&directory, fs::Permissions::from_mode(0o755)).unwrap();
        let history = RunHistory::new();
        assert!(matches!(
            history.save(&directory.join("run-history.json")),
            Err(HistoryError::UnsafePath(_))
        ));
    }
}

#[cfg(test)]
mod extra_tests {
    use super::*;
    use std::fs;
    use std::os::unix::fs::PermissionsExt;

    fn directory(root: &tempfile::TempDir) -> std::path::PathBuf {
        let path = root.path().join("config");
        fs::create_dir(&path).unwrap();
        fs::set_permissions(&path, fs::Permissions::from_mode(0o700)).unwrap();
        path
    }

    #[test]
    fn missing_file_is_an_empty_history() {
        let root = tempfile::tempdir().unwrap();
        let history = RunHistory::load(&root.path().join("absent.json")).unwrap();
        assert!(history.records().is_empty());
        assert_eq!(history.next_id, 1);
    }

    #[test]
    fn unsupported_or_malformed_documents_are_rejected() {
        let root = tempfile::tempdir().unwrap();
        let directory = directory(&root);
        let path = directory.join("run-history.json");
        for payload in [
            r#"{"schema":"other","records":[]}"#,
            r#"{"schema":"desktop-run-history@v1"}"#,
            r#"[]"#,
            r#"{"schema":"desktop-run-history@v1","records":[{"id":1}]}"#,
            r#"{"schema":"desktop-run-history@v1","records":[{"id":1,"view":"","day":"x","state":"FAILED","started_at":"x","executable":"x"}]}"#,
        ] {
            fs::write(&path, payload).unwrap();
            fs::set_permissions(&path, fs::Permissions::from_mode(0o600)).unwrap();
            assert!(
                matches!(RunHistory::load(&path), Err(HistoryError::Corrupt(_))),
                "{payload}"
            );
        }
    }

    #[test]
    fn more_than_the_record_limit_is_rejected() {
        let root = tempfile::tempdir().unwrap();
        let directory = directory(&root);
        let path = directory.join("run-history.json");
        let record = serde_json::json!({
            "id": 1,
            "view": "premarket",
            "day": "2026-12-01",
            "state": "GENERATED",
            "started_at": "2026-12-01T03:00:00Z",
            "executable": "market-data"
        });
        let records = vec![record; MAX_RUN_RECORDS + 1];
        fs::write(
            &path,
            serde_json::to_vec(&serde_json::json!({
                "schema": RUN_HISTORY_SCHEMA,
                "records": records
            }))
            .unwrap(),
        )
        .unwrap();
        fs::set_permissions(&path, fs::Permissions::from_mode(0o600)).unwrap();
        assert!(matches!(
            RunHistory::load(&path),
            Err(HistoryError::Corrupt(_))
        ));
    }

    #[test]
    fn symlinked_history_is_rejected() {
        let root = tempfile::tempdir().unwrap();
        let directory = directory(&root);
        let target = directory.join("real.json");
        fs::write(&target, "{}").unwrap();
        let link = directory.join("run-history.json");
        std::os::unix::fs::symlink(&target, &link).unwrap();
        assert!(matches!(
            RunHistory::load(&link),
            Err(HistoryError::UnsafePath(_))
        ));
    }
}
