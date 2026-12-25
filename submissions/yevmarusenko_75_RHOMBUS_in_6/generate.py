"""Hexagons tiled by projected unit square faces. Python 3.10+, no dependencies."""

from collections import Counter
from itertools import product
import json
import math
from pathlib import Path

HERE = Path(__file__).resolve().parent
# In these coordinates (p, q) represents p*(1,0) + q*(-1/2,sqrt(3)/2).
AXES = ((1, 0), (0, 1), (-1, -1))
# The canonical RHOMBUS has a horizontal long diagonal.
ANGLES = (math.pi / 2, math.pi / 6, -math.pi / 6)
EXPORT_SCALE = 1.0 + 2.0**-38


def faces(m, level):
    """One exposed face per column parallel to each of the three axes."""
    for axis, (a, b) in enumerate(AXES):
        (c, d), (e, f) = AXES[(axis + 1) % 3], AXES[(axis + 2) % 3]
        for i, j in product(range(m), repeat=2):
            h = min(m, max(0, level - i - j))
            p, q = h * a + i * c + j * e, h * b + i * d + j * f
            yield axis, ((p, q), (p + c, q + d), (p - a, q - b), (p + e, q + f))


def triangle(a, b, c):
    return tuple(sorted((a, b, c)))


def expected(m):
    """Enumerate the elementary triangles of a hexagon independently."""

    def inside(point):
        p, q = point
        return max(abs(p), abs(q), abs(p - q)) <= m

    for p, q in product(range(-m, m), repeat=2):
        a, c = (p, q), (p + 1, q + 1)
        for b in ((p + 1, q), (p, q + 1)):
            if inside(a) and inside(b) and inside(c):
                yield triangle(a, b, c)


def certify(m, tiles):
    """Exact multiset equality rules out both holes and repeated triangles."""
    observed = Counter()
    for _, (a, b, c, d) in tiles:
        observed[triangle(a, b, c)] += 1
        observed[triangle(a, c, d)] += 1
    want = Counter(expected(m))
    if len(want) != 6 * m * m or observed != want:
        raise ValueError(
            "Tiles do not cover the target elementary triangles exactly once"
        )


def xy(p, q):
    return p - q / 2, math.sqrt(3) * q / 2


def payload(m):
    # A stepped surface halfway through the box. Other integer levels also tile.
    tiles = list(faces(m, (3 * m - 1) // 2))
    certify(m, tiles)
    values = []
    for axis, (a, _, c, _) in tiles:
        x, y = xy((a[0] + c[0]) / 2, (a[1] + c[1]) / 2)
        values.extend((x * EXPORT_SCALE, y * EXPORT_SCALE, ANGLES[axis]))
    size = m * EXPORT_SCALE
    return dict(
        N=len(tiles),
        inner_token="RHOMBUS",
        container_token="6",
        S=size,
        final_metric=size,
        values=values,
    )


def path_for(m):
    return HERE / "solutions" / f"{3 * m * m}_RHOMBUS_in_6.json"


def diagram():
    """Show two layers at the same optimal size, in a static SVG."""
    lines = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 900 436">',
        "<title>Two ways to tile a regular hexagon with 75 unit rhombi</title>",
        "<desc>Projecting the empty corner and the 72-cube staircase gives different "
        "arrangements with 25 tiles of each orientation in both.</desc>",
        '<rect width="900" height="436" fill="#f7f5ed"/>',
    ]
    for center, level, title in [
        (230, 0, "Empty corner"),
        (670, 7, "72 cubes · submitted layout"),
    ]:
        for axis, corners in faces(5, level):
            vertices = (xy(*p) for p in corners)
            points = " ".join(
                f"{center + x * 40:.3f},{202 - y * 40:.3f}" for x, y in vertices
            )
            color = ("#227778", "#efab56", "#a6d9cc")[axis]
            lines.append(
                f'<polygon points="{points}" fill="{color}" stroke="#172f3c" stroke-width="1.35"/>'
            )
        lines.append(
            f'<text x="{center}" y="410" text-anchor="middle" '
            f'font-family="sans-serif" font-size="20" fill="#172f3c">{title}</text>'
        )
    return "\n".join(lines + ["</svg>", ""])


if __name__ == "__main__":
    for m in range(1, 6):
        path = path_for(m)
        path.parent.mkdir(exist_ok=True)
        path.write_text(
            json.dumps(payload(m), separators=(",", ":")) + "\n", encoding="utf-8"
        )
        print(path.name)
    (HERE / "tilings.svg").write_text(diagram(), encoding="utf-8")
