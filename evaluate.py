"""Run curated incident scenarios against the HTTP interface."""
import json
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path


def post(url, snapshot):
    request = urllib.request.Request(url + "/diagnose", data=json.dumps(snapshot).encode(),
                                     headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=5) as response:
        return json.load(response)


def main():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "app:app", "--port", str(port)],
                            cwd=Path(__file__).resolve().parent, stdout=subprocess.DEVNULL)
    try:
        for _ in range(100):
            if proc.poll() is not None:
                raise RuntimeError("API exited during startup")
            try:
                with urllib.request.urlopen(url + "/openapi.json", timeout=1):
                    break
            except OSError:
                time.sleep(.1)
        cases = json.loads(Path(__file__).with_name("scenarios.json").read_text(encoding="utf-8-sig"))
        for case in cases:
            result = post(url, {"device": "edge-lab", **case["snapshot"]})
            assert result["status"] == case["status"] and result["cause"] == case["cause"], case["name"]
            if result["status"] == "probable":
                assert len({e["source"] for e in result["evidence"]}) >= 2 and result["procedure"]
            assert result["human_review_required"]
            print("PASS",case["name"])
        try:
            post(url, {"device": "", "metrics":{"test":"invalid"}})
        except urllib.error.HTTPError as exc:
            assert exc.code == 422
        else:
            raise AssertionError("Malformed input accepted")
        print(f"{len(cases)} scenarios passed; malformed input rejected.")
    finally:
        proc.terminate()
        proc.wait(timeout=10)


if __name__ == "__main__":
    main()
