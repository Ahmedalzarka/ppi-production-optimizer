# PPI | تخطيط الإنتاج

A reusable Agent Skill for Egyptian investment-cardboard production planning at Pioneer Paper Industries (PPI). It processes multiple orders against shared paper-roll inventory and returns concise Arabic production reports.

## الاستخدام

1. Download the repository using **Code → Download ZIP**.
2. Extract the archive and import the skill folder (the folder containing `SKILL.md`) into ChatGPT or another compatible Agent Skills environment. Keep `scripts/`, `references/`, `agents/` and `assets/` with it.
3. Invoke `ppi-production-optimizer` with your customer orders, current roll inventory, and production rules. Specify the market (`local` or `export`) for **each order**.

**مثال:** خطط أوردر محلي 60×65 سم نمرة 27 بكمية 5 أطنان، وأوردر تصدير 61×63 سم نمرة 27 بكمية 10 أطنان، وحدد أفضل عروض البكر وترتيب الطبقات والهالك والمستخدم والباقي لكل بكرة.

| نوع الأوردر | وزن الطن التجاري | وزن البالتة الاسمي | البالتات لكل طن |
|---|---:|---:|---:|
| محلي (`local`) | 900 كجم | 22.5 كجم | 40 |
| تصدير (`export`) | 1000 كجم | 25 كجم | 40 |

جميع أوزان المخزون والاستهلاك والهالك والباقي تُحسب بالكيلوجرام الفعلي. يمكن التخطيط لأوردرات محلية وتصدير معاً، مع فصل الحسابات والإجماليات حسب السوق.

## What it does

- Calculates sheets per pallet, target GSM and sheet weight in grams.
- Optimizes multiple orders jointly with common-width paper layers, cutting orientation and roll capacity.
- Prefers more abundant usable roll sizes when waste and specification fit are equivalent.
- Reports consumption, trim waste, remaining roll weights, shortages and proposed Arabic work orders.
- Supports Excel report generation in an environment with spreadsheet capabilities.

## Files and direct execution

- [SKILL.md](SKILL.md) — skill instructions.
- [references/contract.md](references/contract.md) — input schema, formulas, example and constraints.
- [scripts/plan.py](scripts/plan.py) — Python optimizer (requires NumPy and SciPy with MILP support).

```bash
python -m pip install numpy scipy
python scripts/plan.py input.json -o plan.json
```

The optimizer produces a **proposed** production plan, not a stock transaction. Trim waste is theoretical unless actual machine losses are supplied. Do not release a plan without confirming machine settings, inventory and weight tolerances. The example inputs are fictional; no real customer orders or warehouse data are included.
