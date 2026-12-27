"""Generate a scorecard for the closest live comparison from scenarios.csv."""
import csv
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def render():
    with (ROOT / 'scenarios.csv').open() as src:
        rows = {(r['model'], r['scene'], r['jobs']): float(r['pool_saved_pct'])
                for r in csv.DictReader(src) if r['mode'] == 'adaptive'}
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 900 877" width="900" height="877">',
           '<title>Time saved by PoolFeedback versus adaptive-concurrency in 63 simulated scenarios and sizes</title>',
           '<rect width="900" height="877" rx="16" fill="#101d30"/>',
           '<g font-family="system-ui,sans-serif" fill="#f3f7fb" font-size="16">']
    def label(x, y, s, style=''):
        svg.append(f'<text x="{x}" y="{y}" {style}>{s}</text>')
    label(30, 44, 'PoolFeedback vs adaptive-concurrency', 'font-size="26" font-weight="700"')
    label(30, 75, 'Mean time saved across six seeds  /  positive is faster  /  virtual time only', 'fill="#abc2dc"')
    for i, s in enumerate(['Workload', '200 jobs', '2,000 jobs', '10,000 jobs', 'All sizes']):
        label(30 if not i else 180+150*i, 120, s, 'font-weight="600"' if not i else 'text-anchor="middle"')
    for j, (model, scene) in enumerate(dict.fromkeys((m, s) for m, s, n in rows)):
        y = 135+j*34+(10 if model == 'fifo' else 0)
        label(30, y+21, model.upper(), 'font-size="13" fill="#9aafc9"')
        label(95, y+21, scene)
        for i, n in enumerate(('200', '2000', '10000', 'all')):
            x = 330+150*i
            v = rows[model, scene, n]
            opacity = .2+.7*min(abs(v)/15, 1)
            color = '#108172' if v > 0 else '#a44924' if v < 0 else '#627488'
            svg.append(f'<rect x="{x-70}" y="{y}" width="140" height="30" rx="4" fill="{color}" opacity="{opacity:.3f}"/>')
            label(x, y+21, f'{v:+.2f}%' if abs(v) >= .005 else '≈0%', 'text-anchor="middle"')
    return '\n'.join(svg+['</g></svg>', ''])


if __name__ == '__main__':
    (ROOT / 'comparison.svg').write_text(render(), encoding='utf8')
