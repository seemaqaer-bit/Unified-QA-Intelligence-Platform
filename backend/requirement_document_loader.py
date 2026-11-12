import hashlib
import re
from pathlib import Path


ID_PATTERNS = {
    "business_objective": re.compile(r"^BO-\d{2,}$", re.I),
    "functional_requirement": re.compile(r"^FR-\d{2,}$", re.I),
    "non_functional_requirement": re.compile(r"^NFR-\d{2,}$", re.I),
    "business_rule": re.compile(r"^BR-\d{2,}$", re.I),
    "user_story": re.compile(r"^US-\d{2,}$", re.I),
    "test_case": re.compile(
        r"^(?:UQA-TC|TCM|TFA|FGF|RCI|FTI|TDI|QID|INT|NFT)-\d{2,}$",
        re.I
    ),
}

METADATA_PATTERNS = {
    "document_id": re.compile(r"^\s*\*\*Document ID:\*\*\s*(.+?)\s*$", re.I),
    "requirement_id": re.compile(r"^\s*\*\*Requirement ID:\*\*\s*(.+?)\s*$", re.I),
}

ID_TOKEN = re.compile(
    r"\b(?:UQA-TC|TCM|TFA|FGF|RCI|FTI|TDI|QID|INT|NFT|"
    r"FR|NFR|BR|US|BO)-\d{2,}\b",
    re.I
)
ID_PREFIX_PATTERN = (
    r"UQA-TC|TCM|TFA|FGF|RCI|FTI|TDI|QID|INT|NFT|"
    r"FR|NFR|BR|US|BO"
)

TRACEABILITY_TOKEN = re.compile(
    rf"(?P<range>"
    rf"(?P<prefix>{ID_PREFIX_PATTERN})-(?P<start>\d{{2,}})"
    rf"\s*(?:to|[-–—])\s*"
    rf"(?:(?P<end_prefix>{ID_PREFIX_PATTERN})-)?"
    rf"(?P<end>\d{{2,}})"
    rf")"
    rf"|(?P<single>{ID_TOKEN.pattern})",
    re.I,
)


def _extract_traceability_ids(raw_line):
    """Extract individual IDs, abbreviated IDs and compact numeric ranges."""
    references = []

    for match in TRACEABILITY_TOKEN.finditer(raw_line):
        if match.group("range"):
            prefix = match.group("prefix")
            start = int(match.group("start"))
            end = int(match.group("end"))
            end_prefix = match.group("end_prefix")

            if end_prefix and end_prefix.upper() != prefix.upper():
                references.append(f"{prefix}-{start:03d}")
                references.append(f"{end_prefix}-{end:03d}")
                continue

            if end < start:
                references.append(f"{prefix}-{start:03d}")
                continue

            references.extend(
                f"{prefix}-{number:03d}"
                for number in range(start, end + 1)
            )

        else:
            token = match.group("single")
            references.append(token)

            # Support abbreviated comma-separated IDs:
            # UQA-TC-013, 020, 026
            prefix = token.rsplit("-", 1)[0]
            cursor = match.end()

            while True:
                abbreviated = re.match(
                    r"\s*,\s*(\d{2,})",
                    raw_line[cursor:]
                )

                if not abbreviated:
                    break

                number = int(abbreviated.group(1))
                references.append(f"{prefix}-{number:03d}")

                cursor += abbreviated.end()

    # Remove duplicates while preserving order.
    return list(dict.fromkeys(references))

def _split_markdown_row(line):
    """Split a Markdown table row while respecting escaped pipe characters."""
    value = line.strip()

    if value.startswith("|"):
        value = value[1:]
    if value.endswith("|"):
        value = value[:-1]

    cells = []
    current = []
    escaped = False

    for char in value:
        if char == "|" and not escaped:
            cells.append("".join(current).strip())
            current = []
            continue

        current.append(char)

        if char == "\\" and not escaped:
            escaped = True
        else:
            escaped = False

    cells.append("".join(current).strip())
    return cells


def _is_separator_row(cells):
    if not cells:
        return False

    return all(
        re.fullmatch(r":?-{3,}:?", cell.replace(" ", "")) is not None
        for cell in cells
    )


def _normalize_header(value):
    return re.sub(r"[^a-z0-9]+", " ", value.lower()).strip()


def _heading_path(headings):
    return " > ".join(item["heading"] for item in headings)


