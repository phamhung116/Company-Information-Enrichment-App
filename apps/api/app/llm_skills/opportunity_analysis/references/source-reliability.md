# Source Reliability

Prefer corroborated and direct evidence when sources conflict:

1. Official company website, documentation, official careers pages, engineering blogs, and official announcements.
2. Official company LinkedIn profile or official LinkedIn posts.
3. Reputable news with a clear publication and source URL.
4. Deterministic website technology detection and other crawler-derived signals.
5. Aggregators, indirect mentions, and unverified metadata.

Do not silently combine conflicting values. Use the more reliable and recent source, and mention material uncertainty in the relevant reason.

When reliability and recency point to different values, do not force certainty. Prefer a value only when the reason is defensible; otherwise leave the output unknown and explain the conflict in `fieldEvidence.reason`.

For technologies:

- Use `VERIFIED` only when an official source directly names the technology.
- Use `DETECTED` for strong crawl or website evidence.
- Treat CDN, analytics, tag manager, and generic third-party scripts as weak signals.
