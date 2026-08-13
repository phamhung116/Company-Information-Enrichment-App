# Extraction Rules

Extract only fields supported by supplied evidence.

Build a fact ledger before analysis. For each candidate fact, retain its value, source ref, observation time,
reliability, and whether it is direct, detected, inferred, or unknown. Do not output the ledger itself.

Prioritize these signals:

- Company identity: name, website, LinkedIn, official social links, country, industry, description.
- Company scale: employee count, hiring signals, team size, office geography, growth stage.
- Business model: SaaS, marketplace, services, enterprise platform, consumer app, agency, consultancy, or mixed model.
- Technology: named product capabilities, AI features, platform architecture, engineering hiring, developer roles, integrations.
- Funding and budget: funding rounds, revenue, expansion announcements, hiring investment, product roadmap, enterprise contracts.
- Recent signals: funding news, product launches, market expansion, partnerships, hiring, leadership posts, or official announcements.
- Contacts: people names, titles, LinkedIn URLs, decision-making role, source, and approach hints only when present or safely inferred.

Do not fabricate:

- revenue, funding, employee count, named technologies, contacts, dates, or URLs;
- exact hiring needs not present in evidence;
- budget availability without a supported signal;
- decision makers not present in evidence.

Apply these boundaries:

- A product capability does not prove the company needs an external vendor for that capability.
- Hiring proves an open role only when the source says so; it may support, but does not prove, staff-augmentation demand.
- Expansion proves the announced expansion; it may support, but does not prove, available budget.
- A current product or technology does not prove a future roadmap. Populate `background.roadmap` only for an explicit future plan in the supplied evidence.
- Prefer `background.roadmap = null` unless an identifiable source states a future initiative, target, or plan. A completed expansion, current product, or current hiring activity is not itself a roadmap.
- Keep parallel facts separate unless the source explicitly relates them. Do not attach a general company technology to a particular vacancy, team, initiative, or location without supporting text.
- Do not infer exact revenue, funding, headcount, dates, named technologies, or named people.

If evidence is weak, use conservative language and mark the field evidence as `INFERRED` or `UNKNOWN`.
