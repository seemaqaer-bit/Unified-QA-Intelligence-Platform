
import re
from typing import Any


# ---------------------------------------------------------
# CONFIGURABLE RULE REGISTRY
# These rules identify requirement characteristics.
# They do not contain application-specific test scenarios.
# ---------------------------------------------------------

RULES = {
    "negative": [
        r"\bmust not\b",
        r"\bshould not\b",
        r"\bshall not\b",
        r"\bnot allowed\b",
        r"\bnot permitted\b",
        r"\breject(?:ed|s)?\b",
        r"\bprevent(?:ed|s)?\b",
        r"\bdeny|denied|denies\b",
        r"\binvalid\b",
        r"\bunauthorized\b",
        r"\bprohibited\b",
        r"\bfailed validation\b",
    ],
    "mandatory": [
        r"\brequired\b",
        r"\bmandatory\b",
        r"\bmust provide\b",
        r"\bcannot be empty\b",
        r"\bmust not be empty\b",
        r"\bcompulsory\b",
    ],
    "boundary": [
        r"\bminimum\b",
        r"\bmaximum\b",
        r"\bat least\b",
        r"\bat most\b",
        r"\bbetween\b",
        r"\bgreater than\b",
        r"\bless than\b",
        r"\bequal to\b",
        r"\bnot exceed\b",
        r"\bno more than\b",
        r"\bup to\b",
        r"\bwithin\b",
        r"\blimit\b",
        r"\brange\b",
        r"\bcharacter length\b",
        r"\bminimum length\b",
        r"\bmaximum length\b",
    ],
    "api": [
        r"\bapi\b",
        r"\bendpoint\b",
        r"\brest api\b",
        r"\bhttp request\b",
        r"\bhttp response\b",
        r"\bjson payload\b",
        r"\bstatus code\b",
        r"\bapi response\b",
    ],
    "integration": [
        r"\bintegration\b",
        r"\bintegrate\b",
        r"\bintegrated\b",
        r"\bthird.party\b",
        r"\bexternal service\b",
        r"\bdependent service\b",
        r"\bdependent system\b",
        r"\bdata synchronization\b",
        r"\bdata exchange\b",
    ],
    "security": [
        r"\bauthorization\b",
        r"\bauthentication\b",
        r"\baccess control\b",
        r"\bpermission\b",
        r"\brole.based\b",
        r"\bconfidential\b",
        r"\bencryption\b",
        r"\bsecurity\b",
        r"\bsession\b",
    ],
}


# ---------------------------------------------------------
# TEXT NORMALIZATION
# ---------------------------------------------------------

def normalize_text(value: str) -> str:
    """Normalize text without changing its meaning."""

    return re.sub(r"\s+", " ", str(value or "")).strip()


def normalize_for_comparison(value: str) -> str:
    """Create a comparison key for duplicate detection."""

    value = normalize_text(value).lower()
    value = re.sub(r"[^\w\s]", "", value)
    return re.sub(r"\s+", " ", value).strip()


# ---------------------------------------------------------
# REQUIREMENT STATEMENT EXTRACTION
# ---------------------------------------------------------

def extract_statements(text: str) -> list[str]:
    """Extract individual statements from requirement documents."""

    statements = []

    for line in str(text or "").splitlines():

        line = line.strip()

        if not line:
            continue

        line = re.sub(
            r"^\s*(?:[-*•]|\d+[.)])\s*",
            "",
            line,
        )

        parts = re.split(
            r"(?<=[.!?])\s+(?=[A-Z0-9])",
            line,
        )

        for part in parts:
            part = normalize_text(part)

            if len(part) >= 8:
                statements.append(part)

    # Remove exact duplicate statements while preserving order.
    unique = []
    seen = set()

    for statement in statements:
        key = normalize_for_comparison(statement)

        if key and key not in seen:
            seen.add(key)
            unique.append(statement)

    return unique


# ---------------------------------------------------------
# RULE MATCHING
# ---------------------------------------------------------

