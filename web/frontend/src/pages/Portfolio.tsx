import { usePage } from '@inertiajs/react';
import {
  IdentityRail,
  Missing,
  PageHead,
  StatusPill,
  WorkspaceMasthead,
} from '../components';
import {
  formatCount,
  formatInr,
  formatPercent,
  formatTimestampPair,
  valueTone,
  type BaseProps,
  type PortfolioResult,
} from '../lib';

type PortfolioProps = BaseProps & {
  portfolio: PortfolioResult;
};

function gateTone(status: string): string {
  if (status === 'VERIFIED') {
    return 'pass';
  }
  if (status === 'UNPROVEN') {
    return 'pending';
  }
  return 'fail';
}

function TimestampCell({ value }: { value: string | null | undefined }) {
  const pair = formatTimestampPair(value);
  if (!pair.ist) {
    return <Missing label="Timestamp unavailable" />;
  }
  return (
    <>
      <time dateTime={value ?? undefined} title={value ?? undefined}>
        {pair.ist}
      </time>
      {pair.utc ? (
        <span className="subline">
          <time dateTime={value ?? undefined} title={value ?? undefined}>
            {pair.utc}
          </time>
        </span>
      ) : null}
    </>
  );
}

function QuantityValue({
  quantity,
  status,
}: {
  quantity: number | null;
  status: string;
}) {
  if (quantity === null) {
    return (
      <span className="withheld-quantity">
        {status === 'WITHHELD' ? 'Withheld' : 'Unavailable'}
        <span className="subline">not zero-filled</span>
      </span>
    );
  }
  return <span>{formatCount(quantity) ?? quantity}</span>;
}

function MoneyValue({
  value,
  signed = false,
}: {
  value: number | null;
  signed?: boolean;
}) {
  if (value === null) {
    return <Missing label="Value unavailable" />;
  }
  const formatted = formatInr(value);
  if (formatted === null) {
    return <Missing label="Value unavailable" />;
  }
  const tone = valueTone(value);
  return (
    <span className={`metric-value metric-${tone}`}>
      {formatted}
      {signed ? (
        <span className="subline">
          {value > 0 ? 'Gain' : value < 0 ? 'Loss' : 'Flat'}
        </span>
      ) : null}
    </span>
  );
}

