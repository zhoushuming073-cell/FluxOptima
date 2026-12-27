"""Visualize median times and tail latency on the two held-out writer profiles."""
import csv
from statistics import median
from .run import ROOT, NAMES


def draw(effects):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import FancyBboxPatch
    with (ROOT/"diagnostic.csv").open() as f:
        rows = list(csv.DictReader(f))
    ink,green,muted = "#102e43","#007259","#506a7a"
    fig = plt.figure(figsize=(12,6.35),facecolor="white")
    fig.text(.035,.928,"FluxOptima   /   v0.4.0      +      Paired writer tests",color=green,fontsize=12,weight="bold")
    fig.text(.035,.842,"When the writer sets the pace",fontsize=24,weight="bold",color=ink)
    fig.text(.035,.781,"5,000 pages per run   ·   20 matched seeds   ·   Median simulated seconds   ·   Lower is better",
             fontsize=12.5,color=muted)
    ax = fig.add_axes([.035,.105,.94,.64])
    ax.set(xlim=(0,11.5),ylim=(9,-.1))
    ax.axis("off")
    ax.text(.03,1.30,"Controller",va="center",fontsize=11,color=muted,weight="bold")
    for i,(key,label) in enumerate(NAMES.items()):
        ax.text(.04,i+2.36,label,va="center",fontsize=12,color=ink if i else green,weight="bold")
    for k,(case,heading) in enumerate([("writer_busy","Writer stays slow"),("writer_relief","Writer speeds up at 90 s")]):
        x = 2.62+4.5*k
        ax.text(x+2.08,.38,heading,ha="center",va="center",fontsize=13,weight="bold",color=ink)
        for j,(field,title) in enumerate([("seconds","Batch"),("p95_s","Request P95")]):
            a=x+j*2.15
            ax.text(a+1,1.30,title,va="center",ha="center",color=muted,fontsize=11,weight="bold")
            vals=[median(float(r[field]) for r in rows if r["case"]==case and
                         r["mode"]==("current" if key=="flux" else key)) for key in NAMES]
            for i,v in enumerate(vals):
                near=v<=min(vals)*1.01
                ax.add_patch(FancyBboxPatch((a,i+1.97),2,.79,
                    boxstyle="round,pad=0.005,rounding_size=0.08",linewidth=0,
                    facecolor="#d9f4e9" if near else "#eff3f6"))
                ax.text(a+1,i+2.36,f"{v:.2f}",ha="center",va="center",fontsize=12,
                        color=green if near else ink,weight="bold" if near or i==0 else "normal")
    fig.text(.035,.056,"Green marks results within 1% of the lowest median in each column.",color=muted,fontsize=11)
    fig.text(.035,.016,"Both scenarios start at 32,000 rows/s. The second switches to 128,000 rows/s for writes starting at or after 90 s.",
             color=muted,fontsize=10.5)
    fig.savefig(ROOT/"writer.png",dpi=150)
    plt.close(fig)
