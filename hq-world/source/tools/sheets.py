# Combine the Tempest gallery PNGs into 4 JPG sheets (like ../gallery/*.jpg). Usage: python3 tools/sheets.py <gallery dir>
import sys, os
from PIL import Image, ImageDraw, ImageFont
G = sys.argv[1] if len(sys.argv) > 1 else '../tempest_gallery'
def font(sz):
    for f in ['/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf', '/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf']:
        if os.path.exists(f): return ImageFont.truetype(f, sz)
    return ImageFont.load_default()
F = font(26)
def tag(im, text, bottom=False):
    d = ImageDraw.Draw(im); w = d.textlength(text, font=F); y = im.height - 58 if bottom else 12
    d.rounded_rectangle((12, y, 12 + w + 24, y + 46), 10, fill=(10, 10, 10)); d.text((24, y + 4), text, font=F, fill=(61, 255, 179))
    return im
def tile(name, size, crop=None, label='', bottom=False):
    im = Image.open(os.path.join(G, name)).convert('RGB')
    if crop: im = im.crop(crop)
    im = im.resize(size, Image.LANCZOS)
    return tag(im, label, bottom) if label else im
def sheet(out, cells, cols, cw, ch):
    rows = (len(cells) + cols - 1) // cols
    S = Image.new('RGB', (cols * cw, rows * ch), (246, 244, 238))
    for i, c in enumerate(cells):
        if c is None: continue
        S.paste(c, ((i % cols) * cw, (i // cols) * ch))
    S.save(os.path.join(G, out), quality=86); print(out, S.size)
# 1: world at morning, dusk, night (+ the console)
sheet('1_world_morning_dusk_night.jpg', [tile('world_day.png', (1440, 900), label='Morning'), tile('world_sunset.png', (1440, 900), label='Dusk'), tile('world_night.png', (1440, 900), label='Night')], 1, 1440, 900)
# 2: islands up close (+ Diablo on a bridge)
isl = [('island_palace.png', "Founder's Palace"), ('island_sol.png', 'Sol Ventures'), ('island_content.png', 'Let Agents Work'), ('island_snout.png', 'SnoutSync'),
       ('island_stay.png', 'StayEdge · setting up'), ('island_offdefault.png', 'Offdefault (Sol satellite)'), ('diablo_bridge.png', 'Diablo on a bridge, tray in hand'), ('world_console.png', 'Console: a section per company')]
sheet('2_islands_up_close.jpg', [tile(n, (960, 600), label=l) for n, l in isl], 2, 960, 600)
# 3: characters: the five CEOs and four of the team
chars = [n for n in sorted(os.listdir(G)) if n.startswith('char_')]
order = ['diablo', 'veldora', 'milim', 'benimaru', 'shuna']
ceo = [f'char_{k}.png' for k in order]
pref = ['senna', 'miura', 'chiron', 'valkyrie', 'ultima', 'enzo', 'carrera', 'monza']
team = sorted([n for n in chars if n not in ceo], key=lambda n: pref.index(n[5:-4]) if n[5:-4] in pref else 99)
names = {'diablo': 'Diablo · butler', 'veldora': 'Veldora · Sol Ventures', 'milim': 'Milim · SnoutSync', 'benimaru': 'Benimaru · LAW', 'shuna': 'Shuna · StayEdge'}
cells = [tile(n, (480, 480), crop=(270, 0, 1170, 900), label=names.get(n[5:-4], n[5:-4].capitalize() + ' · team'), bottom=True) for n in ceo + team[:4]]
sheet('3_characters_ceos_and_team.jpg', cells + [None] * (10 - len(cells)), 5, 480, 480)
# 4: phone console + reel mode
p, r = Image.open(os.path.join(G, 'phone_console.png')).convert('RGB'), Image.open(os.path.join(G, 'reel_mode_night.png')).convert('RGB')
h = 1400; p = tag(p.resize((int(p.width * h / p.height), h)), 'Phone'); r = tag(r.resize((int(r.width * h / r.height), h)), 'Reel mode')
S = Image.new('RGB', (p.width + r.width + 30, h), (246, 244, 238)); S.paste(p, (0, 0)); S.paste(r, (p.width + 30, 0)); S.save(os.path.join(G, '4_console_phone_reel.jpg'), quality=86); print('4', S.size)
