"""Native Home system metrics display real samples without inventing values."""

from local_foundry.ui.home_dashboard import HomeCards


def test_bars_only_reflect_known_ram_gpu_samples(qtbot):
    cards = HomeCards(lambda: None, lambda: None)
    qtbot.addWidget(cards)
    assert cards.ram.fill.value() == -1
    assert cards.gpu.fill.value() == -1

    cards.update_resources(
        {"system_ram_mb": 4096, "ram_total_mb": 16384, "vram_mb": 1024, "vram_total_mb": 8192}
    )
    assert cards.ram.fill.value() == 25
    assert cards.ram.amount.text() == "4.0 / 16.0 GiB"
    assert cards.gpu.fill.value() == 12
    assert cards.gpu.amount.text() == "1.0 / 8.0 GiB"

    cards.update_resources(
        {"system_ram_mb": 0, "ram_total_mb": 32768, "vram_mb": None, "vram_total_mb": None}
    )
    assert cards.ram.fill.value() == 0
    assert cards.gpu.fill.value() == -1
    assert cards.gpu.amount.text() == "Unavailable"


def test_last_observed_speed_rejects_invalid_values_and_survives_theme_change(qtbot):
    cards = HomeCards(lambda: None, lambda: None)
    qtbot.addWidget(cards)
    assert cards.speed.text() == "Not measured yet"
    for bad in (None, True, "10", -1, float("nan"), float("inf"), 10**1024):
        cards.update_speed({"tokens_per_second": bad})
    assert cards.speed.text() == "Not measured yet"
    cards.update_speed({"tokens_per_second": 27.32})
    for mode in ("dark", "light"):
        cards.apply(mode)
        assert cards.speed.text() == "27.3 tok/s"


def test_chat_metrics_event_updates_the_home_speed(qtbot):
    from types import SimpleNamespace
    from unittest.mock import Mock

    from local_foundry.ui.adapters.responses import on_event

    cards = HomeCards(lambda: None, lambda: None)
    qtbot.addWidget(cards)
    window = SimpleNamespace(home_cards=cards, logs=Mock())
    on_event(window, {"kind": "metrics", "state": "finished", "text": "not json"})
    assert cards.speed.text() == "Not measured yet"
    on_event(window, {"kind": "metrics", "state": "finished", "text": '{"tokens_per_second": 38.65}'})
    assert cards.speed.text() == "38.6 tok/s"


def test_real_speed_is_restored_across_sessions_for_the_selected_model(qtbot, tmp_path):
    from types import SimpleNamespace
    from unittest.mock import Mock

    from local_foundry.storage import Store
    from local_foundry.ui.adapters.responses import on_event

    path = tmp_path / "metrics.sqlite3"
    store = Store(path)
    cards = HomeCards(lambda: None, lambda: None)
    qtbot.addWidget(cards)
    window = SimpleNamespace(home_cards=cards, logs=Mock(), config=SimpleNamespace(model="qwen"), store=store)
    on_event(window, {"kind": "metrics", "state": "working",
                      "text": '{"tokens_per_second": 18.3, "model": "qwen"}'})
    on_event(window, {"kind": "metrics", "state": "working",
                      "text": '{"tokens_per_second": 29.1, "model": "gemma"}'})
    assert cards.speed.text() == "18.3 tok/s"
    store.db.close()
    reopened = Store(path)
    try:
        cards.restore_speed(reopened, "gemma")
        assert cards.speed.text() == "29.1 tok/s"
        cards.restore_speed(reopened, "qwen")
        assert cards.speed.text() == "18.3 tok/s"
        cards.restore_speed(reopened, "unmeasured")
        assert cards.speed.text() == "Not measured yet"
    finally:
        reopened.db.close()


def test_missing_or_invalid_model_statistics_do_not_fail_a_reply():
    from local_foundry.controllers.operations import _metrics

    assert _metrics({"eval_count": 25, "eval_duration": 1_000_000_000})["tokens_per_second"] == 25
    assert _metrics({"eval_count": None, "eval_duration": 1_000_000_000})["tokens_per_second"] is None
    assert _metrics({"eval_count": 9, "eval_duration": "unknown"})["tokens_per_second"] is None
