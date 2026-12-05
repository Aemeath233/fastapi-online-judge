"""Browser regression for shared Cookies and local draft conflicts on an isolated stack."""

import argparse
import re
import uuid
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

from playwright.sync_api import Page, expect, sync_playwright

from rc2_smoke import (
    API, DEMO, PYTHON_SOURCE, check_full_markdown, check_live_contest,
    check_problem_list_navigation, judge_practice, local_origin, login, set_source,
)

PASSWORD = "rc2-isolated-user"


def authenticate(api, origin, name, *, register=False):
    csrf = api.get("/api/v1/auth/csrf").json()["csrf_token"]
    route = "register" if register else "login"
    response = api.post(
        f"/api/v1/auth/{route}",
        headers={"Origin": origin, "X-CSRF-Token": csrf},
        data={"username": name, "password": PASSWORD},
    )
    assert response.status == (201 if register else 200), response.status


def editor(page: Page):
    return page.locator(".monaco-editor .view-lines").first


def main(origin: str, *, indexeddb: bool = False):
    if urlsplit(origin).hostname not in {"127.0.0.1", "localhost", "::1"}:
        raise ValueError("This regression writes fixture data and requires a local isolated OJ.")
    suffix = uuid.uuid4().hex[:7]
    with sync_playwright() as browser_api:
        browser = browser_api.chromium.launch()
        context = browser.new_context(base_url=origin)
        if indexeddb:
            context.add_init_script("Object.defineProperty(navigator, 'locks', { value: undefined })")
        first, second = context.new_page(), context.new_page()
        a, b = "r2a_" + suffix, "r2b_" + suffix
        authenticate(context.request, origin, b, register=True)
        authenticate(context.request, origin, a, register=True)
        first.goto("/problems/a-plus-b")
        second.goto("/problems/a-plus-b")
        expect(editor(first)).to_be_visible()
        expect(editor(second)).to_be_visible()
        key = first.evaluate("""async () => {
          const response = await fetch('/api/v1/auth/me');
          const { user } = await response.json();
          const problem = await (await fetch('/api/v1/problems/a-plus-b')).json();
          return 'oj:draft:v2:' + user.id + ':' + problem.id + ':cpp17:practice';
        }""")
        if indexeddb:
            assert first.evaluate("typeof navigator.locks") == "undefined"
            first.evaluate("""() => new Promise((ready, reject) => {
              const request = indexedDB.open('oj-draft-lock', 1);
              request.onupgradeneeded = () => request.result.createObjectStore('locks');
              request.onerror = () => reject(request.error);
              request.onsuccess = () => {
                const transaction = request.result.transaction('locks', 'readwrite');
                transaction.oncomplete = () => request.result.close();
                transaction.onabort = () => reject(transaction.error);
                const store = transaction.objectStore('locks');
                let held = true;
                window.testRelease = () => { held = false };
                const keepAlive = () => {
                  if (held) store.get('e2e-barrier').onsuccess = keepAlive;
                };
                keepAlive();
                ready();
              };
            })""")
        else:
            first.evaluate("""key => new Promise(ready => {
              void navigator.locks.request(key, () => new Promise(release => {
                window.testRelease = release;
                ready();
              }));
            })""", key)
        set_source(first, "first_tab_source")
        set_source(second, "second_tab_source")
        first.wait_for_function("""key => Object.keys(localStorage)
          .filter(item => item.startsWith('oj:draft-recovery:' + key + ':')).length === 2""", arg=key)
        first.evaluate("window.testRelease()")
        for _ in range(40):
            if first.get_by_text("其他标签页保存了不同的代码。").is_visible():
                conflicted, winning = first, second
                break
            if second.get_by_text("其他标签页保存了不同的代码。").is_visible():
                conflicted, winning = second, first
                break
            first.wait_for_timeout(100)
        else:
            raise AssertionError("Expected one conflicting draft")
        winning_code = winning.evaluate("key => localStorage.getItem(key)", key)
        assert winning_code in ("first_tab_source", "second_tab_source")
        losing_code = "first_tab_source" if winning_code == "second_tab_source" else "second_tab_source"
        expect(editor(conflicted)).to_contain_text(losing_code)
        third = context.new_page()
        third.goto("/problems/a-plus-b")
        expect(editor(third)).to_contain_text(losing_code)
        expect(third.get_by_text("其他标签页保存了不同的代码。")).to_be_visible()
        set_source(conflicted, "newer_conflicted_source")
        conflicted.wait_for_function("""key =>
          Object.keys(localStorage).some(item => item.startsWith('oj:draft-recovery:' + key + ':')
            && JSON.parse(localStorage.getItem(item))?.source === 'newer_conflicted_source')
        """, arg=key)
        third.get_by_role("button", name="使用另一页的代码").click()
        expect(editor(third)).to_contain_text(winning_code)
        third.close()
        losing_code = "newer_conflicted_source"
        conflicted.reload()
        expect(editor(conflicted)).to_contain_text(losing_code)
        expect(conflicted.get_by_text("其他标签页保存了不同的代码。")).to_be_visible()
        conflicted.get_by_role("button", name="使用另一页的代码").click()
        expect(editor(conflicted)).to_contain_text(winning_code)
        print(f"PASS {'IndexedDB' if indexeddb else 'Web Locks'} conflict, third-tab isolation, reload and resolution")

        first.goto("/settings")
        expect(first.get_by_role("button", name="保存资料")).to_be_visible()
        first.locator("input").filter(visible=True).nth(1).fill("previous-account-only")
        writes = []
        def switch_before_write(route):
            writes.append(route.request.method)
            if len(writes) == 1:
                authenticate(context.request, origin, b)
            route.continue_()
        first.route("**/api/v1/users/me", lambda route: (
            switch_before_write(route) if route.request.method == "PATCH" else route.continue_()
        ))
        first.get_by_role("button", name="保存资料").click()
        expect(first.locator("summary.whoami")).to_have_attribute("title", b)
        expect(first.locator("input").nth(1)).to_have_value(b)
        me = context.request.get("/api/v1/users/me").json()["user"]
        assert len(writes) == 1
        assert me["username"] == b and me["nickname"] != "previous-account-only"
        print("PASS stale write rejected after a real Cookie switch; changes did not reach new account")

        guest_context = browser.new_context(base_url=origin)
        guest_context.add_init_script("Object.defineProperty(navigator, 'locks', { value: undefined })")
        guest = guest_context.new_page()
        guest.goto("/problems/a-plus-b")
        set_source(guest, "guest_source_before_login")
        guest.get_by_role("link", name="登录后提交").click()
        guest.wait_for_url(lambda url: urlsplit(url).path == "/login")
        guest.reload()
        guest.get_by_role("textbox", name="用户名").fill(a)
        guest.locator('input[type="password"]').fill(PASSWORD)
        guest.get_by_role("button", name="登录", exact=True).click()
        guest.wait_for_url("**/problems/a-plus-b")
        expect(editor(guest)).to_contain_text("guest_source_before_login")
        guest.wait_for_function("""() => Object.keys(localStorage).some(
          key => key.startsWith('oj:draft:v2:') &&
            !key.startsWith('oj:draft:v2:anon:') &&
            localStorage.getItem(key) === 'guest_source_before_login'
        )""")
        print("PASS login reload retained the anonymous draft and IndexedDB fallback committed it")

        guest.locator("summary.whoami").click()
        guest.get_by_role("button", name="退出登录", exact=True).click()
        expect(guest.locator("summary.whoami")).to_have_count(0)
        guest.goto(DEMO)
        set_source(guest, "guest_conflicting_source")
        guest.get_by_role("link", name="登录后提交").click()
        guest.wait_for_url(lambda url: urlsplit(url).path == "/login")
        guest.get_by_role("textbox", name="用户名").fill(a)
        guest.locator('input[type="password"]').fill(PASSWORD)
        guest.get_by_role("button", name="登录", exact=True).click()
        guest.wait_for_url("**" + DEMO)
        restore = guest.get_by_role("button", name="恢复登录前的草稿", exact=True)
        expect(editor(guest)).to_contain_text("guest_source_before_login")
        expect(restore).to_be_visible()
        guest.reload()
        expect(editor(guest)).to_contain_text("guest_source_before_login")
        expect(restore).to_be_visible()

        authenticate(guest_context.request, origin, b)
        guest.reload()
        expect(guest.locator("summary.whoami")).to_have_attribute("title", b)
        expect(editor(guest)).not_to_contain_text("guest_conflicting_source")
        expect(restore).to_have_count(0)

        authenticate(guest_context.request, origin, a)
        guest.reload()
        expect(restore).to_be_visible()
        guest.locator(".lang-select").click()
        guest.get_by_role("option", name="Python 3", exact=True).click()
        expect(editor(guest)).to_contain_text("import sys")
        expect(restore).to_have_count(0)
        guest.locator(".lang-select").click()
        guest.get_by_role("option", name="C++17", exact=True).click()
        restore.click()
        expect(editor(guest)).to_contain_text("guest_conflicting_source")
        guest.wait_for_function("key => localStorage.getItem(key) === 'guest_conflicting_source'", arg=key)
        guest.reload()
        expect(editor(guest)).to_contain_text("guest_conflicting_source")
        expect(restore).to_have_count(0)
        print("PASS login conflict survives refresh, belongs to the first account and respects language selection")

        guest.evaluate("""() => {
          const write = Storage.prototype.setItem;
          Storage.prototype.setItem = function (key, value) {
            if (key.startsWith('oj:draft')) throw new DOMException('full', 'QuotaExceededError');
            return write.call(this, key, value);
          };
        }""")
        set_source(guest, "unsaved_when_storage_fails")
        expect(guest.get_by_text("草稿保存失败，离开前请复制源码。")).to_be_visible()
        assert guest.evaluate("""() => {
          const event = new Event('beforeunload', { cancelable: true });
          window.dispatchEvent(event);
          return event.defaultPrevented;
        }""")
        guest.once("dialog", lambda dialog: dialog.dismiss())
        guest.get_by_role("link", name="排行榜").click()
        expect(editor(guest)).to_contain_text("unsaved_when_storage_fails")
        print("PASS failed storage protected an unsaved draft from leaving")
        browser.close()