def match_rules(text: str) -> dict[str, list[str]]:
    """Return the rules matched by a requirement statement."""

    lower = normalize_text(text).lower()
    matches = {}

    for category, patterns in RULES.items():

        matched_patterns = [
            pattern
            for pattern in patterns
            if re.search(pattern, lower, re.IGNORECASE)
        ]

        if matched_patterns:
            matches[category] = matched_patterns

    return matches


# ---------------------------------------------------------
# ACTOR AND ACTION EXTRACTION
# ---------------------------------------------------------

def extract_actors(text: str) -> list[str]:
    """Extract common requirement actors."""

    patterns = [
        r"\bthe user\b",
        r"\ban administrator\b",
        r"\bthe administrator\b",
        r"\ba customer\b",
        r"\bthe customer\b",
        r"\ba system\b",
        r"\bthe system\b",
        r"\ba service\b",
        r"\bthe service\b",
        r"\ba manager\b",
        r"\bthe manager\b",
        r"\ba reviewer\b",
        r"\bthe reviewer\b",
        r"\ba guest\b",
        r"\bthe guest\b",
    ]

    found = []

    for pattern in patterns:
        for match in re.finditer(pattern, text, re.IGNORECASE):
            value = match.group(0)

            if value.lower() not in [item.lower() for item in found]:
                found.append(value)

    return found


def extract_actions(text: str) -> list[str]:
    """Extract common business actions using rule-based patterns."""

    action_patterns = [
        r"\b(?:allow|allows|allowed|allowing)\b",
        r"\b(?:reset|resets|resetting)\b",
        r"\b(?:create|creates|created|creating)\b",
        r"\b(?:view|views|viewed|viewing)\b",
        r"\b(?:update|updates|updated|updating)\b",
        r"\b(?:delete|deletes|deleted|deleting)\b",
        r"\b(?:submit|submits|submitted|submitting)\b",
        r"\b(?:approve|approves|approved|approving)\b",
        r"\b(?:reject|rejects|rejected|rejecting)\b",
        r"\b(?:search|searches|searched|searching)\b",
        r"\b(?:filter|filters|filtered|filtering)\b",
        r"\b(?:upload|uploads|uploaded|uploading)\b",
        r"\b(?:download|downloads|downloaded|downloading)\b",
        r"\b(?:generate|generates|generated|generating)\b",
        r"\b(?:validate|validates|validated|validating)\b",
        r"\b(?:send|sends|sent|sending)\b",
        r"\b(?:receive|receives|received|receiving)\b",
        r"\b(?:access|accesses|accessed|accessing)\b",
        r"\b(?:process|processes|processed|processing)\b",
        r"\b(?:display|displays|displayed|displaying)\b",
        r"\b(?:calculate|calculates|calculated|calculating)\b",
        r"\b(?:synchronize|synchronizes|synchronized|synchronizing)\b",
        r"\b(?:register|registers|registering)\b",
        r"\b(?:authenticate|authenticates|authenticated|authenticating)\b",
        r"\b(?:verify|verifies|verified|verifying)\b",
        r"\b(?:change|changes|changed|changing)\b",
        r"\b(?:manage|manages|managed|managing)\b",
    ]
    
    actions = []

    for pattern in action_patterns:
        for match in re.finditer(pattern, str(text), re.IGNORECASE):
            action = match.group(0).lower()

            if action not in actions:
                actions.append(action)

    return actions


# ---------------------------------------------------------
# CONDITION AND CONSTRAINT EXTRACTION
# ---------------------------------------------------------

def extract_conditions(text: str) -> list[str]:
    """Extract clauses that indicate requirement conditions."""

    patterns = [
        r"\bif\b[^,;.]*",
        r"\bwhen\b[^,;.]*",
        r"\bunless\b[^,;.]*",
        r"\bonly when\b[^,;.]*",
        r"\bonly if\b[^,;.]*",
        r"\bprovided that\b[^,;.]*",
        r"\bin case of\b[^,;.]*",
    ]

    conditions = []

    for pattern in patterns:
        for match in re.finditer(pattern, text, re.IGNORECASE):
            condition = normalize_text(match.group(0))

            if condition not in conditions:
                conditions.append(condition)

    return conditions


