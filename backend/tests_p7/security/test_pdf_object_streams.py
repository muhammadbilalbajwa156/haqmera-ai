"""Audit (aud-sec): active-content screening must also see dictionaries stored inside compressed object streams."""

import zlib

import pytest

from haqmera.evidence.vault import UnsupportedEvidence, check_content


def build(extra_objects=(), catalog_extra=b""):
    data = bytearray(b"%PDF-1.7\n% audit\n")
    offsets = [0]
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R " + catalog_extra + b" >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] >>",
        *extra_objects,
    ]
    for obj in objects:
        offsets.append(len(data))
        data.extend(f"{len(offsets) - 1} 0 obj\n".encode() + obj + b"\nendobj\n")
    xref = len(data)
    data.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode())
    for offset in offsets[1:]:
        data.extend(f"{offset:010d} 00000 n \n".encode())
    data.extend(f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref:08d}\n%%EOF\n".encode())
    return bytes(data)


def object_stream(body: bytes, *, type_name=b"/ObjStm", filters=b"/Filter /FlateDecode", compress=True):
    payload = zlib.compress(b"5 0 " + body) if compress else b"5 0 " + body
    head = b"<< /Type " + type_name + b" /N 1 /First 4 " + filters + b" /Length %d >>" % len(payload)
    return head + b"\nstream\n" + payload + b"\nendstream"


SCRIPT = b"<< /S /JavaScript /JS (app.alert(1)) >>"


@pytest.mark.parametrize(
    "stream",
    [
        object_stream(SCRIPT),  # was ACCEPTED before the fix
        object_stream(SCRIPT, type_name=b"/Obj#53tm"),  # hex-escaped type name
        object_stream(SCRIPT, filters=b"/Filter [/FlateDecode]"),
        object_stream(b"<< /S /Launch /F (cmd.exe) >>"),
        object_stream(SCRIPT, filters=b"", compress=False),
        object_stream(b"<< /Type /Annot >>", filters=b"/Filter /LZWDecode"),  # cannot be screened
        object_stream(b"<< /Type /Annot >>", filters=b"/Filter /FlateDecode /DecodeParms << /Predictor 12 >>"),
    ],
)
def test_active_content_hidden_in_object_streams_is_refused(stream):
    with pytest.raises(UnsupportedEvidence):
        check_content(build([stream], b"/OpenAction 5 0 R"), "application/pdf")


def test_truncated_object_stream_is_refused():
    stream = object_stream(SCRIPT)
    cut = stream.index(b"\nendstream") - 6
    with pytest.raises(UnsupportedEvidence):
        check_content(build([stream[:cut] + stream[stream.index(b"\nendstream") :]]), "application/pdf")


def test_benign_object_stream_still_passes():
    check_content(
        build([object_stream(b"<< /Type /Annot /Subtype /Text /Contents (Paid PKR 800) >>")]), "application/pdf"
    )


def test_object_stream_word_in_other_object_does_not_hijack_the_next_stream():
    note = b"<< /Note /ObjStm >>"
    image = b"<< /Filter /DCTDecode /Length 3 >>\nstream\nabc\nendstream"
    check_content(build([note, image]), "application/pdf")
