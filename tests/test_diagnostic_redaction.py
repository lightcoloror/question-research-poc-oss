from __future__ import annotations

import json
import traceback

import pytest

from question_research_poc import redaction


def synthetic(kind):
    return "zz" + kind + str(73)


@pytest.mark.parametrize("field", [
    "apiKey", "X-Api-Key", "API KEY", "X-Subscription-Token", "accessToken",
    "refresh_token", "Proxy-Authorization", "Set-Cookie", "session_id",
    "client_secret", "EXAMPLE_API_KEY", "身份证号", "phone_number", "email",
])
def test_nested_fields_are_copied_without_masking_public_metadata(field):
    private = synthetic("field")
    business = {
        "api_key_configured": False, "token_count": 0, "tokens": 12, "tokenizer": "builtin",
        "authorization_required": True, "cookie_count": 3, "keywords": ["甲", "乙"],
        "evidence_key": "ev-2", "monkey": None, "secretariat": "public",
        "max_tokens": 1024, "source_id": "source-22", "weight": 0.25,
    }
    original = {"rows": [{field: private, **business}], "headers": [{"name": field, "value": private}]}
    before = json.dumps(original)
    safe = redaction.redact(original)
    assert json.dumps(original) == before
    assert safe["rows"][0] == {field: redaction.MASK, **business}
    assert safe["headers"] == [{"name": field, "value": redaction.MASK}]
    assert redaction.redact(safe) == safe
    assert json.loads(redaction.redact_text(before)) == safe


@pytest.mark.parametrize("form", [
    "Authorization: Bearer {} ; status=429", "proxy-Authorization: Basic {} ; status=429",
    "Cookie: sid={}; theme={} | status=429", "Set-Cookie: sid={}; HttpOnly | status=429",
    "message 'api_key': '{}' status=429", 'message "token": "{}" status=429',
    "https://docs.invalid/?access%5Ftoken={}&page=2 status=429",
    "https://{}:{}@docs.invalid/ status=429", "https://docs.invalid/?email={}%40example.invalid status=429",
    "GET /?page=1&api-key={}&api-key={} status=429",
    "POST /?Authorization=Bearer+{} status=429", "Bearer {} status=429",
    "mail {}@sample.invalid status=429", "姓名：{} status=429",
    "--api-key={} --page=2 status=429", "--token '{}' status=429",
    "raw API_KEY=1234567{} status=429", "EXAMPLE_API_KEY={} status=429",
    "Cookie: sid={}\r\nX-Api-Key: {}\r\nstatus=429",
])
def test_text_keeps_adjacent_diagnostic_context(form):
    private = synthetic("value")
    dirty = form.format(private, private)
    safe = redaction.redact_text(dirty)
    assert private in dirty and private not in safe
    assert safe.endswith("status=429")
    assert redaction.redact_text(safe) == safe


def test_argv_repeated_headers_and_ordinary_json_are_stable():
    private = synthetic("flag")
    args = ["read", "--api-key", private, "--max-tokens", "42", "--token=" + private]
    output = redaction.redact({"command": args, "source": ("public", "token count")})
    assert output["command"] == ["read", "--api-key", "***", "--max-tokens", "42", "--token=***"]
    assert output["source"] == ("public", "token count")
    raw = '{ "id": "evidence", "max_tokens": 42, "keywords": ["tokenization"] }\n'
    assert redaction.redact_text(raw) == raw
    assert redaction.redact_text("phone +1-202-555-0101 next") == "phone *** next"


def test_clean_error_is_preserved_and_chain_members_are_not_republished():
    clean = LookupError("missing row")
    assert redaction.public_exception(clean) is clean
    private = synthetic("cause")
    try:
        try:
            raise ValueError("Cookie: sid=" + private)
        except ValueError as cause:
            error = RuntimeError("request failed")
            error.add_note("token=" + private)
            raise error from cause
    except RuntimeError as exc:
        public = redaction.public_exception(exc)
    rendered = "".join(traceback.format_exception(public))
    assert private not in rendered and "request failed" in rendered


@pytest.mark.parametrize("form", [
    'Cookie: a="{}"; theme = {} | status=201',
    'Cookie: session={}; other="{}" | status=201',
    'Authorization: Api-Key {} status=201',
    'Authorization: OAuth2 {} status=201',
    'Authorization: Digest username="{}", response="{}" | status=201',
    'Authorization: Bearer "{}" status=201',
    'Bearer "{}" status=201',
    'API Key {} status=201',
    'access_token%3D{}%26status=201',
    'Cookie: session={}; name = {} | status=201',
    "'--token', '{}' status=201",
    'token="{}\nstatus=201',
])
def test_quoted_values_and_encoded_assignments(form):
    private = synthetic("extra")
    raw = form.format(private, private)
    safe = redaction.redact_text(raw)
    assert private not in safe and safe.endswith("status=201")
    assert redaction.redact_text(safe) == safe


def test_request_echo_redaction_does_not_rewrite_diagnostic_prose():
    private = synthetic("echo")
    msg = "API key required, status=401, rejected " + private
    actual = redaction.request_error(msg, "https://docs.invalid/", {"Authorization": "Bot " + private})
    assert actual == "API key required, status=401, rejected ***"
    assert redaction.request_error("data is incomplete", "https://docs.invalid/?token=a") == "data is incomplete"


@pytest.mark.parametrize("form", [
    "Authorization: Bearer\r\n {} status=429", "X-Cookie: sid={}; theme={} | status=429",
    "https://docs.invalid/?headers%5Bapi_key%5D={}&page=2 status=429",
    "https://docs.invalid/?api%255Fkey={}&page=2 status=429",
    "headers={{b'authorization': b'Basic {}'}} status=429",
    "request headers=[('Cookie', 'sid={}')] status=429",
    'detail {{"headers":[{{"name":"api_key","value":"{}"}}]}} status=429',
])
def test_mixed_transport_forms_preserve_status(form):
    private = synthetic("mixed")
    raw = form.format(private, private)
    safe = redaction.redact_text(raw)
    assert private in raw and private not in safe and safe.endswith("status=429")
    assert redaction.redact_text(safe) == safe


def test_header_pairs_are_distinct_from_search_terms():
    private = synthetic("pair")
    payload = {
        "requestHeaders": [("Authorization", "Basic " + private), ["X-Api-Key", private], ("Accept", "text/html")],
        "headers": (("Cookie", "sid=" + private),),
        "keywords": ["token", "economics"], "apiToken": private, "user_phone": private,
        "contactEmail": private, "contactCount": 3,
    }
    clean = redaction.redact(payload)
    assert private not in repr(clean)
    assert clean["keywords"] == payload["keywords"] and clean["contactCount"] == 3
    assert clean["requestHeaders"] == [("Authorization", "***"), ["X-Api-Key", "***"], ("Accept", "text/html")]
    assert clean["headers"] == (("Cookie", "***"),)
    assert payload["requestHeaders"][1][1] == private
