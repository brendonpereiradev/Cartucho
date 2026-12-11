"""Gera as marcas do Cartucho (SVG, PNG, ICO) e o banner animado do README.

Uso: python packaging/gerar_marca.py . src/cartucho/fonts
Precisa de fonttools, cairosvg e Pillow (só para quem mexe na logo).
"""
import io, sys
from pathlib import Path
from fontTools.ttLib import TTFont
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
import cairosvg
from PIL import Image

repo = Path(sys.argv[1]); fonts = Path(sys.argv[2])
brand = repo / "docs/brand"
ACC, INK, BG, LINE, FAINT, MUTED = "#FF4F28", "#ECEBE7", "#131211", "#2A2826", "#5F5B55", "#8F8B84"

MARK = f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128">
  <rect width="128" height="128" rx="24" fill="{ACC}"/>
  <path d="M28 18H82L100 36V110H28Z" fill="{BG}"/>
  <rect x="38" y="30" width="48" height="50" fill="{ACC}"/>
  <path d="M58 38H66V56H74L62 70L50 56H58Z" fill="{BG}"/>
  <path d="M40 92h8v18h-8zM56 92h8v18h-8zM72 92h8v18h-8z" fill="{ACC}"/>
</svg>
'''
SMALL = f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">
  <rect width="32" height="32" rx="6" fill="{ACC}"/>
  <path d="M7 3H20L25 8V29H7Z" fill="{BG}"/>
  <rect x="10" y="7" width="12" height="13" fill="{ACC}"/>
  <path d="M14.5 9H17.5V13.5H20L16 18L12 13.5H14.5Z" fill="{BG}"/>
</svg>
'''
TINY = f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16">
  <rect width="16" height="16" rx="3" fill="{ACC}"/>
  <path d="M3 1H10L13 4V15H3Z" fill="{BG}"/>
  <rect x="5" y="3" width="6" height="6" fill="{ACC}"/>
</svg>
'''

def text_path(font_file, text, size, x, baseline, tracking=0.0):
    font = TTFont(font_file)
    gs = font.getGlyphSet(); cmap = font.getBestCmap(); upm = font["head"].unitsPerEm
    s = size / upm; out = []; cx = x
    for ch in text:
        g = cmap[ord(ch)]
        pen = SVGPathPen(gs)
        gs[g].draw(TransformPen(pen, (s, 0, 0, -s, cx, baseline)))
        d = pen.getCommands()
        if d: out.append(d)
        cx += gs[g].width * s + tracking
    return " ".join(out), cx

def render(svg, size):
    png = cairosvg.svg2png(bytestring=svg.encode(), output_width=size, output_height=size)
    return Image.open(io.BytesIO(png)).convert("RGBA")

brand.mkdir(parents=True, exist_ok=True)
(brand / "cartucho-mark.svg").write_text(MARK)
(brand / "cartucho-mark-small.svg").write_text(SMALL)
(brand / "cartucho-mark-tiny.svg").write_text(TINY)
render(MARK, 256).save(brand / "cartucho-mark-256.png")
sizes = [16, 20, 24, 32, 40, 48, 64, 128, 256]
imgs = {s: render(TINY if s <= 20 else SMALL if s <= 40 else MARK, s) for s in sizes}
imgs[256].save(repo / "packaging/cartucho.ico", sizes=[(s, s) for s in sizes], append_images=[imgs[s] for s in sizes[:-1]])
# ICO do Pillow usa a maior imagem e reduz; grava cada tamanho à mão para manter as versões simples.
from PIL import IcoImagePlugin  # noqa
def write_ico(path, images):
    import struct
    entries, blobs = [], []
    for img in images:
        b = io.BytesIO(); img.save(b, "PNG"); blobs.append(b.getvalue())
    offset = 6 + 16 * len(images)
    head = struct.pack("<HHH", 0, 1, len(images))
    for img, blob in zip(images, blobs):
        w, h = img.size
        head += struct.pack("<BBBBHHII", w % 256, h % 256, 0, 0, 1, 32, len(blob), offset)
        offset += len(blob)
    path.write_bytes(head + b"".join(blobs))
write_ico(repo / "packaging/cartucho.ico", [imgs[s] for s in sizes])

# Banner animado
W, H = 640, 160
word, wend = text_path(fonts / "IBMPlexMono-SemiBold.ttf", "cartucho", 54, 156, 84, tracking=-1.5)
sub, _ = text_path(fonts / "IBMPlexMono-Regular.ttf", "FTP + DBI  /  DO PC PARA O SWITCH", 12.5, 158, 112, tracking=1.6)
n, x0, x1, y, h, gap = 16, 158, 608, 128, 6, 4
segw = (x1 - x0 - gap * (n - 1)) / n
segs = "\n".join(
    f'    <rect class="s" style="animation-delay:{i * 0.18:.2f}s" x="{x0 + i * (segw + gap):.2f}" y="{y}" width="{segw:.2f}" height="{h}"/>'
    for i in range(n))
mark_inner = MARK.split("\n", 1)[1].rsplit("</svg>", 1)[0]
mark_inner = mark_inner.replace('<path d="M58 38H66V56H74L62 70L50 56H58Z"', '<path class="arrow" d="M58 38H66V56H74L62 70L50 56H58Z"')
banner = f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" role="img" aria-label="Cartucho">
  <title>Cartucho</title>
  <style>
    .s {{ fill: {LINE}; animation: fill 5.6s steps(1, end) infinite; }}
    @keyframes fill {{ 0% {{ fill: {LINE}; }} 6% {{ fill: {ACC}; }} 82% {{ fill: {ACC}; }} 90% {{ fill: {LINE}; }} }}
    .arrow {{ animation: drop 1.4s ease-in-out infinite; }}
    @keyframes drop {{ 0%, 100% {{ transform: translateY(-3px); }} 50% {{ transform: translateY(4px); }} }}
    .mark {{ animation: insert 0.9s cubic-bezier(.2,.9,.2,1) both; }}
    @keyframes insert {{ from {{ transform: translate(36px, -28px); opacity: 0; }} to {{ transform: translate(36px, 32px); opacity: 1; }} }}
    @media (prefers-reduced-motion: reduce) {{ .s {{ animation: none; fill: {ACC}; }} .arrow, .mark {{ animation: none; }} }}
  </style>
  <rect width="{W}" height="{H}" rx="8" fill="{BG}"/>
  <g class="mark" transform="translate(36 32)">
    <svg width="96" height="96" viewBox="0 0 128 128">{mark_inner}</svg>
  </g>
  <path d="{word}" fill="{INK}"/>
  <path d="{sub}" fill="{MUTED}"/>
  <g>
{segs}
  </g>
</svg>
'''
(brand / "cartucho-logo-animated.svg").write_text(banner)
print("ok", wend)
