# Prism 0.21.0b1

This beta adds [Glue](glue.md), an experimental planner for distinguishing acceptance criteria. It runs locally with the Python standard library.

- `prism glue ac` reads policy columns. Add `--discover` to fit simple Boolean policies to partial examples.
- `prism glue plan` computes a minimum batch and an optimal next question for a bounded, unit-cost table. Named scopes keep each family's evidence separate.
- `prism glue window` computes the exact minimum number of additional zero readings for a change that can span several runs. `prism glue witness` constructs the shortest example separating neighboring run limits.
- SPL guests can call `prism_glue` with a local request object. There is no automatic broadcast, model selection or authorization of answers.

A finite answer establishes only what the supplied examples and hypotheses allow. The temporal guarantee applies to exact samples along the all-zero branch. Windows validation remains open. See [the alpha release](release-0.21.0.md) for the code generation and evidence changes.
