"""Render the last year of GitHub contributions as a plasma torus.

Every day is one loop around the tube. More contributions make the loop wider
and hotter. Time runs clockwise from the back of the ring to today, front right.

    GITHUB_TOKEN=... python scripts/plasma.py robertpierson dist
    python scripts/plasma.py --data calendar.json dist
"""
import json
import os
import sys
import urllib.request
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from functools import partial

import numpy as np
from PIL import Image, ImageDraw, ImageFont

W, H = 1440, 640
FRAMES, FRAME_MS = 96, 42
TAU = 2 * np.pi
FONT = os.path.join(os.path.dirname(__file__), "..", "assets", "Archivo-Wide.ttf")

# How fast each channel saturates: blue first, then green, red last. Quiet days
# stay board blue and busy ones burn through to white.
HEAT = np.array([0.34, 0.74, 1.12])
PAGE_DARK = np.array([13, 17, 23]) / 255  # GitHub's dark page, so there is no visible box
PANEL = np.array([11, 20, 29]) / 255  # used on the light page, with rounded corners

QUERY = """query($login:String!){user(login:$login){contributionsCollection{
contributionCalendar{totalContributions weeks{contributionDays{contributionCount}}}}}}"""


def fetch(login):
    request = urllib.request.Request(
        "https://api.github.com/graphql",
        json.dumps({"query": QUERY, "variables": {"login": login}}).encode(),
        {"Authorization": f"bearer {os.environ['GITHUB_TOKEN']}"},
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def parse(payload):
    calendar = payload["data"]["user"]["contributionsCollection"]["contributionCalendar"]
    days = [d["contributionCount"] for w in calendar["weeks"] for d in w["contributionDays"]]
    return np.array(days, float), calendar["totalContributions"]


def heat_levels(days):
    """0..1 on a log scale, so one huge day does not flatten the rest."""
    return np.log1p(days) / np.log1p(max(days.max(), 1))


def project(u, v, r):
    """Torus point (angle around ring, angle around tube, tube radius) to screen."""
    ring, tilt, distance, focal = 5.35, 0.44, 21.0, 1860
    x = (ring + r * np.cos(v)) * np.cos(u)
    z = (ring + r * np.cos(v)) * np.sin(u)
    y = r * np.sin(v)
    down = z * np.sin(tilt) - y * np.cos(tilt)
    near = z * np.cos(tilt) + y * np.sin(tilt)
    scale = focal / (distance - near)
    return W / 2 + x * scale, H * 0.405 + down * scale, (scale * distance / focal) ** 1.6


def splat(canvas, x, y, light):
    """Add points to the canvas, sharing each one between its four pixels."""
    x0, y0 = np.floor(x).astype(int), np.floor(y).astype(int)
    fx, fy = x - x0, y - y0
    for dx, dy, part in ((0, 0, (1 - fx) * (1 - fy)), (1, 0, fx * (1 - fy)),
                         (0, 1, (1 - fx) * fy), (1, 1, fx * fy)):
        px, py = x0 + dx, y0 + dy
        ok = (px >= 0) & (px < W) & (py >= 0) & (py < H)
        canvas += np.bincount(py[ok] * W + px[ok], (light * part)[ok], W * H)


def bloom_filter():
    """Sum of three blurs, as one multiply in frequency space."""
    fy, fx = np.fft.fftfreq(2 * H)[:, None], np.fft.rfftfreq(2 * W)[None]
    f2 = fx ** 2 + fy ** 2
    blur = lambda sigma: np.exp(-2 * np.pi ** 2 * sigma ** 2 * f2)
    return 0.62 * blur(0.7) + 0.75 * blur(5) + 0.85 * blur(20) + 0.7 * blur(62)


def frame(days, i):
    """Light energy for frame i. Frames are independent, so they can render in parallel."""
    t = TAU * i / FRAMES  # every use below is a whole number of cycles, so the loop is seamless
    n = len(days)
    level = heat_levels(days)
    window = np.hanning(15)[1:-1]
    smooth = np.convolve(np.pad(level, 6, mode="edge"), window / window.sum(), "valid")
    # Leave a small gap between a year ago and today.
    start, span = -0.10 * np.pi, -(TAU - 0.09)
    canvas = np.zeros(W * H)

    # One loop around the tube per day.
    day = np.arange(n)[:, None]
    along = day / n * TAU
    v = np.linspace(0, TAU, 460, endpoint=False)[None]
    heat = level[:, None]
    pulse = np.exp(5 * (np.cos(3 * along - t) - 1))
    ripple = 0.72 + 0.28 * np.sin(2 * v + 9 * along - 2 * t)
    radius = 0.26 + heat ** 1.5 * (0.98 + 0.08 * np.sin(5 * along - 2 * t) + 0.14 * pulse)
    x, y, depth = project(start + span * (day + 0.5) / n, v, radius)
    light = (0.05 + 1.9 * heat ** 3 * ripple * (0.6 + 1.5 * pulse)) * depth
    splat(canvas, x.ravel(), y.ravel(), light.ravel())

    # Field lines that wind along the tube.
    p, k = np.meshgrid(np.linspace(0, 1, 2600), np.arange(26), indexing="ij")
    heat = np.interp(p * n - 0.5, np.arange(n), smooth)
    turn = p * TAU
    pulse = np.exp(5 * (np.cos(3 * turn - t) - 1))
    twist = k / 26 * TAU + 5 * turn - t + 0.35 * np.sin(4 * turn - 2 * t + k)
    radius = 0.24 + heat * (0.80 + 0.10 * np.sin(7 * turn + 3 * k - 2 * t) + 0.16 * pulse)
    x, y, depth = project(start + span * p, twist, radius)
    flow = np.exp(3 * (np.cos(4 * turn + 2.4 * k - 3 * t) - 1))
    light = (0.20 + heat ** 1.6 * (1.0 + 7.5 * flow)) * (0.55 + pulse) * depth
    splat(canvas, x.ravel(), y.ravel(), light.ravel())

    # Padded to twice the size so the glow does not wrap around the edges.
    size = (2 * H, 2 * W)
    glow = np.fft.irfft2(np.fft.rfft2(canvas.reshape(H, W), size) * bloom_filter(), size)
    return glow[:H, :W].clip(0)


def lettering(total):
    """Coverage mask (0..1) for the name and the total."""
    mask = Image.new("L", (W * 2, H * 2))
    draw = ImageDraw.Draw(mask)
    draw.text((W, H * 0.735), "Robert Pierson", 255, ImageFont.truetype(FONT, 150), "mm")
    draw.text((W, H * 0.735 + 120), f"{total:,} contributions in a year", 200, ImageFont.truetype(FONT, 50), "mm")
    return np.asarray(mask.resize((W, H), Image.LANCZOS), float) / 255


def feather():
    """Fades the glow out before the image edge, so the picture has no visible box."""
    ramp = lambda size, edge: np.clip(np.minimum(np.arange(size), np.arange(size)[::-1]) / edge, 0, 1)
    smooth = lambda a: a * a * (3 - 2 * a)
    return smooth(ramp(H, 44))[:, None] * smooth(ramp(W, 90))[None]


def rounded_corners():
    mask = Image.new("L", (W * 2, H * 2))
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, W * 2 - 1, H * 2 - 1), 48, 255)
    return mask.resize((W, H), Image.LANCZOS)


