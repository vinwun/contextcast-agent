from pathlib import Path

import pytest

from ctxcast.status import StatusError, put

LIST = """\
# Status

## 🟢 Bereit zum Testen
- ✨ #11 Nach Datum sortieren
  - neueste zuerst
  - prüfen: Kopfzeile zweimal klicken

## 🟠 In Arbeit
- 🐞 #4 Suche ignoriert Akzente

## 🧪 Notizen
frei geschriebener Text

## ⚪ Erledigt
- ❓ #7 Welche Datenbank?
  - SQLite

Einzelheiten: `items/`
"""


@pytest.fixture
def status(tmp_path: Path) -> Path:
    file = tmp_path / "STATUS.md"
    file.write_text(LIST, encoding="utf-8")
    return file


def test_moving_keeps_or_replaces_the_sub_bullets(status: Path) -> None:
    assert put(status, 11, "applied", heading="Zum Testen eingebaut") == "#11 → applied"
    subs = ["Akzente zählen jetzt", "- prüfen: „Café“ suchen"]
    put(status, 4, "ready", subs=subs, heading="Bereit zum Testen")
    put(status, 11, "done", subs=[])
    assert (
        status.read_text(encoding="utf-8")
        == """\
# Status

## 🟢 Bereit zum Testen
- 🐞 #4 Suche ignoriert Akzente
  - Akzente zählen jetzt
  - prüfen: „Café“ suchen

## 🧪 Notizen
frei geschriebener Text

## ⚪ Erledigt
- ✨ #11 Nach Datum sortieren
- ❓ #7 Welche Datenbank?
  - SQLite

Einzelheiten: `items/`
"""
    )


def test_a_new_item_and_a_new_section_in_its_place(status: Path) -> None:
    with pytest.raises(StatusError, match="give --title"):
        put(status, 12, "waiting")
    with pytest.raises(StatusError, match="give --heading"):
        put(status, 12, "waiting", title="✨ Dunkelmodus")
    put(status, 12, "waiting", title="✨ Dunkelmodus: System oder Schalter?", heading="Wartet")
    text = status.read_text(encoding="utf-8")
    assert "- ✨ #4" not in text  # its kind symbol stays 🐞
    assert text.index("## 🟢") < text.index("## 🟡 Wartet\n- ✨ #12 Dunkel") < text.index("## 🟠")


def test_a_new_list_and_line_endings(tmp_path: Path) -> None:
    file = tmp_path / ".ctxcast" / "STATUS.md"
    put(file, 1, "progress", title="✨ Export", heading="In progress")
    assert file.read_text(encoding="utf-8") == "# Status\n\n## 🟠 In progress\n- ✨ #1 Export\n"

    file.write_bytes(file.read_bytes().replace(b"\n", b"\r\n"))
    put(file, 1, "done", title="✨ Export as CSV", heading="Done")
    assert file.read_bytes() == "# Status\r\n\r\n## ⚪ Done\r\n- ✨ #1 Export as CSV\r\n".encode()
