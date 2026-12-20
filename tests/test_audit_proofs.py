from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

import _helpers as h
import audit_proofs as ap


def tokens(ext: str, text: str) -> set[str]:
    findings, problems = ap.scan_text(ext, text)
    return {t for _, t, _, _ in findings} | {"parse-error" for _ in problems}


class LeanHatches(unittest.TestCase):
    """The false negatives found in review: modifiers and attributes before `axiom`."""

    def test_axiom_with_attribute_or_modifier(self):
        self.assertIn("axiom", tokens(".lean", "@[simp] axiom bad1 : 1 = 2\n"))
        self.assertIn("axiom", tokens(".lean", "noncomputable axiom bad2 : 1 = 2\n"))
        self.assertIn("axiom", tokens(".lean", "private axiom bad3 : 1 = 2\n"))
        self.assertIn("axiom", tokens(".lean", "/-- doc -/ protected axiom bad4 : 1 = 2\n"))

    def test_other_hatches(self):
        self.assertIn("opaque", tokens(".lean", "opaque secret : Nat\n"))
        self.assertIn("partial", tokens(".lean", "partial def loop (n : Nat) : Nat := loop n\n"))
        self.assertIn("native_decide", tokens(".lean", "theorem t : 1 + 1 = 2 := by native_decide\n"))
        self.assertIn("native_decide", tokens(".lean", "theorem t : 1 + 1 = 2 := by decide +native\n"))
        self.assertIn("skipKernelTC", tokens(".lean", "set_option debug.skipKernelTC true\n"))
        self.assertIn("ofReduceBool", tokens(".lean", "#print axioms Lean.ofReduceBool\n"))
        self.assertIn("sorry", tokens(".lean", "theorem t : True := sorry\n"))
        self.assertIn("admit", tokens(".lean", "theorem t : True := by admit\n"))
        self.assertIn("implemented_by/extern", tokens(".lean", "@[implemented_by foo] def bar := 1\n"))
        self.assertIn("unsafe", tokens(".lean", "unsafe def x := 1\n"))

    def test_identifiers_that_merely_contain_a_keyword_are_fine(self):
        self.assertEqual(set(), tokens(".lean", "def sorry_free := 1\ndef axiomatic := 2\ndef opaque' := 3\n"))

    def test_shipped_template_is_clean(self):
        for f in (h.TEMPLATE / "Verification").glob("*.lean"):
            self.assertEqual(set(), tokens(".lean", f.read_text(encoding="utf-8")), f.name)


class LexerBehaviour(unittest.TestCase):
    def test_hatch_in_comments_is_ignored(self):
        self.assertEqual(set(), tokens(".lean", "-- sorry\n"))
        self.assertEqual(set(), tokens(".lean", "/-- the proof is not sorry -/\ntheorem t : True := trivial\n"))

    def test_nested_block_comments(self):
        self.assertEqual(set(), tokens(".lean", "/- outer /- inner -/ sorry -/\n"))
        self.assertIn("sorry", tokens(".lean", "/- a -/ sorry\n"))
        self.assertIn("sorry", tokens(".lean", "/- outer /- inner -/ -/ theorem t : True := sorry\n"))

    def test_comment_marker_inside_string_does_not_hide_code(self):
        self.assertIn("sorry", tokens(".lean", 'def s := "--" ; theorem t : True := sorry\n'))
        self.assertIn("assume", tokens(".dfy", 'method M() { var s := "//"; assume x; }\n'))

    def test_hatch_inside_string_is_ignored(self):
        self.assertEqual(set(), tokens(".lean", 'def msg := "sorry, not done"\n'))
        self.assertEqual(set(), tokens(".lean", 'def msg := "a\\" sorry"\n'))
        self.assertEqual(set(), tokens(".lean", 'def msg := r#"sorry "quoted" sorry"#\n'))

    def test_prime_and_char_literals(self):
        self.assertIn("sorry", tokens(".lean", "theorem foo' : x' = 1 := sorry\n"))
        findings, problems = ap.scan_text(".lean", "def c : Char := '\"'\ntheorem t : True := sorry\n")
        self.assertEqual([], problems)
        self.assertEqual([(2, "sorry")], [(n, t) for n, t, _, _ in findings])

    def test_unterminated_comment_is_reported_not_silently_skipped(self):
        self.assertIn("parse-error", tokens(".lean", "/- never closed\ntheorem t : True := sorry\n"))
        self.assertIn("parse-error", tokens(".lean", 'def s := "never closed\n'))

    def test_line_numbers_survive_blanking(self):
        text = "/- one\n two\n-/\n-- three\ntheorem t : True := sorry\n"
        findings, _ = ap.scan_text(".lean", text)
        self.assertEqual([5], [n for n, _, _, _ in findings])


