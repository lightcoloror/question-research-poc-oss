import json

import pytest

from question_research_poc import redaction


@pytest.mark.parametrize("template", [
    "GET /?next=token%25253D{}&page=2",
    "GET /?next=token%25252525253D{}&page=2",
    "GET /?next={}%252540example.invalid&page=2",
    r'log \u0022token\u0022\u003a\u0022{}\u0022',
    r'log \\"token\\":\\"{}\\"',
    "token: |\n  {}\n  {}\n",
    "token: >-\n  {}\n\n  {}\n",
    'token = """\n{}\n{}\n"""',
    "token = " + "'" * 3 + "\n{}\n{}\n" + "'" * 3,
    "Cookie: sid={}\r\n theme={}\r\n",
    "Authorization: Bearer\r\n\r\n  value:{}\r\n",
    "X-Api-Key: {}\r\n  value:{}\r\n",
    "X-Api-Key:\r\n  value:{}\r\n",
])
def test_multilayer_and_multiline_diagnostic_values_are_removed(template):
    value = "PLACEHOLDER_VAL_001"
    raw = template.format(value, value) + "\nstatus=201"
    clean = redaction.redact_text(raw)
    assert value not in clean
    assert "***" in clean and clean.endswith("status=201")
    assert redaction.redact_text(clean) == clean


@pytest.mark.parametrize("query", [
    "key=baseline", "key=p_value", "key=metric_v2", "key=primaryMetric",
    "key=primary+metric", "sid=study_2026_01", "sid=12345",
])
def test_research_query_selectors_are_preserved(query):
    url = "https://docs.invalid/?" + query + "&page=2"
    assert redaction.redact_text(url) == url


def test_twice_serialized_value_keeps_internal_quotes_inside_the_mask():
    value = "PLACEHOLDER_VAL_001"
    body = json.dumps({"token": f'Start "{value}" {value}', "public": "keep"})
    for _ in range(2):
        body = json.dumps(body)[1:-1]
    clean = redaction.redact_text("body=" + body + " status=201")
    assert value not in clean
    assert "***" in clean and "keep" in clean and clean.endswith("status=201")
