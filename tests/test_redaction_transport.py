"""Transport-level log redaction. All input here is synthetic."""
from __future__ import annotations

import base64
import json
from urllib.parse import quote

import pytest

from question_research_poc import redaction


def _assert_clean(raw, expected):
    assert redaction.redact_text(raw) == expected
    assert redaction.redact_text(expected) == expected
    assert redaction.redact({"detail": raw}) == {"detail": expected}
    assert str(redaction.public_exception(ValueError(raw))) == expected


@pytest.mark.parametrize("field, value", [
    ("api_key", "secret"), ("X-Api-Key", "val"), ("access_token", 'inner "quote" end'),
    ("password", r"slash\path"), ("Authorization", "Bearer tok"), ("Cookie", "sid=a; other=b"),
])
def test_escaped_json_inside_other_text(field, value):
    def packet(item):
        body = json.dumps({"id": 12, field: item, "public": "keep"}, separators=(",", ":"))
        return "body=" + json.dumps(body)[1:-1] + " status=429"

    _assert_clean(packet(value), packet("***"))


def test_multiple_embedded_json_fields_preserve_siblings():
    _assert_clean(r'body={\"api_key\":\"secret\",\"nested\":{\"token\":\"tok\"},\"n\":1} end',
                  r'body={\"api_key\":\"***\",\"nested\":{\"token\":\"***\"},\"n\":1} end')


@pytest.mark.parametrize("key, value", [
    ("next", "https%253A%252F%252Fdocs.invalid%252F%253Fapi_key%253Dval"),
    ("next", "token%253Dtok"), ("u", "a%2540example.invalid"), ("q", "Bearer%20tok"),
    ("q", "Bearer+tok"), ("q", "Bearer%2520tok"), ("u", "a%40example.invalid"),
    ("next", "api%255Fkey%253Dval"), ("next", "https%253A%252F%252Fa%253Ab%2540docs.invalid"),
    ("next", "https%253A%252F%252Fdocs.invalid%253Fsig%253Dopaque"),
    ("next", quote(quote('{"api_key":"val"}', safe=""), safe="")),
    ("next", quote(quote(r'{\"api_key\":\"val\"}', safe=""), safe="")),
])
def test_encoded_values_do_not_swallow_adjacent_fields(key, value):
    head = f"GET https://docs.invalid/?{key}="
    tail = "&page=3&sort=desc#results status=200"
    _assert_clean(head + value + tail, head + "***" + tail)


@pytest.mark.parametrize("joiner", ["\n", "\r\n"])
@pytest.mark.parametrize("head, continuation", [
    ("Authorization: Bearer", "tok"), ("Authorization: Basic", "  val"),
    ("Proxy-Authorization: Bearer ", "\ttok"), ("X-Api-Key:", "  val"),
    ("Cookie: sid=a;", " other=b"), ("Cookie: sid=a; ", "\tother=b; another=c"),
    ("Set-Cookie: id=a;", " other=b; Path=/"),
])
def test_folded_headers_keep_the_next_line(head, continuation, joiner):
    end = joiner + "X-Request-ID: trace-3" + joiner + "status=429"
    raw = head + joiner + continuation + end
    safe = redaction.redact_text(raw)
    assert safe.rstrip().endswith(end)
    assert safe[: -len(end)].split(":", 1)[1].strip() == "***"
    _assert_clean(raw, safe)


@pytest.mark.parametrize("userpass", ["a:b", "user:sample", "user:abc", ":test", "访客:示例", "sample", "tok"])
def test_basic_without_a_field_label(userpass):
    value = base64.b64encode(userpass.encode()).decode()
    _assert_clean("detail Basic " + value + " status=403", "detail Basic *** status=403")
    _assert_clean("?q=Basic%20" + quote(value), "?q=***")


@pytest.mark.parametrize("value", [
    "?key=primary_metric&sig=0.05&sid=study01",
    "?key=effect_size&sig=1e-4&sid=trial-002",
    "?key=author&sig=.01&sid=cohort_A",
    "?key=primary%5Fmetric&sig=0%2E05&sid=study01&page=2",
    "?next=title%253Dpublic%2526page%253D2",
    "Basic research methods", "Basic statistics", "Basic income", "Basic material",
    "X-Api-Key:\nX-Request-ID: 43\nstatus=401",
    "Cookie: ***;\nstatus=401",
    r'body={\"api_key_configured\":false,\"keywords\":[\"token\",\"text\"]}',
])
def test_research_parameters_and_prose_survive_verbatim(value):
    _assert_clean(value, value)


def test_unfinished_authorization_does_not_consume_status():
    _assert_clean("Authorization: Bearer\nstatus=401", "Authorization: ***\nstatus=401")


def test_short_alias_policy_is_shared_with_request_error():
    query = "?key=primary_metric&sig=0.05&sid=study01"
    msg = "primary_metric reported 0.05 from study01 " + query
    assert redaction.request_error(msg, "https://docs.invalid/" + query) == msg


@pytest.mark.parametrize("field", ["key", "sig", "sid", "api_key", "session_id", "signature"])
def test_opaque_values_and_sensitive_fields_still_mask(field):
    private = "zz" + str(12345) + "Sample"
    prefix = "https://docs.invalid/?" + field + "="
    _assert_clean(prefix + private + "&page=1", prefix + "***&page=1")
    assert redaction.request_error("echo " + private, prefix + private) == "echo ***"


@pytest.mark.parametrize("field, value", [
    ("api_key", "primary_metric"), ("signature", "0.05"), ("session_id", "study01"),
])
def test_long_unambiguous_labels_are_never_exempt(field, value):
    _assert_clean("?" + field + "=" + value, "?" + field + "=***")


@pytest.mark.parametrize("fold", ["\n", "\r\n  "])
def test_folded_authorization_echo_has_no_label(fold):
    headers = {"Authorization": "Bearer" + fold + "synthetic73"}
    assert redaction.request_error("echo synthetic73", "https://docs.invalid/", headers) == "echo ***"


@pytest.mark.parametrize("value", ["secret-key", "test_token", "private-key", "access_token"])
def test_a_private_name_as_a_value_is_not_a_public_selector(value):
    _assert_clean("?key=" + value + "&page=2", "?key=***&page=2")


def test_nested_url_can_use_a_double_encoded_key_without_losing_the_public_query():
    _assert_clean("?next=https%253A%252F%252Fdocs.invalid%253Fapi%255Fkey%253Dval&sig=0.01",
                  "?next=***&sig=0.01")


def test_escaped_numeric_and_truncated_values():
    _assert_clean(r'body={\"api_key\":123,\"n\":1}', r'body={\"api_key\":\"***\",\"n\":1}')
    _assert_clean(r'body={\"api_key\":\"private', r'body={\"api_key\":\"***')
