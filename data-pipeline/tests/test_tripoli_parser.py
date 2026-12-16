from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

from data_pipeline.ingestion.tripoli import parse_tripoli_listing

FIXTURE = Path(__file__).parent / "fixtures" / "tripoli_listing.html"


def test_tripoli_listing_extracts_and_normalizes_public_offer_rows() -> None:
    extracted_at = datetime(2026, 12, 12, tzinfo=timezone.utc)

    offers = parse_tripoli_listing(
        FIXTURE.read_text(), "https://tripoli.land/", extracted_at
    )

    assert len(offers) == 2
    assert offers[0].external_id.endswith(
        "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
    )
    assert offers[0].title == "Test wheat offer"
    assert offers[0].quantity_text == "7 000"
    assert offers[0].price_amount == Decimal("110")
    assert offers[0].price_currency == "USD"
    assert offers[0].published_at_text == "16:17 11.12.2026"
    assert offers[0].extracted_at == extracted_at
    assert offers[1].price_amount is None
    assert offers[1].price_currency is None


def test_tripoli_parser_ignores_external_links_and_header_rows() -> None:
    html = """
    <table>
      <tr><th>Title</th></tr>
      <tr><td>Unsafe</td><td><a href="https://elsewhere.example/offer">1</a></td>
        <td>seller</td><td>region</td><td>10</td></tr>
    </table>
    """

    assert parse_tripoli_listing(html, "https://tripoli.land/") == []


def test_tripoli_parser_deduplicates_repeated_source_ids() -> None:
    row = """
    <tr><td>12:00 01.01.2026</td><td>Test offer</td><td>Seller</td>
    <td>Region</td><td>10</td>
    <td><a href="/ua/kupit-zerno/wheat/same-id">10 USD</a></td></tr>
    """
    html = f"<table>{row}{row}</table>"

    offers = parse_tripoli_listing(html, "https://tripoli.land/")

    assert len(offers) == 1


def test_tripoli_parser_handles_listing_rows_without_a_publication_time() -> None:
    html = """
    <table><tr><td>Test offer</td><td>Seller</td><td>Region</td><td>10</td>
    <td><a href="/ua/kupit-zerno/wheat/test-offer-id">25 USD</a></td></tr></table>
    """

    offers = parse_tripoli_listing(html, "https://tripoli.land/")

    assert len(offers) == 1
    assert offers[0].title == "Test offer"
    assert offers[0].seller == "Seller"
    assert offers[0].location == "Region"
    assert offers[0].published_at_text is None
