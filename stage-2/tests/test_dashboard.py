"""Stage 2 dashboard: GET /dashboard, driven in headless Chromium (Playwright)."""
import pytest

from conftest import FEED, OPS, T1, URL, ok

sync_api = pytest.importorskip("playwright.sync_api")


def tid(name):
    return f'[data-testid="{name}"]'


@pytest.fixture(scope="module")
def browser():
    with sync_api.sync_playwright() as driver:
        b = driver.chromium.launch(channel="chromium")      # full Chromium, as the harness
        yield b
        b.close()


@pytest.fixture
def page(browser):
    context = browser.new_context(base_url=URL)
    p = context.new_page()
    p.set_default_timeout(5000)
    p.foreign = []
    p.on("request", lambda r: p.foreign.append(r.url)
         if not (r.url.startswith(URL) or r.url.startswith(("data:", "blob:", "about:")))
         else None)
    yield p
    context.close()


def fleet_body(n):
    return {"teams": [{"team_id": "t1", "token": T1}],
            "deployments": [{"deployment_id": f"d{i:02}", "team_id": "t1", "criticality": 2,
                             "windows": [0]} for i in range(n)],
            "feed_token": FEED, "scanner_token": "scanner-tok", "ops_token": OPS}


@pytest.fixture
def world(api):
    """30 deployments; each runs plain libz, wren libw and heron libh: 3 exposures each (90)."""
    assert api.reset(fleet_body(30)).status_code == 204
    ok(api.release(version="1.0.0"), 201)
    ok(api.release(version="1.0.0", ecosystem="wren", package="libw"), 201)
    ok(api.release(version="1.0", ecosystem="heron", package="libh"), 201)
    ok(api.advise("P1", severity=95), 201)
    ok(api.advise("W1", package="libw", ecosystem="wren", severity=50), 201)
    ok(api.advise("H1", package="libh", ecosystem="heron", severity=20,
                  ranges=[{"introduced": None, "fixed": "2.0"}]), 201)
    for i in range(30):
        ok(api.scan(f"d{i:02}", packages={"libz": "1.0.0", "wren/libw": "1.0.0",
                                          "heron/libh": "1.0.0" if i % 2 else "1.0"}), 200)
    ok(api.flag("W1", day=1), 200)
    ok(api.release(version="9.0.0", package="other", day=9), 201)      # P1 overdue (fix_by 7)
    return api


def open_dash(page, token):
    page.goto("/dashboard")
    page.fill(tid("dashboard-token"), token)
    page.click(tid("dashboard-open"))


def wait_fleet(page):
    page.locator(f'{tid("summary-day")}:visible').wait_for()


def visible_ids(page, prefix):
    return page.evaluate("""(prefix) => Array.from(document.querySelectorAll('[data-testid]'))
        .filter(e => e.dataset.testid.startsWith(prefix))
        .filter(e => { const s = getComputedStyle(e); const r = e.getBoundingClientRect();
                       return s.display !== 'none' && s.visibility !== 'hidden'
                              && (r.width > 0 || r.height > 0); })
        .map(e => e.dataset.testid)""", prefix)


def rows(page):
    return page.evaluate("""() => Array.from(document.querySelector('[data-testid="exposures"]')
        .children).map(e => e.dataset.testid)""")


def test_dashboard_served_without_token(api):
    r = api.http.get("/dashboard")
    assert r.status_code == 200 and "text/html" in r.headers.get("content-type", "")


def test_nothing_visible_before_open(world, page):
    page.goto("/dashboard")
    page.wait_for_load_state("networkidle")
    assert visible_ids(page, "summary-") == []
    assert visible_ids(page, "exposure-") == []
    assert visible_ids(page, "dashboard-error") == []
    for name in ("dashboard-token", "dashboard-open", "dashboard-refresh"):
        assert page.locator(tid(name)).count() == 1, name
    assert page.foreign == []


@pytest.mark.parametrize("token", ["wrong", FEED, T1, ""])
def test_non_ops_token_shows_error_only(world, page, token):
    open_dash(page, token)
    err = page.locator(f'{tid("dashboard-error")}:visible')
    err.wait_for()
    assert err.inner_text().strip() != ""
    page.wait_for_timeout(300)
    assert visible_ids(page, "summary-") == []
    assert visible_ids(page, "exposure-") == []
    assert page.foreign == []


