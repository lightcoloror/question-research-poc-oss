"""Redact copies at diagnostic boundaries, never the live request.

This small stdlib-only module is also shipped by the companion project. Both
CLIs can run without the other installed. Keep their shared fixtures in sync.
"""
from __future__ import annotations

import base64
import binascii
import json
import re
from builtins import BaseExceptionGroup
from typing import Any
from urllib.parse import parse_qsl, unquote_plus, urlsplit

MASK = "***"

# Match complete field names, not substrings such as "key" in "keywords" or
# "token" in "max_tokens". The same grammar serves mappings, flags and text.
_AUTH = r"(?:proxy[-_ ]?)?authorization"
_COOKIE = r"(?:(?:set|x)[-_ ]?)?cookies?"
_CONTACT = r"(?:(?:contact|user|personal)[-_ ]?)?"
_PHONE = _CONTACT + r"(?:phone(?:[-_ ]?(?:number|no))?|mobile(?:[-_ ]?(?:phone|number))?|tel(?:ephone)?|手机(?:号(?:码)?)?|电话(?:号码)?)"
_FIELD = (
    rf"{_AUTH}|{_COOKIE}|{_PHONE}|"
    r"(?:x[-_ ]?)?(?:(?:access|refresh|session|auth|api|id|bearer|csrf|subscription|security)[-_ ]?)?token|"
    r"(?:x[-_ ]?(?:goog[-_ ]?)?)?api[-_ ]?key|(?:private|secret|access)[-_ ]?key(?:[-_ ]?id)?|"
    r"(?:client[-_ ]?|api[-_ ]?)?secret|password|passwd|session[-_ ]?id|"
    r"x[-_]amz[-_](?:credential|signature|security[-_]token)|signature|"
    rf"{_CONTACT}e[-_ ]?mail(?:[-_ ]?address)?|(?:id|identity|passport)[-_ ]?(?:card|number|no)|"
    r"national[-_ ]?id|ssn|full[-_ ]?name|邮箱(?:地址)?|身份证(?:号(?:码)?)?|姓名|密钥|密码"
)
_NAME = re.compile(rf"(?:{_FIELD})", re.I)
_PREFIXED = r"[a-z0-9_.-]{1,64}[-_.](?:api[-_]?key|access[-_]?token|auth[-_]?token|token|password|secret)"
_PRIVATE_NAME = re.compile(_PREFIXED, re.I)
# These names have legitimate research meanings. Make exceptions only for
# recognizable field selectors, statistics and study IDs, never for api_key,
# signature or session_id. Opaque values still default to private.
_PUBLIC_QUERY = {
    "key": re.compile(r"(?:[a-z]{2,16}(?:[_-][a-z]{2,16}){1,3}|author|title|year|doi|topic|metric|outcome|baseline|p_value|metric_v[0-9]+|primaryMetric|primary[ +]metric)"),
    "sig": re.compile(r"(?:0|1|0?\.\d{1,12}|1\.0+|\d(?:\.\d+)?[eE]-\d{1,3})"),
    "sid": re.compile(r"(?:study|trial|sample|cohort|group|subject|site|survey|source|series)[_-]?[a-z0-9]{1,8}(?:_[0-9]{1,8}){0,2}|[0-9]{5}", re.I),
}
_QUERY = re.compile(r"""([?&#;])([^\s?&#;=<>\"']{1,128})=([^\s&#;<>\"']*)""")
_USERINFO = re.compile(r"(?i)(\b[a-z][a-z0-9+.-]{0,31}://)[^/\s?#@]+@")
_QUOTED = r"""(?:"(?:[^"\\\r\n]|\\.)*(?:"|(?=[\r\n]|$))|'(?:[^'\\\r\n]|\\.)*(?:'|(?=[\r\n]|$)))"""
_MULTILINE = (
    r'"{3}[\s\S]*?(?:"{3}|\Z)|\x27{3}[\s\S]*?(?:\x27{3}|\Z)'
    r'|[|>][1-9+-]{0,2}[ \t]*(?:#[^\r\n]*)?(?:\r?\n(?:[ \t]+[^\r\n]*|(?=\r?\n)))+'
)
_ATOM = r"""[^\s&,;#|<>\"'\]\[{}()，；]+"""
# Indented lines are folded values, except for recognized diagnostic fields.
_FOLD = r"(?:\r?\n[ \t]*\r?\n|\r?\n)[ \t]++(?!(?:status(?:_code)?|request[-_]id|trace[-_]id)[ \t]*[:=])"
_SEPARATOR = rf"""["']?[ \t]*[:=：][ \t]*(?:{_FOLD})?(?:b(?=["']))?"""
# Do not eat the following HTTP status or request ID. Only cookies have
# semicolon-delimited pairs, and only an auth value has a two-word scheme.
_VALUE = rf"(?:{_QUOTED}|{_ATOM})"
_PAIR = rf"[\w.+%-]+[ \t]*=[ \t]*{_VALUE}?"
_COOKIE_PART = rf"(?:{_PAIR}|{_ATOM})"
_COOKIE_VALUE = rf"{_COOKIE_PART}(?:[ \t]*(?:;[ \t]*(?:{_FOLD})?|{_FOLD}){_COOKIE_PART})*"
_AUTH_VALUE = (
    rf"(?:digest[ \t]+{_PAIR}(?:[ \t]*,[ \t]*{_PAIR})*|"
    rf"(?:bearer|basic|token|bot|api[-_]?key|oauth2?)(?:[ \t]*{_FOLD}|[ \t]*\r?\n(?![\w-]+[ \t]*[:=])|[ \t]+){_VALUE}|{_ATOM})"
)
_PHONE_VALUE = r"\+?\d(?:[ \t()-]*\d){6,17}(?![\w-])"
_LABEL = rf"(?:{_FIELD}|{_PREFIXED})"


