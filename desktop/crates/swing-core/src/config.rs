//! App-state locations kept outside the retained research store.

use std::ffi::OsString;
use std::path::PathBuf;

const APP_DIRECTORY: &str = "swing-research";

pub fn config_dir() -> PathBuf {
    resolve_config_dir(
        std::env::var_os("SWING_DESKTOP_CONFIG_DIR"),
        std::env::var_os("XDG_CONFIG_HOME"),
        std::env::var_os("HOME"),
    )
}

fn resolve_config_dir(
    explicit: Option<OsString>,
    xdg_config_home: Option<OsString>,
    home: Option<OsString>,
) -> PathBuf {
    if let Some(explicit) = explicit {
        return PathBuf::from(explicit);
    }
    let base = xdg_config_home
        .filter(|value| !value.is_empty())
        .map(PathBuf::from)
        .or_else(|| home.map(|home| PathBuf::from(home).join(".config")))
        .unwrap_or_else(|| PathBuf::from(".config"));
    base.join(APP_DIRECTORY)
}

pub fn watchlist_path() -> PathBuf {
    config_dir().join("watchlist.json")
}

pub fn run_history_path() -> PathBuf {
    config_dir().join("run-history.json")
}

#[cfg(test)]
mod tests {
    use super::{APP_DIRECTORY, resolve_config_dir};
    use std::ffi::OsString;
    use std::path::{Path, PathBuf};

    fn value(text: &str) -> Option<OsString> {
        Some(OsString::from(text))
    }

    #[test]
    fn explicit_directory_wins() {
        assert_eq!(
            resolve_config_dir(value("/tmp/explicit"), value("/tmp/xdg"), value("/home/me")),
            PathBuf::from("/tmp/explicit")
        );
    }

    #[test]
    fn xdg_directory_is_used_before_home() {
        assert_eq!(
            resolve_config_dir(None, value("/tmp/xdg"), value("/home/me")),
            Path::new("/tmp/xdg").join(APP_DIRECTORY)
        );
    }

    #[test]
    fn home_fallback_and_empty_xdg_are_handled() {
        assert_eq!(
            resolve_config_dir(None, value(""), value("/home/me")),
            Path::new("/home/me").join(".config").join(APP_DIRECTORY)
        );
        assert_eq!(
            resolve_config_dir(None, None, None),
            Path::new(".config").join(APP_DIRECTORY)
        );
    }
}
