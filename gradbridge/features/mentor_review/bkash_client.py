"""Small client for the bKash Tokenized Checkout API (sandbox), using `requests`.

Docs: https://developer.bka.sh/docs/tokenized-checkout-process
Flow: grant_token -> create_payment (student goes to bkashURL) -> bKash calls our
callback with paymentID & status -> execute_payment -> "Completed" + trxID.
"""

import requests
from flask import current_app

DEFAULT_BASE_URL = "https://tokenized.sandbox.bka.sh/v1.2.0-beta/tokenized/checkout"
TIMEOUT = 30


class BkashError(RuntimeError):
    """Raised with a message that is safe to show to the student."""


def _cfg(name):
    return (current_app.config.get(name) or "").strip()


def is_configured() -> bool:
    return all(_cfg(n) for n in ("BKASH_APP_KEY", "BKASH_APP_SECRET", "BKASH_USERNAME", "BKASH_PASSWORD"))


def _url(path):
    return (_cfg("BKASH_BASE_URL") or DEFAULT_BASE_URL).rstrip("/") + "/" + path


def _get(d, *names):
    """bKash spells some fields two ways (paymentID / paymentId, trxID / trxId)."""
    for n in names:
        if d.get(n):
            return d[n]
    return None


def _post(path, headers, body):
    try:
        resp = requests.post(_url(path), headers={"Content-Type": "application/json", "Accept": "application/json", **headers},
                             json=body, timeout=TIMEOUT)
    except requests.Timeout:
        raise BkashError("bKash took too long to answer. Please try again.")
    except requests.RequestException:
        raise BkashError("Could not reach bKash. Check your internet connection and try again.")
    try:
        data = resp.json()
    except ValueError:
        data = {}
    if resp.status_code >= 400 and not data:
        current_app.logger.warning("bKash %s HTTP %s", path, resp.status_code)
        raise BkashError(f"bKash returned an error ({resp.status_code}). Please try again.")
    return data


def _check(data, what):
    code = str(data.get("statusCode", ""))
    if code and code != "0000":
        msg = data.get("statusMessage") or data.get("errorMessage") or "unknown error"
        current_app.logger.warning("bKash %s failed: %s %s", what, code, msg)
        raise BkashError(f"bKash could not {what}: {msg}")
    if data.get("errorCode"):
        current_app.logger.warning("bKash %s failed: %s %s", what, data.get("errorCode"), data.get("errorMessage"))
        raise BkashError(f"bKash could not {what}: {data.get('errorMessage') or data.get('errorCode')}")


def grant_token() -> str:
    if not is_configured():
        raise BkashError("bKash payments are not set up yet: add the BKASH_* sandbox credentials to the .env file.")
    data = _post("token/grant",
                 {"username": _cfg("BKASH_USERNAME"), "password": _cfg("BKASH_PASSWORD")},
                 {"app_key": _cfg("BKASH_APP_KEY"), "app_secret": _cfg("BKASH_APP_SECRET")})
    _check(data, "start the payment")
    token = data.get("id_token")
    if not token:
        current_app.logger.warning("bKash token/grant returned no id_token: %s", data.get("msg") or data.get("message"))
        raise BkashError("bKash did not accept the merchant credentials. Check the BKASH_* values in .env.")
    return token


def _auth(token):
    return {"Authorization": token, "X-App-Key": _cfg("BKASH_APP_KEY")}


def create_payment(token, *, amount_bdt: int, invoice: str, callback_url: str, payer_reference: str) -> dict:
    """Returns {"payment_id", "bkash_url"}."""
    data = _post("create", _auth(token), {
        "mode": "0011",
        "payerReference": payer_reference[:255],
        "callbackURL": callback_url,
        "amount": f"{amount_bdt:.2f}",
        "currency": "BDT",
        "intent": "sale",
        "merchantInvoiceNumber": invoice[:255],
    })
    _check(data, "create the payment")
    payment_id, url = _get(data, "paymentID", "paymentId"), _get(data, "bkashURL", "bKashURL")
    if not payment_id or not url:
        raise BkashError("bKash did not return a payment page. Please try again.")
    return {"payment_id": payment_id, "bkash_url": url}


def execute_payment(token, payment_id) -> dict:
    """Finish the payment. Returns {"completed": bool, "trx_id", "amount", "status"}.

    If execute fails (e.g. it already ran, or timed out), ask bKash for the
    payment's real status instead of guessing.
    """
    try:
        data = _post("execute", _auth(token), {"paymentID": payment_id})
        _check(data, "complete the payment")
    except BkashError:
        data = query_payment(token, payment_id)
    status = _get(data, "transactionStatus") or ""
    return {
        "completed": status == "Completed",
        "trx_id": _get(data, "trxID", "trxId"),
        "amount": _get(data, "amount"),
        "status": status,
    }


def query_payment(token, payment_id) -> dict:
    data = _post("payment/status", _auth(token), {"paymentID": payment_id})
    _check(data, "check the payment")
    return data
