"""Minecraft PvP arka planları (piksel sanat). Çıktı: assets/pvp_*.jpg"""
import random
from PIL import Image, ImageChops, ImageDraw, ImageFilter

LW, LH, K = 400, 225, 4  # düşük çözünürlük tuval, K kat büyütme -> 1600x900
DIAMOND = dict(body=(63, 217, 208), hi=(160, 252, 246), lo=(28, 130, 128), pants=(40, 165, 160), boot=(20, 100, 100), skin=(224, 170, 130), hair=(70, 45, 30), blade=(110, 238, 232), bhi=(225, 255, 252), guard=(92, 66, 44), helm=True)
NETHERITE = dict(body=(86, 76, 88), hi=(140, 124, 146), lo=(34, 28, 38), pants=(58, 50, 62), boot=(26, 22, 30), skin=(198, 150, 115), hair=(30, 24, 24), blade=(160, 130, 190), bhi=(225, 200, 245), guard=(40, 34, 44), helm=True)
GOLD = dict(body=(245, 196, 60), hi=(255, 240, 150), lo=(150, 100, 20), pants=(210, 160, 40), boot=(120, 80, 16), skin=(224, 170, 130), hair=(90, 60, 30), blade=(255, 215, 90), bhi=(255, 250, 200), guard=(92, 66, 44), helm=True)


def grad(d, w, y0, y1, c0, c1):
    for y in range(y0, y1):
        t = (y - y0) / max(1, y1 - y0 - 1)
        d.line([(0, y), (w, y)], fill=tuple(int(c0[i] + (c1[i] - c0[i]) * t) for i in range(3)))


def ridge(d, rnd, base, col, amp, step=10):
    pts, h = [(0, LH)], base
    for x in range(0, LW + step, step):
        h = max(base - amp, min(base + amp, h + rnd.randint(-6, 6)))
        pts.append((x, h))
    d.polygon(pts + [(LW, LH)], fill=col)


def cloud(d, x, y, w, c, sh):
    for i, (dx, dw, dy) in enumerate([(0, w, 0), (6, w - 12, -5), (14, w - 28, -9)]):
        d.rectangle([x + dx, y + dy, x + dx + dw, y + dy + 5], fill=c)
    d.rectangle([x, y + 4, x + w, y + 6], fill=sh)


def tiles(d, rnd, x0, y0, x1, y1, c, n=10, t=8):
    for y in range(y0, y1, t):
        for x in range(x0, x1, t):
            k = rnd.randint(-n, n)
            d.rectangle([x, y, x + t - 1, y + t - 1], fill=tuple(max(0, min(255, v + k)) for v in c))
            d.line([(x, y + t - 1), (x + t - 1, y + t - 1)], fill=tuple(max(0, v - 22) for v in c))


def player(d, ox, oy, face, P, s=2, dy=-1, steps=16):
    f = 1 if face > 0 else -1

    def R(x, y, w, h, c):
        xx = x if f > 0 else 16 - x - w
        d.rectangle([ox + xx * s, oy + y * s, ox + (xx + w) * s - 1, oy + (y + h) * s - 1], fill=c)
    R(5, 20, 4, 12, P["lo"]); R(5, 28, 4, 4, P["boot"]); R(4, 9, 3, 10, P["lo"])
    R(7, 20, 4, 12, P["pants"]); R(7, 20, 4, 1, P["hi"]); R(7, 28, 5, 4, P["boot"])
    R(5, 8, 6, 12, P["body"]); R(5, 8, 6, 2, P["hi"]); R(5, 18, 6, 2, P["lo"]); R(8, 10, 1, 6, P["lo"])
    R(4, 0, 8, 8, P["skin"]); R(4, 0, 8, 3, P["hair"]); R(4, 3, 1, 3, P["hair"])
    if P["helm"]:
        R(4, 0, 8, 4, P["body"]); R(4, 0, 8, 1, P["hi"]); R(4, 3, 8, 1, P["lo"])
    R(9, 4, 2, 1, (255, 255, 255)); R(10, 4, 1, 1, (60, 110, 230)); R(9, 6, 2, 1, (150, 100, 80))
    R(9, 9, 8, 3, P["body"]); R(9, 9, 8, 1, P["hi"]); R(17, 9, 2, 3, P["skin"])
    R(16, 10, 3, 3, P["guard"])
    for i in range(steps):
        R(19 + i, 9 + dy * i, 2, 2, P["blade"]); R(19 + i, 9 + dy * i, 1, 1, P["bhi"])
    return (ox + (19 + steps) * s if f > 0 else ox + (16 - 19 - steps) * s, oy + (9 + dy * steps) * s)


