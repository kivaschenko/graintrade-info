from decimal import Decimal
from io import BytesIO

import polars as pl

from data_pipeline.contracts import TripoliOffer

TRIPOLI_SCHEMA = pl.Schema(
    {
        "external_id": pl.String,
        "source_url": pl.String,
        "title": pl.String,
        "seller": pl.String,
        "location": pl.String,
        "quantity_text": pl.String,
        "price_amount": pl.Decimal(precision=24, scale=6),
        "price_currency": pl.String,
        "published_at_text": pl.String,
        "extracted_at": pl.Datetime(time_zone="UTC"),
    }
)


def parquet_bytes(offers: list[TripoliOffer]) -> bytes:
    rows = []
    for offer in offers:
        row = offer.model_dump()
        row["source_url"] = str(offer.source_url)
        price = row["price_amount"]
        row["price_amount"] = (
            price.quantize(Decimal("0.000001")) if price is not None else None
        )
        rows.append(row)
    frame = pl.DataFrame(rows, schema=TRIPOLI_SCHEMA)
    if not frame.is_empty():
        frame = frame.unique(subset=["external_id"], keep="last", maintain_order=True)
    output = BytesIO()
    frame.write_parquet(output, compression="zstd")
    return output.getvalue()
