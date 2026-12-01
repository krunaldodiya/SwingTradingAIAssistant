//! Owner-private desktop watchlist persistence (`desktop-watchlist@v1`).

use crate::store::{self, StoreError};
use crate::strict_json::StrictValue;
use serde_json::{Map, Value};
use std::path::Path;
use thiserror::Error;

pub const WATCHLIST_SCHEMA: &str = "desktop-watchlist@v1";
pub const MAX_WATCHLIST_SYMBOLS: usize = 50;
const MAX_FILE_BYTES: u64 = 1024 * 1024;

#[derive(Debug, Error)]
pub enum WatchlistError {
    #[error("symbol is not a valid uppercase NSE symbol: {0}")]
    InvalidSymbol(String),
    #[error("symbol is already in the watchlist: {0}")]
    Duplicate(String),
    #[error("the watchlist is limited to {MAX_WATCHLIST_SYMBOLS} symbols")]
    Limit,
    #[error("the watchlist file is corrupt: {0}")]
    Corrupt(String),
    #[error("the watchlist path is unsafe: {0}")]
    UnsafePath(String),
    #[error("could not access the watchlist: {0}")]
    Io(#[from] std::io::Error),
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct DesktopWatchlist {
    symbols: Vec<String>,
}

impl Default for DesktopWatchlist {
    fn default() -> Self {
        Self::new()
    }
}

impl DesktopWatchlist {
    pub fn new() -> Self {
        Self {
            symbols: Vec::new(),
        }
    }

    pub fn from_symbols(symbols: Vec<String>) -> Result<Self, WatchlistError> {
        if symbols.len() > MAX_WATCHLIST_SYMBOLS {
            return Err(WatchlistError::Limit);
        }
        let mut seen = std::collections::BTreeSet::new();
        for symbol in &symbols {
            validate_symbol(symbol)?;
            if !seen.insert(symbol.clone()) {
                return Err(WatchlistError::Duplicate(symbol.clone()));
            }
        }
        Ok(Self { symbols })
    }

    pub fn symbols(&self) -> &[String] {
        &self.symbols
    }

    pub fn len(&self) -> usize {
        self.symbols.len()
    }

    pub fn is_empty(&self) -> bool {
        self.symbols.is_empty()
    }

    pub fn add(&mut self, symbol: &str) -> Result<bool, WatchlistError> {
        validate_symbol(symbol)?;
        if self.symbols.iter().any(|item| item == symbol) {
            return Ok(false);
        }
        if self.symbols.len() >= MAX_WATCHLIST_SYMBOLS {
            return Err(WatchlistError::Limit);
        }
        self.symbols.push(symbol.to_string());
        Ok(true)
    }

    pub fn remove(&mut self, symbol: &str) -> bool {
        let Some(index) = self.symbols.iter().position(|item| item == symbol) else {
            return false;
        };
        self.symbols.remove(index);
        true
    }

    pub fn move_up(&mut self, index: usize) -> bool {
        if index == 0 || index >= self.symbols.len() {
            return false;
        }
        self.symbols.swap(index, index - 1);
        true
    }

    pub fn move_down(&mut self, index: usize) -> bool {
        if index + 1 >= self.symbols.len() {
            return false;
        }
        self.symbols.swap(index, index + 1);
        true
    }

    pub fn load(path: &Path) -> Result<Self, WatchlistError> {
        let raw = match store::read_bounded(path, MAX_FILE_BYTES) {
            Ok(raw) => raw,
            Err(StoreError::Io(error)) if error.kind() == std::io::ErrorKind::NotFound => {
                return Ok(Self::new());
            }
            Err(error) => return Err(map_store(error)),
        };
        let value: StrictValue = serde_json::from_slice(&raw)
            .map_err(|error| WatchlistError::Corrupt(error.to_string()))?;
        let Value::Object(object) = value.0 else {
            return Err(WatchlistError::Corrupt(
                "top-level value is not an object".to_string(),
            ));
        };
        if object.get("schema").and_then(Value::as_str) != Some(WATCHLIST_SCHEMA) {
            return Err(WatchlistError::Corrupt(
                "unsupported watchlist schema".to_string(),
            ));
        }
        let Some(Value::Array(values)) = object.get("symbols") else {
            return Err(WatchlistError::Corrupt(
                "watchlist symbols are missing".to_string(),
            ));
        };
        let mut symbols = Vec::with_capacity(values.len());
        for value in values {
            let Some(symbol) = value.as_str() else {
                return Err(WatchlistError::Corrupt(
                    "watchlist symbol is not a string".to_string(),
                ));
            };
            symbols.push(symbol.to_string());
        }
        Self::from_symbols(symbols)
    }

    pub fn save(&self, path: &Path, updated_at: &str) -> Result<(), WatchlistError> {
        let parent = path.parent().ok_or_else(|| {
            WatchlistError::UnsafePath("watchlist path has no parent".to_string())
        })?;
        store::ensure_owner_directory(parent).map_err(map_store)?;
        let mut object = Map::new();
        object.insert(
            "schema".to_string(),
            Value::String(WATCHLIST_SCHEMA.to_string()),
        );
        object.insert(
            "updated_at".to_string(),
            Value::String(updated_at.to_string()),
        );
        object.insert(
            "symbols".to_string(),
            Value::Array(
                self.symbols
                    .iter()
                    .map(|symbol| Value::String(symbol.clone()))
                    .collect(),
            ),
        );
        let payload = serde_json::to_vec_pretty(&Value::Object(object))
            .map_err(|error| WatchlistError::Corrupt(error.to_string()))?;
        store::write_atomic(path, &payload).map_err(map_store)
    }
}

fn map_store(error: StoreError) -> WatchlistError {
    match error {
        StoreError::Unsafe(detail) => WatchlistError::UnsafePath(detail),
        StoreError::Corrupt(detail) => WatchlistError::Corrupt(detail),
        StoreError::Io(error) => WatchlistError::Io(error),
    }
}

fn validate_symbol(symbol: &str) -> Result<(), WatchlistError> {
    let mut characters = symbol.chars();
    let Some(first) = characters.next() else {
        return Err(WatchlistError::InvalidSymbol(symbol.to_string()));
    };
    if !first.is_ascii_uppercase() && !first.is_ascii_digit() {
        return Err(WatchlistError::InvalidSymbol(symbol.to_string()));
    }
    if symbol.len() > 20
        || !characters.all(|character| {
            character.is_ascii_uppercase()
                || character.is_ascii_digit()
                || matches!(character, '&' | '-')
        })
    {
        return Err(WatchlistError::InvalidSymbol(symbol.to_string()));
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::fs;
    use std::os::unix::fs::PermissionsExt;
    use std::path::PathBuf;

    fn directory(root: &tempfile::TempDir) -> PathBuf {
        let path = root.path().join("config");
        fs::create_dir(&path).unwrap();
        fs::set_permissions(&path, fs::Permissions::from_mode(0o700)).unwrap();
        path
    }

    #[test]
    fn add_remove_and_reorder_preserve_the_user_order() {
        let mut watchlist = DesktopWatchlist::new();
        assert!(watchlist.add("TCS").unwrap());
        assert!(watchlist.add("INFY").unwrap());
        assert!(watchlist.add("RELIANCE").unwrap());
        assert!(!watchlist.add("TCS").unwrap());
        assert!(watchlist.move_up(2));
        assert_eq!(watchlist.symbols(), ["TCS", "RELIANCE", "INFY"]);
        assert!(watchlist.move_down(0));
        assert_eq!(watchlist.symbols(), ["RELIANCE", "TCS", "INFY"]);
        assert!(watchlist.remove("TCS"));
        assert!(!watchlist.remove("TCS"));
        assert_eq!(watchlist.symbols(), ["RELIANCE", "INFY"]);
    }

    #[test]
    fn save_and_load_round_trip_with_owner_only_modes() {
        let root = tempfile::tempdir().unwrap();
        let directory = directory(&root);
        let path = directory.join("watchlist.json");
        let mut watchlist = DesktopWatchlist::new();
        watchlist.add("INDUSINDBK").unwrap();
        watchlist.add("POLICYBZR").unwrap();
        watchlist.save(&path, "2026-12-01T03:00:00Z").unwrap();
        assert_eq!(
            fs::metadata(&path).unwrap().permissions().mode() & 0o777,
            0o600
        );
        let loaded = DesktopWatchlist::load(&path).unwrap();
        assert_eq!(loaded.symbols(), ["INDUSINDBK", "POLICYBZR"]);
    }

    #[test]
    fn missing_file_loads_as_an_empty_watchlist() {
        let root = tempfile::tempdir().unwrap();
        let watchlist = DesktopWatchlist::load(&root.path().join("absent.json")).unwrap();
        assert!(watchlist.is_empty());
    }

    #[test]
    fn invalid_symbols_and_bounds_are_rejected() {
        let mut watchlist = DesktopWatchlist::new();
        for symbol in ["", "tcs", "../TCS", "A B", "TCS!", "A".repeat(21).as_str()] {
            assert!(watchlist.add(symbol).is_err(), "{symbol:?}");
        }
        for index in 0..MAX_WATCHLIST_SYMBOLS {
            watchlist.add(&format!("S{index:03}")).unwrap();
        }
        assert!(matches!(watchlist.add("EXTRA"), Err(WatchlistError::Limit)));
    }

    #[test]
    fn duplicate_or_loose_files_are_rejected() {
        let root = tempfile::tempdir().unwrap();
        let directory = directory(&root);
        let path = directory.join("watchlist.json");
        fs::write(
            &path,
            r#"{"schema":"desktop-watchlist@v1","symbols":["TCS"],"symbols":["INFY"]}"#,
        )
        .unwrap();
        fs::set_permissions(&path, fs::Permissions::from_mode(0o600)).unwrap();
        assert!(matches!(
            DesktopWatchlist::load(&path),
            Err(WatchlistError::Corrupt(_))
        ));
        fs::set_permissions(&directory, fs::Permissions::from_mode(0o755)).unwrap();
        let watchlist = DesktopWatchlist::new();
        assert!(matches!(
            watchlist.save(&path, "2026-12-01T03:00:00Z"),
            Err(WatchlistError::UnsafePath(_))
        ));
    }

    #[test]
    fn a_failed_save_preserves_the_previous_file() {
        let root = tempfile::tempdir().unwrap();
        let directory = directory(&root);
        let path = directory.join("watchlist.json");
        let mut watchlist = DesktopWatchlist::new();
        watchlist.add("TCS").unwrap();
        watchlist.save(&path, "2026-12-01T03:00:00Z").unwrap();
        let before = fs::read(&path).unwrap();
        fs::set_permissions(&directory, fs::Permissions::from_mode(0o755)).unwrap();
        watchlist.add("INFY").unwrap();
        assert!(matches!(
            watchlist.save(&path, "2026-12-01T04:00:00Z"),
            Err(WatchlistError::UnsafePath(_))
        ));
        assert_eq!(fs::read(&path).unwrap(), before);
    }

    #[test]
    fn symlinked_target_is_rejected() {
        let root = tempfile::tempdir().unwrap();
        let directory = directory(&root);
        let target = directory.join("real.json");
        fs::write(&target, "{}").unwrap();
        let link = directory.join("watchlist.json");
        std::os::unix::fs::symlink(&target, &link).unwrap();
        let watchlist = DesktopWatchlist::new();
        assert!(matches!(
            watchlist.save(&link, "2026-12-01T03:00:00Z"),
            Err(WatchlistError::UnsafePath(_))
        ));
        assert!(matches!(
            DesktopWatchlist::load(&link),
            Err(WatchlistError::UnsafePath(_))
        ));
    }
}

#[cfg(test)]
mod extra_tests {
    use super::*;
    use std::fs;
    use std::os::unix::fs::PermissionsExt;

    #[test]
    fn constructor_rejects_duplicates_and_the_limit() {
        assert!(matches!(
            DesktopWatchlist::from_symbols(vec!["TCS".to_string(), "TCS".to_string()]),
            Err(WatchlistError::Duplicate(_))
        ));
        let too_many: Vec<String> = (0..=MAX_WATCHLIST_SYMBOLS)
            .map(|index| format!("S{index:03}"))
            .collect();
        assert!(matches!(
            DesktopWatchlist::from_symbols(too_many),
            Err(WatchlistError::Limit)
        ));
        let watchlist = DesktopWatchlist::from_symbols(vec!["TCS".to_string()]).unwrap();
        assert_eq!(watchlist.len(), 1);
        assert!(!watchlist.is_empty());
    }

    #[test]
    fn unsupported_or_malformed_documents_are_rejected() {
        let root = tempfile::tempdir().unwrap();
        let directory = root.path().join("config");
        fs::create_dir(&directory).unwrap();
        fs::set_permissions(&directory, fs::Permissions::from_mode(0o700)).unwrap();
        let path = directory.join("watchlist.json");
        for payload in [
            r#"{"schema":"other","symbols":[]}"#,
            r#"{"schema":"desktop-watchlist@v1"}"#,
            r#"{"schema":"desktop-watchlist@v1","symbols":["TCS",1]}"#,
            r#"{"schema":"desktop-watchlist@v1","symbols":["TCS","TCS"]}"#,
            r#"[]"#,
        ] {
            fs::write(&path, payload).unwrap();
            fs::set_permissions(&path, fs::Permissions::from_mode(0o600)).unwrap();
            assert!(DesktopWatchlist::load(&path).is_err(), "{payload}");
        }
    }

    #[test]
    fn save_creates_a_missing_state_directory() {
        let root = tempfile::tempdir().unwrap();
        let path = root.path().join("new").join("watchlist.json");
        let mut watchlist = DesktopWatchlist::new();
        watchlist.add("TCS").unwrap();
        watchlist.save(&path, "2026-12-01T03:00:00Z").unwrap();
        assert!(path.is_file());
        assert_eq!(
            fs::metadata(path.parent().unwrap())
                .unwrap()
                .permissions()
                .mode()
                & 0o777,
            0o700
        );
    }
}
