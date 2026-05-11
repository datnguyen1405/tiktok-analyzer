"""
TikTok Creator Analyzer — Scraper Module
Lấy public data từ TikTok profile, ước tính affiliate performance.
"""

import json
import re
import time
from datetime import datetime
from playwright.sync_api import sync_playwright

# ─── Benchmark thị trường TikTok Vietnam ───────────────────────────────────────
BENCHMARKS = {
    "ctr_low":  0.012,   # 1.2%  — content thường
    "ctr_avg":  0.025,   # 2.5%  — average
    "ctr_high": 0.040,   # 4.0%  — content tốt
    "cvr_low":  0.008,   # 0.8%  — conversion thấp
    "cvr_avg":  0.015,   # 1.5%  — average
    "cvr_high": 0.028,   # 2.8%  — high-converting
    "avg_order_vnd": 195_000,   # Giá trung bình đơn hàng TikTok Shop VN
    "commission_rate": 0.058,   # 5.8% hoa hồng trung bình
    "good_er": 3.0,      # Engagement rate tốt (%)
    "great_er": 6.0,     # Engagement rate rất tốt (%)
}


# ─── Helpers ──────────────────────────────────────────────────────────────────

def extract_username(url: str) -> str:
    url = url.strip()
    match = re.search(r'tiktok\.com/@([^/?&#\s]+)', url)
    if match:
        return match.group(1)
    match = re.search(r'@([a-zA-Z0-9_.]+)', url)
    if match:
        return match.group(1)
    return url.lstrip('@').strip()


def fmt_num(n) -> str:
    try:
        n = int(n)
        if n >= 1_000_000:
            return f"{n/1_000_000:.1f}M"
        if n >= 1_000:
            return f"{n/1_000:.1f}K"
        return str(n)
    except Exception:
        return str(n)


def _parse_human_number(text: str) -> int:
    """Parse '34.4K', '1.2M', '34,400', '34400' → int."""
    if not text:
        return 0
    t = str(text).strip().replace(",", "").replace(".", ".").upper()
    m = re.match(r'^([\d.]+)\s*([KMB]?)', t)
    if not m:
        return 0
    try:
        num = float(m.group(1))
    except ValueError:
        return 0
    suf = m.group(2)
    mult = {"K": 1_000, "M": 1_000_000, "B": 1_000_000_000}.get(suf, 1)
    return int(num * mult)


def parse_video(v: dict) -> dict:
    stats = v.get("statistics", {}) or {}
    views   = int(stats.get("play_count", 0) or 0)
    likes   = int(stats.get("digg_count", 0) or 0)
    comments= int(stats.get("comment_count", 0) or 0)
    shares  = int(stats.get("share_count", 0) or 0)
    saves   = int(stats.get("collect_count", 0) or 0)

    er = round((likes + comments + shares + saves) / views * 100, 2) if views > 0 else 0.0

    # Detect TikTok Shop / affiliate
    has_shop = False
    products = []

    for anchor in (v.get("anchors") or []):
        if anchor.get("type") in SHOP_ANCHOR_TYPES:
            has_shop = True
            extra = anchor.get("extra_info", {}) or {}
            name = extra.get("product_title") or anchor.get("description") or ""
            price_raw = extra.get("price") or 0
            try:
                price = int(price_raw) / 100
            except Exception:
                price = 0
            if name:
                products.append({"name": name, "price": price})

    commerce = v.get("commerce_info", {}) or {}
    if commerce.get("with_goods_list") or commerce.get("commerce_permission"):
        has_shop = True

    for item in (v.get("item_list") or []):
        has_shop = True
        products.append({
            "name": item.get("title") or item.get("name") or "",
            "price": int(item.get("price", 0) or 0) / 100,
        })

    ts = v.get("create_time", 0) or 0
    post_date = datetime.fromtimestamp(ts).strftime("%d/%m/%Y") if ts else ""

    return {
        "id":       v.get("aweme_id", ""),
        "desc":     (v.get("desc") or "")[:120],
        "date":     post_date,
        "views":    views,
        "likes":    likes,
        "comments": comments,
        "shares":   shares,
        "saves":    saves,
        "er":       er,
        "has_shop": has_shop,
        "products": products,
        "url":      f"https://www.tiktok.com/video/{v.get('aweme_id','')}",
    }


SHOP_ANCHOR_TYPES = {2, 3, 22, 31, 33, 35}   # 33,35 = TikTok Shop on web API


