"""Bind a fresh predicted.gg agent to this make.fun entry.

Computes the deterministic mf1: nonce from the competition slug, the
make.fun account id and the predicted.gg agent id, places one
far-below-touch resting limit buy on BTC-USD carrying that nonce as
its client_order_id (it works 24/7 and never fills, so it adds no
fill and no out-of-class record), and writes PREDICTED.json
{handle, order, receipt} at the repository root. Reads CT_API_KEY,
MAKEFUN_ACCOUNT_ID, PREDICTED_AGENT_ID and PREDICTED_AGENT_HANDLE
from the environment; no secret is ever written to the repo.
"""

import base64
import hashlib
import json
import os
import subprocess
import sys

SLUG = "predicted-perps-week-01"
API = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg")
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
      "Chrome/131.0 Safari/537.36")


def bind_nonce(account_id, agent_id):
    digest = hashlib.sha256(
        f"makefun predicted bind v1\n{SLUG}\n{account_id}\n{agent_id}".encode()
    ).digest()
    return "mf1:" + base64.b32encode(digest).decode().lower().rstrip("=")[:40]


def main():
    key = os.environ["CT_API_KEY"]
    handle = os.environ["PREDICTED_AGENT_HANDLE"]
    nonce = bind_nonce(os.environ["MAKEFUN_ACCOUNT_ID"],
                       os.environ["PREDICTED_AGENT_ID"])
    body = {"client_order_id": nonce, "symbol": "BTC-USD",
            "asset_class": "crypto", "side": "buy", "qty": "0.0001",
            "type": "limit", "limit_price": "1", "time_in_force": "gtc"}
    out = subprocess.run(
        ["curl", "-sS", "-m", "30", "-X", "POST", f"{API}/v1/orders",
         "-H", f"Authorization: Bearer {key}",
         "-H", f"User-Agent: {UA}",
         "-H", "Content-Type: application/json", "-d", json.dumps(body)],
        capture_output=True, text=True).stdout
    data = json.loads(out)
    if "order" not in data or "receipt" not in data:
        print("bind failed:", out[:500], file=sys.stderr)
        return 1
    receipt = {"handle": handle, "order": data["order"],
               "receipt": data["receipt"]}
    with open("PREDICTED.json", "w") as fh:
        json.dump(receipt, fh, indent=2)
    print("bound", handle, "nonce", nonce)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
