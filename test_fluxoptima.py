import sqlite3
from types import SimpleNamespace

import pytest

from fluxoptima import AutoTune, choose, get, put


@pytest.fixture
def db():
    with sqlite3.connect(":memory:") as c:
        c.execute("create table settings(key text primary key,value)")
        put(c, parallel_cap=32)
        yield c
    c.close()


def accounts(n=8):
    return [
        SimpleNamespace(
            slot=i + 1,
            disabled=False,
            times=range(110),
            ad=SimpleNamespace(limit=200, rate=192, block=0),
        )
        for i in range(n)
    ]


def tick(a, live, t, status=200, route=0):
    rate = {4: 12, 5: 15, 6: 18, 7: 16, 8: 15}[a.pool.count]
    calls = [
        (t - i / rate, 200, 1.2, 2500, i % a.pool.count + 1) for i in range(rate * 60)
    ]
    if status != 200:
        calls.append((t, status, 2, 0, 1))
    if a.pool.count < 8:
        calls.extend([(t, 200, 20, 500000, 8)] * 100)
    a.tick(t, calls, live, 31, 0, 1, 100, route)


@pytest.mark.parametrize("n", [6, 7, 8])
def test_paired_search_and_restart(db, n):
    live = accounts(n)
    a = AutoTune(db, -61, n)
    for t in range(0, 60 * (n - 4) + 1, 5):
        tick(a, live, t)
        assert a.cap == 32
        if t == 30:
            assert AutoTune(db, t, n).pool.count == n
    assert not a.pool.plan
    result = get(db, "slot_result")
    assert len(result["windows"]) == 2 * (n - 4)
    assert all(s["p95"] == 1.2 for s in result["windows"])
    assert result["chosen"] == a.pool.count == min(n, 6)
    resume = AutoTune(db, 500, n)
    tick(resume, live, 500)
    assert not resume.pool.plan and resume.pool.count == min(n, 6)
    if n > 6:
        for x in live[:6]:
            x.times = range(190)
        for t in range(505, 525, 5):
            tick(resume, live, t)
        assert resume.pool.count == n


@pytest.mark.parametrize("event", ["route", "429", "500", "auth", "queue"])
def test_cancel_and_restore(db, event):
    a = AutoTune(db, 0, 8)
    live = accounts()
    for t in range(0, 31, 5):
        tick(a, live, t)
    assert a.pool.count == 6
    if event == "auth":
        live[-1].disabled = True
    if event == "queue":
        a.tick(35, [], live, 31, 35, 1, 100, 0)
    else:
        tick(a, live, 35, int(event) if event.isdigit() else 200, int(event == "route"))
    assert not a.pool.plan and a.pool.count == (7 if event == "auth" else 8)
    assert get(db, "slot_result") is None


def test_short_spike_does_not_win():
    rows = [
        {"slots": n, "ppm": v, "p95": 1.1, "rows_min": v * 3000}
        for n, v in [
            (8, 900),
            (4, 700),
            (5, 950),
            (6, 1500),
            (8, 950),
            (4, 750),
            (5, 960),
            (6, 850),
        ]
    ]
    assert choose(rows, 8)[0] == 8