def _special(label: str, value: str) -> re.Pattern[str]:
    return re.compile(
        rf"""(?<![\w-])(?P<label>(?:--)?(?:{label}){_SEPARATOR}|--(?:{label})[ \t]+)"""
        rf"""(?P<value>{_MULTILINE}|{_QUOTED}|{value})(?:[ \t]*{_FOLD}[^\r\n]+)*""", re.I,
    )


_ASSIGNMENT = _special(_LABEL, _ATOM)
# A JSON string embedded in another log line has escaped delimiters.
# Four backslashes encode a literal slash, three plus a quote an inner
# quote. Do not unescape the line or change any neighboring JSON fields.
_ESCAPED_JSON = re.compile(
    rf'(?P<label>\\"{_LABEL}\\"[ \t]*:[ \t]*)'
    r'(?:\\"(?:[^\\\r\n]|\\{4}|\\{3}"|\\{2}[^\\\r\n]|\\[^"\\\r\n])*(?P<end>\\"|(?=[\r\n]|$))'
    r'|(?:-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?|true|false|null)(?=[\s,}\]]|$))', re.I,
)
_ENCODED = re.compile(
    rf"(?<![\w-])(?P<label>{_LABEL}%3[ad])(?P<value>[^\s&#]+?)(?=%26|%23|%0[ad]|[\s&#]|$)", re.I,
)
_COOKIES = _special(_COOKIE, _COOKIE_VALUE)
_AUTHORIZATION = _special(_AUTH, _AUTH_VALUE)
_PHONES = _special(_PHONE, _PHONE_VALUE)
_ARGV = re.compile(
    rf"""(?P<label>["']--{_LABEL}["'][ \t]*,[ \t]*)(?P<value>{_QUOTED})""", re.I,
)
# Header tuples and name/value records also occur inside exception reprs.
_HEADER_PAIR = re.compile(
    rf"""(?P<label>[\[(]\s*b?["']{_LABEL}["']\s*,\s*b?)(?P<value>{_QUOTED})""", re.I,
)
_HEADER_RECORD = re.compile(
    rf"""(?P<label>["']name["']\s*:\s*["']{_LABEL}["']\s*,\s*["']value["']\s*:\s*)(?P<value>{_QUOTED})""",
    re.I,
)
_SCHEME = re.compile(rf"\b(?P<label>Bearer[ \t]+)(?![=:：])(?P<value>{_VALUE})", re.I)
_BASIC = re.compile(r'\b(?P<label>Basic[ \t]+)(?P<value>[a-zA-Z0-9+/]{2,}={0,2})(?![\w+/=-])', re.I)
# Without a separator, "API key required" is common diagnostic prose.
_BARE_API = re.compile(
    rf"\b(?P<label>api[-_ ]?key[ \t]+)(?P<value>{_QUOTED}|(?=[\w.-]*\d)[\w.-]{{6,}})", re.I,
)
_PROVIDER = re.compile(r"(?i)(?<![\w-])(?:(?:sk|tvly|ydc|jina|mk|bsa|fc)-|gh[pousr]_|github_pat_)[a-z0-9_-]{12,}")
_EMAIL = re.compile(r"(?i)(?<![\w.+-])[a-z0-9_.%+-]{1,64}@(?:[a-z0-9-]{1,63}\.)+[a-z]{2,63}\b")
_PERSONAL_NUMBER = re.compile(
    r"(?<![\w])(?:"
    r"(?:\+?86[ -]?)?1[3-9]\d[ -]?\d{4}[ -]?\d{4}|"
    r"\+1[ -]?\(?\d{3}\)?[ -]?\d{3}[ -]?\d{4}|"
    r"[1-9]\d{5}(?:19|20)\d{2}(?:0[1-9]|1[012])(?:0[1-9]|[12]\d|3[01])\d{3}[\dXx]"
    r")(?![\w])"
)


