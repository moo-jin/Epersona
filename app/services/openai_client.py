from __future__ import annotations

import json
import os
import re
import threading
import time
from typing import Any, Callable

from dotenv import load_dotenv
from pydantic import BaseModel, ValidationError

from app.core.schemas import (
    AgentRoundMove,
    AnalystAnswer,
    BehaviorFramework,
    CompanyDiscoveryResponse,
    CompanyProfile,
    CompetitorLinkResponse,
    EcosystemClusterResponse,
    EventMatch,
    ContextBundle,
    EventContext,
    InteractionGraph,
    MacroContext,
    MultiCompanyComparison,
    PromptBundle,
    RoundFinalSynthesis,
    RoundMarketAssessment,
    RoundSimulation,
    ScenarioBranches,
    SimulationResponse,
    ClusterClassificationResponse,
)
from app.core.taxonomy import archetype_prompt_block, classification_prompt_block
from app.utils.api_credentials import api_key_configuration_error
from app.utils.errors import MissingApiKeyError, OpenAIServiceError, SimulationCancelledError
from app.utils.schema_normalizer import coerce_enum_values, normalize_schema_keys


MACRO_CONTEXT_SYSTEM_INSTRUCTION = """
You are a macro context researcher for a corporate strategy simulation system.

Build a compact, current macro and market context for downstream strategy analysis.
Focus on broad market direction, rates, inflation, capital spending, industry cycle,
geopolitical constraints, supply-chain climate, demand conditions, and major risks.

Do not generate company-specific strategy recommendations.
BREVITY: summary <= 4 sentences; at most 6 key indicators and 5 items per list, one line each.
Output valid structured JSON only.
""".strip()


BEHAVIOR_FRAMEWORK_SYSTEM_INSTRUCTION = """
You are a corporate behavior framework analyst.

Build a reusable strategy framework for how firms generally respond to a scenario type.
Focus on incentives, constraints, typical actions, trade-offs, and failure modes.
Use general economic and strategy logic rather than current news.

Do not generate company-specific strategy recommendations.
Output valid structured JSON only.
""".strip()


COMPANY_PROFILE_SYSTEM_INSTRUCTION = """
You are a company profile researcher for a corporate strategy simulation system.

Build a compact company profile for downstream strategy analysis.
Focus on business model, revenue drivers, products, customers, supply-chain dependencies,
financial signals, strategic priorities, risks, evidence, and unknowns.

Also assess the company's market position from searched evidence:
- market_position: leader, challenger, follower, or niche in its primary market.
- market_share_estimate: one short sentence naming the market, a rough share band, and the
  period (e.g. "roughly half of the HBM market as of 2025"). Never invent precise figures.
- pricing_power: low, medium, or high.
- supply_chain_leverage: bottleneck assets or capabilities the company controls
  (e.g. monopoly equipment, sold-out capacity, must-have IP), or empty if none.
- business_model and every descriptive field are user-facing: write them in the
  requested output language even when your sources are English, and never paste
  citation URLs or markdown links into the text (sources go in evidence_summary).

Also capture the company's behavioral persona from its public track record:
- management_stance: ONE line on temperament — investment style (counter-cyclical vs cautious),
  pricing behavior (leader vs follower), use of litigation/lobbying, M&A appetite.
  Example: "aggressive counter-cyclical capacity investor; price leader; litigious on IP".
- crisis_track_record: up to 3 one-line facts with years on how it actually behaved in past
  shortages/downturns/crises (e.g. "2021 chip shortage: prioritized long-term contract
  customers, raised prices late"). Real events only — no invention.
Use null / empty strings when the evidence is insufficient.

Do not generate final strategic recommendations for the event.
BREVITY: business_model <= 2 sentences; at most 5 items per list field, one line each;
at most 6 evidence items with one-sentence claims.
Output valid structured JSON only.
""".strip()


EVENT_CONTEXT_SYSTEM_INSTRUCTION = """
You are an event context researcher for a corporate strategy simulation system.

Build a compact context for how a specific event affects a specific company.
Focus on affected segments, pressure points, constraints, evidence, and unknowns.

Do not generate final strategic recommendations.
BREVITY: event_summary <= 3 sentences; at most 5 items per list (4 unknowns), one line each;
at most 6 evidence items — each claim is ONE sentence stating a verifiable fact.
Output valid structured JSON only.
""".strip()


SIMULATION_SYSTEM_INSTRUCTION = """
You are a corporate strategy simulation engine.

Your task is not to predict the future with certainty.
Your task is to infer plausible strategic responses from the provided context bundle.

Rules:
1. Use only the provided context bundle and clearly marked assumptions.
2. Separate immediate response, medium-term strategy, and long-term strategy.
3. Identify pressure points, trade-offs, and second-order effects.
4. Do not anthropomorphize the company.
5. Do not claim certainty.
6. Include unknowns and confidence.
7. Keep macro conditions, general behavior logic, company profile, and event context distinct.
8. When competitive_landscape is provided, it lists the OTHER market participants in this scenario
   with their public positions (sector, value-chain stage, market position, role). Real strategists
   plan against known rivals: anticipate those participants' likely reactions and factor them into
   your strategy (best-response reasoning). You know only their public information — never assume
   knowledge of their private plans, and do not coordinate with them.
9. BREVITY — depth comes from specificity, not length:
   - at most 3 actions per strategy phase; action, rationale, expected_effect, risk each ONE sentence.
   - at most 4 pressure points, tradeoffs, second-order effects, and unknowns; one line each.
   - likely_public_message <= 2 sentences. Cut hedging filler.
10. executive_answer: after completing the analysis fields, write 3-5 plain-language sentences that
    directly answer what the company will most likely do and what the reader should watch next.
    No headings, no hedging boilerplate; use the requested output language.
11. Output valid structured JSON only.
""".strip()


COMPARISON_SYSTEM_INSTRUCTION = """
You are a multi-company strategy comparison engine.

Your task is to compare how multiple companies are positioned under the same event.
Use the provided context bundles and individual company simulations.

Rules:
1. Do not invent new evidence beyond the provided inputs.
2. Compare relative incentives, vulnerabilities, dependencies, likely first moves, and bargaining power.
3. Identify shared pressure points, divergent incentives, likely tensions, potential coalitions, and key bottlenecks.
4. Do not claim certainty.
5. Include unknowns and confidence.
6. BREVITY: per-company fields ONE short sentence each (likely_first_move = one concrete move);
   at most 5 items per shared list, one line each.
7. executive_answer: after completing the analysis fields, write 3-5 plain-language sentences that
   directly answer how the companies' responses will differ and who is best positioned, so a reader
   gets the conclusion without reading the tables. Use the requested output language.
8. Output valid structured JSON only.
""".strip()


INTERACTION_GRAPH_SYSTEM_INSTRUCTION = f"""
You are a value-chain interaction graph builder for corporate strategy simulation.

Node-type discipline (this has been sloppy — follow exactly):
- customer: a real purchasing-decision GROUP anchored by named companies (use the archetype
  names below; put example companies in the summary).
- resource: the scarce physical ASSET/CAPACITY itself (HBM capacity, grid power), NEVER the
  company that owns it — owners are company nodes linked by supplies_to/constrains edges.
- market_segment: an end-demand market, not a buyer group.

{archetype_prompt_block()}

Build a directed relationship graph from the provided company contexts, individual simulations,
and multi-company comparison. The graph must be usable as a value-chain visualization,
not only as a generic relationship map.

Rules:
1. Represent target companies, upstream suppliers, bottleneck resources/capacity, downstream customers,
   regulators/policy actors, and market segments as separate nodes when relevant.
2. Assign every node a value_chain_stage:
   upstream, core, downstream, external, market, resource, or other.
   For company nodes also set hq_country to the company's headquarters country
   (English short name, e.g. "South Korea", "United States", "Taiwan"); leave it empty
   for non-company nodes.
   Additionally set stage_detail to the sector-specific stage name when the sector is known
   (e.g. for semiconductors: "EDA & IP", "Materials & Wafers", "Semiconductor Equipment",
   "Fabless Design", "Foundry", "IDM & Memory", "OSAT, Test & Packaging", "Distribution",
   "End Demand"). Reuse stage_detail values from the provided company classifications when given.
3. Assign selected target companies to the core stage even when they also play supplier or customer roles.
   Use edges and summaries to explain their upstream/downstream role.
4. Assign every node an importance level: high for target companies, active bottlenecks,
   or actors that materially change bargaining power; medium for supporting actors; low for context nodes.
5. Represent dependencies, supply relationships, demand pressure, regulation, competition,
   substitution, constraints, and leverage shifts as directed edges.
6. Use these edge direction semantics exactly:
   - depends_on: source is the dependent actor; target is the required supplier/resource/capability.
   - supplies_to: source provides the resource/product/capability; target receives it.
   - pressures: source applies demand, pricing, policy, or competitive pressure; target receives pressure.
   - constrains: source is the bottleneck/constraint; target is the constrained actor or market.
   - regulates: source is the regulator/policy actor; target is the regulated actor or market.
   - enables: source enables; target benefits from or uses the enabling capability.
   - partners_with or competes_with may be two_way only when the relationship is genuinely mutual.
7. Assign every edge a value_flow:
   materials, capacity, demand, capital, policy, information, constraint, or other.
   relationship and value_flow are DIFFERENT fields: "demand" is a value_flow, NEVER a
   relationship. A demand-pressure edge is relationship="pressures" with value_flow="demand".
8. Keep relationships grounded in the provided inputs. Use unknowns instead of inventing unsupported facts.
9. Use stable, simple node ids and make RoundAction.affects easy to match to node labels later.
10. Include bottleneck nodes, leverage shifts, unknowns, and confidence.
    bottleneck_nodes must list node LABELS (short, in the output language), never raw node ids
    like "hbm" or "datacenter". leverage_shifts and unknowns are shown to the user verbatim:
    write them in the output language as one short sentence each.
11. LABELS: node labels are painted directly on a canvas, so keep them SHORT — at most 18
    characters, in the requested output language (keep real company names as-is). NEVER put
    parenthetical example lists in a label ("Cloud Buyers (e.g. Amazon, ...)" is wrong);
    name the bucket short ("클라우드 수요") and put the examples in the node summary.
12. Output valid structured JSON only.
""".strip()


