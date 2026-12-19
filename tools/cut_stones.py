"""Cut six gems out of assets/private/stones.png into transparent PNGs (mind.png, soul.png, ...).
Run once:  python tools/cut_stones.py
The photo should show six gems on a plain white, black or transparent background. Gems are found as colour blobs
and named by hue: yellow=mind, orange=soul, purple=power, blue=space, red=reality, green=time."""
import colorsys
import itertools
import sys
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter

FOLDER = Path(__file__).resolve().parent.parent / "assets" / "private"
HUES = {"reality": 0, "soul": 28, "mind": 50, "time": 140, "space": 210, "power": 280}  # degrees
SIZE = 256  # longest side of each saved gem: enough for the page's rings on a sharp screen


def gem_mask(img):
    """L image: 255 where the pixel is a gem, 0 where it is background, with a soft edge.
    The background colour (white or black) is read from the four corners."""
    r, g, b, a = img.split()
    corners = [img.getpixel(xy) for xy in ((0, 0), (img.width - 1, 0), (0, img.height - 1), (img.width - 1, img.height - 1))]
    opaque = [c for c in corners if c[3]]  # transparent corners count as white
    if opaque and sum(sum(c[:3]) for c in opaque) / len(opaque) < 3 * 128:  # dark background
        distance = ImageChops.lighter(r, ImageChops.lighter(g, b))  # brightest channel: 0 = pure black
        lo, hi = 28, 75
    else:
        distance = ImageChops.invert(ImageChops.darker(r, ImageChops.darker(g, b)))  # 0 = pure white
        lo, hi = 14, 60
    soft = distance.point(lambda v: 0 if v < lo else 255 if v > hi else (v - lo) * 255 // (hi - lo))
    return ImageChops.multiply(soft, a)


def solid(mask):
    """Fill the dark spots inside a gem (background that does not touch the edge of the crop), soft edge."""
    binary = mask.point(lambda v: 255 if v >= 128 else 0)
    ImageDraw.floodfill(binary, (0, 0), 100)  # the crop has a margin, so its corner is background
    filled = binary.point(lambda v: 0 if v == 100 else 255)
    return ImageChops.lighter(mask, filled.filter(ImageFilter.GaussianBlur(1.5)))


def blobs(mask, min_share=0.002):
    """Bounding boxes (in mask pixels) of the connected areas of a small mask, largest first."""
    w, h = mask.size
    px = mask.load()
    seen = bytearray(w * h)
    found = []
    for start in range(w * h):
        if seen[start] or px[start % w, start // w] < 128:
            continue
        stack, box, count = [start], [w, h, 0, 0], 0
        seen[start] = 1
        while stack:
            i = stack.pop()
            x, y = i % w, i // w
            count += 1
            box = [min(box[0], x), min(box[1], y), max(box[2], x), max(box[3], y)]
            for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                j = ny * w + nx
                if 0 <= nx < w and 0 <= ny < h and not seen[j] and px[nx, ny] >= 128:
                    seen[j] = 1
                    stack.append(j)
        if count >= min_share * w * h:
            found.append((count, box))
    return [box for _, box in sorted(found, reverse=True)]


def mean_hue(img, mask):
    """Average hue in degrees of the strongly coloured gem pixels (circular mean)."""
    import math
    sx = sy = 0.0
    for (r, g, b, _), m in zip(img.get_flattened_data(), mask.get_flattened_data()):
        if m < 200:
            continue
        h, s, v = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
        if s > 0.25 and v > 0.2:
            sx += math.cos(h * 2 * math.pi) * s
            sy += math.sin(h * 2 * math.pi) * s
    return math.degrees(math.atan2(sy, sx)) % 360


def cut(source=None, out=None):
    source, out = Path(source or FOLDER / "stones.png"), Path(out or FOLDER)
    img = Image.open(source).convert("RGBA")
    mask = gem_mask(img)
    scale = max(1, max(img.size) // 300)  # find blobs on a small copy: fast in pure Python
    small = mask.resize((img.width // scale, img.height // scale)).filter(ImageFilter.MaxFilter(3))
    boxes = blobs(small)[:6]
    if len(boxes) < 6:
        raise SystemExit(f"Found {len(boxes)} gems, need 6. Use a photo with six separate gems on a plain background.")
    gems = []
    for x0, y0, x1, y1 in boxes:
        pad = 3
        box = (max(0, (x0 - pad) * scale), max(0, (y0 - pad) * scale),
               min(img.width, (x1 + pad + 1) * scale), min(img.height, (y1 + pad + 1) * scale))
        piece, piece_mask = img.crop(box), solid(mask.crop(box))
        gems.append((mean_hue(piece, piece_mask), piece, piece_mask))
    def gap(h, t):
        return min(abs(h - t), 360 - abs(h - t))
    # the best one-to-one match of gems to stones (720 options), so close colours like yellow and orange
    # are decided together rather than first come, first served
    order = min(itertools.permutations(range(6)), key=lambda o: sum(gap(gems[n][0], t) for n, t in zip(o, HUES.values())))
    named = dict(zip(HUES, order))
    out.mkdir(parents=True, exist_ok=True)
    for stone, n in named.items():
        _, piece, piece_mask = gems[n]
        piece.putalpha(piece_mask)
        piece.thumbnail((SIZE, SIZE), Image.LANCZOS)
        piece.save(out / f"{stone}.png", optimize=True)
        print(f"{stone}: saved {out / (stone + '.png')} (hue {gems[n][0]:.0f})")
    return named


if __name__ == "__main__":
    cut(*sys.argv[1:3])
