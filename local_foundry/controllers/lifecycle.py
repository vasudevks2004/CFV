"""Close/restart decisions represented as plain values for display-free tests."""


def task_close_decision(worker: bool, rebinding: bool, stopping: bool) -> str:
    if rebinding:
        return "phone_rebinding"
    if worker:
        return "stop_worker"
    if stopping:
        return "phone_stopping"
    return "close"
