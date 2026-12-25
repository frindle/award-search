import json
import re
from pathlib import Path

from src.links import programs

EXT = Path(__file__).resolve().parent.parent / "extension"


def test_extension_only_lists_programs_without_a_terms_ban():
    ids = re.findall(r"^  (\w+):\s+\{ tier", (EXT / "programs.js").read_text(), re.M)
    assert len(ids) == 14
    for i in ids:
        assert i in programs() and programs()[i]["terms"] != "ban", i


def test_manifest_is_small_and_hosts_match_programs():
    m = json.loads((EXT / "manifest.json").read_text())
    assert m["manifest_version"] == 3 and m["permissions"] == ["storage"]
    src = (EXT / "programs.js").read_text()
    for h in m["host_permissions"]:
        assert re.search(r"'%s'" % re.escape(h.split("*.")[1].rstrip("/*")), src), h
    for banned in ("united.com", "aircanada.com", "jetblue.com", "southwest.com", "wyndham", "delta.com", "singaporeair", "hyatt.com", "marriott.com", "choicehotels.com", "britishairways", "klm.com", "airfrance", "flytap", "aeromexico"):
        assert not any(banned in h for h in m["host_permissions"]), banned


def test_extension_never_sends_its_own_requests_to_programs():
    for f in ("page.js", "content.js"):
        t = (EXT / f).read_text()
        assert "XMLHttpRequest.prototype.send" not in t
    assert "fetch(" not in (EXT / "content.js").read_text()
    bg = (EXT / "background.js").read_text()
    assert bg.count("fetch(") == 2 and "tool.replace" in bg
