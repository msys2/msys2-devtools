import tempfile
from pathlib import Path

import pytest

from msys2_devtools.utils import get_gpg_key, get_temp_dir_for_root, vercmp


def test_get_temp_dir_for_root_uses_system_default_or_override(tmp_path, monkeypatch):
    monkeypatch.delenv("MSYS2_REPO_TMPDIR", raising=False)
    system_temp = Path(tempfile.gettempdir())
    assert get_temp_dir_for_root(system_temp) == system_temp

    monkeypatch.setenv("MSYS2_REPO_TMPDIR", str(tmp_path))
    assert get_temp_dir_for_root(tmp_path) == tmp_path


def test_get_gpg_key_requires_nonempty_key(monkeypatch):
    monkeypatch.delenv("GPGKEY", raising=False)
    with pytest.raises(ValueError, match="GPGKEY"):
        get_gpg_key()

    monkeypatch.setenv("GPGKEY", "")
    with pytest.raises(ValueError, match="GPGKEY"):
        get_gpg_key()

    monkeypatch.setenv("GPGKEY", "123AB")
    assert get_gpg_key() == "123AB"


def test_vercmp():

    def test_ver(a, b, res):
        assert vercmp(a, b) == res
        assert vercmp(b, a) == (res * -1)

    test_ver("1.0.0", "2.0.0", -1)
    test_ver("1.0.0", "1.0.0.r101", -1)
    test_ver("1.0.0", "1.0.0", 0)
    test_ver("2019.10.06", "2020.12.07", -1)
    test_ver("1.3_20200327", "1.3_20210319", -1)
    test_ver("r2991.1771b556", "0.161.r3039.544c61f", -1)
    test_ver("6.8", "6.8.3", -1)
    test_ver("6.8", "6.8.", -1)
    test_ver("2.5.9.27149.9f6840e90c", "3.0.7.33374", -1)
    test_ver(".", "", 1)
    test_ver("0", "", 1)
    test_ver("0", "00", 0)
    test_ver(".", "..0", -1)
    test_ver(".0", "..0", -1)
    test_ver("1r", "1", -1)
    test_ver("r1", "r", 1)
    test_ver("1.1.0", "1.1.0a", 1)
    test_ver("1.1.0.", "1.1.0a", 1)
    test_ver("a", "1", -1)
    test_ver(".", "1", -1)
    test_ver(".", "a", 1)
    test_ver("a1", "1", -1)

    # FIXME:
    # test_ver(".0", "0", 1)
