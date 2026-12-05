import pytest

from app.payments import liqpay


@pytest.mark.parametrize(
    ("configured_url", "expected_url"),
    [
        (
            "https://api.graintrade.info/payments/confirm/liqpay",
            "https://api.graintrade.info/payments/confirm/liqpay",
        ),
        (
            "https://api.graintrade.info/confirm/liqpay",
            "https://api.graintrade.info/payments/confirm/liqpay",
        ),
    ],
)
def test_resolve_callback_url_uses_registered_route(
    monkeypatch, configured_url, expected_url
):
    monkeypatch.setattr(liqpay, "LIQPAY_SERVER_CALLBACK_URL", configured_url)

    assert liqpay._resolve_callback_url() == expected_url


@pytest.mark.parametrize(
    "configured_url",
    [
        "https://api.graintrade.info/confirm/liqpay NOWPAYMENTS_API_KEY=secret",
        "https://api.graintrade.info/other/callback",
        "https://api.graintrade.info/payments/confirm/liqpay?token=secret",
    ],
)
def test_resolve_callback_url_rejects_malformed_configuration(
    monkeypatch, configured_url
):
    monkeypatch.setattr(liqpay, "LIQPAY_SERVER_CALLBACK_URL", configured_url)

    assert liqpay._resolve_callback_url() is None
