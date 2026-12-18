# Overnight gap in the industry retention trial

[Trial and control decomposition](delivery_peer_overnight_v1.json) reproduces the [matched account totals](delivery_peer_attribution_v1.md) for 8 February 2024 close through 7 April 2025 close. Only comparable previous-close to open moves enter these figures. Identifier changes and unavailable opens remain in the separate unresolved timing category. Each account uses its own starting NAV.

| Trial minus control, percentage points | Standard | Extra 25 bp |
|---|---:|---:|
| Holdings common that night, different sizes | −0.034 | −0.003 |
| Held only by the trial | −0.217 | −0.133 |
| Missed contribution from control-only holdings | −3.629 | −3.772 |
| All measured overnight moves | −3.880 | −3.909 |

Aggregate across all four allocations before assigning a security to a group. A stock can move between groups over time. The 2024 portion contributed −4.13 points at standard costs. Early 2025 contributed +0.25. The two largest negative instrument contributions together exceeded two points. This is a selected decline, with no causal evidence that a specific missed purchase would have closed the gap. Cash, later positions and fills also change. Do not tune a rule to the individual companies or dates.

The [runner](delivery_peer_overnight.py) uses frozen execution sources from ffaeec2d before main on the import path. Both individual allocation and portfolio decompositions reconcile. Keep the rule experimental.
