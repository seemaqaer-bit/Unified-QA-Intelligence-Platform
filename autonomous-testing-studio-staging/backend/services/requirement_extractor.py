
import re


def _extract_acceptance_criteria(criteria_text: str) -> list:
    """Extract explicitly documented acceptance criteria."""

    if not criteria_text or not criteria_text.strip():
        return []

    criteria = []
    current_scenario = []

    def flush_scenario():
        if current_scenario:
            criteria.append(" ".join(current_scenario).strip())
            current_scenario.clear()

    for raw_line in criteria_text.splitlines():

        line = raw_line.strip()

        if not line:
            continue

        # Numbered, bullet and AC-labelled criteria.
        match = re.match(
            r"^(?:(?:\d+[\.\)])|[-*•])\s+(.+)$",
            line
        )

        if not match:
            match = re.match(
                r"^AC\s*\d+\s*:\s*(.+)$",
                line,
                re.IGNORECASE
            )

        if match:
            flush_scenario()
            criteria.append(match.group(1).strip())
            continue

        # Preserve Given-When-Then scenarios as one criterion.
        if re.match(
            r"^(Given|When|Then|And|But)\b",
            line,
            re.IGNORECASE
        ):
            current_scenario.append(line)
            continue

        # Preserve continuation lines within a scenario.
        if current_scenario:
            current_scenario.append(line)

    flush_scenario()

    return criteria


def extract_requirements(document_text: str) -> list:

    if not document_text or not document_text.strip():
        return []

    sections = re.split(
        r"(?=^\s*Requirement\s+ID\s*:)",
        document_text,
        flags=re.IGNORECASE | re.MULTILINE
    )

    requirements = []

    for section in sections:

        id_match = re.search(
            r"Requirement\s+ID\s*:\s*(.+)",
            section,
            re.IGNORECASE
        )

        if not id_match:
            continue

        title_match = re.search(
            r"^\s*Title\s*:\s*(.+)",
            section,
            re.IGNORECASE | re.MULTILINE
        )

        description_match = re.search(
            r"Description\s*:\s*(.*?)(?=Acceptance\s+Criteria\s*:|$)",
            section,
            re.IGNORECASE | re.DOTALL
        )

        criteria_match = re.search(
            r"Acceptance\s+Criteria\s*:\s*(.*)$",
            section,
            re.IGNORECASE | re.DOTALL
        )

        criteria = []

        if criteria_match:
            criteria = _extract_acceptance_criteria(
                criteria_match.group(1)
            )

        requirements.append({
            "requirement_key": id_match.group(1).strip(),
            "title": title_match.group(1).strip() if title_match else "",
            "description": (
                description_match.group(1).strip()
                if description_match else ""
            ),
            "acceptance_criteria": criteria
        })

    return requirements
