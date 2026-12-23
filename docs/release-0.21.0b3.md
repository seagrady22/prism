# Prism 21d (0.21.0b3)

This opt-in beta adds two local tools for agents working on acceptance criteria.

* [Memory](glue.md#measure-the-memory-a-decision-needs) finds an example where the current event alone fails to determine the answer. With a complete bounded table it constructs a smallest deterministic machine that fits the observations.
* [Seat](glue.md#give-a-model-a-seat) lets a host plug in a routing model and a set of peer callbacks. The router can abstain, select a peer or ask several. Peer answers remain advisory even if they agree. A repeated question costs no further calls on the same seat.

Python and the existing SPL guest toolbox support both features. The CLI adds `prism glue memory`. No provider, model download, service or credentials are required. The host selects any model and transport used for consultation.

## Finite verification

On all 16,384 Boolean tables over binary words of lengths one through three, an independent enumeration of partitions of seven histories gave the same minimum state count as the implementation. The largest minimum in this population was six. This is a finite comparison.

A separate example accepts two identical nonempty strings separated by a single delimiter. Fitting all 3,279 strings over the three-symbol alphabet through length seven needed 30 states. The fitted machine rejected all 16 valid matches of length nine. Perfect agreement inside the experiment gave no assurance about longer records.

The synthetic verifier is attached to the [GitHub prerelease](https://github.com/seagrady22/prism/releases/tag/v0.21.0b3). Windows validation remains open. See the [previous beta](release-0.21.0b2.md) for measurement refinement.
