"""Draws absolutesubs/icon.ico: a line of subtitles under its gold rule. Every size is drawn by itself, with everything
on whole pixels: shrunk from a large one, the small ones are a blur."""
import os

from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
TOP, BOTTOM, GOLD, WHITE = (74, 86, 140), (31, 35, 58), (240, 190, 70, 255), (250, 246, 240, 255)
# size: (margin, the rule's first row and its height, half the diamond, height of the text's rows, where each begins,
#        and half its width)
BY_HAND = {16: (0, 5, 1, 2, 2, (8, 5), (11, 3)),
           20: (1, 6, 1, 2, 2, (10, 6), (13, 4)),
           24: (1, 7, 1, 3, 2, (12, 7), (16, 5)),
           30: (1, 9, 2, 4, 3, (15, 9), (21, 6)),
           32: (1, 10, 2, 4, 3, (16, 10), (22, 7)),
           36: (1, 11, 2, 5, 3, (19, 11), (25, 7)),
           40: (1, 13, 2, 5, 3, (21, 12), (27, 8)),
           48: (2, 15, 2, 6, 4, (25, 14), (33, 10))}


def shape_of(size):
    if size in BY_HAND:
        return BY_HAND[size]
    u = size / 32
    return (round(u), round(10.5 * u), 2 * round(0.6 * u), round(3.6 * u), 2 * round(1.25 * u),
            (round(17 * u), round(9.5 * u)), (round(22.5 * u), round(6.5 * u)))


def draw(size):
    margin, rule, thick, half, height, *rows = shape_of(size)
    S, c = 8, size // 2                              # (the middle is between two pixels)
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    back = Image.new("RGBA", (1, size))
    for y in range(size):
        t = y / size
        back.putpixel((0, y), tuple(int(a + (b - a) * t) for a, b in zip(TOP, BOTTOM)) + (255,))
    corner = Image.new("L", (size * S, size * S), 0)
    m = margin * S
    ImageDraw.Draw(corner).rounded_rectangle([m, m, size * S - m - 1, size * S - m - 1], size * S * 0.21, fill=255)
    im.paste(back.resize((size, size)), mask=corner.resize((size, size), Image.BOX))
    d = ImageDraw.Draw(im)
    w = rows[0][1] + (1 if size > 20 else 0)
    d.rectangle([c - w, rule, c + w - 1, rule + thick - 1], fill=GOLD)
    for k in range(half):                            # the diamond, row by row
        up, low = rule + thick // 2 - (0 if thick % 2 else 1) - k, rule + thick // 2 + k
        for y in (up, low):
            d.rectangle([c - half + k, y, c + half - k - 1, y], fill=GOLD)
    for y, w in rows:
        if height < 3:
            d.rectangle([c - w, y, c + w - 1, y + height - 1], fill=WHITE)
        else:                                        # with round ends
            bar = Image.new("L", (2 * w * S, height * S), 0)
            ImageDraw.Draw(bar).rounded_rectangle([0, 0, 2 * w * S - 1, height * S - 1], height * S / 2, fill=255)
            im.paste(WHITE, (c - w, y), bar.resize((2 * w, height), Image.BOX))
    return im


if __name__ == "__main__":
    sizes = (256, 128, 64, 48, 40, 36, 32, 30, 24, 20, 16)       # (the taskbar: 24, at 125 % 30, at 150 % 36)
    images = [draw(s) for s in sizes]
    images[0].save(os.path.join(HERE, "..", "absolutesubs", "icon.ico"), format="ICO", sizes=[(s, s) for s in sizes],
                   append_images=images[1:])
