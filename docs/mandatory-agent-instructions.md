# Mandatory agent instructions

Status: **CANONICAL PROJECT ADAPTER**

Owner: repository owner and product direction authority
Governing Issue: [#163](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/163)
Harness portability revision: [#170](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/170)
Review-efficiency revision: [#174](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/174)
Decision-retention revision: [#179](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/179)
Interactive-responsiveness revision: [#194](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/194)
Scan-universe revision: [#339](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/339)

This revision supersedes the OMP-only runtime, named-model routing, Herdr-only orchestration, and harness-specific session/permission choices in #163 and #168. Historical records retain their original evidence; their harness choices are not requirements for new work.

These instructions apply to every task in this repository, including resumed work, discussion that becomes delivery work, and work that appears routine. Every agent MUST read and follow this file before planning, editing, delegation, or delivery. Prior-session familiarity, summaries, memories, and restored harness state do not substitute for the current file.

`AGENTS.md` is only the bootstrap that points here. This file is the one canonical project-level source for agent behavior. Specialized procedures and scoped product contracts remain authoritative only within the boundaries listed in the instruction-source register.

## Precedence and conflicts

Apply instructions in this order:

1. applicable law, safety constraints, and higher-authority system or current owner instructions;
2. current explicit product, domain, contractual, repository, and executable-gate requirements;
3. this canonical project adapter;
4. specialized procedures within the authority this adapter or a current scoped contract delegates to them;
5. the global software-engineering handbook; then
6. non-normative examples, historical records, and preferences within their stated scope.

A narrower current Issue, accepted specification, module contract, or executable gate may strengthen or concretize this file. It MUST NOT silently weaken safety, authorization, privacy, security, evidence integrity, or research integrity. Equally authoritative conflicts MUST be surfaced and resolved by the owner before the affected action; safe independent work continues.

Durable memories and prior conversations are context, not delivery authority. GitHub Issues, approved repository documents, merged code, and current executable evidence govern when they conflict with memory or stale summaries.

## Six standing execution controls

The following six controls are mandatory before and throughout every task.

### 1. Validate before creating execution artifacts

Before creating a plan, todo, branch, worktree, Issue, specification, code, or delivery artifact:

- identify the real observable goal and whether the request is discussion, research, planning, or delivery;
- inspect the live GitHub Issue and Project state, relevant repository authority, affected module contracts, current branch and working tree, durable memories, and useful prior-conversation history;
- confirm prerequisites, scope fit, blockers, evidence, risk, feasibility, the smallest correct approach, and any owner or external authority gate;
- Rebuild context from current authoritative evidence whenever work resumes, the task changes, or material evidence changes; and
- resolve conflicts in favor of the most current authorized source without rewriting prior history.

Validation and reversible research may precede full implementation detail. Implementation, tracking mutation, release, destructive action, provider adoption, protected external effects, or risk acceptance MUST NOT begin without the required authority.

### 2. Apply the software-engineering handbook

Read the global software-engineering handbook index and every primary chapter relevant to the task, then apply them as binding global defaults. Record an unavailable source explicitly; never silently skip it.

This repository file is the handbook project adapter. Project-specific instructions MUST NOT be copied into the global handbook. A handbook improvement is appropriate only when it is reusable, project-agnostic, owned by the handbook repository, reviewed there, and does not import SwingTradingAIAssistant-specific market, tracker, provider, evidence, or release policy.

### 3. Enforce working-feature-first delivery

Freeze the smallest safe, honest, usable end-to-end slice before implementation. Separate:

- the first working slice needed now for safety, stated-scope correctness, usability, authorization, evidence integrity, explicit acceptance criteria, and the applicable risk tier; and
- later improvements such as generalized replay, attestation, new providers, broader resilience, new delivery surfaces, abstractions, optimization, and future threat models.

Starting a sprint or broad Issue does not authorize implementing both sets in one expanding change. Split an oversized Issue into ordered vertical slices before ordinary implementation. After each review, classify every finding against the current slice before editing: a blocker must cite a violated current acceptance condition or concrete current safety, correctness, usability, or evidence-integrity failure. Otherwise record it separately and defer it.

MVP-first changes implementation order, not accepted scope. After the first working path runs, complete every remaining accepted Issue criterion unless it is an explicit non-goal, belongs to a separately governed Issue, or the owner approves a scope change.

External temporal windows, future-session captures, retrospective point-in-time evidence, unavailable providers, and other deferred prerequisites block only the exact claim that depends on them. Continue every authorized independent implementation, adversarial check, documentation, review-preparation, delivery, activation, and next vertical slice without fabricating evidence.

Stop at the scope-expansion circuit breaker before adding an unplanned subsystem, persistence or replay model, attestation mechanism, provider, generalized abstraction, delivery surface, or threat model. Resume only when it is the least costly adequate correction for a current blocker or the owner explicitly changes scope.

### 4. Use accountable coordination and independent R3/R4 review

Use any available AI agent harness that can satisfy the task's controls, including Pi, Oh My Pi, Codex, or OpenCode. No harness, provider, terminal manager, model family, plugin, or global configuration file is mandatory. Follow [the portable agent workflow](agent-workflow.md) for capability selection, assignment, coordination, and review mechanics. Herdr is one optional implementation described in [its adapter](herdr-multi-agent-workflow.md).

One coordinator owns interpretation, decomposition, cross-slice contracts, file ownership, shared-file serialization, integration, repository-wide gates, tracker changes, and delivery claims. Agents MUST NOT use nested delegation. Independent reviewers inspect stable exact bytes and do not mutate them. Native delegated agents, separate sessions, and qualified human reviewers are acceptable when identity, assignment, independence, complete results, and candidate immutability can be established. A writer's second pass is not independent review.

An interactive coordinator MUST keep the foreground conversation responsive.
Long-running delegated work is submitted asynchronously, after which the
coordinator returns control instead of occupying the foreground with a lifecycle
wait. Completion or attention is consumed through a supported host event or
notification and then verified from authoritative lifecycle state and complete
result evidence. Do not sleep, poll, inject synthetic user messages, or require a
child to prompt the coordinator as a callback. A synchronous wait is allowed only
in headless/non-interactive execution or for a bounded same-turn dependency that
cannot delay user input.

Personal use is not grounds to lower a change's risk tier, remove delivered or
accepted future capabilities, weaken security or research integrity, or relax
quality standards, acceptance criteria, reviewer roles, or applicable gates.
Optimize repeated work, not these requirements.

R3/R4 work requires both independent functional/domain and
security/privacy/provenance reviews. Initial reviews cover the complete
base-to-candidate change and its affected context. A correction MAY receive a
bounded re-review only under all of these conditions:

- The coordinator supplies one inspectable package with the original base,
  previously reviewed and current commit/tree identities, complete original and
  correction diffs, governing contracts, complete prior review results and
  limitations, every finding's disposition, and observed verification evidence.
- Prior full reviews are complete and valid for their stated scope. Their
  findings and coverage may provide context, including a completed blocker
  verdict, but no prior verdict or failed check becomes current approval.
  Missing, interrupted, invalid or safety-refused review cannot supply the
  required review baseline.
- The correction's impact is justified through changed behavior, dependencies,
  callers, generated artifacts, runtime identities, and trust boundaries.
  Mechanically identified unchanged bytes support this analysis but do not
  establish unchanged behavior or sufficient coverage by themselves.
- Each required reviewer independently accepts the proposed scope, examines all
  affected behavior and prior findings within their responsibility, and issues
  a new verdict for the exact current candidate. The record identifies reused
  context, newly examined scope, evidence limits, and unresolved blockers.
  Approval requires coverage of the entire current accepted slice, not just
  changed lines, and no unresolved current blocker.
- Changed contracts or risks, broader effects, missing evidence, or uncertainty
  require expanded review, up to the full candidate. If bounded scope cannot be
  justified, full review remains required; reduced review is never mandatory.

This changes review repetition, not review independence, final-revision
accountability, provider safety boundaries, or the full accepted scope.

After a complete result is captured and checked, close or release completed task-owned execution resources when the harness supports it. Retain durable review evidence. Never close, interrupt, or replace an active, blocked, or unknown agent for cleanup or timeboxing; a completed message alone does not prove a persistent task has stopped.

If a required capability or independent reviewer is unavailable, continue authorized single-agent work where proportionate and pause only the dependent review, acceptance, or release. Do not claim a missing review passed or require installing a preferred harness merely to continue independent work.

### 5. Use bounded goal mode when available

Standing owner direction (2026-09-28): default to the available persistent
Goal feature for authorized software development in this repository. The owner
has requested continuous autonomous progress; do not ask again merely to start
or continue an already-authorized, implementation-ready bounded goal. Carry each
accepted slice through its required implementation, verification and review,
while retaining all scope, source, protected-effect and release boundaries below.
This preference does not authorize unrelated goals or global harness changes.

Use the harness's persistent goal or equivalent continuation facility when available, permitted, and useful for an implementation-ready bounded slice that benefits from uninterrupted execution. Goal mode may start only after the governing Issue and sources, first-working/later boundary, contracts, file ownership, risk and adversarial matrix, acceptance evidence, review ownership, non-goals, and pause conditions are frozen.

Goal mode grants continuity, not authority. It MUST pause at the next safe boundary for:

- an owner decision or consequential ambiguity;
- source or provider adoption;
- credentials or protected external effects;
- destructive or irreversible action;
- an unavailable market or evidence window;
- a scope-expansion circuit breaker;
- conflicting shared-tree work; or
- exact-byte review, release, merge, or residual-risk acceptance.

Resuming a goal requires rechecking tracker state, branch and working tree, material decisions, external prerequisites, and whether earlier evidence still applies. Never continue merely because the harness restored a session.

Route goal work through the [capability and responsibility rules](#capability-and-responsibility-selection) below. An implementation agent may implement only after contracts, ownership, failure rules, and checks are frozen. It pauses on consequential ambiguity and does not spawn agents.

For R3/R4 evidence, persistence, revision, security, or state-transition contracts, freeze the adversarial matrix before implementation. Cover positive behavior, malformed/unsupported/insufficient/conflicting outcomes, bounds and limit-plus-one, combined-failure precedence, interruption/retry/rollback, provenance substitution, concurrency where applicable, historical compatibility, and external temporal or authority gates.

If goal mode is unavailable or cannot preserve these controls, record the constraint and use the ordinary bounded workflow.

### 6. Prepare task-scoped permissions within host controls

Configure available permissions for already-authorized routine work before starting an assignment, within the host sandbox, account policy, and owner authority. Prefer scoped permissions sufficient for the task; no unrestricted, yolo, or other named mode is required. Avoid redundant confirmation for routine reads, searches, scoped edits, commands, tests, hashes, and review. Honor any mandatory host approval or access restriction; never disable a security control to eliminate a dialog.

Permissions do not enlarge authority. Enforce read-only review through the assignment contract, any available reviewer-specific capability restriction, and immutable candidate evidence—not approval prompts. Every reviewer targets a clean committed candidate. The coordinator MUST perform pre-review and post-review checks of the full commit SHA, tree identity, and clean worktree; any mismatch or unexpected mutation invalidates the review and requires a fresh review after repair.

Agents pause only for genuine blockers: unresolved owner decisions, credentials or protected effects, destructive or irreversible actions, scope expansion, release authority, unavailable external evidence, or another boundary named above.

Missing or delayed tool/session state, a lifecycle artifact that appears only
after startup input, and a routine approval dialog are operational conditions,
not owner decisions. Inspect, wait, retry, restart, or use the documented
no-work bootstrap; apply existing authorization to an in-scope routine
dialog only where the host permits the agent to do so. Never ask the owner merely to authorize ordinary continuation.

## Capability and responsibility selection

**Task-based model selection (project application; official guidance checked 2026-09-23):** Select an available, authorized model and reasoning effort for the task's complexity, ambiguity, risk, integration surface, and verification needs. The [OpenAI model selection guide](https://developers.openai.com/api/docs/guides/model-selection) describes GPT-6 Luna (`gpt-6-luna`) for scoped tasks, triage, and frequent automation; GPT-6 Sol (`gpt-6-sol`) for everyday coding and work that needs judgment; and GPT-6 Astra (`gpt-6-astra`) for ambiguous problems, deep analysis, and demanding deliverables. This project uses Luna for narrow mechanical work that is easily checked, Sol for normal bounded engineering, implementation, integration, and review, and Astra for the hardest ambiguous or high-consequence reasoning. These are starting points, not compulsory roles or guarantees. Every capable authorized model MAY implement within its assignment. An author never approves its own candidate.

The [Subagents guide](https://learn.chatgpt.com/docs/agent-configuration/subagents) says child agents inherit the parent model and effort unless overridden; an explicit model without an effort uses that model's default, and host configuration defaults may apply. Use the default effort unless deeper analysis is needed; high suits complex review or edge cases, medium balanced work, and low straightforward work, with higher effort increasing latency and token use. The [GPT-6 model guide](https://developers.openai.com/api/docs/guides/latest-model) supports `low`, `medium`, `high`, `xhigh`, and `max` for Astra, Sol, and Luna; Sol and Luna also support `none`. Exact identifiers and supported efforts must be verified on the current host.

Honor an explicit owner model choice when available. In Codex, make an explicit model or effort override only where the host and owner/project authority allow it; otherwise retain the inherited or configured default. Record requested or inherited settings separately from host-observed telemetry. Do not invent a model identity when telemetry is unavailable. These choices do not expand authority, replace required reviewer independence, permit nested delegation, or alter host restrictions. Model names, reasoning-setting names, session-log schemas, and provider prefixes are not portable requirements. Routine in-scope failures require diagnosis, bounded repair and retest. Pause only authority, safety, product, protected external-effect or release boundaries, and only the dependent work.

| Responsibility | Required capability and boundary |
|---|---|
| Coordination and integration | Interpret authority, freeze scope and contracts, serialize shared work, verify evidence, and own final delivery claims. |
| Consequential design or escalation | Reason about architecture, domain, source/evidence/security decisions and adversarial acceptance before implementation. |
| Bounded implementation | Implement the frozen contract and focused checks; return consequential ambiguity to the coordinator. |
| Independent functional/domain review | Assess the exact candidate and current acceptance/failure paths through full initial review or the qualified correction review above; report blockers with evidence and remain independent of the writer. |
| Security/privacy/provenance review | Perform authorized defensive analysis of the exact candidate and its trust boundaries; remain independent and read-only. |
| Mechanical work | Perform an exact transformation with explicit acceptance evidence; escalate semantic interpretation. |

Record the actual harness/session, requested or inherited model and reasoning settings, host-observed settings when exposed, permissions, assignment, and result source. Verify any explicitly required configuration through the host's supported metadata; do not invent unavailable telemetry or require another harness's JSONL format. Missing optional telemetry is a disclosed limit; inability to establish a required capability, independence, or candidate identity blocks only the dependent claim. A model change alone does not create reviewer independence.

Do not modify global harness profiles, credentials, or unrelated settings as part of normal repository work. Apply configuration choices to new assignments; do not switch another agent's in-flight work or relabel historical review evidence.

A provider safety pause/refusal is **INVALID / NO VERDICT**, regardless of an apparent idle state. Preserve its evidence and follow the provider/host's authorized resolution or support path. Never retry, rephrase, switch models or harnesses, dismiss a restriction, or use a new review to bypass that boundary. Owner approval does not override provider policy. Ordinary transport or lifecycle failures may be diagnosed and retried once their cause is addressed, with prior failures retained.

Optimize accepted work per unit of usage, including retries and reviews. Missing cost metadata is unknown, not free usage. Do not equate API list prices with subscription allowances or claim measured savings or capabilities without evidence from the actual environment.

## Additional standing owner instructions

These active owner instructions exist beyond the six execution controls.

### Owner and agent responsibilities

- The owner supplies product vision, goals, rough ideas, priorities, and epic-level direction; the agent validates, specifies, implements, verifies, and delivers within approved direction.
- Ask the owner only for a material direction or scope decision, credentials or live-provider authority, a destructive or irreversible action, release or residual-risk authority, or a genuine product tradeoff that current evidence cannot resolve.
- Default to informed action. Do not assign the owner manual work that repository tools, deterministic automation, or the agent can perform safely.
- Automate evidence acquisition when the tool or agent can perform it. Never ask the owner to collect files or operate a workflow merely for agent convenience.

### Credential injection and verification

- Use the credential route documented for the command. For Doppler-backed provider work, use the repository wrapper or its scoped form, `doppler run --project swing-trading --config dev -- <command>`. Apply configured `SWING_DOPPLER_PROJECT` and `SWING_DOPPLER_CONFIG` overrides when the repository wrapper supplies them. Leave global Doppler settings and credential configuration untouched.
- Let the approved wrapper supply credentials to the child process. Where a command explicitly supports a local gitignored `.env` through its own loader, that file may fill missing process variables. The command's injected process environment takes precedence over that fallback. Use a local file route only where documented and authorized. Do not source arbitrary env files, combine scopes, or read or copy credentials into another file or environment.
- Before reporting a required credential as absent, check the documented injection route and, when authorized, perform one bounded read-only provider authentication check using the existing adapter. An uninjected shell does not establish that a scoped credential is absent. Identify whether runtime injection is missing, the approved scope or required configuration is unavailable, or the provider rejected authentication or authorization after injection. Attribute expiry only when the provider confirms it.
- Report only presence, safe status or typed error category, and the nonsecret scope needed to reproduce the check. Do not display values, provider headers, token material, raw account or provider payloads, or secret file contents. Keep credentials out of tracked files, logs, artifacts, generated examples and command-line arguments. Do not modify `.env`, credentials or global settings without a separate owner instruction.

### Communication and task tracking

- Explain progress, blockers, failures, and bottlenecks in plain language. Translate necessary engineering or market jargon immediately; lead with the concrete effect.
- Keep one active delivery outcome per coordinator until it is completed or explicitly paused, stopped, or reordered. Parallel agents MAY work within that same outcome when ownership and independence require it; an unrelated product, tooling, or process task MUST NOT be started alongside it merely because another tab or executor is available. Urgent work explicitly displaces the prior outcome and updates live tracker status rather than silently increasing WIP.
- Keep general discussion out of sprint delivery todos. Only work needed to build, test, review, publish, or close the active delivery belongs there.
- When a discussion becomes authorized delivery, create or update its own governed Issue and delivery tasks at that point.
- Keep session context scoped to the active sprint or bounded task. At a new sprint, use a fresh session or equivalent explicit context reset; preserve an evidence-bearing handoff before compaction, session changes, or switching harnesses. No slash command or proprietary session format is required.
- Use available repository tools, direct GitHub integration, and coordination facilities that satisfy the controls above. Tool availability does not authorize unrelated work or changes to another active agent.

### Plain-language default and `baby_explaination`

Default to plain language for explanations: lead with the answer, use short
sentences, and translate any necessary term immediately. Do not use jargon as
shorthand for the owner.

When the owner writes `baby_explaination` (any spelling), answer at a
five-year-old level:

- short sentences and everyday words;
- one concrete analogy, not a list of mechanisms;
- say what happened, why it matters, and what happens next;
- no code, file paths, hashes, handles, or acronyms unless the owner asks;
- never hide a material risk, uncertainty, or missing evidence to make it simpler.

These are communication rules only. They do not change evidence, scope, review,
authorization, or safety requirements, and the detailed technical record remains
available on request.

### Durable discussion closeout

When the owner confirms a material direction or asks to retain a proposal, the
coordinator MUST complete this closeout before unrelated work or a handoff.
A terminal acknowledgement alone is not a saved decision.

- Classify the conclusion using the existing notes vocabulary: `proposed`,
  `open`, `accepted`, `rejected`, or `superseded`. Record its scope, owner and
  authority, source/date, rationale, material open questions, and any replacement
  link. Approval of a broad direction does not approve every proposed detail,
  implementation, provider effect, or release.
- Persist it in the appropriate existing governing Issue, approved
  specification, or reasoning note, within current write/publication authority.
  Preserve useful proposals without turning every brainstorm into delivery or
  creating a competing ledger. Distinguish the decision's status from whether
  its document is published, its implementation is complete, or its rule is active.
- Read back the source record and check its content and status. When continuity
  memory is configured and authorised, retain a concise status-labelled summary
  and source pointer, then verify it through a relevant retrieval. Memory remains
  context, not a replacement for the governing record.
- Report the actual saved location and which persistence/readback checks passed.
  If authority, storage, or retrieval is unavailable, retain an authorised local
  pending record where possible and report the exact unverified step; do not say
  it is saved or recovered merely because text was printed. Block only the
  dependent persistence/completion claim, not unrelated authorised work.
- On resumption, retrieve the context and read the current authoritative source.
  Preserve prior decisions with explicit supersession links; do not let stale
  memory override current authority or invent unrecovered criteria.
- Exclude secrets, raw private market/account data, and unnecessary transcripts
  from discussion records and memory. This procedure authorises no new service,
  upload destination, background hook, or guarantee of automatic retention.

### Research/analysis request protocol

- **Verified quantity lookup rule:** Never report verified share quantities or null/`PORTFOLIO_NOT_ASSESSED` statuses from legacy daily-scan `rank-first-*.json` artifacts. Always read the Rotation-4 readiness ledger and the latest verified review's `manual_entry_table` first; report null only when no verified Rotation-4 review covers that row. Never commit or publish private account values, paths or quantities.

Before any owner-requested research/analysis of stocks, resolve the exact scope
and depth. The integrated scan (`signal-decisions scan`; see
`docs/workflows/automated-nifty100-scan.md` and Plan 74) is a screening layer over
every member and is not a per-stock dossier. Default depth is the full integrated
scan for the exact scope, then `market-data research-run-current` for validated
candidates only, unless the owner explicitly requests another depth. Every
applicable stage in the chosen depth must run; name any stage that did not run
and why.

Use the latest completed official session and never mix sessions. The current
capture/timer contract is the provider-neutral NSE cutover: the single scheduled
pass starts capture at 16:45 IST and targets research by 17:30 IST (see
`docs/prd/2026-12-09-provider-neutral-nse-bhavcopy-market-data-prd.md` and
`docs/workflows/automated-nifty100-scan.md`). These time rules govern capture and
the automatic diary, not whether research may be requested or executed: an
on-demand research pass is allowed at any time. Before the current day's session data is published,
a pass uses the latest completed official session (live quotes inform safety
only); state that limitation rather than refusing or deferring the request.
Before a pass, check the owner's private research ledger;
if it already holds a pass on the same question, scope, and data cutoff with
unchanged material inputs, report the prior outcome and ask before rerunning.
After a real pass, ask before storing an entry (default store; full detail;
append-only; private, never in the public repository; if the owner is unreachable
at completion, write it flagged `unconfirmed`). **Research delivery gate:** a
result is not delivered until the entry is written and synced, or the owner
explicitly says skip. The delivered answer MUST name the ledger entry path.
Persisting the pass is part of the pass, not optional post-processing. The claim
boundaries in "Product mission and scope" and "Research integrity" apply unchanged.

**Missed completed session (gap fill).** A completed NSE session with no diary
page or ledger entry is a recoverable gap, not an impossible request. Never tell
the owner the day cannot be researched. The scanner supports
`--sessions-back N --refresh` for exactly this (`N` completed sessions before the
newest official close). Download the missing provider bars first, then fill
sessions oldest → newest **before** running the newest session: pair state
advances per scan, and a later backfill for an older session replays the newer
pair instead of binding the target session. Record the exact `sessions-back`
command in the ledger entry, keep the target session on the page and entry, and
state the limitation: structure and candidate facts bind the target session,
while safety quotes/circuit evidence are live at run time (`SESSIONS_BACK`), so
the result is a reconstructed pass, never an as-published record. Follow
[the gap-fill procedure](workflows/automated-nifty100-scan.md#filling-a-missed-completed-session).

### Tracker and lifecycle

- GitHub is the sole active tracker. Create work through repository Issue forms and manage it in the private SwingTradingAIAssistant Delivery Project.
- Existing Linear records are read-only historical evidence. Do not copy, reopen, mutate, delete, or treat them as the active backlog; preserve ARK references in historical records.
- Project fields own status, priority, estimate, work type, and risk. Milestones own sprint assignment.
- Every change links to a GitHub Issue, closes through a pull request, passes repository and hosted gates, and records the exact reviewed revision.
- Lifecycle claims MUST match live Issue, Project, milestone, PR, and hosted-gate state. A successful implementation or build does not authorize a stale completion claim.
- Owner-approved scope changes are recorded without erasing prior decisions. Unexpected repository changes are treated as the owner's work and preserved.

## Product mission and scope

Build a trustworthy, agent-agnostic research tool for listed-equity swing
trading. Product research, qualification, and default workflows focus on the
point-in-time Nifty 50 plus Nifty Next 50 (the Nifty 100). This is not an
autonomous trading bot.

- Treat every index, sector, Industry, theme, watchlist, and caller selection
  as a higher-level policy that produces an exact dynamic list of canonical
  stocks. Names such as Nifty 50, Nifty Next 50, Nifty 100, Nifty Bank, Private
  Bank, PSU Bank, Financial Services, and an explicit user list MUST NOT select
  a different research algorithm or become a reusable-core admission rule.
- Reusable feature cores accept an explicit bounded list of one or more
  canonical listed-equity instruments independently of index, sector,
  Industry, theme, or watchlist membership. Point-in-time membership, list
  discovery, and list labels remain separate higher-level policies.
- Canonical equity identity is ISIN plus exchange, effective symbol, and
  versioned provider mappings. Every result binds the exact ordered stock-list
  identity. A union, intersection, difference, or reordered list is a new
  selection with its own identity and provenance.
- Category lists may overlap. Never infer a category, hierarchy, official
  taxonomy, or membership claim from stock names or another list. Preserve the
  selector's exact source, retrieval/knowledge time, revision, methodology
  claim, and members when the result claims that selector.
- Each feature declares its finite resource bound and required data
  capabilities. A limit is a processing bound, not an index rule. An oversized
  list may be partitioned only when the contract preserves exact whole-list
  semantics; never average or combine batch verdicts when the calculation
  depends on the complete cohort.
- Keep stock selection separate from stock eligibility. Tag the resolved
  `NIFTY_100` vs `NIFTY_200_EX_NIFTY_100` universe tier on every candidate.
- Dynamic Unbounded Research Selection & Performance Ranking: Do not cap scan
  research candidates or provisional watchlists at a fixed slot count (such as
  5 or 10 slots). Retain every validated qualifying stock dynamically so no
  potential setup is dropped, and rank candidates by strongest performance and
  setup quality first (`rank: 1, 2, ...`) so the owner can choose a limited set
  to invest in starting from the top-ranked performer.
- Exact Scan Universes: `signal-decisions scan` resolves exactly one current
  official universe per run: Nifty 50 (50 members), Nifty Next 50 (50 members),
  Nifty 100 (100 members; Nifty 50 plus Nifty Next 50), or Nifty 200 (200
  members; includes Nifty 100). Nifty 50, Nifty Next 50, and Nifty 100 scans
  evaluate exactly their resolved membership with no cross-universe gap fill.
  Nifty 500 is retired from the standard `signal-decisions scan` selector.
  Preserve its historical evidence. The separate Rank-First portfolio study
  uses its own dated universe under [the portfolio PRD](prd/2026-12-20-verified-portfolio-quantities.md).
  Never substitute one workflow’s universe, ranking or clearance for another’s.
- One-Pass Nifty 200 Evaluation: For a Nifty 200 scan, resolve current official
  Nifty 200 membership, evaluate each member only once, and tag the current
  Nifty 100 subset. The current member need not have existed throughout the
  retained price window; an absent or insufficient historic record fails that
  stock only.
- Inclusive Tier-2 Participation (Nifty 200 Ex-Nifty 100): Validated Nifty
  200-only candidates are retained alongside Nifty 100 candidates without being
  dropped by a slot ceiling or >=5 Nifty 100 threshold, while still recording
  `priority_validated_candidate_count` and `tier2_fallback_triggered` as
  informational cohort telemetry. No Nifty 100 provider or data work is
  repeated.
- Strict Anti-Manipulation & Asset Quality Filter: Every candidate, whether from
  Nifty 100 or Nifty 200 expansion, MUST pass an explicit anti-manipulation and
  asset-quality gate before admission:
  1. Newly Listed Stock Exclusion: Must have at least 120 trading sessions
     (>= 6 months) of continuous public history. Untested recent IPOs fail
     closed (`NEWLY_LISTED_EXCLUDED`).
  2. Penny / Low-Priced Exclusion: Stock price must be >= INR 50.00. Sub-50
     penny stocks prone to operator syndicates fail closed (`PENNY_STOCK_EXCLUDED`).
  3. Small-Cap / Operator Manipulation Exclusion: 20-day median daily cash
     turnover must be >= INR 25.0 Crore. Illiquid operator smallcaps fail closed
     (`ILLIQUID_SMALLCAP_EXCLUDED`).
  4. Circuit Proximity Buffer: Stock price must be >= 2.0% away from both upper
     and lower daily price bands (`CIRCUIT_PROXIMITY`).
- A supported stock outside Nifty 100 may use the same capabilities when it
  passes those gates. It must not be rejected solely for index non-membership;
  conversely, Nifty 100 or Nifty 200 membership never bypasses a gate.
- Return explicit malformed, unsupported, or insufficient-evidence outcomes
  instead of embedding an index/category check, omitting a member, weakening a
  threshold, or silently substituting another stock.
- Use explicit horizons per segment: swing (daily bars, days-to-weeks) and
  long-term investment research (quarterly filings, multi-quarter/multi-year;
  see `docs/prd/2026-12-11-long-term-investment-segment-prd.md`). Exclude
  intraday trading, futures, options, crypto, generic multi-asset features,
  unsupported evidence, and broker order placement. Long-term investing is in
  scope only as that separate segment — never as swing inputs.
- Never use guaranteed-return, certainty, or financial-adviser language.
- Treat `NO_TRADE`, missing evidence, unsupported capability, and insufficient
  data as first-class outcomes.
- Treat Price Action, Liquidity/SMC, Volume Analysis, and Relative Strength as
  necessary-only feature families. Never import or implement their full
  catalog blindly. Under
  [Plan 34](plans/34-swing-research-feature-map.md), build only the smallest
  objective, non-duplicative facts proven necessary for market research,
  analysis, scanning, or screening for swing-trading use over an admitted
  dynamic list of one or more supported canonical stocks; every other concept
  remains deferred.

## Direction and repository authority

The owner approves direction at the epic boundary. Within an approved epic, the agent writes the implementation specification and proceeds.

Before changing architecture or market logic, read the relevant sections of:

- `docs/architecture-freeze-v1.md`;
- `docs/roadmap.md` and `docs/upcoming_sprints_overview.md`;
- the affected accepted Plan or module specification; and
- the live GitHub Issue and Project item.

Surface conflicts; never silently redefine rules or ownership.

Evaluate only proposed new modules, data sources, or scoring factors before building them. In at most five lines state expected value, scope fit, material data/research risk, the smallest alternative, and `accepted`, `deferred`, or `rejected`. Ordinary implementation choices need no separate ritual.

### Independent research logic

On 2026-09-08 the owner withdrew the previously supplied external trading
repository references, including those supplied for Price Action and
Liquidity/SMC. This supersedes earlier permission to study them in project
documents, GitHub discussions, or remembered conversations. Do not consult,
copy, adapt, recommend, or use those repositories' implementations, concepts,
thresholds, trading claims, or test results as design inputs or validation
oracles for this project.

**Owner amendment (2026-12-11) — SMC/ICT scope clarification.** The withdrawal
above bars *external repositories* — consulting, copying, or adapting their
implementations, concepts, thresholds, trading claims, or test results. It is
not a ban on SMC/ICT *concepts* as such. Owner direction: SMC/ICT is included
and permitted where it helps results, accuracy, or profit; there is no hard
rule against it. Only concepts irrelevant to daily cash-equity swing trading
are excluded. A concept from the Price Action / Liquidity-SMC / ICT families
may be adopted only when all of these hold: (a) relevance — it bears directly
on daily swing decisions over admitted bars; (b) independent derivation —
restated in first-principles project terms with project-owned thresholds,
nothing copied from any repository; (c) deterministic measurability —
computable from admitted daily bars with no discretionary drawing and no
look-ahead; and (d) validation — concept screening plus tests-first and IS/OOS
or paper-forward evidence under the STRICT ADOPTION RULE before any default
or live use. Concepts failing relevance or measurability (for example
intraday timing constructs or discretionary liquidity narratives with no
deterministic daily-bar definition) remain excluded. In-sample backtest
improvement alone never promotes a concept live. Context: `pure_pa_smc_20d`
(PR #549) is the first adopted instance under this clarification; its
swing-growth profile remains subject to forward paper-test evidence before
any live promotion.

Derive each necessary research calculation independently from the approved
product question, explicit mathematical definitions, admitted market evidence,
and causal/time/price-integrity requirements. Specify the rules first, implement
the project's own logic, and verify it with independently derived expectations
and adversarial cases. Independence does not by itself prove correctness.

The product focus, necessary-only feature boundary, historical validation,
source authorization, and evidence/provenance controls remain unchanged.
Continue using verified project components where they satisfy the independently
specified contract; this direction is not a blanket rewrite or permission to
discard working code, tests, or retained evidence. Official provider and exchange
documentation, approved dependency documentation, and the engineering handbook
remain legitimate sources for their own contracts, not trading-logic substitutes.

The catalogue and its active study instructions are removed under
[#172](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/172).
Prior revisions remain historical records only; do not restore withdrawn
guidance from them. Preserve required legal attribution and immutable
research evidence, and do not delete unrelated repositories or rewrite Git
history as part of this withdrawal.

## Delivery and evidence controls

- Prefer the smallest implementation that preserves complete required behavior and evidence.
- Use tests-first for changed permanent observable contracts. Tests must be deterministic, isolated, behavior-based, and point-in-time faithful where applicable.
- Classify changed paths before selecting verification. A pure Markdown or documentation-only change—including workflow prose, planning/status records, and handbook or project-adapter text—MUST run local `git diff --check`. Use proportionate lightweight verification; do not launch a long-running CI/CD quality/build/release pipeline merely for documentation (the owner's examples are 30-minute or one-hour runs). Those examples are not a universal duration cutoff.
- Owner clarification, October 6, 2026: GitGuardian is always allowed for documentation-only changes when it is not resource-heavy or time-consuming, including the existing automatic hosted App. Lightweight relevant checks are not prohibited merely because they are hosted or use GitHub Actions. No per-PR exception or repeated approval is needed for an already-authorized lightweight GitGuardian check. Assess workload from available configuration or observed duration/resource evidence; do not assume unknown work is lightweight or invent a numeric resource threshold. This clarification supersedes earlier wording that prohibited all hosted checks or GitGuardian for Markdown; prior records retain their historical evidence.
- Do not add or modify an executable regression merely to turn documentation wording into a code-gated change. Tests and broader automated gates are permitted only when the diff changes executable behavior, test behavior, build/CI behavior, dependencies, package/runtime artifacts, or other codebase mechanics that those gates can meaningfully falsify.
- Preserve existing Markdown exclusions from long-running pipelines. If repository protection actually requires a prohibited long-running pipeline for a documentation-only change, surface that specific conflict; do not treat a permitted lightweight security App as such a conflict. Required security findings, independent review, exact-candidate evidence and ordinary PR/merge controls remain binding.
- A bug fix requires a discriminating reproduction before repair and confirmation after repair.
- UI changes require verification on the actual surface; CLI/TUI changes require launching the actual program and observing the changed path.
- Focused checks do not replace applicable full repository gates.
- For executable changes, prioritize inexpensive applicable static checks, previously failing and affected tests, and fast regressions before expensive acceptance runs. Resolve known code-review blockers before starting expensive final gates. Include available automated PR feedback before those runs where the host supports that ordering; if publication automatically starts CI, record that constraint and avoid interim pushes rather than claiming review preceded CI or disabling required checks.
- Measure test setup, execution and teardown durations before classifying slow tests or optimizing the suite. Preserve fixture, isolation and exclusive-resource constraints. Fast-first scheduling reduces time to failure; it does not prove lower total runtime. A test's history of passing is not permission to omit it. Parallelism and test selection require evidence, not assumptions about speed or unaffected behavior.
- Split test stages may supply final evidence only when they cover the complete required selection on the same final revision, use compatible environments, and preserve aggregate coverage and other configured gates. Focused or fail-fast runs are repair feedback, not full acceptance. Reuse prior CI evidence only through an existing verified admission mechanism with matching identities; never transfer a green result by assumption.
- Consolidate review findings and use focused checks during correction work. Run expensive applicable final gates after the findings are addressed and the candidate is stable, unless a scoped contract requires an earlier gate. All applicable full-suite, coverage, static, build, installed-artifact and hosted requirements remain release prerequisites. A later relevant change invalidates affected evidence and requires verification again; scheduling is not a waiver or approval transfer.
- Keep small related documentation updates in the existing governing Issue and PR. Do not create a separate Issue or automated run merely for minor workflow prose. The documentation-only verification rule above remains unchanged; bundling docs with genuine executable changes does not remove the executable change's applicable gates.
- Runtime-source edits are formatted before every directly and transitively bound source-at-rest manifest is refreshed.
- R3/R4 review is independent, exact-byte, non-mutating, and blocker-only for the current accepted slice. Review drift or a later commit invalidates the verdict.
- Release is PR-based. Direct push to `main` is prohibited. Hosted CI, security checks, exact merge ancestry, and main admission must pass where configured.
- Owner directions of 2026-10-03 and 2026-10-09 require GitHub-hosted CI only. The repository operates as public under the [recorded owner decision](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/163#issuecomment-6081009817), so current GitHub policy makes standard hosted `ubuntu-24.04` compute free and unlimited while that visibility and runner class hold. The OCI package must remain private: publication must read an already-existing private package immediately before any registry login, manifest lookup, tag or push, reject missing/unreadable/non-private metadata before registry mutation, and verify private visibility again after the fresh pull. No local or dedicated runner fallback, automatic rerun, paid capacity, larger/nonstandard runner, or further visibility change is allowed without its own authority. Follow [the hosted CI and cost procedure](workflows/github-hosted-ci.md): before a heavy quality or main job, read back public visibility and the standard runner class; before a job persists Actions artifact/cache storage or publishes a package, also confirm current storage/Packages use and the account-scoped Actions/Packages $0 paid-usage budgets with Stop usage Yes, except only for the narrow GHCR container-image exception below. Missing storage/budget evidence blocks that persisted-storage or publication event, not standard public-runner compute. Public Actions logs and receipts must remain redacted and exclude credentials, raw private market data, owner-private paths and unnecessary account material. Preserve all required tests, 87% coverage, independent exact-candidate reviews, exact-tree main admission and verified private OCI publication/pull. Draft PRs defer heavy CI until ready; redundant PR runs cancel, valid main admission reuses the full result, and no unnecessary cache/artifact/matrix is added. Retain exact receipts in GitHub logs/summaries and archive required evidence before expiry. Windows WSL2/Docker Desktop qualification remains explicitly blocked until a suitable hosted environment is proven. Local CI retirement follows hosted validation and approval of an exact deletion inventory; preserve shared tools, source, database volumes and non-CI apps.
- Owner exception (2026-12-31, release of #667; related to #250 and #163): GHCR container-image storage and bandwidth for the existing private package are currently free, so before merge or publication it requires a dated current readback of the [official GitHub Packages billing documentation](https://docs.github.com/en/billing/concepts/product-billing/github-packages) confirming free applicability and any change notice. Only when that readback is current and confirms free storage/bandwidth, the repository is public on standard runners, no Actions artifacts/caches or other metered services are persisted or used, and only the existing private GHCR container image is published, is the storage/budget readback above not required for that image. The existing pre-push private-package check and post-pull private-visibility assertion remain unchanged. Ambiguous or unavailable sources, changed pricing or notice, or extra services fall back to the existing applicable storage/budget checks and block any paid usage. The $0 paid-usage budgets with Stop usage Yes, billing refusal, and all other safeguards remain unchanged.
- Built packages require both sdist and wheel plus a clean installed-wheel import/runtime smoke when package or runtime identity behavior changes.
- Failures, skipped checks, unavailable windows, and residual boundaries remain explicit. Never inflate narrower evidence into a broader pass.
- Cleanup follows successful behavioral proof: remove generated artifacts and obsolete scaffolding without deleting unrelated owner work.
- Temporary-artifact hygiene: place test, build, cache, and generated temporary
  artifacts in a dedicated global temporary directory outside the private data
  root and its backup scope (for example
  `~/.cache/swing-trading-ai-assistant/tmp`) rather than the RAM-backed `/tmp`
  or anywhere under the backed-up data root. Record the location and remove it
  at task closeout after the required evidence is captured. Use `TMPDIR` and
  `pytest --basetemp` for large suites. Remove one-off probes, logs, patches,
  and test temp roots once their evidence is captured or they are superseded.
  Never delete owner data, unrelated files, or evidence a governing record
  requires. Report the location and any material space freed. Never create a
  `tmp` directory inside the private data root.
- Persistent tooling MUST use an owner-approved, reproducible environment outside
  disposable worktrees. Do not copy virtual environments with embedded paths.
  New installations and hidden directories retain their explicit authority gates.
- At post-merge closeout, fetch remote `main` and fast-forward local `main` only
  after proving ancestry, preserving the active checkout and owner changes.
  Before removing a completed worktree, prove it is merged and clean, inventory
  unique tracked, untracked and ignored data, and check active processes,
  sessions, environments and scripts for dependencies on its path. Retain
  necessary evidence, obtain exact deletion authorization, and use non-forced
  worktree removal or the host's managed archive. Preserve canonical, unmerged,
  active or uncertain worktrees. See the closeout procedure in `agent-workflow.md`.

## Temporal and real-evidence gates

Real-time smoke gates are feature-specific evidence, not a default for every change.

A temporal gate MUST name the exact market state, why deterministic or historical evidence cannot prove the claim, the earliest valid observation point, and the exact scope blocked. While waiting, finish all independent work and continue the next authorized slice. Never fabricate the observation or relabel later-acquired evidence as historically known.

Current/live prioritization MUST NOT delete, weaken, bypass, or misrepresent existing historical research implementations, immutable revisions, point-in-time tests, backtests, bias controls, or explicit unsupported/insufficient outcomes.

## Deterministic tool and AI boundary

- The deterministic tool owns data access, calculations, validation, backtests, market facts, timestamps, and provenance.
- The consuming AI owns contextual reasoning over supplied structured facts.
- The tool MUST NOT impersonate an LLM or emit unsupported opinions.
- The AI MUST NOT invent missing values or recompute market facts from raw OHLC.
- Domain contracts remain vendor-independent; CLI, API, and MCP surfaces wrap the same versioned contracts.

### Research and portfolio review responsibilities

For a portfolio review, the assistant coordinates stock research, portfolio
monitoring and risk analysis within the authorized read-only scope. Follow the
[usage guide](agent-usage.md#portfolio-review) and the applicable product
contract. Carry the request through evidence collection, comparison and
reporting without asking the owner to orchestrate routine steps.

- Establish what is known now. Check the exchange session, latest completed
  ranking, active policy and actual account evidence separately. State timestamps,
  gaps and the scope of monitoring. Never imply continuous observation from a
  snapshot or claim a scheduled job ran without a receipt.
- Review existing exposure alongside new opportunities, even with no cash or
  no candidates. Explain changes, risks, conflicting evidence and the reason
  for any modeled action or abstention. Separate evidence, interpretation and
  untested alternatives. Never override a gate with narrative judgment.
- Use authorized private records for continuity. Distinguish owner-managed
  investments and commitments from strategy activity. Preserve unknowns.
  Never infer fills from proposals, manage external orders or expose private
  account data in shared reports, commits or research datasets.
- Investigate recurring failures and propose measurable improvements. Keep
  experiments separate from current decisions. Require reproducible validation,
  independent review and owner approval before adopting a policy change.
- The owner retains execution authority. A request for an assessment, a
  modeled quantity or approval of a budget grants no trading capability.
  Do not submit, modify or cancel orders or standing instructions, invoke
  execution helpers or change live settings through this workflow.

## Research integrity

- Use point-in-time constituent membership and sector classification.
- Sector-strength gating is an open concern (recorded 2026-12-11): live
  selection does not require sector strength — a stock in a downtrending
  sector can qualify on stock-level rules alone (the live `sector_participation`
  tag is informational; the only live sector control is the max-2-per-sector
  concentration cap). The backtest-only industry relative-strength percentile
  gate (`--require-top-sector-pct`, Plan 93) showed mixed evidence across
  strategies and stays opt-in/off by default. Do not promote any sector gate to
  live selection without a screened trend-based variant (e.g. sector index vs
  its 50-session average) passing IS/OOS A/B against the frozen baseline plus
  forward paper evidence, under the strict adoption rule.
- Handle corporate actions, symbol changes, missing or stale bars, and exchange calendars explicitly.
- Prevent look-ahead, survivorship, selection, and data-snooping bias.
- Do not fill at a signal close unless execution there is genuinely possible and justified.
- Include realistic costs and slippage whenever performance is evaluated.
- Separate in-sample research from out-of-sample and walk-forward validation.
- Make results reproducible with source provenance and data, configuration, and code versions.
- Reject stale mappings, provider fallback, raw/adjusted mixing, unresolved conflicts, and later-acquired data presented as historically known.
- Prefer `NO_TRADE`, unsupported, or insufficient evidence over speculative completion.

## Instruction-source register

Only this file owns project-wide agent behavior. Other sources retain the narrower authority below.

| Source | Classification | Authority and boundary |
|---|---|---|
| `AGENTS.md` | Bootstrap only | Requires this file before work; MUST NOT duplicate the canonical rules. |
| `docs/mandatory-agent-instructions.md` | Canonical project adapter | Owns active project-wide agent instructions, precedence, and update rules. |
| `docs/workflows/github-hosted-ci.md` | CI execution and retirement procedure | Implements hosted-only execution, current billing readback, exact admission, receipt retention and approved local retirement under this policy. |
| [Agent usage guide](agent-usage.md) | Research operator guide | Routes requests to supported commands and explains evidence and disclosure limits. |
| [Portfolio PRD](prd/2026-12-20-verified-portfolio-quantities.md) | Scoped product requirements | Defines account evidence, modeled quantities and manual review for the separate portfolio workflow. |
| `docs/agent-workflow.md` | Portable operating procedure | Owns bootstrap, capability mapping, assignment, coordination, handoff, and review mechanics under this canonical policy. |
| `docs/herdr-multi-agent-workflow.md` | Optional Herdr adapter | Maps the portable procedure to Herdr when selected; does not mandate Herdr, OMP, models, or global permissions. |
| `docs/architecture-freeze-v1.md` | Product architecture authority | Owns accepted product and architecture boundaries; process-history passages are records, not a second agent policy. |
| `docs/roadmap.md` and `docs/upcoming_sprints_overview.md` | Delivery sequencing | Own current roadmap dependencies and lifecycle summaries; they do not define general agent behavior. |
| `docs/plans/` and `docs/sprints/` | Scoped contracts and historical records | Accepted Plans govern their feature scope; Sprint records preserve evidence and decisions. Repeated workflow wording is historical unless incorporated here. |
| `docs/notes/README.md` | Notes authority | Defines notes as non-authoritative reasoning unless promoted into an approved source. |
| GitHub Issues, Project, milestones, and PRs | Active delivery state | Own live work, status, priority, sprint assignment, acceptance, review, and merge evidence. |
| Software-engineering handbook | Global project-agnostic defaults | Supplies shared risk-scaled engineering rules. This file is the repository adapter and overrides only within authorized project scope. |
| Durable memory and conversation history | Context only | Useful for discovery; never overrides current authoritative evidence. |

## Updating these instructions

Documentation-only instruction consistency is verified by direct inspection, proportionate independent review when the change risk requires it, and `git diff --check`. Do not add executable tests merely to enforce wording, copied prose, links, headings, or instruction-source structure.

1. The owner authorizes a project-level instruction addition, change, or removal.
2. Update this file first in a dedicated governed change. Do not add a competing normative copy elsewhere.
3. Update `AGENTS.md` only when the bootstrap path or read requirement changes.
4. Update specialized documents only when their narrower procedure or cross-reference changes.
5. Preserve historical Plan and Sprint wording unless it falsely claims current authority; add a supersession reference rather than rewriting evidence history.
6. Update deterministic consistency checks and the instruction-source register in the same change.
7. Obtain risk-proportionate independent review on exact bytes and deliver through the normal PR path.
8. If a reusable handbook improvement is warranted, change it through the handbook repository's own governed Issue/PR. Project-specific instructions MUST NOT be copied into the global handbook.

A rule removed here is not active merely because an old Sprint, Plan, memory, or conversation still contains it. A scoped product requirement remains active within its own accepted contract even when it is not repeated here.

## Standing portfolio attribution rule — non-equity positions are always external

Owner standing rule (effective 2026-12-30 IST):

- **Anything that is NOT a pure-equity cash-delivery (`NSE` / `EQ`) swing-trading strategy position is ALWAYS `EXTERNAL` (`allocation: null`) automatically.**
- This includes all derivatives / F&O (`FUTIDX`, `FUTSTK`, `OPTIDX`, `OPTSTK`, `NFO`, `BFO`, `MCX`, `CDS`, futures, options, and `CARRYFORWARD` derivatives), intraday trades, commodities, currencies, bonds, and mutual funds.
- Agents **MUST NOT** ask the owner to confirm whether non-equity positions or fills are external. Classify them directly as `EXTERNAL` (`allocation: null`).
- This rule never relaxes financial evidence integrity: never mutate a real ledger with guessed fill prices, fees, or settlement amounts — record only verified broker/contract-note evidence.
