"""Original faceted gems for the web page, drawn as inline SVG (no image files).

Each stone has its own cut: hexagonal crystal (mind), octahedron (power), emerald cut (time),
round brilliant (space), shield cut (reality) and trillion (soul). Facets are shaded from one
light source at the top left, then a highlight, an inner glow, a rim light and a moving glint are added."""
import math

LIGHT = math.radians(-135)  # light comes from the top left


def tint(colour, t):
    """Mix a #RRGGBB colour towards white (t > 0) or black (t < 0)."""
    rgb = [int(colour[i:i + 2], 16) for i in (1, 3, 5)]
    target = 255 if t > 0 else 0
    return "#" + "".join(f"{round(c + (target - c) * abs(t)):02x}" for c in rgb)


def shade(points, centre=(50, 50), strength=.45):
    """How lit a facet is, from the direction its middle faces."""
    x = sum(p[0] for p in points) / len(points) - centre[0]
    y = sum(p[1] for p in points) / len(points) - centre[1]
    if not x and not y:
        return .05
    return strength * math.cos(math.atan2(y, x) - LIGHT) - .05


def ring(outer, inner):
    """Facets between an outer outline and an inner table with the same number of corners, plus the table."""
    n = len(outer)
    facets = [[outer[i], outer[(i + 1) % n], inner[(i + 1) % n], inner[i]] for i in range(n)]
    return [(f, shade(f)) for f in facets] + [(inner, .12)]


def scaled(points, k, centre=(50, 50)):
    return [(centre[0] + (x - centre[0]) * k, centre[1] + (y - centre[1]) * k) for x, y in points]


def polygon(n, radius, turn=0, centre=(50, 50)):
    return [(centre[0] + radius * math.cos(math.radians(turn + i * 360 / n)),
             centre[1] + radius * math.sin(math.radians(turn + i * 360 / n))) for i in range(n)]


def brilliant():
    outer, inner = polygon(8, 46, -90), polygon(8, 26, -67.5)
    facets = []
    for i in range(8):
        for f in ([outer[i], inner[i], outer[(i + 1) % 8]], [inner[i - 1], outer[i], inner[i]]):
            facets.append((f, shade(f)))
    return outer, facets + [(inner, .15)]


def cuts():
    """stone -> (outline, [(facet points, shade)])"""
    hexa = [(50, 4), (73, 22), (73, 76), (50, 96), (27, 76), (27, 22)]
    mid_top, mid_bottom = (50, 30), (50, 84)
    mind = [([hexa[0], hexa[5], mid_top], .42), ([hexa[0], hexa[1], mid_top], .12),
            ([hexa[5], mid_top, mid_bottom, hexa[4]], 0), ([hexa[1], mid_top, mid_bottom, hexa[2]], -.3),
            ([hexa[4], mid_bottom, hexa[3]], -.22), ([hexa[2], mid_bottom, hexa[3]], -.48)]
    octa, c = [(50, 4), (90, 50), (50, 96), (10, 50)], (45, 52)
    power = [([octa[0], octa[3], c], .38), ([octa[0], octa[1], c], .02),
             ([octa[3], octa[2], c], -.2), ([octa[1], octa[2], c], -.45)]
    emerald = [(31, 10), (69, 10), (88, 29), (88, 71), (69, 90), (31, 90), (12, 71), (12, 29)]
    shield = [(50, 6), (89, 30), (77, 90), (23, 90), (11, 30)]
    trillion = [(50, 8), (93, 86), (7, 86)]
    space_outline, space = brilliant()
    return {
        "mind": (hexa, mind),
        "power": (octa, power),
        "time": (emerald, ring(emerald, scaled(emerald, .55))),
        "space": (space_outline, space),
        "reality": (shield, ring(shield, scaled(shield, .5, (50, 52)))),
        "soul": (trillion, ring(trillion, scaled(trillion, .45, (50, 60)))),
    }


CUTS = cuts()


def pts(points):
    return " ".join(f"{x:.1f},{y:.1f}" for x, y in points)


def gem_svg(stone, colour):
    """One gem as a single-line SVG (a blank line would end Streamlit's HTML block)."""
    outline, facets = CUTS[stone]
    g = f"g-{stone}"
    top = min(outline, key=lambda p: (p[1], p[0]))
    spark = (top[0] - 8, top[1] + 16)
    parts = [
        f'<svg class="ia-gem" viewBox="-6 -6 112 112" aria-hidden="true"><defs>',
        f'<radialGradient id="{g}-halo"><stop offset="0" stop-color="{colour}" stop-opacity=".7"/>'
        f'<stop offset="1" stop-color="{colour}" stop-opacity="0"/></radialGradient>',
        f'<radialGradient id="{g}-core" cx=".42" cy=".38" r=".6"><stop offset="0" stop-color="{tint(colour, .75)}" '
        f'stop-opacity=".55"/><stop offset="1" stop-color="{tint(colour, .2)}" stop-opacity="0"/></radialGradient>',
        f'<linearGradient id="{g}-glint" x1="0" x2="1"><stop offset="0" stop-color="#fff" stop-opacity="0"/>'
        f'<stop offset=".5" stop-color="#fff" stop-opacity=".75"/><stop offset="1" stop-color="#fff" stop-opacity="0"/>'
        f'</linearGradient><clipPath id="{g}-clip"><polygon points="{pts(outline)}"/></clipPath></defs>',
        f'<circle class="ia-halo" cx="50" cy="50" r="56" fill="url(#{g}-halo)"/>',
        f'<g class="ia-cut"><polygon points="{pts(outline)}" fill="{tint(colour, -.35)}"/>',
    ]
    edge = tint(colour, .45)
    parts += [f'<polygon points="{pts(f)}" fill="{tint(colour, s)}" stroke="{edge}" stroke-opacity=".45" '
              f'stroke-width=".6" stroke-linejoin="round"/>' for f, s in facets]
    parts += [
        f'<g clip-path="url(#{g}-clip)"><rect x="0" y="0" width="100" height="100" fill="url(#{g}-core)"/>',
        f'<g class="ia-glint"><rect x="-70" y="-20" width="26" height="140" fill="url(#{g}-glint)" '
        f'transform="skewX(-18)"/></g></g>',
        f'<polygon points="{pts(outline)}" fill="none" stroke="#fff" stroke-opacity=".35" stroke-width="1.2" '
        f'stroke-linejoin="round"/>',
        f'<path class="ia-spark" d="M{spark[0]:.1f} {spark[1] - 6:.1f}l1.6 4.4 4.4 1.6-4.4 1.6-1.6 4.4-1.6-4.4'
        f'-4.4-1.6 4.4-1.6z" fill="#fff" fill-opacity=".9"/></g></svg>',
    ]
    return "".join(parts)
