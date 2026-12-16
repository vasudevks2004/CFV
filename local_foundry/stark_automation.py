"""Approval-gated, local Windows actions; no model-facing approval issuer."""

from collections.abc import Callable
from typing import Literal

from local_foundry.security import Approvals, PolicyError

_ACTION = "stark.open_app"
_LABELS = {"calculator": "Calculator", "notepad": "Notepad"}
AuditOutcome = Literal["dispatching", "dispatched", "failed"]


def approval_details(app: str) -> dict[str, str]:
    """Canonical payload for a UI confirmation, never an execution grant."""
    if app not in _LABELS:
        raise PolicyError("Unknown or disallowed Windows app")
    return {"app": app, "label": _LABELS[app], "device": "STARK"}


class StarkAutomation:
    """No access to shell, filesystem, network, or arbitrary UI coordinates."""

    def __init__(
        self,
        approvals: Approvals,
        *,
        interactive_stark: Callable[[], bool],
        launch_app: Callable[[str], None],
        audit: Callable[[str, dict[str, str], AuditOutcome], None],
    ) -> None:
        self._approvals = approvals
        self._interactive_stark = interactive_stark
        self._launch_app = launch_app
        self._audit = audit

    def open_app(self, app: str, token: str | None) -> None:
        payload = approval_details(app)
        self._approvals.consume(token, _ACTION, payload)
        if not self._interactive_stark():
            raise PolicyError("Open app requires an unlocked, interactive STARK session")
        self._audit(_ACTION, payload.copy(), "dispatching")
        try:
            self._launch_app(app)
        except TimeoutError:
            self._audit(_ACTION, payload.copy(), "failed")
            raise PolicyError("Launch sent, but I could not verify that the app opened.") from None
        except OSError:
            self._audit(_ACTION, payload.copy(), "failed")
            raise PolicyError("Windows could not open the approved app") from None
        self._audit(_ACTION, payload.copy(), "dispatched")
