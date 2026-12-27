import { usePage } from '@inertiajs/react';
import {
  BackLink,
  BrandMark,
  DefinitionGrid,
  IdentityRail,
  LogoutButton,
  Missing,
  PageHead,
  ProvenancePanel,
  StatusPill,
  Value,
} from '../components';
import type { BaseProps, JsonRecord, SessionView } from '../lib';
import { displayValue } from '../lib';

type StockDetailProps = BaseProps & {
  session: SessionView;
  stock: {
    symbol: string;
    candidate?: JsonRecord;
    watchlist?: JsonRecord;
    other?: JsonRecord;
  };
};

function ledgerRows(ledger: unknown): JsonRecord[] {
  if (!Array.isArray(ledger)) {
    return [];
  }
  return ledger.filter((item): item is JsonRecord => Boolean(item) && typeof item === 'object');
}

function ExplanationLedger({ title, ledger }: { title: string; ledger: unknown }) {
  const rows = ledgerRows(ledger);
  return (
    <section className="detail-section">
      <h3>{title}</h3>
      {rows.length === 0 ? (
        <p className="empty-note">No explanation ledger entries were present in the retained session.</p>
      ) : (
        <div className="ledger-stack">
          {rows.map((entry, index) => (
            <article key={`${title}-${index}`} className="ledger-entry">
              <div className="ledger-entry-head">
                <h4>{String(entry.rule_id ?? 'Unnamed rule')}</h4>
                <span className="ledger-outcome">{String(entry.outcome ?? 'Unavailable')}</span>
              </div>
              <p className="ledger-code">{String(entry.reason_code ?? 'No reason code')}</p>
              <p>{entry.explanation ? String(entry.explanation) : <Missing />}</p>
              {entry.evidence_references ? (
                <div className="ledger-evidence">
                  <span>References</span>
                  <Value value={entry.evidence_references} />
                </div>
              ) : null}
              {entry.derived_measurements ? (
                <div className="ledger-evidence">
                  <span>Measurements</span>
                  <Value value={entry.derived_measurements} />
                </div>
              ) : null}
            </article>
          ))}
        </div>
      )}
    </section>
  );
}

