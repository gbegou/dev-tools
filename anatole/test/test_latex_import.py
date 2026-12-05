"""LaTeX import: commands, nomenclature entries and acronyms, and the report."""

import importlib.util
from pathlib import Path

import pytest

from anatole import Notation, NotationError, NotationSet, Rendered, Style, Translated, to_latex
from anatole.cli import main
from anatole.io import load
from anatole.latex_import import import_latex
from anatole.pandoc import is_available

pytestmark = pytest.mark.skipif(not is_available(), reason="needs pandoc (anatole[office])")

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"
PREAMBLE = (EXAMPLES / "preamble.tex").read_text(encoding="utf-8")


def test_example_preamble() -> None:
    result = import_latex(PREAMBLE, styles=["vect"])
    notations = result.notations
    assert result.imported == (
        *("vect", "velocity", "pressure", "blthickness", "redelta", "norm", "grad", "dd"),
        *("cfd", "wrt"),
    )
    assert result.skipped == ()
    assert result.review == (
        "pressure: no nomenclature entry, the description is to write",
        "grad: no nomenclature entry, the description is to write",
        "dd: no nomenclature entry, the description is to write",
    )
    assert notations.style("vect") == Style("vect", Rendered(r"\boldsymbol{#1}", "bold(#1)"))
    velocity = notations.notation("velocity")
    assert (velocity.style, velocity.symbol) == ("vect", Rendered.both("u"))
    assert velocity.description == Translated({"en": "Velocity"})
    assert velocity.units.latex == r"\si{\metre\per\second}"
    assert velocity.units.typst.startswith("m")  # siunitx, converted
    # \ensuremath and \xspace are dropped; the entry of $\delta$ is found by the definition.
    thickness = notations.notation("blthickness")
    assert thickness.symbol == Rendered(r"\delta", "delta")
    assert thickness.description == Translated({"en": "Boundary-layer thickness"})
    # Uses of other commands become references, in both formats.
    redelta = notations.notation("redelta")
    assert redelta.symbol.latex == r"\mathit{Re}_@{blthickness}"  # exported as _{\blthickness}
    assert redelta.symbol.typst.endswith("_(@{blthickness})")
    assert redelta.description == Translated({"en": "Reynolds number based on @{blthickness}"})
    norm = notations.notation("norm")
    assert (norm.arguments, norm.symbol.latex) == (1, r"\left\lVert #1 \right\rVert")
    assert "#1" in norm.symbol.typst
    assert notations.notation("grad").symbol.latex == r"\operatorname{grad}"
    assert notations.notation("pressure").description == Translated({"en": "pressure"})
    cfd, wrt = notations.acronym("cfd"), notations.acronym("wrt")
    assert (cfd.short, cfd.abbreviation) == (Translated({"en": "CFD"}), False)
    assert (wrt.short, wrt.abbreviation) == (Translated({"en": "w.r.t."}), True)


def test_without_styles_a_template_is_a_notation() -> None:
    notations = import_latex(PREAMBLE).notations
    assert notations.notation("vect").arguments == 1
    velocity = notations.notation("velocity")
    assert (velocity.style, velocity.symbol.latex) == ("", "@{vect}{u}")
    assert velocity.symbol.typst == "bold(u)"  # commands with arguments are expanded in Typst


def test_skipped_and_to_review() -> None:
    result = import_latex(
        r"""
        \newcommand{\x}{x}
        \newcommand{\opt}[2][a]{#1 #2}
        \def\ie{i.e.\@\xspace}
        \makeatletter\newcommand{\my@internal}{a}\makeatother
        \newcommand{\weird}{\unknowncmd{q}}
        \newcommand{\notationnomenclature}{reserved}
        \nomenclature{$\kappa$}{von Karman constant}
        \DeclareAcronym{a1}{short = A, long = aa}
        \DeclareAcronym{nolong}{short = N}
        \newacronym{les}{LES}{large-eddy simulation}
        \newabbreviation[description={for example}]{eg}{e.g.}{exempli gratia}
        % \newcommand{\commented}{c}
        """
    )
    assert result.imported == ("weird", "les", "eg")
    assert result.review == (
        "weird: no nomenclature entry, the description is to write",
        "weird: the Typst symbol is to write (pandoc could not convert it)",
    )
    assert result.notations.notation("weird").symbol.typst == r'"\\unknowncmd{q}"'
    assert result.notations.acronym("eg").abbreviation
    assert result.notations.acronym("eg").description == Translated({"en": "for example"})
    assert sorted(result.skipped) == sorted(
        [
            r"command \opt: it has an optional argument, which notations lack",
            "acronym 'nolong': no short or long form",
            r"nomenclature entry $\kappa$: it is not a command (define a command for it, or "
            + "add it by hand)",
            r"command \x: its name must be two letters or more, letters only",
            r"command \ie: its definition is not a symbol",
            r"command \my@internal: its name must be two letters or more, letters only",
            "notation 'notationnomenclature': the name is reserved (a Typst keyword or an "
            + "export's)",
            "acronym 'a1': its name must be two letters or more, letters only",
        ]
    )