def headers(api, origin):
    csrf = api.get(API + "/auth/csrf").json()["csrf_token"]
    return {"Origin": origin, "X-CSRF-Token": csrf}


def check_version_refresh(admin, player, origin, slug):
    path = "/problems/" + slug
    problem = player.request.get(API + path).json()
    player.goto(path)
    player.locator(".lang-select").click()
    player.get_by_role("option", name="Python 3", exact=True).click()
    set_source(player, PYTHON_SOURCE)
    trial = player.get_by_role("region", name="代码运行")
    trial.locator("textarea").fill("19 23")
    admin_headers = headers(admin, origin)

    def publish(text):
        created = admin.post(
            API + f"/admin/problems/{problem['id']}/versions", headers=admin_headers, data={},
        )
        assert created.status == 201, created.status
        version_path = API + "/admin/versions/" + created.json()["id"]
        assert admin.patch(version_path, headers=admin_headers, data={"statement_md": text}).ok
        assert admin.post(version_path + "/publish", headers=admin_headers).ok

    for action, endpoint, text in (
        ("提交", API + "/submissions", "题面更新一"),
        ("运行", API + path + "/trial-runs", "题面更新二"),
    ):
        publish(text)
        with player.expect_response(lambda response: urlsplit(response.url).path == endpoint
                                    and response.request.method == "POST") as rejected:
            player.get_by_role("button", name=action, exact=True).click()
        assert rejected.value.status == 409
        assert rejected.value.json()["code"] == "PROBLEM_VERSION_CHANGED"
        expect(player.get_by_role("button", name="提交", exact=True)).to_be_disabled()
        refresh = player.get_by_role("button", name="更新题面", exact=True)
        refresh.click()
        expect(player.locator(".problem-statement")).to_contain_text(text)
        expect(editor(player)).to_contain_text(PYTHON_SOURCE.splitlines()[-1])
        expect(trial.locator("textarea")).to_have_value("19 23")
        expect(refresh).to_have_count(0)

    trial.get_by_role("button", name="运行", exact=True).click()
    expect(trial.locator('pre[aria-label="实际输出"]')).to_have_text("42", timeout=30000)
    player.get_by_role("button", name="提交", exact=True).click()
    expect(player.get_by_text(re.compile(r"通过.*2\s*/\s*2"))).to_be_visible(timeout=35000)
    print("PASS both version conflicts refresh in place; code and custom input survive; rerun and submission pass")


