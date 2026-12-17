"""Обработка файлов. Фото: AVIF и JPEG нескольких ширин. Видео отдаётся как загружено."""

import shutil
from pathlib import Path
from typing import BinaryIO

from PIL import Image, ImageOps, UnidentifiedImageError

WIDTHS = (360, 720, 1080)
Image.MAX_IMAGE_PIXELS = 50_000_000  # защита от «бомб»: маленький файл, огромная картинка


# AVIF и HEIC лежат в том же контейнере, что и MP4: отличаются только маркой после ftyp
IMAGE_BRANDS = {b"avif", b"avis", b"heic", b"heix", b"heim", b"heis", b"hevc", b"hevx", b"mif1", b"msf1"}


class UnsupportedFile(Exception):
    pass


def video_extension(head: bytes) -> str | None:
    if head[4:8] == b"ftyp":
        return None if head[8:12] in IMAGE_BRANDS else "mp4"
    if head[:4] == b"\x1a\x45\xdf\xa3":
        return "webm"
    return None


def save_raw(source: BinaryIO, target: Path):
    """Тип определяем по содержимому: имени файла и Content-Type верить нельзя."""
    head = source.read(16)
    source.seek(0)
    if not video_extension(head):
        try:
            with Image.open(source, formats=("JPEG", "PNG", "WEBP", "GIF", "AVIF")) as image:
                image.verify()
        except (UnidentifiedImageError, Image.DecompressionBombError, OSError, SyntaxError, ValueError):
            raise UnsupportedFile("Поддерживаются фото JPEG, PNG, WebP, GIF, AVIF и видео MP4, WebM")
        source.seek(0)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("wb") as out:
        shutil.copyfileobj(source, out)


def write_variants(image: Image.Image, target: Path) -> dict:
    image = ImageOps.exif_transpose(image).convert("RGB")  # заодно отбрасывает EXIF с геометкой
    target.mkdir(parents=True, exist_ok=True)
    widths = [w for w in WIDTHS if w < image.width] or [image.width]
    if image.width > widths[-1] and widths[-1] != WIDTHS[-1]:
        widths.append(image.width)
    for width in widths:
        height = max(1, round(image.height * width / image.width))
        resized = image.resize((width, height), Image.Resampling.LANCZOS)
        resized.save(target / f"w{width}.avif", quality=55, speed=8)
        resized.save(target / f"w{width}.jpg", quality=80, optimize=True, progressive=True)
    return {"kind": "image", "width": image.width, "height": image.height, "widths": widths}


def process(raw: Path, target: Path) -> dict:
    with raw.open("rb") as file:
        extension = video_extension(file.read(16))
    if extension:
        target.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(raw, target / f"video.{extension}")
        return {"kind": "video", "file": f"video.{extension}"}
    with Image.open(raw) as image:
        return write_variants(image, target)
