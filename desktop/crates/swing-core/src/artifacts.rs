use crate::strict_json::StrictValue;
use serde_json::Value;
use sha2::{Digest, Sha256};
use std::fs;
use std::io::Read;
use std::path::{Path, PathBuf};
use thiserror::Error;

pub const DEFAULT_MAX_ARTIFACT_BYTES: u64 = 16 * 1024 * 1024;

#[derive(Clone, Copy, Debug, Eq, PartialEq, Ord, PartialOrd, Hash)]
pub enum ArtifactKind {
    Scan,
    Analysis,
    Research,
    Breadth,
    Lifecycle,
    Benchmark,
    PublishedReport,
}

impl ArtifactKind {
    pub const ALL: [ArtifactKind; 7] = [
        ArtifactKind::Scan,
        ArtifactKind::Analysis,
        ArtifactKind::Research,
        ArtifactKind::Breadth,
        ArtifactKind::Lifecycle,
        ArtifactKind::Benchmark,
        ArtifactKind::PublishedReport,
    ];

    pub fn as_str(self) -> &'static str {
        match self {
            ArtifactKind::Scan => "scan",
            ArtifactKind::Analysis => "analysis",
            ArtifactKind::Research => "research",
            ArtifactKind::Breadth => "breadth",
            ArtifactKind::Lifecycle => "lifecycle",
            ArtifactKind::Benchmark => "benchmark",
            ArtifactKind::PublishedReport => "report",
        }
    }

    pub fn file_name(self, session: &str) -> String {
        match self {
            ArtifactKind::Scan => format!("scan-{session}.json"),
            ArtifactKind::Analysis => format!("analysis-{session}.json"),
            ArtifactKind::Research => format!("research-{session}.json"),
            ArtifactKind::Breadth => format!("breadth-{session}.json"),
            ArtifactKind::Lifecycle => format!("lifecycle-{session}.json"),
            ArtifactKind::Benchmark => format!("benchmark-freshness-{session}.json"),
            ArtifactKind::PublishedReport => format!("report-{session}.md"),
        }
    }

    pub fn is_json(self) -> bool {
        !matches!(self, ArtifactKind::PublishedReport)
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct ReaderOptions {
    pub max_artifact_bytes: u64,
}

impl Default for ReaderOptions {
    fn default() -> Self {
        Self {
            max_artifact_bytes: DEFAULT_MAX_ARTIFACT_BYTES,
        }
    }
}

#[derive(Clone, Debug, Eq, PartialEq, serde::Serialize)]
pub struct ArtifactReceipt {
    pub kind: String,
    pub file: String,
    pub bytes: u64,
    pub sha256: String,
    pub schema: Option<String>,
}

#[derive(Debug, Error)]
pub enum RootError {
    #[error("storage root must be an absolute path: {0}")]
    NotAbsolute(String),
    #[error("storage root does not exist: {0}")]
    NotFound(String),
    #[error("storage root is not a directory: {0}")]
    NotDirectory(String),
    #[error(
        "storage root is owned by uid {owner}, not the current effective uid {effective}: {path}"
    )]
    NotOwned {
        path: String,
        owner: u32,
        effective: u32,
    },
    #[error("could not inspect storage root {path}: {source}")]
    Io {
        path: String,
        #[source]
        source: std::io::Error,
    },
}

#[derive(Debug, Error)]
pub enum DiscoveryError {
    #[error("the daily-scan directory is missing: {0}")]
    MissingDailyScan(String),
    #[error("could not read the daily-scan directory {path}: {source}")]
    Io {
        path: String,
        #[source]
        source: std::io::Error,
    },
}

