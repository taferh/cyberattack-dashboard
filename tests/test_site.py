"""The static pages: every script and style they load exists, and the scripts parse (when Node.js is installed)."""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

SITE = Path(__file__).parent.parent / "site"
PAGES = sorted(SITE.glob("*.html"))


@pytest.mark.parametrize("page", PAGES, ids=lambda p: p.name)
def test_local_assets_exist(page):
    html = page.read_text(encoding="utf-8")
    refs = re.findall(r'<(?:script src|link rel="stylesheet" href)="([^"]+)"', html)
    assert refs, "a page without scripts or styles"
    for ref in refs:
        assert (SITE / ref).exists(), f"{page.name} loads {ref}, which is missing"


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed")
def test_scripts_parse_and_share_one_scope(tmp_path):
    """The pages load common.js first, then their own script, as classic scripts sharing one global scope:
    a name declared twice would break the page, so the pairs are checked together."""
    common = (SITE / "common.js").read_text(encoding="utf-8")
    for own in ("app.js", "explore.js"):
        both = tmp_path / f"common+{own}"
        both.write_text(common + "\n" + (SITE / own).read_text(encoding="utf-8"), encoding="utf-8")
        r = subprocess.run(["node", "--check", str(both)], capture_output=True, text=True)
        assert r.returncode == 0, f"{own}: {r.stderr[:500]}"


def test_explorer_patterns_cover_every_dimension():
    """Each kind of thing the explorer can make a row of has a SPARQL pattern for the query it shows."""
    js = (SITE / "explore.js").read_text(encoding="utf-8")
    dims = re.search(r"const DIMS = \{(.*?)\n\};", js, re.S).group(1)
    names = set(re.findall(r"^  (\w+): \{", dims, re.M))
    patterns = re.search(r"const PATTERN = \{(.*?)\n\};", js, re.S).group(1)
    covered = set(re.findall(r"(?:^  |, )(\w+): \(X", patterns, re.M))
    assert names and names == covered, names ^ covered