def check_late_contest(context, origin, admin, user, suffix):
    api = context.request
    authenticate(api, origin, admin)
    admin_headers = headers(api, origin)
    problem = api.get(API + DEMO).json()
    now = datetime.now(UTC)
    result = api.post(API + "/admin/contests", headers=admin_headers, data={
        "title": "RC2 late identity " + suffix,
        "start_at": (now - timedelta(minutes=1)).isoformat(),
        "end_at": (now + timedelta(minutes=8)).isoformat(),
        "registration_open_at": (now - timedelta(minutes=2)).isoformat(),
        "allowed_languages": ["python3"],
        "problems": [{"problem_id": problem["id"], "version_id": problem["version"]["id"], "label": "A"}],
    })
    assert result.status == 201, result.status
    path = "/contests/" + result.json()["id"]
    assert api.post(API + "/admin" + path + "/publish", headers=admin_headers).ok
    accepted = api.post(API + path + "/submissions",
                        headers={**admin_headers, "Idempotency-Key": uuid.uuid4().hex},
                        data={"problem_label": "A", "language_key": "python3", "source_code": PYTHON_SOURCE})
    assert accepted.status == 202, accepted.status
    row = path + "/submissions/" + accepted.json()["submission_id"]

    for path_suffix in ("/problems/A", "/submissions"):
        assert api.get(API + path + path_suffix).ok
    pages = [context.new_page(), context.new_page()]
    for page, path_suffix in zip(pages, ("/problems/A", "/submissions"), strict=True):
        target = API + path + path_suffix
        # Simulate a transport which completes an old request despite cancellation.
        page.add_init_script("""
          (() => {
            const fetchReal = window.fetch.bind(window);
            const path = TARGET;
            let held = false;
            window.fetch = async (url, options) => {
              if (held || new URL(url, location.href).pathname !== path) return fetchReal(url, options);
              held = true;
              const response = await fetchReal(url, { ...options, signal: undefined });
              window.oldStatus = response.status;
              window.oldPayload = await response.clone().json();
              await new Promise(resolve => { window.releaseOld = resolve; });
              return response;
            };
          })();
        """.replace("TARGET", repr(target)))
        page.goto(path + path_suffix)
        page.wait_for_function("window.oldStatus === 200 && !!window.releaseOld")
    assert pages[0].evaluate("window.oldPayload.title") == problem["title"]
    assert pages[1].evaluate("window.oldPayload.items.length") == 1

    switch = context.new_page()
    switch.goto("/")
    # Switch the shared Cookie directly so guarded routes stay mounted through
    # the identity transition. Broadcast the same signal as a successful login.
    authenticate(api, origin, user)
    switch.evaluate("localStorage.setItem('oj:auth:changed', crypto.randomUUID())")
    expect(pages[0].get_by_text("未报名该比赛", exact=True)).to_be_visible()
    expect(pages[1].get_by_text("暂无提交", exact=True)).to_be_visible()
    for page in pages:
        page.evaluate("window.releaseOld()")
        page.evaluate("() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))")
    expect(pages[0].get_by_text("未报名该比赛", exact=True)).to_be_visible()
    expect(editor(pages[0])).to_have_count(0)
    expect(pages[1].locator(f'a[href="{row}"]')).to_have_count(0)
    expect(pages[1].get_by_text("暂无提交", exact=True)).to_be_visible()
    print("PASS real old contest responses arrive after account switch; no old statement or submission leaks into new view")


