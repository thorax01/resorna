"""Ritar ikonen resorna.ico (en jordglob med en flygrutt och ett flygplan).
Kör: python scripts/ikoner.py
"""
import math
import os

from PIL import Image, ImageDraw

ROT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
S = 1024  # ritas stort och skalas ner

BAKGRUND = (13, 107, 98)      # samma gröna som på sidan
HAV = (37, 125, 224)
LAND = (122, 196, 120)
LINJE = (210, 230, 250)
VIT = (255, 255, 255)


def rita():
    bild = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(bild)
    d.rounded_rectangle([0, 0, S - 1, S - 1], radius=200, fill=BAKGRUND)

    # Jordglob
    cx, cy, r = 470, 560, 330
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=HAV)
    # Landmassor: några mjuka fläckar, klippta mot globen
    landlager = Image.new("L", (S, S), 0)
    ld = ImageDraw.Draw(landlager)
    for x, y, rx, ry in [(360, 420, 150, 110), (300, 560, 90, 140), (590, 500, 130, 90),
                         (560, 700, 110, 120), (700, 640, 60, 80)]:
        ld.ellipse([x - rx, y - ry, x + rx, y + ry], fill=255)
    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).ellipse([cx - r + 6, cy - r + 6, cx + r - 6, cy + r - 6], fill=255)
    from PIL import ImageChops
    landlager = ImageChops.multiply(landlager, mask)
    bild.paste(Image.new("RGBA", (S, S), LAND), (0, 0), landlager)
    # Meridianer och breddgrader
    for k in (0.45, 0.85):
        d.ellipse([cx - r * k, cy - r, cx + r * k, cy + r], outline=LINJE, width=10)
    d.line([(cx, cy - r), (cx, cy + r)], fill=LINJE, width=10)
    for k in (-0.5, 0, 0.5):
        y = cy + r * k
        half = math.sqrt(r * r - (r * k) ** 2)
        d.line([(cx - half, y), (cx + half, y)], fill=LINJE, width=10)
    d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=VIT, width=16)

    # Streckad flygrutt i en båge över globen
    punkter = []
    for i in range(0, 101):
        t = i / 100
        x = 150 + t * 700
        y = 330 - math.sin(t * math.pi) * 190 + t * 40
        punkter.append((x, y))
    for i in range(0, 92, 6):
        d.line(punkter[i:i + 4], fill=VIT, width=16)

    # Flygplan i slutet av rutten
    px, py = punkter[-1][0] + 20, punkter[-1][1] - 30
    vinkel = math.radians(-35)

    def rot(x, y):
        return (px + x * math.cos(vinkel) - y * math.sin(vinkel),
                py + x * math.sin(vinkel) + y * math.cos(vinkel))
    kropp = [(-90, -14), (70, -14), (100, 0), (70, 14), (-90, 14)]
    vinge = [(-10, -12), (30, -12), (-20, -110), (-45, -110)]
    vinge2 = [(x, -y) for x, y in vinge]
    stjart = [(-90, -10), (-70, -10), (-90, -55), (-105, -55)]
    stjart2 = [(x, -y) for x, y in stjart]
    for form in (vinge, vinge2, stjart, stjart2, kropp):
        d.polygon([rot(x, y) for x, y in form], fill=VIT)
    return bild


def main():
    stor = rita()
    ut = os.path.join(ROT, "resorna.ico")
    stor.save(ut, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    stor.resize((256, 256), Image.LANCZOS).save(os.path.join(ROT, "ikon.png"))
    print("Sparade", ut)


if __name__ == "__main__":
    main()
