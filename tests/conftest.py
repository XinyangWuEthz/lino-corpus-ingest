from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures"
GOLDEN = Path(__file__).parent / "golden"


@pytest.fixture
def fixtures_dir() -> Path:
    return FIXTURES


@pytest.fixture
def golden_dir() -> Path:
    return GOLDEN


@pytest.fixture
def kinetic_guide_pdf() -> bytes:
    return (FIXTURES / "kinetic-guide.pdf").read_bytes()


@pytest.fixture
def sample_sitemap_html() -> str:
    return (FIXTURES / "sample-sitemap.html").read_text(encoding="utf-8")


@pytest.fixture
def sample_page_html() -> str:
    return (FIXTURES / "sample-page.html").read_text(encoding="utf-8")
