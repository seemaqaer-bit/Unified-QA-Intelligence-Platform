
from types import MappingProxyType


# ============================================================
# CENTRAL PERMISSION REGISTRY
# ============================================================

class Permissions:
    # Platform
    PLATFORM_MANAGE_USERS = "platform.users.manage"
    PLATFORM_MANAGE_PROJECTS = "platform.projects.manage"

    # Projects
    PROJECT_VIEW = "project.view"
    PROJECT_MANAGE = "project.manage"
    PROJECT_MEMBERS_MANAGE = "project.members.manage"

    # Documents
    DOCUMENT_VIEW = "document.view"
    DOCUMENT_UPLOAD = "document.upload"

    # Requirements
    REQUIREMENT_VIEW = "requirement.view"
    REQUIREMENT_CREATE = "requirement.create"
    REQUIREMENT_EDIT = "requirement.edit"
    REQUIREMENT_APPROVE = "requirement.approve"

    # Manual test cases
    TEST_CASE_VIEW = "test_case.view"
    TEST_CASE_CREATE = "test_case.create"
    TEST_CASE_EDIT = "test_case.edit"
    TEST_CASE_APPROVE = "test_case.approve"
    TEST_CASE_EXECUTE = "test_case.execute"

    # JavaScript automation
    JS_SCRIPT_VIEW = "javascript_script.view"
    JS_SCRIPT_CREATE = "javascript_script.create"
    JS_SCRIPT_EDIT = "javascript_script.edit"
    JS_SCRIPT_APPROVE = "javascript_script.approve"
    JS_SCRIPT_EXECUTE = "javascript_script.execute"

    # Execution and reports
    EXECUTION_VIEW = "execution.view"
    EXECUTION_RUN = "execution.run"
    ANALYTICS_VIEW = "analytics.view"

    # Target application authorization
    TARGET_AUTHORIZATION_VIEW = "target_authorization.view"
    TARGET_AUTHORIZATION_MANAGE = "target_authorization.manage"

    # DOM Discovery remains read-only
    DOM_DISCOVERY_VIEW = "dom_discovery.view"


ALL_PERMISSIONS = frozenset(
    value
    for name, value in vars(Permissions).items()
    if name.isupper() and isinstance(value, str)
)


# ============================================================
# PROJECT ROLE PERMISSIONS
# Admin is a separate global account-level role.
# ============================================================

ROLE_PERMISSIONS = MappingProxyType({

    "project_owner": frozenset(
    permission
    for permission in ALL_PERMISSIONS
    if not permission.startswith("platform.")
    ),

    "qa_engineer": frozenset({
        Permissions.PROJECT_VIEW,

        Permissions.DOCUMENT_VIEW,
        Permissions.DOCUMENT_UPLOAD,

        Permissions.REQUIREMENT_VIEW,
        Permissions.REQUIREMENT_CREATE,
        Permissions.REQUIREMENT_EDIT,

        Permissions.TEST_CASE_VIEW,
        Permissions.TEST_CASE_CREATE,
        Permissions.TEST_CASE_EDIT,

        Permissions.JS_SCRIPT_VIEW,
        Permissions.JS_SCRIPT_CREATE,
        Permissions.JS_SCRIPT_EDIT,

        Permissions.EXECUTION_VIEW,
        Permissions.ANALYTICS_VIEW,

        Permissions.TARGET_AUTHORIZATION_VIEW,
        Permissions.DOM_DISCOVERY_VIEW,
    }),

    "tester": frozenset({
        Permissions.PROJECT_VIEW,

        Permissions.DOCUMENT_VIEW,

        Permissions.REQUIREMENT_VIEW,

        Permissions.TEST_CASE_VIEW,
        Permissions.TEST_CASE_CREATE,
        Permissions.TEST_CASE_EDIT,
        Permissions.TEST_CASE_EXECUTE,

        Permissions.EXECUTION_VIEW,
        Permissions.EXECUTION_RUN,
        Permissions.ANALYTICS_VIEW,

        Permissions.TARGET_AUTHORIZATION_VIEW,
        Permissions.DOM_DISCOVERY_VIEW,
    }),

    "viewer": frozenset({
        Permissions.PROJECT_VIEW,
        Permissions.DOCUMENT_VIEW,
        Permissions.REQUIREMENT_VIEW,
        Permissions.TEST_CASE_VIEW,
        Permissions.JS_SCRIPT_VIEW,
        Permissions.EXECUTION_VIEW,
        Permissions.ANALYTICS_VIEW,
        Permissions.TARGET_AUTHORIZATION_VIEW,
        Permissions.DOM_DISCOVERY_VIEW,
    }),
})


# ============================================================
# CENTRAL AUTHORIZATION HELPERS
# ============================================================

def get_role_permissions(project_role: str) -> frozenset:
    if not isinstance(project_role, str):
        return frozenset()

    return ROLE_PERMISSIONS.get(project_role, frozenset())


def has_permission(
    permission: str,
    project_role: str = None,
    is_platform_admin: bool = False,
) -> bool:

    if permission not in ALL_PERMISSIONS:
        return False

    if is_platform_admin is True:
        return True

    return permission in get_role_permissions(project_role)


def validate_project_role(project_role: str) -> bool:
    return (
        isinstance(project_role, str)
        and project_role in ROLE_PERMISSIONS
    )
