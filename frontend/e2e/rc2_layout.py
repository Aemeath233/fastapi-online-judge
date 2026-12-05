"""Exercise statement validation, mobile rendering and leaving the admin editor."""

import argparse
import uuid
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

from rc2_second import authenticate


def main(origin: str, admin: str) -> None:
    if urlsplit(origin).hostname not in {"127.0.0.1", "localhost", "::1"}:
        raise ValueError("Use an isolated local OJ.")
    md = "\n\n".join((
        "# 版面检查",
        "- 第一项\n- 第二项",
        "> 一段引用",
        "| 公式 | 说明 |\n| --- | --- |\n| $a+b$ | " + "long unbroken text " * 12 + " |",
        "~~~python\nprint('" + "a" * 256 + "')\n~~~",
        "[[samples]]",
        "## 样例后说明",
    ))
    with sync_playwright() as api:
        browser = api.chromium.launch()
        context = browser.new_context(base_url=origin, viewport={"width": 1280, "height": 850})
        client = context.request
        authenticate(client, origin, admin)
        csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]
        headers = {"X-CSRF-Token": csrf, "Origin": origin}
        created = client.post("/api/v1/admin/problems", headers=headers, data={
            "title": "题面排版回归",
            "slug": "rc2-layout-" + uuid.uuid4().hex[:8],
            "difficulty": "easy",
            "visibility": "private",
        })
        assert created.status == 201, created.status
        problem = created.json()
        url = f"/api/v1/admin/versions/{problem['draft_version']['id']}"
        body = {
            "statement_md": md,
            "samples": [{"input": "2 3", "output": "5", "explanation": "**相加**得到 $2+3=5$。"}],
        }
        saved = client.patch(url, headers=headers, data=body)
        assert saved.status == 200, saved.status
        bad = client.patch(url, headers=headers, data={"statement_md": md + "\n\n> [[samples]]"})
        assert bad.status == 422, bad.status
        assert client.get(url).json()["statement_md"] == md
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(f"/admin/problems/{problem['id']}")
        expect(page.locator(".statement-field textarea")).to_have_value(md)
        page.get_by_role("button", name="预览题面").click()
        preview = page.locator(".problem-statement")
        expect(preview.locator(".katex")).to_have_count(2)
        assert preview.evaluate("""root => {
          const sample = root.querySelector('.sample-section');
          return !!(sample.compareDocumentPosition(root.querySelector('h2:last-of-type')) & 4)
             || root.lastElementChild.textContent.includes('样例后说明');
        }""")
        expect(preview.locator("table")).to_be_visible()
        expect(preview.locator("blockquote")).to_be_visible()
        expect(preview.locator("ul li")).to_have_count(2)
        page.set_viewport_size({"width": 390, "height": 844})
        assert page.evaluate("document.documentElement.scrollWidth === window.innerWidth")
        assert preview.locator(".markdown pre").evaluate("(pre) => pre.scrollWidth > pre.clientWidth")
        page.get_by_role("button", name="编辑正文", exact=True).click()
        page.locator(".statement-field textarea").fill(md + "\n\n未保存")
        page.once("dialog", lambda dialog: dialog.dismiss())
        page.get_by_role("button", name="返回列表").click()
        expect(page.locator(".statement-field textarea")).to_have_value(md + "\n\n未保存")
        page.once("dialog", lambda dialog: dialog.accept())
        page.get_by_role("button", name="返回列表").click()
        expect(page.get_by_role("heading", name="题目管理", exact=True)).to_be_visible()
        assert client.get(url).json()["statement_md"] == md
        assert errors == [], errors
        print("PASS sample formula, mobile table/code, invalid marker, cancel/confirm navigation.")
        browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--origin", required=True)
    parser.add_argument("--admin", required=True)
    args = parser.parse_args()
    main(args.origin.rstrip("/"), args.admin)
