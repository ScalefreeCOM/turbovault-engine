"""
Naming rules for names the Engine writes into generated output.

The rule classes follow TurboVault Studio's naming rules (#451); keep them in
sync:

- **A. Data Vault names** — hubs, links, satellites, PITs, reference tables,
  the snapshot control table, hash keys, hashdiffs, business key / alias
  columns, derived columns, table aliases and the stage / raw vault schemas.
  The Engine creates these objects, so they must be plain identifiers (a
  letter or ``_``, then letters, digits and ``_``) and unique ignoring case:
  most warehouses fold unquoted identifiers to one case, and dbt names a
  model after its file, which case-insensitive file systems can't tell apart.
  Letters of any alphabet are accepted (``straße``), but names with non-ASCII
  characters are warned about: datavault4dbt changes the case of names with
  Unicode rules while Postgres folds only ASCII letters, so on Postgres the
  generated models can fail. SQL reserved words are warned about too. Names
  over ``MAX_IDENTIFIER_BYTES`` bytes get an info: only Postgres truncates
  them, and the Engine doesn't know the target warehouse.
- **B. Source names** — physical source schemas, databases, tables and
  columns. They already exist in the source database, so spaces, hyphens and
  mixed case are accepted (names that only work quoted are warned about).
  Only control characters, leading or trailing whitespace and the quote
  characters ``"`` and `````` are rejected: no quoting can carry them.
- **C. Display names that feed generated code** — source system and subject
  area names: letters, digits, spaces, ``-``, ``_`` and ``.``. Studio rejects
  anything else; the Engine only warns, as ``technical_name`` turns any
  display name into a safe technical name.

Technical names derived from display names (source system, subject area,
project name) all go through ``technical_name`` so one display name gives the
same folder, dbt source name, stage prefix and tag everywhere.
"""

from __future__ import annotations

import re
import unicodedata
from collections import defaultdict
from collections.abc import Callable, Iterable

# A Data Vault name: letter or underscore first, then letters, digits, _.
# Letters and digits of any alphabet: ``[^\W\d]`` is a word character that
# is not a digit, i.e. a letter or ``_``.
DV_NAME_PATTERN = re.compile(r"[^\W\d]\w*")

DV_NAME_RULE = "must start with a letter or _ and contain only letters, digits and _"

# A name every supported warehouse takes unquoted: ASCII letters, digits, _.
_ASCII_IDENTIFIER_PATTERN = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")

# Tested on Postgres (2026-12, datavault4dbt 2.4.0): datavault4dbt uppercases
# or lowercases column names in Jinja (Unicode: ``ß`` -> ``SS``) in some
# macros and not in others, and Postgres folds only ASCII letters, so the
# spellings no longer meet (satellite v1, stage derived columns).
NON_ASCII_NAME_SUGGESTION = (
    "On Postgres, use ASCII letters (e.g. 'ae' for 'ä', 'ss' for 'ß'); "
    "check the generated models build on other warehouses."
)

# Postgres truncates identifiers longer than this many bytes (NAMEDATALEN - 1);
# the other warehouses allow more. In UTF-8 a non-ASCII letter takes 2 or more
# bytes. As the Engine doesn't know the target warehouse, longer names are an
# info, not a warning.
MAX_IDENTIFIER_BYTES = 63

# Quote characters of the supported platforms: no quoting can carry them.
SOURCE_QUOTE_CHARACTERS = ('"', "`")

# Jinja's expression, statement and comment openers: dbt renders the
# generated models, so a name holding one would run as Jinja.
JINJA_MARKERS = ("{{", "{%", "{#")

DISPLAY_NAME_RULE = "should contain only letters, digits, spaces, -, _ and ."

# Rule C: besides letters and digits (any script), only these characters.
_DISPLAY_NAME_EXTRA_CHARACTERS = frozenset(" -_.")

# Common reserved words of the SQL standard and the warehouses datavault4dbt
# supports. A source name in this list works only when quoted. Not exhaustive:
# it is used for warnings, never to reject a name.
SQL_RESERVED_WORDS: frozenset[str] = frozenset(
    {
        "all", "alter", "and", "any", "as", "asc", "between", "by", "case",
        "cast", "check", "column", "constraint", "create", "cross", "current",
        "current_date", "current_time", "current_timestamp", "current_user",
        "default", "delete", "desc", "distinct", "drop", "else", "end",
        "except", "exists", "false", "fetch", "for", "foreign", "from", "full",
        "grant", "group", "having", "in", "inner", "insert", "intersect",
        "into", "is", "join", "lateral", "left", "like", "limit", "natural",
        "not", "null", "of", "offset", "on", "or", "order", "outer", "primary",
        "qualify", "references", "right", "select", "session_user", "set",
        "some", "table", "then", "to", "true", "union", "unique", "update",
        "user", "using", "values", "when", "where", "window", "with",
    }
)  # fmt: skip