def check_site(origin, admin):
    suffix = uuid.uuid4().hex[:7]
    username = "r2site_" + suffix
    with sync_playwright() as browser_api:
        browser = browser_api.chromium.launch()
        guest = browser.new_context(base_url=origin, viewport={"width": 390, "height": 844})
        user = browser.new_context(base_url=origin, viewport={"width": 1440, "height": 940})
        management = browser.new_context(base_url=origin, viewport={"width": 1440, "height": 940})
        page_errors = []

        def new_page(context):
            page = context.new_page()
            page.on("pageerror", lambda error: page_errors.append(str(error)))
            return page

        anonymous, player, administrator = map(new_page, (guest, user, management))
        for path, heading in (
            ("/", "题库"), ("/problems", "题库"), ("/contests", "比赛"),
            ("/submissions", "提交记录"), ("/rankings", "练习排行榜"),
        ):
            anonymous.goto(path)
            expect(anonymous.locator("main")).to_contain_text(heading)
            assert anonymous.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"), path
        assert guest.request.get(API + "/admin/users").status == 404
        authenticate(user.request, origin, username, register=True)
        user.clear_cookies()
        login(player, origin, username, PASSWORD, "/settings")
        expect(player.get_by_role("button", name="保存资料")).to_be_visible()
        check_problem_list_navigation(player, origin)
        report = {"checks": []}
        judge_practice(player, origin, report)
        assert len(report["checks"]) == 3
        assert guest.request.get(API + f"/submissions/{report['submission_id']}/source").status == 404
        print("PASS mobile public pages, profile settings, list failure/retry/back, sample, custom input and AC detail")

        player.goto(DEMO)
        player.get_by_role("button", name="收藏", exact=True).click()
        expect(player.get_by_role("button", name="已收藏")).to_be_visible()
        player.get_by_role("button", name="加入题单").click()
        player.get_by_label("新题单名称").fill("RC2 练习")
        player.get_by_role("button", name="新建并加入").click()
        expect(player.get_by_role("checkbox", name="RC2 练习")).to_be_checked()
        player.get_by_role("button", name="完成", exact=True).click()
        player.goto("/profile/problem-lists")
        expect(player.get_by_role("link", name=re.compile("RC2 练习"))).to_be_visible()
        player.goto("/profile")
        expect(player.get_by_text("提交日历")).to_be_visible()
        player.goto(DEMO)
        solution = f"RC2 浏览器题解 {suffix}"
        player.get_by_role("button", name="题解", exact=True).first.click()
        player.get_by_role("button", name="写题解").click()
        player.get_by_label("标题", exact=True).fill(solution)
        player.get_by_label("题解正文（Markdown）").fill("把输入中的两个整数相加。")
        player.get_by_role("button", name="发布题解").click()
        expect(player.get_by_text(solution, exact=True)).to_be_visible()
        anonymous.goto(DEMO)
        anonymous.get_by_role("button", name="题解", exact=True).first.click()
        expect(anonymous.get_by_text(solution, exact=True)).to_be_visible()

        login(administrator, origin, admin, PASSWORD, "/admin/problems")
        for path, title in (
            ("/admin/problems", "题目管理"), ("/admin/contests", "比赛管理"),
            ("/admin/users", "账号管理"), ("/admin/ops", "运维"), ("/admin/settings", "系统设置"),
        ):
            administrator.goto(path)
            expect(administrator.locator("main")).to_contain_text(title)
        assert management.request.get(API + "/admin/overview").ok
        print("PASS favorites, custom list, calendar, solution author and guest, all five admin entries")
        check_full_markdown(administrator, player, origin, suffix)
        player.set_viewport_size({"width": 1440, "height": 940})
        check_version_refresh(management.request, player, origin, f"rc2-markdown-{suffix}")
        check_late_contest(browser.new_context(base_url=origin), origin, admin, username, suffix)
        check_live_contest(administrator, player, origin, suffix)
        assert not page_errors, page_errors
        print("PASS contest signup/cancel/start/AC/board refresh and Markdown import/preview/publish")
        browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--origin", type=local_origin, required=True)
    parser.add_argument("--site", metavar="LOCAL_ADMIN", help="Run broad browser flows with a disposable admin")
    parser.add_argument("--indexeddb", action="store_true", help="Disable Web Locks in the two editor tabs")
    args = parser.parse_args()
    if args.site:
        check_site(args.origin, args.site)
    else:
        main(args.origin, indexeddb=args.indexeddb)