def test_summary_and_first_50_rows(world, page):
    open_dash(page, OPS)
    wait_fleet(page)
    summary = world.summary()
    for name in ("day", "open_exposures", "overdue", "exploited_open", "risk"):
        shown = page.locator(tid(f"summary-{name.replace('_', '-')}")).inner_text().strip()
        assert shown == str(summary[name]), name
    assert visible_ids(page, "dashboard-error") == []
    want = world.all_exposures(limit=50)
    assert rows(page) == [f"exposure-{e['deployment_id']}/{e['advisory_id']}" for e in want]
    for e in want[:12]:
        row = f"exposure-{e['deployment_id']}/{e['advisory_id']}"
        assert page.locator(tid(f"{row}-package")).inner_text().strip() == \
            f"{e['ecosystem']} {e['package']}"
        assert page.locator(tid(f"{row}-version")).inner_text().strip() == e["version"]
        assert page.locator(tid(f"{row}-due")).inner_text().strip() == str(e["fix_by"])
        state = "exploited" if e["exploited"] else "overdue" if e["overdue"] else "open"
        assert page.locator(tid(f"{row}-state")).inner_text().strip() == state
    assert page.foreign == []


def test_states_all_three(world, page):
    open_dash(page, OPS)
    wait_fleet(page)
    got = {page.locator(tid(f"exposure-d00/{a}-state")).inner_text().strip()
           for a in ("H1", "P1", "W1")}
    assert got == {"open", "overdue", "exploited"}


def test_ecosystem_filter(world, page):
    open_dash(page, OPS)
    wait_fleet(page)
    sel = page.locator(tid("exposures-ecosystem"))
    assert sel.evaluate("e => e.tagName") == "SELECT"
    assert sel.evaluate("e => Array.from(e.options).map(o => o.value)") == \
        ["", "plain", "wren", "heron", "crane"] or \
        sorted(sel.evaluate("e => Array.from(e.options).map(o => o.value)")) == \
        sorted(["", "plain", "wren", "heron", "crane"])
    for eco in ("heron", "crane", "wren", ""):
        sel.select_option(eco)
        want = [f"exposure-{e['deployment_id']}/{e['advisory_id']}"
                for e in world.all_exposures(limit=50, **({"ecosystem": eco} if eco else {}))]
        page.wait_for_function(
            """(n) => document.querySelector('[data-testid="exposures"]').children.length
               === n""", arg=len(want))
        page.wait_for_timeout(200)
        assert rows(page) == want, eco


def test_refresh_keeps_token_and_filter(world, page):
    open_dash(page, OPS)
    wait_fleet(page)
    page.locator(tid("exposures-ecosystem")).select_option("heron")
    page.wait_for_function("""() => document.querySelector('[data-testid="exposures"]')
        .children.length === 30""")
    ok(world.scan("d00", day=10, packages={"libz": "1.0.0", "wren/libw": "1.0.0"}), 200)
    page.click(tid("dashboard-refresh"))
    page.wait_for_function("""() => document.querySelector('[data-testid="exposures"]')
        .children.length === 29""")
    assert page.locator(tid("summary-day")).inner_text().strip() == "10"
    assert page.locator(tid("summary-open-exposures")).inner_text().strip() == \
        str(world.summary()["open_exposures"])
    assert page.locator(tid("exposures-ecosystem")).input_value() == "heron"
    assert page.locator(tid("dashboard-token")).input_value() == OPS


def test_error_then_success(world, page):
    open_dash(page, "wrong")
    page.locator(f'{tid("dashboard-error")}:visible').wait_for()
    page.fill(tid("dashboard-token"), OPS)
    page.click(tid("dashboard-open"))
    wait_fleet(page)
    assert visible_ids(page, "dashboard-error") == []


def test_success_then_error_hides_fleet(world, page):
    open_dash(page, OPS)
    wait_fleet(page)
    page.fill(tid("dashboard-token"), "wrong")
    page.click(tid("dashboard-open"))
    page.locator(f'{tid("dashboard-error")}:visible').wait_for()
    page.wait_for_timeout(300)
    assert visible_ids(page, "summary-") == []
    assert visible_ids(page, "exposure-") == []


def test_ids_with_special_characters(api, page):
    body = fleet_body(1)
    body["deployments"][0]["deployment_id"] = "dep:1.a_b-c"
    assert api.reset(body).status_code == 204
    ok(api.release(version="1.0.0"), 201)
    ok(api.advise("CVE-2026:1.x_y"), 201)
    ok(api.scan("dep:1.a_b-c", packages={"libz": "1.0.0"}), 200)
    open_dash(page, OPS)
    wait_fleet(page)
    assert rows(page) == ["exposure-dep:1.a_b-c/CVE-2026:1.x_y"]