class OtherLanguages(unittest.TestCase):
    def test_rust_kani_preconditions_are_not_flagged(self):
        src = "#[kani::proof]\nfn p() { let n: usize = kani::any(); kani::assume(n < 10); }\n"
        self.assertEqual(set(), tokens(".rs", src))

    def test_rust_vacuous_and_trusted(self):
        self.assertIn("kani::assume(false)", tokens(".rs", "#[kani::proof]\nfn p() { kani::assume(false); }\n"))
        self.assertIn("admit/assume", tokens(".rs", "verus! { proof fn f() { assume(x > 0); } }\n"))
        self.assertIn("external_body", tokens(".rs", "verus! {\n#[verifier::external_body]\nfn f() {}\n}\n"))
        self.assertIn("external_body", tokens(".rs", "verus! {\n#[verifier(external_body)]\nfn f() {}\n}\n"))

    def test_rust_literals_and_comments(self):
        self.assertEqual(set(), tokens(".rs", "verus! { /* /* */ assume(x) */ }\n"))
        self.assertEqual(set(), tokens(".rs", 'verus! { fn f() { let _ = r#"assume(x)"#; } }\n'))
        self.assertIn("admit/assume", tokens(".rs", "verus! { fn f<'a>(s: &'a str) { let _ = \"//\"; assume(x); } }\n"))
        self.assertIn("admit/assume", tokens(".rs", "verus! { fn f() { let _ = b'\"'; assume(x); } }\n"))

    def test_rust_without_proof_markers_is_ignored(self):
        self.assertEqual(set(), tokens(".rs", "fn f(x: bool) { assume(x) }\n"))

    def test_dafny(self):
        self.assertIn("axiom", tokens(".dfy", '{:axiom "why"} lemma L() {}\n'))
        self.assertIn("verify false", tokens(".dfy", "method {:verify false} M() {}\n"))
        self.assertIn("assume", tokens(".dfy", "method M() { assume x > 0; }\n"))
        self.assertEqual(set(), tokens(".dfy", 'const s := @"a ""assume"" b";\n'))

    def test_coq(self):
        self.assertIn("Admitted", tokens(".v", "Lemma a : True. Proof. Admitted.\n"))
        self.assertIn("Axiom", tokens(".v", "Axiom foo : False.\n"))
        self.assertEqual(set(), tokens(".v", "(* (* nested *) Admitted. *)\n"))
        self.assertEqual(set(), tokens(".v", 'Definition s := "a""Admitted""b".\n'))

    def test_isabelle(self):
        self.assertIn("sorry", tokens(".thy", 'lemma "x = x"\n  sorry\n'))
        self.assertIn("oops", tokens(".thy", 'lemma "x = y"\n  oops\n'))
        self.assertEqual(set(), tokens(".thy", "(* sorry *)\n"))