def _classify_table(headers):
    normalized = [_normalize_header(h) for h in headers]
    combined = " ".join(normalized)

    # Traceability tables must be identified before requirement tables.
    if (
        "test case" in combined
        and ("user story" in combined or "module" in combined)
        and ("requirement" in combined)
    ):
        return "traceability"

    if "business objective" in combined and "expected outcome" in combined:
        return "business_objective"

    if (
        "nfr" in combined
        or ("category" in normalized and "requirement" in normalized)
    ):
        return "non_functional_requirement"

    if "business rule" in combined:
        return "business_rule"

    if (
        ("tc id" in combined or "test case id" in combined)
        and "scenario" in combined
        and ("test steps" in combined or "expected result" in combined)
    ):
        return "test_case"

    if (
        ("functional requirement" in combined)
        or ("requirement id" in combined and "requirement description" in combined)
    ):
        return "functional_requirement"

    # Some requirement tables use a generic ID column.
    if normalized and normalized[0] in {"id", "requirement id", "fr id"}:
        if "priority" in normalized and (
            "description" in combined or "requirement" in combined
        ):
            return "functional_requirement"

    return None


def _extract_row_id(value):
    value = re.sub(r"`", "", value.strip())
    value = re.sub(r"^\*\*(.*?)\*\*$", r"\1", value)
    return value.strip()


def _record_from_row(item_type, cells, headers, source_line, section):
    original_id = _extract_row_id(cells[0])

    pattern = ID_PATTERNS.get(item_type)
    if not pattern or not pattern.fullmatch(original_id):
        return None

    normalized_headers = [
        _normalize_header(header) for header in headers
    ]

    fields = {}
    for index, cell in enumerate(cells):
        if index >= len(normalized_headers):
            continue
        fields[normalized_headers[index]] = cell

    description_parts = []

    for index, cell in enumerate(cells[1:], start=1):
        if not cell:
            continue

        header = (
            normalized_headers[index]
            if index < len(normalized_headers)
            else f"column_{index + 1}"
        )

        description_parts.append(f"{header}: {cell}")

    return {
        "item_type": item_type,
        "original_id": original_id,
        "description": " | ".join(description_parts),
        "source_line": source_line,
        "section": section,
        "source_evidence": " | ".join(cells),
        "fields": fields,
    }


def _parse_table(lines, start_index, headings):
    """Parse one contiguous Markdown table."""
    table_lines = []
    index = start_index

    while index < len(lines) and lines[index].strip().startswith("|"):
        table_lines.append((index + 1, lines[index]))
        index += 1

    if len(table_lines) < 3:
        return None, index

    headers = _split_markdown_row(table_lines[0][1])
    separator = _split_markdown_row(table_lines[1][1])

    if not _is_separator_row(separator):
        return None, index

    table_type = _classify_table(headers)
    if not table_type:
        return None, index

    records = []
    traceability = []
    warnings = []

    for source_line, raw_line in table_lines[2:]:
        cells = _split_markdown_row(raw_line)

        if not any(cells):
            continue

        if table_type == "traceability":
            refs = _extract_traceability_ids(raw_line)

            traceability.append({
                "source_line": source_line,
                "section": _heading_path(headings),
                "source_evidence": raw_line.strip(),
                "referenced_ids": refs,
            })
            continue

        if len(cells) != len(headers):
            warnings.append({
                "source_line": source_line,
                "message": (
                    f"Table row has {len(cells)} cells; "
                    f"expected {len(headers)}."
                ),
            })
            continue

        record = _record_from_row(
            table_type,
            cells,
            headers,
            source_line,
            _heading_path(headings),
        )

        if record:
            records.append(record)

    return {
        "records": records,
        "traceability": traceability,
        "warnings": warnings,
    }, index


def _extract_user_story(lines, index, heading_match, headings):
    """Extract a US heading and its body until the next same-level heading."""
    level = len(heading_match.group(1))
    heading_text = heading_match.group(2).strip()

    id_match = re.match(
        r"^(US-\d{2,})\s*[:\-–—]?\s*(.*)$",
        heading_text,
        re.I,
    )

    if not id_match:
        return None

    original_id = id_match.group(1)
    title = id_match.group(2).strip()

    body = []
    next_index = index + 1

    while next_index < len(lines):
        candidate = re.match(r"^(#{1,6})\s+(.+)$", lines[next_index].strip())

        if candidate and len(candidate.group(1)) <= level:
            break

        body.append(lines[next_index])
        next_index += 1

    body_text = "\n".join(body).strip()

    return {
        "item_type": "user_story",
        "original_id": original_id,
        "description": title + (("\n" + body_text) if body_text else ""),
        "source_line": index + 1,
        "section": _heading_path(headings),
        "source_evidence": lines[index].strip() + (
            ("\n" + body_text) if body_text else ""
        ),
        "fields": {"title": title, "body": body_text},
    }



