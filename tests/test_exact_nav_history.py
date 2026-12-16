from local_foundry.ui.exact_nav_history import ExactNavHistory


def test_adjacent_navigation_requires_commit_and_rejects_invalid_moves():
    history = ExactNavHistory()
    assert history.current is None
    assert not history.can_back and not history.can_forward
    assert history.commit(1) is None
    assert history.record(("home",))
    assert history.record(("chat", "1"))
    assert history.peek(-1) == ("home",)
    assert history.current == ("chat", "1")
    assert history.commit(2) is None
    assert history.commit(-1) == ("home",)
    assert history.can_forward
    assert history.commit(1) == ("chat", "1")


def test_duplicates_preserve_forward_branch_until_a_new_route_is_recorded():
    history = ExactNavHistory()
    for route in ("home", "work", "sites"):
        history.record((route,))
    assert history.commit(-1) == ("work",)
    assert not history.record(("work",))
    assert history.peek(1) == ("sites",)
    assert history.record(("dot",))
    assert not history.can_forward
    assert history.peek(-1) == ("work",)


def test_limit_evicts_oldest_and_preserves_nonadjacent_revisits():
    history = ExactNavHistory(limit=3)
    for route in ("home", "work", "sites", "work"):
        history.record((route,))
    assert history.commit(-1) == ("sites",)
    assert history.commit(-1) == ("work",)
    assert not history.can_back
