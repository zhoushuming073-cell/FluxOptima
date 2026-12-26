"""Four independent stress tests. Show absolute times and worst observed gap."""
import csv

from .run import NAMES, ROOT
from .stress import CASES


def draw():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import FancyBboxPatch
    import numpy as np
    with (ROOT/"stress_summary.csv").open() as f:
        data = {(r["case"],r["mode"]):float(r["seconds"]) for r in csv.DictReader(f)}
    modes = ["current" if m=="flux" else m for m in NAMES]
    values = np.array([[data[c,m] for c in CASES] for m in modes])
    gaps = 100*(values/values.min(axis=0)-1)
    worst = gaps.max(axis=1)
    green,ink,slate = "#00684f","#142d42","#4e6476"
    fig = plt.figure(figsize=(12,6.2), facecolor="white")
    fig.text(.035,.916,"FluxOptima   /   v0.3.0     +     Recovery tests", weight="bold",color=green,fontsize=12)
    fig.text(.035,.822,"How far behind the leader in each stress test?", weight="bold",fontsize=22,color=ink)
    fig.text(.035,.76,"Median batch time in seconds   ·   5,000 pages   ·   20 paired seeds   ·   Lower is better",
             color=slate,fontsize=13)
    ax = fig.add_axes([.035,.102,.94,.60])
    ax.set(xlim=(0,10.4),ylim=(8.05,-.05))
    ax.axis("off")
    for x, header in zip([.04,3,4.6,6.2,7.8,9.5],["Controller","Drift","Small steps","Relief","Persistent load","Largest gap"]):
        ax.text(x,.4,header,color=slate,weight="bold",fontsize=11.5,ha="left" if x==.04 else "center",va="center")
    for y,i in enumerate(np.argsort(worst),1):
        ax.text(.04,y+.42,list(NAMES.values())[i],ha="left",va="center",weight="bold",fontsize=12,
                color=green if not i else ink)
        for j,x in enumerate((3,4.6,6.2,7.8,9.5)):
            if j==4:
                label,fg,bg=f"+{worst[i]:.1f}%","white",green if not i else ink
            else:
                label=f"{values[i,j]:,.1f}"
                gap=gaps[i,j]
                fg,bg=(green,"#dbf3e9") if gap<=1 else (ink,"#eff3f6") if gap<=10 else ("#8b3a19","#ffe9dd")
            ax.add_patch(FancyBboxPatch((x-.74,y),1.48,.84,boxstyle="round,pad=0.005,rounding_size=0.06",
                                        linewidth=0,facecolor=bg))
            ax.text(x,y+.42,label,ha="center",va="center",weight="bold",fontsize=12,color=fg)
    fig.text(.035,.046,"Each column has its own fastest median. Green is within 1% of that time. Orange is over 10% slower.",
             fontsize=11,color=slate)
    fig.text(.035,.012,"Largest gap is the biggest percentage above a column minimum across these four simulated settings.",
             fontsize=11,color=slate)
    fig.savefig(ROOT/"recovery.png",dpi=150)
    plt.close(fig)


if __name__ == "__main__":
    draw()