def _extract_bold_user_story(lines, index, headings):
    """Extract user stories written as bold paragraphs rather than headings."""
    match = re.match(
        r"^\s*\*\*(US-\d{2,})\s*[:\-??]\s*(.*?)\*\*\s*$",
        lines[index],
        re.I,
    )

    if not match:
        return None

    original_id = match.group(1)
    title = match.group(2).strip()

    body = []
    next_index = index + 1

    while next_index < len(lines):
        current = lines[next_index].strip()

        # Stop at the next bold user-story marker.
        if re.match(r"^\s*\*\*US-\d{2,}\s*[:\-??]", current, re.I):
            break

        # Stop when the containing epic or higher-level section changes.
        heading_match = re.match(r"^(#{1,6})\s+(.+)$", current)
        if heading_match and len(heading_match.group(1)) <= 2:
            break

        body.append(lines[next_index])
        next_index += 1

    body_text = "\n".join(body).strip()

    return {
        "item_type": "user_story",
        "original_id": original_id,
        "description": title + (("\n" + body_text) if body_text else ""),
        "source_line": index + 1,
        "section": _heading_path(headings),
        "source_evidence": lines[index].strip() + (
            ("\n" + body_text) if body_text else ""
        ),
        "fields": {
            "title": title,
            "body": body_text,
        },
    }


def load_requirement_document(file_path, project_root=None):
    """
    Read and classify one Markdown requirement document.

    This function is read-only. It does not import or write to the database.
    """
    path = Path(file_path).resolve()

    if not path.exists():
        raise FileNotFoundError(f"Document not found: {path}")

    if path.suffix.lower() != ".md":
        raise ValueError("Only Markdown (.md) documents are supported currently.")

    raw_bytes = path.read_bytes()
    content_hash = hashlib.sha256(raw_bytes).hexdigest()
    content = raw_bytes.decode("utf-8-sig")

    lines = content.splitlines()

    if project_root:
        root = Path(project_root).resolve()
        try:
            relative_path = str(path.relative_to(root)).replace("\\", "/")
        except ValueError:
            relative_path = path.name
    else:
        relative_path = path.name

    path_identity = hashlib.sha256(
        relative_path.lower().encode("utf-8")
    ).hexdigest()

    document_metadata = {
        "document_id": None,
        "requirement_id": None,
        "relative_path": relative_path,
        "path_identity": path_identity,
        "content_sha256": content_hash,
        "line_count": len(lines),
        "file_name": path.name,
    }

    sections = []
    extracted_items = []
    traceability_references = []
    warnings = []

    heading_stack = []
    index = 0
    inside_code_fence = False

    while index < len(lines):
        stripped = lines[index].strip()

        if stripped.startswith("```") or stripped.startswith("~~~"):
            inside_code_fence = not inside_code_fence
            index += 1
            continue

        if inside_code_fence:
            index += 1
            continue

        for metadata_key, pattern in METADATA_PATTERNS.items():
            match = pattern.match(lines[index])
            if match:
                document_metadata[metadata_key] = match.group(1).strip()

        heading_match = re.match(r"^(#{1,6})\s+(.+)$", stripped)

        if heading_match:
            level = len(heading_match.group(1))

            while heading_stack and heading_stack[-1]["level"] >= level:
                heading_stack.pop()

            heading = {
                "heading": heading_match.group(2).strip(),
                "level": level,
                "source_line": index + 1,
            }

            heading_stack.append(heading)
            sections.append(heading.copy())

            story = _extract_user_story(
                lines, index, heading_match, heading_stack
            )

            if story:
                extracted_items.append(story)

        # FRD user stories are formatted as bold paragraphs.
        bold_story = _extract_bold_user_story(
            lines, index, heading_stack
        )
        if bold_story:
            extracted_items.append(bold_story)

        if stripped.startswith("|"):
            parsed, next_index = _parse_table(
                lines, index, heading_stack
            )

            if parsed:
                extracted_items.extend(parsed["records"])
                traceability_references.extend(parsed["traceability"])
                warnings.extend(parsed["warnings"])
                index = next_index
                continue

        index += 1

    # Report duplicate IDs within this document without merging records.
    seen = {}

    for item in extracted_items:
        key = (item["item_type"], item["original_id"].upper())
        if key in seen:
            warnings.append({
                "source_line": item["source_line"],
                "message": (
                    f"Duplicate {item['item_type']} ID "
                    f"{item['original_id']} also found at line {seen[key]}."
                ),
            })
        else:
            seen[key] = item["source_line"]

    return {
        "document": document_metadata,
        "sections": sections,
        "extracted_items": extracted_items,
        "traceability_references": traceability_references,
        "warnings": warnings,
        "summary": {
            "total_items": len(extracted_items),
            "total_traceability_rows": len(traceability_references),
            "by_type": {
                item_type: sum(
                    1 for item in extracted_items
                    if item["item_type"] == item_type
                )
                for item_type in ID_PATTERNS
            },
        },
    }


def load_requirement_documents(file_paths, project_root=None):
    """Load multiple documents independently; original IDs remain source-scoped."""
    results = []

    for file_path in file_paths:
        results.append(
            load_requirement_document(file_path, project_root)
        )

    return {
        "documents": results,
        "summary": {
            "document_count": len(results),
            "total_items": sum(
                result["summary"]["total_items"] for result in results
            ),
            "total_traceability_rows": sum(
                result["summary"]["total_traceability_rows"]
                for result in results
            ),
        },
    }
