from local_foundry.diagrams import DiagramPanel


def test_native_embedded_view_renders_local_math(qtbot):
    panel = DiagramPanel()
    qtbot.addWidget(panel)
    panel.show()
    with qtbot.waitSignal(panel.outcome, timeout=30000) as outcome:
        panel.render_spec({"kind": "math", "source": r"x^2 + y^2 = z^2", "explanation": "Local rendering"})
    assert outcome.args[0], outcome.args
    panel.view.setPage(None)
    panel.close()
