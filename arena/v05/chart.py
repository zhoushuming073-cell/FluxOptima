"""Render a self-contained benchmark figure from the published round totals."""

from xml.etree.ElementTree import Element, SubElement, indent, tostring

from verify import ROOT, load, summary


def chart(groups):
    ink, gray, green, amber = "#152f45", "#435f75", "#007566", "#964008"
    width = 790 + 80 * len(groups)
    svg = Element("svg", xmlns="http://www.w3.org/2000/svg", width=str(width), height="590",
                  viewBox=f"0 0 {width} 590", role="img", **{"aria-labelledby": "title desc"})
    SubElement(svg, "title", id="title").text = "Live minute-bar downloads by controller"
    SubElement(svg, "desc", id="desc").text = (
        "Sorted by total rows divided by total time. An asterisk flags a non-direct route. "
        "The adjacent column counts failed attempts across all rounds.")
    body = SubElement(svg, "g", **{"font-family": "Arial, Liberation Sans, sans-serif"})

    def rect(x, y, w, h, color):
        SubElement(body, "rect", x=str(x), y=str(y), width=str(w), height=str(h), fill=color)

    def label(x, y, value, color=ink, size=17, weight="normal", anchor="start"):
        node = SubElement(body, "text", x=str(x), y=str(y), fill=color,
                          **{"font-size": str(size), "font-weight": weight, "text-anchor": anchor})
        node.text = str(value)

    rect(0, 0, width, 590, "#ffffff")
    label(22, 38, "Live downloads   /   Alpaca SIP, 1-minute bars", ink, 25, "bold")
    label(22, 68, f"{len(groups)} matched rounds  ·  202 intervals per batch  ·  Includes retries and Parquet writes", gray)
    rect(16, 88, width - 32, 41, "#ebf1f6")
    label(26, 115, "Controller", gray, 16, "bold")
    label(277, 115, "Throughput (million rows/min)", gray, 16, "bold")
    for j, g in enumerate(groups):
        label(702 + j * 80, 115, f"R{g['v05']['round']} (s)", gray, 16, "bold", "end")
    label(width - 30, 115, "Failures", gray, 16, "bold", "end")
    ranks = summary(groups)
    for i, row in enumerate(ranks):
        mode = row["mode"]
        y = 157 + 48 * i
        highlight = mode == "v05"
        color = green if highlight else ink
        weight = "bold" if highlight else "normal"
        if highlight:
            rect(16, y - 27, width - 32, 47, "#e1f6f0")
        label(26, y + 2, row["name"], color, 18, weight)
        rect(277, y - 14, round(252 * row["rpm"] / ranks[0]["rpm"], 2), 19,
             green if highlight else "#54728b")
        label(601, y + 2, f"{row['rpm'] / 1e6:.3f}", color, 18, weight, "end")
        for j, group in enumerate(groups):
            r = group[mode]
            x = 702 + 80 * j
            label(x, y + 2, f"{r['seconds']:.2f}", amber if r["route_change"] else color, 17, weight, "end")
            if r["route_change"]:
                label(x + 2, y, "*", amber, 18, "bold")
        label(width - 30, y + 2, row["failures"], amber if row["failures"] else color, 17, weight, "end")
        rect(16, y + 20, width - 32, 1, "#dbe4eb")
    label(22, 544, "*  A fallback route was observed during this batch. Failures count attempts, including those later retried.", amber, 16)
    label(22, 570, "Bars start at zero. Rounds show elapsed seconds. All controllers produced matching files within each round.", gray, 16)
    indent(svg)
    return tostring(svg, encoding="unicode") + "\n"


if __name__ == "__main__":
    (ROOT / "comparison.svg").write_text(chart(load()), encoding="utf-8")
