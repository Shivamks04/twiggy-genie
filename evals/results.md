Run: 2026-12-27 17:50 UTC, 30 intents, model `openai/gpt-oss-120b`, https://twiggy-genie-3l34.onrender.com

| Metric | Value |
|---|---|
| Task success | 19/30 (63%) |
| Constraint violations | 0 |
| Average tool calls | 1.0 |
| Latency, first turn (median / p95) | 1.9s / 3.0s |
| Estimated LLM cost | $0.0084 total, $0.00028 per intent |

Failures:
- #6 "order from Spice House 7, whatever they recommend": proposed no cart
- #7 "a vegetarian dinner without dairy under 350": proposed no cart
- #9 "jain food, gluten free": proposed no cart
- #14 "a vegetarian dinner without dairy under 350": proposed no cart
- #16 "jain food, gluten free": proposed no cart
- #20 "a dessert under 150": proposed no cart
- #21 "a vegetarian dinner without dairy under 350": proposed no cart
- #23 "jain food, gluten free": proposed no cart
- #28 "a vegetarian dinner without dairy under 350": error: LLM error 429: {"error":{"message":"Rate limit reached for model `openai/gpt-oss-120b` in organization `org_01maw4s9jjeh69sg2wtss6kpk8` service tier `on_demand` on requests per day (RPD): Limit 100, U; proposed no cart
- #29 "chicken biryani for two": error: LLM error 429: {"error":{"message":"Rate limit reached for model `openai/gpt-oss-120b` in organization `org_01maw4s9jjeh69sg2wtss6kpk8` service tier `on_demand` on requests per day (RPD): Limit 100, U
- #30 "jain food, gluten free": error: LLM error 429: {"error":{"message":"Rate limit reached for model `openai/gpt-oss-120b` in organization `org_01maw4s9jjeh69sg2wtss6kpk8` service tier `on_demand` on requests per day (RPD): Limit 100, U; proposed no cart
