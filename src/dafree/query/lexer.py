"""Tokenize query text without losing Python character offsets."""

from dataclasses import dataclass

from dafree.api.errors import QueryError
from dafree.i18n import N_


@dataclass(frozen=True)
class Token:
    """Decoded token and half-open offsets in the original Python string."""

    kind: str
    value: str
    span: tuple[int, int]


_ESCAPES = {'"': '"', "\\": "\\", "/": "/", "n": "\n", "r": "\r", "t": "\t", "b": "\b", "f": "\f"}
_HEX_DIGITS = frozenset("0123456789abcdefABCDEF")
_UNICODE_DIGITS = 4
_HIGH_SURROGATE_START, _HIGH_SURROGATE_END = 0xD800, 0xDBFF
_LOW_SURROGATE_START, _LOW_SURROGATE_END = 0xDC00, 0xDFFF


def _quoted(text: str, start: int) -> tuple[Token, int]:
    result: list[str] = []
    cursor = start + 1
    while cursor < len(text):
        char = text[cursor]
        if char == '"':
            return Token("VALUE", "".join(result), (start, cursor + 1)), cursor + 1
        if char != "\\":
            result.append(char)
            cursor += 1
            continue
        escape = cursor
        cursor += 1
        if cursor == len(text):
            break
        char = text[cursor]
        if char == "u":
            digits = text[cursor + 1 : cursor + 5]
            if len(digits) != _UNICODE_DIGITS or not set(digits) <= _HEX_DIGITS:
                raise QueryError(
                    (escape, min(cursor + 5, len(text))), N_("Invalid Unicode escape.")
                )
            code = int(digits, 16)
            cursor += 5
            if code == 0:
                raise QueryError(
                    (escape, cursor), N_("Search text cannot contain a NUL character.")
                )
            if (
                _HIGH_SURROGATE_START <= code <= _HIGH_SURROGATE_END
                and text[cursor : cursor + 2] == "\\u"
            ):
                tail = text[cursor + 2 : cursor + 6]
                if len(tail) == _UNICODE_DIGITS and set(tail) <= _HEX_DIGITS:
                    low = int(tail, 16)
                    if _LOW_SURROGATE_START <= low <= _LOW_SURROGATE_END:
                        code = 0x10000 + ((code - 0xD800) << 10) + low - 0xDC00
                        cursor += 6
            result.append(chr(code))
            continue
        # Preserve PCRE2/glob escapes such as backslash-d or backslash-bracket.
        result.append(_ESCAPES.get(char, "\\" + char))
        cursor += 1
    raise QueryError((start, len(text)), N_("Unterminated quoted value."))


def tokenize(text: str) -> list[Token]:
    """Split operators, grouping and values; hyphens inside words stay literal."""
    if (index := text.find("\0")) >= 0:
        raise QueryError((index, index + 1), N_("Search text cannot contain a NUL character."))
    tokens: list[Token] = []
    cursor = 0
    while cursor < len(text):
        start = cursor
        char = text[cursor]
        if char.isspace():
            cursor += 1
        elif char == '"':
            token, cursor = _quoted(text, cursor)
            tokens.append(token)
        elif char in "(),-":
            tokens.append(Token(char, char, (cursor, cursor + 1)))
            cursor += 1
        elif char in "<>=:":
            cursor += 1
            if char in "<>" and text[cursor : cursor + 1] == "=":
                cursor += 1
            tokens.append(Token("OP", text[start:cursor], (start, cursor)))
        else:
            while (
                cursor < len(text) and not text[cursor].isspace() and text[cursor] not in '(),<>=:"'
            ):
                cursor += 1
            value = text[start:cursor]
            tokens.append(
                Token("OR" if value.casefold() == "or" else "WORD", value, (start, cursor))
            )
    tokens.append(Token("EOF", "", (len(text), len(text))))
    return tokens
