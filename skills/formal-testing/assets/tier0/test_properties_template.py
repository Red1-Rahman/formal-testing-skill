"""Tier 0 property-test template. Copy next to your tests and replace the example functions.

Run (needs the `hypothesis` package):  python -m unittest test_properties_template -v

What this template shows, and what to keep when you adapt it:

1. Preconditions are written twice: as code (strategy bounds or `assume`) and in each
   docstring, so a reader sees what the property does NOT promise.
2. Ties: assert that EVERY tied candidate is handled. Never `any(...)`.
3. Boundaries: test `<=` against `<` at the boundary itself and at the next representable
   value on each side (`math.nextafter`), plus signed zero, infinities and NaN.
4. Evidence kinds stay separate. Exact-model agreement, sampled agreement of the real code with
   a model, and the machine-arithmetic contract (IEEE-754 rounding) are different claims and
   get different tests with different names. Do not let one stand in for another.
5. The harness has teeth: each property is run against deliberately wrong implementations
   (mutants) and must reject every one. A property that cannot fail proves nothing.
6. Determinism: `derandomize=True` makes CI runs repeatable. Record the example count in the
   trust ledger as "sampled", never as "proved".
"""
from __future__ import annotations

import math
import unittest
from collections.abc import Callable
from fractions import Fraction
from functools import partial

from hypothesis import given, settings
from hypothesis import strategies as st

SETTINGS = settings(max_examples=300, derandomize=True, deadline=None)


# ---------------------------------------------------------------------------------------
# Code under test. REPLACE these with imports of your real code.
# ---------------------------------------------------------------------------------------

def select_top(scores: dict[str, int]) -> dict[str, bool]:
    """Mark every candidate whose score equals the maximum."""
    best = max(scores.values())
    return {name: score == best for name, score in scores.items()}


def within_limit(x: float, limit: float) -> bool:
    """True when x does not exceed limit."""
    return x <= limit


def fits(a: float, b: float, limit: float) -> bool:
    """True when the sum of a and b does not exceed limit (computed in floating point)."""
    return a + b <= limit


def check(condition: bool, message: str) -> None:
    """An assertion that survives `python -O` and works the same inside mutant tests."""
    if not condition:
        raise AssertionError(message)


# ---------------------------------------------------------------------------------------
# Properties. Each takes the implementation as a parameter so mutants can be run through it.
# ---------------------------------------------------------------------------------------

def prop_ties_all_selected(impl: Callable[[dict[str, int]], dict[str, bool]], scores: dict[str, int]) -> None:
    """Precondition: scores is non-empty.
    For every candidate whose score equals the maximum, impl selects it; and it selects nobody else.
    """
    best = max(scores.values())
    result = impl(scores)
    tied = [name for name, score in scores.items() if score == best]
    check(all(result[name] for name in tied), f"a tied winner was not selected: {tied} -> {result}")  # all, not any
    check(not any(result[name] for name, score in scores.items() if score != best), "a non-winner was selected")


def prop_limit_matches_exact_model(impl: Callable[[float, float], bool], x: float, limit: float) -> None:
    """EXACT-MODEL EQUIVALENCE. Precondition: x and limit are finite.
    A float comparison is exact, so it must equal comparison of the exact rational values.
    """
    check(impl(x, limit) == (Fraction(x) <= Fraction(limit)), f"disagrees with the exact model at {x!r}, {limit!r}")


def prop_limit_boundary(impl: Callable[[float, float], bool], limit: float) -> None:
    """MACHINE-BOUNDARY CONTRACT (IEEE-754 doubles). Precondition: limit is finite.
    The limit itself is accepted (<=), the next float above is rejected, the next float below is accepted.
    """
    above, below = math.nextafter(limit, math.inf), math.nextafter(limit, -math.inf)
    check(impl(limit, limit), "the boundary value itself must be accepted (<=)")
    if math.isfinite(above):
        check(not impl(above, limit), "the next representable value above the limit must be rejected")
    if math.isfinite(below):
        check(impl(below, limit), "the next representable value below the limit must be accepted")


def prop_limit_special_values(impl: Callable[[float, float], bool]) -> None:
    """MACHINE-BOUNDARY CONTRACT. Signed zero, infinities and NaN are decided explicitly."""
    check(impl(-0.0, 0.0) and impl(0.0, -0.0), "signed zeros must compare equal")
    check(not impl(math.inf, 1.0) and impl(-math.inf, 1.0), "infinities must order correctly")
    check(not impl(math.nan, 1.0) and not impl(1.0, math.nan), "NaN must never be accepted")