#[derive(Debug, Error)]
pub enum LoadError {
    #[error("invalid session date: {0}")]
    InvalidSession(String),
    #[error(transparent)]
    Discovery(#[from] DiscoveryError),
}

#[derive(Debug, Error)]
pub enum ArtifactError {
    #[error("artifact is missing")]
    Missing,
    #[error("artifact is larger than the {limit} byte limit ({bytes} bytes)")]
    Oversized { bytes: u64, limit: u64 },
    #[error("artifact path is not a safe regular file: {detail}")]
    InsecurePath { detail: String },
    #[error("artifact could not be read: {detail}")]
    Io { detail: String },
    #[error("artifact is not valid JSON: {detail}")]
    Corrupt { detail: String },
    #[error("artifact is not valid UTF-8: {detail}")]
    InvalidText { detail: String },
}

#[derive(Clone, Debug)]
pub(crate) struct RawArtifact {
    pub kind: ArtifactKind,
    pub file_name: String,
    pub bytes: u64,
    pub sha256: String,
    pub schema: Option<String>,
    pub json: Option<Value>,
    pub text: Option<String>,
}

impl RawArtifact {
    pub fn receipt(&self) -> ArtifactReceipt {
        ArtifactReceipt {
            kind: self.kind.as_str().to_string(),
            file: self.file_name.clone(),
            bytes: self.bytes,
            sha256: self.sha256.clone(),
            schema: self.schema.clone(),
        }
    }
}

#[derive(Debug)]
pub struct StorageRoot {
    path: PathBuf,
    daily: PathBuf,
    permissions_ok: bool,
    warnings: Vec<String>,
}

impl StorageRoot {
    pub fn open(path: impl AsRef<Path>) -> Result<Self, RootError> {
        let raw = path.as_ref();
        if !raw.is_absolute() {
            return Err(RootError::NotAbsolute(raw.display().to_string()));
        }
        let canonical = fs::canonicalize(raw).map_err(|source| match source.kind() {
            std::io::ErrorKind::NotFound => RootError::NotFound(raw.display().to_string()),
            _ => RootError::Io {
                path: raw.display().to_string(),
                source,
            },
        })?;
        let metadata = fs::metadata(&canonical).map_err(|source| RootError::Io {
            path: canonical.display().to_string(),
            source,
        })?;
        if !metadata.is_dir() {
            return Err(RootError::NotDirectory(canonical.display().to_string()));
        }

        #[cfg(unix)]
        {
            use std::os::unix::fs::MetadataExt;
            let owner = metadata.uid();
            let effective = unsafe { libc::geteuid() };
            if !root_owner_ok(owner, effective) {
                return Err(RootError::NotOwned {
                    path: canonical.display().to_string(),
                    owner,
                    effective,
                });
            }
        }

        let mut warnings = Vec::new();
        #[cfg(unix)]
        let permissions_ok = {
            use std::os::unix::fs::PermissionsExt;
            let mode = metadata.permissions().mode() & 0o777;
            if mode & 0o077 != 0 {
                warnings.push(format!(
                    "storage root permissions are {mode:03o}; expected owner-only (0700). Exports are blocked until this is fixed."
                ));
                false
            } else {
                true
            }
        };
        #[cfg(not(unix))]
        let permissions_ok = true;

        let daily = canonical.join("daily-scan");
        Ok(Self {
            path: canonical,
            daily,
            permissions_ok,
            warnings,
        })
    }

    pub fn path(&self) -> &Path {
        &self.path
    }

    pub fn daily_scan_dir(&self) -> &Path {
        &self.daily
    }

    pub fn permissions_ok(&self) -> bool {
        self.permissions_ok
    }

    pub fn warnings(&self) -> &[String] {
        &self.warnings
    }

    pub fn sessions(&self) -> Result<Vec<String>, DiscoveryError> {
        let entries = match fs::read_dir(&self.daily) {
            Ok(entries) => entries,
            Err(source) if source.kind() == std::io::ErrorKind::NotFound => {
                return Err(DiscoveryError::MissingDailyScan(
                    self.daily.display().to_string(),
                ));
            }
            Err(source) => {
                return Err(DiscoveryError::Io {
                    path: self.daily.display().to_string(),
                    source,
                });
            }
        };

        let mut sessions = Vec::new();
        for entry in entries {
            let entry = entry.map_err(|source| DiscoveryError::Io {
                path: self.daily.display().to_string(),
                source,
            })?;
            let name = entry.file_name();
            let Some(name) = name.to_str() else { continue };
            let Some(date) = name
                .strip_prefix("scan-")
                .and_then(|value| value.strip_suffix(".json"))
            else {
                continue;
            };
            if !is_session_date(date) {
                continue;
            }
            sessions.push(date.to_string());
        }
        sessions.sort_unstable_by(|left, right| right.cmp(left));
        sessions.dedup();
        Ok(sessions)
    }

