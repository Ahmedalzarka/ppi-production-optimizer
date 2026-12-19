# Input contract and calculations

The script reads UTF-8 JSON. Use the following shape (example only; never treat example inventory as current or confirmed):

```json
{
  "rules": {
    "quantity_basis": "nominal",
    "gsm_basis": "commercial",
    "tolerance_below_pct": 3,
    "tolerance_above_pct": 0,
    "layers": [3],
    "glue_gsm_by_layers": {"3": 100},
    "rotation_allowed": true,
    "edge_trim_cm": 0,
    "kerf_cm": 0,
    "glue_stock_kg": 5000,
    "glue_applied_multiplier": 1,
    "time_limit_seconds": 30
  },
  "orders": [
    {"id":"001","market":"local","width_cm":60,"length_cm":65,"grade":27,"tons":5,"priority":1},
    {"id":"002","market":"export","width_cm":61,"length_cm":63,"grade":27,"tons":5,"priority":1,"allowed_types":["مانيلا رمادي"]}
  ],
  "rolls": [
    {"id":"60-01","type":"مانيلا رمادي","gsm":400,"width_cm":60,"kg":5000},
    {"id":"60-02","type":"مانيلا رمادي","gsm":400,"width_cm":60,"kg":5000},
    {"id":"60-03","type":"مانيلا رمادي","gsm":400,"width_cm":60,"kg":5000},
    {"id":"65-01","type":"مانيلا رمادي","gsm":400,"width_cm":65,"kg":10000},
    {"id":"65-02","type":"مانيلا رمادي","gsm":400,"width_cm":65,"kg":10000},
    {"id":"65-03","type":"مانيلا رمادي","gsm":400,"width_cm":65,"kg":10000},
    {"id":"65-04","type":"مانيلا رمادي","gsm":300,"width_cm":65,"kg":10000}
  ]
}
```

- Required rules: quantity_basis ("nominal" or "actual"), gsm_basis ("commercial" or "grade"), tolerance_below_pct, tolerance_above_pct, layers (positive allowed counts), glue_gsm_by_layers (retained total adhesive GSM keyed by paper layer count, including zero for 1 layer), rotation_allowed, edge_trim_cm (total across both edges), kerf_cm (between lanes). Specify zero only as a confirmed rule or demo assumption. Optional glue_stock_kg, glue_applied_multiplier (wet/applied kg / retained kg >=1, default 1 with caveat), time_limit_seconds, max_candidates, max_roll_width_cm, min_roll_width_cm, max_lanes.
- Each order has id, required market ("local" or "export"; no default), width_cm, length_cm, grade (integer), exactly one of tons or pallets, optional priority (higher integer = higher priority), allowed_types, first_types, last_types, layer_counts, rotation_allowed, tolerance overrides. If product needs an exact ordered recipe, use "recipes": [[{"type":"...", "gsm":400}, {"type":"...", "gsm":600}]]; each inner list is in machine order, alternatives permitted. The program applies allowed/face constraints as well. Encode internal positions/complex machine constraints in recipe alternatives or prefilter; if impossible to encode, flag for manual review. Due dates map to priorities in consultation with user; the engine does not schedule clock time.
- Each roll has unique id, type, gsm, width_cm, kg (available physical net paper). Do not apply 900 kg/commercial ton to raw materials unless the stock source explicitly uses that unit; standard metric tonnes are 1000 kg. Optional cost_per_ton (per 1000 physical kg), aggregate=true (group only; no physical roll identifiers). Do not mix aggregate and individual stock on the same type/GSM/width. Aggregate stock ignores simultaneous roll availability and must be reviewed before execution.
- Adhesive stock optional. If none, planned glue consumption is reported but not checked. Wet-to-dry multiplier must be confirmed; the kg difference represents nonretained glue mass, not paper waste. Paper cutting model covers only width trim, configured edge trim and interlane kerf, no unconfirmed startup, splice, moisture, or mechanical waste. If such losses are known, add them conservatively to available-stock reservations or rework model before approval; distinguish estimated versus real losses.
- Roll feed assumes roll changes/splices are possible at the calculated lengths, with no minimum remainder/continuous-run constraint. Individual rolls cannot feed more than one layer at a given time. Roll allocations may switch between positions only at nonoverlapping intervals; confirm machine permits this. Otherwise restrict recipes/roll availability or manually schedule guaranteed compatible rolls, and do not release without a feasible check. All reported starting/remaining weights are net paper, not core.
- Market convention: local = 900 physical kg/commercial ton and 22.5 nominal kg/pallet; export = 1000 physical kg/ton and 25 nominal kg/pallet. Both have 40 pallets per commercial ton. The market is required even when the order is given directly in pallets.
- Nominal tons: exact requested pallets = order tons × 40; require integer pallet quantity or an explicit user-approved rounding decision. Actual tons: aim for at least order tons × market_ton_kg shipped in complete pallets; allow unavoidable overshoot of less than or equal to one largest candidate pallet. Explicit pallets override quantity basis. Example: 15 local tons means 600 nominal pallets or 13,500 actual kg, and 15 export tons means 600 nominal pallets or 15,000 actual kg. Distinguish nominal equivalents from actual weight; actual pallet weight comes from the material recipe.
- Do not confuse total paper layers with total components (paper + adhesive interfaces). Adhesive interfaces = number of papers minus one; default even allocation of glue between interfaces, report as a provisional distribution unless confirmed.

