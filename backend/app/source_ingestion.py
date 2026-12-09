from __future__ import annotations

import asyncio
import ipaddress
import re
import socket
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import httpcore
import httpx
import pymupdf
from httpcore._backends.auto import AutoBackend

MAX_SOURCE_BYTES = 10 * 1024 * 1024
MAX_PDF_PAGES = 30
MAX_SOURCE_TEXT_CHARS = 100_000
URL_TIMEOUT_SECONDS = 12.0


class SourceIngestionError(ValueError):
    """A safe, user-displayable source ingestion failure."""


@dataclass(frozen=True)
class _ValidatedURL:
    url: str
    hostname: str
    port: int
    address: str


@dataclass
class SourceMaterial:
    source_id: str
    source_name: str
    source_type: str
    source_url: str | None
    pages_reviewed: int
    pages_with_text: int
    pages_without_text: int
    page_texts: list[tuple[int, str]]
    processing_status: str = "ready"
    error_message: str | None = None

    @property
    def review_completeness(self) -> str:
        return "complete" if self.pages_without_text == 0 and self.processing_status == "ready" else "partial"


class _ReadableHTMLParser(HTMLParser):
    """Small standard-library HTML text extractor; scripts/styles/navigation are ignored."""

    _IGNORED = {"script", "style", "noscript", "svg", "nav", "footer", "header"}
    _BLOCKS = {"p", "div", "section", "article", "main", "li", "br", "tr", "h1", "h2", "h3", "h4"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.title_parts: list[str] = []
        self._ignored_depth = 0
        self._in_title = False

    def handle_starttag(self, tag: str, attrs) -> None:
        tag = tag.lower()
        if tag in self._IGNORED:
            self._ignored_depth += 1
        if tag == "title":
            self._in_title = True
        if self._ignored_depth == 0 and tag in self._BLOCKS:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag == "title":
            self._in_title = False
        if self._ignored_depth and tag in self._IGNORED:
            self._ignored_depth -= 1
        if self._ignored_depth == 0 and tag in self._BLOCKS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title_parts.append(data)
        if self._ignored_depth == 0 and data.strip():
            self.parts.append(data.strip())

    @property
    def text(self) -> str:
        return re.sub(r"[ \t]+", " ", "\n".join(self.parts)).strip()

    @property
    def title(self) -> str:
        return re.sub(r"\s+", " ", " ".join(self.title_parts)).strip()


def extract_pdf_source(content: bytes, filename: str, source_id: str, source_url: str | None = None) -> SourceMaterial:
    safe_name = Path(filename or "uploaded.pdf").name[:180]
    if not safe_name.lower().endswith(".pdf") and source_url is None:
        raise SourceIngestionError("Upload a PDF file.")
    if not content:
        raise SourceIngestionError("The uploaded PDF is empty.")
    if len(content) > MAX_SOURCE_BYTES:
        raise SourceIngestionError("The PDF exceeds the 10 MB per-source limit.")
    if not content.startswith(b"%PDF-"):
        raise SourceIngestionError("The source does not have a valid PDF signature.")

    try:
        document = pymupdf.open(stream=content, filetype="pdf")
    except Exception as exc:
        raise SourceIngestionError("The PDF could not be opened. It may be damaged or encrypted.") from exc

    try:
        if document.needs_pass:
            raise SourceIngestionError("Encrypted PDFs are not supported.")
        if document.page_count == 0:
            raise SourceIngestionError("The PDF contains no pages.")
        if document.page_count > MAX_PDF_PAGES:
            raise SourceIngestionError("The PDF exceeds the 30-page per-source limit.")

        page_texts: list[tuple[int, str]] = []
        for page_index, page in enumerate(document):
            try:
                text = page.get_text("text") or ""
            except Exception:
                text = ""
            if text.strip():
                page_texts.append((page_index + 1, text))

        if not page_texts:
            raise SourceIngestionError("No selectable text was found. Scanned/image-only PDFs are not supported.")
        total_chars = sum(len(text) for _, text in page_texts)
        if total_chars > MAX_SOURCE_TEXT_CHARS:
            raise SourceIngestionError("The extracted PDF text exceeds the 100,000-character per-source limit; it was not truncated.")

        return SourceMaterial(
            source_id=source_id,
            source_name=safe_name,
            source_type="pdf",
            source_url=source_url,
            pages_reviewed=document.page_count,
            pages_with_text=len(page_texts),
            pages_without_text=document.page_count - len(page_texts),
            page_texts=page_texts,
        )
    finally:
        document.close()


def _validate_public_http_url(url: str) -> _ValidatedURL:
    if not isinstance(url, str) or len(url) > 2048:
        raise SourceIngestionError("Each source URL must be a valid URL no longer than 2,048 characters.")
    try:
        parsed = urlsplit(url.strip())
        scheme = parsed.scheme.lower()
        hostname = parsed.hostname
        port = parsed.port if parsed.port is not None else (443 if scheme == "https" else 80)
    except ValueError as exc:
        raise SourceIngestionError("The source URL is malformed.") from exc

    if scheme not in {"http", "https"} or not hostname:
        raise SourceIngestionError("Only absolute HTTP or HTTPS source URLs are supported.")
    if not 1 <= port <= 65535:
        raise SourceIngestionError("The source URL port is invalid.")
    if parsed.username or parsed.password:
        raise SourceIngestionError("URLs containing embedded credentials are not supported.")
    normalized_host = hostname.rstrip(".").lower()
    if "%" in normalized_host:
        raise SourceIngestionError("Scoped IP addresses are not allowed.")
    if ":" not in normalized_host:
        try:
            normalized_host = normalized_host.encode("idna").decode("ascii")
        except UnicodeError as exc:
            raise SourceIngestionError("The source hostname is malformed.") from exc
    if normalized_host in {"localhost", "localhost.localdomain"} or normalized_host.endswith(".localhost") or normalized_host.endswith(".local"):
        raise SourceIngestionError("Private, loopback and local-network URLs are not allowed.")

    try:
        literal = ipaddress.ip_address(normalized_host)
        addresses = [literal]
    except ValueError:
        try:
            infos = socket.getaddrinfo(normalized_host, port, type=socket.SOCK_STREAM)
            addresses = list(dict.fromkeys(
                ipaddress.ip_address(info[4][0].split("%", 1)[0])
                for info in infos
            ))
        except (OSError, ValueError) as exc:
            raise SourceIngestionError("The source hostname could not be resolved to a public address.") from exc

    if not addresses or any(not address.is_global for address in addresses):
        raise SourceIngestionError("Private, loopback, link-local and non-public network destinations are not allowed.")

    authority = f"[{normalized_host}]" if ":" in normalized_host else normalized_host
    if parsed.port is not None:
        authority = f"{authority}:{parsed.port}"
    safe_url = urlunsplit((scheme, authority, parsed.path or "/", parsed.query, ""))
    return _ValidatedURL(safe_url, normalized_host, port, str(addresses[0]))


class _PinnedNetworkBackend(httpcore.AsyncNetworkBackend):
    def __init__(self, validated: _ValidatedURL, backend: Any | None = None) -> None:
        self._validated = validated
        self._backend = backend or AutoBackend()

    async def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options: Any = None,
    ) -> httpcore.AsyncNetworkStream:
        if host.casefold().rstrip(".") != self._validated.hostname or port != self._validated.port:
            raise OSError("The HTTP transport requested an unvalidated destination.")
        return await self._backend.connect_tcp(
            self._validated.address,
            port,
            timeout=timeout,
            local_address=local_address,
            socket_options=socket_options,
        )

    async def connect_unix_socket(
        self,
        path: str,
        timeout: float | None = None,
        socket_options: Any = None,
    ) -> httpcore.AsyncNetworkStream:
        return await self._backend.connect_unix_socket(
            path,
            timeout=timeout,
            socket_options=socket_options,
        )

    async def sleep(self, seconds: float) -> None:
        await self._backend.sleep(seconds)


