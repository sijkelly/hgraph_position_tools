import json
import stat

import pytest

from hgraph_position.access import NoAccess
from hgraph_position.page_store import PagesChanged, PageStore


def _store(folder, check=lambda user_id: None):
    return PageStore(folder, check)


def _body(version, saved):
    return json.dumps({"version": version, "saved": saved}).encode()


def test_pages_are_kept_for_each_person_after_a_restart(tmp_path):
    folder = tmp_path / "pages"
    assert _store(folder).read("terry") == {"version": 0, "saved": None}
    assert _store(folder).save("terry", _body(0, {"at": 1})) == {"version": 1}
    assert _store(folder).read("terry") == {"version": 1, "saved": {"at": 1}}
    assert _store(folder).read("Terry")["saved"] is None
    (file,) = folder.iterdir()
    assert stat.S_IMODE(file.stat().st_mode) == 0o600


def test_an_older_version_does_not_replace_a_newer_one(tmp_path):
    store = _store(tmp_path)
    store.save("terry", _body(0, {"at": 1}))
    for version in (0, 2, None):
        with pytest.raises(PagesChanged):
            store.save("terry", _body(version, {"at": 2}))
    assert store.read("terry")["saved"] == {"at": 1}


def test_a_user_id_cannot_name_another_file(tmp_path):
    _store(tmp_path / "pages").save("../../people", _body(0, {}))
    assert [each.name for each in tmp_path.iterdir()] == ["pages"]


@pytest.mark.parametrize("body", [b"", b"[]", b"{}", b'{"version": 0, "saved": []}'])
def test_what_is_not_pages_is_refused(tmp_path, body):
    with pytest.raises(ValueError):
        _store(tmp_path).save("terry", body)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("damage", ["{", "[]", "{}"])
def test_a_damaged_file_is_said_and_left_alone(tmp_path, damage):
    store = _store(tmp_path)
    store.save("terry", _body(0, {}))
    (file,) = tmp_path.iterdir()
    file.write_text(damage)
    with pytest.raises(ValueError, match="damaged"):
        store.read("terry")
    with pytest.raises(ValueError, match="damaged"):
        store.save("terry", _body(1, {}))
    assert file.read_text() == damage


def test_nobody_without_access_can_read_or_save(tmp_path):
    def refuse(user_id):
        raise NoAccess("No")

    with pytest.raises(NoAccess):
        _store(tmp_path, refuse).read("terry")
    with pytest.raises(NoAccess):
        _store(tmp_path, refuse).save("terry", _body(0, {}))