def test_into_an_existing_set(example: NotationSet) -> None:
    result = import_latex(PREAMBLE, example, group="imported", acronym_group="acronyms")
    # The example already has most of them; the set given is not modified.
    assert result.imported == ("grad", "dd")
    assert "grad" not in example
    assert r"command \velocity: 'velocity' is already defined" in result.skipped
    assert "acronym 'cfd': 'cfd' is already defined" in result.skipped
    grad = result.notations.notation("grad")
    assert (grad.group, grad.description) == ("imported", Translated({"en": "grad"}))
    assert result.notations.group("imported").title == Translated({"en": "Imported"})
    again = import_latex(PREAMBLE, result.notations)
    assert again.imported == ()
    assert again.notations == result.notations


def test_texts_in_another_language_need_the_default_one(example: NotationSet) -> None:
    """French texts alone cannot enter a set whose default language is English."""
    result = import_latex(PREAMBLE, example, language="fr")
    assert result.imported == ()
    assert "notation 'grad': description is missing in the default language en" in result.skipped
    assert result.review == ()


def test_language_must_be_declared() -> None:
    with pytest.raises(NotationError, match="language 'fr' is not declared"):
        _ = import_latex(PREAMBLE, language="fr")


def test_round_trip_of_the_latex_export(example: NotationSet) -> None:
    """Importing the LaTeX export gives the entries back: symbols, descriptions, acronyms."""
    result = import_latex(to_latex(example), styles=["vect"])
    back = result.notations
    assert {e.name for e in back} == {e.name for e in example}
    assert back.style("vect").template.latex == r"\boldsymbol{#1}"
    for notation in example.notations:
        imported = back.notation(notation.name)
        assert imported.style == notation.style
        assert imported.arguments == notation.arguments
        assert imported.description["en"].latex == notation.description["en"].latex
        assert imported.units.latex == notation.units.latex
        assert imported.symbol.latex == notation.symbol.latex
    for acronym in example.acronyms:
        imported = back.acronym(acronym.name)
        assert imported.short["en"].latex == acronym.short["en"].latex
        assert imported.long["en"].latex == acronym.long["en"].latex
        assert imported.abbreviation == acronym.abbreviation


@pytest.mark.skipif(importlib.util.find_spec("typst") is None, reason="needs the typst package")
def test_imported_set_compiles_in_typst(tmp_path: Path) -> None:
    import typst

    from anatole import to_typst

    notations = import_latex(PREAMBLE, styles=["vect"]).notations
    _ = (tmp_path / "notations.typ").write_text(to_typst(notations), encoding="utf-8")
    _ = (tmp_path / "document.typ").write_text(
        '#import "notations.typ": *\n$velocity + redelta + grad + norm(x) dd$ #cfd, #wrt\n'
        + "#notation-nomenclature()\n#notation-acronyms()\n",
        encoding="utf-8",
    )
    assert typst.compile(str(tmp_path / "document.typ")).startswith(b"%PDF")


def test_command_line(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    output = tmp_path / "notations.toml"
    preamble = str(EXAMPLES / "preamble.tex")
    assert main(["import", preamble, "-o", str(output), "--style", "vect", "--group", "sym"]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == "to review: pressure: no nomenclature entry, the description is to write"
    assert lines[-1] == f"{output}: 10 imported, 3 to review, 0 skipped"
    notations = load(output)
    assert notations.notation("velocity").group == "sym"
    assert notations.acronym("cfd").group == ""
    # Again: the file is completed, and nothing is imported twice.
    assert main(["import", preamble, "-o", str(output)]) == 0
    assert capsys.readouterr().out.splitlines()[-1].endswith("0 imported, 0 to review, 10 skipped")
    assert load(output) == notations
    assert main(["import", str(tmp_path / "missing.tex"), "-o", str(output)]) == 1


def test_new_file_in_a_language(tmp_path: Path) -> None:
    output = tmp_path / "notations.toml"
    assert main(["import", str(EXAMPLES / "preamble.tex"), "-o", str(output), "-l", "fr"]) == 0
    notations = load(output)
    assert notations.languages == ("fr",)
    assert notations.notation("velocity").description == Translated({"fr": "Velocity"})
    assert isinstance(notations["velocity"], Notation)
