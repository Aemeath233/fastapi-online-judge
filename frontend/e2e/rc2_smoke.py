"""RC2 smoke against an isolated Linux Compose stack and a Mailpit inbox.

Run from the repository root with Playwright Chromium installed.
The stack must contain the demo problem and a disposable administrator.
"""

from __future__ import annotations

import argparse
import collections
import json
import os
import re
import secrets
import time
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import BrowserContext, Page, expect, sync_playwright

DEMO = "/problems/a-plus-b"
API = "/api/v1"
PASSWORD = "rc2-isolated-user-check"
NEW_PASSWORD = "rc2-isolated-user-next"
PYTHON_SOURCE = "a, b = map(int, input().split())\nprint(a + b)\n"


def local_origin(value: str) -> str:
    parsed = urlsplit(value)
    if (
        parsed.scheme not in ("http", "https")
        or parsed.hostname not in ("127.0.0.1", "::1", "localhost")
        or parsed.port is None
        or parsed.path not in ("", "/")
        or parsed.username is not None
        or parsed.query
        or parsed.fragment
    ):
        raise argparse.ArgumentTypeError("Use a loopback origin with an explicit port.")
    return value.rstrip("/")


def fill(page: Page, field: str, value: str) -> None:
    page.locator(f'input[name="{field}"]').fill(value)


def login(page: Page, origin: str, username: str, password: str, next_path: str) -> None:
    page.goto(f"{origin}/login?next={next_path}")
    fill(page, "username", username)
    fill(page, "password", password)
    page.get_by_role("button", name="登录", exact=True).click()
    page.wait_for_url(origin + next_path)


def set_source(page: Page, source: str) -> None:
    editor = page.locator(".monaco-editor").first
    editor.click(position={"x": 146, "y": 43})
    page.keyboard.press("ControlOrMeta+a")
    page.keyboard.insert_text(source)
    expect(editor.locator(".view-lines")).to_contain_text(source.splitlines()[-1])


def read_mail_code(context: BrowserContext, mail: str, email: str, used: set[str]) -> str:
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        found = context.request.get(mail + "/api/v1/search", params={"query": f"to:{email}"})
        assert found.ok, f"Mailpit search returned {found.status}"
        for item in found.json().get("messages", []):
            message_id = item["ID"]
            if message_id in used:
                continue
            message = context.request.get(f"{mail}/api/v1/message/{message_id}")
            assert message.ok, f"Mailpit message returned {message.status}"
            match = re.search(r"(?<!\d)\d{8}(?!\d)", message.json()["Text"])
            if match:
                used.add(message_id)
                return match[0]
        time.sleep(0.4)
    raise AssertionError("Verification email did not arrive in Mailpit.")


