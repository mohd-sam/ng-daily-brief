import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeoutError

LOGIN_URL = "https://lms.ng.edu.eg/en/Home/Login"
PARENT_URL = "https://lms.ng.edu.eg/en/Parent"
INBOX_URL = "https://lms.ng.edu.eg/en/Message/Message"

CHILDREN = [
    {"name": "Darine", "class": "7B", "uid": "4136", "sid": "1961"},
    {"name": "Adham", "class": "7C", "uid": "4133", "sid": "1962"},
]

DATA_DIR = Path("data")
LATEST_JSON = DATA_DIR / "latest.json"


def safe_text(page, limit=4000):
    try:
        text = page.inner_text("body")
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        return "\n".join(lines)[:limit]
    except Exception as exc:
        return f"[error reading page: {exc}]"


def login(page, username: str, password: str) -> None:
    page.goto(LOGIN_URL, wait_until="networkidle", timeout=60000)

    user_input = page.locator(
        'input[type="email"], input[name*="user" i], input[name*="email" i], '
        'input[id*="user" i], input[id*="email" i], input[type="text"]'
    ).first
    pass_input = page.locator('input[type="password"]').first

    user_input.wait_for(state="visible", timeout=20000)
    user_input.fill(username)
    pass_input.fill(password)

    submit = page.locator(
        'button[type="submit"], input[type="submit"], button:has-text("Login"), '
        'button:has-text("Sign in"), button:has-text("Sign In")'
    ).first
    if submit.count() > 0:
        submit.click()
    else:
        pass_input.press("Enter")

    page.wait_for_load_state("networkidle", timeout=60000)

    if "login" in page.url.lower():
        raise RuntimeError(
            "Still on login page after submitting credentials. "
            "Check LMS_USERNAME / LMS_PASSWORD secrets or login form selectors."
        )


def collect_child_links(page, child: dict) -> dict:
    uid = child["uid"]
    sid = child["sid"]
    pages_to_check = {
        "StudentWall": f"https://lms.ng.edu.eg/en/Parent/StudentWall?UID={uid}&SID={sid}",
        "LatestUpdates": f"https://lms.ng.edu.eg/en/Parent/LatestUpdates?UID={uid}&SID={sid}",
        "WeeklyPlan": f"https://lms.ng.edu.eg/en/Parent/WeeklyPlan?UID={uid}&SID={sid}",
    }
    results = {}
    for label, url in pages_to_check.items():
        try:
            page.goto(url, wait_until="networkidle", timeout=45000)
            results[label] = {
                "url": page.url,
                "status": "ok" if "login" not in page.url.lower() else "redirected_to_login",
                "excerpt": safe_text(page, limit=2500),
            }
        except PlaywrightTimeoutError:
            results[label] = {"url": url, "status": "timeout", "excerpt": ""}
        except Exception as exc:
            results[label] = {"url": url, "status": f"error: {exc}", "excerpt": ""}
    return results


def main() -> int:
    username = os.environ.get("LMS_USERNAME", "").strip()
    password = os.environ.get("LMS_PASSWORD", "").strip()
    if not username or not password:
        print("Missing LMS_USERNAME or LMS_PASSWORD environment variables.", file=sys.stderr)
        return 1

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    snapshot = {
        "scanned_at_utc": datetime.now(timezone.utc).isoformat(),
        "parent_home": {},
        "inbox": {},
        "children": {},
    }

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1280, "height": 900})
        page = context.new_page()

        print("Logging into NG LMS...")
        login(page, username, password)
        print(f"Logged in. Current URL: {page.url}")

        print("Checking Parent Home...")
        page.goto(PARENT_URL, wait_until="networkidle", timeout=45000)
        snapshot["parent_home"] = {
            "url": page.url,
            "excerpt": safe_text(page, limit=3000),
        }

        print("Checking Parent Inbox...")
        page.goto(INBOX_URL, wait_until="networkidle", timeout=45000)
        snapshot["inbox"] = {
            "url": page.url,
            "excerpt": safe_text(page, limit=3000),
        }

        for child in CHILDREN:
            print(f"Scanning {child['name']} ({child['class']})...")
            snapshot["children"][child["name"]] = collect_child_links(page, child)

        browser.close()

    LATEST_JSON.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Saved snapshot to {LATEST_JSON}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
