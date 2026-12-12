from local_foundry import platform_services
from local_foundry.security import FolderPolicy


class WindowsUI:
    """Read-only UIA for processes whose executable is inside an allowed project folder."""

    def __init__(self, policy: FolderPolicy) -> None:
        self.policy = policy

    def tree(self, process_id: int) -> dict:
        return platform_services.read_ui_tree(self.policy, process_id)
