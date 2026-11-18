import json
import re
from pathlib import Path

import pytest

LOCALES = Path(__file__).parent.parent / "app" / "locales"
ENGLISH = json.loads((LOCALES / "en.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("code", ["fr", "rw", "sw"])
def test_every_language_has_every_text_with_the_same_blanks(code):
    texts = json.loads((LOCALES / f"{code}.json").read_text(encoding="utf-8"))
    assert set(texts) == set(ENGLISH)
    for key, english in ENGLISH.items():
        assert set(re.findall(r"{(\w+)}", texts[key])) == set(re.findall(r"{(\w+)}", english)), key


@pytest.mark.parametrize(("code", "title"), [("rw", "Murakaza neza"), ("sw", "Karibu tena")])
def test_kinyarwanda_and_kiswahili_pages(client, code, title):
    client.get(f"/lang/{code}?next=/login")
    assert title in client.get("/login").text
