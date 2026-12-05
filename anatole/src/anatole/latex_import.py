r"""Import of the notations and acronyms of a LaTeX file into a notation set.

The import reads, in a LaTeX file (a preamble, a ``.sty``, a whole document):

- the commands: ``\newcommand``, ``\renewcommand``, ``\providecommand``,
  ``\DeclareRobustCommand``, ``\def`` and ``\DeclareMathOperator``, which become notations
  (or styles, for the names given as ``styles``);
- the nomenclature entries, ``\nomenclature{$\velocity$}{Velocity\nomunit{...}}``, which give
  the notations their description and units;
- the acronyms: ``\DeclareAcronym`` (acro), ``\newacronym`` and ``\newabbreviation``
  (glossaries).

The Typst texts are written by pandoc (the optional ``pypandoc-binary`` package) from the
LaTeX ones. A command that uses another imported command refers to it (``@{name}``). What is
not imported, and what is to review, is reported.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import final

from anatole.logging import get_logger
from anatole.model import (
    NAME_PATTERN,
    Acronym,
    Group,
    Item,
    Notation,
    NotationError,
    NotationSet,
    Rendered,
    Style,
    Translated,
)
from anatole.pandoc import run
from anatole.typing import Language

__all__ = ["ImportResult", "import_latex"]

_logger = get_logger(__name__)

_COMMENT = re.compile(r"(?<!\\)%.*")
_HEAD = re.compile(
    r"\\(newcommand|renewcommand|providecommand|DeclareRobustCommand|DeclareMathOperator|def"
    + r"|nomenclature|DeclareAcronym|newacronym|newabbreviation)(\*?)(?![A-Za-z])"
)
_NAME = re.compile(r"\s*\\([A-Za-z@]+)")
_DEF_PARAMETERS = re.compile(r"(?:\s*#\d)*")
_ENSUREMATH = re.compile(r"\\ensuremath\s*\{(.*)\}", re.DOTALL)
_NOMUNIT = re.compile(r"\\nomunit\s*\{")
# What a symbol is not made of: programming, or the internals of a package.
_NOT_A_SYMBOL = re.compile(r"\\(if[A-Za-z]*|else|fi|def|newcommand|expandafter|csname)\b|@")
_SPLIT = "ZZSPLIT"
_ARGUMENT = re.compile(r'\$?upright\("ZZARG(\d)"\)\$?')
_REFERENCE = re.compile(r'upright\("ZZREF([A-Za-z]+)"\)')
_TEXT_REFERENCE = re.compile(r'\$upright\("ZZREF([A-Za-z]+)"\)\$')


@dataclass(frozen=True, slots=True)
class ImportResult:
    """What an import did.

    Attributes
    ----------
    notations
        The notation set, with the imported entries and styles.
    imported
        The names of the entries and styles imported, in order.
    review
        What to check by hand, one message each: a notation without description, a Typst
        text that pandoc could not write.
    skipped
        What was not imported, and why, one message each.
    """

    notations: NotationSet
    imported: tuple[str, ...]
    review: tuple[str, ...]
    skipped: tuple[str, ...]


@dataclass(slots=True)
class _Macro:
    name: str
    arguments: int
    body: str
    description: str = ""
    units: str = ""


@dataclass(slots=True)
class _Acronym:
    name: str
    short: str
    long: str
    abbreviation: bool = False
    description: str = ""


@dataclass(slots=True)
class _Parsed:
    macros: dict[str, _Macro] = field(default_factory=dict[str, _Macro])
    acronyms: dict[str, _Acronym] = field(default_factory=dict[str, _Acronym])
    nomenclature: list[tuple[str, str]] = field(default_factory=list[tuple[str, str]])
    skipped: list[str] = field(default_factory=list[str])


@final
class _Scanner:
    """Reads the arguments that follow a command in a LaTeX text."""

    def __init__(self, text: str, position: int) -> None:
        self.text = text
        self.position = position

    def _skip_spaces(self) -> None:
        while self.position < len(self.text) and self.text[self.position].isspace():
            self.position += 1

    def _balanced(self, opening: str, closing: str) -> str | None:
        """Read ``opening ... closing`` (braces balanced inside); ``None`` if it is not next."""
        self._skip_spaces()
        if not self.text.startswith(opening, self.position):
            return None
        depth, index = 0, self.position
        while index < len(self.text):
            char = self.text[index]
            if char == "\\":
                index += 2
                continue
            if char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
            if (char == closing and depth == 0) and (closing == "}" or index > self.position):
                content = self.text[self.position + 1 : index]
                self.position = index + 1
                return content
            index += 1
        return None

    def group(self) -> str | None:
        """Read a ``{...}`` argument."""
        return self._balanced("{", "}")

    def optional(self) -> str | None:
        """Read a ``[...]`` argument."""
        return self._balanced("[", "]")

    def name(self) -> str | None:
        r"""Read a command name, written ``{\name}`` or ``\name``."""
        self._skip_spaces()
        if self.text.startswith("{", self.position):
            content = self.group()
            match = _NAME.fullmatch(content or "")
        else:
            match = _NAME.match(self.text, self.position)
            if match:
                self.position = match.end()
        return match.group(1) if match else None


def _key_values(text: str) -> dict[str, str]:
    """Parse ``key = value, key = {value, with commas}``."""
    values: dict[str, str] = {}
    depth, start = 0, 0
    for index, char in enumerate(text + ","):
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
        elif char == "," and depth == 0:
            key, _, value = text[start:index].partition("=")
            value = value.strip()
            if value.startswith("{") and value.endswith("}"):
                value = value[1:-1]
            if key.strip():
                values[key.strip()] = value.strip()
            start = index + 1
    return values


def _clean_body(body: str) -> str:
    r"""Return the symbol of a command body: without ``\ensuremath`` and ``\xspace``."""
    body = re.sub(r"\\xspace\b", "", body).strip()
    if match := _ENSUREMATH.fullmatch(body):
        body = match.group(1).strip()
    return body


def _parse(text: str) -> _Parsed:  # noqa: PLR0912  # one branch per LaTeX command
    parsed = _Parsed()
    text = _COMMENT.sub("", text)
    for head in _HEAD.finditer(text):
        command, star = head.group(1), head.group(2)
        scanner = _Scanner(text, head.end())
        if command == "nomenclature":
            _ = scanner.optional()
            symbol, description = scanner.group(), scanner.group()
            if symbol is not None and description is not None:
                parsed.nomenclature.append((symbol.strip(), description.strip()))
        elif command == "DeclareAcronym":
            name, options = scanner.group(), scanner.group()
            if name is None or options is None:
                continue
            values = _key_values(options)
            if "short" not in values or "long" not in values:
                parsed.skipped.append(f"acronym {name!r}: no short or long form")
                continue
            short = re.sub(r"\\acdot\b", ".", values["short"])
            parsed.acronyms[name] = _Acronym(
                name,
                short,
                values["long"],
                abbreviation=values.get("first-style") == "short",
                description=values.get("extra", ""),
            )
        elif command in {"newacronym", "newabbreviation"}:
            options = _key_values(scanner.optional() or "")
            name, short, long = scanner.group(), scanner.group(), scanner.group()
            if name is None or short is None or long is None:
                continue
            abbreviation = command == "newabbreviation" and options.get("category") != "acronym"
            parsed.acronyms[name] = _Acronym(
                name, short, long, abbreviation, options.get("description", "")
            )
        else:
            name = scanner.name()
            if name is None:
                continue
            arguments = 0
            if command == "def":
                parameters = _DEF_PARAMETERS.match(text, scanner.position)
                assert parameters is not None
                arguments = parameters.group(0).count("#")
                scanner.position = parameters.end()
            elif command != "DeclareMathOperator":
                count = scanner.optional()
                if count is not None and not count.strip().isdigit():
                    continue
                arguments = int(count) if count else 0
                if scanner.optional() is not None:
                    parsed.skipped.append(
                        f"command \\{name}: it has an optional argument, which notations lack"
                    )
                    continue
            body = scanner.group()
            if body is None:
                continue
            if command == "DeclareMathOperator":
                body = rf"\operatorname{star}{{{body.strip()}}}"
            parsed.macros[name] = _Macro(name, arguments, _clean_body(body))
    return parsed


def _attach_nomenclature(parsed: _Parsed) -> None:
    """Give the commands the description and units of their nomenclature entry."""
    by_body = {macro.body: macro for macro in parsed.macros.values()}
    for symbol, description in parsed.nomenclature:
        math = symbol.strip().removeprefix("$").removesuffix("$").strip()
        name = _NAME.match(math)
        # The command itself, with dots for its arguments if any, or its definition.
        if name and name.group(1) in parsed.macros and not math[name.end() :].strip(" {}\\cdot"):
            macro = parsed.macros[name.group(1)]
        else:
            macro = by_body.get(math)
        if macro is None:
            parsed.skipped.append(
                f"nomenclature entry {symbol}: it is not a command (define a command for it, or "
                + "add it by hand)"
            )
            continue
        units, text = "", description
        if unit := _NOMUNIT.search(description):
            scanner = _Scanner(description, unit.end() - 1)
            units = scanner.group() or ""
            text = description[: unit.start()] + description[scanner.position :]
        macro.description, macro.units = text.strip(), units.strip()


@final
class _Converter:
    """Writes the Typst texts with pandoc, in one run."""

    def __init__(self, parsed: _Parsed, names: Iterable[str]) -> None:
        self.names = sorted(names, key=len, reverse=True)
        self.arity = {name: macro.arguments for name, macro in parsed.macros.items()}
        # The commands with arguments are expanded by pandoc: it needs their definitions.
        self.preamble = [
            rf"\newcommand{{\{macro.name}}}[{macro.arguments}]{{{macro.body}}}"
            for macro in parsed.macros.values()
            if macro.arguments
        ]
        self.snippets: list[str] = []
        self.results: list[str] = []
        self.failed: set[int] = set()

    def _references(self, text: str, replacement: str, own: str) -> str:
        r"""Replace ``\name`` of the imported commands without arguments (``own`` aside)."""
        for name in self.names:
            if name != own and not self.arity.get(name):
                text = re.sub(rf"\\{name}(?![A-Za-z])", replacement.replace("NAME", name), text)
        return text

    def anatole(self, text: str, own: str = "") -> str:
        r"""Return a LaTeX text with its uses of imported commands as references."""
        for name in self.names:
            if name != own:
                # ``{\name}``, as the exports write a reference, or ``\name``.
                pattern = rf"\{{\\{name}\}}|\\{name}(?![A-Za-z])\s*"
                text = re.sub(pattern, lambda _m, n=name: f"@{{{n}}}", text)
        return text

    def add(self, text: str, *, math: bool, own: str = "") -> int:
        """Queue a LaTeX text for conversion; return its ticket for :meth:`typst`."""
        text = re.sub(r"#(\d)", r"\\text{ZZARG\1}", text)
        text = self._references(text, r"\\ensuremath{\\text{ZZREFNAME}}", own)
        self.snippets.append(f"${text}$" if math else text)
        return len(self.snippets) - 1

    def convert(self) -> None:
        """Run pandoc on the queued texts."""
        if not self.snippets:
            return
        source = "\n".join(self.preamble) + "\n\n" + f"\n\n{_SPLIT}\n\n".join(self.snippets) + "\n"
        output = run(["--from=latex", "--to=typst", "--wrap=none"], source).stdout
        self.results = [part.strip() for part in re.split(rf"^{_SPLIT}$", output, flags=re.M)]
        if len(self.results) != len(self.snippets):
            raise NotationError("import: pandoc returned an unexpected number of texts")
        # Pandoc writes the math it cannot convert as escaped TeX.
        self.failed = {i for i, text in enumerate(self.results) if text.startswith("\\$")}

    def typst(self, ticket: int, *, math: bool) -> str | None:
        """Return the Typst text of a ticket; ``None`` if pandoc could not write it."""
        if ticket in self.failed:
            return None
        text = self.results[ticket]
        if math:
            text = text.removeprefix("$").removesuffix("$").strip()
        text = _ARGUMENT.sub(r"#\1", text)
        text = _TEXT_REFERENCE.sub(r"@{\1}", text) if not math else text
        return _REFERENCE.sub(r"@{\1}", text)


def _style_argument(body: str, styles: Iterable[str]) -> tuple[str, str] | None:
    r"""Return (style, argument) if ``body`` is ``\style{argument}`` for one of ``styles``."""
    for style in styles:
        match = re.match(rf"\\{style}(?![A-Za-z])", body)
        if match:
            scanner = _Scanner(body, match.end())
            argument = scanner.group()
            if argument is not None and not body[scanner.position :].strip():
                return style, argument.strip()
    return None


def _valid_name(name: str) -> str | None:
    """Return why ``name`` cannot be the name of an entry; ``None`` if it can."""
    if not NAME_PATTERN.fullmatch(name):
        return "its name must be two letters or more, letters only"
    return None


def import_latex(  # noqa: PLR0912, PLR0915  # the steps of the import, in order
    text: str,
    notations: NotationSet | None = None,
    *,
    language: Language | None = None,
    styles: Iterable[str] = (),
    group: str = "",
    acronym_group: str = "",
) -> ImportResult:
    r"""Import the commands, nomenclature entries and acronyms of a LaTeX text.

    Parameters
    ----------
    text
        The LaTeX text: a preamble, a package, or a whole document.
    notations
        The notation set to add them to; it is not modified. A new one by default.
    language
        The language of the descriptions, titles and acronyms of the LaTeX text; the default
        language of ``notations`` by default.
    styles
        The names of the commands of one argument to import as styles (``vect`` for
        ``\newcommand{\vect}[1]{\boldsymbol{#1}}``); the commands written ``\vect{u}`` then
        take the style.
    group, acronym_group
        The keys of the groups of the imported notations, and of the imported acronyms and
        abbreviations, created (with their key as title) if they do not exist; none by default.

    Returns
    -------
    ImportResult
        The notation set with the imported items, their names, what to review and what was
        skipped. A notation without nomenclature entry has its name as description, to
        review; a Typst text that pandoc could not write is the LaTeX one as a
        string, to review.

    Raises
    ------
    PandocError
        If pandoc is not available (``pip install 'anatole[office]'``) or fails.
    NotationError
        If ``language`` is not declared in ``notations``, or ``group`` is not a valid key.
    """
    base = notations if notations is not None else NotationSet()
    result = NotationSet(base, base.groups, base.languages, base.styles)
    language = language or result.default_language
    result.check_language(language)
    for key in (group.rpartition(".")[0], group, acronym_group.rpartition(".")[0], acronym_group):
        if key and key not in {g.key for g in result.groups}:
            title = Translated({result.default_language: key.rpartition(".")[2].title()})
            result.add_group(Group(key, title))

    parsed = _parse(text)
    _attach_nomenclature(parsed)
    styles = [name for name in styles if name in parsed.macros]
    review: list[str] = []
    skipped = list(parsed.skipped)

    # Choose what to import.
    macros: dict[str, _Macro] = {}
    for name, macro in parsed.macros.items():
        owner = f"command \\{name}"
        if reason := _valid_name(name):
            skipped.append(f"{owner}: {reason}")
        elif name in result:
            skipped.append(f"{owner}: {name!r} is already defined")
        elif _NOT_A_SYMBOL.search(macro.body) or not macro.body:
            skipped.append(f"{owner}: its definition is not a symbol")
        elif name in styles and macro.arguments != 1:
            skipped.append(f"{owner}: a style takes one argument")
        else:
            macros[name] = macro
    acronyms: dict[str, _Acronym] = {}
    for name, acronym in parsed.acronyms.items():
        owner = f"acronym {name!r}"
        if reason := _valid_name(name):
            skipped.append(f"{owner}: {reason}")
        elif name in result or name in macros:
            skipped.append(f"{owner}: {name!r} is already defined")
        else:
            acronyms[name] = acronym

    # Convert the texts to Typst.
    converter = _Converter(parsed, [*macros, *(s.name for s in result.styles)])
    tickets: dict[tuple[str, str], int] = {}
    styled: dict[str, tuple[str, str]] = {}
    for name, macro in macros.items():
        body = macro.body
        if name not in styles and (found := _style_argument(body, styles)):
            styled[name] = found
            body = found[1]
        tickets[name, "symbol"] = converter.add(body, math=True, own=name)
        if macro.description:
            tickets[name, "description"] = converter.add(macro.description, math=False, own=name)
        if macro.units:
            tickets[name, "units"] = converter.add(macro.units, math=False, own=name)
    for name, acronym in acronyms.items():
        parts = {"short": acronym.short, "long": acronym.long, "description": acronym.description}
        for part, value in parts.items():
            if value:
                tickets[name, part] = converter.add(value, math=False)
    converter.convert()

    def rendered(name: str, part: str, latex: str, *, math: bool) -> Rendered:
        if not latex:
            return Rendered()
        typst = converter.typst(tickets[name, part], math=math)
        if typst is None:
            review.append(f"{name}: the Typst {part} is to write (pandoc could not convert it)")
            # The LaTeX text as a Typst string: wrong, visibly, but the export compiles.
            quoted = '"' + latex.replace("\\", "\\\\").replace('"', '\\"') + '"'
            typst = quoted if math else f"#{quoted}"
        return Rendered(converter.anatole(latex, own=name), typst)

    items: list[Item] = []
    for name, macro in macros.items():
        try:
            if name in styles:
                items.append(Style(name, rendered(name, "symbol", macro.body, math=True)))
                continue
            style, body = styled.get(name, ("", macro.body))
            description = rendered(name, "description", macro.description, math=False)
            if description.is_empty:
                description = Rendered.both(name)
                review.append(f"{name}: no nomenclature entry, the description is to write")
            items.append(
                Notation(
                    name=name,
                    symbol=rendered(name, "symbol", body, math=True),
                    description=Translated({language: description}),
                    units=rendered(name, "units", macro.units, math=False),
                    group=group,
                    arguments=macro.arguments,
                    style=style,
                )
            )
        except NotationError as error:
            skipped.extend(error.problems)
    for name, acronym in acronyms.items():
        try:
            description = rendered(name, "description", acronym.description, math=False)
            items.append(
                Acronym(
                    name=name,
                    short=Translated(
                        {language: rendered(name, "short", acronym.short, math=False)}
                    ),
                    long=Translated({language: rendered(name, "long", acronym.long, math=False)}),
                    description=Translated({} if description.is_empty else {language: description}),
                    group=acronym_group,
                    abbreviation=acronym.abbreviation,
                )
            )
        except NotationError as error:
            skipped.extend(error.problems)

    # Add them, each after the items it uses.
    imported: list[str] = []
    pending = {item.name: item for item in items}

    def add(item: Item, path: tuple[str, ...] = ()) -> None:
        if item.name not in pending:
            return
        del pending[item.name]
        for used in item.references():
            if used in pending and used not in path:
                add(pending[used], (*path, item.name))
        try:
            result.add(item)
            imported.append(item.name)
        except NotationError as error:
            skipped.extend(error.problems)

    for item in items:
        add(item)
    imported.sort(key=[item.name for item in items].index)
    # What is to review in an item that was skipped in the end is of no use.
    kept = tuple(note for note in review if note.partition(":")[0] in imported)
    _logger.info(
        "imported %d items, %d to review, %d skipped", len(imported), len(kept), len(skipped)
    )
    return ImportResult(result, tuple(imported), kept, tuple(skipped))