export default function Portfolio() {
  const { props } = usePage<PortfolioProps>();
  const { portfolio: result, ...base } = props;
  const portfolio = result.portfolio;

  return (
    <>
      <PageHead title="Portfolio" />
      <IdentityRail />
      <a className="skip-link" href="#portfolio-main">
        Skip to portfolio
      </a>
      <div className="desk-shell">
        <WorkspaceMasthead
          title="Portfolio"
          kicker="Read-only portfolio snapshot"
          active="portfolio"
          base={base}
          subtitle="Verified strategy holdings, distinct external/manual holdings, read-only commitments and GTTs, per-stock blockers and withheld quantities from one retained snapshot. No order submission, GTT edit or live broker call is available."
        />
        <main className="workspace-main" id="portfolio-main" tabIndex={-1}>
          {result.status !== 'AVAILABLE' || !portfolio ? (
            <section className="snapshot-state" aria-labelledby="portfolio-unavailable">
              <div className="group-heading">
                <div>
                  <h2 id="portfolio-unavailable">Portfolio snapshot unavailable</h2>
                  <p>
                    The retained portfolio snapshot could not be validated. No
                    holdings, quantities, commitments or blockers are displayed,
                    and no broker call was made.
                  </p>
                </div>
                <StatusPill tone="fail">UNAVAILABLE</StatusPill>
              </div>
              <p className="empty-note">
                Reason code:{' '}
                <code data-testid="portfolio-reason">
                  {result.reason ?? 'NO_RETAINED_PORTFOLIO'}
                </code>
              </p>
            </section>
          ) : (
            <>
              <div className="detail-topbar">
                <span className="subline data-provenance">
                  Read-only snapshot · {portfolio.classification} · as of{' '}
                  <TimestampCell value={portfolio.as_of} />
                </span>
                <a href="/api/portfolio" className="text-link">
                  Portfolio JSON
                </a>
              </div>

              {portfolio.classification === 'SANITIZED_SYNTHETIC_FIXTURE' ? (
                <p className="fixture-banner" role="note">
                  Sanitized synthetic fixture for interface verification — not live
                  private account data and not investment advice.
                </p>
              ) : null}

              <section
                className={`gate-banner gate-${gateTone(portfolio.evidence_gate.status)}`}
                aria-label="Phase 1 evidence gate"
              >
                <div className="group-heading">
                  <div>
                    <p className="eyebrow">Phase 1 (#561) evidence gate</p>
                    <h2>{portfolio.evidence_gate.label}</h2>
                    <p>
                      Reason <code>{portfolio.evidence_gate.reason_code}</code> ·
                      checked <TimestampCell value={portfolio.evidence_gate.checked_at} />
                    </p>
                  </div>
                  <StatusPill tone={gateTone(portfolio.evidence_gate.status)}>
                    {portfolio.evidence_gate.status}
                  </StatusPill>
                </div>
                {portfolio.evidence_gate.details.length > 0 ? (
                  <ul className="gate-details">
                    {portfolio.evidence_gate.details.map((detail) => (
                      <li key={detail}>{detail}</li>
                    ))}
                  </ul>
                ) : null}
              </section>

              <section className="workspace-summary-strip" aria-label="Portfolio summary">
                <div>
                  <span className="timestamp-label">Strategy holdings</span>
                  <strong>{portfolio.strategy_holdings.length}</strong>
                </div>
                <div>
                  <span className="timestamp-label">External holdings</span>
                  <strong>{portfolio.external_holdings.length}</strong>
                </div>
                <div>
                  <span className="timestamp-label">Open blockers</span>
                  <strong>{portfolio.stock_blockers.length}</strong>
                </div>
                <div>
                  <span className="timestamp-label">Withheld quantities</span>
                  <strong>{portfolio.withheld_quantities.length}</strong>
                </div>
              </section>

              <section className="shortlist-group" aria-label="Verified strategy holdings">
                <div className="group-heading">
                  <div>
                    <h2>Verified strategy holdings</h2>
                    <p>
                      Strategy-managed rows only. Withheld or unverified quantities
                      stay explicit and are never rendered as zero.
                    </p>
                  </div>
                  <span className="group-count">
                    {portfolio.strategy_holdings.length} rows
                  </span>
                </div>
                {portfolio.strategy_holdings.length === 0 ? (
                  <p className="empty-note">No strategy holdings retained in this snapshot.</p>
                ) : (
                  // oxlint-disable-next-line jsx-a11y/no-noninteractive-tabindex
                  <section className="table-scroll" aria-label="Verified strategy holdings table" tabIndex={0}>
                    <table className="shortlist-table portfolio-table">
                      <caption className="sr-only">Verified strategy holdings</caption>
                      <thead>
                        <tr>
                          <th scope="col">Symbol</th>
                          <th scope="col">Allocation</th>
                          <th scope="col">Gate</th>
                          <th scope="col" className="num">
                            Quantity
                          </th>
                          <th scope="col" className="num">
                            Avg cost (₹)
                          </th>
                          <th scope="col" className="num">
                            Market value (₹)
                          </th>
                          <th scope="col" className="num">
                            Unrealized P&amp;L (₹)
                          </th>
                          <th scope="col" className="num">
                            Weight
                          </th>
                          <th scope="col">Blockers</th>
                        </tr>
                      </thead>
                      <tbody>
                        {portfolio.strategy_holdings.map((holding) => (
                          <tr key={holding.symbol}>
                            <td>
                              <strong>{holding.symbol}</strong>
                              <span className="subline">{holding.isin}</span>
                            </td>
                            <td>{holding.allocation}</td>
                            <td>
                              <StatusPill tone={gateTone(holding.gate_status)}>
                                {holding.gate_status}
                              </StatusPill>
                            </td>
                            <td className="num">
                              <QuantityValue
                                quantity={holding.quantity}
                                status={holding.quantity_status}
                              />
                            </td>
                            <td className="num">
                              {holding.avg_cost_inr !== null ? (
                                <MoneyValue value={holding.avg_cost_inr} />
                              ) : (
                                <Missing label="Avg cost unavailable" />
                              )}
                            </td>
                            <td className="num">
                              {holding.market_value_inr !== null ? (
                                <MoneyValue value={holding.market_value_inr} />
                              ) : (
                                <Missing label="Market value unavailable" />
                              )}
                            </td>
                            <td className="num">
                              {holding.unrealized_pnl_inr !== null ? (
                                <MoneyValue
                                  value={holding.unrealized_pnl_inr}
                                  signed
                                />
                              ) : (
                                <Missing label="Unrealized P&L unavailable" />
                              )}
                            </td>
                            <td className="num">
                              {holding.weight_percent !== null ? (
                                formatPercent(holding.weight_percent)
                              ) : (
                                <Missing label="Weight unavailable" />
                              )}
                            </td>
                            <td>
                              {holding.blockers.length > 0 ? (
                                <span className="blocker-list">
                                  {holding.blockers.join(', ')}
                                </span>
                              ) : (
                                'None'
                              )}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </section>
                )}
              </section>

              <section className="shortlist-group" aria-label="External and manual holdings">
                <div className="group-heading">
                  <div>
                    <h2>External / manual holdings (distinct, read-only)</h2>
                    <p>
                      External holdings are retained separately from strategy
                      holdings and are never managed or modified by this app.
                    </p>
                  </div>
                  <span className="group-count">
                    {portfolio.external_holdings.length} lots
                  </span>
                </div>
                {portfolio.external_holdings.length === 0 ? (
                  <p className="empty-note">No external/manual holdings retained.</p>
                ) : (
                  // oxlint-disable-next-line jsx-a11y/no-noninteractive-tabindex
                  <section className="table-scroll" aria-label="External and manual holdings table" tabIndex={0}>
                    <table className="shortlist-table portfolio-table">
                      <caption className="sr-only">External and manual holdings</caption>
                      <thead>
                        <tr>
                          <th scope="col">Symbol / lot</th>
                          <th scope="col">Status</th>
                          <th scope="col" className="num">
                            Quantity
                          </th>
                          <th scope="col" className="num">
                            Avg cost (₹)
                          </th>
                          <th scope="col" className="num">
                            Market value (₹)
                          </th>
                          <th scope="col" className="num">
                            Unrealized P&amp;L (₹)
                          </th>
                          <th scope="col">Note</th>
                          <th scope="col">Blockers</th>
                        </tr>
                      </thead>
                      <tbody>
                        {portfolio.external_holdings.map((holding) => (
                          <tr key={`${holding.symbol}-${holding.lot_id}`}>
                            <td>
                              <strong>{holding.symbol}</strong>
                              <span className="subline">
                                {holding.lot_id} · {holding.managed_by}
                              </span>
                            </td>
                            <td>
                              <StatusPill tone="pending">
                                {holding.status}
                              </StatusPill>
                              <span className="subline">{holding.action}</span>
                            </td>
                            <td className="num">
                              <QuantityValue
                                quantity={holding.quantity}
                                status={holding.quantity_status}
                              />
                            </td>
                            <td className="num">
                              {holding.avg_cost_inr !== null ? (
                                <MoneyValue value={holding.avg_cost_inr} />
                              ) : (
                                <Missing label="Avg cost unavailable" />
                              )}
                            </td>
                            <td className="num">
                              {holding.market_value_inr !== null ? (
                                <MoneyValue value={holding.market_value_inr} />
                              ) : (
                                <Missing label="Market value unavailable" />
                              )}
                            </td>
                            <td className="num">
                              {holding.unrealized_pnl_inr !== null ? (
                                <MoneyValue
                                  value={holding.unrealized_pnl_inr}
                                  signed
                                />
                              ) : (
                                <Missing label="Unrealized P&L unavailable" />
                              )}
                            </td>
                            <td>{holding.note}</td>
                            <td>
                              {holding.blockers.length > 0
                                ? holding.blockers.join(', ')
                                : 'None'}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </section>
                )}
              </section>

              <section className="shortlist-group" aria-label="Commitments and GTTs">
                <div className="group-heading">
                  <div>
                    <h2>Commitments &amp; GTTs (read-only)</h2>
                    <p>
                      Display only. No order placement, GTT creation, modification or
                      cancellation control is exposed.
                    </p>
                  </div>
                  <span className="group-count">
                    {portfolio.commitments.length} entries
                  </span>
                </div>
                {portfolio.commitments.length === 0 ? (
                  <p className="empty-note">No commitments or GTT rules retained.</p>
                ) : (
                  // oxlint-disable-next-line jsx-a11y/no-noninteractive-tabindex
                  <section className="table-scroll" aria-label="Commitments and GTTs table" tabIndex={0}>
                    <table className="shortlist-table portfolio-table">
                      <caption className="sr-only">Read-only commitments and GTTs</caption>
                      <thead>
                        <tr>
                          <th scope="col">Kind / ref</th>
                          <th scope="col">Symbol</th>
                          <th scope="col">Side</th>
                          <th scope="col" className="num">
                            Quantity
                          </th>
                          <th scope="col">Status</th>
                          <th scope="col">Managed by</th>
                          <th scope="col">Note</th>
                        </tr>
                      </thead>
                      <tbody>
                        {portfolio.commitments.map((commitment) => (
                          <tr key={commitment.ref_id}>
                            <td>
                              <strong>{commitment.kind}</strong>
                              <span className="subline">{commitment.ref_id}</span>
                            </td>
                            <td>{commitment.symbol}</td>
                            <td>{commitment.side}</td>
                            <td className="num">
                              <QuantityValue
                                quantity={commitment.quantity}
                                status={commitment.quantity_status}
                              />
                            </td>
                            <td>
                              <StatusPill tone="pending">{commitment.status}</StatusPill>
                            </td>
                            <td>{commitment.managed_by}</td>
                            <td>{commitment.note}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </section>
                )}
              </section>

              <section className="workspace-split">
                <div className="shortlist-group" aria-label="Per-stock blockers">
                  <div className="group-heading">
                    <h2>Per-stock blockers</h2>
                    <span className="group-count">
                      {portfolio.stock_blockers.length} rows
                    </span>
                  </div>
                  {portfolio.stock_blockers.length === 0 ? (
                    <p className="empty-note">No per-stock blockers retained.</p>
                  ) : (
                    // oxlint-disable-next-line jsx-a11y/no-noninteractive-tabindex
                    <section className="table-scroll" aria-label="Per-stock blockers table" tabIndex={0}>
                      <table className="shortlist-table compact-table">
                        <thead>
                          <tr>
                            <th scope="col">Symbol</th>
                            <th scope="col">Severity</th>
                            <th scope="col">Reason</th>
                            <th scope="col">Detail</th>
                          </tr>
                        </thead>
                        <tbody>
                          {portfolio.stock_blockers.map((blocker) => (
                            <tr key={`${blocker.symbol}-${blocker.scope}-${blocker.reason_code}`}>
                              <td>
                                <strong>{blocker.symbol}</strong>
                                <span className="subline">{blocker.scope}</span>
                              </td>
                              <td>
                                <StatusPill
                                  tone={blocker.severity === 'BLOCKER' ? 'fail' : 'pending'}
                                >
                                  {blocker.severity}
                                </StatusPill>
                              </td>
                              <td>{blocker.reason_code}</td>
                              <td>{blocker.detail}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </section>
                  )}
                </div>
                <div className="shortlist-group" aria-label="Withheld quantities">
                  <div className="group-heading">
                    <h2>Withheld / unverified quantities</h2>
                    <span className="group-count">
                      {portfolio.withheld_quantities.length} rows
                    </span>
                  </div>
                  {portfolio.withheld_quantities.length === 0 ? (
                    <p className="empty-note">No withheld quantities retained.</p>
                  ) : (
                    // oxlint-disable-next-line jsx-a11y/no-noninteractive-tabindex
                    <section className="table-scroll" aria-label="Withheld quantities table" tabIndex={0}>
                      <table className="shortlist-table compact-table">
                        <thead>
                          <tr>
                            <th scope="col">Symbol</th>
                            <th scope="col">Scope</th>
                            <th scope="col">Reason</th>
                            <th scope="col">Quantity</th>
                          </tr>
                        </thead>
                        <tbody>
                          {portfolio.withheld_quantities.map((item) => (
                            <tr key={`${item.symbol}-${item.scope}-${item.reason_code}`}>
                              <td>{item.symbol}</td>
                              <td>{item.scope}</td>
                              <td>
                                {item.reason_code}
                                <span className="subline">{item.detail}</span>
                              </td>
                              <td>
                                <QuantityValue quantity={null} status="WITHHELD" />
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </section>
                  )}
                </div>
              </section>

              <p className="snapshot-note" role="note">
                {portfolio.disclosure}
              </p>
            </>
          )}
        </main>
      </div>
    </>
  );
}