class Cli(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def test_exit_codes_and_allow_file(self):
        f = self.dir / "P.lean"
        f.write_text("theorem t : True := sorry\n", encoding="utf-8")
        code, out, _ = h.run_main(ap.main, [str(f)])
        self.assertEqual(1, code)
        self.assertIn(":1:sorry", out)
        key = f"{f.as_posix()}:1:sorry"
        allow = self.dir / "allow.txt"
        allow.write_text(f"# reviewed\n{key}\n", encoding="utf-8")
        code, out, _ = h.run_main(ap.main, ["--allow-file", str(allow), str(f)])
        self.assertEqual(0, code, out)
        code, _, err = h.run_main(ap.main, [str(self.dir / "missing")])
        self.assertEqual(2, code)
        self.assertIn("not found", err)

    def test_skips_build_directories(self):
        (self.dir / ".lake").mkdir()
        (self.dir / ".lake" / "X.lean").write_text("theorem t : True := sorry\n", encoding="utf-8")
        (self.dir / "ok.lean").write_text("theorem t : True := trivial\n", encoding="utf-8")
        code, out, _ = h.run_main(ap.main, [str(self.dir)])
        self.assertEqual(0, code, out)


class AxiomCheck(unittest.TestCase):
    GOOD_LOG = (
        "info: Verification/AxiomCheck.lean:2:0: 'copyInto_isSome_iff' depends on axioms: [propext]\n"
        "info: Verification/AxiomCheck.lean:3:0: 'copyInto_length' depends on axioms: [propext, Classical.choice, Quot.sound]\n"
        "info: Verification/AxiomCheck.lean:4:0: 'trivialThm' does not depend on any axioms\n"
    )

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        (self.dir / "lakefile.toml").write_text('name = "verification"\n', encoding="utf-8")
        (self.dir / "Verification").mkdir()

    def lean(self, name: str, text: str) -> Path:
        p = self.dir / "Verification" / name
        p.write_text(text, encoding="utf-8")
        return p

    def test_public_theorems_tracks_namespaces_and_skips_private(self):
        names = ap.public_theorems(
            "theorem top : True := trivial\n"
            "namespace A.B\n"
            "  @[simp] theorem inner : True := trivial\n"
            "  private theorem hidden : True := trivial\n"
            "  protected lemma prot : True := trivial\n"
            "  section\n"
            "    theorem sec : True := trivial\n"
            "  end\n"
            "  theorem _root_.rooted : True := trivial\n"
            "end A.B\n"
            "theorem after : True := trivial\n"
            "-- theorem commented : True := trivial\n"
        )
        self.assertEqual(["top", "A.B.inner", "A.B.prot", "A.B.sec", "rooted", "after"], names)

    def test_render_axiom_check(self):
        self.lean("CopyBuffer.lean", "theorem a1 : True := trivial\ntheorem a2 : True := trivial\n")
        self.lean("Empty.lean", "def x := 1\n")
        out = ap.render_axiom_check([str(self.dir / "Verification")])
        self.assertIn("import Verification.CopyBuffer", out)
        self.assertNotIn("Empty", out)
        self.assertIn("#print axioms a1", out)
        self.assertIn("#print axioms a2", out)

    def test_render_ignores_previous_axiom_check_file(self):
        self.lean("A.lean", "theorem a : True := trivial\n")
        self.lean(ap.AXIOM_CHECK_FILE, "import Verification.A\n#print axioms a\n")
        out = ap.render_axiom_check([str(self.dir / "Verification")])
        self.assertNotIn("import Verification.AxiomCheck", out)

    def test_render_requires_a_lake_project(self):
        with tempfile.TemporaryDirectory() as other:
            (Path(other) / "X.lean").write_text("theorem x : True := trivial\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                ap.render_axiom_check([other])

    def test_parse_log_handles_wrapping_and_ansi(self):
        text = "'a' depends on axioms: [propext,\n  Classical.choice]\n\x1b[32m'b'\x1b[0m"
        parsed = ap.parse_axiom_log("'a' depends on axioms: [propext,\n  Classical.choice]\n'b' does not depend on any axioms\n")
        self.assertEqual({"propext", "Classical.choice"}, parsed["a"])
        self.assertEqual(set(), parsed["b"])
        self.assertIsInstance(text, str)

    def run_check(self, log: str, *extra: str):
        logfile = self.dir / "build.log"
        logfile.write_text(log, encoding="utf-8")
        return h.run_main(ap.main, ["--check-axiom-log", str(logfile), *extra, str(self.dir / "Verification")])

    def test_clean_log_passes(self):
        self.lean("A.lean", "theorem copyInto_isSome_iff : True := trivial\n"
                            "theorem copyInto_length : True := trivial\ntheorem trivialThm : True := trivial\n")
        code, out, _ = self.run_check(self.GOOD_LOG)
        self.assertEqual(0, code, out)

    def test_native_decide_axiom_is_caught(self):
        self.lean("A.lean", "theorem usesNative : True := trivial\n")
        code, out, _ = self.run_check("'usesNative' depends on axioms: [usesNative._native.native_decide.ax_1_1]\n")
        self.assertEqual(1, code)
        self.assertIn("usesNative._native.native_decide.ax_1_1", out)

    def test_sorryAx_and_custom_axiom_are_caught_and_allowlist_extends(self):
        self.lean("A.lean", "theorem t1 : True := trivial\ntheorem t2 : True := trivial\n")
        log = "'t1' depends on axioms: [sorryAx]\n't2' depends on axioms: [myAxiom]\n"
        code, out, _ = self.run_check(log)
        self.assertEqual(1, code)
        self.assertIn("sorryAx", out)
        code, out, _ = self.run_check(log, "--allow-axiom", "sorryAx", "--allow-axiom", "myAxiom")
        self.assertEqual(0, code, out)

    def test_theorem_missing_from_log_fails(self):
        self.lean("A.lean", "theorem reported : True := trivial\ntheorem forgotten : True := trivial\n")
        code, out, _ = self.run_check("'reported' does not depend on any axioms\n")
        self.assertEqual(1, code)
        self.assertIn("forgotten", out)

    def test_empty_log_fails(self):
        self.lean("A.lean", "theorem t : True := trivial\n")
        code, out, _ = self.run_check("Build completed successfully\n")
        self.assertEqual(1, code)
        self.assertIn("no `#print axioms` output", out)

    def test_static_and_log_failures_both_reported(self):
        self.lean("A.lean", "theorem t : True := sorry\n")
        code, out, _ = self.run_check("'t' depends on axioms: [sorryAx]\n")
        self.assertEqual(1, code)
        self.assertIn(":1:sorry", out)
        self.assertIn("disallowed axiom", out)


class PathSafety(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        self.project = self.dir / "proj"
        (self.project / "Verification").mkdir(parents=True)
        (self.project / "lakefile.toml").write_text('name = "v"\n', encoding="utf-8")
        (self.project / "Verification" / "A.lean").write_text("theorem a : True := trivial\n", encoding="utf-8")

    def emit(self, out: Path):
        return h.run_main(ap.main, ["--emit-axiom-check", str(out), str(self.project)])

    def symlink(self, link: Path, target: Path, directory: bool = False) -> None:
        try:
            os.symlink(target, link, target_is_directory=directory)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks are not available here")

    def test_emit_writes_only_inside_a_lean_project(self):
        good = self.project / "Verification" / "AxiomCheck.lean"
        code, out, err = self.emit(good)
        self.assertEqual(0, code, err)
        self.assertIn("#print axioms a", good.read_text(encoding="utf-8"))
        outside = self.dir / "elsewhere" / "AxiomCheck.lean"
        outside.parent.mkdir()
        code, _, err = self.emit(outside)
        self.assertEqual(2, code)
        self.assertIn("inside a Lean project", err)
        self.assertFalse(outside.exists())

    def test_emit_refuses_non_lean_output_and_dotdot_escape(self):
        code, _, err = self.emit(self.project / "Verification" / "notes.txt")
        self.assertEqual(2, code)
        self.assertIn(".lean", err)
        escape = self.project / "Verification" / ".." / ".." / "escape.lean"
        code, _, err = self.emit(escape)
        self.assertEqual(2, code)
        self.assertFalse((self.dir / "escape.lean").exists())

    def test_emit_never_overwrites_a_hand_written_file(self):
        mine = self.project / "Verification" / "Mine.lean"
        mine.write_text("-- my own work\ntheorem keep : True := trivial\n", encoding="utf-8")
        code, _, err = self.emit(mine)
        self.assertEqual(2, code)
        self.assertIn("not generated by this script", err)
        self.assertIn("my own work", mine.read_text(encoding="utf-8"))

    def test_emit_can_regenerate_its_own_file(self):
        target = self.project / "Verification" / "AxiomCheck.lean"
        self.assertEqual(0, self.emit(target)[0])
        self.assertEqual(0, self.emit(target)[0])
        self.assertEqual([], [f.name for f in target.parent.glob(".axiomcheck-*")])

    def test_emit_refuses_symlink_target(self):
        victim = self.dir / "victim.lean"
        victim.write_text(ap.GENERATED_MARK + "\nprecious\n", encoding="utf-8")
        link = self.project / "Verification" / "AxiomCheck.lean"
        self.symlink(link, victim)
        code, _, err = self.emit(link)
        self.assertEqual(2, code)
        self.assertIn("symlink", err)
        self.assertIn("precious", victim.read_text(encoding="utf-8"))

    def test_scan_does_not_follow_symlinks_out_of_the_tree(self):
        outside = self.dir / "outside"
        outside.mkdir()
        (outside / "Bad.lean").write_text("theorem t : True := sorry\n", encoding="utf-8")
        self.symlink(self.project / "Verification" / "linkdir", outside, directory=True)
        self.symlink(self.project / "Verification" / "LinkFile.lean", outside / "Bad.lean")
        code, out, err = h.run_main(ap.main, [str(self.project)])
        self.assertEqual(0, code, out)
        self.assertIn("skipping symlink", err)

    def test_input_files_must_be_regular_files(self):
        code, _, err = h.run_main(ap.main, ["--allow-file", str(self.dir), str(self.project)])
        self.assertEqual(2, code)
        self.assertIn("not a regular file", err)
        code, _, err = h.run_main(ap.main, ["--check-axiom-log", str(self.dir / "nope.log"), str(self.project)])
        self.assertEqual(2, code)

    def test_module_name_outside_project_is_none_not_a_crash(self):
        stray = self.dir / "Stray.lean"
        stray.write_text("theorem s : True := trivial\n", encoding="utf-8")
        self.assertIsNone(ap.module_name(stray))


if __name__ == "__main__":
    unittest.main()