def judge_practice(page: Page, origin: str, report: dict) -> None:
    page.goto(origin + DEMO)
    page.locator(".lang-select").click()
    page.get_by_role("option", name="Python 3", exact=True).click()
    set_source(page, PYTHON_SOURCE)
    trial_section = page.get_by_role("region", name="代码运行")
    trial_section.get_by_role("button", name="运行", exact=True).click()
    expect(trial_section.locator('pre[aria-label="实际输出"]')).to_have_text("3", timeout=30000)
    report["checks"].append("linux_worker_sample_output_3")
    trial_section.locator("textarea").fill("19 23")
    trial_section.get_by_role("button", name="运行", exact=True).click()
    expect(trial_section.locator('pre[aria-label="实际输出"]')).to_have_text("42", timeout=30000)
    report["checks"].append("linux_worker_custom_output_42")

    with page.expect_response(
        lambda response: (
            response.url == origin + API + "/submissions" and response.request.method == "POST"
        )
    ) as accepted:
        page.get_by_role("button", name="提交", exact=True).click()
    response = accepted.value
    assert response.status == 202, f"Submit returned {response.status}"
    submission_id = response.json()["submission_id"]
    detail = page.get_by_role("link", name="查看详情", exact=True)
    expect(detail).to_be_visible(timeout=30000)
    expect(page.get_by_text(re.compile(r"通过.*2\s*/\s*2"))).to_be_visible(timeout=35000)
    assert page.url == origin + DEMO
    detail.click()
    page.wait_for_url(f"{origin}/submissions/{submission_id}")
    expect(page.get_by_text("源码", exact=True)).to_be_visible()
    report["submission_id"] = submission_id
    report["checks"].append("linux_worker_submission_ac_2_of_2_and_source")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origin", required=True, type=local_origin)
    parser.add_argument("--mail", required=True, type=local_origin)
    parser.add_argument("--evidence", required=True, type=Path)
    args = parser.parse_args()
    origin = args.origin
    suffix = secrets.token_hex(3)
    username = f"rc2-{suffix}"
    email = f"{username}@example.com"
    seen: set[str] = set()
    responses: collections.Counter[tuple[str, int]] = collections.Counter()
    console: collections.Counter[str] = collections.Counter()
    report: dict = {"checks": [], "page_errors": 0}
    args.evidence.parent.mkdir(parents=True, exist_ok=True)

    def attach(page: Page) -> None:
        def on_response(response) -> None:
            if urlsplit(response.url).path.startswith(API):
                responses[(response.request.method, response.status)] += 1

        def on_page_error(_error) -> None:
            report["page_errors"] += 1

        page.on("response", on_response)
        page.on("pageerror", on_page_error)
        page.on("console", lambda message: console.update([message.type]))

    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            report["browser"] = browser.version
            guest = browser.new_context(
                ignore_https_errors=True, viewport={"width": 390, "height": 844}
            )
            page = guest.new_page()
            attach(page)
            for path, content in (
                ("/", "题库"),
                ("/problems", "题库"),
                ("/contests", "比赛"),
                ("/submissions", "提交记录"),
                ("/rankings", "练习排行榜"),
            ):
                page.goto(origin + path)
                expect(page.locator("main")).to_contain_text(content)
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
            report["checks"].append("anonymous_mobile_public_pages")
            assert guest.request.get(origin + API + "/admin/problems").status == 404
            assert guest.request.get(origin + "/unlisted-static-resource").status == 404
            report["checks"].append("anonymous_admin_and_unknown_static_404")

            user = browser.new_context(
                ignore_https_errors=True, viewport={"width": 1440, "height": 940}
            )
            page = user.new_page()
            attach(page)
            page.goto(origin + "/register")
            fill(page, "username", username)
            fill(page, "nickname", "RC2 测试用户")
            fill(page, "password", PASSWORD)
            fill(page, "confirm_password", PASSWORD)
            fill(page, "email", email)
            page.get_by_role("button", name="发送验证码").click()
            registration_code_at = time.monotonic()
            fill(page, "code", read_mail_code(user, args.mail, email, seen))
            page.get_by_role("button", name="注册", exact=True).click()
            page.wait_for_url(origin + "/")
            assert user.request.get(origin + API + "/users/me").ok
            assert user.request.get(origin + API + "/admin/users").status == 404
            session_cookies = [
                cookie for cookie in user.cookies() if cookie["name"] == "oj_session"
            ]
            assert any(
                item["secure"] and item["httpOnly"] and item["sameSite"] == "Lax"
                for item in session_cookies
            )
            report["checks"].append("smtp_registration_secure_cookie_normal_user_admin_404")
            judge_practice(page, origin, report)
            hidden = guest.request.get(
                origin + API + f"/submissions/{report['submission_id']}/source"
            )
            assert hidden.status == 404
            report["checks"].append("guest_cannot_read_submission_source")

            page.goto(origin + DEMO)
            page.get_by_role("button", name="收藏", exact=True).click()
            expect(page.get_by_role("button", name="已收藏")).to_be_visible()
            page.get_by_role("button", name="加入题单").click()
            page.get_by_label("新题单名称").fill("RC2 练习")
            page.get_by_role("button", name="新建并加入").click()
            expect(page.get_by_role("checkbox", name="RC2 练习")).to_be_checked()
            page.get_by_role("button", name="完成", exact=True).click()
            page.goto(origin + "/profile/problem-lists")
            expect(page.get_by_role("link", name=re.compile(r"RC2 练习"))).to_be_visible()
            page.goto(origin + "/profile")
            expect(page.get_by_text("提交日历")).to_be_visible()
            report["checks"].append("practice_favorite_list_profile")

            page.goto(origin + DEMO)
            solution_title = f"RC2 样例题解 {suffix}"
            page.get_by_role("button", name="题解", exact=True).first.click()
            page.get_by_role("button", name="写题解").click()
            page.get_by_label("标题", exact=True).fill(solution_title)
            page.get_by_label("题解正文（Markdown）").fill("把输入中的两个整数相加。")
            page.get_by_role("button", name="发布题解").click()
            expect(page.get_by_text(solution_title, exact=True)).to_be_visible()
            anon_solution = guest.new_page()
            attach(anon_solution)
            anon_solution.goto(origin + DEMO)
            anon_solution.get_by_role("button", name="题解", exact=True).first.click()
            expect(anon_solution.get_by_text(solution_title, exact=True)).to_be_visible()
            report["checks"].append("effective_ac_allows_solution_and_guest_can_read")

            recovery = browser.new_context(
                ignore_https_errors=True, viewport={"width": 390, "height": 844}
            )
            recovery_page = recovery.new_page()
            attach(recovery_page)
            recovery_page.goto(origin + "/forgot-password")
            fill(recovery_page, "email", email)
            # The same address has a 60-second cooldown across email purposes.
            time.sleep(max(0, 61 - (time.monotonic() - registration_code_at)))
            recovery_page.get_by_role("button", name="发送验证码").click()
            fill(recovery_page, "code", read_mail_code(recovery, args.mail, email, seen))
            fill(recovery_page, "new_password", NEW_PASSWORD)
            fill(recovery_page, "confirm_password", NEW_PASSWORD)
            recovery_page.get_by_role("button", name="重置密码").click()
            recovery_page.wait_for_url(origin + "/login")
            assert user.request.get(origin + API + "/users/me").status == 401
            login(recovery_page, origin, username, NEW_PASSWORD, "/profile")
            expect(recovery_page.get_by_text("提交日历")).to_be_visible()
            report["checks"].append("mobile_email_password_reset_revokes_old_session")

            admin = browser.new_context(
                ignore_https_errors=True, viewport={"width": 1440, "height": 940}
            )
            page = admin.new_page()
            attach(page)
            login(
                page,
                origin,
                os.environ["OJ_RC2_ADMIN_USER"],
                os.environ["OJ_RC2_ADMIN_PASSWORD"],
                "/admin/problems",
            )
            for path, title in (
                ("/admin/problems", "题目管理"),
                ("/admin/contests", "比赛管理"),
                ("/admin/users", "账号管理"),
                ("/admin/ops", "运维"),
                ("/admin/settings", "系统设置"),
            ):
                page.goto(origin + path)
                expect(page.locator("main")).to_contain_text(title)
            assert admin.request.get(origin + API + "/admin/overview").ok
            report["checks"].append("admin_five_entry_points_and_ops_api")
            assert report["page_errors"] == 0
            browser.close()
    finally:
        report["api_responses"] = {
            f"{method} {status}": n for (method, status), n in sorted(responses.items())
        }
        report["console"] = dict(console)
        args.evidence.write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )


if __name__ == "__main__":
    main()
