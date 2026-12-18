# Does momentum survive removing the strongest days?

18 December 2026 · [Results](delivery_steady_v1.json) · [Reference accounts](delivery_split_controls_v1.json) · [Runner](delivery_steady.py)

**Reject this ranking rule.** It changed the ten-name selection on 2,667 of 2,961 evenings. Win rate, growth, maximum drawdown and time to recovery deteriorated. This test does not establish that the opposite rule works.

## Daily Nifty 500 research

Start with ₹10 lakh on 1 January 2015. Carry holdings through 14 December 2026. Keep the daily weak-market retention logic, position sizing, maximum two names per industry, price and participation limits, and modeled delivery costs unchanged. Stress adds 25 basis points round trip. Recovery counts sessions from the previous peak through recovery of the deepest decline.

| Selection | Net CAGR | Win rate | Closed positions | Max drawdown | Recovery |
|---|---:|---:|---:|---:|---:|
| Existing | 13.66% | 46.75% | 1,339 | 26.95% | 496 |
| Steady | 12.61% | 43.66% | 1,601 | 32.43% | 706 |
| Existing stressed | 11.22% | 45.15% | 1,351 | 29.66% | 546 |
| Steady stressed | 9.82% | 41.69% | 1,600 | 36.26% | 748 |

Each evening, take the first 20 candidates ranked by the historical selector. Compound each stock's last 60 aligned close-to-close returns through that evening, excluding its three best returns. Move names still showing a positive gain ahead of the others, retaining their original order within each group. Preserve unknown slots and fall back if the selected count would change. Apply the revised order to selection and retention. The first 20 names were measurable throughout. Rankings changed on 2,821 dates. The 6,870 additions to shortlists include recurring names and are not purchases.

At ordinary costs, 2016–20 annualized growth slipped from 7.44% to 7.04% and 2021–25 from 20.86% to 19.93%. Ten-year growth fell from 13.95% to 13.30%. Under stress it fell from 11.49% to 10.40%. Each annual return reconciles to its ending account value within a paisa. The periods carry positions forward and are retrospective. Historical industry publication times remain incomplete.

Use the [frozen simulator](https://github.com/krunaldodiya/SwingTradingAIAssistant/tree/ffaeec2df0ded6079730a9578310cc0b4abce6bb) with its root, src and research/rotation_challenger before the current research directory on PYTHONPATH. Run the linked script in a fresh research copy with --original-repo pointing to the checkout retaining index evidence. The runner requires exact reproduction of the split-corrected reference before testing selection. No scanner or paper execution change.
