"""Read study images and PDF pages in a short-lived, time-limited worker."""
import asyncio
from io import BytesIO
import os
import subprocess
import sys

from PIL import Image, ImageOps


async def windows_text(gray):
    from winrt.windows.media.ocr import OcrEngine
    from winrt.windows.graphics.imaging import SoftwareBitmap, BitmapPixelFormat
    from winrt.windows.storage.streams import DataWriter

    engine = OcrEngine.try_create_from_user_profile_languages()
    if engine is None:
        return ""
    writer = DataWriter()
    writer.write_bytes(gray.tobytes())
    bitmap = SoftwareBitmap.create_copy_from_buffer(
        writer.detach_buffer(), BitmapPixelFormat.GRAY8, *gray.size)
    try:
        result = await engine.recognize_async(bitmap)
        return "\n".join(line.text for line in result.lines)
    finally:
        bitmap.close()
        writer.close()


def recognize(image):
    image.thumbnail((2400, 2400))
    gray = ImageOps.autocontrast(ImageOps.exif_transpose(image).convert("L"))
    if max(gray.size) < 1100:
        gray = gray.resize((gray.width * 2, gray.height * 2))
    if os.name == "nt":
        return asyncio.run(windows_text(gray))
    buffer = BytesIO()
    gray.save(buffer, format="PNG")
    result = subprocess.run(["tesseract", "stdin", "stdout", "-l", "eng+hin"],
                            input=buffer.getvalue(), capture_output=True, timeout=12, check=True)
    return result.stdout.decode("utf8", "replace")


def read_document(data, pdf):
    if not pdf:
        with Image.open(BytesIO(data), formats=["JPEG", "PNG", "WEBP", "BMP", "TIFF"]) as image:
            if image.width * image.height > 32000000:
                return ""
            return recognize(image)
    import pypdfium2 as pdfium
    pages = []
    with pdfium.PdfDocument(data) as doc:
        for i in range(min(25, len(doc))):
            page = doc[i]
            try:
                textpage = page.get_textpage()
                text = textpage.get_text_bounded().strip()
                textpage.close()
                if len(text) < 50:
                    scale = min(3, 2200 / max(page.get_size()))
                    bitmap = page.render(scale=scale)
                    try:
                        scanned = recognize(bitmap.to_pil())
                        if len(scanned.strip()) > len(text):
                            text = scanned
                    finally:
                        bitmap.close()
                pages.append(text)
            finally:
                page.close()
    return "\n\n".join(pages)


if __name__ == "__main__":
    raw = sys.stdin.buffer.read(8 * 1024 * 1024 + 1)
    if len(raw) <= 8 * 1024 * 1024:
        sys.stdout.buffer.write(read_document(raw, sys.argv[1] == "pdf")[:60000].encode("utf8"))
