import re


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
            criteria_text = criteria_match.group(1)

            criteria = [
                match.group(1).strip()
                for match in re.finditer(
                    r"^\s*\d+[\.\)]\s*(.+)",
                    criteria_text,
                    re.MULTILINE
                )
            ]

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
