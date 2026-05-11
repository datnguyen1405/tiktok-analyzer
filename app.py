"""
TikTok Creator Analyzer — Flask Backend
Chạy: python app.py
Mở: http://localhost:5500
"""

from flask import Flask, render_template, request, jsonify
from scraper import TikTokScraper
import traceback

app = Flask(__name__)

@app.after_request
def no_cache_html(resp):
    if resp.mimetype == "text/html":
        resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        resp.headers["Pragma"] = "no-cache"
    return resp

@app.route("/")
def index():
    return render_template("index.html")


@app.route("/analyze", methods=["POST"])
def analyze():
    try:
        data = request.get_json(force=True)
        url  = (data.get("url") or "").strip()

        if not url:
            return jsonify({"success": False, "error": "Vui lòng nhập URL TikTok."})

        if "tiktok.com" not in url and not url.startswith("@"):
            return jsonify({"success": False, "error": "URL không hợp lệ. Nhập link profile TikTok hoặc @username."})

        scraper = TikTokScraper()
        result  = scraper.analyze(url)

        return jsonify({"success": True, "data": result})

    except Exception as e:
        traceback.print_exc()
        return jsonify({
            "success": False,
            "error": f"Lỗi khi phân tích: {str(e)}"
        })


if __name__ == "__main__":
    print("=" * 55)
    print("  TikTok Creator Analyzer đang chạy...")
    print("  Mở trình duyệt: http://localhost:5500")
    print("  Nhấn Ctrl+C để dừng.")
    print("=" * 55)
    app.run(debug=False, port=5500, host="0.0.0.0")
