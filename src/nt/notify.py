import httpx


def send_telegram(token: str, chat_id: str, text: str) -> None:
    if not token or not chat_id:
        print(text)
        return
    httpx.post(f"https://api.telegram.org/bot{token}/sendMessage",
               json={"chat_id": chat_id, "text": text[:4000]}, timeout=20).raise_for_status()
