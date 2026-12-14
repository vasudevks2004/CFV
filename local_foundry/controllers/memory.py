"""Approved memory mutations through the existing single-use capabilities."""

from local_foundry.security import Approvals
from local_foundry.storage import Store


class MemoryController:
    def __init__(self, store: Store, approvals: Approvals) -> None:
        self.store, self.approvals = store, approvals

    def rows(self) -> list[dict]:
        return self.store.rows("SELECT * FROM memories ORDER BY id")

    def add_approved(self, content: str) -> bool:
        text = content.strip()
        if not text:
            return False
        payload = {"content": text, "id": None}
        token = self.approvals.issue("memory_write", payload)
        self.store.remember(text, self.approvals, token)
        return True

    def edit_approved(self, identifier: int, content: str, approved: bool) -> bool:
        if not approved or not content.strip():
            return False
        text = content.strip()
        payload = {"content": text, "id": identifier}
        token = self.approvals.issue("memory_write", payload)
        self.store.remember(text, self.approvals, token, identifier)
        return True

    def delete_approved(self, identifier: int, approved: bool) -> bool:
        if not approved:
            return False
        token = self.approvals.issue("memory_delete", {"id": identifier})
        self.store.forget(identifier, self.approvals, token)
        return True