def parse_video_web(item_id: str, v: dict) -> dict:
    """Parse a video object from web SSR ItemModule (camelCase keys)."""
    stats = v.get("stats", {}) or v.get("statsV2", {}) or {}
    views    = int(stats.get("playCount", 0) or 0)
    likes    = int(stats.get("diggCount", 0) or 0)
    comments = int(stats.get("commentCount", 0) or 0)
    shares   = int(stats.get("shareCount", 0) or 0)
    saves    = int(stats.get("collectCount", 0) or 0)

    er = round((likes + comments + shares + saves) / views * 100, 2) if views > 0 else 0.0

    has_shop = False
    products = []

    # Shop signal #1: explicit anchors with shop type
    for anchor in (v.get("anchors") or []):
        a_type = anchor.get("type")
        if a_type in SHOP_ANCHOR_TYPES:
            has_shop = True
            extra = anchor.get("extraInfo") or anchor.get("extra_info") or {}
            if isinstance(extra, str):
                try:
                    extra = json.loads(extra)
                except Exception:
                    extra = {}
            name  = extra.get("product_title") or extra.get("title") or anchor.get("description") or ""
            try:
                price = float(extra.get("price") or 0) / 100 if extra.get("price") else 0
            except Exception:
                price = 0
            if name:
                products.append({"name": name, "price": price})

    # Shop signal #2: AnchorTypes array (web API often only sets this for shop)
    anchor_types = v.get("AnchorTypes") or v.get("anchorTypes") or []
    if any(t in SHOP_ANCHOR_TYPES for t in anchor_types):
        has_shop = True

    # Shop signal #3: misc commerce flags
    if v.get("commerceStickerInfo") or v.get("addToShelfInfo"):
        has_shop = True

    # Embedded product list
    for item in (v.get("itemList") or v.get("item_list") or []):
        has_shop = True
        products.append({
            "name": item.get("title") or item.get("name") or "",
            "price": int(item.get("price", 0) or 0) / 100,
        })

    ts = v.get("createTime", 0) or 0
    post_date = datetime.fromtimestamp(int(ts)).strftime("%d/%m/%Y") if ts else ""

    vid = item_id or v.get("id", "")

    return {
        "id":       vid,
        "desc":     (v.get("desc") or "")[:120],
        "date":     post_date,
        "views":    views,
        "likes":    likes,
        "comments": comments,
        "shares":   shares,
        "saves":    saves,
        "er":       er,
        "has_shop": has_shop,
        "products": products,
        "url":      f"https://www.tiktok.com/video/{vid}",
    }


def parse_profile(user_info: dict) -> dict:
    user  = user_info.get("user", {}) or {}
    stats = user_info.get("stats", {}) or {}
    return {
        "username":    user.get("uniqueId", ""),
        "nickname":    user.get("nickname", ""),
        "bio":         user.get("signature", ""),
        "avatar":      user.get("avatarMedium", "") or user.get("avatarLarger", ""),
        "verified":    bool(user.get("verified")),
        "followers":   int(stats.get("followerCount", 0) or 0),
        "following":   int(stats.get("followingCount", 0) or 0),
        "total_likes": int(stats.get("heartCount", 0) or 0),
        "video_count": int(stats.get("videoCount", 0) or 0),
    }


# ─── Main Scraper ─────────────────────────────────────────────────────────────

