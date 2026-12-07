import http.client
import io
import json
from unittest.mock import Mock

import pytest

from freehand import cli


@pytest.fixture
def endpoint(monkeypatch):
    conn = Mock()

    def connect(host, timeout):
        assert host == "api.openai.com"
        return conn

    monkeypatch.setattr(http.client, "HTTPSConnection", connect)
    monkeypatch.setattr(cli.providers, "api_key", lambda name: "placeholder" if name == "OPENAI_API_KEY" else None)
    return conn


def reply(endpoint, status, body):
    response = io.BytesIO(body)
    response.status = status
    endpoint.getresponse.return_value = response


@pytest.mark.parametrize("stdin", [False, True])
def test_embed(endpoint, monkeypatch, capsys, stdin):
    text = " first line\nsecond line\n"
    monkeypatch.setattr(cli.sys, "stdin", io.StringIO(text))
    reply(endpoint, 200, b'{"data":[{"embedding":[0.125,-1]}]}')
    args = ["--model", "text-embedding-3-large", "-"] if stdin else [text]
    assert cli.main(["embed", *args]) == 0
    method, path, body, headers = endpoint.request.call_args.args
    assert (method, path) == ("POST", "/v1/embeddings")
    assert headers["Authorization"] == "Bearer placeholder"
    assert json.loads(body) == {"input": text, "encoding_format": "float",
                                "model": "text-embedding-3-large" if stdin else "text-embedding-3-small"}
    out, err = capsys.readouterr()
    assert json.loads(out) == [0.125, -1] and not err


@pytest.mark.parametrize("status,body", [(401, b"private details"), (200, b'{"data":[]}'), (200, b"not JSON")])
def test_embed_failed_response(endpoint, capsys, status, body):
    reply(endpoint, status, body)
    assert cli.main(["embed", "private input"]) == 1
    out, err = capsys.readouterr()
    assert not out and err and "private" not in err


@pytest.mark.parametrize("args", [["embed", " "], ["--api-key-env", "UNSET", "embed", "text"]])
def test_embed_invalid_input_or_missing_key(endpoint, capsys, args):
    assert cli.main(args) == 2
    endpoint.request.assert_not_called()
    out, err = capsys.readouterr()
    assert not out and err
