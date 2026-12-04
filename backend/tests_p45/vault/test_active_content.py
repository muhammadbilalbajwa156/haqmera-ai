"""Deterministic active-content screening for evidence uploads (not an antivirus)."""

from io import BytesIO

import pytest
from PIL import Image

from haqmera.evidence.vault import UnsupportedEvidence, check_content
from tests_p45.vault.support import PDF, pdf


def png(width: int = 8, height: int = 8, tail: bytes = b"") -> bytes:
    out = BytesIO()
    Image.new("RGB", (width, height), "white").save(out, format="PNG")
    return out.getvalue() + tail


def test_real_png_and_plain_pdf_pass():
    check_content(png(), "image/png")
    check_content(PDF, "application/pdf")


@pytest.mark.parametrize(
    "marker",
    [
        b"/JavaScript (app.alert(1))",
        b"/JS (x)",
        b"/Launch << /F (cmd.exe) >>",
        b"/EmbeddedFiles << >>",
        b"/RichMedia",
        b"/XFA [ ]",
        b"/J#61vaScript (x)",  # hex-escaped name
    ],
)
def test_pdf_active_content_is_refused(marker):
    with pytest.raises(UnsupportedEvidence):
        check_content(pdf(catalog_extra=b"/OpenAction << " + marker + b" >>"), "application/pdf")


def test_pdf_words_inside_text_are_not_names():
    check_content(pdf(b"JavaScript is mentioned in text"), "application/pdf")


def test_pdf_with_a_cross_reference_stream_passes():
    objects = PDF[: PDF.index(b"xref\n")]
    offset = len(objects)
    entries = b"".join(
        bytes([kind]) + position.to_bytes(4, "big") + generation.to_bytes(2, "big")
        for kind, position, generation in [
            (0, 0, 65535),
            *((1, objects.index(f"{i} 0 obj".encode()), 0) for i in range(1, 4)),
            (1, offset, 0),
        ]
    )
    stream = (
        b"4 0 obj\n"
        + f"<< /Type /XRef /Size 5 /Root 1 0 R /W [1 4 2] /Length {len(entries)} >>\n".encode()
        + b"stream\n"
        + entries
        + f"\nendstream\nendobj\nstartxref\n{offset}\n%%EOF\n".encode()
    )
    content = objects + stream
    check_content(content, "application/pdf")
    with pytest.raises(UnsupportedEvidence):
        check_content(content.replace(b"\nendstream\nendobj\nstartxref", b"\nstartxref"), "application/pdf")


@pytest.mark.parametrize("tail", [b"%PDF-1.7 hidden", b"<script>alert(1)</script>", b"<?php system($x); ?>"])
def test_image_polyglots_are_refused(tail):
    with pytest.raises(UnsupportedEvidence):
        check_content(png(tail=tail), "image/png")


def test_truncated_or_fake_images_are_refused():
    with pytest.raises(UnsupportedEvidence):
        check_content(png()[:40], "image/png")
    with pytest.raises(UnsupportedEvidence):
        check_content(b"\x89PNG\r\n\x1a\n" + b"\x00" * 64, "image/png")


def test_decompression_bomb_dimensions_are_refused():
    with pytest.raises(UnsupportedEvidence):
        check_content(png(8000, 6000), "image/png")


@pytest.mark.parametrize(
    "data",
    [
        b"%PDF-1.7",
        b"%PDF-1.7\n%%EOF\n",
        b"%PDF-1.7\nstartxref\n99999\n%%EOF\n",
        b"%PDF-1.7\nstartxref\n0\n%%EOF\n",
        PDF.replace(b"/Root 1 0 R >>", b"/Root 1 0 R"),
        PDF + b" " * 2048,
    ],
)
def test_pdf_needs_a_plausible_cross_reference_and_recent_eof(data):
    with pytest.raises(UnsupportedEvidence):
        check_content(data, "application/pdf")


def test_jpeg_must_end_at_its_end_of_image_marker():
    out = BytesIO()
    Image.new("RGB", (8, 8), "white").save(out, format="JPEG")
    original = out.getvalue()
    assert original.endswith(b"\xff\xd9")
    check_content(original, "image/jpeg")
    for broken in (original[:-2], original + b"trailing data", b"\xff\xd8\xff\xff\xd9"):
        with pytest.raises(UnsupportedEvidence):
            check_content(broken, "image/jpeg")
