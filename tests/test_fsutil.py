import pytest

from twsig import fsutil


def test_write_atomic_replaces_whole_file(tmp_path):
    p = tmp_path / "f.txt"
    fsutil.write_atomic(p, "a\n")
    fsutil.write_atomic(p, "b\n")
    assert p.read_text() == "b\n"
    assert [x.name for x in tmp_path.iterdir()] == ["f.txt"]


@pytest.mark.parametrize("line", ["x", "x\n\n", ""])
def test_append_line_requires_one_trailing_newline(tmp_path, line):
    p = tmp_path / "f.txt"
    with pytest.raises(ValueError):
        fsutil.append_line(p, line)
    assert not p.exists()


def test_append_line_appends(tmp_path):
    p = tmp_path / "f.txt"
    fsutil.append_line(p, "a\n")
    fsutil.append_line(p, "b\n")
    assert p.read_text() == "a\nb\n"


def test_publish_never_overwrites(tmp_path):
    target, tmp = tmp_path / "r.json", tmp_path / "r.json.tmp"
    state = {}
    fsutil.publish(tmp, target, "one\n", state)
    assert target.read_text() == "one\n" and state == {"linked": True} and not tmp.exists()
    with pytest.raises(FileExistsError):
        fsutil.publish(tmp, target, "two\n")
    assert target.read_text() == "one\n" and not tmp.exists()


def test_write_bytes_atomic_copies_the_bytes_exactly(tmp_path):
    p = tmp_path / "f.bin"
    data = b"a\r\n\xff\x00\n"
    fsutil.write_bytes_atomic(p, b"old")
    fsutil.write_bytes_atomic(p, data)
    assert p.read_bytes() == data
    assert [x.name for x in tmp_path.iterdir()] == ["f.bin"]
