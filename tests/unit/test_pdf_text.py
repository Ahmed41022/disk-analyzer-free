"""Qt's PDF glyph maps retain logical characters used in Arabic filenames."""

from dafree.report._pdf_text import _normalize_cmap


def test_pdf_cmap_normalizes_destinations_without_changing_glyph_ids() -> None:
    original = b"""3 beginbfrange
<0001> <0001> <FEE3>
<0002> <0003> [<FEA0> <0009>]
<0004> <0005> <FEA9>
endbfrange"""
    assert (
        _normalize_cmap(original)
        == b"""3 beginbfrange
<0001> <0001> <0645>
<0002> <0003> [<062c> <0020>]
<0004> <0005> [<062f> <062f>]
endbfrange"""
    )


def test_pdf_cmap_keeps_latin_spacing_and_linear_glyphs() -> None:
    original = b"""2 beginbfrange
<0001> <0001> <0009>
<0002> <000B> <0030>
endbfrange"""
    assert _normalize_cmap(original) == original
