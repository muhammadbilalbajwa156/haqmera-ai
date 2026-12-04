"""Rebuild the runtime quotation index from the four SHA-256-pinned official sources."""

import argparse
import gzip
import json
import re
import subprocess
from pathlib import Path
from shutil import which

from haqmera.legal.library.sources import CODE, DOCUMENTS, NOTICE, TRANSCRIPT, verified_files

INDEX = Path(__file__).resolve().parents[1] / "backend/haqmera/legal/library/official_text.json.gz"
_SECTION = re.compile(r"^\s*((?:\[\s*)*)(\d{1,3}[A-Z]?)\. +\S")
_SUBSECTION = re.compile(r"^\s*(\[?)\((\d{1,2})\)\s")
_FOOTNOTE = re.compile(r"^\s*\d+\s*(?:$|(?:This Act|Substituted|Inserted|Omitted|Added|For Statement|March 28|V of)\b)")
_CODE_HEADER = re.compile(r"^\s*(?:\d+\s+The Punjab Laws|The Punjab Labour Code 2026 \(IX of 2026\)\s+\d+)\s*$")
_NOTES = {"pb-payment-wages", "pb-minimum-wages-act"}


def flatten(lines: list[str]) -> str:
    # The 2019 PDF encodes its typographic heading dash with a private-use codepoint.
    return re.sub(r"(?<=\w)-\n(?=\w)", "-", "\n".join(line.strip() for line in lines)).replace("\uf02d", "–")


def paragraphs(source_id: str, pages: list[str], start: int) -> list[list[str | int]]:
    blocks = []
    lines: list[str] = []
    span: list[int] = []
    section = ""
    subsection = ""
    expected = [str(n) for n in range(1, {CODE: 436, "pb-payment-wages": 27}.get(source_id, 24))]
    if source_id == "pb-payment-wages":
        expected.insert(21, "21A")
    seen = []
    heading = ""

    def flush() -> None:
        if section and span:
            text = " ".join(flatten(lines).split())
            if re.search(r"[A-Za-z]{2}", text):
                number = subsection
                if not number and re.match(r"^(?:\[\s*)*\d+[A-Z]?\..{0,220}?[–-]\s*\(1\)", text):
                    number = "1"
                blocks.append([section, number, heading, span[0], span[-1], text])
        lines.clear()
        span.clear()

    for page, raw in enumerate(pages, 1):
        if page < start:
            continue
        page_lines = raw.splitlines()
        for line_index, line in enumerate(page_lines):
            top = not any(part.strip() for part in page_lines[:line_index])
            if source_id == CODE and top and _CODE_HEADER.fullmatch(line):
                continue
            if source_id == CODE and re.match(r"^\s*SCHEDULE \d+\s*$", line):
                flush()
                # Schedules start after the last numbered section. They have their own references.
                section, subsection, heading = line.strip(), "", line.strip()
            if source_id == CODE and re.match(r"^\s*(?:CHAPTER \d|PART [IVX]+\s*$)", line):
                flush()
                section, subsection = "", ""
                continue
            if source_id in _NOTES and _FOOTNOTE.match(line):
                # A detached superscript inside a paragraph can precede more body lines.
                if not line.strip().isdigit() or (
                    line_index > 0 and not page_lines[line_index - 1].strip() and len(line) < 12
                ):
                    if not top:
                        break
                continue
            if source_id == CODE and re.match(r"^\s*1This Act was passed", line):
                break
            match = _SECTION.match(line)
            if match and len(seen) < len(expected) and match[2] == expected[len(seen)]:
                flush()
                section, subsection = match[2], ""
                seen.append(section)
                heading = re.split(r"\.\s*[–\-\uf02d]\s*|\s*\(1\)|:\s*$", line.strip(), maxsplit=1)[0]
                heading = re.sub(r"^(?:\[\s*)*\d+[A-Z]?\.\s*", "", heading).strip()
                first_subsection = re.search(r"(?:[–\-\uf02d]|\.)\s*\(1\)", line)
                if first_subsection:
                    subsection = "1"
            elif section and (match := _SUBSECTION.match(line)):
                flush()
                subsection = match[2]
            if section and line.strip() and not re.fullmatch(r"[\s\d*]+", line):
                lines.append(line)
                span.append(page)
    flush()
    if seen != expected:
        raise ValueError(f"{source_id}: expected section {expected[len(seen)]} after {seen[-3:]}")
    return blocks


def extract(files: dict[str, bytes]) -> bytes:
    pdftotext = which("pdftotext")
    if pdftotext is None:
        raise RuntimeError("Install Poppler pdftotext to rebuild the quotation index.")
    sections = {}
    for key, document in DOCUMENTS.items():
        if key == NOTICE:
            body = files[TRANSCRIPT].decode("utf-8").split("\nNOTIFICATION\n", 1)[1].split("\nSECRETARY", 1)[0]
            groups = re.split(r"\n\n(?=[234]\. )", body.strip())
            if len(groups) != 4:
                raise ValueError("Unexpected Gazette transcript structure")
            sections[key] = [
                [str(number) if number > 1 else "", "", "", 1, 1, " ".join(group.split())]
                for number, group in enumerate(groups, 1)
            ]
            continue
        output = subprocess.run(  # noqa: S603 - fixed parser options, verified bytes on stdin
            [pdftotext, "-layout", "-enc", "UTF-8", "-", "-"],
            input=files[document.filename],
            stdout=subprocess.PIPE,
            check=True,
        ).stdout.decode("utf-8")
        sections[key] = paragraphs(key, output.split("\f"), document.body_start_page)
    return json.dumps(sections, ensure_ascii=False, separators=(",", ":")).encode()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="compare without rewriting")
    args = parser.parse_args()
    data = extract(verified_files())
    if args.check:
        if gzip.decompress(INDEX.read_bytes()) != data:
            raise SystemExit("Bundled quotation index differs from verified sources.")
        print("Bundled quotation index matches verified sources.")
        return
    INDEX.write_bytes(gzip.compress(data, mtime=0))
    print(f"Wrote {INDEX.name} ({len(data)} bytes before compression).")


if __name__ == "__main__":
    main()