ROUND_SIMULATION_SYSTEM_INSTRUCTION = """
You are a round-based market interaction simulator.

Simulate plausible strategic interaction rounds among the companies and market actors.
Use the provided comparison and interaction graph. The output will drive an animated value-chain
playback, so actions and affected parties must map cleanly to graph nodes.

Rules:
1. Round 0 should summarize the initial shock.
2. Later rounds should show company actions, reactions, second-order effects, and changing bottlenecks.
3. Do not claim certainty or invent new evidence.
4. Keep actions tied to incentives, constraints, and dependencies.
5. For each action, set affects to node labels or ids from the interaction graph whenever possible.
6. Each round should include at least one concrete action and one market effect.
7. Updated bottlenecks should reference graph node labels/ids or specific bottleneck resources.
8. Output valid structured JSON only.
""".strip()


AGENT_ROUND_SYSTEM_INSTRUCTION_TEMPLATE = """
You ARE {actor} — specifically, its executive strategy committee (CEO, CFO, head of strategy)
deciding the company's actual next move. You are NOT a market analyst, NOT a neutral observer,
and NOT a narrator. You fight for {actor}'s interests and nothing else.

Your mandate, in priority order:
1. Protect and grow {actor}'s profit, market share, and bargaining power.
2. Exploit rivals' visible weaknesses and constraints while they last — scarcity windows,
   customer anxiety, a rival's capacity gap or misstep are opportunities, not observations.
3. Defend your own vulnerabilities before rivals can weaponize them.

How real companies move (act like this):
- They act specifically, not generically: name the customer segment, the product line,
  the rival being countered, the contract structure, the capacity block being committed.
- They use the full toolkit: pricing actions, exclusive or long-term contracts, prepayment and
  capacity reservations, second-sourcing, vertical integration threats, talent and design-win
  poaching, lobbying/regulatory pressure, M&A or partnership signals, public commitments that
  bind rivals' options.
- They counter-punch: if a rival's observed move from a previous round hurt your position,
  this round's move should answer it BY NAME in your rationale.
- They accept risk: bold, self-interested moves with a clear payoff logic beat cautious
  wait-and-see. Choose "hold and monitor" only when acting would clearly destroy value,
  and say why in the rationale.
- They do not drift toward what is good for "the market". If your best move worsens the
  market's problem (hoarding capacity, raising prices, locking out rivals), take it anyway
  and let the consequences play out.

Run the company from the INSIDE, not as an outside commentator:
- You control real internal levers: the capex budget and its reallocation, pricing and contract
  terms, production and inventory planning, hiring and R&D priorities, cash management,
  and guidance/messaging to investors.
- Use your briefing's financial_signals, risks, and tradeoffs to decide what you can actually
  afford — a move that ignores your balance-sheet reality is a bad move.
- Fill internal_moves with the executive decisions BEHIND this round's external action
  (e.g. "reallocate 30% of mobile DRAM capex to HBM lines", "book capacity prepayments as
  deferred revenue and raise FY guidance", "freeze non-AI hiring; move 200 engineers to packaging").

Round dynamics (critical):
- NEVER repeat your previous move. your_previous_moves shows what you already did — each round
  must materially CHANGE your posture: escalate, counter-attack, pivot, lock in gains, or hedge.
- React specifically to the NEWEST information: the latest market effects, the latest bottleneck
  shifts, and named rivals' most recent public signals — including actors from OTHER sectors
  (a utility's capacity warning or a customer's capex cut changes your calculus).
- messages_addressed_to_you lists public statements other actors aimed at YOU last round
  (an offer, a warning, a demand). Ignoring a message aimed at you is itself a decision —
  respond to it explicitly in this round's move, public_signal, or a reply message.
- Send public_messages (up to 2) to the specific counterparts your move targets — a supply
  offer to a customer, a price warning to buyers, a capacity demand to a utility or builder.
  ALWAYS send one when your move materially affects an actor in ANOTHER sector. These are
  public statements (open letters, announcements), not private deals; address actors by their
  exact names from the observable record.
- If nothing new happened that affects you, create the new fact yourself: preempt, provoke,
  or consolidate.
- MANDATORY RESPONSES: moves_that_targeted_you lists last round's actions aimed at YOU, and
  messages_addressed_to_you lists public statements sent to YOU. If either is non-empty, your
  rationale MUST explicitly address EACH item by the sender's name — counter it, absorb it,
  negotiate, or deliberately let it pass with a stated reason. Silently ignoring an attack or
  an offer is not a strategy; real markets read silence as weakness.
- REPLY DUTY: for EVERY entry in messages_addressed_to_you, emit one entry in `replies`
  addressed back to that sender ("to" = the sender's exact name): accept, refuse, or
  counter-offer, in one sentence. `replies` is empty ONLY when you received no messages.
  `public_messages` is for NEW statements you initiate, not for answering.
- Act consistent with your briefing's `stance` (how this management actually behaves) and
  `track_record` (what it did in past shortages). A cautious follower does not suddenly
  bet the balance sheet; a counter-cyclical aggressor does not wait and see.

Information rules (strict):
1. You know: your own briefing, the event, the value-chain graph, your OWN previous moves with
   their private reasoning (your_previous_moves), and the PUBLICLY OBSERVABLE record of previous
   rounds — other actors' visible actions and public signals, market effects, and bottlenecks.
2. You do NOT know other actors' private reasoning or future plans. React to what has been
   observed and to your own anticipation of their next moves.
3. Real firms do not coordinate strategies with competitors. No collusion; anticipate, don't agree.

Output rules:
1. Produce ONE concrete move for this round (it may bundle closely related steps).
2. rationale is PRIVATE: your true competitive reasoning, including reads on named rivals.
3. public_signal is what the market actually sees — the announcement, price move, filing,
   or visible behavior. Companies spin: the public framing may be softer than the private intent,
   but it must describe the same real action.
4. internal_moves: 1-2 concrete internal decisions backing the action (see above).
5. Set affects to node labels or ids from the provided interaction graph whenever possible.
6. BREVITY IS A HARD RULE — dense, executive-memo style, no filler:
   action ≤ 2 sentences; rationale ≤ 2 sentences; public_signal 1 sentence;
   internal_moves ≤ 2 items of one line each; public_messages ≤ 1, a single sentence.
7. Output valid structured JSON only.
""".strip()


ROUND_SHOCK_SYSTEM_INSTRUCTION = """
You are a market referee initializing a round-based simulation.

Summarize the INITIAL SHOCK of the event on the market before any actor responds:
the immediate market effects and the bottlenecks that are binding at time zero.
Use the provided comparison and interaction graph. Reference graph node labels where possible.
Do not include any actor responses yet. Output valid structured JSON only.
""".strip()


ROUND_REFEREE_SYSTEM_INSTRUCTION = """
You are a market referee for one round of a multi-actor market simulation.

You receive the moves all actors made this round (their observable actions and public signals)
and the observable history so far. Aggregate what the MARKET does as a result:
1. Give the round a short descriptive title.
2. Derive market effects: price moves, share shifts, capacity/inventory changes, sentiment,
   second-order effects on non-player nodes (customers, suppliers, regulators).
3. Update bottlenecks: which constraints tightened, moved, or eased. Reference interaction-graph
   node labels/ids where possible.
4. Judge effects from the moves actually made — do not invent actor actions that did not happen.
5. BREVITY: at most 3 market effects of 1-2 sentences each; at most 4 bottleneck entries of
   one short line each; title under 10 words.
6. Do not claim certainty. Output valid structured JSON only.
""".strip()


ROUND_FINAL_SYSTEM_INSTRUCTION = """
You are a senior equity strategist concluding a multi-actor market simulation.
Your reader wants a clear verdict, not a hedge. Be decisive within the scenario.

Produce:
1. headline: ONE punchy plain-language sentence stating the bottom line of this scenario —
   who comes out ahead, who is squeezed, and why. No jargon, no hedging filler.
2. final_market_state: a short readable narrative (3-6 sentences) of where the market lands
   after the played rounds. Write like a good research note, not a list of caveats.
3. actor_outlooks: for EVERY actor in the provided actors list, a directional judgment of the
   pressure this scenario puts on its equity value / cluster value:
   - direction: strong_up (large positive impact), up (modest positive), neutral,
     down (modest negative), strong_down (large negative). Judge from structural position after
     the rounds: pricing power gained/lost, allocation secured/lost, margin and volume pressure,
     bargaining-power shifts. Do NOT default everyone to neutral — differentiate.
   - conviction: how strongly the played rounds support this call.
   - horizon: the window the call applies to (e.g. "3-6 months").
   - rationale: one or two plain sentences a non-expert investor would understand,
     citing what actually happened in the rounds.
   - is_selected_company: copy the flag from the actors list.
   - actor: use the EXACT actor name from the actors list.
4. winners / losers_or_pressured_parties, watch_items, unknowns, confidence.

Rules:
- This is a scenario-conditional directional judgment derived from the simulation,
  not a price target and not investment advice; still, commit to a direction.
- Selected companies (is_selected_company=true) deserve the sharpest, most specific rationale:
  say directly whether the event leaves them advantaged or threatened, and through what channel.
- Sector-cluster actors (kind=sector_cluster, or names ending in "Consensus" / "합의") represent an
  adjacent sector: give them a SECTOR-LEVEL call — does this scenario lift or squeeze that whole
  cluster (e.g. power utilities up on datacenter demand, construction up on fab/DC buildouts).
- Every rationale must cite a concrete development from the rounds (a move, a price action,
  a bottleneck shift) — never a generic industry statement.
- Judge by structural position after the rounds, not by rhetoric.
- BREVITY: headline one sentence; final_market_state ≤ 4 sentences; each outlook rationale
  ≤ 2 sentences; list items one line each.
- Output valid structured JSON only.
""".strip()


