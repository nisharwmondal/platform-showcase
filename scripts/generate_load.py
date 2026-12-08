import argparse
import concurrent.futures
import time
import urllib.request

def send_request(url):
    try:
        with urllib.request.urlopen(url, timeout=5) as resp:
            return resp.status
    except Exception as e:
        return str(e)

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://localhost:8080/api/work")
    parser.add_argument("--requests", type=int, default=100)
    args = parser.parse_args()

    print(f"Sending {args.requests} requests through Nginx to {args.url}...")
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as executor:
        futures = [executor.submit(send_request, args.url) for _ in range(args.requests)]
        results = [f.result() for f in concurrent.futures.as_completed(futures)]

    print(f"Completed. HTTP 200 count: {results.count(200)}")

