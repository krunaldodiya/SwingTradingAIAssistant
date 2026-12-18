# Allocation decisions across the evening and morning

[Counts and hashes](delivery_decisions_v1.json) · [Projection](delivery_decisions.py) · [Audit](delivery_decisions_audit.py)

Both Rank-First Daily profiles at standard and stressed delivery costs reproduced the [full-book audit](delivery_historical_handoff_v3.json). The original six historical controls were checked. The four volume-limited cases each covered 2,960 evening reviews with a following session. Exclude the terminal date. Fill outcomes and simulated quantities are separate.

For each reviewed allocation, match every signed share change against the planner. Treat a missing executable quote as valuation only. Reproduce the existing buy veto and remove clearance from the first proposed sale on every evening with sales. The other reductions and buys remained unchanged across 9,711 sale veto tests. These use hypothetical corporate-action states.

At standard cost the weak-market retention version had 4,405 new allocation purchases, 2,729 additions, 18,800 holds, 1,915 partial reductions, 4,377 allocation exits and 1,112 valuation-only observations. These are symbol observations across evenings, not distinct companies. A holding in a different allocation can remain after an exit. Adding shares does not distinguish averaging up from averaging down without basis.

Run delivery_decisions_audit.py with the absolute main repository root as its sole argument from the frozen capacity checkout ffaeec2d. Put that checkout, its src and its research/rotation_challenger before the main research directory on the Python import path. Use an isolated output location with no existing result. The runner verifies the previous receipt before writing aggregates only.

The logic is offline. Live account attribution, standing instruction resolution, timely evidence and actual next-session projection remain outstanding. No trading rule, scheduled purchase or account state changed.