## Equations

Let W,L in cm, grade n (standard 70×100 has n sheets per nominal pallet). Let T = 900 kg for local or 1000 kg for export; P = T/40 kg per nominal pallet; B = P×1000 g (22,500 or 25,000). Apply these per order.
- Area A = W×L/10000 m². N = floor(n×7000/(W×L)); if N=0, unsupported.
- Commercial sheet target = B/N g; commercial target GSM = floor((B/N)/A).
- Underlying grade GSM = B/(n×0.7); physical grade-based sheet = grade GSM×A. If gsm_basis=grade, target GSM=floor(underlying grade GSM), not the rounded-pallet commercial target. Show both where noticeably different.
- G = sum paper GSM + total retained adhesive GSM. Produced sheet g = G×A; palette kg = N×G×A/1000. Target and actual pallets can weigh differently. Grade/N stays fixed for a given order.
- Choose actual roll width R, crosswise dimension C, machine-direction length D; permit swap if rotation is allowed. Lanes k=floor((R-edge_trim+kerf)/(C+kerf)), capped by max_lanes if configured. Reject k=0. Width used=k×C; theoretical trim fraction=1-k×C/R (includes edge trim and interlane kerf).
- Whole cuts y must make enough sheets for x whole pallets, 0 <= k×y-N×x <= k-1. Extra good sheets are not discarded trim.
- Gross web area = R×D×y/10000; good area = k×C×D×y/10000. For each paper layer with GSM g: used kg=g×gross area/1000; trim=g×(gross-good)/1000; good product kg=used-trim. Applied adhesive uses gross area × glue GSM × multiplier/1000; retained trim glue uses gross-good area. Delivered kg from full pallets is distinct from extra sheets, trim, and nonretained glue.
- Per roll: before − used = after; used − trim = good paper, including any extra sheets. A roll reused later starts at its previous ending weight. Global remaining = initial − all used. Do not subtract trim twice.

## Optimization and interpretation

Integer pallet/cut variables; linear stock constraints for all orders and all candidate batches. Each roll allocation per batch is limited to one full layer's consumption and shared globally so one physical roll cannot feed simultaneous positions. The solver fills layer timelines by assigning each roll to at most one position at any instant, with possible mid-run splices; aggregate stock cannot certify this. It does not optimize detailed machine schedule/changeover times, startup waste or product structural performance; validate with production. Enumerate one canonical internal paper ordering for equivalent recipes unless exact recipes/face constraints apply; first/last faces remain respected.

Objectives in lexicographic order: minimize unmet quantity by descending priority (normalized by requested quantities); minimize excess kg on actual-weight orders; minimize GSM deviation, then gross trim kg, then stock fraction used per type/GSM/width (preserve scarce groups), then known cost (only if complete), then batch count. Equal GSM/waste cuts 60 or 65 should favor the more plentiful usable group without jeopardizing other orders. If a solver stage stops at time limit, keep feasible incumbent if present and mark plan not proven optimal. No feasible plan or missing/invalid data is an exception, not authorization to relax rules.

Output JSON contains assumptions/warnings, order targets and fulfillment, market and nominal ton/pallet weights, actual kg and market-ton equivalents, batches and cut layouts, ordered paper layer feeds, per-roll balance ledger, stock totals and exceptions. Group commercial-ton totals by market (totals.by_market); only combine physical kg across markets. Do not add local and export tons as if the two units have equal mass. Use full precision for reconciliation; round only presentation (grams to 2-3 decimals, kg to 2-3, percent to 2). Arabic display labels in SKILL.md. Output is a proposed plan, not stock mutation.