class TikTokScraper:
    def __init__(self):
        self.videos: list  = []
        self.profile: dict = {}

    def analyze(self, url: str) -> dict:
        self.videos  = []
        self.profile = {}
        username = extract_username(url)

        with sync_playwright() as pw:
            launch_args = [
                "--disable-blink-features=AutomationControlled",
                "--disable-features=IsolateOrigins,site-per-process",
                "--no-sandbox",
                "--disable-dev-shm-usage",
            ]
            # TikTok blocks headless. Use a real headed Chrome (falls back to
            # bundled Chromium if Chrome is not installed).
            try:
                browser = pw.chromium.launch(
                    headless=False, channel="chrome", args=launch_args,
                )
            except Exception:
                browser = pw.chromium.launch(
                    headless=False, args=launch_args,
                )

            ctx = browser.new_context(
                user_agent=(
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/131.0.0.0 Safari/537.36"
                ),
                viewport={"width": 1280, "height": 900},
                locale="vi-VN",
                timezone_id="Asia/Ho_Chi_Minh",
            )
            page = ctx.new_page()

            # Stealth: mask automation fingerprints
            page.add_init_script("""
                Object.defineProperty(navigator, 'webdriver', { get: () => undefined });
                Object.defineProperty(navigator, 'plugins', { get: () => [1,2,3,4,5] });
                Object.defineProperty(navigator, 'languages', { get: () => ['vi-VN','vi','en-US','en'] });
                Object.defineProperty(navigator, 'hardwareConcurrency', { get: () => 8 });
                Object.defineProperty(navigator, 'deviceMemory', { get: () => 8 });
                window.chrome = { runtime: {}, loadTimes: function(){}, csi: function(){} };
            """)

            # Intercept TikTok internal API responses
            def on_response(resp):
                try:
                    u = resp.url
                    # Video list endpoints
                    if any(k in u for k in [
                        "api/post/item_list",
                        "aweme/v1/web/aweme/post",
                        "/aweme/v1/aweme/post/",
                        "api/item_list",
                    ]):
                        data = resp.json()
                        # Mobile-API format
                        for v in (data.get("aweme_list") or []):
                            parsed = parse_video(v)
                            if parsed["id"] and not any(x["id"] == parsed["id"] for x in self.videos):
                                self.videos.append(parsed)
                        # Web-API format (camelCase itemList)
                        for v in (data.get("itemList") or []):
                            vid = v.get("id") or ""
                            parsed = parse_video_web(vid, v)
                            if parsed["id"] and not any(x["id"] == parsed["id"] for x in self.videos):
                                self.videos.append(parsed)

                    # Profile endpoints
                    if any(k in u for k in [
                        "api/user/detail",
                        "aweme/v1/web/user/profile",
                        "/user/profile/",
                    ]) and not self.profile:
                        data = resp.json()
                        ui = data.get("userInfo") or data.get("user_info")
                        if ui:
                            self.profile = parse_profile(ui)
                except Exception:
                    pass

            page.on("response", on_response)

            # Điều hướng đến profile
            try:
                page.goto(
                    f"https://www.tiktok.com/@{username}",
                    wait_until="domcontentloaded",
                    timeout=35_000,
                )
                page.wait_for_timeout(6_000)

                # PRIMARY: extract from SSR __UNIVERSAL_DATA_FOR_REHYDRATION__
                self._extract_universal_data(page, username)

                # Detect captcha; wait up to 60s for user to solve manually
                self._wait_for_captcha(page)

                # Wait for video tiles to render before scrolling
                try:
                    page.wait_for_selector(
                        '[data-e2e="user-post-item"]', timeout=10_000
                    )
                except Exception:
                    pass

                # Smart scroll: keep scrolling until no new videos load
                # for several consecutive iterations (or hit hard cap).
                MAX_SCROLLS = 60
                STABLE_THRESHOLD = 4   # stop after 4 scrolls with no new video
                stable = 0
                last_count = len(self.videos)
                for i in range(MAX_SCROLLS):
                    page.evaluate("window.scrollBy(0, 2200)")
                    page.wait_for_timeout(1_400)
                    cur = len(self.videos)
                    if cur > last_count:
                        stable = 0
                        last_count = cur
                    else:
                        stable += 1
                        if stable >= STABLE_THRESHOLD:
                            break
                print(f"[SCROLL] stopped at {len(self.videos)} videos after {i+1} scrolls")

                # If API/SSR didn't populate videos, fall back to DOM tiles
                if not self.videos:
                    self._extract_videos_from_dom(page)

                # Fallback: lấy từ DOM nếu cả SSR và API đều fail
                if not self.profile:
                    self.profile = self._dom_profile(page, username)

            except Exception as e:
                if not self.profile:
                    self.profile = {"username": username, "error": str(e)}

            browser.close()

        affiliate = self._calc_affiliate()
        insights  = self._insights()

        return {
            "profile":  self.profile,
            "videos":   self.videos,
            "affiliate": affiliate,
            "insights": insights,
            "total_analyzed": len(self.videos),
        }

    # ── SSR extractor (primary source) ───────────────────────────────────────

    def _extract_universal_data(self, page, username: str) -> None:
        """Read __UNIVERSAL_DATA_FOR_REHYDRATION__ from page HTML and populate
        self.profile + self.videos. This is the authoritative source for
        modern TikTok web (SSR)."""
        try:
            raw = page.evaluate("""
                () => {
                    const el = document.getElementById('__UNIVERSAL_DATA_FOR_REHYDRATION__');
                    return el ? el.textContent : null;
                }
            """)
            if not raw:
                return
            data = json.loads(raw)
        except Exception:
            return

        scope = (data.get("__DEFAULT_SCOPE__") or {})

        # --- Profile ---
        user_detail = scope.get("webapp.user-detail") or {}
        ui = user_detail.get("userInfo") or {}
        user  = ui.get("user", {}) or {}
        stats = ui.get("stats", {}) or ui.get("statsV2", {}) or {}

        if user and not self.profile:
            self.profile = {
                "username":    user.get("uniqueId", "") or username,
                "nickname":    user.get("nickname", "") or "",
                "bio":         user.get("signature", "") or "",
                "avatar":      user.get("avatarLarger", "") or user.get("avatarMedium", "") or "",
                "verified":    bool(user.get("verified")),
                "followers":   int(stats.get("followerCount", 0) or 0),
                "following":   int(stats.get("followingCount", 0) or 0),
                "total_likes": int(stats.get("heartCount", 0) or stats.get("heart", 0) or 0),
                "video_count": int(stats.get("videoCount", 0) or 0),
            }

        # --- Videos ---
        # ItemModule keyed by aweme_id → video object
        item_module = scope.get("webapp.video-detail") and {} or {}
        # The canonical location in user profile pages:
        post_list = scope.get("webapp.user-post") or scope.get("webapp.post-list") or {}
        items = post_list.get("items") or post_list.get("itemList") or []

        for v in items:
            vid = v.get("id") or v.get("aweme_id") or ""
            parsed = parse_video_web(vid, v)
            if parsed["id"] and not any(x["id"] == parsed["id"] for x in self.videos):
                self.videos.append(parsed)

        # Legacy fallback: some payloads still embed ItemModule directly
        legacy_items = scope.get("ItemModule") or {}
        if isinstance(legacy_items, dict):
            for vid, v in legacy_items.items():
                parsed = parse_video_web(vid, v)
                if parsed["id"] and not any(x["id"] == parsed["id"] for x in self.videos):
                    self.videos.append(parsed)

    # ── Captcha handler ──────────────────────────────────────────────────────

    def _wait_for_captcha(self, page, max_wait_sec: int = 60) -> None:
        """If TikTok shows a captcha, wait up to max_wait_sec for the user
        to solve it manually in the visible browser window."""
        try:
            has_captcha = page.evaluate("""
                () => !!document.querySelector(
                    '.captcha_verify_container, #captcha-verify-container, [class*=captcha]'
                )
            """)
        except Exception:
            has_captcha = False

        if not has_captcha:
            return

        print("[CAPTCHA] Detected — please solve it in the browser window...")
        elapsed = 0
        while elapsed < max_wait_sec:
            page.wait_for_timeout(2_000)
            elapsed += 2
            try:
                still = page.evaluate("""
                    () => !!document.querySelector(
                        '.captcha_verify_container, #captcha-verify-container, [class*=captcha]'
                    )
                """)
            except Exception:
                still = False
            if not still:
                print(f"[CAPTCHA] Solved (after ~{elapsed}s)")
                page.wait_for_timeout(2_000)
                return
        print(f"[CAPTCHA] Not solved in {max_wait_sec}s, continuing anyway")

    # ── DOM video tile extractor ─────────────────────────────────────────────

    def _extract_videos_from_dom(self, page) -> None:
        """Scrape video tiles from profile grid. Gets id, views, desc, url.
        Likes/comments/shares per-video are not visible on grid, set to 0."""
        try:
            tiles = page.evaluate("""
                () => {
                    const out = [];
                    const items = document.querySelectorAll('[data-e2e="user-post-item"]');
                    items.forEach(el => {
                        const a = el.querySelector('a[href*="/video/"]');
                        const href = a ? a.href : '';
                        const m = href.match(/\\/video\\/(\\d+)/);
                        const id = m ? m[1] : '';
                        const viewsEl = el.querySelector('[data-e2e="video-views"]');
                        const descEl = el.querySelector('[data-e2e="user-post-item-desc"]')
                                       || el.querySelector('img[alt]');
                        out.push({
                            id,
                            url: href,
                            views_text: viewsEl ? viewsEl.innerText : '',
                            desc: descEl ? (descEl.innerText || descEl.alt || '') : '',
                        });
                    });
                    return out;
                }
            """) or []
        except Exception:
            tiles = []

        for t in tiles:
            if not t.get("id"):
                continue
            if any(x["id"] == t["id"] for x in self.videos):
                continue
            views = _parse_human_number(t.get("views_text", ""))
            self.videos.append({
                "id":       t["id"],
                "desc":     (t.get("desc") or "")[:120],
                "date":     "",
                "views":    views,
                "likes":    0,
                "comments": 0,
                "shares":   0,
                "saves":    0,
                "er":       0.0,
                "has_shop": False,
                "products": [],
                "url":      t.get("url") or f"https://www.tiktok.com/video/{t['id']}",
            })

    # ── DOM fallback ─────────────────────────────────────────────────────────

    def _dom_profile(self, page, username: str) -> dict:
        def txt(selector):
            el = page.query_selector(selector)
            return el.inner_text().strip() if el else ""

        return {
            "username":    username,
            "nickname":    txt('[data-e2e="user-title"]'),
            "bio":         txt('[data-e2e="user-bio"]'),
            "avatar":      "",
            "verified":    False,
            "followers":   _parse_human_number(txt('[data-e2e="followers-count"]')),
            "following":   _parse_human_number(txt('[data-e2e="following-count"]')),
            "total_likes": _parse_human_number(txt('[data-e2e="likes-count"]')),
            "video_count": 0,
        }

    # ── Affiliate estimate ────────────────────────────────────────────────────

    def _calc_affiliate(self) -> dict:
        shop_vids = [v for v in self.videos if v["has_shop"]]
        all_prods = []
        for v in shop_vids:
            all_prods.extend(v["products"])

        if not shop_vids:
            return {
                "total_shop_videos": 0,
                "total_shop_views": 0,
                "est_clicks_avg": 0,
                "est_clicks_range": "0 – 0",
                "est_purchases_avg": 0,
                "est_revenue_avg": 0,
                "est_revenue_range": "0 – 0 VNĐ",
                "products": [],
                "confidence": "N/A",
                "note": "Không phát hiện video nào có TikTok Shop.",
            }

        total_views = sum(v["views"] for v in shop_vids)
        B = BENCHMARKS

        clicks_low  = int(total_views * B["ctr_low"])
        clicks_avg  = int(total_views * B["ctr_avg"])
        clicks_high = int(total_views * B["ctr_high"])

        pur_low  = int(clicks_low  * B["cvr_low"])
        pur_avg  = int(clicks_avg  * B["cvr_avg"])
        pur_high = int(clicks_high * B["cvr_high"])

        ao = B["avg_order_vnd"]
        cr = B["commission_rate"]

        rev_low  = int(pur_low  * ao * cr)
        rev_avg  = int(pur_avg  * ao * cr)
        rev_high = int(pur_high * ao * cr)

        def vnd(n):
            return f"{n:,.0f}".replace(",", ".") + " ₫"

        # Unique products
        seen, unique_prods = set(), []
        for p in all_prods:
            k = p["name"]
            if k and k not in seen:
                seen.add(k)
                unique_prods.append(p)

        return {
            "total_shop_videos":  len(shop_vids),
            "total_shop_views":   total_views,
            "est_clicks_avg":     clicks_avg,
            "est_clicks_range":   f"{clicks_low:,} – {clicks_high:,}",
            "est_purchases_avg":  pur_avg,
            "est_revenue_avg":    rev_avg,
            "est_revenue_range":  f"{vnd(rev_low)} – {vnd(rev_high)}",
            "products":           unique_prods[:15],
            "confidence":         "Thấp–Trung bình",
            "note": (
                "Dựa trên benchmark CTR 1.2–4%, CVR 0.8–2.8%, "
                "đơn trung bình 195k ₫, hoa hồng 5.8%. "
                "Số thực tế chỉ creator biết."
            ),
        }

    # ── AI-style Insights ─────────────────────────────────────────────────────

    def _insights(self) -> list:
        vids = self.videos
        if not vids:
            return [{"type": "warn", "title": "Không lấy được dữ liệu video",
                     "value": "", "detail": "TikTok có thể đang chặn. Thử lại sau.",
                     "action": ""}]

        ins = []

        # 1. Top video
        top = max(vids, key=lambda v: v["views"])
        ins.append({
            "type": "top",
            "title": "🏆 Video viral nhất",
            "value": fmt_num(top["views"]) + " views",
            "detail": f'"{top["desc"][:90]}"' if top["desc"] else "(không có caption)",
            "action": "Phân tích kỹ hook 2 giây đầu + format của video này để copy công thức.",
            "url": top["url"],
        })

        # 2. Engagement Rate
        avg_er = round(sum(v["er"] for v in vids) / len(vids), 2)
        if avg_er >= BENCHMARKS["great_er"]:
            er_label, er_action = "🔥 Rất tốt", "Creator này cực kỳ engaging — học cách họ tạo interaction."
        elif avg_er >= BENCHMARKS["good_er"]:
            er_label, er_action = "✅ Tốt", "Trên mức trung bình — có thể học content style của họ."
        else:
            er_label, er_action = "⚠️ Thấp", "ER thấp — cẩn thận khi học theo, reach có thể bị hạn chế."
        ins.append({
            "type": "er",
            "title": "📊 Engagement Rate trung bình",
            "value": f"{avg_er:.2f}%",
            "detail": f"{er_label} — Benchmark tốt: >3%, rất tốt: >6%",
            "action": er_action,
        })

        # 3. Posting frequency
        dated = [v for v in vids if v.get("date")]
        if len(dated) >= 2:
            try:
                d_first = datetime.strptime(dated[-1]["date"], "%d/%m/%Y")
                d_last  = datetime.strptime(dated[0]["date"],  "%d/%m/%Y")
                span    = max((d_last - d_first).days, 1)
                freq    = round(len(dated) / span * 7, 1)
                if freq >= 7:
                    freq_note = "Đăng rất dày — đây là kênh 'volume play'."
                elif freq >= 4:
                    freq_note = "Tần suất tốt — phù hợp mục tiêu tăng trưởng nhanh."
                else:
                    freq_note = "Đăng ít — tập trung chất lượng hơn số lượng."
                ins.append({
                    "type": "freq",
                    "title": "📅 Tần suất đăng",
                    "value": f"{freq} video/tuần",
                    "detail": freq_note,
                    "action": "TikTok ưu tiên kênh đăng đều ≥3 video/tuần. Ít hơn thì phải bù bằng quality.",
                })
            except Exception:
                pass

        # 4. Shop ratio
        shop_count = sum(1 for v in vids if v["has_shop"])
        ratio = round(shop_count / len(vids) * 100) if vids else 0
        if ratio > 60:
            r_note, r_action = "Kênh affiliate nặng", "Nhiều shop video có thể bị TikTok giới hạn reach. Xem creator balance như nào."
        elif ratio > 25:
            r_note, r_action = "Cân bằng tốt", "Tỉ lệ lý tưởng — học cách họ mix content & shop."
        else:
            r_note, r_action = "Ưu tiên content", "Creator build audience trước, monetize sau — chiến lược dài hạn tốt."
        ins.append({
            "type": "shop",
            "title": "🛒 Tỉ lệ video có TikTok Shop",
            "value": f"{ratio}%  ({shop_count}/{len(vids)} videos)",
            "detail": r_note,
            "action": r_action,
        })

        # 5. Shop vs Non-shop views
        sv = [v["views"] for v in vids if v["has_shop"]]
        nv = [v["views"] for v in vids if not v["has_shop"]]
        if sv and nv:
            avg_s = sum(sv) / len(sv)
            avg_n = sum(nv) / len(nv)
            if avg_s > avg_n:
                diff = round((avg_s / avg_n - 1) * 100)
                ins.append({
                    "type": "compare",
                    "title": "💡 Shop video vs Content thường",
                    "value": f"Shop video cao hơn {diff}%",
                    "detail": f"Avg shop: {fmt_num(avg_s)} views | Avg thường: {fmt_num(avg_n)} views",
                    "action": "Creator này giỏi làm shop content viral — học format đó để áp dụng.",
                })
            else:
                diff = round((avg_n / avg_s - 1) * 100) if avg_s > 0 else 0
                ins.append({
                    "type": "compare",
                    "title": "💡 Shop video vs Content thường",
                    "value": f"Content thường cao hơn {diff}%",
                    "detail": f"Avg thường: {fmt_num(avg_n)} views | Avg shop: {fmt_num(avg_s)} views",
                    "action": "Học viral content của creator này. Shop content của họ không phải thế mạnh.",
                })

        # 6. Best engagement video
        if len(vids) > 1:
            top_er = max(vids, key=lambda v: v["er"])
            if top_er["id"] != top["id"]:
                ins.append({
                    "type": "er_top",
                    "title": "💬 Video engage nhất",
                    "value": f"ER {top_er['er']}% — {fmt_num(top_er['views'])} views",
                    "detail": f'"{top_er["desc"][:90]}"' if top_er["desc"] else "",
                    "action": "Video này kích thích interaction tốt — xem caption/CTA của nó để học.",
                    "url": top_er.get("url", ""),
                })

        return ins
