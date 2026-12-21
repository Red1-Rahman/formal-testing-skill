-- Every theorem declaration form the axiom inventory must find. Built by CI with real Lean.
universe u

theorem «my thm» : True := trivial
theorem «plain» : True := trivial
theorem «end» : True := trivial
theorem foo.«bar baz».qux : True := trivial
theorem univ.{v} (α : Sort v) : True := trivial
theorem
  nextLine : True := trivial
/-- A doc comment before the keyword. -/
theorem
  withDoc : True := trivial
theorem primed' : True := trivial
theorem ünï.θ₁ : True := trivial
@[simp] theorem withAttr : True := trivial
private theorem hidden : True := trivial
open Nat in theorem viaOpen : True := trivial

namespace «Odd Space»
theorem inner : True := trivial
end «Odd Space»

noncomputable section
theorem inSection : True := trivial
end

mutual
theorem mutualOne : True := trivial
end

namespace A
protected theorem prot : True := trivial
theorem afterMutual : True := trivial
theorem _root_.rooted : True := trivial
end A

-- theorem commented : True := trivial
def theoremCount := 3
