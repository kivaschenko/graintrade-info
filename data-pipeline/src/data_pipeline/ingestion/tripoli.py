import re
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import httpx

from data_pipeline.contracts import TripoliOffer

_NUMBER = re.compile(r"\d[\d\s.,]*")
_PUBLISHED_AT = re.compile(r"\d{1,2}:\d{2}\s+\d{1,2}\.\d{1,2}\.\d{4}")


def _clean(value: str) -> str:
    return " ".join(value.split())


def _parse_price(text: str) -> tuple[Decimal | None, str | None]:
    currency = None
    lowered = text.lower()
    if "$" in text or "usd" in lowered:
        currency = "USD"
    elif "₴" in text or "грн" in lowered or "uah" in lowered:
        currency = "UAH"
    elif "€" in text or "eur" in lowered:
        currency = "EUR"

    match = _NUMBER.search(text)
    if not match:
        return None, currency

    number = match.group().replace(" ", "")
    if "," in number and "." in number:
        decimal_separator = "," if number.rfind(",") > number.rfind(".") else "."
        thousands_separator = "." if decimal_separator == "," else ","
        number = number.replace(thousands_separator, "").replace(decimal_separator, ".")
    elif "," in number:
        tail = number.rsplit(",", 1)[1]
        number = number.replace(",", "." if len(tail) in (1, 2) else "")
    elif number.count(".") > 1:
        parts = number.split(".")
        number = "".join(parts[:-1]) + "." + parts[-1]

    try:
        amount = Decimal(number)
    except InvalidOperation:
        return None, currency
    return amount, currency


class _ListingTableParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.rows: list[list[tuple[str, list[str]]]] = []
        self._row: list[tuple[str, list[str]]] | None = None
        self._cell_text: list[str] | None = None
        self._cell_links: list[str] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "tr":
            self._row = []
        elif tag in ("td", "th") and self._row is not None:
            self._cell_text = []
            self._cell_links = []
        elif tag == "a" and self._cell_links is not None:
            href = dict(attrs).get("href")
            if href:
                self._cell_links.append(href)

    def handle_data(self, data: str) -> None:
        if self._cell_text is not None:
            self._cell_text.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag in ("td", "th") and self._row is not None and self._cell_text is not None:
            self._row.append((_clean("".join(self._cell_text)), self._cell_links or []))
            self._cell_text = None
            self._cell_links = None
        elif tag == "tr":
            if self._row:
                self.rows.append(self._row)
            self._row = None


def parse_tripoli_listing(
    html: str, base_url: str, extracted_at: datetime | None = None
) -> list[TripoliOffer]:
    parser = _ListingTableParser()
    parser.feed(html)
    timestamp = extracted_at or datetime.now(timezone.utc)
    offers: list[TripoliOffer] = []
    seen_external_ids: set[str] = set()

    for row in parser.rows:
        cells = [text for text, _ in row]
        if len(cells) < 5:
            continue

        offer_url = None
        for _, links in row:
            for link in links:
                candidate = urljoin(base_url, link)
                parsed = urlparse(candidate)
                if parsed.scheme == "https" and parsed.hostname in {
                    "tripoli.land",
                    "www.tripoli.land",
                } and parsed.path.startswith(
                    ("/ua/kupit-zerno/", "/ua/prodat-zerno/")
                ):
                    offer_url = candidate
                    break
            if offer_url:
                break
        if not offer_url:
            continue

        path_parts = [part for part in urlparse(offer_url).path.split("/") if part]
        if not path_parts:
            continue
        external_id = path_parts[-1]
        if external_id in seen_external_ids:
            continue

        # Listing rows contain the publication time, title, seller, location,
        # quantity, and price; tolerate an extra leading date/time cell.
        fields = cells[-6:] if len(cells) >= 6 else ["", *cells]
        published_at = next(
            (match.group() for cell in cells if (match := _PUBLISHED_AT.search(cell))),
            None,
        )
        price_amount, price_currency = _parse_price(fields[-1])
        offer = TripoliOffer(
            external_id=external_id,
            source_url=offer_url,
            title=fields[1] if len(fields) >= 5 else fields[0],
            seller=fields[2] if len(fields) >= 5 else None,
            location=fields[3] if len(fields) >= 5 else None,
            quantity_text=fields[4] if len(fields) >= 5 else None,
            price_amount=price_amount,
            price_currency=price_currency,
            published_at_text=published_at,
            extracted_at=timestamp,
        )
        if offer.title:
            offers.append(offer)
            seen_external_ids.add(external_id)
    return offers


class TripoliParser:
    def __init__(self, base_url: str, timeout_seconds: float, user_agent: str):
        self.base_url = base_url.rstrip("/") + "/"
        self.user_agent = user_agent
        self.client = httpx.AsyncClient(
            timeout=timeout_seconds,
            headers={"User-Agent": user_agent},
            follow_redirects=True,
        )
        self._robots: RobotFileParser | None = None

    async def fetch(self) -> tuple[str, str, datetime]:
        listing_url = self.base_url
        if self._robots is None:
            robots_url = urljoin(self.base_url, "/robots.txt")
            response = await self.client.get(robots_url)
            response.raise_for_status()
            robots = RobotFileParser(robots_url)
            robots.parse(response.text.splitlines())
            self._robots = robots
        if not self._robots.can_fetch(self.user_agent, listing_url):
            raise PermissionError(f"Robots policy disallows fetching {listing_url}")

        response = await self.client.get(listing_url)
        response.raise_for_status()
        return response.text, str(response.url), datetime.now(timezone.utc)

    async def close(self) -> None:
        await self.client.aclose()
