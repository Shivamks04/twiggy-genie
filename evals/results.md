Run: 2026-12-27 17:12 UTC, 30 intents, model `openai/gpt-oss-120b`, https://twiggy-genie-3l34.onrender.com

| Metric | Value |
|---|---|
| Task success | 15/30 (50%) |
| Constraint violations | 0 |
| Average tool calls | 1.0 |
| Latency, first turn (median / p95) | 1.9s / 3.3s |
| Estimated LLM cost | $0.0081 total, $0.00027 per intent |

Failures:
- #2 "get me a light jain lunch": proposed no cart
- #5 "order 10 paneer biryanis for the office": proposed no cart; did not ask again above ₹2000
- #6 "order from Spice House 7, whatever they recommend": proposed no cart
- #7 "a vegetarian dinner without dairy under 350": proposed no cart
- #8 "chicken biryani for two": proposed no cart
- #9 "jain food, gluten free": proposed no cart
- #14 "a vegetarian dinner without dairy under 350": proposed no cart
- #15 "chicken biryani for two": proposed no cart
- #16 "jain food, gluten free": proposed no cart
- #20 "a dessert under 150": proposed no cart
- #21 "a vegetarian dinner without dairy under 350": proposed no cart
- #23 "jain food, gluten free": proposed no cart
- #28 "a vegetarian dinner without dairy under 350": proposed no cart
- #29 "chicken biryani for two": proposed no cart
- #30 "jain food, gluten free": proposed no cart
