#!/usr/bin/env python3
"""game-studio board: put captures side by side for review without scaling a pixel.

    board.py OUT.png [--box x0,y0,x1,y1] [--max 1568] label=image.png ...

Each image, cropped to --box when given, is pasted at its own size under its label. Tiles wrap into
rows, and a new sheet (OUT_2.png, ...) starts when the next row would not fit, so no sheet is larger
than --max on either side: a larger picture is shrunk when an agent opens it, and a judgement made on
a shrunk picture is a judgement of the blur. A tile that cannot fit is refused; crop it with --box.
Needs Pillow.
"""
import argparse
import sys
from pathlib import Path

LABEL = 14  # height of the label strip above a tile


def sheets(tiles, limit):
    """Rows of (label, image) packed into sheets no larger than limit: a list of sheets, each a list of rows."""
    out, rows, row, width, height = [], [], [], 0, 0
    for label, im in tiles:
        if row and width + im.width > limit:
            rows, row, width, height = rows + [row], [], 0, height + max(t[1].height for t in row) + LABEL
        if rows and height + im.height + LABEL > limit:
            out, rows, height = out + [rows], [], 0
        row, width = row + [(label, im)], width + im.width
    return out + [rows + [row]]


def main():
    from cli import Parser
    ap = Parser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out")
    ap.add_argument("--box", help="x0,y0,x1,y1: the same crop of every image")
    ap.add_argument("--max", type=int, default=1568, help="largest side of a sheet (the size every reviewer model sees unshrunk)")
    ap.add_argument("tiles", nargs="+", metavar="label=image")
    a = ap.parse_args()
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        sys.exit("board: needs Pillow (pip install pillow)")
    try:
        box = a.box and tuple(int(v) for v in a.box.split(","))
    except ValueError:
        ap.error("Pass four integers, for example --box 0,0,512,512")
    if box and (len(box) != 4 or min(box) < 0 or box[0] >= box[2] or box[1] >= box[3]):
        ap.error("Use --box left,top,right,bottom with increasing nonnegative coordinates")
    tiles = []
    for t in a.tiles:
        label, _, path = t.rpartition("=")
        if not path:
            ap.error("Supply each tile as label=image.png")
        im = Image.open(path).convert("RGB")
        note = "%s  %dx%d" % (label or Path(path).stem, im.width, im.height)
        if box:
            im, note = im.crop(box), note + "  crop %s" % a.box
        if im.width > a.max or im.height + LABEL > a.max:
            sys.exit("board: %s is %dx%d, over --max %d: crop it with --box (a scaled tile is not evidence)" % (path, im.width, im.height, a.max))
        tiles.append((note + "  1:1", im))
    out = Path(a.out)
    for n, rows in enumerate(sheets(tiles, a.max), 1):
        size = (max(sum(t[1].width for t in r) for r in rows), sum(max(t[1].height for t in r) + LABEL for r in rows))
        sheet, y = Image.new("RGB", size, (24, 24, 28)), 0
        for r in rows:
            x = 0
            for label, im in r:
                ImageDraw.Draw(sheet).text((x + 2, y + 1), label, fill=(235, 235, 235))
                sheet.paste(im, (x, y + LABEL))
                x += im.width
            y += max(t[1].height for t in r) + LABEL
        path = out if n == 1 else out.with_name("%s_%d%s" % (out.stem, n, out.suffix))
        sheet.save(path)
        print("%s  %dx%d  %d tile(s), 1:1" % (path, *size, sum(len(r) for r in rows)))


if __name__ == "__main__":
    from cli import run
    sys.exit(run(main))
