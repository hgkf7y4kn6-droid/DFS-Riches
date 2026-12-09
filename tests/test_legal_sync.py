from scripts import sync_legal


def test_app_legal_pages_match_the_markdown():
    """The app shows docs/legal/*.md through a generated module; editing one without the other fails here."""
    assert sync_legal.main(["--check"]) == 0
