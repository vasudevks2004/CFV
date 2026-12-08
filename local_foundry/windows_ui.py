from pathlib import Path

from local_foundry.security import FolderPolicy, PolicyError


class WindowsUI:
    """Read-only UIA for processes whose executable is inside an allowed project folder."""

    def __init__(self, policy: FolderPolicy) -> None:
        self.policy = policy

    def tree(self, process_id: int) -> dict:
        import psutil

        executable = Path(psutil.Process(process_id).exe())
        try:
            self.policy.path(executable)
        except PolicyError as exc:
            raise PolicyError("UI Automation is restricted to allowlisted project executables") from exc
        from pywinauto import Application

        app = Application(backend="uia").connect(process=process_id, timeout=5)
        stack = [(app.top_window().wrapper_object(), 0)]
        lines: list[str] = []
        while stack and len(lines) < 500:
            control, depth = stack.pop()
            info = control.element_info
            lines.append(
                "  " * depth + f"{info.control_type} [{info.automation_id}] {control.window_text()[:500]}"
            )
            if depth < 12:
                stack.extend((child, depth + 1) for child in reversed(control.children()))
        return {"untrusted": True, "tree": "\n".join(lines), "truncated": bool(stack)}
