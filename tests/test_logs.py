import json

import pytest

from app.logs import bind_request_id, clear_request_id, configure_logging, get_logger

KEY = "test-auth-key-1234567890"


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    monkeypatch.setenv("URLHAUS_AUTH_KEY", KEY)
    configure_logging()
    clear_request_id()
    yield
    clear_request_id()


def _lines(capsys) -> list[dict]:
    out = capsys.readouterr().out
    return [json.loads(line) for line in out.splitlines() if line.strip()]


def test_line_has_request_id_event_level_timestamp(capsys):
    rid = bind_request_id()
    get_logger("t").info("checked", host="example.com")
    (line,) = _lines(capsys)
    assert line["request_id"] == rid
    assert len(rid) == 32
    assert line["event"] == "checked"
    assert line["level"] == "info"
    assert "timestamp" in line
    assert line["host"] == "example.com"


def test_given_request_id_is_used(capsys):
    bind_request_id("abc123")
    get_logger("t").info("x")
    assert _lines(capsys)[0]["request_id"] == "abc123"


def test_request_ids_do_not_leak(capsys):
    first = bind_request_id()
    get_logger("t").info("one")
    clear_request_id()
    get_logger("t").info("between")
    second = bind_request_id()
    get_logger("t").info("two")
    one, between, two = _lines(capsys)
    assert one["request_id"] == first
    assert "request_id" not in between
    assert two["request_id"] == second != first


def test_full_url_reduced_to_host(capsys):
    get_logger("t").info("hop", target="https://evil.example/secret/path?token=abc123")
    out = capsys.readouterr().out
    assert "/secret/path" not in out
    assert "token=abc123" not in out
    assert "://" not in out
    assert json.loads(out)["target"] == "evil.example"


def test_url_in_message_text_reduced(capsys):
    get_logger("t").info("failed https://evil.example/a?b=1 badly")
    out = capsys.readouterr().out
    assert "/a?b=1" not in out
    assert "evil.example" in out


def test_nested_values_redacted(capsys):
    get_logger("t").info("x", hops=[{"u": "http://h.example/p?q=1"}], d={"k": "http://i.example/z"})
    out = capsys.readouterr().out
    assert "/p?q=1" not in out
    assert "/z" not in out
    assert "h.example" in out and "i.example" in out


@pytest.mark.parametrize("key", ["url", "link", "raw", "path", "query", "location"])
def test_forbidden_keys_removed(capsys, key):
    get_logger("t").info("x", **{key: "anything-here"}, host="a.example")
    (line,) = _lines(capsys)
    assert key not in line
    assert "anything-here" not in json.dumps(line)
    assert line["host"] == "a.example"


def test_auth_key_redacted(capsys):
    get_logger("t").info(f"header was {KEY}", detail=f"Auth-Key: {KEY}")
    out = capsys.readouterr().out
    assert KEY not in out
    assert "[redacted]" in out


def test_no_key_set_still_logs(capsys, monkeypatch):
    monkeypatch.delenv("URLHAUS_AUTH_KEY")
    get_logger("t").info("ok")
    assert _lines(capsys)[0]["event"] == "ok"


def test_configure_twice_does_not_duplicate(capsys):
    configure_logging()
    configure_logging()
    get_logger("t").info("once")
    assert len(_lines(capsys)) == 1


def test_closed_capture_stream_does_not_break_later_logging(capsys):
    """Regression: a logger configured under a capture stream must not keep writing to it."""
    import io
    import sys

    first = io.StringIO()
    real = sys.stdout
    sys.stdout = first
    configure_logging()
    sys.stdout = real
    first.close()
    get_logger("x").info("after_close")
    assert "after_close" in capsys.readouterr().out