def main(source, out):
    payload = json.load(open(source[1], encoding="utf-8")) if source[0] == "file" else fetch(source[1])
    days, total = parse(payload)
    os.makedirs(out, exist_ok=True)
    text = lettering(total)[..., None]
    corners = rounded_corners()
    edge = feather()
    ink = np.array([232, 243, 250]) / 255
    dark, light = [], []
    only = os.environ.get("PLASMA_STILL")  # render a single frame while tuning the look
    wanted = [int(only)] if only else range(FRAMES)
    with ProcessPoolExecutor(1 if only else max(1, (os.cpu_count() or 2) // 2)) as pool:
        energies = list(pool.map(partial(frame, days), wanted))
    for energy in energies:
        glow = 1 - np.exp(-(energy * edge)[..., None] * HEAT)
        for page, target in ((PAGE_DARK, dark), (PANEL, light)):
            rgb = page + (1 - page) * glow
            rgb = rgb * (1 - text) + ink * text
            target.append(Image.fromarray((rgb.clip(0, 1) * 255 + 0.5).astype("uint8")))
    for picture in light:
        picture.putalpha(corners)

    def save(name, pictures):
        pictures[len(pictures) // 3].save(f"{out}/plasma-{name}-still.webp", quality=88, method=6)
        if not only:
            pictures[0].save(f"{out}/plasma-{name}.webp", save_all=True, append_images=pictures[1:],
                             duration=FRAME_MS, loop=0, quality=82, method=4)

    with ThreadPoolExecutor(2) as pool:
        list(pool.map(save, ("dark", "light"), (dark, light)))


def check():
    level = heat_levels(np.array([0, 1, 10, 1000.0]))
    assert level[0] == 0 and level[-1] == 1 and (np.diff(level) > 0).all()
    assert (heat_levels(np.zeros(3)) == 0).all()


if __name__ == "__main__":
    check()
    args = sys.argv[1:]
    if args[0] == "--data":
        main(("file", args[1]), args[2])
    else:
        main(("login", args[0]), args[1])
