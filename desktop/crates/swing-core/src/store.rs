//! Shared owner-private, no-follow persistence helpers for app state.

use std::fs;
use std::io::Read;
use std::path::{Path, PathBuf};
use thiserror::Error;

#[derive(Debug, Error)]
pub(crate) enum StoreError {
    #[error("{0}")]
    Unsafe(String),
    #[error("{0}")]
    Corrupt(String),
    #[error(transparent)]
    Io(#[from] std::io::Error),
}

pub(crate) fn read_bounded(path: &Path, limit: u64) -> Result<Vec<u8>, StoreError> {
    match fs::symlink_metadata(path) {
        Ok(metadata) if metadata.file_type().is_symlink() => {
            return Err(StoreError::Unsafe(
                "app-state file is a symbolic link".to_string(),
            ));
        }
        Ok(_) => {}
        Err(error) if error.kind() == std::io::ErrorKind::NotFound => {
            return Err(StoreError::Io(error));
        }
        Err(error) => return Err(error.into()),
    }
    let mut file = open_no_follow(path)?;
    let metadata = file.metadata()?;
    if !metadata.is_file() {
        return Err(StoreError::Unsafe(
            "app-state path is not a regular file".to_string(),
        ));
    }
    #[cfg(unix)]
    {
        use std::os::unix::fs::MetadataExt;
        let effective = unsafe { libc::geteuid() };
        if metadata.uid() != effective {
            return Err(StoreError::Unsafe(
                "app-state file is not owned by the current user".to_string(),
            ));
        }
    }
    if metadata.len() > limit {
        return Err(StoreError::Corrupt(
            "app-state file is too large".to_string(),
        ));
    }
    let mut raw = Vec::new();
    file.read_to_end(&mut raw)?;
    Ok(raw)
}

pub(crate) fn ensure_owner_directory(directory: &Path) -> Result<(), StoreError> {
    if !directory.exists() {
        let mut builder = fs::DirBuilder::new();
        builder.recursive(true);
        #[cfg(unix)]
        {
            use std::os::unix::fs::DirBuilderExt;
            builder.mode(0o700);
        }
        builder.create(directory)?;
    }
    let metadata = fs::symlink_metadata(directory)?;
    if metadata.file_type().is_symlink() || !metadata.is_dir() {
        return Err(StoreError::Unsafe(
            "app-state directory is not a real directory".to_string(),
        ));
    }
    #[cfg(unix)]
    {
        use std::os::unix::fs::MetadataExt;
        use std::os::unix::fs::PermissionsExt;
        let effective = unsafe { libc::geteuid() };
        if metadata.uid() != effective {
            return Err(StoreError::Unsafe(
                "app-state directory is not owned by the current user".to_string(),
            ));
        }
        if metadata.permissions().mode() & 0o077 != 0 {
            return Err(StoreError::Unsafe(
                "app-state directory must be owner-only (0700)".to_string(),
            ));
        }
    }
    Ok(())
}

pub(crate) fn write_atomic(path: &Path, payload: &[u8]) -> Result<(), StoreError> {
    let parent = path
        .parent()
        .ok_or_else(|| StoreError::Unsafe("app-state path has no parent".to_string()))?;
    if let Ok(metadata) = fs::symlink_metadata(path)
        && metadata.file_type().is_symlink()
    {
        return Err(StoreError::Unsafe(
            "app-state target is a symbolic link".to_string(),
        ));
    }
    let temporary = temp_path(parent);
    let result = (|| -> Result<(), StoreError> {
        let mut options = fs::OpenOptions::new();
        options.write(true).create_new(true);
        #[cfg(unix)]
        {
            use std::os::unix::fs::OpenOptionsExt;
            options.mode(0o600).custom_flags(libc::O_NOFOLLOW);
        }
        let mut file = options.open(&temporary)?;
        use std::io::Write;
        file.write_all(payload)?;
        file.sync_all()?;
        drop(file);
        fs::rename(&temporary, path)?;
        if let Ok(directory) = fs::File::open(parent) {
            let _ = directory.sync_all();
        }
        Ok(())
    })();
    if result.is_err() {
        let _ = fs::remove_file(&temporary);
    }
    result
}

fn open_no_follow(path: &Path) -> Result<fs::File, std::io::Error> {
    let mut options = fs::OpenOptions::new();
    options.read(true);
    #[cfg(unix)]
    {
        use std::os::unix::fs::OpenOptionsExt;
        options.custom_flags(libc::O_NOFOLLOW | libc::O_CLOEXEC | libc::O_NONBLOCK);
    }
    options.open(path)
}

fn temp_path(parent: &Path) -> PathBuf {
    let unique = format!(
        ".app-state.tmp-{}-{}",
        std::process::id(),
        std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .map(|value| value.as_nanos())
            .unwrap_or_default()
    );
    parent.join(unique)
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::fs;
    use std::os::unix::fs::PermissionsExt;

    #[test]
    fn owner_directory_is_created_private() {
        let root = tempfile::tempdir().unwrap();
        let directory = root.path().join("new").join("nested");
        ensure_owner_directory(&directory).unwrap();
        assert_eq!(
            fs::metadata(&directory).unwrap().permissions().mode() & 0o777,
            0o700
        );
    }

    #[test]
    fn non_regular_files_are_rejected() {
        let root = tempfile::tempdir().unwrap();
        assert!(matches!(
            read_bounded(root.path(), 1024),
            Err(StoreError::Unsafe(_))
        ));
        let link = root.path().join("link");
        std::os::unix::fs::symlink(root.path(), &link).unwrap();
        assert!(matches!(
            read_bounded(&link, 1024),
            Err(StoreError::Unsafe(_))
        ));
    }

    #[test]
    fn oversized_files_are_rejected() {
        let root = tempfile::tempdir().unwrap();
        let path = root.path().join("state.json");
        fs::write(&path, b"12345").unwrap();
        assert!(matches!(
            read_bounded(&path, 3),
            Err(StoreError::Corrupt(_))
        ));
    }

    #[test]
    fn atomic_write_replaces_an_existing_file() {
        let root = tempfile::tempdir().unwrap();
        let directory = root.path().join("state");
        ensure_owner_directory(&directory).unwrap();
        let path = directory.join("value.json");
        write_atomic(&path, b"first").unwrap();
        assert_eq!(fs::read(&path).unwrap(), b"first");
        write_atomic(&path, b"second").unwrap();
        assert_eq!(fs::read(&path).unwrap(), b"second");
        assert_eq!(
            fs::metadata(&path).unwrap().permissions().mode() & 0o777,
            0o600
        );
    }
}
