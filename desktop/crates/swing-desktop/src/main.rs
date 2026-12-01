#![recursion_limit = "256"]
mod app;
mod components;
mod runner;
mod screens;
mod theme;

#[cfg(test)]
mod ui_tests;

use gpui_kit::component::{Theme, ThemeMode, TitleBar};
use gpui_kit::*;

fn main() {
    let initial_symbol = parse_symbol_arg(std::env::args().skip(1));
    gpui_kit::application()
        .with_assets(gpui_kit::assets::Assets)
        .run(|cx| {
            gpui_kit::init(cx);
            let scrollbar = gpui_kit::base::Theme::global(cx)
                .scrollbar
                .clone()
                .with_mode(gpui_kit::base::ScrollbarMode::Always);
            gpui_kit::base::Theme::global_mut(cx).scrollbar = scrollbar;
            Theme::update(cx, |theme| {
                theme.mode = ThemeMode::Dark;
                theme.radius = px(12.);
            });

            let mut options = TitleBar::window_options();
            options.window_decorations = Some(WindowDecorations::Client);
            options.window_bounds =
                Some(WindowBounds::centered(None, size(px(1360.), px(900.)), cx));
            options.window_min_size = Some(size(px(1360.), px(720.)));
            options.titlebar = Some(TitlebarOptions {
                title: Some("Swing Research".into()),
                ..TitleBar::title_bar_options()
            });

            gpui_kit::open_window(options, cx, move |_, cx| {
                let symbol = initial_symbol.clone();
                cx.new(move |cx| app::AppState::new(symbol.clone(), cx))
            })
            .expect("failed to open the Swing research window");
        });
}

fn parse_symbol_arg(mut args: impl Iterator<Item = String>) -> Option<String> {
    while let Some(argument) = args.next() {
        if argument == "--symbol" {
            let value = args.next()?;
            let value = value.trim().to_ascii_uppercase();
            let valid = !value.is_empty()
                && value.len() <= 20
                && value.chars().all(|character| {
                    character.is_ascii_alphanumeric() || matches!(character, '&' | '-')
                });
            return valid.then_some(value);
        }
    }
    None
}

#[cfg(test)]
mod tests {
    use super::parse_symbol_arg;

    #[test]
    fn parses_a_valid_symbol_argument() {
        let arguments = vec!["--symbol".to_string(), "indusindbk".to_string()];
        assert_eq!(
            parse_symbol_arg(arguments.into_iter()),
            Some("INDUSINDBK".to_string())
        );
    }

    #[test]
    fn rejects_an_invalid_symbol_argument() {
        let arguments = vec!["--symbol".to_string(), "../../etc/passwd".to_string()];
        assert_eq!(parse_symbol_arg(arguments.into_iter()), None);
        assert_eq!(parse_symbol_arg(Vec::new().into_iter()), None);
    }
}
