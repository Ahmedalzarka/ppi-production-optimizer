---
name: ppi-production-optimizer
description: Plan multiple Egyptian investment-cardboard production orders for Pioneer Paper Industries (PPI) together against available roll inventory. Use for نمرة الكرتون الاستثماري، أوامر تشغيل، رصيد المخزن، مقاسات الشيت، تركيبات طبقات الورق واللصق، اختيار عرض البكرة، الهالك، الباقي في البكرة، توزيع الخامات على عدة أوردرات، or Arabic Excel production and consumption plans.
---

# PPI | تخطيط أوامر التشغيل

Produce a concise, Arabic, user-friendly recommended plan for all orders together. Never optimize independently against the same initial inventory, invent stock, or imply that a proposed plan has been executed.

## 1. Collect and validate inputs

- Accept a list/table, Excel, CSV, photo or free text. Extract and normalize Arabic numerals, cm, grams/m² (GSM), kg and metric tons. Preserve source order and roll identifiers. Verify ambiguous OCR and totals; do not reuse old stock without confirmation.
- Orders: unique order ID, two dimensions in cm, نمرة, requested tons or pallets, optional product/face requirements, priority and due date.
- Stock: paper type, GSM, roll width in cm, unique roll ID and actual available **net paper weight** in kg (not gross with core). If only a stock group is known, use its type/GSM/width/total kg explicitly as aggregate data; never invent individual roll weights or number of rolls. Report group balances and request roll-level data before releasing a physical work order.
- Ask once, together, for essential unknown production settings: acceptable GSM tolerance above/below, tons as nominal 40 pallets/ton versus actual finished product mass, available paper-layer counts and glue GSM for each count, rotation permitted, and face/sequence restrictions if applicable. Confirm roll changes/splices and whether edge trim, kerf or other loss apply. Treat unconfirmed settings as provisional and label any demo assumptions; do not stop a clearly requested what-if.
- With three paper layers the established example is 100 GSM **total** adhesive (50 + 50 if evenly distributed); do not extrapolate to other layer counts without confirmation. Ask whether reported glue GSM is retained in finished sheet; wet adhesive stock may require a conversion factor. If glue inventory is unknown, show required consumption and flag not checked.
- Allow splitting an order across batches; same roll width for every paper layer within each batch. Require compatible paper faces/sequence for the requested product. Do not assume every grade/face is interchangeable.

## 2. Calculate and optimize

Read [references/contract.md](references/contract.md) for exact inputs, units, model assumptions and equations. Use the bundled deterministic optimizer, not mental arithmetic or one order at a time:

```bash
python3 <skill-dir>/scripts/plan.py input.json -o plan.json
```

Build input JSON from user data after validation; all quantities must be numeric and normalized. Use a Python environment with SciPy MILP. If unavailable, seek an available equivalent integer programming solver with the same constraints; if no solver is available, explicitly label any manual heuristic and verify the shared stock ledger. Never call an unverified heuristic the global optimum.

- Calculate standard grade GSM, sheets/pallet rounded down, commercial target sheet weight (25,000 / rounded count) and target GSM rounded down, distinguish target from underlying grade GSM. Do not recalculate fixed material GSM after rounding.
- Enumerate allowed **ordered** paper recipes, adhesive layers, width and feasible cut directions/lane counts; hold paper width identical within each batch. Apply configured tolerances and machine constraints.
- Allocate across all orders concurrently; use priorities (and due date if provided), then minimize weight mismatch, cutting waste, consumption pressure on scarce stock, optionally cost, and then batch count. Respect shared roll capacity, including multiple layers using the same material. For equivalent 60×65 cuts from 60 and 65 cm rolls, recommend 65 if it has larger usable balance and this does not harm other orders; cut 65 cm across and 60 cm along. Use narrower rolls for orders that need them.
- Handle full pallets and whole cuts; explain additional saleable sheets separately from trim waste. Preserve order sizes and report shortages honestly. Do not merge unlike recipes or change an order's product/grade without permission.
- Per roll: المستخدم = all material removed including trim and any surplus; الهالك = discarded trim (plus separately confirmed process waste); الباقي في البكرة = الرصيد قبل التشغيل − المستخدم. Never subtract waste twice. Account for rolls used in multiple batches, cumulative balances and simultaneous positions. For aggregate stock, explicitly state unavailable per-roll balances.
- Validate that consumption does not exceed any roll/pool; confirm paper layers, exact width, GSM bounds, cutting layout, weights, glue math and input vs output mass. Re-run all orders when changing orders or stock. Treat loss estimates as theoretical unless observed.

## 3. Present a short Arabic report

Always use simple Arabic. Show one portfolio table: الطلب | المقاس | النمرة | الكمية المطلوبة | الكمية المخططة | عرض البكر | الهالك (كجم) | الحالة. Then per batch provide:
- ترتيب الطبقات من الأولى للأخيرة (ورق: النوع/GSM، ثم اللصق بين الطبقات)، عرض البكر، اتجاه القص، عدد الشيتات في العرض، وعدد البالتات.
- GSM المطلوب/الناتج والفرق؛ وزن الشيت (جم)، عدد الشيتات في البالتة، وزن البالتة (كجم)، وزن المنتج الفعلي.
- Compact roll table: البكرة | الطبقة | الرصيد قبل (كجم) | المستخدم (كجم) | الهالك (كجم) | الباقي (كجم). Group-only if no roll weights; keep the cumulative stock report distinct.
- One sentence explaining why the chosen width/recipe wins; one actionable exceptions list for missing inputs, shortages, solver limitations, unverified adhesive stock or assumptions. If many orders, show key totals + individual batch details in Excel instead of flooding the chat.

On request (or for many orders where a workbook is more readable), follow the available spreadsheet and Library skills and export an RTL Arabic .xlsx with sheets: الطلبات، خطة التشغيل، ترتيب الطبقات والقص، استهلاك البكر، المخزون المتوقع، الطلبات المعلقة. Use actual solver output, include units and formulas for roll balance and totals, check totals and workbook readability. Provide the concise chat summary with the file link. No actual inventory write or reservation without explicit authorization and a confirmed system of record.

## 4. Release checklist

Mark the plan as **مقترح للمراجعة** unless production settings, stock and execution are confirmed. Confirm requested quantity basis and residual balances, and obtain approval before any real stock deduction. Report verified optimality only when solver status supports it; if time-limited, state that the result is a feasible recommendation, not proven optimal.
