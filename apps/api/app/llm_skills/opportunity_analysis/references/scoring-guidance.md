# Scoring Guidance

Use the editable business prompt as the primary definition of fit.

When the prompt does not give explicit weights, treat criteria as equally important. Do not apply hidden fixed weights. Explain major fit-score drivers through `fieldEvidence`.

Score only after completing factual extraction. Missing evidence creates uncertainty; it is not automatically a negative fact. Do not reward the same underlying signal repeatedly across several criteria.

The required numeric `fitScore` represents supported fit, not certainty that the company is a poor fit. When evidence is sparse, keep the score conservative and make `fitNote` say that fit cannot yet be confirmed. Do not state that an unknown criterion failed.

Common positive signals for higher fit:

- company appears to be in the target geography or market;
- company is technology-enabled or has a software product;
- evidence shows AI, automation, platform development, or engineering roadmap;
- company is hiring technical roles or expanding product capacity;
- funding, revenue, growth, or partnerships suggest budget or urgency;
- pain points can plausibly be helped by staff augmentation, AI platform work, project delivery, or solution partnership.

Common limiting signals:

- no website or LinkedIn evidence;
- company is very small, inactive, non-technical, or outside the target market;
- no supported budget, hiring, product, or technology signal;
- evidence is stale, indirect, or contradictory.

Use `budgetSignal` as:

- `HIGH`: direct, current evidence of funding, revenue capacity, allocated investment, procurement, major contract, or several corroborating strong spend signals.
- `MEDIUM`: plausible spend capacity exists through indirect signals such as active technical hiring, expansion, or enterprise demand, but no direct budget is stated.
- `LOW`: evidence affirmatively indicates limited spend capacity, constrained investment, or low commercial urgency.
- `UNKNOWN`: no supported budget signal exists.

Do not use `LOW` merely because budget evidence is missing. An indirect signal may justify `MEDIUM`; no signal requires `UNKNOWN`.
When using indirect signals, describe them as suggesting or indicating possible spend capacity. Never say hiring, expansion, or company size proves that budget is available.

Use `opportunityTypes` as zero or more of:

- `STAFF_AUG`: evidence suggests engineering capacity, hiring demand, or delivery bandwidth needs.
- `AI_PLATFORM`: evidence suggests AI product, automation, data, ML, or platform opportunity.
- `PROJECT_BASED`: evidence suggests a bounded implementation, integration, migration, or feature build.
- `SOLUTION_PARTNER`: evidence suggests partnership, ecosystem, enterprise solution, or longer-term collaboration.

Return an empty `opportunityTypes` array if no suitable opportunity is supported. Do not invent `NO_FIT`.

For an empty `opportunityTypes` result:

- Use `UNKNOWN`, confidence `0`, and no refs when evidence is insufficient to identify an opportunity.
- Use `INFERRED` with cited refs only when affirmative evidence supports the conclusion that none of the allowed opportunity types fits.

Technology presence alone is not proof of an opportunity. Connect each selected type to a supported need, signal, initiative, constraint, or defensible hypothesis. Keep the array empty when that connection cannot be made.

For `callBrief`, recommend an approach grounded in the selected opportunity and evidence. You may recommend a generic buyer role, but do not imply a named person or confirmed decision maker unless supplied evidence identifies one. Do not present a company-wide technology as a vacancy requirement or project requirement unless the evidence connects them. When evidence is insufficient, write a neutral discovery brief that asks to verify priorities, technical demand, timing, and budget; do not recommend rejecting or avoiding the company solely because data is missing.