    pub(crate) fn read_artifact(
        &self,
        kind: ArtifactKind,
        session: &str,
        options: &ReaderOptions,
    ) -> Result<RawArtifact, ArtifactError> {
        if !is_session_date(session) {
            return Err(ArtifactError::InsecurePath {
                detail: format!("invalid session date {session:?}"),
            });
        }
        let file_name = kind.file_name(session);
        let path = self.daily.join(&file_name);

        match fs::symlink_metadata(&self.daily) {
            Ok(metadata) if metadata.file_type().is_symlink() => {
                return Err(ArtifactError::InsecurePath {
                    detail: "daily-scan is a symbolic link".to_string(),
                });
            }
            Ok(metadata) if !metadata.is_dir() => {
                return Err(ArtifactError::InsecurePath {
                    detail: "daily-scan is not a directory".to_string(),
                });
            }
            Ok(_) => {}
            Err(source) if source.kind() == std::io::ErrorKind::NotFound => {
                return Err(ArtifactError::Missing);
            }
            Err(source) => {
                return Err(ArtifactError::Io {
                    detail: format!("could not inspect daily-scan: {source}"),
                });
            }
        }

        let link_metadata = match fs::symlink_metadata(&path) {
            Ok(metadata) => metadata,
            Err(source) if source.kind() == std::io::ErrorKind::NotFound => {
                return Err(ArtifactError::Missing);
            }
            Err(source) => {
                return Err(ArtifactError::Io {
                    detail: format!("could not inspect {file_name}: {source}"),
                });
            }
        };
        if link_metadata.file_type().is_symlink() {
            return Err(ArtifactError::InsecurePath {
                detail: format!("{file_name} is a symbolic link"),
            });
        }
        if !link_metadata.file_type().is_file() {
            return Err(ArtifactError::InsecurePath {
                detail: format!("{file_name} is not a regular file"),
            });
        }
        #[cfg(unix)]
        {
            use std::os::unix::fs::MetadataExt;
            if link_metadata.nlink() > 1 {
                return Err(ArtifactError::InsecurePath {
                    detail: format!("{file_name} has multiple hard links"),
                });
            }
        }
        let reported_bytes = link_metadata.len();
        if reported_bytes > options.max_artifact_bytes {
            return Err(ArtifactError::Oversized {
                bytes: reported_bytes,
                limit: options.max_artifact_bytes,
            });
        }

        let mut file = open_no_follow(&path).map_err(|source| ArtifactError::Io {
            detail: format!("could not open {file_name}: {source}"),
        })?;
        let mut bytes = Vec::with_capacity(reported_bytes.min(1024 * 1024) as usize);
        file.by_ref()
            .take(options.max_artifact_bytes.saturating_add(1))
            .read_to_end(&mut bytes)
            .map_err(|source| ArtifactError::Io {
                detail: format!("could not read {file_name}: {source}"),
            })?;
        if bytes.len() as u64 > options.max_artifact_bytes {
            return Err(ArtifactError::Oversized {
                bytes: bytes.len() as u64,
                limit: options.max_artifact_bytes,
            });
        }

        let sha256 = hex_sha256(&bytes);
        let bytes_len = bytes.len() as u64;

        if kind.is_json() {
            let json: Value = serde_json::from_slice::<StrictValue>(&bytes)
                .map(|value| value.0)
                .map_err(|error| ArtifactError::Corrupt {
                    detail: format!("{file_name}: {error}"),
                })?;
            if !json.is_object() {
                return Err(ArtifactError::Corrupt {
                    detail: format!("{file_name}: top-level JSON value is not an object"),
                });
            }
            let schema = json
                .get("schema")
                .and_then(Value::as_str)
                .map(str::to_string);
            Ok(RawArtifact {
                kind,
                file_name,
                bytes: bytes_len,
                sha256,
                schema,
                json: Some(json),
                text: None,
            })
        } else {
            let text = String::from_utf8(bytes).map_err(|error| ArtifactError::InvalidText {
                detail: format!("{file_name}: {error}"),
            })?;
            Ok(RawArtifact {
                kind,
                file_name,
                bytes: bytes_len,
                sha256,
                schema: None,
                json: None,
                text: Some(text),
            })
        }
    }
}

fn open_no_follow(path: &Path) -> std::io::Result<fs::File> {
    let mut options = fs::OpenOptions::new();
    options.read(true);
    #[cfg(unix)]
    {
        use std::os::unix::fs::OpenOptionsExt;
        options.custom_flags(libc::O_NOFOLLOW);
    }
    options.open(path)
}

fn hex_sha256(bytes: &[u8]) -> String {
    let digest = Sha256::digest(bytes);
    let mut out = String::with_capacity(64);
    for byte in digest {
        use std::fmt::Write as _;
        let _ = write!(out, "{byte:02x}");
    }
    out
}

#[cfg(unix)]
fn root_owner_ok(owner: u32, effective: u32) -> bool {
    owner == effective
}

pub fn is_canonical_sha256(value: &str) -> bool {
    value.len() == 64
        && value
            .bytes()
            .all(|byte| byte.is_ascii_digit() || (b'a'..=b'f').contains(&byte))
}

pub fn is_session_date(value: &str) -> bool {
    if !value.is_ascii() {
        return false;
    }
    let bytes = value.as_bytes();
    if bytes.len() != 10 || bytes[4] != b'-' || bytes[7] != b'-' {
        return false;
    }
    let year = value[0..4].parse::<i32>().ok();
    let month = value[5..7].parse::<u32>().ok();
    let day = value[8..10].parse::<u32>().ok();
    let (Some(year), Some(month), Some(day)) = (year, month, day) else {
        return false;
    };
    if !(1900..=2200).contains(&year) || !(1..=12).contains(&month) {
        return false;
    }
    let leap = (year % 4 == 0 && year % 100 != 0) || year % 400 == 0;
    let days = match month {
        1 | 3 | 5 | 7 | 8 | 10 | 12 => 31,
        4 | 6 | 9 | 11 => 30,
        2 if leap => 29,
        2 => 28,
        _ => return false,
    };
    (1..=days).contains(&day)
}

#[cfg(test)]
mod tests {
    use super::{is_canonical_sha256, is_session_date};

    #[test]
    fn validates_real_calendar_dates() {
        assert!(is_session_date("2026-11-30"));
        assert!(is_session_date("2024-02-29"));
        assert!(!is_session_date("2023-02-29"));
        assert!(!is_session_date("2026-13-01"));
        assert!(!is_session_date("2026-00-10"));
        assert!(!is_session_date("2026-11-31"));
        assert!(!is_session_date("../../etc"));
        assert!(!is_session_date("2026-1-1"));
        assert!(!is_session_date("20é6-11-30"));
    }

    #[cfg(unix)]
    #[test]
    fn root_owner_must_match_the_effective_uid() {
        assert!(super::root_owner_ok(1000, 1000));
        assert!(!super::root_owner_ok(1000, 0));
        assert!(!super::root_owner_ok(0, 1000));
    }

    #[test]
    fn validates_canonical_lowercase_sha256_identities() {
        assert!(is_canonical_sha256(
            "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"
        ));
        assert!(!is_canonical_sha256(""));
        assert!(!is_canonical_sha256(
            "0123456789ABCDEF0123456789abcdef0123456789abcdef0123456789abcdef"
        ));
        assert!(!is_canonical_sha256("not-a-hash"));
    }
}