def _sensitive(name: str) -> bool:
    name = name.strip()
    return bool(_NAME.fullmatch(name) or _PRIVATE_NAME.fullmatch(name))


def _query_name(key: str) -> str:
    name = key
    for decoded in _url_layers(key):
        name = decoded
    name = name.removesuffix("[]")
    if name.endswith("]") and "[" in name:
        name = name.rsplit("[", 1)[-1][:-1]
    return name


def _basic_payload(match: re.Match[str]) -> bool:
    value = match["value"]
    try:
        decoded = base64.b64decode(value + "=" * (-len(value) % 4), validate=True)
    except (ValueError, binascii.Error):
        return False
    # Ordinary phrases such as "Basic research" can also parse as Base64.
    return b":" in decoded or (len(value) >= 4 and not (
        value.isalpha() and (value.islower() or value.istitle() or value.isupper())
    ))


def _private_parameter(name: str, value: str) -> bool:
    if _sensitive(name):
        return True
    public = _PUBLIC_QUERY.get(name.lower())
    if public is None:
        return False
    decoded = unquote_plus(value)
    return _sensitive(decoded) or not public.fullmatch(decoded)


def _url_layers(value: str):
    for _ in range(8):
        decoded = unquote_plus(value)
        if decoded == value:
            return
        yield decoded
        value = decoded


def _encoded_private(value: str) -> bool:
    for value in _url_layers(value):
        if any(pattern.search(value) for pattern in (
            _EMAIL, _PERSONAL_NUMBER, _ASSIGNMENT, _ESCAPED_JSON, _USERINFO, _SCHEME, _PROVIDER,
        )):
            return True
        if any(_basic_payload(m) for m in _BASIC.finditer(value)):
            return True
        if any(_private_parameter(_query_name(m[2]), m[3]) for m in _QUERY.finditer(value)):
            return True
    return False


def _query_value(match: re.Match[str]) -> str:
    sep, key, value = match.groups()
    if _private_parameter(_query_name(key), value) or _encoded_private(value):
        return sep + key + "=" + MASK
    return match[0]


def _replace(match: re.Match[str]) -> str:
    value = match["value"]
    quote = value[0] if value[0] in "\"'" else ""
    return match["label"] + quote + MASK + quote