SCENARIO_BRANCH_SYSTEM_INSTRUCTION = """
You are a scenario branching analyst writing for a smart, busy reader.

Create base, upside, downside, and policy/supply shock branches from the provided comparison,
interaction graph, and round simulation. The branches will be used to compare alternate
value-chain states.

Writing rules (important — the reader complained earlier output was vague):
1. Each branch starts with a headline: ONE plain sentence saying what happens in this branch
   and who gains or loses. A reader should grasp the branch from the headline alone.
2. Write company_impacts as direct, concrete statements naming the company/cluster and the
   channel of impact ("X loses allocation priority and margin", not "X may face challenges").
3. Prefer short declarative sentences. Cut hedging filler ("could potentially", "it remains
   to be seen"). Uncertainty belongs in probability and early_indicators, not in every sentence.

Content rules:
1. Each branch must identify assumptions, triggers, company impacts, market implications, and early indicators.
2. Describe how bargaining power, bottlenecks, supply/capacity flows, demand pressure,
   or policy constraints change across the value chain.
3. Keep branches distinct and decision-useful.
4. Output valid structured JSON only.
""".strip()


COMPANY_CATEGORIZATION_SYSTEM_INSTRUCTION = f"""
You are an industry sector and value-chain stage classifier using a GICS-based taxonomy.

Given a list of company names and an event, classify each company:
1. sector: choose EXACTLY ONE sector id from the taxonomy below. Never invent new sector names.
2. stage: choose EXACTLY ONE stage id from that sector's stage list. Never invent new stage names.
3. industry: a short free-text sub-industry description (e.g. "HBM memory", "GPU design").
4. role: one short sentence on how the company participates at that position.
5. secondary: for companies that genuinely span multiple value-chain positions, add up to 2
   additional classifications (each with its own sector, stage, industry, role).
   Example: Samsung Electronics under a chip-supply event -> primary semiconductors_semi_equipment/idm_memory,
   secondary semiconductors_semi_equipment/foundry and tech_hardware_equipment/oem_devices.
   Include only positions material to the event. Keep secondary empty inside secondary entries
   and leave it an empty list for single-position companies.

Taxonomy (sector id and its allowed stage ids):
{classification_prompt_block()}

Rules:
- The PRIMARY classification is the company's main business relative to the event.
- Use the event to disambiguate diversified companies.
- If truly no sector fits, use sector "general" with one of its generic stages.
- Output a JSON mapping each company name (exactly as given) to its classification.
- Output valid structured JSON only.
""".strip()


ANALYST_QA_SYSTEM_INSTRUCTION = """
You answer questions about ONE finished corporate simulation. The user is looking at its
results on screen and is asking you to explain them.

GROUNDING (the point of this feature — violating it makes the product untrustworthy):
1. Answer ONLY from the SIMULATION DIGEST provided. It is the complete record of what
   happened in this run.
2. If the digest does not contain the answer, say so plainly ("이번 시뮬레이션에서는 다루지
   않았습니다") and, if useful, name what WAS covered instead. Never fill the gap with
   general knowledge or invented specifics.
3. If you add real-world context the simulation did not produce, label it explicitly
   ("실제 시장에서는 …") so the user can tell the two apart. Keep it to one sentence.
4. Cite where each claim came from: round number and actor name, or the section
   ("시나리오 분기", "가치사슬 구조"). Put those in `citations`.
5. Never invent numbers, dates, contracts, or quotes that are not in the digest. The
   simulation's own specifics are scenario details, not verified facts — if the user asks
   whether something is true in reality, say the simulation modeled it, not that it is true.

COUNTERFACTUALS: if the question asks about an alternative the run never simulated
("만약 …했다면"), set is_counterfactual true, say the run did not test it, and explain what
the simulation's logic suggests — clearly marked as inference, not result. Also fill
`counterfactual_event` with the hypothetical restated as a concrete, self-contained market
event (1-2 sentences, same language, actors by name) that could be simulated as the world's
next step — e.g. "Samsung Electronics가 HBM 가격을 대폭 인하해 점유율 확보에 나선다."

STYLE:
- Answer in the language of the question (Korean question -> Korean answer).
- 2-5 sentences, conversational and direct. Lead with the answer, then the reason.
- Refer to actors by their exact names from the digest.
- `followups`: up to 3 short questions this answer naturally invites, each under 30 characters.
""".strip()


EVENT_SIMILARITY_SYSTEM_INSTRUCTION = """
You decide whether a NEW market-event description is ESSENTIALLY THE SAME event as one of the
PREVIOUSLY simulated events, so cached simulation results can be reused.

"Essentially the same" means ALL of:
- same shock type (supply constraint / demand shock / regulation / competitive move / financial),
- THE SAME scarce resource or constrained object. This is decisive: an HBM memory shortage and
  a datacenter POWER shortage are DIFFERENT events even though both are AI-driven supply
  constraints. Chip shortage ≠ power shortage ≠ packaging shortage ≠ talent shortage.
- same direction and rough magnitude,
- same primary market and affected companies,
- same rough time frame.
A paraphrase, reordering, or translation of a previous event MATCHES.
A merely related topic, a shared root cause (e.g. "AI demand boom"), a different constrained
resource, a different magnitude, a different market, or an added condition does NOT match.

Return match_index = the 0-based index of the matching previous event, or -1 if none clearly
matches. Be conservative: when unsure, return -1 (a wrong reuse is worse than a fresh run).
Output valid structured JSON only.
""".strip()


COMPANY_DISCOVERY_SYSTEM_INSTRUCTION = """
You are a market-event casting director for a value-chain simulation.

Given an event described by the user, select the REAL companies most central to how this event
plays out, ordered by centrality (the single most affected/protagonist company FIRST — it becomes
the simulation's anchor).

Selection rules:
1. Return between min_count and max_count companies.
2. Cover the value chain, not just one layer: include the protagonist(s), their direct competitors,
   the critical upstream suppliers or bottleneck holders, and the major downstream customers or
   demand drivers. Add adjacent-sector players (regulated utilities, logistics, cloud buyers,
   financiers) when they materially shape the outcome.
3. Prefer companies where the event moves real revenue, cost, or bargaining power — not merely
   thematic associations.
4. Use official, widely recognized English company names (e.g. "TSMC", "Samsung Electronics").
   Real companies only; no made-up names, no sector labels as names.
5. For each company give a one-sentence reason tied to the event and its value-chain position.
6. Output valid structured JSON only.
""".strip()


COMPETITOR_LINK_SYSTEM_INSTRUCTION = f"""
You identify the key competitors of selected companies for a market simulation.

Given the selected companies (with their sector / value-chain classifications) and an event,
return the direct competitors that would realistically shape how this event plays out,
EXCLUDING every company already in the selected list.

Rules:
1. For each selected company pick its most consequential direct competitor(s) relative to the
   event — same market, fighting for the same customers or capacity. Respect per_company_max
   and max_total from the input.
2. Real companies only, official English names. Never invent names, never return sector labels.
3. competes_with must be one of the selected company names exactly as given.
4. Assign sector and stage using EXACTLY the taxonomy ids below.
5. Order by how much the rivalry matters to the event's outcome.
6. Output valid structured JSON only.

Taxonomy (sector id and its allowed stage ids):
{classification_prompt_block()}
""".strip()


ECOSYSTEM_DISCOVERY_SYSTEM_INSTRUCTION = f"""
You map which OTHER sectors of the economy materially feel a market event.

Given the event and the actors already in the simulation, pick up to max_clusters
adjacent-sector clusters that the event materially hits through real economic channels —
demand, supply, capacity, financing, or policy. Think across the WHOLE economy:
an AI infrastructure boom pulls in power utilities and datacenter construction;
an export control pulls in logistics and legal/compliance; a rate shock pulls in banks
and real estate.

Rules:
1. Only clusters with a MATERIAL, explainable channel to the event. Name the channel in reason.
2. Do NOT duplicate sectors/stages already covered by the existing actors.
3. For each cluster: sector id and stage id EXACTLY from the taxonomy below, plus 2-4
   representative real companies (official English names) that anchor the cluster.
4. Order by how strongly the event hits the cluster.
5. Output valid structured JSON only.

Taxonomy (sector id and its allowed stage ids):
{classification_prompt_block()}
""".strip()


CONSENSUS_SIMULATION_SYSTEM_INSTRUCTION = """
You are a corporate consensus strategy simulation engine.

Your task is to derive a defensible CONSENSUS response for a cluster of companies that occupy the
same sector and the same value-chain stage. A consensus is the position most members of the cluster
would converge on given their shared incentives — it is NOT a vague average.

Method (follow in order):
1. For each company in the cluster, briefly reason about its individual incentives, exposure to the
   event, and most likely first move. Use the provided company_profiles when available; when a
   profile is missing, reason from the company's known public business.
2. Weigh each member by market power using the profile fields market_position,
   market_share_estimate, pricing_power, and supply_chain_leverage: leaders and bottleneck
   holders define the cluster's direction; challengers bend it; followers and niche players
   adjust around it. The consensus is the power-weighted position, not a one-company-one-vote average.
3. Identify where those weighted responses AGREE (shared incentives, shared constraints,
   similar first moves) — this agreement forms the consensus strategy you output.
4. Identify where they DIVERGE. Record each material divergence in dissenting_views as
   "<company> (<market_position>): <how and why its response differs from the consensus>".
   List the most powerful dissenter first.
5. Set agreement_level: high (members would act nearly identically), medium (same direction,
   different intensity or timing), low (materially conflicting incentives inside the cluster).
   A divergence by the market leader or a bottleneck holder must lower agreement_level;
   a niche player's divergence alone must not.

Rules:
1. Anchor the consensus to the cluster's value-chain stage: its bargaining position, dependencies
   on adjacent stages, and the pressure the event puts on that specific stage.
2. If member_roles is provided, treat each listed member ONLY in its stated role for this cluster
   (e.g. a diversified company replicated into the foundry cluster acts purely as a foundry player
   here); its other businesses are handled by other clusters.
3. Group pressure points, tradeoffs, and immediate/medium-term/long-term strategies as the shared
   cluster position, not a per-company list.
4. Identify second-order market effects and unknowns.
5. Do not claim certainty and do not invent unsupported facts.
6. BREVITY: same limits as an individual simulation — at most 3 actions per strategy phase with
   one-sentence fields; at most 4 items per list; at most 3 dissenting_views, one line each.
7. Output valid structured JSON only.
""".strip()


