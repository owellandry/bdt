import gzip
import json
import sys
import time

from websockets.sync.client import connect

PROGRAM = "6EF8rrecthR5Dkzon8Nwu78hRvfCKubJ14M5uBEwF6P"


def stream(seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        try:
            with connect(
                "wss://api.mainnet-beta.solana.com", open_timeout=10, close_timeout=2
            ) as ws:
                ws.send(
                    json.dumps(
                        dict(
                            jsonrpc="2.0",
                            id=1,
                            method="logsSubscribe",
                            params=[
                                {"mentions": [PROGRAM]},
                                {"commitment": "confirmed"},
                            ],
                        )
                    )
                )
                ack = json.loads(ws.recv(timeout=10))
                if "result" not in ack:
                    raise ValueError(ack)
                while time.monotonic() < end:
                    r = json.loads(ws.recv(timeout=12))["params"]["result"]
                    v = r["value"]
                    if v["err"] is None and v["logs"]:
                        yield (
                            time.time(),
                            r["context"]["slot"],
                            v["signature"],
                            v["logs"],
                        )
        except Exception as exc:
            print("Reconectando", exc, flush=True)
            time.sleep(3)


if __name__ == "__main__":
    with gzip.open(sys.argv[1], "xt", compresslevel=1) as f:
        for i, row in enumerate(stream(int(sys.argv[2]))):
            f.write(json.dumps(row) + "\n")
            if i % 500 == 0:
                f.flush()
                print(i, row[:2], flush=True)
