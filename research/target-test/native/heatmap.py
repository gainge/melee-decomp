#!/usr/bin/env python3
"""Archive heatmap: where a search's expansions went, drawn over the course.

Reads the archive dump a search writes (search.py `Search.dump`) and renders one
panel per count of broken targets: the collision lines, the targets, and every
archived cell coloured by its tick (blue early, red late) and sized by how often
it was picked. With learned guide corrections, the guide cells the search raised
are shaded by how much. The page is a single HTML file with inline SVG, for
looking at stalls: a wall of often-picked cells at the foot of a ledge is the
guide pricing a climb it cannot price.
"""
import argparse
import json
import math
from pathlib import Path

PANEL = 640
MARGIN = 20.0
FLOOR, CEILING, RIGHT_WALL, LEFT_WALL = 1, 2, 4, 8   # the route server's line kinds (MapLineGroup bits)


def colour(fraction):
    hue = 220 * (1 - fraction)
    return f'hsl({hue:.0f} 80% 50%)'


def render(dump):
    lines, cells = dump['lines'], dump['cells']
    xs = [v for line in lines for v in (line[0], line[2])] + [c['x'] for c in cells]
    ys = [v for line in lines for v in (line[1], line[3])] + [c['y'] for c in cells]
    for x, y in dump['targets'].values():
        xs.append(x)
        ys.append(y)
    x0, x1, y0, y1 = min(xs) - MARGIN, max(xs) + MARGIN, min(ys) - MARGIN, max(ys) + MARGIN
    scale = PANEL / max(x1 - x0, y1 - y0)
    width, height = (x1 - x0) * scale, (y1 - y0) * scale

    def sx(x):
        return (x - x0) * scale

    def sy(y):
        return height - (y - y0) * scale

    last = max([c['tick'] for c in cells] + [dump['root_tick'] + 1])
    first = dump['root_tick']
    by_level = {}
    for cell in cells:
        by_level.setdefault(bin(cell['mask']).count('1'), []).append(cell)
    corrections = {}
    for row in dump.get('corrections', []):
        corrections.setdefault(row['slot'], []).append(row)
    guide = dump.get('guide_cell', 4.0)

    panels = []
    for level in sorted(by_level):
        level_cells = by_level[level]
        broken = 0
        for cell in level_cells:
            broken |= cell['mask']
        parts = [f'<svg viewBox="0 0 {width:.0f} {height:.0f}" width="{width:.0f}" height="{height:.0f}">']
        # Corrections for the targets this level still wants, strongest first.
        wanted = [slot for slot in corrections if not broken >> int(slot) & 1] or list(corrections)
        rows = [row for slot in wanted for row in corrections[slot]]
        top = max([row['value'] for row in rows] + [1.0])
        for row in rows:
            opacity = 0.15 + 0.6 * min(1.0, row['value'] / top)
            parts.append(f'<rect x="{sx(row["i"] * guide):.1f}" y="{sy((row["j"] + 1) * guide):.1f}" '
                         f'width="{guide * scale:.1f}" height="{guide * scale:.1f}" fill="orange" opacity="{opacity:.2f}"/>')
        for line in lines:
            lx0, ly0, lx1, ly1, kind, platform, enabled = line
            if not enabled:
                continue
            stroke = '#888' if kind in (CEILING, RIGHT_WALL, LEFT_WALL) else 'currentColor'
            dash = ' stroke-dasharray="4 3"' if platform else ''
            parts.append(f'<line x1="{sx(lx0):.1f}" y1="{sy(ly0):.1f}" x2="{sx(lx1):.1f}" y2="{sy(ly1):.1f}" '
                         f'stroke="{stroke}" stroke-width="1.5"{dash}/>')
        for cell in sorted(level_cells, key=lambda c: c['tick']):
            fraction = (cell['tick'] - first) / max(1, last - first)
            radius = 1.5 + math.sqrt(cell['chosen'])
            parts.append(f'<circle cx="{sx(cell["x"]):.1f}" cy="{sy(cell["y"]):.1f}" r="{radius:.1f}" '
                         f'fill="{colour(fraction)}" opacity="0.7"><title>tick {cell["tick"]} picked {cell["chosen"]} '
                         f'found {cell["found"]} {cell["category"]}{" air" if cell["air"] else ""}</title></circle>')
        for slot, (tx, ty) in dump['targets'].items():
            done = broken >> int(slot) & 1
            parts.append(f'<circle cx="{sx(tx):.1f}" cy="{sy(ty):.1f}" r="6" fill="{"none" if done else "#2a2"}" '
                         f'stroke="#2a2" stroke-width="2"/>'
                         f'<text x="{sx(tx) + 8:.1f}" y="{sy(ty) + 4:.1f}" font-size="11">{slot}</text>')
        parts.append('</svg>')
        panels.append(f'<section><h2>{level} broken, {len(level_cells)} cells</h2>{"".join(parts)}</section>')

    title = f'{dump["origin"]} archive'
    status = []
    if dump.get('goal') is not None:
        status.append(f'goal target {dump["goal"]}, solved at tick {dump["solved_tick"]}')
    if dump.get('best_tick') is not None:
        status.append(f'best completion at tick {dump["best_tick"]}')
    return f'''<!doctype html>
<html><head><meta charset="utf-8"><title>{title}</title>
<style>
body {{ font-family: system-ui, sans-serif; margin: 16px; color: #111; background: #fff; }}
@media (prefers-color-scheme: dark) {{ body {{ color: #ddd; background: #181818; }} }}
section {{ display: inline-block; margin: 0 16px 16px 0; vertical-align: top; }}
h2 {{ font-size: 14px; margin: 0 0 4px; }}
svg {{ border: 1px solid #8884; }}
</style></head><body>
<h1>{title}</h1>
<p>root tick {dump["root_tick"]}; {len(cells)} cells; colour is tick ({first} blue to {last} red), size is picks;
orange is the learned guide correction{"; " + "; ".join(status) if status else ""}.</p>
{"".join(panels)}
</body></html>
'''


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('dump', type=Path, help='archive.json from a search')
    parser.add_argument('output', type=Path, help='HTML file to write')
    args = parser.parse_args()
    args.output.write_text(render(json.loads(args.dump.read_text())))


if __name__ == '__main__':
    main()
