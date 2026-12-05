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


def test_append_order_id_preserves_other_result_url_query_parameters():
    result_url = "https://graintrade.info/tariffs?lang=uk&order_id=old#plans"

    assert liqpay._append_order_id(result_url, "new-order") == (
        "https://graintrade.info/tariffs?lang=uk&order_id=new-order#plans"
    )


def test_callback_signature_uses_exact_encoded_data():
    service = liqpay.LiqPayPaymentService(
        public_key="public-key", private_key="private-key"
    )
    encoded_data = "eyJzdGF0dXMiOiJzdWNjZXNzIn0="
    signature = service._generate_signature(encoded_data)

    assert service.verify_callback_signature(encoded_data, signature)
    assert not service.verify_callback_signature(encoded_data + "x", signature)
