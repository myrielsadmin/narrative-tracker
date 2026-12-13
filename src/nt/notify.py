import httpx


def send_telegram(token: str, chat_id: str, text: str) -> None:
    if not token or not chat_id:
        print(text)
        return
    try:
        httpx.post(f"https://api.telegram.org/bot{token}/sendMessage",
                   json={"chat_id": chat_id, "text": text[:4000]}, timeout=20).raise_for_status()
    except httpx.HTTPError as e:
        raise RuntimeError(f"telegram send failed: {type(e).__name__}: {str(e).replace(token, '***')}") from None