def star(d, x, y, r, c):
    d.rectangle([x - r, y, x + r, y], fill=c); d.rectangle([x, y - r, x, y + r], fill=c)
    for i in range(1, r // 2 + 1):
        for sx, sy in ((1, 1), (1, -1), (-1, 1), (-1, -1)):
            d.point((x + sx * i, y + sy * i), fill=c)
    d.rectangle([x - 1, y - 1, x + 1, y + 1], fill=(255, 255, 255))


def finish(img, glows, name, rnd):
    big = img.resize((LW * K, LH * K), Image.NEAREST).convert("RGBA")
    g = Image.new("RGBA", big.size, (0, 0, 0, 0)); gd = ImageDraw.Draw(g)
    for x, y, r, c, a in glows:
        gd.ellipse([(x - r) * K, (y - r) * K, (x + r) * K, (y + r) * K], fill=c + (int(a * 0.8),))
    big = Image.alpha_composite(big, g.filter(ImageFilter.GaussianBlur(14)))
    bloom = big.convert("RGB").filter(ImageFilter.GaussianBlur(14)).point(lambda v: int(v * 0.30))
    out = ImageChops.screen(big.convert("RGB"), bloom)
    vg = Image.radial_gradient("L").resize(out.size).point(lambda p: int(p * 0.62))
    ov = Image.new("RGBA", out.size, (4, 4, 10, 0)); ov.putalpha(vg)
    Image.alpha_composite(out.convert("RGBA"), ov).convert("RGB").save(f"assets/{name}.jpg", quality=90)


def duel():  # gün batımı düellosu
    rnd = random.Random(7); img = Image.new("RGB", (LW, LH)); d = ImageDraw.Draw(img); glows = []
    grad(d, LW, 0, 95, (30, 18, 70), (170, 70, 120)); grad(d, LW, 95, 175, (170, 70, 120), (255, 175, 90))
    for _ in range(40): d.point((rnd.randint(0, LW), rnd.randint(0, 60)), fill=(255, 240, 255))
    d.rectangle([300, 112, 336, 148], fill=(255, 236, 160)); glows.append((318, 130, 30, (255, 170, 80), 150))
    for x, y, w in [(30, 45, 70), (150, 30, 90), (250, 60, 70), (340, 40, 60)]: cloud(d, x, y, w, (255, 190, 170), (210, 110, 130))
    ridge(d, rnd, 150, (92, 52, 118), 22); ridge(d, rnd, 162, (60, 36, 92), 14)
    d.rectangle([0, 168, LW, LH], fill=(34, 26, 40)); tiles(d, rnd, 40, 168, 360, 200, (96, 88, 104)); tiles(d, rnd, 0, 200, LW, LH, (46, 36, 54))
    for px in (62, 330):
        d.rectangle([px, 118, px + 12, 168], fill=(70, 62, 82)); d.rectangle([px + 2, 118, px + 4, 168], fill=(96, 86, 110))
        d.rectangle([px + 4, 108, px + 7, 118], fill=(255, 210, 90)); d.rectangle([px + 5, 104, px + 6, 108], fill=(255, 250, 200)); glows.append((px + 6, 110, 16, (255, 170, 60), 150))
    t1 = player(d, 138, 104, 1, DIAMOND, dy=-1); t2 = player(d, 246, 104, -1, NETHERITE, dy=-1)
    cx, cy = (t1[0] + t2[0]) // 2, min(t1[1], t2[1]) + 10
    star(d, 206, 84, 12, (255, 255, 255)); star(d, 206, 84, 7, (140, 250, 245)); glows.append((206, 84, 24, (140, 240, 255), 170))
    for _ in range(70):
        x, y = rnd.randint(0, LW), rnd.randint(40, 200); d.rectangle([x, y, x + 1, y + 1], fill=rnd.choice([(255, 200, 120), (255, 150, 90), (255, 230, 180)]))
    finish(img, glows, "pvp_duel", rnd)


def bridge():  # Nether köprüsü
    rnd = random.Random(11); img = Image.new("RGB", (LW, LH)); d = ImageDraw.Draw(img); glows = []
    grad(d, LW, 0, 170, (14, 4, 8), (110, 28, 18)); ridge(d, rnd, 150, (50, 12, 14), 18)
    for px in (28, 118, 300, 372):
        d.rectangle([px, 40, px + 14, 175], fill=(40, 10, 14)); d.rectangle([px + 3, 40, px + 5, 175], fill=(70, 20, 22))
        for yy in range(52, 150, 22): d.rectangle([px + 5, yy, px + 9, yy + 8], fill=(255, 150, 50)); glows.append((px + 7, yy + 4, 8, (255, 120, 40), 110))
    d.rectangle([0, 176, LW, LH], fill=(230, 90, 20)); tiles(d, rnd, 0, 176, LW, LH, (240, 110, 30), n=28)
    glows.append((200, 214, 40, (255, 110, 20), 150))
    tiles(d, rnd, 0, 150, LW, 170, (60, 20, 28), n=8); d.rectangle([0, 146, LW, 150], fill=(90, 34, 42)); tiles(d, rnd, 0, 170, LW, 178, (34, 10, 16))
    for px in range(8, LW, 40): d.rectangle([px, 130, px + 3, 150], fill=(70, 24, 30))
    player(d, 130, 86, 1, DIAMOND, dy=0, steps=14); player(d, 254, 86, -1, NETHERITE, dy=-1, steps=14)
    star(d, 204, 100, 11, (255, 255, 255)); star(d, 204, 100, 7, (255, 190, 90)); glows.append((204, 100, 22, (255, 170, 60), 170))
    for _ in range(90):
        x, y = rnd.randint(0, LW), rnd.randint(20, 210); d.rectangle([x, y, x + 1, y + 1], fill=rnd.choice([(255, 180, 60), (255, 110, 30), (255, 230, 150)]))
    finish(img, glows, "pvp_koprusu", rnd)


def flyer_back(d, cx, y, P, sc=2):
    """Arkadan görünüm: kanatlar iki yana açık klasik elytra pozu."""
    def R(x, yy, w, h, c):
        d.rectangle([cx + x * sc, y + yy * sc, cx + (x + w) * sc - 1, y + (yy + h) * sc - 1], fill=c)

    def W(pts, c):
        d.polygon([(cx + px * sc, y + py * sc) for px, py in pts], fill=c)
    for sg in (-1, 1):
        W([(sg * 4, 9), (sg * 34, 0), (sg * 50, 22), (sg * 36, 36), (sg * 8, 26)], (156, 156, 176))
        W([(sg * 4, 9), (sg * 34, 0), (sg * 36, 4), (sg * 6, 12)], (226, 226, 242))
        W([(sg * 8, 26), (sg * 36, 36), (sg * 50, 22), (sg * 46, 22), (sg * 34, 31), (sg * 10, 23)], (92, 92, 116))
        for k in (0.35, 0.65):
            d.line([(cx + sg * 5 * sc, y + 11 * sc), (cx + int(sg * (4 + 44 * k) * sc), y + int((12 + 14 * k) * sc))], fill=(112, 112, 138), width=1)
    R(-8, 8, 4, 12, P["lo"]); R(4, 8, 4, 12, P["lo"]); R(-8, 18, 4, 2, P["skin"]); R(4, 18, 4, 2, P["skin"])
    R(-4, 20, 4, 12, P["pants"]); R(0, 20, 4, 12, P["pants"]); R(-4, 28, 4, 4, P["boot"]); R(0, 28, 4, 4, P["boot"])
    R(-4, 8, 8, 12, P["body"]); R(-4, 8, 8, 2, P["hi"]); R(-4, 18, 8, 2, P["lo"]); R(-1, 10, 1, 7, P["lo"])
    R(-4, 0, 8, 8, P["hair"]); R(-4, 0, 8, 4, P["body"]); R(-4, 0, 8, 1, P["hi"]); R(-4, 4, 8, 1, P["lo"])


def elytra():  # elytra savaşı
    import math
    rnd = random.Random(21); img = Image.new("RGB", (LW, LH)); d = ImageDraw.Draw(img); glows = []
    grad(d, LW, 0, 120, (30, 70, 190), (120, 190, 250)); grad(d, LW, 120, LH, (120, 190, 250), (250, 200, 170))
    d.rectangle([40, 24, 76, 60], fill=(255, 250, 215)); glows.append((58, 42, 32, (255, 240, 180), 150))
    for x, y, w in [(20, 175, 120), (160, 196, 160), (300, 170, 110), (250, 52, 90), (90, 100, 80), (320, 110, 60)]: cloud(d, x, y, w, (250, 252, 255), (190, 205, 235))
    ridge(d, rnd, 205, (70, 90, 130), 14); ridge(d, rnd, 216, (46, 64, 100), 8)
    for sx, sy, c in [(330, 40, (255, 90, 110)), (60, 110, (110, 255, 160)), (205, 30, (255, 230, 90))]:
        for a in range(0, 360, 30):
            for r in range(4, 16, 3): d.rectangle([sx + int(math.cos(math.radians(a)) * r), sy + int(math.sin(math.radians(a)) * r)] * 2, fill=c)
        glows.append((sx, sy, 14, c, 130))
    for cx, y, P, c in [(118, 70, DIAMOND, (255, 200, 80)), (282, 96, NETHERITE, (255, 120, 60))]:
        for i in range(34):
            yy = y + 66 + i * 3; x0 = cx - 3 + rnd.randint(-3, 3) + i // 6; d.rectangle([x0, yy, x0 + rnd.randint(1, 3), yy + 2], fill=rnd.choice([c, (255, 255, 255), (255, 220, 140)]))
        flyer_back(d, cx, y, P); glows.append((cx, y + 70, 12, c, 150))
    finish(img, glows, "pvp_elytra", rnd)


if __name__ == "__main__":
    duel(); bridge(); elytra()
