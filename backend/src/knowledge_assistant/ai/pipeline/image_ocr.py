"""Markdown 图片的本地 OCR 处理。"""

import hashlib
import json
import re
import shutil
import subprocess
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from urllib.error import URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

OCR_PROCESSOR_VERSION = "tesseract-v1"
MAX_IMAGE_BYTES = 10 * 1024 * 1024
IMAGE_PATTERN = re.compile(r"!\[(?P<alt>[^\]]*)\]\((?P<url>https?://[^\s)]+)(?:\s+[^)]*)?\)")
ALLOWED_IMAGE_HOSTS = {"cdn.nlark.com"}
CONTENT_TYPE_SUFFIXES = {
    "image/gif": ".gif",
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/tiff": ".tif",
    "image/webp": ".webp",
}


@dataclass(frozen=True)
class ImageOcrResult:
    content: str
    result_hash: str | None
    failures: tuple[str, ...]


def has_markdown_images(content: str) -> bool:
    return IMAGE_PATTERN.search(content) is not None


def ocr_markdown_images(
    content: str,
    languages: str,
    recognize: Callable[[str, str], str] | None = None,
) -> ImageOcrResult:
    """识别 Markdown 图片并在引用后附加文字，失败图片保留原引用。"""
    matches = list(IMAGE_PATTERN.finditer(content))
    if not matches:
        return ImageOcrResult(content, None, ())
    recognizer = recognize or _recognize_image
    cache: dict[str, tuple[str | None, str | None]] = {}
    entries: list[tuple[str, str, str]] = []
    failures: list[str] = []

    def replace(match: re.Match[str]) -> str:
        image_url = match.group("url")
        if image_url not in cache:
            try:
                text = recognizer(image_url, languages).strip()
                cache[image_url] = (text, None)
            except (
                OSError,
                RuntimeError,
                subprocess.SubprocessError,
                TimeoutError,
                URLError,
                ValueError,
            ) as exc:
                cache[image_url] = (None, str(exc))
        recognized, error = cache[image_url]
        if error:
            failures.append(f"{image_url}: {error}")
            return match.group(0)
        assert recognized is not None
        entries.append((image_url, match.group("alt"), recognized))
        if not recognized:
            return match.group(0)
        quoted_text = "\n".join(f"> {line}" for line in recognized.splitlines())
        return (
            f"{match.group(0)}\n\n"
            f"图片 OCR（{match.group('alt') or '无替代文字'}；来源：{image_url}）：\n"
            f"{quoted_text}"
        )

    enriched = IMAGE_PATTERN.sub(replace, content)
    if failures:
        result_hash = None
    else:
        digest_input = {
            "processor": OCR_PROCESSOR_VERSION,
            "languages": languages,
            "images": entries,
        }
        result_hash = hashlib.sha256(
            json.dumps(digest_input, ensure_ascii=False, sort_keys=True).encode("utf-8")
        ).hexdigest()
    return ImageOcrResult(enriched, result_hash, tuple(failures))


def _recognize_image(image_url: str, languages: str) -> str:
    parsed = urlparse(image_url)
    if parsed.scheme != "https" or parsed.hostname not in ALLOWED_IMAGE_HOSTS:
        raise ValueError("只允许 HTTPS 语雀图片 CDN 链接")
    if shutil.which("tesseract") is None:
        raise RuntimeError("未安装 Tesseract；macOS 请运行 brew install tesseract")
    request = Request(image_url, headers={"User-Agent": "personal-knowledge-agent/1.0"})
    with urlopen(request, timeout=20) as response:
        final_url = urlparse(response.geturl())
        if final_url.scheme != "https" or final_url.hostname not in ALLOWED_IMAGE_HOSTS:
            raise ValueError("图片重定向目标不在语雀 CDN")
        content_type = response.headers.get_content_type()
        suffix = CONTENT_TYPE_SUFFIXES.get(content_type)
        if suffix is None:
            raise ValueError(f"不支持的图片类型：{content_type}")
        image_data = response.read(MAX_IMAGE_BYTES + 1)
    if len(image_data) > MAX_IMAGE_BYTES:
        raise ValueError(f"图片超过 {MAX_IMAGE_BYTES // (1024 * 1024)} MB 限制")
    with tempfile.NamedTemporaryFile(suffix=suffix) as image_file:
        image_file.write(image_data)
        image_file.flush()
        result = subprocess.run(
            ["tesseract", image_file.name, "stdout", "-l", languages],
            capture_output=True,
            check=False,
            text=True,
            timeout=30,
        )
    if result.returncode:
        message = result.stderr.strip() or "Tesseract OCR 失败"
        raise RuntimeError(message)
    return result.stdout
