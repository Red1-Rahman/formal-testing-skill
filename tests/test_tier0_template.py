from __future__ import annotations

import importlib.util
import io
import unittest
from functools import partial

import _helpers as h

try:
    import hypothesis  # noqa: F401
except ImportError:  # the template needs Hypothesis; skip when it is not installed
    hypothesis = None

TEMPLATE = h.SKILL / "assets" / "tier0" / "test_properties_template.py"


@unittest.skipIf(hypothesis is None, "hypothesis not installed")
class Tier0Template(unittest.TestCase):
    def test_template_runs_and_its_mutant_checks_pass(self):
        spec = importlib.util.spec_from_file_location("tier0_template", TEMPLATE)
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        suite = unittest.defaultTestLoader.loadTestsFromModule(module)
        stream = io.StringIO()
        result = unittest.TextTestRunner(stream=stream, verbosity=0).run(suite)
        self.assertTrue(result.wasSuccessful(), stream.getvalue())
        self.assertGreaterEqual(result.testsRun, 8)

    def test_a_weak_tie_check_would_be_caught(self):
        """The template's point: `any` is too weak for ties, and the mutant corpus must expose it."""
        spec = importlib.util.spec_from_file_location("tier0_template2", TEMPLATE)
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        first_only = module.SELECT_MUTANTS["selects only the first winner (any instead of all)"]
        self.assertTrue(any(module.rejected(partial(module.prop_ties_all_selected, first_only, scores))
                            for scores in module.TIE_CORPUS))
        tied = {"a": 3, "b": 3}
        self.assertFalse(all(first_only(tied).values()))  # sanity: it really does drop a tied winner


if __name__ == "__main__":
    unittest.main()