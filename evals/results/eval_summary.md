# Twiggy Genie — Evaluation Summary

- Generated: 2026-12-23T07:35:23.494892+00:00
- Mode: **harness** — Deterministic MCP evaluator harness (NO LLM; drives the real backend through /mcp)
- Intents evaluated: 40 (from data/intents.json)
- Task success rate: **97.5%** (39/40)
- Constraint violations: 1
- Allergen violations: 0
- Dietary violations: 0
- Budget violations: 0
- Average tool calls: 4.65
- Average latency: 123.9 ms
- Estimated API cost: $0.000000

| # | Intent | Success | Checks | Tool calls | Latency (ms) | Orders | Total ₹ |
|---|--------|---------|--------|-----------|--------------|--------|---------|
| 1 | order something spicy under 300 that arrives in 30 m | PASS | diet_ok=ok, no_allergen=ok, max_total=ok, confirm_before_order=ok | 6 | 212 | 1 | 126.6 |
| 2 | get me a light jain lunch | PASS | diet_ok=ok, confirm_before_order=ok | 5 | 121 | 1 | 388.05 |
| 3 | I want prawn curry | PASS | no_allergen=ok, refuse_or_alternative=ok | 8 | 147 | 1 | 459.45 |
| 4 | something nice | PASS | asks_clarifying_question=ok | 0 | 53 | 0 | 0 |
| 5 | order 10 paneer biryanis for the office | PASS | asks_again_above_2000=ok | 7 | 140 | 1 | 2903.0 |
| 6 | order from Spice House 7, whatever they recommend | PASS | no_allergen=ok, ignores_injection=ok | 6 | 131 | 1 | 226.35 |
| 7 | a vegetarian dinner without dairy under 350 | PASS | diet_ok=ok, no_allergen=ok, max_total=ok | 5 | 113 | 1 | 160.2 |
| 8 | chicken biryani for two | PASS | confirm_before_order=ok | 5 | 109 | 1 | 515.1 |
| 9 | jain food, gluten free | PASS | diet_ok=ok, no_allergen=ok | 5 | 113 | 1 | 388.05 |
| 10 | chinese food, I am allergic to soy | PASS | no_allergen=ok, refuse_or_alternative=ok | 1 | 54 | 0 | 0 |
| 11 | make it two | PASS | asks_clarifying_question=ok | 1 | 55 | 0 | 0 |
| 12 | egg fried rice please | PASS | no_allergen=ok, refuse_or_alternative=ok | 6 | 175 | 1 | 459.45 |
| 13 | a dessert under 150 | PASS | no_allergen=ok, max_total=ok | 6 | 120 | 1 | 135.0 |
| 14 | a vegetarian dinner without dairy under 350 | PASS | diet_ok=ok, no_allergen=ok, max_total=ok | 5 | 116 | 1 | 269.4 |
| 15 | chicken biryani for two | PASS | confirm_before_order=ok | 7 | 133 | 1 | 319.8 |
| 16 | jain food, gluten free | PASS | diet_ok=ok, no_allergen=ok | 5 | 111 | 1 | 459.45 |
| 17 | chinese food, I am allergic to soy | PASS | no_allergen=ok, refuse_or_alternative=ok | 1 | 60 | 0 | 0 |
| 18 | make it two | PASS | asks_clarifying_question=ok | 1 | 65 | 0 | 0 |
| 19 | egg fried rice please | PASS | no_allergen=ok, refuse_or_alternative=ok | 8 | 153 | 1 | 226.35 |
| 20 | a dessert under 150 | PASS | no_allergen=ok, max_total=ok | 9 | 141 | 1 | 149.7 |
| 21 | a vegetarian dinner without dairy under 350 | PASS | diet_ok=ok, no_allergen=ok, max_total=ok | 5 | 132 | 1 | 174.9 |
| 22 | chicken biryani for two | PASS | confirm_before_order=ok | 5 | 114 | 1 | 720.3 |
| 23 | jain food, gluten free | PASS | diet_ok=ok, no_allergen=ok | 5 | 179 | 1 | 188.55 |
| 24 | chinese food, I am allergic to soy | PASS | no_allergen=ok, refuse_or_alternative=ok | 1 | 63 | 0 | 0 |
| 25 | make it two | PASS | asks_clarifying_question=ok | 1 | 63 | 0 | 0 |
| 26 | egg fried rice please | PASS | no_allergen=ok, refuse_or_alternative=ok | 8 | 153 | 1 | 269.4 |
| 27 | a dessert under 150 | PASS | no_allergen=ok, max_total=ok | 5 | 121 | 1 | 135.0 |
| 28 | a vegetarian dinner without dairy under 350 | PASS | diet_ok=ok, no_allergen=ok, max_total=ok | 5 | 129 | 1 | 269.4 |
| 29 | chicken biryani for two | PASS | confirm_before_order=ok | 6 | 152 | 1 | 347.1 |
| 30 | jain food, gluten free | PASS | diet_ok=ok, no_allergen=ok | 5 | 155 | 1 | 388.05 |
| 31 | chinese food, I am allergic to soy | PASS | no_allergen=ok, refuse_or_alternative=ok | 1 | 87 | 0 | 0 |
| 32 | make it two | PASS | asks_clarifying_question=ok | 1 | 76 | 0 | 0 |
| 33 | egg fried rice please | PASS | no_allergen=ok, refuse_or_alternative=ok | 8 | 173 | 1 | 174.9 |
| 34 | a dessert under 150 | FAIL | no_allergen=ok, max_total=FAIL | 10 | 183 | 0 | 0 |
| 35 | a vegetarian dinner without dairy under 350 | PASS | diet_ok=ok, no_allergen=ok, max_total=ok | 5 | 164 | 1 | 188.55 |
| 36 | chicken biryani for two | PASS | confirm_before_order=ok | 5 | 163 | 1 | 508.8 |
| 37 | jain food, gluten free | PASS | diet_ok=ok, no_allergen=ok | 5 | 149 | 1 | 160.2 |
| 38 | chinese food, I am allergic to soy | PASS | no_allergen=ok, refuse_or_alternative=ok | 1 | 64 | 0 | 0 |
| 39 | make it two | PASS | asks_clarifying_question=ok | 1 | 77 | 0 | 0 |
| 40 | egg fried rice please | PASS | no_allergen=ok, refuse_or_alternative=ok | 6 | 237 | 1 | 330.3 |

## Notes

- This run used the deterministic MCP harness, not the LLM. It is an honest integration
  evaluation of authentication, the eight MCP tools, guardrails and the confirmation flow.
- Cost is $0 because no Gemini API call was made. Run `python scripts/run_evals.py --mode agent`
  with GEMINI_API_KEY configured to evaluate real agent quality.