def extract_numeric_constraints(text: str) -> list[dict[str, Any]]:
    """
    Extract numeric constraints from requirement text.
    """

    patterns = [
        (
            "range",
            r"\bbetween\s+(\d+(?:\.\d+)?)\s+and\s+(\d+(?:\.\d+)?)",
        ),
        (
            "minimum",
            r"\b(?:minimum|min(?:imum)?\.?|at least|"
            r"greater than or equal to)\s*(?:length\s*)?(?:of\s*)?"
            r"(\d+(?:\.\d+)?)",
        ),
        (
            "maximum",
            r"\b(?:maximum|max(?:imum)?\.?|at most|no more than|"
            r"not exceed|less than or equal to|up to)\s*"
            r"(?:length\s*)?(?:of\s*)?(\d+(?:\.\d+)?)",
        ),
        (
            "greater_than",
            r"\bgreater than\s+(\d+(?:\.\d+)?)",
        ),
        (
            "less_than",
            r"\bless than\s+(\d+(?:\.\d+)?)",
        ),
        (
            "within",
            r"\bwithin\s+(\d+(?:\.\d+)?)",
        ),
        (
            "exact",
            r"\bexactly\s+(\d+(?:\.\d+)?)",
        ),
        (
            "equal_to",
            r"\bequal to\s+(\d+(?:\.\d+)?)",
        ),
    ]

    constraints = []

    for constraint_type, pattern in patterns:
        for match in re.finditer(pattern, text, re.IGNORECASE):

            if constraint_type == "range":
                constraint = {
                    "type": "range",
                    "minimum": float(match.group(1)),
                    "maximum": float(match.group(2)),
                    "source_text": match.group(0),
                }
            else:
                constraint = {
                    "type": constraint_type,
                    "value": float(match.group(1)),
                    "source_text": match.group(0),
                }

            constraints.append(constraint)

    return constraints


# ---------------------------------------------------------
# SCENARIO CLASSIFICATION
# ---------------------------------------------------------

def classify_scenarios(
    matches: dict[str, list[str]],
) -> list[str]:

    scenarios = []

    # Positive scenarios are relevant when the statement
    # describes an action or business behavior.
    scenarios.append("positive")

    if "negative" in matches or "mandatory" in matches:
        scenarios.append("negative")

    if "boundary" in matches:
        scenarios.append("boundary")

    if "api" in matches:
        scenarios.append("api")

    if "integration" in matches:
        scenarios.append("integration")

    if "security" in matches:
        scenarios.append("security")

    return scenarios


# ---------------------------------------------------------
# REQUIREMENT ANALYSIS
# ---------------------------------------------------------

def analyze_requirement_statement(
    statement: str,
) -> dict[str, Any]:

    statement = normalize_text(statement)

    matches = match_rules(statement)

    constraints = extract_numeric_constraints(statement)

    return {
        "statement": statement,
        "normalized_statement": normalize_for_comparison(statement),
        "actors": extract_actors(statement),
        "actions": extract_actions(statement),
        "conditions": extract_conditions(statement),
        "numeric_constraints": constraints,
        "matched_rules": list(matches.keys()),
        "rule_evidence": matches,
        "scenario_types": classify_scenarios(matches),
        "analysis_method": "rule_based",
    }


# ---------------------------------------------------------
# COMPLETE REQUIREMENT DOCUMENT ANALYSIS
# ---------------------------------------------------------

def analyze_requirements(
    requirement_text: str,
    acceptance_criteria: str = "",
) -> dict[str, Any]:

    combined_text = "\n".join(
        value
        for value in (
            str(requirement_text or ""),
            str(acceptance_criteria or ""),
        )
        if value.strip()
    )

    statements = extract_statements(combined_text)

    analyzed = [
        analyze_requirement_statement(statement)
        for statement in statements
    ]

    scenario_distribution = {
        scenario: sum(
            1
            for item in analyzed
            if scenario in item["scenario_types"]
        )
        for scenario in (
            "positive",
            "negative",
            "boundary",
            "api",
            "integration",
            "security",
        )
    }

    return {
        "success": True,
        "analysis_method": "rule_based",
        "summary": {
            "total_statements": len(analyzed),
            "scenario_distribution": scenario_distribution,
        },
        "requirements": analyzed,
    }

