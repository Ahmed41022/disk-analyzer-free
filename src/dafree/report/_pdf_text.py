"""Repair logical Unicode text in Qt-generated Arabic font maps."""

import re
import unicodedata
from io import BytesIO

from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject, StreamObject

_RANGES = re.compile(rb"beginbfrange\s+(.*?)\s+endbfrange", re.DOTALL)
_ARRAY = re.compile(rb"\[[^\]]*\]")
_GLYPH = re.compile(rb"<([0-9a-fA-F]{4}(?:[0-9a-fA-F]{4})*)>")


def _normalize_cmap(data: bytes) -> bytes:
    """Normalize only the destination text in Qt's bfrange arrays."""
    has_arabic_text = False

    def normalize_glyph(match: re.Match[bytes]) -> bytes:
        nonlocal has_arabic_text
        value = bytes.fromhex(match[1].decode("ascii")).decode("utf-16-be", "surrogatepass")
        logical = "".join(
            unicodedata.normalize("NFKC", character)
            if "\ufb50" <= character <= "\ufdff" or "\ufe70" <= character <= "\ufefc"
            else character
            for character in value
        )
        has_arabic_text |= logical != value or any(
            "\u0600" <= character <= "\u06ff" for character in logical
        )
        # The glyph map uses tabs for some spacing inside shaped Arabic runs.
        logical = logical.replace("\t", " ")
        if logical == value:
            return match[0]
        return b"<" + logical.encode("utf-16-be", "surrogatepass").hex().encode("ascii") + b">"

    normalized = _RANGES.sub(
        lambda span: _ARRAY.sub(lambda array: _GLYPH.sub(normalize_glyph, array[0]), span[0]),
        data,
    )
    return normalized if has_arabic_text else data


def canonicalize_arabic_text(payload: bytes) -> bytes:
    """Keep embedded glyphs unchanged while mapping text to logical Arabic characters."""
    reader = PdfReader(BytesIO(payload))
    changed = False
    for page in reader.pages:
        resources = page.get("/Resources")
        if resources is None or not isinstance(
            resources := resources.get_object(), DictionaryObject
        ):
            continue
        fonts = resources.get("/Font")
        if fonts is None or not isinstance(fonts := fonts.get_object(), DictionaryObject):
            continue
        for reference in fonts.values():
            font = reference.get_object()
            if not isinstance(font, DictionaryObject):
                continue
            mapping = font.get("/ToUnicode")
            if mapping is None or not isinstance(mapping := mapping.get_object(), StreamObject):
                continue
            original = mapping.get_data()
            normalized = _normalize_cmap(original)
            if normalized != original:
                stream = DecodedStreamObject()
                stream.set_data(normalized)
                font[NameObject("/ToUnicode")] = stream
                changed = True
    if not changed:
        return payload
    output = BytesIO()
    PdfWriter(clone_from=reader).write(output)
    return output.getvalue()