def redact_text(text: str) -> str:
    """Handle embedded errors, formatted headers, URLs and serialized output."""
    if not text or (not any(c in text for c in "\\ =:@+_%-{[\t：") and not re.search(r"\d{11}", text)):
        return text
    if text.lstrip().startswith(("{", "[")):
        try:
            data = json.loads(text)
        except (ValueError, RecursionError):
            pass
        else:
            cleaned = redact(data)
            if data == cleaned:
                return text
            return json.dumps(cleaned, ensure_ascii=False)
    # Normalize serialized delimiters only when the candidate needs scrubbing.
    if "\\" in text:
        candidate = re.sub(r'\\+u0022|(?<!\\)\\{2,3}"', '"', text, flags=re.I)
        candidate = re.sub(r'\\+u003a', ':', candidate, flags=re.I)
        if candidate != text:
            cleaned = redact_text(candidate)
            if cleaned != candidate:
                return cleaned
    if '\\"' in text:
        text = _ESCAPED_JSON.sub(
            lambda m: m["label"] + r'\"' + MASK + (r'\"' if m["end"] is None else m["end"]), text,
        )
    if "://" in text:
        text = _USERINFO.sub(r"\1***@", text)
    if "=" in text:
        text = _QUERY.sub(_query_value, text)
    if "%3" in text:
        text = _ENCODED.sub(_replace, text)
    if "%25" in text:
        text = re.sub(
            r"""[^\s&?#<>"']+""",
            lambda m: MASK if "%25" in m[0] and _encoded_private(m[0]) else m[0], text,
        )
    if "," in text:
        if "[" in text or "(" in text:
            text = _HEADER_PAIR.sub(_replace, text)
        if ":" in text:
            text = _HEADER_RECORD.sub(_replace, text)
    if any(sep in text for sep in ("=", ":", "：", "--")):
        if "--" in text:
            text = _ARGV.sub(_replace, text)
        text = _COOKIES.sub(_replace, text)
        text = _AUTHORIZATION.sub(_replace, text)
        text = _PHONES.sub(_replace, text)
        text = _ASSIGNMENT.sub(_replace, text)
    if " " in text or "\t" in text:
        text = _SCHEME.sub(_replace, text)
        text = _BASIC.sub(lambda m: _replace(m) if _basic_payload(m) else m[0], text)
        text = _BARE_API.sub(_replace, text)
    if "@" in text:
        text = _EMAIL.sub(MASK, text)
    text = _PERSONAL_NUMBER.sub(MASK, text)
    return _PROVIDER.sub(MASK, text)


def _header_rows(rows: list | tuple) -> list | tuple:
    # Interpret pairs only inside a header collection. A list of search
    # keywords, e.g. ["token", "economics"], is ordinary business data.
    def clean(row: Any) -> Any:
        if isinstance(row, (list, tuple)) and len(row) == 2 and _sensitive(str(row[0])):
            return (row[0], MASK) if isinstance(row, tuple) else [row[0], MASK]
        return redact(row)

    return type(rows)(clean(row) for row in rows)


def redact(value: Any) -> Any:
    """Copy JSON-like trees while preserving ordinary keys, types and order."""
    if isinstance(value, dict):
        # Some HTTP libraries represent headers as name/value records.
        header = value.get("name")
        named_secret = isinstance(header, str) and _sensitive(header)
        cleaned = {}
        for key, child in value.items():
            if _sensitive(str(key)) or (named_secret and key == "value"):
                cleaned[key] = MASK
            elif str(key).lower().endswith("headers") and isinstance(child, (list, tuple)):
                cleaned[key] = _header_rows(child)
            else:
                cleaned[key] = redact(child)
        return cleaned
    if isinstance(value, (list, tuple)):
        result = []
        hide = False
        for child in value:
            result.append(MASK if hide else redact(child))
            hide = isinstance(child, str) and child.startswith("--") and _sensitive(child[2:])
        return tuple(result) if isinstance(value, tuple) else result
    if isinstance(value, str):
        return redact_text(value)
    return value


def request_error(text: str, url: str, headers: dict[str, str] | None = None) -> str:
    """A provider can echo a credential without its label. Scrub before clipping."""
    parts = urlsplit(url)
    fields = [*parse_qsl(parts.query), *(headers or {}).items()]
    values = set()
    for key, value in fields:
        key = _query_name(key)
        if not _private_parameter(key, value):
            continue
        values.add(value)
        if re.fullmatch(_AUTH, key, re.I) and value.strip():
            values.add(value.split(None, 1)[-1].strip())
        if re.fullmatch(_COOKIE, key, re.I):
            values.update(pair.partition("=")[-1].strip() for pair in value.split(";"))
    if parts.password:
        values.add(parts.password)
    for value in sorted(values, key=len, reverse=True):
        if len(value) >= 6:
            text = text.replace(value, MASK)
        elif value:
            text = re.sub(rf"(?<!\w){re.escape(value)}(?!\w)", MASK, text)
    return redact_text(text)


def public_exception(exc: Exception) -> Exception:
    """Preserve clean exceptions. Do not copy raw causes, notes or group members."""
    raw = str(exc)
    message = redact_text(raw)
    if (message == raw and exc.__cause__ is None and exc.__context__ is None
            and not getattr(exc, "__notes__", None) and not isinstance(exc, BaseExceptionGroup)):
        return exc
    if isinstance(exc, ValueError):
        return ValueError(message)
    return RuntimeError(message)