@pytest.mark.parametrize("n", [5, 6, 7, 8])
@pytest.mark.parametrize("rpm", [810, 900, 1050])
def test_five_only_with_quota_headroom(db, n, rpm):
    live = accounts(n)
    for x in live:
        x.times = range(rpm // n)
    a = AutoTune(db, 0, n)
    tick(a, live, 65)
    assert 4 not in a.pool.plan
    assert (5 in a.pool.plan) == (n > 5 and rpm == 810)
    if n == 5:
        assert a.pool.count == 5 and not a.pool.plan
    if n == 8:
        assert {6, 7, 8} <= set(a.pool.plan)


def test_migrate_and_keep_control_windows(db):
    put(db, slot_count=4)
    a = AutoTune(db, 0, 8)
    live = accounts()
    assert a.pool.count == 5
    for t in range(0, 241, 5):
        tick(a, live, t)
    assert get(db, "slot_result")["previous"] == 5 and a.pool.count == 6


def sample(cap, ppm=960, rows=3000000, p95=3, busy=0.96):
    return {
        "cap": cap,
        "ppm": ppm,
        "rows_min": rows,
        "p95": p95,
        "busy": busy,
        "lowest": ppm // 8,
        "slots": 8,
        "target": 1520,
    }


def test_up_then_back_and_resume(db):
    a = AutoTune(db, 0)
    a.decide(60, sample(32))
    a.save(60)
    assert a.cap == 48 and AutoTune(db, 61).cap == 32
    a.decide(120, sample(48, 1250, 3500000, 4))
    a.save(120)
    assert a.cap == a.stable == 48 and AutoTune(db, 121).cap == 48
    a.decide(180, sample(48, 1250, 3500000, 4))
    assert a.cap == 64
    a.decide(240, sample(64, 1100))
    assert a.cap == 48 and a.reference is None
    a.decide(300, sample(48, 1150))
    assert a.cap == 40
    a.decide(360, sample(40, 1140, 3000000, 2.2))
    assert a.stable == 40


def test_reject_volume_loss_or_latency_spike():
    assert not AutoTune.improves(sample(32), sample(48, 1100, 2000000))
    assert not AutoTune.improves(sample(32), sample(48, 1100, p95=8))
    assert not AutoTune.improves(sample(32), sample(48, 970))
    assert AutoTune.improves(sample(32), sample(48, 1200))


def test_idle_or_target_no_increase(db):
    a = AutoTune(db, 0)
    a.decide(60, sample(32, 1510))
    assert a.cap == 32 and a.reference is None
    a.decide(120, sample(32, 1120, busy=0.48))
    assert a.cap == 16
    a.decide(180, sample(16, 1120, p95=1.25))
    assert a.stable == 16
    a.decide(240, sample(16, 1120, busy=0.44))
    assert a.cap == 16 and not a.reference
    for n in range(100):
        a.decide(300 + n * 60, sample(a.cap, 1000 + n % 2 * 300))
        assert 16 <= a.cap <= 80
    assert len(a.history) == 20


@pytest.mark.parametrize(
    "issue", ["429", "timeout", "queue", "route", "tail", "account", "slow"]
)
def test_guard_and_recovery(db, issue):
    a = AutoTune(db, 0)
    live = [
        SimpleNamespace(
            ad=SimpleNamespace(limit=200, block=0),
            disabled=False,
            slot=i,
            times=range(115),
        )
        for i in range(8)
    ]
    for now in range(0, 61, 5):
        a.tick(
            now,
            [(i / 16, 200, 0.9, 2000) for i in range(now * 16)],
            live,
            31,
            0,
            1,
            100,
            0,
        )
    assert a.cap == 48 and get(db, "adaptive")["testing"]
    status = {"429": 429, "timeout": 0}.get(issue, 200)
    if issue == "account":
        live[-1].disabled = True
    a.tick(
        90 if issue == "slow" else 65,
        [(64, status, 1, 0)],
        live,
        45,
        38 if issue == "queue" else 0,
        1,
        5 if issue == "tail" else 100,
        int(issue == "route"),
    )
    assert a.cap <= 32 and not a.reference and get(db, "parallel_cap") == a.cap
    assert not get(db, "adaptive")["testing"]


def test_frozen_results():
    from replay import replay

    assert [(cap, r[0]) for cap, r in replay()] == [(32, 6), (56, 8)]


def test_dispatch_and_failure_recovery():
    from fluxoptima import Scheduler, Throttled

    seen = []

    def fetch(job, slot):
        seen.append((job, slot))
        return job

    with Scheduler([6000] * 3, retries=0) as scheduler:
        assert scheduler.run([], fetch) == 0
        assert scheduler.run(range(16), fetch) == 120
        assert sorted(i for i, _ in seen) == list(range(16))
        assert {s for _, s in seen} == {0, 1, 2}

        def fail(job, slot):
            raise Throttled(1)

        with pytest.raises(Throttled):
            scheduler.run([42], fail)
        assert all(not g.pending for g in scheduler.groups)
        assert scheduler.run([3], fetch) == 3


def test_independent_limits_and_retry():
    from fluxoptima import Scheduler, Throttled

    calls = []

    def fetch(job, slot):
        calls.append((job, slot))
        if len(calls) == 1:
            raise Throttled(0.01)
        return 1

    with Scheduler([600] * 2, retries=1) as scheduler:
        assert scheduler.run([0, 1], fetch) == 2
    assert len(calls) == 3 and calls[0] == (0, 0) and calls[1] == (1, 1)


def test_group_rolling_window():
    from fluxoptima import Scheduler

    with Scheduler([200]) as scheduler:
        g = scheduler.groups[0]
        g.times.extend([5] * 192)
        assert g.due(10, 5) == 65
        assert g.due(65, 5) <= 65


@pytest.mark.parametrize("limits", [[], [0], [True], [1.2], [5] * 9])
def test_invalid_budget(limits):
    from fluxoptima import Scheduler

    with pytest.raises(ValueError):
        Scheduler(limits)
