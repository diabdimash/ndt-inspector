"""Draw the app icon (an A-scan echo on a teal-to-navy gradient) into assets/:
icon.ico (exe, installer, window), icon.svg and icon-small.svg (browser tab,
sidebar) and icon.png (reports).

The echo line is drawn heavier at small sizes (title bar, taskbar) so it
stays readable there.

    python tools/make_icon.py
"""

from pathlib import Path

from PIL import Image, ImageChops, ImageDraw

ASSETS = Path(__file__).resolve().parent.parent / "assets"
TOP, BOTTOM = "#0E7490", "#1E1B4B"            # gradient, top-left to bottom-right
# The echo in a 64-unit square: baseline, front-wall echo, back-wall echo
ECHO = [(10, 38), (22, 38), (27, 18), (33, 46), (38, 30), (41, 38), (54, 38)]


def _stroke(px: int) -> float:
    """Line width in 64-units: heavier when the icon is small."""
    return 6.5 if px <= 24 else 5.6 if px <= 40 else 4.8


def _rgb(hex_colour: str) -> tuple[int, int, int]:
    return tuple(int(hex_colour[i:i + 2], 16) for i in (1, 3, 5))  # type: ignore[return-value]


def draw(px: int) -> Image.Image:
    n = 16 * px                                    # supersampled, then reduced
    k = n / 64
    vertical = Image.linear_gradient("L").resize((n, n))
    mask = ImageChops.add(vertical, vertical.transpose(Image.Transpose.ROTATE_90), scale=2)
    img = Image.composite(Image.new("RGB", (n, n), _rgb(BOTTOM)), Image.new("RGB", (n, n), _rgb(TOP)), mask)
    alpha = Image.new("L", (n, n), 0)
    ImageDraw.Draw(alpha).rounded_rectangle((0, 0, n - 1, n - 1), radius=14 * k, fill=255)
    img.putalpha(alpha)
    d = ImageDraw.Draw(img)
    w = _stroke(px) * k
    pts = [(x * k, y * k) for x, y in ECHO]
    d.line(pts, fill="white", width=round(w), joint="curve")
    for x, y in (pts[0], pts[-1]):                 # round line ends
        d.ellipse((x - w / 2, y - w / 2, x + w / 2, y + w / 2), fill="white")
    return img.resize((px, px), Image.Resampling.LANCZOS)


def svg(stroke: float) -> str:
    path = "M" + " L".join(f"{x} {y}" for x, y in ECHO)
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">'
            '<defs><linearGradient id="ndt-icon" x1="0" y1="0" x2="1" y2="1">'
            f'<stop offset="0" stop-color="{TOP}"/><stop offset="1" stop-color="{BOTTOM}"/></linearGradient></defs>'
            '<rect width="64" height="64" rx="14" fill="url(#ndt-icon)"/>'
            f'<path d="{path}" fill="none" stroke="#fff" stroke-width="{stroke}" stroke-linecap="round" '
            'stroke-linejoin="round"/></svg>\n')


def main() -> None:
    sizes = [16, 20, 24, 32, 40, 48, 64, 128, 256]
    images = [draw(s) for s in sizes]
    images[-1].save(ASSETS / "icon.ico", sizes=[(s, s) for s in sizes], append_images=images[:-1])
    images[-1].save(ASSETS / "icon.png")
    (ASSETS / "icon.svg").write_text(svg(4.8), encoding="utf-8")
    (ASSETS / "icon-small.svg").write_text(svg(6.0), encoding="utf-8")
    print("assets/icon.ico, icon.png, icon.svg, icon-small.svg")


if __name__ == "__main__":
    main()
