"""Simulated brute force never sleeps or accesses an actual network."""

from concurrent.futures import ThreadPoolExecutor

from local_foundry.phone_limits import (
    FAILURE_THRESHOLD,
    MAX_LOCKOUT_SECONDS,
    MAX_SOURCES,
    RATE_BURST,
    SOURCE_IDLE_SECONDS,
    SourceLimits,
)


def test_brute_force_is_locked_without_extending_the_cooldown():
    now = [100.0]
    guard = SourceLimits(lambda: now[0])
    for _ in range(FAILURE_THRESHOLD):
        assert guard.check("source-a") == (0, "")
        guard.failed("source-a")
    for _ in range(1000):
        assert guard.check("source-a") == (1, "auth_locked")
    now[0] += 1
    assert guard.check("source-a") == (0, "")
    guard.failed("source-a")
    assert guard.check("source-a") == (2, "auth_locked")
    assert guard.check("other-source") == (0, "")


def test_lockout_doubles_to_a_hard_bound_and_success_resets_failures():
    now = [0.0]
    guard = SourceLimits(lambda: now[0])
    for _ in range(FAILURE_THRESHOLD):
        guard.check("source")
        guard.failed("source")
    for delay in [1, 2, 4, 8, 16, 32, 64, 128, 256, 300, 300]:
        assert guard.check("source") == (delay, "auth_locked")
        now[0] += delay
        assert guard.check("source") == (0, "")
        guard.failed("source")
    now[0] += MAX_LOCKOUT_SECONDS
    assert guard.check("source") == (0, "")
    guard.succeeded("source")
    guard.failed("source")
    assert guard.check("source") == (0, "")


def test_token_bucket_is_per_source_and_refills():
    now = [0.0]
    guard = SourceLimits(lambda: now[0])
    assert all(guard.check("one") == (0, "") for _ in range(RATE_BURST))
    assert guard.check("one") == (1, "rate_limited")
    assert guard.check("two") == (0, "")
    now[0] += 1
    assert guard.check("one") == (0, "")


def test_pre_tls_attempt_budget_is_independent_and_does_not_bypass_auth_lockout():
    guard = SourceLimits(lambda: 0.0)
    assert all(guard.check("one", transport=True) == (0, "") for _ in range(RATE_BURST))
    assert guard.check("one", transport=True) == (1, "rate_limited")
    assert guard.check("one") == (0, "")
    for _ in range(5):
        guard.failed("one")
    assert guard.check("one") == (1, "auth_locked")
    assert guard.check("other", transport=True) == (0, "")


def test_source_memory_is_bounded_fails_closed_and_expires():
    now = [0.0]
    guard = SourceLimits(lambda: now[0])
    for source in range(MAX_SOURCES):
        assert guard.check(str(source)) == (0, "")
    assert guard.check("new") == (MAX_LOCKOUT_SECONDS, "source_capacity")
    assert len(guard._sources) == MAX_SOURCES
    now[0] += SOURCE_IDLE_SECONDS
    assert guard.check("new") == (0, "")
    assert len(guard._sources) == 1


def test_parallel_requests_do_not_overspend_the_source_bucket():
    guard = SourceLimits(lambda: 0.0)
    with ThreadPoolExecutor(max_workers=12) as pool:
        results = list(pool.map(lambda _: guard.check("one"), range(RATE_BURST * 2)))
    assert results.count((0, "")) == RATE_BURST
    assert results.count((1, "rate_limited")) == RATE_BURST
