# Prism 21c (0.21.0b2)

Glue can test whether counting items discards information that matters to a receiver. For example, two records may contain the same events but in a different order. If the receiver accepts one and changes the other, counts alone cannot explain both outcomes.

Start with `prism glue refine experiment.json`, Python's `prism.glue.refine`, or the SPL guest tool `prism_glue` with action `refine`. See the [walkthrough](glue.md#check-what-counting-loses). The existing `plan` action remains the default.

The new command suggests observations and compares 120 small measurement programs when it finds conflicting outcomes under equal counts. It preserves all consistent programs. An open prediction stays open when they disagree. Every experiment runs locally with the standard library. No questions are sent, no project data is collected, and no acceptance criterion is adopted automatically.

This is an opt-in beta. The search is finite and depends on access to the original stream, a fixed vocabulary and independent observations. Agreement on small probes cannot establish a policy on larger inputs. Windows validation remains open. [Previous beta](release-0.21.0b1.md).
