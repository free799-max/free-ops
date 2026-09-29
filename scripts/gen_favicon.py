"""Generate the free-ops site icon: white bold 'F' + teal dot on violet rounded square."""
from PIL import Image, ImageDraw, ImageFont

SIZE = 512
VIOLET = (124, 99, 242)     # #7C63F2
WHITE = (255, 255, 255)
TEAL = (47, 210, 197)       # #2FD2C5

S = SIZE
img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
d = ImageDraw.Draw(img)

# violet rounded-square background
d.rounded_rectangle([0, 0, S - 1, S - 1], radius=int(S * 0.235), fill=VIOLET + (255,))

def load_font(size):
    for path in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf",
    ):
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    return ImageFont.load_default()

# white bold "F", centered (slightly above true center to match reference)
font = load_font(int(S * 0.52))
bbox = d.textbbox((0, 0), "F", font=font)
tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
x = S * 0.465 - tw / 2 - bbox[0]
y = S * 0.48 - th / 2 - bbox[1]
d.text((x, y), "F", font=font, fill=WHITE)

# teal dot, bottom-right
cx, cy, r = S * 0.755, S * 0.80, S * 0.048
d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=TEAL)

out = "frontend/public/favicon.ico"
img.save(out, format="ICO", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
img.resize((256, 256), Image.LANCZOS).save("frontend/public/favicon.png")
print("saved", out)
