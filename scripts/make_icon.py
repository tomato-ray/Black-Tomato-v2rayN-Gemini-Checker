"""Generate a crisp, minimalist matte-black tomato icon (.png and multi-resolution .ico)."""
import os
import struct
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PyQt6.QtCore import QBuffer, QIODevice, QPointF, QRectF, Qt
from PyQt6.QtGui import (
    QColor,
    QGuiApplication,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
)


def render_black_tomato(size: int) -> QImage:
    img = QImage(size, size, QImage.Format.Format_ARGB32)
    img.fill(Qt.GlobalColor.transparent)

    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

    s = float(size)
    # Work in normalized 0..100 coordinates scaled cleanly to `size`
    p.scale(s / 100.0, s / 100.0)

    # 1. Soft drop shadow underneath tomato
    shadow_grad = QRadialGradient(QPointF(50, 88), 32)
    shadow_grad.setColorAt(0.0, QColor(0, 0, 0, 75))
    shadow_grad.setColorAt(0.7, QColor(0, 0, 0, 22))
    shadow_grad.setColorAt(1.0, QColor(0, 0, 0, 0))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(shadow_grad)
    p.drawEllipse(QRectF(18, 81, 64, 14))

    # 2. Iconic plump tomato body silhouette (slightly wider than tall, gentle top dimple)
    body = QPainterPath()
    body.moveTo(50, 27)
    # Right shoulder -> right cheek -> bottom
    body.cubicTo(65, 22, 88, 30, 89, 55)
    body.cubicTo(90, 77, 73, 90, 50, 90)
    # Bottom -> left cheek -> left shoulder
    body.cubicTo(27, 90, 10, 77, 11, 55)
    body.cubicTo(12, 30, 35, 22, 50, 27)
    body.closeSubpath()

    # Matte obsidian / black ceramic radial gradient
    body_grad = QRadialGradient(QPointF(37, 41), 54)
    body_grad.setColorAt(0.0, QColor("#4A4F58"))
    body_grad.setColorAt(0.28, QColor("#25282E"))
    body_grad.setColorAt(0.68, QColor("#121417"))
    body_grad.setColorAt(1.0, QColor("#07080A"))
    p.setBrush(body_grad)
    p.setPen(QPen(QColor("#050608"), 1.6))
    p.drawPath(body)

    # 3. Subtle specular highlight curve on upper-left cheek
    hi = QPainterPath()
    hi.moveTo(24, 52)
    hi.cubicTo(23, 38, 33, 32, 42, 33)
    hi.cubicTo(36, 37, 31, 43, 30, 53)
    hi.cubicTo(29, 57, 25, 56, 24, 52)
    hi.closeSubpath()
    hi_grad = QLinearGradient(QPointF(24, 33), QPointF(34, 56))
    hi_grad.setColorAt(0.0, QColor(255, 255, 255, 115))
    hi_grad.setColorAt(1.0, QColor(255, 255, 255, 12))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(hi_grad)
    p.drawPath(hi)

    # Small glossy dot below highlight
    p.setBrush(QColor(255, 255, 255, 75))
    p.drawEllipse(QRectF(23.5, 59, 4.2, 4.2))

    # Subtle lower-right rim reflection so the black tomato pops on dark AND light backgrounds
    rim = QPainterPath()
    rim.moveTo(79, 64)
    rim.cubicTo(77, 75, 68, 82, 57, 84)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(QColor(255, 255, 255, 42), 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.drawPath(rim)

    # 4. Crisp tomato calyx (5-pointed dark-charcoal/slate leaves resting on top dimple)
    calyx = QPainterPath()
    calyx.moveTo(50, 26)
    # Far-left leaf
    calyx.cubicTo(42, 23, 32, 24, 27, 29)
    calyx.cubicTo(34, 29, 41, 29, 45, 31)
    # Mid-left leaf
    calyx.cubicTo(40, 34, 36, 38, 37, 42)
    calyx.cubicTo(42, 39, 46, 36, 50, 33)
    # Center-right leaf
    calyx.cubicTo(54, 36, 58, 39, 63, 42)
    calyx.cubicTo(64, 38, 60, 34, 55, 31)
    # Far-right leaf
    calyx.cubicTo(59, 29, 66, 29, 73, 29)
    calyx.cubicTo(68, 24, 58, 23, 50, 26)
    calyx.closeSubpath()

    calyx_grad = QLinearGradient(QPointF(50, 22), QPointF(50, 42))
    calyx_grad.setColorAt(0.0, QColor("#565E66"))
    calyx_grad.setColorAt(1.0, QColor("#22262B"))
    p.setBrush(calyx_grad)
    p.setPen(QPen(QColor("#0A0C0E"), 1.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    p.drawPath(calyx)

    # 5. Curved stem on top
    stem = QPainterPath()
    stem.moveTo(48, 26)
    stem.cubicTo(47, 17, 50, 11, 56, 9)
    stem.cubicTo(58, 9, 59, 12, 57, 13)
    stem.cubicTo(53, 15, 52, 20, 52, 26)
    stem.closeSubpath()
    stem_grad = QLinearGradient(QPointF(48, 9), QPointF(54, 26))
    stem_grad.setColorAt(0.0, QColor("#687078"))
    stem_grad.setColorAt(1.0, QColor("#282C32"))
    p.setBrush(stem_grad)
    p.setPen(QPen(QColor("#0A0C0E"), 1.1))
    p.drawPath(stem)

    p.end()
    return img


def qimage_to_png_bytes(img: QImage) -> bytes:
    buf = QBuffer()
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, "PNG")
    return bytes(buf.data())


def save_multi_size_ico(images_by_size: dict, ico_path: Path) -> None:
    sizes = sorted(images_by_size.keys())
    png_blobs = [qimage_to_png_bytes(images_by_size[sz]) for sz in sizes]
    count = len(sizes)
    header = struct.pack("<HHH", 0, 1, count)
    offset = 6 + 16 * count
    entries = []
    for sz, blob in zip(sizes, png_blobs):
        w = 0 if sz >= 256 else sz
        h = 0 if sz >= 256 else sz
        entries.append(struct.pack("<BBBBHHII", w, h, 0, 0, 1, 32, len(blob), offset))
        offset += len(blob)
    ico_path.parent.mkdir(parents=True, exist_ok=True)
    with open(ico_path, "wb") as f:
        f.write(header)
        for e in entries:
            f.write(e)
        for blob in png_blobs:
            f.write(blob)


def main():
    app = QGuiApplication([])
    out_dir = Path(__file__).resolve().parent.parent / "assets"
    out_dir.mkdir(parents=True, exist_ok=True)

    sizes = [16, 24, 32, 48, 64, 128, 256]
    imgs = {sz: render_black_tomato(sz) for sz in sizes}
    imgs[256].save(str(out_dir / "black_tomato.png"), "PNG")
    save_multi_size_ico(imgs, out_dir / "black_tomato.ico")
    print("Generated:", out_dir / "black_tomato.png", "and", out_dir / "black_tomato.ico")


if __name__ == "__main__":
    main()
