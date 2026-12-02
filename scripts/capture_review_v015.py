"""用 Chromium 截取 Grant Binder v0.1.5 申报复核页，并记录 DOM 检查结果。"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
from playwright.sync_api import Page, sync_playwright


def _png_size(path: Path) -> tuple[int, int]:
    data = path.read_bytes()[:24]
    return int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")


def _overflow(page: Page) -> dict[str, Any]:
    return page.evaluate("""() => {
      const d = document.documentElement;
      const b = document.body;
      return {scrollWidth: d.scrollWidth, clientWidth: d.clientWidth,
              bodyScrollWidth: b.scrollWidth, innerWidth: window.innerWidth};
    }""")


def _shot(page: Page, path: Path, checks: list[dict[str, Any]], name: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=str(path), full_page=True)
    width, height = _png_size(path)
    overflow = _overflow(page)
    checks.append(
        {
            "name": f"{name} 无横向溢出",
            "ok": overflow["scrollWidth"] <= overflow["clientWidth"] + 1
            and overflow["bodyScrollWidth"] <= overflow["clientWidth"] + 1,
            "detail": overflow,
        }
    )
    checks.append(
        {
            "name": f"{name} 截图已生成",
            "ok": path.exists() and path.stat().st_size > 1000,
            "detail": {
                "path": str(path),
                "width": width,
                "height": height,
                "bytes": path.stat().st_size,
            },
        }
    )


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    digest.update(path.read_bytes())
    return digest.hexdigest().upper()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:8015")
    parser.add_argument("--shots", default="assets/shots")
    parser.add_argument("--evidence", default="assets/evidence/grant-binder-v0.1.5-review-ui.json")
    parser.add_argument("--markdown", default="assets/evidence/grant-binder-v0.1.5-review.md")
    args = parser.parse_args()
    base = args.base.rstrip("/")
    shots = Path(args.shots)
    checks: list[dict[str, Any]] = []
    screenshot_paths: list[str] = []
    review_id = ""

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, executable_path="/opt/browser/chrome")
        context = browser.new_context(viewport={"width": 1280, "height": 900}, device_scale_factor=1)
        page = context.new_page()

        page.goto(f"{base}/app", wait_until="networkidle")
        link = page.locator("a.review-start")
        checks.append({"name": "申请总览有 AI 复核入口", "ok": link.count() == 1, "detail": "a.review-start"})
        if link.count() == 1:
            href = link.get_attribute("href") or ""
            checks.append(
                {
                    "name": "入口指向本申请确认页",
                    "ok": href == "/app/applications/APP-MICRO-2027/review",
                    "detail": href,
                }
            )
        body = page.locator("body").inner_text()
        checks.append({"name": "总览含真实缺件计数", "ok": "2" in body and "缺材料" in body, "detail": "2 缺材料"})
        shot = shots / "grant-binder-v0.1.5-dashboard-1280.png"
        _shot(page, shot, checks, "申请总览 1280")
        screenshot_paths.append(str(shot))

        link.click()
        page.wait_for_url("**/app/applications/APP-MICRO-2027/review")
        page.wait_for_load_state("networkidle")
        consent_text = page.locator("body").inner_text()
        checks.append({"name": "确认页含会发送什么", "ok": "会发送什么" in consent_text, "detail": "scope yes"})
        checks.append({"name": "确认页含不会发送", "ok": "不会发送" in consent_text, "detail": "scope no"})
        checks.append(
            {
                "name": "确认页不显示附件文件名",
                "ok": "07_场地使用证明_滨江馆.txt" not in consent_text,
                "detail": "attachment filename excluded",
            }
        )
        checks.append({"name": "确认页不显示 Key", "ok": "sk-test-v015-1234" not in consent_text, "detail": "key excluded"})
        checks.append(
            {
                "name": "确认页显示核验单落后",
                "ok": "已落后当前申请" in consent_text,
                "detail": "r2 vs r3",
            }
        )
        shot = shots / "grant-binder-v0.1.5-consent-1280.png"
        _shot(page, shot, checks, "确认页 1280")
        screenshot_paths.append(str(shot))

        page.check("input[name='confirm_send']")
        page.locator("form.consent-form button[type='submit']").click()
        page.wait_for_url(re.compile(r".*/app/reviews/grant-review-[0-9a-f]+"))
        page.wait_for_load_state("networkidle")
        review_id = page.url.rstrip("/").rsplit("/", 1)[-1]
        review_text = page.locator("body").inner_text()
        checks.append({"name": "复核页显示高风险", "ok": "高风险" in review_text, "detail": "high"})
        checks.append({"name": "复核页显示不能直接提交", "ok": "不能直接提交" in review_text, "detail": "blocked"})
        checks.append(
            {
                "name": "复核页不出现可以直接提交",
                "ok": "可以直接提交" not in review_text,
                "detail": "unsafe phrase absent",
            }
        )
        checks.append(
            {
                "name": "复核页显示 5 步工具轨迹",
                "ok": review_text.count("application_context") >= 1
                and "blocking_items" in review_text
                and "item_context" in review_text
                and "submission_basis" in review_text,
                "detail": "5-step trace",
            }
        )
        checks.append(
            {
                "name": "复核页含四段标题",
                "ok": all(heading in page.locator("textarea[name='body']").input_value() for heading in ("当前申请", "提交前必须处理", "交给复核人", "边界")),
                "detail": "four sections",
            }
        )
        checks.append({"name": "复核页有可编辑表单", "ok": page.locator("textarea[name='body']").count() == 1, "detail": "textarea"})
        shot = shots / "grant-binder-v0.1.5-review-1280.png"
        _shot(page, shot, checks, "复核页 1280")
        screenshot_paths.append(str(shot))

        title_input = page.locator("input[name='title']")
        body_input = page.locator("textarea[name='body']")
        title_input.fill("申报复核单 · 微光阅读社 · 阻断待处理（人工修订）")
        reviewed_body = body_input.input_value().replace("不能直接提交。", "不能直接提交。经办人已核对 A04/A06 缺件。")
        body_input.fill(reviewed_body)
        page.locator("form[action$='/memo'] button[type='submit']").click()
        page.wait_for_url(re.compile(r".*saved=1"))
        page.wait_for_load_state("networkidle")
        saved_text = page.locator("body").inner_text()
        checks.append({"name": "保存后显示 revision 2", "ok": "revision 2" in saved_text, "detail": "rev2"})
        checks.append({"name": "保存后标题保留", "ok": "人工修订" in saved_text, "detail": "title kept"})
        shot = shots / "grant-binder-v0.1.5-review-saved-1280.png"
        _shot(page, shot, checks, "复核单已保存 1280")
        screenshot_paths.append(str(shot))

        current_body = body_input.input_value()
        with httpx.Client(timeout=10) as client:
            update = client.post(
                f"{base}/app/reviews/{review_id}/memo",
                data={
                    "title": "后台复核人补充",
                    "body": current_body.replace("经办人已核对", "后台复核人补充"),
                    "base_revision": "2",
                },
                follow_redirects=False,
            )
        checks.append({"name": "后台更新 revision 3", "ok": update.status_code == 303, "detail": update.status_code})

        title_input.fill("旧页面这次编辑不能丢")
        body_input.fill("## 当前申请\n旧页面输入\n\n## 提交前必须处理\n- 旧页面动作\n\n## 交给复核人\n旧页面\n\n## 边界\n旧页面")
        page.locator("form[action$='/memo'] button[type='submit']").click()
        page.wait_for_load_state("networkidle")
        stale_text = page.locator("body").inner_text()
        checks.append({"name": "旧页面保存返回 409 文案", "ok": "已在另一个页面更新" in stale_text, "detail": "409"})
        checks.append(
            {
                "name": "409 保留旧页面标题",
                "ok": page.locator("input[name='title']").input_value() == "旧页面这次编辑不能丢",
                "detail": "draft title",
            }
        )
        checks.append(
            {
                "name": "409 保留旧页面正文",
                "ok": "旧页面动作" in page.locator("textarea[name='body']").input_value(),
                "detail": "draft body",
            }
        )
        checks.append(
            {
                "name": "409 显示当前 revision 3",
                "ok": page.locator("input[name='base_revision']").input_value() == "3",
                "detail": "base revision 3",
            }
        )
        shot = shots / "grant-binder-v0.1.5-review-conflict-409-1280.png"
        _shot(page, shot, checks, "旧页面 409 1280")
        screenshot_paths.append(str(shot))

        page.locator("input[name='title']").fill("申报复核单 · 微光阅读社 · 冲突恢复")
        page.locator("textarea[name='body']").fill(reviewed_body)
        page.locator("form[action$='/memo'] button[type='submit']").click()
        page.wait_for_url(re.compile(r".*saved=1"))
        page.wait_for_load_state("networkidle")
        recovered = page.locator("body").inner_text()
        checks.append({"name": "冲突恢复后 revision 4", "ok": "revision 4" in recovered, "detail": "rev4"})
        checks.append({"name": "冲突恢复后标题保留", "ok": "冲突恢复" in recovered, "detail": "recovered title"})
        shot = shots / "grant-binder-v0.1.5-review-recovered-1280.png"
        _shot(page, shot, checks, "冲突恢复 1280")
        screenshot_paths.append(str(shot))

        export = httpx.get(f"{base}/app/reviews/{review_id}/export.md", timeout=10)
        markdown_path = Path(args.markdown)
        markdown_path.parent.mkdir(parents=True, exist_ok=True)
        markdown_path.write_bytes(export.content)
        checks.append(
            {
                "name": "导出 Markdown 真实可读",
                "ok": export.status_code == 200 and "## 工具轨迹" in export.text and "## 边界" in export.text,
                "detail": {"bytes": len(export.content), "sha256": _sha256(markdown_path)},
            }
        )

        mobile = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=1)
        mobile_page = mobile.new_page()
        mobile_page.goto(f"{base}/app/reviews/{review_id}", wait_until="networkidle")
        mobile_text = mobile_page.locator("body").inner_text()
        checks.append({"name": "手机 390 显示四段复核单", "ok": "四段式复核单" in mobile_text, "detail": "390"})
        shot = shots / "grant-binder-v0.1.5-review-390.png"
        _shot(mobile_page, shot, checks, "复核页 390")
        screenshot_paths.append(str(shot))
        mobile.close()
        context.close()
        browser.close()

    all_true = all(item["ok"] for item in checks)
    evidence = {
        "generated_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "base_url": base,
        "review_id": review_id,
        "checks_total": len(checks),
        "checks_true": sum(1 for item in checks if item["ok"]),
        "all_true": all_true,
        "checks": checks,
        "screenshots": screenshot_paths,
        "markdown": {
            "path": args.markdown,
            "sha256": _sha256(Path(args.markdown)),
            "bytes": Path(args.markdown).stat().st_size,
        },
    }
    evidence_path = Path(args.evidence)
    evidence_path.parent.mkdir(parents=True, exist_ok=True)
    evidence_path.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"review_id": review_id, "checks": len(checks), "all_true": all_true}, ensure_ascii=False))
    if not all_true:
        failures = [item["name"] for item in checks if not item["ok"]]
        raise SystemExit("checks failed: " + "; ".join(failures))


if __name__ == "__main__":
    main()
