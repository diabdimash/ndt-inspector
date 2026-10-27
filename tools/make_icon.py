"""Draw the app icon (a thickness map, one cell below the threshold) into
assets/: icon.ico (exe, installer, window), icon.svg and icon-small.svg
(browser tab, sidebar) and icon.png (reports).

Up to 48 px (title bar, taskbar, Start menu, desktop) the icon is a 3 x 3 grid
of larger, near-white cells so it stays readable; above that, 4 x 4.

    python tools/make_icon.py
"""

from pathlib import Path

from PIL import Image, ImageDraw

ASSETS = Path(__file__).resolve().parent.parent / "assets"
BLUE, CORAL, WHITE = (25, 97, 237), (255, 122, 102), (255, 255, 255)

# (cell origin, cell size, gap) in a 64-unit square, and each cell's opacity;
# None marks the coral cell
LARGE = (9, 10, 2, [1, .78, .55, 1, .78, 1, None, .55, 1, .55, 1, .78, .78, 1, .78, 1])
SMALL = (7, 14, 4, [1, .85, 1, .85, None, 1, 1, .85, 1])


def _cells(layout):
    origin, size, gap, shades = layout
    n = round(len(shades) ** .5)
    for i, shade in enumerate(shades):
        x, y = origin + (i % n) * (size + gap), origin + (i // n) * (size + gap)
        yield x, y, size, shade


# Small sizes are drawn on whole pixels (a soft gap would blur the grid):
# px -> (cell, gap) in pixels; the grid is centred
PIXEL_GRID = {16: (4, 1), 20: (4, 2), 24: (6, 1), 32: (8, 2), 40: (10, 2), 48: (12, 3)}


def _fill(shade):
    if shade is None:
        return (*CORAL, 255)
    # white at this opacity over the blue
    return (*(round(w * shade + b * (1 - shade)) for w, b in zip(WHITE, BLUE, strict=True)), 255)


def draw(px: int) -> Image.Image:
    k = 16 * px / 64                                  # supersampled, then reduced
    big = Image.new("RGBA", (16 * px, 16 * px), (0, 0, 0, 0))
    d = ImageDraw.Draw(big)
    d.rounded_rectangle((0, 0, 16 * px - 1, 16 * px - 1), radius=14 * k, fill=BLUE)
    if px not in PIXEL_GRID:
        for x, y, size, shade in _cells(LARGE):
            d.rounded_rectangle((x * k, y * k, (x + size) * k, (y + size) * k), radius=2.5 * k, fill=_fill(shade))
        return big.resize((px, px), Image.Resampling.LANCZOS)
    img = big.resize((px, px), Image.Resampling.LANCZOS)  # smooth corners, then crisp cells
    cell, gap = PIXEL_GRID[px]
    margin = (px - 3 * cell - 2 * gap) // 2
    d = ImageDraw.Draw(img)
    for i, shade in enumerate(SMALL[3]):
        x, y = margin + (i % 3) * (cell + gap), margin + (i // 3) * (cell + gap)
        # cells under 6 px stay square: rounding would turn them into crosses
        d.rounded_rectangle((x, y, x + cell - 1, y + cell - 1), radius=round(cell * .2) if cell >= 6 else 0,
                            fill=_fill(shade))
    return img


def svg(layout) -> str:
    rects = []
    for x, y, size, shade in _cells(layout):
        fill = "#FF7A66" if shade is None else "#FFFFFF"
        opacity = "" if shade in (None, 1) else f' fill-opacity="{shade}"'
        rects.append(f'<rect x="{x:g}" y="{y:g}" width="{size}" height="{size}" '
                     f'rx="{2.5 if layout is LARGE else 3}" fill="{fill}"{opacity}/>')
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">'
            '<rect width="64" height="64" rx="14" fill="#1961ED"/>' + "".join(rects) + "</svg>\n")


def main() -> None:
    sizes = [16, 20, 24, 32, 40, 48, 64, 128, 256]
    images = [draw(s) for s in sizes]
    images[-1].save(ASSETS / "icon.ico", sizes=[(s, s) for s in sizes], append_images=images[:-1])
    images[-1].save(ASSETS / "icon.png")
    (ASSETS / "icon.svg").write_text(svg(LARGE), encoding="utf-8")
    (ASSETS / "icon-small.svg").write_text(svg(SMALL), encoding="utf-8")
    print("assets/icon.ico, icon.png, icon.svg, icon-small.svg")


if __name__ == "__main__":
    main()
