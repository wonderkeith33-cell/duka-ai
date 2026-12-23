"""Call POST /jobs/run for the Render cron job."""

import os
import sys
import urllib.error
import urllib.request


def main() -> int:
    base_url = os.getenv("APP_BASE_URL", "").rstrip("/")
    token = os.getenv("JOBS_RUN_TOKEN", "")
    if not base_url or not token:
        print("Missing APP_BASE_URL or JOBS_RUN_TOKEN")
        return 1

    url = f"{base_url}/jobs/run"
    request = urllib.request.Request(
        url,
        data=b"",
        method="POST",
        headers={"X-Jobs-Token": token},
    )
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            body = response.read().decode("utf-8", "replace")
            print(f"POST {url} -> {response.status}")
            print(body)
            return 0
    except urllib.error.HTTPError as error:
        body = error.read().decode("utf-8", "replace")
        error.close()
        print(f"POST {url} -> {error.code}")
        print(body)
        return 1
    except urllib.error.URLError as error:
        print(f"POST {url} failed: {error.reason}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