# Fallback when a display name has no character usable in a technical name.
_EMPTY_TECHNICAL_NAME = "unnamed"

# German letters get their conventional spelling instead of losing the
# umlaut (``ü`` → ``ue``, not ``u``); ``ß`` has no decomposition at all and
# would otherwise be dropped. Applied after lowercasing, so ``Ä``/``ẞ`` too.
_TRANSLITERATIONS = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"})


def is_dv_name(name: object) -> bool:
    """Whether ``name`` is a valid Data Vault name (a plain identifier).

    Letters of any alphabet count (``straße``); ``non_ascii_reason`` tells
    which names to warn about. Uses ``fullmatch``: ``$`` in ``re.match`` would
    also accept a trailing newline, which breaks the generated YAML and SQL.
    """
    return isinstance(name, str) and DV_NAME_PATTERN.fullmatch(name) is not None


def non_ascii_reason(name: str) -> str | None:
    """Why a valid Data Vault name may fail on Postgres, or None.

    ``"straße_größe"`` gives a reason naming ``'ß', 'ö'``. A warning, not an
    error: other warehouses are untested and may accept the name.
    """
    found = dict.fromkeys(char for char in name if not char.isascii())
    if not found:
        return None
    characters = ", ".join(repr(char) for char in found)
    return (
        f"contains non-ASCII characters ({characters}); on Postgres the "
        "generated datavault4dbt models can fail on it, as datavault4dbt "
        "changes the case of names with Unicode rules and Postgres folds only "
        "ASCII letters"
    )


def _is_ascii_identifier(name: str) -> bool:
    """Whether ``name`` works unquoted on every supported warehouse."""
    return _ASCII_IDENTIFIER_PATTERN.fullmatch(name) is not None


def is_reserved_word(name: str) -> bool:
    """Whether ``name`` is a common SQL reserved word (any case)."""
    return name.lower() in SQL_RESERVED_WORDS


# Identifier quoting a dbt project writes around a column name where
# datavault4dbt doesn't quote it itself (spec D49): style -> (open, close)
IDENTIFIER_QUOTING: dict[str, tuple[str, str]] = {
    "brackets": ("[", "]"),
    "double_quotes": ('"', '"'),
    "backticks": ("`", "`"),
}


def split_identifier_quoting(name: str) -> tuple[str, str]:
    """``name`` without identifier quotes, and their style ("" when none).

    ``[from]`` -> (``from``, ``brackets``), ``"Index"`` -> (``Index``,
    ``double_quotes``), ``` `to` ``` -> (``to``, ``backticks``). A name that
    only starts or ends with a quote, or holds one inside, is left as is.
    """
    text = name.strip()
    for style, (opening, closing) in IDENTIFIER_QUOTING.items():
        if len(text) > 2 and text[0] == opening and text[-1] == closing:
            inner = text[1:-1]
            if inner.strip() == inner and opening not in inner and closing not in inner:
                return inner, style
    return name, ""


def unquoted_identifier(name: str) -> str:
    """``name`` without identifier quotes (``[from]`` -> ``from``)."""
    return split_identifier_quoting(name)[0]


def quote_identifier(name: str, style: str | None) -> str:
    """``name`` in the identifier quotes of ``style`` (none for "" or None)."""
    if not style or style not in IDENTIFIER_QUOTING:
        return name
    opening, closing = IDENTIFIER_QUOTING[style]
    return f"{opening}{name}{closing}"


def too_long_reason(name: str) -> str | None:
    """Why ``name`` is too long for Postgres, or None.

    Postgres counts bytes, not characters: ``"kontostand_" + "ä" * 30`` has
    41 characters but 71 bytes in UTF-8, and is truncated to 63 bytes.
    """
    size = len(name.encode("utf-8"))
    if size <= MAX_IDENTIFIER_BYTES:
        return None
    return (
        f"has {size} bytes; Postgres truncates names after "
        f"{MAX_IDENTIFIER_BYTES} bytes (other warehouses allow longer names)"
    )


def _unsafe_characters_reason(name: str) -> str | None:
    """Why ``name`` can't go into generated code whatever its quoting, or None.

    Control characters break YAML and SQL; invisible format characters (a
    byte-order mark left at the start of a CSV header, a zero-width space)
    make two names that look the same differ; Jinja markers are run by dbt
    inside the templates' ``{% set yaml_metadata %}`` blocks, and ``{#``
    comments out the rest of the metadata.
    """
    categories = {unicodedata.category(char) for char in name}
    if "Cc" in categories:
        return "contains a control character"
    if "Cf" in categories:
        return "contains an invisible format character (e.g. a byte-order mark)"
    if any(marker in name for marker in JINJA_MARKERS):
        return "contains a Jinja marker ({{, {% or {#)"
    return None


