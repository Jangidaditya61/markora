import requests

from app.engine import explain_error


def http_error(code):
    r = requests.Response()
    r.status_code = code
    r.url = "https://example.test/x?auth_token=SECRET123"
    return requests.HTTPError(f"{code} Client Error for url: {r.url}", response=r)


def test_rate_limit_and_region_block_are_named():
    assert "rate-limiting" in explain_error(http_error(429)) and "429" in explain_error(http_error(429))
    assert "blocking this server's location" in explain_error(http_error(451))
    assert "server error" in explain_error(http_error(502))
    assert "HTTP 400" in explain_error(http_error(400))


def test_network_errors_and_unreadable_data():
    assert "not reachable" in explain_error(requests.Timeout())
    assert "not reachable" in explain_error(requests.ConnectionError())
    assert "could not read" in explain_error(ValueError("bad json"))
    assert "ChunkedEncodingError" in explain_error(requests.exceptions.ChunkedEncodingError())
    assert "KeyError" in explain_error(KeyError("x"))


def test_messages_never_contain_urls_or_tokens():
    for e in (http_error(429), http_error(451), http_error(500), http_error(400),
              requests.ConnectionError("https://x/?auth_token=SECRET123"), ValueError("auth_token=SECRET123")):
        msg = explain_error(e)
        assert "SECRET123" not in msg and "http" not in msg.lower().replace("(http ", "")
