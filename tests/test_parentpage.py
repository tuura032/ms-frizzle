from pathlib import Path

STATIC = Path(__file__).resolve().parent.parent / "frizzle" / "static"
PARENT = (STATIC / "parent.html").read_text(encoding="utf-8")
PARENTJS = (STATIC / "parent.js").read_text(encoding="utf-8")
CSS = (STATIC / "style.css").read_text(encoding="utf-8")
COMBINED = PARENT + "\n" + PARENTJS

# Contract section 3: grownups-page IDs.
PARENT_IDS = [
    "pin-form",
    "pin-input",
    "pin-error",
    "parent-main",
    "status",
    "provider-select",
    "provider-save",
    "voice-status",
    "voice-select",
    "voice-save",
    "flagged-only",
    "conversations",
    "delete-all-btn",
]

# Contract section 3: grownups-page classes (.conv / .conv.flagged / .turn / .turn.flagged / .kind-badge).
# Quoted so they must appear as class names, not as substrings of other words.
PARENT_CLASSES = [
    '"conv"',
    '"flagged"',
    '"turn"',
    '"kind-badge"',
]


def test_parent_ids_in_contract():
    for i in PARENT_IDS:
        assert f'id="{i}"' in COMBINED, f"missing id {i}"


def test_parent_classes_in_contract():
    for c in PARENT_CLASSES:
        assert c in COMBINED, f"missing class {c}"


def test_grownups_css_selectors_present():
    for selector in (
        ".conv",
        ".conv.flagged",
        ".turn",
        ".turn.flagged",
        ".kind-badge",
        ".pin-form",
        "#provider-select",
        "#voice-select",
        "#delete-all-btn",
    ):
        assert selector in CSS, f"missing CSS selector {selector}"


def test_parent_page_no_external_urls_or_cdn():
    for name, blob in (("parent.html", PARENT), ("parent.js", PARENTJS)):
        assert "http://" not in blob, name
        assert "https://" not in blob, name
        assert "cdn" not in blob.lower(), name