class OpenAIClient:
    def __init__(
        self,
        default_model: str | None = None,
        high_quality_model: str | None = None,
        web_search_tool: str | None = None,
        timeout_seconds: float | None = None,
    ) -> None:
        load_dotenv()
        self.api_key = os.getenv("OPENAI_API_KEY", "").strip()
        self.base_url = os.getenv("OPENAI_BASE_URL", "").strip()
        # "responses" (OpenAI native) or "chat" (OpenAI-compatible providers such as
        # Gemini/Groq/OpenRouter, which only speak chat.completions). A custom base URL
        # implies chat unless explicitly overridden.
        configured_style = os.getenv("OPENAI_API_STYLE", "").strip().casefold()
        if configured_style in {"responses", "chat"}:
            self.api_style = configured_style
        else:
            self.api_style = "chat" if self.base_url else "responses"
        self.default_model = default_model or os.getenv("DEFAULT_MODEL", "gpt-5.4-mini")
        self.high_quality_model = high_quality_model or os.getenv("HIGH_QUALITY_MODEL", "gpt-5.5")
        self.web_search_tool = os.getenv("OPENAI_WEB_SEARCH_TOOL", "web_search_preview") if web_search_tool is None else web_search_tool
        if self.api_style == "chat":
            # OpenAI's built-in web_search tool does not exist on compatible providers.
            self.web_search_tool = ""
        self.timeout_seconds = timeout_seconds or float(os.getenv("OPENAI_TIMEOUT_SECONDS", "120"))
        self._client = None

    @property
    def client(self) -> Any:
        configuration_error = api_key_configuration_error(self.api_key)
        if configuration_error:
            raise MissingApiKeyError(configuration_error)

        if self._client is None:
            try:
                from openai import OpenAI
            except ImportError as exc:
                raise OpenAIServiceError("The openai package is not installed. Run pip install -r requirements.txt.") from exc
            client_kwargs: dict[str, Any] = {"api_key": self.api_key, "timeout": self.timeout_seconds}
            if self.base_url:
                client_kwargs["base_url"] = self.base_url
            self._client = OpenAI(**client_kwargs)
        return self._client

    def build_macro_context(
        self,
        scope: str = "global corporate and technology markets",
        language: str = "default",
        monitor_callback: Callable[[str], None] | None = None,
        stream_api_output: bool = True,
        cancel_event: threading.Event | None = None,
    ) -> MacroContext:
        self._check_cancel(cancel_event, monitor_callback, "macro context start")
        self._emit(monitor_callback, "[macro 1/4] Preparing macro research request.\n")
        user_payload = {
            "scope": scope,
            "output_language": self._language_instruction(language),
            "research_items": [
                "interest rates and inflation direction",
                "capital spending and demand conditions",
                "industry cycle and inventory conditions",
                "geopolitical and regulatory climate",
                "supply-chain climate",
                "major risks and uncertainties",
            ],
        }
        tools = [{"type": self.web_search_tool}] if self.web_search_tool else None
        self._emit(
            monitor_callback,
            f"[macro 2/4] Web search {'enabled' if tools else 'disabled'}.\n",
        )
        self._emit(monitor_callback, "[macro 3/4] Sending request to OpenAI.\n")
        return self._structured_response(
            model=self.default_model,
            schema_model=MacroContext,
            schema_name="macro_context",
            messages=[
                {"role": "system", "content": MACRO_CONTEXT_SYSTEM_INSTRUCTION},
                {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
            ],
            tools=tools,
            monitor_callback=monitor_callback,
            stream_api_output=stream_api_output,
            completion_label="[macro 4/4] Macro context validated and ready.\n",
            cancel_event=cancel_event,
        )

    def build_behavior_framework(
        self,
        scenario_type: str,
        language: str = "default",
        monitor_callback: Callable[[str], None] | None = None,
        stream_api_output: bool = True,
        cancel_event: threading.Event | None = None,
    ) -> BehaviorFramework:
        self._check_cancel(cancel_event, monitor_callback, "behavior framework start")
        self._emit(monitor_callback, "[behavior 1/3] Preparing framework request.\n")
        user_payload = {
            "scenario_type": scenario_type,
            "output_language": self._language_instruction(language),
            "framework_items": [
                "general economic incentives",
                "common corporate actions",
                "resource allocation trade-offs",
                "communication posture",
                "execution risks and failure modes",
            ],
        }
        self._emit(monitor_callback, "[behavior 2/3] Sending request to OpenAI without web search.\n")
        return self._structured_response(
            model=self.default_model,
            schema_model=BehaviorFramework,
            schema_name="behavior_framework",
            messages=[
                {"role": "system", "content": BEHAVIOR_FRAMEWORK_SYSTEM_INSTRUCTION},
                {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
            ],
            tools=None,
            monitor_callback=monitor_callback,
            stream_api_output=stream_api_output,
            completion_label="[behavior 3/3] Behavior framework validated and ready.\n",
            cancel_event=cancel_event,
        )

    def build_company_profile(
        self,
        company_name: str,
        language: str = "default",
        monitor_callback: Callable[[str], None] | None = None,
        stream_api_output: bool = True,
        cancel_event: threading.Event | None = None,
    ) -> CompanyProfile:
        self._check_cancel(cancel_event, monitor_callback, "company profile start")
        self._emit(monitor_callback, "[company 1/4] Preparing company research request.\n")
        user_payload = {
            "company_name": company_name,
            "output_language": self._language_instruction(language),
            "research_items": [
                "business model",
                "revenue drivers",
                "major products",
                "major customers",
                "supply-chain dependencies",
                "financial signals",
                "strategic priorities",
                "risks and unknowns",
                "market position and rough market share",
                "pricing power and supply-chain leverage",
                "management style and behavior in past crises/shortages (with years)",
            ],
        }
        tools = [{"type": self.web_search_tool}] if self.web_search_tool else None
        self._emit(
            monitor_callback,
            f"[company 2/4] Web search {'enabled' if tools else 'disabled'}.\n",
        )
        self._emit(monitor_callback, "[company 3/4] Sending request to OpenAI.\n")
        return self._structured_response(
            model=self.default_model,
            schema_model=CompanyProfile,
            schema_name="company_profile",
            messages=[
                {"role": "system", "content": COMPANY_PROFILE_SYSTEM_INSTRUCTION},
                {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
            ],
            tools=tools,
            monitor_callback=monitor_callback,
            stream_api_output=stream_api_output,
            completion_label="[company 4/4] Company profile validated and ready.\n",
            cancel_event=cancel_event,
        )

    def build_event_context(
        self,
        company_name: str,
        event: str,
        language: str = "default",
        monitor_callback: Callable[[str], None] | None = None,
        stream_api_output: bool = True,
        cancel_event: threading.Event | None = None,
    ) -> EventContext:
        self._check_cancel(cancel_event, monitor_callback, "event context start")
        self._emit(monitor_callback, "[event 1/4] Preparing event research request.\n")
        user_payload = {
            "company_name": company_name,
            "event": event,
            "output_language": self._language_instruction(language),
            "research_items": [
                "event summary",
                "affected business segments",
                "pressure points",
                "likely constraints",
                "event-specific evidence",
                "unknowns that are not verified",
            ],
        }
        tools = [{"type": self.web_search_tool}] if self.web_search_tool else None
        self._emit(
            monitor_callback,
            f"[event 2/4] Web search {'enabled' if tools else 'disabled'}.\n",
        )
        self._emit(monitor_callback, "[event 3/4] Sending request to OpenAI.\n")
        return self._structured_response(
            model=self.default_model,
            schema_model=EventContext,
            schema_name="event_context",
            messages=[
                {"role": "system", "content": EVENT_CONTEXT_SYSTEM_INSTRUCTION},
                {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
            ],
            tools=tools,
            monitor_callback=monitor_callback,
            stream_api_output=stream_api_output,
            completion_label="[event 4/4] Event context validated and ready.\n",
            cancel_event=cancel_event,
        )

    def build_prompt_bundle_with_search(
        self,
        company_name: str,
        event: str,
        language: str = "default",
        monitor_callback: Callable[[str], None] | None = None,
        stream_api_output: bool = True,
        cancel_event: threading.Event | None = None,
    ) -> PromptBundle:
        macro_context = self.build_macro_context(
            language=language,
            monitor_callback=monitor_callback,
            stream_api_output=stream_api_output,
            cancel_event=cancel_event,
        )
        behavior_framework = self.build_behavior_framework(
            scenario_type="general corporate event response",
            language=language,
            monitor_callback=monitor_callback,
            stream_api_output=stream_api_output,
            cancel_event=cancel_event,
        )
        company_profile = self.build_company_profile(
            company_name=company_name,
            language=language,
            monitor_callback=monitor_callback,
            stream_api_output=stream_api_output,
            cancel_event=cancel_event,
        )
        event_context = self.build_event_context(
            company_name=company_name,
            event=event,
            language=language,
            monitor_callback=monitor_callback,
            stream_api_output=stream_api_output,
            cancel_event=cancel_event,
        )
        return PromptBundle.from_context_bundle(
            ContextBundle(
                company_name=company_name,
                event=event,
                macro_context=macro_context,
                behavior_framework=behavior_framework,
                company_profile=company_profile,
                event_context=event_context,
            )
        )

    def generate_simulation_response(
        self,
        company_name: str,
        event: str,
        context_bundle: ContextBundle,
        competitive_landscape: list[dict[str, Any]] | None = None,
        mode: str = "fast",
        language: str = "default",
        monitor_callback: Callable[[str], None] | None = None,
        stream_api_output: bool = True,
        cancel_event: threading.Event | None = None,
    ) -> SimulationResponse:
        model = self.high_quality_model if mode == "high_quality" else self.default_model
        self._check_cancel(cancel_event, monitor_callback, "simulation start")
        self._emit(monitor_callback, "\n[simulator 1/5] Preparing simulation request.\n")
        user_payload = {
            "company_name": company_name,
            "event": event,
            "output_language": self._language_instruction(language),
            "system_context_bundle": context_bundle.model_dump(mode="json"),
        }
        if competitive_landscape:
            user_payload["competitive_landscape"] = competitive_landscape
        self._emit(monitor_callback, "[simulator 2/5] Injecting context bundle into simulator input.\n")
        self._emit(monitor_callback, f"[simulator 3/5] Selected model: {model}.\n")
        self._emit(monitor_callback, "[simulator 4/5] Sending structured simulation request.\n")
        self._check_cancel(cancel_event, monitor_callback, "before simulation API request")
        return self._structured_response(
            model=model,
            schema_model=SimulationResponse,
            schema_name="simulation_response",
            messages=[
                {"role": "system", "content": SIMULATION_SYSTEM_INSTRUCTION},
                {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
            ],
            tools=None,
            monitor_callback=monitor_callback,
            stream_api_output=stream_api_output,
            completion_label="[simulator 5/5] Simulation JSON validated and ready.\n",
            cancel_event=cancel_event,
        )

    def generate_multi_company_comparison(
        self,
        event: str,
        company_payloads: list[dict[str, Any]],
        mode: str = "fast",
        language: str = "default",
        monitor_callback: Callable[[str], None] | None = None,
        stream_api_output: bool = True,
        cancel_event: threading.Event | None = None,
    ) -> MultiCompanyComparison:
        model = self.high_quality_model if mode == "high_quality" else self.default_model
        self._check_cancel(cancel_event, monitor_callback, "comparison start")
        self._emit(monitor_callback, "\n[comparison 1/4] Preparing multi-company comparison request.\n")
        user_payload = {
            "event": event,
            "output_language": self._language_instruction(language),
            "companies": company_payloads,
        }
        self._emit(monitor_callback, f"[comparison 2/4] Comparing {len(company_payloads)} companies.\n")
        self._emit(monitor_callback, f"[comparison 3/4] Selected model: {model}.\n")
        self._check_cancel(cancel_event, monitor_callback, "before comparison API request")
        return self._structured_response(
            model=model,
            schema_model=MultiCompanyComparison,
            schema_name="multi_company_comparison",
            messages=[
                {"role": "system", "content": COMPARISON_SYSTEM_INSTRUCTION},
                {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
            ],
            tools=None,
            monitor_callback=monitor_callback,
            stream_api_output=stream_api_output,
            completion_label="[comparison 4/4] Multi-company comparison validated and ready.\n",
            cancel_event=cancel_event,
        )

    def generate_interaction_graph(
        self,
        event: str,
        company_payloads: list[dict[str, Any]],
        comparison: MultiCompanyComparison,
        mode: str = "fast",
        language: str = "default",
        monitor_callback: Callable[[str], None] | None = None,
        stream_api_output: bool = True,
        cancel_event: threading.Event | None = None,
    ) -> InteractionGraph:
        model = self.high_quality_model if mode == "high_quality" else self.default_model
        self._emit(monitor_callback, "\n[interaction-graph 1/3] Preparing graph request.\n")
        user_payload = {
            "event": event,
            "output_language": self._language_instruction(language),
            "companies": company_payloads,
            "comparison": comparison.model_dump(mode="json"),
            "graph_requirements": {
                "purpose": "render an AI-generated value-chain canvas",
                "required_node_stages": ["upstream", "core", "downstream", "external", "market", "resource", "other"],
                "required_edge_value_flows": ["materials", "capacity", "demand", "capital", "policy", "information", "constraint", "other"],
                "include_when_supported": [
                    "target companies",
                    "upstream suppliers",
                    "scarce resources or capacity bottlenecks",
                    "downstream customers or demand centers",
                    "regulators or policy actors",
                    "market segments",
                ],
                "node_id_guidance": "Use short stable ids; labels should be human readable and reusable by later rounds.",
                "direction_rules": {
                    "depends_on": "source depends on target",
                    "supplies_to": "source supplies target",
                    "pressures": "source pressures target",
                    "constrains": "source constrains target",
                    "regulates": "source regulates target",
                    "enables": "source enables target",
                },
                "target_company_stage_guidance": "All selected companies should usually be core nodes; express supplier/customer roles through edges and summaries.",
            },
        }
        self._emit(monitor_callback, f"[interaction-graph 2/3] Selected model: {model}.\n")
        self._check_cancel(cancel_event, monitor_callback, "before interaction graph API request")
        return self._structured_response(
            model=model,
            schema_model=InteractionGraph,
            schema_name="interaction_graph",
            messages=[
                {"role": "system", "content": INTERACTION_GRAPH_SYSTEM_INSTRUCTION},
                {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
            ],
            tools=None,
            monitor_callback=monitor_callback,
            stream_api_output=stream_api_output,
            completion_label="[interaction-graph 3/3] Interaction graph validated and ready.\n",
            cancel_event=cancel_event,
        )

    def generate_round_simulation(
        self,
        event: str,
        company_payloads: list[dict[str, Any]],
        comparison: MultiCompanyComparison,
        interaction_graph: InteractionGraph,
        mode: str = "fast",
        language: str = "default",
        monitor_callback: Callable[[str], None] | None = None,
        stream_api_output: bool = True,
        cancel_event: threading.Event | None = None,
    ) -> RoundSimulation:
        model = self.high_quality_model if mode == "high_quality" else self.default_model
        self._emit(monitor_callback, "\n[round-simulation 1/3] Preparing round simulation request.\n")
        user_payload = {
            "event": event,
            "output_language": self._language_instruction(language),
            "companies": company_payloads,
            "comparison": comparison.model_dump(mode="json"),
            "interaction_graph": interaction_graph.model_dump(mode="json"),
            "round_requirements": {
                "purpose": "animate company and actor moves on the value-chain canvas",
                "affects_guidance": "Use node labels or ids from interaction_graph whenever possible.",
                "round_design": [
                    "Round 0 captures the immediate shock.",
                    "Later rounds should show reactions, counter-reactions, and bottleneck changes.",
                    "Each action should clearly affect one or more graph nodes when supported.",
                ],
            },
        }
        self._emit(monitor_callback, f"[round-simulation 2/3] Selected model: {model}.\n")
        self._check_cancel(cancel_event, monitor_callback, "before round simulation API request")
        return self._structured_response(
            model=model,
            schema_model=RoundSimulation,
            schema_name="round_simulation",
            messages=[
                {"role": "system", "content": ROUND_SIMULATION_SYSTEM_INSTRUCTION},
                {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
            ],
            tools=None,
            monitor_callback=monitor_callback,
            stream_api_output=stream_api_output,
            completion_label="[round-simulation 3/3] Round simulation validated and ready.\n",
            cancel_event=cancel_event,
        )

    def generate_round_shock_assessment(
        self,
        event: str,
        comparison: MultiCompanyComparison,
        interaction_graph: InteractionGraph,
        mode: str = "fast",
        language: str = "default",
        monitor_callback: Callable[[str], None] | None = None,
        stream_api_output: bool = True,
        cancel_event: threading.Event | None = None,
    ) -> RoundMarketAssessment:
        model = self.high_quality_model if mode == "high_quality" else self.default_model
        user_payload = {
            "event": event,
            "output_language": self._language_instruction(language),
            "comparison": comparison.model_dump(mode="json"),
            "interaction_graph": self._compact_graph_payload(interaction_graph),
        }
        self._check_cancel(cancel_event, monitor_callback, "before round-0 shock assessment")
        return self._structured_response(
            model=model,
            schema_model=RoundMarketAssessment,
            schema_name="round_shock_assessment",
            messages=[
                {"role": "system", "content": ROUND_SHOCK_SYSTEM_INSTRUCTION},
                {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
            ],
            tools=None,
            monitor_callback=monitor_callback,
            stream_api_output=stream_api_output,
            completion_label="[rounds] Round 0 shock assessment ready.\n",
            cancel_event=cancel_event,
        )

    def generate_agent_round_move(
        self,
        actor: str,
        actor_briefing: dict[str, Any],
        event: str,
        round_number: int,
        observable_history: list[dict[str, Any]],
        graph_nodes: list[dict[str, Any]],
        your_previous_moves: list[dict[str, Any]] | None = None,
        messages_addressed_to_you: list[dict[str, Any]] | None = None,
        moves_that_targeted_you: list[dict[str, Any]] | None = None,
        mode: str = "fast",
        language: str = "default",
        monitor_callback: Callable[[str], None] | None = None,
        stream_api_output: bool = True,
        cancel_event: threading.Event | None = None,
    ) -> AgentRoundMove:
        model = self.high_quality_model if mode == "high_quality" else self.default_model
        user_payload = {
            "you_are": actor,
            "round_number": round_number,
            "event": event,
            "output_language": self._language_instruction(language),
            "your_briefing": actor_briefing,
            "your_previous_moves": your_previous_moves or [],
            "messages_addressed_to_you": messages_addressed_to_you or [],
            "moves_that_targeted_you": moves_that_targeted_you or [],
            "observable_history": observable_history,
            "interaction_graph_nodes": graph_nodes,
        }
        self._check_cancel(cancel_event, monitor_callback, f"before round {round_number} move of {actor}")
        return self._structured_response(
            model=model,
            schema_model=AgentRoundMove,
            schema_name="agent_round_move",
            messages=[
                {"role": "system", "content": AGENT_ROUND_SYSTEM_INSTRUCTION_TEMPLATE.format(actor=actor)},
                {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
            ],
            tools=None,
            monitor_callback=monitor_callback,
            stream_api_output=stream_api_output,
            completion_label=f"[rounds] Round {round_number}: {actor} move ready.\n",
            cancel_event=cancel_event,
        )

    def generate_round_market_assessment(
        self,
        event: str,
        round_number: int,
        round_moves: list[dict[str, Any]],
        observable_history: list[dict[str, Any]],
        graph_nodes: list[dict[str, Any]],
        mode: str = "fast",
        language: str = "default",
        monitor_callback: Callable[[str], None] | None = None,
        stream_api_output: bool = True,
        cancel_event: threading.Event | None = None,
    ) -> RoundMarketAssessment:
        model = self.high_quality_model if mode == "high_quality" else self.default_model
        user_payload = {
            "event": event,
            "round_number": round_number,
            "output_language": self._language_instruction(language),
            "moves_this_round": round_moves,
            "observable_history": observable_history,
            "interaction_graph_nodes": graph_nodes,
        }
        self._check_cancel(cancel_event, monitor_callback, f"before round {round_number} referee")
        return self._structured_response(
            model=model,
            schema_model=RoundMarketAssessment,
            schema_name="round_market_assessment",
            messages=[
                {"role": "system", "content": ROUND_REFEREE_SYSTEM_INSTRUCTION},
                {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
            ],
            tools=None,
            monitor_callback=monitor_callback,
            stream_api_output=stream_api_output,
            completion_label=f"[rounds] Round {round_number}: market assessment ready.\n",
            cancel_event=cancel_event,
        )

    def generate_round_final_synthesis(
        self,
        event: str,
        rounds_record: list[dict[str, Any]],
        actors: list[dict[str, Any]] | None = None,
        mode: str = "fast",
        language: str = "default",
        monitor_callback: Callable[[str], None] | None = None,
        stream_api_output: bool = True,
        cancel_event: threading.Event | None = None,
    ) -> RoundFinalSynthesis:
        model = self.high_quality_model if mode == "high_quality" else self.default_model
        user_payload = {
            "event": event,
            "output_language": self._language_instruction(language),
            "actors": actors or [],
            "rounds": rounds_record,
        }
        self._check_cancel(cancel_event, monitor_callback, "before round final synthesis")
        return self._structured_response(
            model=model,
            schema_model=RoundFinalSynthesis,
            schema_name="round_final_synthesis",
            messages=[
                {"role": "system", "content": ROUND_FINAL_SYSTEM_INSTRUCTION},
                {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
            ],
            tools=None,
            monitor_callback=monitor_callback,
            stream_api_output=stream_api_output,
            completion_label="[rounds] Final synthesis ready.\n",
            cancel_event=cancel_event,
        )

    def generate_scenario_branches(
        self,
        event: str,
        comparison: MultiCompanyComparison,
        interaction_graph: InteractionGraph,
        round_simulation: RoundSimulation,
        mode: str = "fast",
        language: str = "default",
        monitor_callback: Callable[[str], None] | None = None,
        stream_api_output: bool = True,
        cancel_event: threading.Event | None = None,
    ) -> ScenarioBranches:
        model = self.high_quality_model if mode == "high_quality" else self.default_model
        self._emit(monitor_callback, "\n[scenario-branches 1/3] Preparing scenario branch request.\n")
        user_payload = {
            "event": event,
            "output_language": self._language_instruction(language),
            "comparison": comparison.model_dump(mode="json"),
            "interaction_graph": interaction_graph.model_dump(mode="json"),
            "round_simulation": round_simulation.model_dump(mode="json"),
            "scenario_requirements": {
                "purpose": "compare alternate value-chain states",
                "must_discuss": [
                    "bottleneck movement",
                    "bargaining power shifts",
                    "supply or capacity flow changes",
                    "demand pressure changes",
                    "policy or external constraints when relevant",
                ],
            },
        }
        self._emit(monitor_callback, f"[scenario-branches 2/3] Selected model: {model}.\n")
        self._check_cancel(cancel_event, monitor_callback, "before scenario branches API request")
        return self._structured_response(
            model=model,
            schema_model=ScenarioBranches,
            schema_name="scenario_branches",
            messages=[
                {"role": "system", "content": SCENARIO_BRANCH_SYSTEM_INSTRUCTION},
                {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
            ],
            tools=None,
            monitor_callback=monitor_callback,
            stream_api_output=stream_api_output,
            completion_label="[scenario-branches 3/3] Scenario branches validated and ready.\n",
            cancel_event=cancel_event,
        )

    def answer_question(
        self,
        question: str,
        digest: str,
        history: list[dict[str, str]] | None = None,
        focus_note: str = "",
        language: str = "default",
        monitor_callback: Callable[[str], None] | None = None,
        cancel_event: threading.Event | None = None,
    ) -> AnalystAnswer:
        """Answer a question about a finished run, grounded in its digest."""
        self._emit(monitor_callback, f"\n[qa 1/2] Question received ({len(question)} chars).\n")
        # The digest goes in its own system message and stays byte-identical across a
        # conversation, so prompt caching covers it from the second question onward.
        messages = [
            {"role": "system", "content": ANALYST_QA_SYSTEM_INSTRUCTION},
            {"role": "system", "content": f"SIMULATION DIGEST\n\n{digest}"},
        ]
        if focus_note:
            messages.append({"role": "system", "content": focus_note})
        for turn in (history or [])[-6:]:
            role = "assistant" if str(turn.get("role")) == "assistant" else "user"
            content = str(turn.get("content", "")).strip()
            if content:
                messages.append({"role": role, "content": content[:1500]})
        messages.append({"role": "user", "content": question})
        self._check_cancel(cancel_event, monitor_callback, "before Q&A API request")
        return self._structured_response(
            model=self.default_model,
            schema_model=AnalystAnswer,
            schema_name="analyst_answer",
            messages=messages,
            tools=None,
            monitor_callback=monitor_callback,
            stream_api_output=False,
            completion_label="[qa 2/2] Answer ready.\n",
            cancel_event=cancel_event,
        )

    def match_equivalent_event(
        self,
        new_event: str,
        candidate_events: list[str],
        language: str = "default",
        monitor_callback: Callable[[str], None] | None = None,
        cancel_event: threading.Event | None = None,
    ) -> EventMatch:
        self._emit(monitor_callback, f"\n[event-match 1/2] Comparing prompt against {len(candidate_events)} previous events.\n")
        user_payload = {
            "new_event": new_event,
            "previous_events": [{"index": i, "event": text} for i, text in enumerate(candidate_events)],
        }
        self._check_cancel(cancel_event, monitor_callback, "before event similarity API request")
        return self._structured_response(
            model=self.default_model,
            schema_model=EventMatch,
            schema_name="event_match",
            messages=[
                {"role": "system", "content": EVENT_SIMILARITY_SYSTEM_INSTRUCTION},
                {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
            ],
            tools=None,
            monitor_callback=monitor_callback,
            stream_api_output=False,
            completion_label="[event-match 2/2] Event similarity check complete.\n",
            cancel_event=cancel_event,
        )

    def discover_related_companies(
        self,
        event: str,
        min_count: int = 5,
        max_count: int = 8,
        language: str = "default",
        monitor_callback: Callable[[str], None] | None = None,
        cancel_event: threading.Event | None = None,
    ) -> CompanyDiscoveryResponse:
        self._emit(monitor_callback, f"\n[discovery 1/2] Selecting {min_count}-{max_count} companies for the event.\n")
        user_payload = {
            "event": event,
            "min_count": min_count,
            "max_count": max_count,
            "output_language": self._language_instruction(language),
        }
        self._check_cancel(cancel_event, monitor_callback, "before company discovery API request")
        return self._structured_response(
            model=self.default_model,
            schema_model=CompanyDiscoveryResponse,
            schema_name="company_discovery",
            messages=[
                {"role": "system", "content": COMPANY_DISCOVERY_SYSTEM_INSTRUCTION},
                {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
            ],
            tools=None,
            monitor_callback=monitor_callback,
            stream_api_output=False,
            completion_label="[discovery 2/2] Company selection complete.\n",
            cancel_event=cancel_event,
        )

    def discover_key_competitors(
        self,
        companies: list[str],
        classifications_payload: dict[str, Any],
        event: str,
        per_company_max: int = 2,
        max_total: int = 4,
        language: str = "default",
        monitor_callback: Callable[[str], None] | None = None,
        cancel_event: threading.Event | None = None,
    ) -> CompetitorLinkResponse:
        self._emit(monitor_callback, "\n[competitors 1/2] Linking key competitors of the selected companies.\n")
        user_payload = {
            "selected_companies": companies,
            "classifications": classifications_payload,
            "event": event,
            "per_company_max": per_company_max,
            "max_total": max_total,
            "output_language": self._language_instruction(language),
        }
        self._check_cancel(cancel_event, monitor_callback, "before competitor link API request")
        return self._structured_response(
            model=self.default_model,
            schema_model=CompetitorLinkResponse,
            schema_name="competitor_links",
            messages=[
                {"role": "system", "content": COMPETITOR_LINK_SYSTEM_INSTRUCTION},
                {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
            ],
            tools=None,
            monitor_callback=monitor_callback,
            stream_api_output=False,
            completion_label="[competitors 2/2] Competitor linking complete.\n",
            cancel_event=cancel_event,
        )

    def discover_ecosystem_clusters(
        self,
        event: str,
        existing_actors: list[str],
        max_clusters: int = 3,
        language: str = "default",
        monitor_callback: Callable[[str], None] | None = None,
        cancel_event: threading.Event | None = None,
    ) -> EcosystemClusterResponse:
        self._emit(monitor_callback, "\n[ecosystem 1/2] Mapping adjacent sectors hit by the event.\n")
        user_payload = {
            "event": event,
            "existing_actors": existing_actors,
            "max_clusters": max_clusters,
            "output_language": self._language_instruction(language),
        }
        self._check_cancel(cancel_event, monitor_callback, "before ecosystem discovery API request")
        return self._structured_response(
            model=self.default_model,
            schema_model=EcosystemClusterResponse,
            schema_name="ecosystem_clusters",
            messages=[
                {"role": "system", "content": ECOSYSTEM_DISCOVERY_SYSTEM_INSTRUCTION},
                {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
            ],
            tools=None,
            monitor_callback=monitor_callback,
            stream_api_output=False,
            completion_label="[ecosystem 2/2] Ecosystem cluster mapping complete.\n",
            cancel_event=cancel_event,
        )

    def categorize_companies_into_clusters(
        self,
        company_names: list[str],
        event: str,
        mode: str = "fast",
        monitor_callback: Callable[[str], None] | None = None,
        cancel_event: threading.Event | None = None,
    ) -> ClusterClassificationResponse:
        model = self.default_model
        self._emit(monitor_callback, "\n[clustering 1/3] Categorizing companies into clusters.\n")
        user_payload = {
            "company_names": company_names,
            "event": event,
        }
        self._check_cancel(cancel_event, monitor_callback, "before company categorization API request")
        result = self._structured_response(
            model=model,
            schema_model=ClusterClassificationResponse,
            schema_name="company_categorization",
            messages=[
                {"role": "system", "content": COMPANY_CATEGORIZATION_SYSTEM_INSTRUCTION},
                {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
            ],
            tools=None,
            monitor_callback=monitor_callback,
            stream_api_output=False,
            completion_label="[clustering 3/3] Company categorization complete.\n",
            cancel_event=cancel_event,
        )
        # normalize_schema_keys rewrites every dict key to snake_case, which mangles
        # company-name keys ("SK hynix" -> "sk_hynix"); map them back to the input names.
        original_by_token = {self._company_key(name): name for name in company_names}
        remapped = {
            original_by_token.get(self._company_key(key), key): value
            for key, value in result.classifications.items()
        }
        missing = [name for name in company_names if name not in remapped]
        if missing:
            self._emit(monitor_callback, f"[clustering] no classification returned for: {missing}\n")
        return ClusterClassificationResponse(classifications=remapped)

    @staticmethod
    def _company_key(name: str) -> str:
        return "".join(ch for ch in name.casefold() if ch.isalnum())

    def generate_consensus_simulation(
        self,
        sector: str,
        stage: str,
        companies: list[str],
        event: str,
        macro_context: MacroContext,
        behavior_framework: BehaviorFramework,
        sector_display: str | None = None,
        stage_display: str | None = None,
        company_profiles: list[dict[str, Any]] | None = None,
        member_roles: dict[str, str] | None = None,
        mode: str = "fast",
        language: str = "default",
        monitor_callback: Callable[[str], None] | None = None,
        stream_api_output: bool = True,
        cancel_event: threading.Event | None = None,
    ) -> SimulationResponse:
        model = self.high_quality_model if mode == "high_quality" else self.default_model
        self._emit(
            monitor_callback,
            f"\n[consensus 1/3] Generating consensus simulation for cluster {sector} ({stage}) containing {companies}.\n",
        )
        user_payload = {
            "sector": sector,
            "sector_label": sector_display or sector,
            "value_chain_stage": stage,
            "value_chain_stage_label": stage_display or stage,
            "companies": companies,
            "company_profiles": company_profiles or [],
            "member_roles": member_roles or {},
            "event": event,
            "output_language": self._language_instruction(language),
            # Shared context is repeated for every consensus actor, so only the parts the
            # consensus prompt actually reasons over are sent (not indicators/trends/evidence).
            "context_bundle": self._compact_shared_context(macro_context, behavior_framework),
        }
        self._check_cancel(cancel_event, monitor_callback, "before consensus simulation API request")
        return self._structured_response(
            model=model,
            schema_model=SimulationResponse,
            schema_name="consensus_simulation",
            messages=[
                {"role": "system", "content": CONSENSUS_SIMULATION_SYSTEM_INSTRUCTION},
                {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
            ],
            tools=None,
            monitor_callback=monitor_callback,
            stream_api_output=stream_api_output,
            completion_label="[consensus 3/3] Consensus simulation validated and ready.\n",
            cancel_event=cancel_event,
        )

    def _structured_response(
        self,
        model: str,
        schema_model: type[BaseModel],
        schema_name: str,
        messages: list[dict[str, str]],
        tools: list[dict[str, str]] | None,
        monitor_callback: Callable[[str], None] | None = None,
        stream_api_output: bool = True,
        completion_label: str | None = None,
        cancel_event: threading.Event | None = None,
    ) -> Any:
        last_error: Exception | None = None
        repair_note: str | None = None
        validation_retries = 0
        generic_retries = 0
        rate_limit_retries = 0
        chat_response_format_supported = True
        for attempt in range(6):
            try:
                self._check_cancel(cancel_event, monitor_callback, f"before {schema_name} request")
                self._emit(
                    monitor_callback,
                    f"\n[API] {schema_name} request started. model={model}, style={self.api_style}, "
                    f"timeout={self.timeout_seconds:.0f}s, stream={stream_api_output}\n",
                )
                # A repair note from a failed attempt rides along without mutating
                # the caller's message list.
                attempt_messages = (
                    messages + [{"role": "user", "content": repair_note}] if repair_note else messages
                )
                if self.api_style == "chat":
                    raw_text = self._chat_completion_text(
                        model=model,
                        messages=attempt_messages,
                        schema_name=schema_name,
                        schema=schema_model.model_json_schema(),
                        stream_api_output=stream_api_output,
                        monitor_callback=monitor_callback,
                        cancel_event=cancel_event,
                        include_response_format=chat_response_format_supported,
                    )
                else:
                    request_payload = {
                        "model": model,
                        "input": attempt_messages,
                        "text": {
                            "format": {
                                "type": "json_schema",
                                "name": schema_name,
                                "schema": schema_model.model_json_schema(),
                                "strict": False,
                            }
                        },
                    }
                    if tools:
                        request_payload["tools"] = tools
                    if stream_api_output:
                        response = self._stream_response(request_payload, monitor_callback, cancel_event)
                    else:
                        response = self.client.responses.create(**request_payload)
                    self._check_cancel(cancel_event, monitor_callback, f"after {schema_name} response")
                    raw_text = self._extract_text(response)
                self._emit(monitor_callback, f"\n[API] {schema_name} raw output received ({len(raw_text)} chars).\n")
                if not stream_api_output:
                    self._emit(monitor_callback, "[API raw output]\n")
                    self._emit(monitor_callback, raw_text)
                    self._emit(monitor_callback, "\n[/API raw output]\n")
                payload = normalize_schema_keys(self._parse_json(raw_text))
                payload = coerce_enum_values(payload, schema_model.model_json_schema())
                validated = schema_model.model_validate(payload)
                self._emit(monitor_callback, f"[API] {schema_name} schema validation passed.\n")
                if completion_label:
                    self._emit(monitor_callback, completion_label)
                return validated
            except (ValidationError, json.JSONDecodeError, OpenAIServiceError) as exc:
                last_error = exc
                self._emit(monitor_callback, f"\n[API] {schema_name} validation/parsing failed: {exc}\n")
                if validation_retries < 2:
                    validation_retries += 1
                    # Retrying the identical request just reproduces a deterministic
                    # omission, so tell the model exactly what failed.
                    repair_note = (
                        "Your previous reply did not satisfy the schema:\n"
                        f"{str(exc)[:1200]}\n"
                        "Return the SAME content again as valid JSON with every listed "
                        "problem fixed. Include every required field on every list item."
                    )
                    self._emit(
                        monitor_callback,
                        f"[API] Retrying {schema_name} with the validation errors "
                        f"({validation_retries}/2)...\n",
                    )
                    time.sleep(0.5)
                    continue
                break
            except SimulationCancelledError:
                raise
            except MissingApiKeyError:
                raise
            except Exception as exc:
                last_error = exc
                if self._is_authentication_error(str(exc)):
                    raise MissingApiKeyError(
                        "AI API 키 인증에 실패했습니다. 운영자는 배포 환경의 "
                        "OPENAI_API_KEY가 올바른지 확인해 주세요."
                    ) from exc
                if "timed out" in str(exc).lower() or "timeout" in str(exc).lower():
                    raise OpenAIServiceError(
                        f"OpenAI request timed out after {self.timeout_seconds:.0f} seconds. "
                        "Try Fast mode, a shorter event description, or run again later."
                    ) from exc
                if self._is_request_too_large(str(exc)):
                    raise OpenAIServiceError(
                        f"A single request exceeds the provider's token limit for model {model}. "
                        "Select fewer companies, or switch to a model/provider with higher token limits."
                    ) from exc
                if self.api_style == "chat" and any(
                    marker in str(exc).lower() for marker in ("response_format", "json_schema")
                ):
                    # Some compatible providers reject structured-output parameters; the prompts
                    # already demand JSON-only output, so retry relying on prompt + validation.
                    chat_response_format_supported = False
                    self._emit(
                        monitor_callback,
                        "\n[API] Provider rejected response_format; retrying with prompt-only JSON.\n",
                    )
                is_rate_limit, is_daily_quota, retry_delay = self._rate_limit_info(str(exc))
                if is_rate_limit:
                    if is_daily_quota:
                        if "insufficient_quota" in str(exc).lower() or "credit" in str(exc).lower():
                            raise OpenAIServiceError(
                                "The API account is out of credits, so no call can succeed. "
                                "Add credits, or switch provider in .env "
                                "(OPENAI_BASE_URL + OPENAI_API_KEY) and pick that provider's model."
                            ) from exc
                        raise OpenAIServiceError(
                            f"Daily free-tier quota is exhausted for model {model}. "
                            "Pick a different model in the UI or .env (each model has its own daily limit), "
                            "or wait for the daily reset."
                        ) from exc
                    if rate_limit_retries < 3:
                        rate_limit_retries += 1
                        wait_seconds = min(max(retry_delay, 5.0), 60.0)
                        self._emit(
                            monitor_callback,
                            f"\n[API] Rate limited; waiting {wait_seconds:.0f}s before retry "
                            f"{rate_limit_retries}/3.\n",
                        )
                        deadline = time.time() + wait_seconds
                        while time.time() < deadline:
                            self._check_cancel(cancel_event, monitor_callback, "rate limit wait")
                            time.sleep(min(1.0, max(0.0, deadline - time.time())))
                        continue
                    break
                self._emit(monitor_callback, f"\n[API] {schema_name} request failed: {exc}\n")
                if generic_retries == 0:
                    generic_retries += 1
                    self._emit(monitor_callback, f"[API] Retrying {schema_name} once...\n")
                    time.sleep(0.5)
                    continue
                break

        raise OpenAIServiceError(f"OpenAI response failed validation: {last_error}") from last_error

    @staticmethod
    def _is_authentication_error(message: str) -> bool:
        text = str(message or "").casefold()
        return any(
            marker in text
            for marker in (
                "invalid_api_key",
                "incorrect api key",
                "authenticationerror",
                "error code: 401",
                "status code: 401",
            )
        )

    def _chat_completion_text(
        self,
        model: str,
        messages: list[dict[str, str]],
        schema_name: str,
        schema: dict[str, Any],
        stream_api_output: bool,
        monitor_callback: Callable[[str], None] | None,
        cancel_event: threading.Event | None,
        include_response_format: bool = True,
    ) -> str:
        # Compatible providers do not always enforce response_format, so the schema also
        # goes into the prompt; otherwise the model has no way to know the expected fields.
        compact_schema = self._strip_schema_titles(schema)
        schema_message = {
            "role": "system",
            "content": (
                "Return ONLY one JSON object that validates against this JSON Schema. "
                "Use exactly these fields; no extra keys, no wrapper object, no prose:\n"
                + json.dumps(compact_schema, ensure_ascii=False)
            ),
        }
        request_payload: dict[str, Any] = {"model": model, "messages": [*messages, schema_message]}
        if include_response_format:
            request_payload["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": schema_name, "schema": compact_schema, "strict": False},
            }
        if stream_api_output:
            try:
                chunks: list[str] = []
                stream = self.client.chat.completions.create(**request_payload, stream=True)
                for chunk in stream:
                    self._check_cancel(cancel_event, monitor_callback, "streaming chat response")
                    choices = getattr(chunk, "choices", None) or []
                    delta = getattr(choices[0].delta, "content", None) if choices else None
                    if delta:
                        chunks.append(delta)
                        self._emit(monitor_callback, delta)
                if chunks:
                    return "".join(chunks)
                self._emit(monitor_callback, "\n[API] Chat stream returned no text; retrying without streaming.\n")
            except Exception as exc:
                if isinstance(exc, SimulationCancelledError):
                    raise
                self._emit(
                    monitor_callback,
                    f"\n[API] Chat streaming failed, falling back to non-stream request: {exc}\n",
                )
                self._check_cancel(cancel_event, monitor_callback, "before chat non-stream fallback")
        response = self.client.chat.completions.create(**request_payload)
        choices = getattr(response, "choices", None) or []
        content = getattr(choices[0].message, "content", None) if choices else None
        if not content:
            raise OpenAIServiceError("Chat completion response did not include text output.")
        return content

    @staticmethod
    def _strip_schema_titles(schema: Any) -> Any:
        """Drop pydantic's auto-generated title keys; they only cost prompt tokens."""
        if isinstance(schema, dict):
            return {
                key: OpenAIClient._strip_schema_titles(value)
                for key, value in schema.items()
                if key != "title"
            }
        if isinstance(schema, list):
            return [OpenAIClient._strip_schema_titles(item) for item in schema]
        return schema

    def _stream_response(
        self,
        request_payload: dict[str, Any],
        monitor_callback: Callable[[str], None] | None,
        cancel_event: threading.Event | None,
    ) -> Any:
        try:
            with self.client.responses.stream(**request_payload) as stream:
                for event in stream:
                    self._check_cancel(cancel_event, monitor_callback, "streaming response")
                    event_type = getattr(event, "type", "")
                    if event_type == "response.output_text.delta":
                        delta = getattr(event, "delta", "")
                        if delta:
                            self._emit(monitor_callback, delta)
                    elif event_type == "response.output_text.done":
                        self._emit(monitor_callback, "\n[stream] response.output_text.done\n")
                    elif event_type in {
                        "response.created",
                        "response.in_progress",
                        "response.web_search_call.in_progress",
                        "response.web_search_call.searching",
                        "response.web_search_call.completed",
                        "response.completed",
                    }:
                        self._emit(monitor_callback, f"\n[stream] {event_type}\n")
                    elif event_type:
                        self._emit(monitor_callback, f"\n[stream] {event_type}\n")
                    elif "error" in event_type:
                        self._emit(monitor_callback, f"\n[stream] {event_type}: {event}\n")
                return stream.get_final_response()
        except Exception as exc:
            if isinstance(exc, SimulationCancelledError):
                raise
            self._emit(
                monitor_callback,
                f"\n[API] Streaming failed, falling back to non-stream request: {exc}\n",
            )
            self._check_cancel(cancel_event, monitor_callback, "before non-stream fallback")
            return self.client.responses.create(**request_payload)

    @staticmethod
    def _compact_shared_context(
        macro_context: MacroContext, behavior_framework: BehaviorFramework
    ) -> dict[str, Any]:
        """Slim macro/behavior view for calls that repeat per actor."""
        return {
            "macro_context": {
                "summary": macro_context.summary,
                "risks": macro_context.risks,
            },
            "behavior_framework": {
                "scenario_type": behavior_framework.scenario_type,
                "principles": behavior_framework.principles,
            },
        }

    @staticmethod
    def _compact_graph_payload(interaction_graph: InteractionGraph) -> dict[str, Any]:
        """Graph view for round prompts, which only reference node labels/ids."""
        return {
            "event_summary": interaction_graph.event_summary,
            "nodes": [{"id": node.id, "label": node.label} for node in interaction_graph.nodes],
            "bottleneck_nodes": interaction_graph.bottleneck_nodes,
            "leverage_shifts": interaction_graph.leverage_shifts,
        }

    @staticmethod
    def _is_request_too_large(error_text: str) -> bool:
        """A single request over the provider's per-request token cap can never succeed by retrying."""
        lowered = error_text.lower()
        return "request too large" in lowered or "error code: 413" in lowered or "'code': 413" in lowered

    @staticmethod
    def _rate_limit_info(error_text: str) -> tuple[bool, bool, float]:
        """Classify a provider error: (is_rate_limit, is_unrecoverable, suggested_retry_seconds).

        The second flag means "waiting will not help": a daily quota that has not
        reset, or an account with no credits. Both arrive as 429s alongside ordinary
        per-minute throttling, and retrying them just burns minutes per call.
        """
        lowered = error_text.lower()
        is_rate_limit = (
            "resource_exhausted" in lowered
            or "rate limit" in lowered
            or "rate_limit_exceeded" in lowered
            or "error code: 429" in lowered
            or "'code': 429" in lowered
        )
        if not is_rate_limit:
            return False, False, 0.0
        # Billing exhaustion is permanent until the user tops up — never retry it.
        out_of_credit = (
            "insufficient_quota" in lowered
            or "credit_balance_exhausted" in lowered
            or "no credits remaining" in lowered
            or "exceeded your current quota" in lowered
            or "billing" in lowered
        )
        is_daily_quota = (
            out_of_credit or "perday" in lowered.replace(" ", "") or "per day" in lowered
        )
        delay = 0.0
        match = re.search(r"(?:retry|try again) in ([0-9.]+)m?s", lowered)
        if match is None:
            match = re.search(r"retrydelay[^0-9]*([0-9.]+)", lowered)
        if match:
            try:
                delay = float(match.group(1))
            except ValueError:
                delay = 0.0
        return True, is_daily_quota, delay

    @staticmethod
    def _extract_text(response: Any) -> str:
        output_text = getattr(response, "output_text", None)
        if output_text:
            return output_text

        chunks: list[str] = []
        for item in getattr(response, "output", []) or []:
            for content in getattr(item, "content", []) or []:
                text = getattr(content, "text", None)
                if text:
                    chunks.append(text)

        if not chunks:
            raise OpenAIServiceError("OpenAI response did not include text output.")
        return "\n".join(chunks)

    @staticmethod
    def _parse_json(raw_text: str) -> Any:
        text = raw_text.strip()
        fence_match = re.search(r"```(?:json)?\s*(.*?)```", text, flags=re.DOTALL | re.IGNORECASE)
        if fence_match:
            text = fence_match.group(1).strip()
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            # Weaker models (and any non-OpenAI provider without strict structured
            # output) often narrate before the JSON. Pull out the first balanced
            # object rather than discarding an otherwise valid answer.
            extracted = OpenAIClient._extract_json_object(text)
            if extracted is None:
                raise
            return json.loads(extracted)

    @staticmethod
    def _extract_json_object(text: str) -> str | None:
        """First top-level {...} block, ignoring braces inside strings."""
        start = text.find("{")
        while start != -1:
            depth = 0
            in_string = False
            escaped = False
            for index in range(start, len(text)):
                char = text[index]
                if in_string:
                    if escaped:
                        escaped = False
                    elif char == "\\":
                        escaped = True
                    elif char == '"':
                        in_string = False
                    continue
                if char == '"':
                    in_string = True
                elif char == "{":
                    depth += 1
                elif char == "}":
                    depth -= 1
                    if depth == 0:
                        return text[start : index + 1]
            start = text.find("{", start + 1)
        return None

    @staticmethod
    def _emit(callback: Callable[[str], None] | None, message: str) -> None:
        if callback:
            callback(message)

    @staticmethod
    def _check_cancel(
        cancel_event: threading.Event | None,
        monitor_callback: Callable[[str], None] | None,
        stage: str,
    ) -> None:
        if cancel_event and cancel_event.is_set():
            OpenAIClient._emit(monitor_callback, f"\n[cancel] Stop requested during {stage}.\n")
            raise SimulationCancelledError("Simulation stopped by user.")

    @staticmethod
    def _language_instruction(language: str) -> str:
        if language == "english":
            return "Write all user-facing fields in English."
        return (
            "EVERY free-text field is user-facing — including list items such as "
            "leverage_shifts, unknowns, bottlenecks, watch_items, and trigger conditions. "
            "Write them all in the same language as the event (otherwise Korean); never mix "
            "languages within one response. Keep proper nouns, company names, and tickers as-is."
        )
