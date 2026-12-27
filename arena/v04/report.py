"""Release checks. Positive changes mean higher metric values, including latency."""
import csv
from itertools import product
from statistics import median

import numpy as np

from arena.v02 import report as suite
from . import diagnostic as diag, holdout
from .run import ROOT, TIERS, SEEDS, write


def read(name, expected):
    with (ROOT/name).open() as source:
        rows = list(csv.DictReader(source))
    data = {(r["case"], float(r.get("tier",1)), int(r["seed"]), r["mode"]): r for r in rows}
    if len(data) != len(rows) or set(data) != set(expected):
        raise ValueError(f"Invalid keys in {name}")
    for (c,t,s,_), r in data.items():
        if (r["rows"] != data[c,t,s,"current"]["rows"] or int(r["peak"]) > 80
                or float(r["seconds"]) <= 0 or float(r["p95_s"]) <= 0):
            raise ValueError(r)
    return data


def tables():
    regular = read("holdout.csv", holdout.jobs())
    extra = read("diagnostic.csv", product(diag.CASES,[1.],diag.SEEDS,diag.MODES))
    for (c,t,s,m),r in extra.items():
        twin = extra["writer_busy",t,s,m]
        if (r["pre_pps"],r["pre_p95_s"]) != (twin["pre_pps"],twin["pre_p95_s"]):
            raise ValueError("Mismatched history before withdrawal")
    return regular, extra


def compare(data, case, tiers, seeds, metric, other):
    pairs = [(data[case,t,s,"current"],data[case,t,s,other]) for s in seeds for t in tiers]
    ratios = np.array([float(a[metric])/float(b[metric]) for a,b in pairs])
    logs = np.log(ratios).reshape(len(seeds),len(tiers)).mean(axis=1)
    rng = np.random.default_rng(407)
    sample = rng.choice(logs, (5000,len(logs))).mean(axis=1)
    value, lo, hi = 100*np.expm1(np.r_[logs.mean(), np.quantile(sample,[.025,.975])])
    return dict(case=case, tier="all" if len(tiers)>1 else tiers[0], metric=metric,
                versus=other, change_pct=round(value,6), low=round(lo,6), high=round(hi,6),
                current_median=median(float(a[metric]) for a,b in pairs),
                other_median=median(float(b[metric]) for a,b in pairs),
                higher=int(sum(ratios>1)), lower=int(sum(ratios<1)), pairs=len(pairs))


def effects(regular, extra):
    result = []
    for case, tier, seeds, modes in [
        ("writer", TIERS, holdout.WRITER, ["prior"]),
        *(("writer", [t], holdout.WRITER, ["prior"]) for t in TIERS),
        *((c, [1.], holdout.RECOVERY, ["prior"]) for c in holdout.stress.CASES),
        *((c, [1.], holdout.SHORT, ["no_horizon"]) for c in ("steps2050","steps2450")),
        *((c, [1.], diag.SEEDS, ["prior",*diag.PEERS]) for c in diag.CASES)
    ]:
        data = extra if case in diag.CASES else regular
        metrics = ["p95_s","seconds","mean_active"]
        if case in diag.CASES or case in holdout.stress.CASES:
            metrics += ["post_pps","early_pps"]
        for m in modes:
            for key in metrics:
                result.append(compare(data,case,tier,seeds,key,m))
    return result


def standard_shift():
    current = suite.load(ROOT,SEEDS)
    old = suite.load(ROOT.parent/"v03",SEEDS)
    ratio = [median(float(current[t,c,s,"flux"]["seconds"])/float(old[t,c,s,"flux"]["seconds"])
                    for s in SEEDS) for t,c in suite.CELLS]
    return float(-suite.saving(np.array(ratio)))


def gates(rows):
    changes = {(r["case"],r["tier"],r["metric"]):r for r in rows if r["versus"]=="prior"}

    def value(c, metric, tier=1.):
        return changes[c,tier,metric]["change_pct"]

    checks = [
        ("writer P95 upper bound", changes["writer","all","p95_s"]["high"], "<", -5),
        ("writer time", value("writer","seconds","all"), "<=", 1),
        *((f"writer time {t}",value("writer","seconds",t),"<=",3) for t in TIERS),
        *((c+" post rate",value(c,"post_pps"),">=",-2) for c in ("drift","steps","relief")),
        ("busy time",value("busy","seconds"),"<=",2),
        ("writer recovery",value("writer_relief","post_pps"),">=",-3),
        ("24 settings time",standard_shift(),"<=",1)
    ]
    return [dict(check=name, observed_pct=round(v,6), condition=op, limit_pct=limit,
                 passed=bool({"<":v<limit,"<=":v<=limit,">=":v>=limit}[op]))
            for name,v,op,limit in checks]


def mask_effects(regular):
    # Exploratory rerun, excluded from the frozen release checks.
    with (ROOT/"masked.csv").open() as f:
        masked = list(csv.DictReader(f))
    pairs = {(float(r["tier"]), int(r["seed"])): r for r in masked}
    if len(pairs) != len(masked) or set(pairs) != set(product(TIERS, holdout.WRITER)):
        raise ValueError("Missing or duplicate masked replay")
    output = []
    for other in ("prior","current"):
        data = {}
        for (t,seed), row in pairs.items():
            control = regular["writer", t, seed, other]
            if row["rows"] != control["rows"] or row["mode"] != "masked":
                raise ValueError("Workload mismatch")
            data["writer",t,seed,"current"] = row
            data["writer",t,seed,"baseline"] = control
        for key in ("p95_s","seconds","mean_active"):
            r = compare(data,"writer",TIERS,holdout.WRITER,key,"baseline")
            r["masked_median"] = r.pop("current_median")
            r["versus"] = other
            output.append(r)
    write(ROOT/"mask_effects.csv", output)


def main():
    regular, extra = tables()
    rows = effects(regular,extra)
    mask_effects(regular)
    checks = gates(rows)
    write(ROOT/"effects.csv", rows)
    write(ROOT/"gates.csv", checks)
    for r in checks:
        print(r)
    if not all(r["passed"] for r in checks):
        raise RuntimeError("Release criteria not met")
    suite.main(ROOT, SEEDS, "v0.4.0")
    from .figure import draw
    draw(rows)


if __name__ == "__main__":
    main()
