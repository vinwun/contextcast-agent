"""The triage's status list: put an item into a section of ``STATUS.md`` in one call.

The file is written in the user's language, so sections are found by the symbol at the
start of their heading, not by its words. Sections stand in a fixed order, the newest item
first within each, and a section that becomes empty goes. Everything else in the file
(its title, other headings, free text) stays as it is, line endings included.
"""

import re
from dataclasses import dataclass, field
from pathlib import Path

SECTIONS = {  # key: symbol, in the order of the file (closest to finished first)
    "applied": "🔵",
    "ready": "🟢",
    "waiting": "🟡",
    "progress": "🟠",
    "later": "🟣",
    "done": "⚪",
}
ITEM = re.compile(r"^- (\S+) #(\d+)(?: (.*))?$")


class StatusError(ValueError):
    """A change that cannot be made; the message says what to give instead."""


@dataclass
class Item:
    number: int
    line: str  # "- ✨ #11 Sort the list by date"
    subs: list[str]  # the indented lines below it, as they are


@dataclass
class Section:
    heading: str | None  # None for the lines before the first heading
    body: list["Item | str"] = field(default_factory=list)

    @property
    def key(self) -> str | None:
        name = (self.heading or "")[3:].lstrip()
        return next((k for k, s in SECTIONS.items() if name.startswith(s)), None)

    def items(self) -> list[Item]:
        return [b for b in self.body if isinstance(b, Item)]


def put(
    file: Path,
    number: int,
    key: str,
    title: str | None = None,
    subs: list[str] | None = None,
    heading: str | None = None,
) -> str:
    """Put item ``number`` first into section ``key``: move it there, or add it (then
    ``title`` is needed, its kind symbol first). ``subs`` replaces its sub-bullets (an
    empty list removes them; None keeps them); ``title`` replaces its title. ``heading``
    is the section's heading in the user's language, needed only if the file has no such
    section yet."""
    if key not in SECTIONS:
        raise StatusError(f"unknown section {key!r}: one of {', '.join(SECTIONS)}")
    raw = file.read_bytes().decode("utf-8") if file.exists() else "# Status\n"
    newline = "\r\n" if "\r\n" in raw else "\n"
    sections = _parse(raw.replace("\r\n", "\n"))

    item = _take(sections, number)
    if item is None and not title:
        raise StatusError(f"#{number} is not in the list yet: give --title, kind symbol first")
    if title:
        symbol, _, words = title.strip().partition(" ")
        if not words.strip():
            raise StatusError("--title needs the kind symbol, then the title")
        line = f"- {symbol} #{number} {words.strip()}"
        item = Item(number, line, item.subs if item else [])
    assert item is not None
    if subs is not None:
        item.subs = [f"  - {s.strip().removeprefix('- ')}" for s in subs if s.strip()]

    target = next((s for s in sections if s.key == key), None)
    if target is None:
        if not heading:
            raise StatusError(
                f"the list has no section {SECTIONS[key]} {key} yet: give --heading with "
                "its title in the user's language"
            )
        name = heading.strip().lstrip("#").strip()
        if not name.startswith(SECTIONS[key]):
            name = f"{SECTIONS[key]} {name}"
        target = Section(f"## {name}")
        sections.insert(_position(sections, key), target)
    first = next((i for i, b in enumerate(target.body) if isinstance(b, Item)), None)
    target.body.insert(first if first is not None else _start(target.body), item)

    sections = [s for s in sections if s.key is None or _content(s.body)]
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(_render(sections).replace("\n", newline), encoding="utf-8", newline="")
    return f"#{number} → {key}"


def _parse(text: str) -> list[Section]:
    sections = [Section(None)]
    item: Item | None = None
    for line in text.split("\n"):
        if line.startswith("## "):
            sections.append(Section(line))
            item = None
        elif item is not None and line[:1] in (" ", "\t") and line.strip():
            item.subs.append(line)
        elif sections[-1].heading and (match := ITEM.match(line)):
            item = Item(int(match.group(2)), line, [])
            sections[-1].body.append(item)
        else:
            sections[-1].body.append(line)
            item = None
    return sections


def _take(sections: list[Section], number: int) -> Item | None:
    for section in sections:
        for item in section.items():
            if item.number == number:
                section.body.remove(item)
                return item
    return None


def _position(sections: list[Section], key: str) -> int:
    """Where a new section ``key`` goes: before the first section that comes after it."""
    order = list(SECTIONS)
    for i, section in enumerate(sections):
        if section.key and order.index(section.key) > order.index(key):
            return i
    known = [i for i, s in enumerate(sections) if s.key]
    return known[-1] + 1 if known else len(sections)


def _start(body: list[Item | str]) -> int:
    """After the blank lines at the top of a section without items."""
    i = 0
    while i < len(body) and body[i] == "":
        i += 1
    return i


def _content(body: list[Item | str]) -> bool:
    return any(isinstance(b, Item) or b.strip() for b in body)


def _render(sections: list[Section]) -> str:
    parts = []
    for section in sections:
        lines = [section.heading] if section.heading else []
        for block in section.body:
            lines += [block.line, *block.subs] if isinstance(block, Item) else [block]
        while lines and lines[-1] == "":
            lines.pop()
        while section.heading and len(lines) > 1 and lines[1] == "":
            lines.pop(1)  # no blank line between a heading and its first line
        if lines:
            parts.append("\n".join(lines))
    return "\n\n".join(parts) + "\n"