# ---------------------------------------------------------------------------------------
# Sampled tests of the real code (evidence: sampled agreement, Tier 0, not a proof)
# ---------------------------------------------------------------------------------------

finite = st.floats(allow_nan=False, allow_infinity=False)


class SampledProperties(unittest.TestCase):
    @SETTINGS
    @given(st.dictionaries(st.text(min_size=1, max_size=3), st.integers(0, 3), min_size=1, max_size=6))
    def test_ties_all_selected(self, scores: dict[str, int]) -> None:
        prop_ties_all_selected(select_top, scores)

    @SETTINGS
    @given(finite, finite)
    def test_limit_matches_exact_model(self, x: float, limit: float) -> None:
        prop_limit_matches_exact_model(within_limit, x, limit)

    @SETTINGS
    @given(finite)
    def test_limit_boundary(self, limit: float) -> None:
        prop_limit_boundary(within_limit, limit)

    def test_limit_special_values(self) -> None:
        prop_limit_special_values(within_limit)

    def test_fits_is_a_machine_arithmetic_contract_not_an_exact_one(self) -> None:
        """`fits` rounds when it adds. State the machine contract and pin the known divergence from
        the exact model, instead of claiming exact-model agreement that does not hold."""
        for a, b, limit in [(0.5, 0.25, 0.75), (1.0, 2.0, 3.0), (1e16, 1.0, 1e16)]:
            check(fits(a, b, limit) == ((a + b) <= limit), "must equal IEEE-754 evaluation of (a + b) <= limit")
        check(fits(1e16, 1.0, 1e16), "machine contract: 1e16 + 1.0 rounds back to 1e16")
        check(not (Fraction(1e16) + Fraction(1.0) <= Fraction(1e16)), "the exact model disagrees here, on purpose")


# ---------------------------------------------------------------------------------------
# The harness has teeth: wrong implementations must be rejected by the same properties.
# ---------------------------------------------------------------------------------------

# Include ties, a single winner, an all-tied set, and a near miss (one below the maximum).
TIE_CORPUS = [{"a": 3, "b": 3}, {"a": 1, "b": 3, "c": 3}, {"a": 2}, {"a": 0, "b": 0, "c": 0}, {"a": 2, "b": 3}]
LIMIT_CORPUS = [(1.0, 1.0), (0.1, 0.1), (0.0, 0.0), (1e308, 1e308), (5e-324, 5e-324)]

SELECT_MUTANTS: dict[str, Callable[[dict[str, int]], dict[str, bool]]] = {
    "selects only the first winner (any instead of all)":
        lambda s: {n: n == next(k for k, v in s.items() if v == max(s.values())) for n in s},
    "drops ties": lambda s: {n: v == max(s.values()) and list(s.values()).count(v) == 1 for n, v in s.items()},
    "selects near-winners": lambda s: {n: v >= max(s.values()) - 1 for n, v in s.items()},
}
LIMIT_MUTANTS: dict[str, Callable[[float, float], bool]] = {
    "strict < instead of <=": lambda x, limit: x < limit,
    "off by one ulp": lambda x, limit: x <= math.nextafter(limit, math.inf),
    "NaN accepted": lambda x, limit: not (x > limit),
}


def rejected(run: Callable[[], None]) -> bool:
    try:
        run()
    except AssertionError:
        return True
    return False


class HarnessHasTeeth(unittest.TestCase):
    def test_correct_implementations_pass_the_corpus(self) -> None:
        for scores in TIE_CORPUS:
            prop_ties_all_selected(select_top, scores)
        for x, limit in LIMIT_CORPUS:
            prop_limit_boundary(within_limit, limit)
            prop_limit_matches_exact_model(within_limit, x, limit)

    def test_every_select_mutant_is_rejected(self) -> None:
        for name, mutant in SELECT_MUTANTS.items():
            with self.subTest(mutant=name):
                self.assertTrue(any(rejected(partial(prop_ties_all_selected, mutant, scores)) for scores in TIE_CORPUS))

    def test_every_limit_mutant_is_rejected(self) -> None:
        for name, mutant in LIMIT_MUTANTS.items():
            with self.subTest(mutant=name):
                caught = any(rejected(partial(prop_limit_boundary, mutant, limit)) for _, limit in LIMIT_CORPUS)
                caught = caught or rejected(partial(prop_limit_special_values, mutant))
                self.assertTrue(caught)


if __name__ == "__main__":
    unittest.main()