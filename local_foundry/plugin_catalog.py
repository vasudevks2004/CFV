"""Explicit, session-only app connections with fixed read operations.

No provider is contacted at startup. The caller must invoke connect/read from a
user action; credentials never enter the store, task events, or returned data.
"""

from dataclasses import dataclass, field

from local_foundry.security import PolicyError

MAX_CREDENTIAL_CHARS = 8192
LAST_ASCII_WHITESPACE_CODEPOINT = 32
FIRST_NON_PRINTABLE_ASCII_CODEPOINT = 127
JWT_SEPARATOR_COUNT = 2
HTTP_SUCCESS_MIN = 200
HTTP_SUCCESS_LIMIT = 300
HTTP_RATE_LIMIT_STATUS = 429


@dataclass(frozen=True)
class PluginSpec:
    id: str
    name: str
    description: str
    category: str
    token_placeholder: str
    setup_url: str
    capabilities: tuple[str, ...]
    read_label: str
    help_text: str
    requires_endpoint: bool = False


CATALOG = (
    PluginSpec(
        "github",
        "GitHub",
        "Bring your repositories into your workspace.",
        "Development",
        "GitHub personal access token",
        "https://github.com/settings/personal-access-tokens",
        ("Verify your account", "List up to 30 accessible repositories"),
        "Load repositories",
        (
            "Use a fine-grained token with read access to repository "
            "metadata. Select only the repositories you need."
        ),
    ),
    PluginSpec(
        "notion",
        "Notion",
        "Find pages shared with your Notion connection.",
        "Knowledge",
        "Notion internal integration token",
        "https://www.notion.so/profile/integrations",
        ("Verify your connection", "Find up to 30 shared pages"),
        "Load shared pages",
        "Create an internal integration with Read content access, then add it to the pages you want to use.",
    ),
    PluginSpec(
        "slack",
        "Slack",
        "See the public channels your token can access.",
        "Communication",
        "Slack bot or user OAuth token",
        "https://api.slack.com/apps",
        ("Verify your workspace", "List up to 30 public channels"),
        "Load channels",
        "Use a bot or user token with channels:read. Private channels and message sending are not enabled.",
    ),
    PluginSpec(
        "linear",
        "Linear",
        "Keep your assigned issues close to your work.",
        "Productivity",
        "Linear personal API key",
        "https://linear.app/settings/api",
        ("Verify your account", "List up to 30 assigned issues"),
        "Load assigned issues",
        "Create a personal API key with Read permissions and access only to the teams you need.",
    ),
    PluginSpec(
        "todoist",
        "Todoist",
        "Bring your active tasks into view.",
        "Productivity",
        "Todoist personal API token",
        "https://app.todoist.com/app/settings/integrations/developer",
        ("Verify your account", "List up to 30 active tasks"),
        "Load active tasks",
        "Copy your personal API token from Todoist Settings → Integrations → Developer.",
    ),
    PluginSpec(
        "supabase",
        "Supabase",
        "Read rows from an existing project table.",
        "Development",
        "Optional signed-in user access token",
        "https://supabase.com/dashboard",
        ("Check access to one table", "Read up to 30 rows"),
        "Load table rows",
        (
            "Enter the table REST URL and a publishable key. The table needs "
            "SELECT grants and appropriate row-level security. An empty "
            "result can mean no rows are visible."
        ),
        True,
    ),
)
SPECS = {spec.id: spec for spec in CATALOG}
MAX_RESPONSE_BYTES = 2**21


@dataclass(frozen=True)
class Connection:
    provider: str
    account: str


@dataclass(frozen=True)
class _Credentials:
    token: str = field(repr=False)
    endpoint: str = ""
    api_key: str = field(default="", repr=False)


class PluginError(PolicyError):
    """A safe, user-facing error without server text, URLs or credentials."""


class PluginAccessError(PluginError):
    """The previously connected credentials no longer authorize this app."""