def invalid_source_name_reason(name: str) -> str | None:
    """Why a source schema, database, table or column name can't be used, or None.

    Rule B: anything that exists in the source is accepted except what no
    quoting can carry — control and invisible format characters, Jinja
    markers, leading or trailing whitespace and the platforms' quote
    characters.
    """
    if reason := _unsafe_characters_reason(name):
        return reason
    if name != name.strip():
        return "starts or ends with whitespace"
    if any(quote in name for quote in SOURCE_QUOTE_CHARACTERS):
        return 'contains a quote character (" or `)'
    return None


def invalid_display_name_reason(name: str) -> str | None:
    """Why a source system or subject area name can't be used at all, or None.

    Stricter than a rule C warning: the spelled placeholders
    ``[[ group_name ]]`` / ``[[ source_system_name ]]`` put the name into a
    folder as it is spelled, where a leading ``.`` gives a hidden folder or
    ``..``. Characters no generated code can carry are rejected too.
    """
    if name.startswith("."):
        return "starts with '.', which can't name a folder"
    return _unsafe_characters_reason(name)


def is_display_name(name: str) -> bool:
    """Whether a source system or subject area name follows rule C.

    Letters and digits of any script count (``Müller`` is fine: the technical
    name spells it out), plus spaces, ``-``, ``_`` and ``.``.
    """
    return bool(name.strip()) and all(
        char.isalnum() or char in _DISPLAY_NAME_EXTRA_CHARACTERS for char in name
    )


def source_name_quoting_reason(name: str) -> str | None:
    """Why a source table or column name needs quoting in SQL, or None.

    Names with spaces, hyphens or other special characters, reserved words
    and mixed-case names (folded to one case unless quoted) all need quoting.
    """
    if not _is_ascii_identifier(name):
        return "contains characters other than ASCII letters, digits and _"
    if is_reserved_word(name):
        return "is an SQL reserved word"
    if name != name.lower() and name != name.upper():
        return "mixes upper and lower case"
    return None


def needs_identifier_quoting(name: str) -> bool:
    """Whether a source name only works quoted, whatever the warehouse.

    Narrower than ``source_name_quoting_reason``: reserved words and mixed case
    depend on how the warehouse folds case, so dbt's own quoting settings are
    left in charge of them. Non-ASCII letters (``Straße``) count as special:
    not every warehouse takes them unquoted.
    """
    return not _is_ascii_identifier(name)


def technical_name(display_name: str | None) -> str:
    """The technical name derived from a display name.

    Used for every name the Engine derives: folders, dbt source names, stage
    and pre-stage prefixes, subject-area tags. The name is lowercased, German
    letters are spelled out (``Müller Straße`` → ``mueller_strasse``), other
    accents are dropped (``Café`` → ``cafe``) and every run of other
    characters becomes one ``_``: ``SAP-ERP`` → ``sap_erp``,
    ``Sales & Ops`` → ``sales_ops``. Repeated ``_`` collapse to one and none
    is kept at either end (``Sales (EU)`` → ``sales_eu``), as ``__``
    separates the parts of a stage name (``stg__sap_erp__orders``). The
    result can never hold a path separator or ``..``, so it is safe as a
    folder or file name.
    """
    spelled_out = (display_name or "").lower().translate(_TRANSLITERATIONS)
    ascii_name = (
        unicodedata.normalize("NFKD", spelled_out)
        .encode("ascii", "ignore")
        .decode("ascii")
    )
    collapsed = re.sub(r"[^a-z0-9]+", "_", ascii_name).strip("_")
    return collapsed or _EMPTY_TECHNICAL_NAME


def dbt_project_name(
    display_name: str | None, default: str = "turbovault_project"
) -> str:
    """The dbt project name derived from a project's display name.

    dbt requires a project name that starts with a letter, so a name starting
    with a digit gets a ``project_`` prefix.
    """
    if not display_name or not display_name.strip():
        return default
    name = technical_name(display_name)
    return name if name[0].isalpha() else f"project_{name}"


def spelled_folder_name(display_name: str) -> str:
    """A display name as spelled, usable as one folder.

    For the spelled placeholders ``[[ group_name ]]`` and
    ``[[ source_system_name ]]``: path separators become ``_`` so the name
    stays one folder. Names starting with ``.`` are rejected by validation
    (``invalid_display_name_reason``).
    """
    return display_name.replace("/", "_").replace("\\", "_")


def case_insensitive_collisions[T](
    items: Iterable[T], key: Callable[[T], str] = str
) -> list[list[T]]:
    """Groups of items whose names (``key``) are equal ignoring case.

    ``["hub_Customer", "HUB_CUSTOMER", "hub_order"]`` gives
    ``[["hub_Customer", "HUB_CUSTOMER"]]``. Items whose names are exactly
    equal count once (the first one): duplicates are caught where the names
    are defined.
    """
    by_folded: dict[str, dict[str, T]] = defaultdict(dict)
    for item in items:
        name = key(item)
        by_folded[name.casefold()].setdefault(name, item)
    return [
        list(spellings.values())
        for spellings in by_folded.values()
        if len(spellings) > 1
    ]
