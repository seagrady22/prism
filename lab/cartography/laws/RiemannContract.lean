import Mathlib.NumberTheory.LSeries.RiemannZeta

/- The target belongs to Mathlib. No candidate proof is imported here.
   This file relates the AC failure condition to the exact proposition.
   Neither direction supplies a proof of the Riemann Hypothesis. -/
namespace PrismAC

def Refuter (s : ℂ) : Prop :=
  s ≠ 1 ∧ riemannZeta s = 0 ∧
    (¬ ∃ n : ℕ, s = -2 * ((n : ℂ) + 1)) ∧ s.re ≠ 1 / 2

theorem contract : RiemannHypothesis ↔ ¬ ∃ s : ℂ, Refuter s := by
  constructor
  · intro proof witness
    obtain ⟨s, notOne, zero, nontrivial, offLine⟩ := witness
    exact offLine (proof s zero nontrivial notOne)
  · intro noRefuter s zero nontrivial notOne
    exact Classical.byContradiction fun offLine =>
      noRefuter ⟨s, notOne, zero, nontrivial, offLine⟩

end PrismAC

#print axioms PrismAC.contract
