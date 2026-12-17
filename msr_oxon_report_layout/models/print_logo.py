"""Turn a logo drawn on a dark block into one that prints on white paper."""
import io
from collections import Counter

from PIL import Image, ImageChops, ImageDraw, ImageFilter

WIDTH = 1000
WHITE = (255, 255, 255)


def _distance(one, two):
    return sum((a - b) ** 2 for a, b in zip(one, two)) ** 0.5


def _dot(one, two):
    return sum(a * b for a, b in zip(one, two))


def _background(image):
    """Colour of the block behind the logo, or None when it is not one dark colour."""
    width, height = image.size
    pixels = image.load()
    border = [pixels[x, y] for x in range(0, width, 4) for y in (1, height - 2)]
    border += [pixels[x, y] for y in range(0, height, 4) for x in (1, width - 2)]
    colour = tuple(sorted(channel)[len(border) // 2] for channel in zip(*border))
    same = sum(_distance(pixel, colour) < 45 for pixel in border)
    dark = 0.299 * colour[0] + 0.587 * colour[1] + 0.114 * colour[2] < 110
    return colour if dark and same > 0.95 * len(border) else None


def _accent(pixels, background):
    """Main colour of the logo besides the background and white, or None."""
    to_white = [w - b for w, b in zip(WHITE, background)]
    length = _dot(to_white, to_white)
    found = Counter()
    for pixel, count in Counter(pixels).items():
        offset = [p - b for p, b in zip(pixel, background)]
        share = _dot(offset, to_white) / length
        if _distance(offset, [share * w for w in to_white]) > 70:
            found[tuple(channel // 12 * 12 + 6 for channel in pixel)] += count
    if not found:
        return None
    colour, count = found.most_common(1)[0]
    return colour if count > 0.002 * len(pixels) else None


def _enclosed(mask):
    """Mask of the accent areas together with everything drawn inside them."""
    padded = Image.new('L', (mask.width + 2, mask.height + 2), 0)
    padded.paste(mask, (1, 1))
    ImageDraw.floodfill(padded, (0, 0), 128)
    return padded.crop((1, 1, mask.width + 1, mask.height + 1)).point(lambda v: 0 if v == 128 else 255)


def make_print_logo(content):
    """Return PNG bytes of ``content`` for white paper, or None to print it as it is.

    The dark block becomes white paper and the white lettering takes the colour of
    the block. The accent colour, and what is drawn inside an accent shape, stay.
    """
    source = Image.open(io.BytesIO(content)).convert('RGBA')
    if source.width < 20 or source.height < 20 or source.getchannel('A').getextrema()[0] < 250:
        return None
    image = source.convert('RGB')
    if image.width > WIDTH:
        image = image.resize((WIDTH, max(20, round(image.height * WIDTH / image.width))), Image.LANCZOS)
    background = _background(image)
    if not background:
        return None
    pixels = list(image.getdata())
    accent = _accent(pixels, background)

    # Every pixel is background + a * (white - background) + b * (accent - background)
    white = [w - b for w, b in zip(WHITE, background)]
    other = [c - b for c, b in zip(accent, background)] if accent else [0, 0, 0]
    ww, wo, oo = _dot(white, white), _dot(white, other), _dot(other, other)
    determinant = ww * oo - wo * wo
    shares, error = {}, 0
    for pixel, count in Counter(pixels).items():
        offset = [p - b for p, b in zip(pixel, background)]
        pw, po = _dot(offset, white), _dot(offset, other)
        if accent and determinant:
            a, b = (pw * oo - po * wo) / determinant, (po * ww - pw * wo) / determinant
        else:
            a, b = pw / ww, 0
        a, b = min(max(a, 0), 1), min(max(b, 0), 1)
        if a + b > 1:
            a, b = a / (a + b), b / (a + b)
        a, b = (a if a > 0.08 else 0), (b if b > 0.08 else 0)
        if _distance(offset, [a * w + b * o for w, o in zip(white, other)]) > 70:
            error += count
        shares[pixel] = (a, b)
    if error > 0.01 * len(pixels):
        # More colours than this method can handle: keep the logo as uploaded
        return None

    colours = {
        pixel: tuple(round(255 - a * w + b * (c - 255)) for w, c in zip(white, accent or WHITE))
        for pixel, (a, b) in shares.items()
    }
    result = Image.new('RGB', image.size)
    result.putdata([colours[pixel] for pixel in pixels])
    if accent:
        mask = Image.new('L', image.size)
        mask.putdata([255 if shares[pixel][1] > 0.5 else 0 for pixel in pixels])
        # Keep the original drawing inside an accent shape, and clean its outer edge
        enclosed = _enclosed(mask)
        inside = ImageChops.subtract(enclosed, mask).filter(ImageFilter.MaxFilter(5))
        result.paste(image, (0, 0), ImageChops.darker(inside, enclosed))

    box = ImageChops.difference(result, Image.new('RGB', result.size, WHITE)).convert('L').point(
        lambda v: 255 if v > 12 else 0).getbbox()
    if not box:
        return None
    output = io.BytesIO()
    result.crop(box).save(output, 'PNG')
    return output.getvalue()