class _PinnedHTTPTransport(httpx.AsyncHTTPTransport):
    def __init__(self, validated: _ValidatedURL) -> None:
        super().__init__(trust_env=False)
        ssl_context = self._pool._ssl_context
        self._pool = httpcore.AsyncConnectionPool(
            ssl_context=ssl_context,
            max_connections=1,
            max_keepalive_connections=0,
            network_backend=_PinnedNetworkBackend(validated),
        )


async def fetch_url_source(url: str, source_id: str) -> SourceMaterial:
    validated = await asyncio.to_thread(_validate_public_http_url, url)
    timeout = httpx.Timeout(URL_TIMEOUT_SECONDS, connect=5.0)
    try:
        async with httpx.AsyncClient(
            transport=_PinnedHTTPTransport(validated),
            follow_redirects=False,
            trust_env=False,
            timeout=timeout,
            headers={"User-Agent": "ProofPathScholarshipAuditor/0.1"},
        ) as client:
            async with client.stream("GET", validated.url) as response:
                if 300 <= response.status_code < 400:
                    raise SourceIngestionError("Redirects are disabled for URL ingestion. Add the final HTTPS URL directly.")
                if response.status_code >= 400:
                    raise SourceIngestionError(f"The source server returned HTTP {response.status_code}.")
                content_length = response.headers.get("content-length")
                if content_length and content_length.isdigit() and int(content_length) > MAX_SOURCE_BYTES:
                    raise SourceIngestionError("The URL response exceeds the 10 MB per-source limit.")
                chunks: list[bytes] = []
                total = 0
                async for chunk in response.aiter_bytes():
                    total += len(chunk)
                    if total > MAX_SOURCE_BYTES:
                        raise SourceIngestionError("The URL response exceeds the 10 MB per-source limit.")
                    chunks.append(chunk)
                content = b"".join(chunks)
                content_type = response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
                final_url = str(response.url)
    except SourceIngestionError:
        raise
    except httpx.TimeoutException as exc:
        raise SourceIngestionError("The source request timed out.") from exc
    except httpx.HTTPError as exc:
        raise SourceIngestionError("The source could not be fetched. Check the URL and try again.") from exc

    filename = Path(urlsplit(final_url).path).name or urlsplit(final_url).hostname or "web-source"
    if content.startswith(b"%PDF-") or content_type == "application/pdf":
        pdf_name = filename if filename.lower().endswith(".pdf") else f"{filename}.pdf"
        return extract_pdf_source(content, pdf_name, source_id, source_url=validated.url)

    if content_type not in {"text/html", "application/xhtml+xml", "text/plain"}:
        raise SourceIngestionError(f"Unsupported URL content type: {content_type or 'unknown'}.")
    if not content:
        raise SourceIngestionError("The URL returned an empty response.")

    if content_type == "text/plain":
        try:
            text = content.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = content.decode("utf-8", errors="replace")
        title = filename
    else:
        try:
            html = content.decode("utf-8-sig")
        except UnicodeDecodeError:
            html = content.decode("utf-8", errors="replace")
        parser = _ReadableHTMLParser()
        parser.feed(html)
        text = parser.text
        title = parser.title or filename

    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        raise SourceIngestionError("No readable text was found on this webpage.")
    if len(text) > MAX_SOURCE_TEXT_CHARS:
        raise SourceIngestionError("The extracted webpage text exceeds the 100,000-character per-source limit; it was not truncated.")

    return SourceMaterial(
        source_id=source_id,
        source_name=title[:180],
        source_type="url",
        source_url=validated.url,
        pages_reviewed=1,
        pages_with_text=1,
        pages_without_text=0,
        page_texts=[(1, text)],
    )
