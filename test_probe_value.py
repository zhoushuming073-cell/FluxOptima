"""No simulation or external dependencies needed for the admission tests."""
from fluxoptima import Responsive, Scheduler, _Window


def test_uneconomic_and_long_batches():
    with Scheduler([200]*8) as s:
        c = Responsive(s.db, 0, 8)
        c.tick(10, [], s.groups, 32, 0, 1, 36, 0)
        assert not c._admit(10, _Window(7, 20, 2), 36, 25.6)
        assert c.last_check["decision"] == "short_batch"
        c.tick(11, [], s.groups, 32, 0, 1, 10000, 0)
        assert c._admit(11, _Window(8, 20, 2), 36, 25.6)
        assert c.last_check["net_seconds"] > 0
        c.tick(12, [], s.groups, 32, 0, 1, 10000, 0)
        assert s.status["deferred"]["short_batch"] == 1


def serial_events():
    t = 8.
    out = []
    for i in range(72):
        n = 1+i%3
        t += n*.05
        out.append((t,200,2.,n,i%8))
    return out


def test_variation_and_size_fallback():
    assert Responsive._variation([2.]*80) is None
    assert Responsive._variation(list(range(20))) is None
    assert Responsive._variation(list(range(80))) < .5
    assert Responsive._variation([0.,1.]*40) > 1
    events = serial_events()
    assert Responsive._paced_by_rows(events)
    assert not Responsive._paced_by_rows(events[:30])
    assert not Responsive._paced_by_rows([(t,s,d,1,i) for t,s,d,n,i in events])
    assert not Responsive._paced_by_rows([(t,s,d,4-n,i) for t,s,d,n,i in events])


def test_queued_and_unblocked():
    with Scheduler([200]*8) as s:
        c = Responsive(s.db, 0, 8)
        c._samples = serial_events()
        assert not c._normal_probe(16)
        assert not c._admit(16, _Window(13, 10, 2), 36, 25.6)
        assert c.last_check["decision"] == "persistent"
        c._samples += [(16.01+i*.06,200,1.4,1,i%8) for i in range(100)]
        assert c._normal_probe(22)
        c.anchor = 2
        s.groups[1].ad.block = 30
        c._reconsider(22, s.groups)
        assert c.anchor == 2 and s.groups[1].ad.block == 30
        s.groups[1].ad.block = 0
        c._reconsider(22, s.groups)
        assert c.anchor is None
