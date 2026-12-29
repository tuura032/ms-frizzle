from pathlib import Path

STATIC = Path(__file__).resolve().parent.parent / "frizzle" / "static"
INDEX = (STATIC / "index.html").read_text(encoding="utf-8")
APPJS = (STATIC / "app.js").read_text(encoding="utf-8")
CSS = (STATIC / "style.css").read_text(encoding="utf-8")
COMBINED = INDEX + "\n" + APPJS

# Contract section 3: kid-page IDs.
KID_IDS = [
    "chat",
    "starters",
    "ask-form",
    "question",
    "ask-btn",
    "thinking",
    "new-btn",
    "autoread",
    "grownups-link",
    "mic-btn",
]

# Contract section 3: kid-page classes (.msg.kid / .msg.frizzle / .msg.error / ...).
KID_CLASSES = [
    "msg",
    "kid",
    "frizzle",
    "error",
    "speak-btn",
    "episode-card",
    "suggestion",
    "retry-btn",
    "starter",
    "how-btn",
]


def test_kid_ids_in_contract():
    for i in KID_IDS:
        assert f'id="{i}"' in COMBINED, f"missing id {i}"


def test_question_maxlength_300():
    assert 'maxlength="300"' in INDEX


def test_kid_classes_in_contract():
    for c in KID_CLASSES:
        assert c in COMBINED, f"missing class {c}"


def test_how_btn_styled():
    assert ".how-btn" in CSS


def test_no_external_urls_or_cdn():
    for name, blob in (("index.html", INDEX), ("app.js", APPJS), ("style.css", CSS)):
        assert "http://" not in blob, name
        assert "https://" not in blob, name
        assert "cdn" not in blob.lower(), name
