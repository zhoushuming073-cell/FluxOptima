import numpy as np
from scipy.optimize import linprog
from model import C, episode, frontier, PAGES
from run import Policy, simulate


def test_vrs():
    for p in np.random.default_rng(91).uniform(1, 25, (10, 5)):
        for limit, value in zip(C, frontier(p)):
            result = linprog(-p, [C], [limit], [np.ones(5)], [1])
            assert result.success and abs(value+result.fun) < 1e-7


def test_matched_domains():
    x, y = episode(20, "shift", 320)
    for s in ("noise", "reversal"):
        z, v = episode(20, s, 320)
        np.testing.assert_equal(x[:, :3], z[:, :3])
        np.testing.assert_equal(y, v)
        assert not np.array_equal(x[:, 3:], z[:, 3:])


def test_clock():
    p = np.full((800, 5, 5), 12.)
    y = np.full((800, 5), 12.)
    traces = []
    for change in (0, 3):
        y[1] = 12+change
        trace = []
        stats = simulate(p, y, [Policy("v2", q=1, delay=1.5)], trace)
        traces.append(np.array([item[1] for item in trace]))
        if not change:
            assert stats[0]["seconds"] == PAGES/12
    np.testing.assert_equal(traces[0][:5], traces[1][:5])
    assert (traces[0][5] != traces[1][5]).sum() == 1
