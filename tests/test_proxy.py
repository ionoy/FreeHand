import io
import urllib.error
import urllib.request

import pytest

from freehand import cli, session


@pytest.mark.parametrize("provider,path,status,reply", [
    ("openai-responses", "/responses", 200, b'data: {"delta":"hello"}\r\n\r\n'),
    ("openai-chat", "/chat/completions", 200, b'{ "choices": [] }'),
    ("anthropic", "/v1/messages", 422, b'{ "error": "invalid request" }'),
])
def test_proxy(monkeypatch, capsysbinary, provider, path, status, reply):
    body = b'{ "model": "custom", "unknown": true }\n'
    session.write_settings({"provider": provider, "api_base": "https://example.invalid",
                            "api_key_env": "PROXY_TEST_KEY", "request_extra": {"ignored": True}})
    monkeypatch.setenv("PROXY_TEST_KEY", "placeholder")
    monkeypatch.setattr(cli.sys, "stdin", io.TextIOWrapper(io.BytesIO(body)))

    def send(req, timeout):
        assert req.full_url == "https://example.invalid" + path
        assert req.get_method() == "POST" and req.data == body
        if provider == "anthropic":
            assert req.get_header("X-api-key") == "placeholder"
            raise urllib.error.HTTPError(req.full_url, status, "invalid", {}, io.BytesIO(reply))
        assert req.get_header("Authorization") == "Bearer placeholder"
        response = io.BytesIO(reply)
        response.status = status
        return response

    monkeypatch.setattr(urllib.request, "urlopen", send)
    args = [body.decode()] if provider == "openai-chat" else ["-"]
    assert cli.main(["proxy", *args]) == (1 if status >= 400 else 0)
    out, err = capsysbinary.readouterr()
    assert out == reply
    assert (b"422" in err) if status == 422 else not err
    assert not session.sessions_dir().exists()


@pytest.mark.parametrize("invalid", ["[]", "{", "null", '{"x":NaN}'])
def test_proxy_invalid_json(invalid, capsys):
    assert cli.main(["proxy", invalid]) == 2
    out, err = capsys.readouterr()
    assert not out and "JSON request object" in err
