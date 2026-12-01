pub mod dashboard;
pub mod report;
pub mod stock;

use swing_core::{ResearchTierView, SessionView, UnavailableCapability};

pub fn opt(value: &Option<String>) -> String {
    value.clone().unwrap_or_else(|| "—".to_string())
}

pub fn opt_num(value: Option<u64>) -> String {
    value
        .map(|value| value.to_string())
        .unwrap_or_else(|| "—".to_string())
}

pub fn artifact_or_missing(value: &Option<String>) -> String {
    value
        .clone()
        .unwrap_or_else(|| "— (not in artifact)".to_string())
}

pub fn artifact_or_missing_num(value: Option<u64>) -> String {
    value
        .map(|value| value.to_string())
        .unwrap_or_else(|| "— (not in artifact)".to_string())
}

pub fn joined(values: &[String]) -> String {
    if values.is_empty() {
        "—".to_string()
    } else {
        values.join(", ")
    }
}

pub fn visible_deferred_capabilities(session: &SessionView) -> Vec<UnavailableCapability> {
    let explicit = session.unavailable_capabilities();
    session
        .deferred_capabilities()
        .into_iter()
        .filter(|capability| {
            !explicit
                .iter()
                .any(|explicit| explicit.capability == capability.capability)
        })
        .collect()
}

pub fn soft_strength(tier: &ResearchTierView, id: &str) -> String {
    tier.soft_gates
        .iter()
        .find(|gate| gate.id == id)
        .and_then(|gate| gate.strength.clone())
        .unwrap_or_else(|| "UNAVAILABLE".to_string())
}

#[cfg(test)]
mod tests {
    use super::{joined, opt, opt_num, soft_strength};
    use swing_core::ResearchTierView;

    fn tier() -> ResearchTierView {
        ResearchTierView {
            schema: None,
            mode: "PROVISIONAL_RESEARCH".to_string(),
            tier: "RESEARCH_WATCH".to_string(),
            flags: Vec::new(),
            hard_gates: Vec::new(),
            soft_gates: Vec::new(),
            weak_soft_gates: Vec::new(),
        }
    }

    #[test]
    fn absent_values_render_as_a_dash_not_zero() {
        assert_eq!(opt(&None), "—");
        assert_eq!(opt_num(None), "—");
    }

    #[test]
    fn lists_join_without_inventing_content() {
        assert_eq!(joined(&[]), "—");
        assert_eq!(joined(&["A".to_string(), "B".to_string()]), "A, B");
    }

    #[test]
    fn missing_soft_gate_is_unavailable_not_neutral() {
        assert_eq!(soft_strength(&tier(), "VOLUME_EXPANSION"), "UNAVAILABLE");
    }
}