export default function StockDetail() {
  const { props } = usePage<StockDetailProps>();
  const { session, stock, ...base } = props;
  const candidate = stock.candidate;
  const watchlist = stock.watchlist;
  const other = stock.other;
  const summary = (candidate?.summary as JsonRecord | undefined) ?? {};
  const safety = (candidate?.safety_eligibility as JsonRecord | undefined) ?? {};
  const policy = (candidate?.policy_decision as JsonRecord | undefined) ?? {};
  const statusLabel =
    displayValue(summary.setup_event) ??
    displayValue(watchlist?.mode) ??
    displayValue(other?.decision) ??
    'Retained row';
  const statusTone = candidate ? 'candidate' : watchlist ? 'watchlist' : 'other';
  return (
    <>
      <PageHead title={`${stock.symbol} detail`} />
      <IdentityRail />
      <a className="skip-link" href="#stock-main">
        Skip to stock evidence
      </a>
      <div className="desk-shell">
        <header className="detail-topbar">
          <BrandMark />
          <div className="detail-top-actions">
            <BackLink href={`/session/${session.session_id}/`}>Back to shortlist</BackLink>
            <span className="account-label">{base.currentUser}</span>
            <LogoutButton csrfToken={base.csrfToken} />
          </div>
        </header>
        <div className="detail-heading">
          <div>
            <p className="hero-kicker">
              {session.session_id} · {session.timestamps.exchange_session}
            </p>
            <h1>{stock.symbol}</h1>
            <p className="detail-subline">
              {displayValue(summary.industry) ??
                displayValue(watchlist?.industry) ??
                displayValue(other?.industry) ??
                'Industry unavailable'}
              {' · '}
              {displayValue(candidate?.isin) ??
                displayValue(watchlist?.isin) ??
                'ISIN unavailable'}
              {' · '}
              {displayValue(candidate?.exchange) ??
                displayValue(watchlist?.exchange) ??
                displayValue(other?.exchange) ??
                'Exchange unavailable'}
            </p>
          </div>
          <StatusPill tone={statusTone}>{String(statusLabel)}</StatusPill>
        </div>
        <div className="desk-grid">
          <main className="desk-main detail-main" id="stock-main" tabIndex={-1}>
            {candidate ? (
              <>
                <section className="detail-section">
                  <p className="eyebrow">Candidate evidence</p>
                  <h2>{String(candidate.decision ?? 'Decision unavailable')}</h2>
                  <DefinitionGrid
                    entries={[
                      ['Universe tier', candidate.universe_tier],
                      ['Symbol', candidate.symbol],
                      ['Setup event', summary.setup_event],
                      ['Setup direction', summary.setup_direction],
                      ['Event session', summary.event_session],
                      ['Age completed sessions', summary.age_completed_sessions],
                      ['Current price (₹)', summary.current_price_inr],
                      ['Broken high level (₹)', summary.broken_high_level_inr],
                      ['Supporting stop reference (₹)', summary.supporting_stop_reference_inr],
                      ['Risk per share (₹)', summary.risk_per_share_inr],
                      ['Invalidation condition', summary.invalidation_condition],
                    ]}
                  />
                </section>
                <section className="detail-section detail-columns">
                  <div>
                    <h3>Relative strength</h3>
                    <Value value={summary.relative_strength} />
                  </div>
                  <div>
                    <h3>Volume analysis</h3>
                    <Value value={summary.volume_analysis} />
                  </div>
                  <div>
                    <h3>Price action</h3>
                    <Value value={summary.price_action_quality} />
                  </div>
                  <div>
                    <h3>Breakout distance</h3>
                    <Value value={summary.breakout_distance} />
                  </div>
                  <div>
                    <h3>Sector participation</h3>
                    <Value value={summary.sector_participation} />
                  </div>
                </section>
                <section className="detail-section">
                  <p className="eyebrow">Safety gate</p>
                  <h2>{String(safety.status ?? 'Unavailable')}</h2>
                  <ExplanationLedger title="Safety explanation ledger" ledger={safety.explanation_ledger} />
                </section>
                <section className="detail-section">
                  <p className="eyebrow">Policy decision</p>
                  <h2>{String(policy.decision_code ?? 'Unavailable')}</h2>
                  <DefinitionGrid
                    entries={[
                      ['Disposition', policy.disposition],
                      ['Analytical scope', policy.analytical_scope],
                      ['Schema', policy.schema],
                      ['Limitations', policy.limitations],
                      ['Causal evidence', policy.causal_evidence],
                      ['Optional context', candidate.optional_context],
                    ]}
                  />
                  <ExplanationLedger title="Policy explanation ledger" ledger={policy.explanation_ledger} />
                  {candidate.ai_guidance ? (
                    <div className="detail-section subtle-section">
                      <h3>Boundary guidance</h3>
                      <Value value={candidate.ai_guidance} />
                    </div>
                  ) : null}
                </section>
              </>
            ) : null}
            {watchlist ? (
              <section className="detail-section" data-testid="watchlist-detail">
                <p className="eyebrow">Leadership watchlist</p>
                <h2>Watchlist rank {String(watchlist.rank ?? 'Unavailable')}</h2>
                <DefinitionGrid
                  entries={[
                    ['Mode', watchlist.mode],
                    ['Setup tier', watchlist.setup_tier],
                    ['Regime actionability', watchlist.regime_actionability],
                    ['Trend actionable', watchlist.trend_actionable],
                    ['Universe tier', watchlist.universe_tier],
                    ['Performance score', watchlist.performance_score],
                    ['Excess return 20D', watchlist.excess_return_20d],
                    ['Excess return 60D', watchlist.excess_return_60d],
                    ['Current price (₹)', watchlist.current_price_inr],
                    ['Prior 20D high (₹)', watchlist.prior_20d_high_inr],
                    ['Prior 60D high (₹)', watchlist.prior_60d_high_inr],
                    ['Range 20 (₹)', watchlist.range20_inr],
                    ['Range-bounded stop (₹)', watchlist.range_bounded_stop_inr],
                    ['Extension range units', watchlist.extension_range_units],
                    ['Close location value', watchlist.close_location_value],
                    ['Volume ratio 20D', watchlist.volume_ratio_20d],
                    ['Contraction ratio 5D', watchlist.contraction_ratio_5d],
                    ['Breakout horizons', watchlist.breakout_horizons],
                  ]}
                />
              </section>
            ) : null}
            {other ? (
              <section className="detail-section" data-testid="other-detail">
                <p className="eyebrow">Other evaluated stock</p>
                <h2>Not in the retained shortlist</h2>
                <p className="empty-note">
                  Only these retained screening fields are available. Full candidate summary,
                  safety gate and policy explanation ledgers are unavailable for this row; they
                  were not supplied as unavailable, zero or estimated values.
                </p>
                <DefinitionGrid
                  entries={[
                    ['Decision', other.decision],
                    ['Safety status', other.safety_status],
                    ['Failed rule', other.failed_rule],
                    ['Industry', other.industry],
                    ['Current price (₹)', other.current_price_inr],
                  ]}
                />
              </section>
            ) : null}
          </main>
          <ProvenancePanel session={session} />
        </div>
      </div>
    </>
  );
}
