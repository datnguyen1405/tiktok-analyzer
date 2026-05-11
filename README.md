# TikTok Creator Analyzer

Web app phân tích public profile TikTok: video performance, engagement rate, ước tính doanh thu affiliate, insights.

## Yêu cầu

- **Windows** (đã test trên Win 10/11)
- **Python 3.10+** — cài tại https://www.python.org/downloads/ (nhớ tick **"Add Python to PATH"**)
- **Google Chrome** đã cài (Playwright dùng Chrome thật để bypass anti-bot của TikTok)

## Chạy lần đầu trên máy mới

1. Clone repo:
   ```
   git clone <repo-url>
   cd tiktok-analyzer
   ```
2. **Double-click `start.bat`** — script sẽ tự:
   - Cài dependencies Python (`flask`, `playwright`)
   - Cài Playwright Chromium browser
   - Khởi động app + mở browser tại `http://localhost:5500`

Lần chạy đầu mất ~2-3 phút (tải Chromium ~200MB). Lần sau chỉ 2-3 giây.

## Sử dụng

1. Paste link profile TikTok (vd `https://www.tiktok.com/@username` hoặc `@username`)
2. Bấm **🔍 Phân tích**
3. Một cửa sổ Chrome sẽ bật lên — đợi nó scrape (1-2 phút tuỳ profile)
4. Nếu TikTok hiện CAPTCHA → **giải tay trong cửa sổ Chrome đó** (có 60s)
5. Data hiện trong UI — F5 không mất, bấm 🗑 Clear để reset

## Tính năng

- 📊 Profile stats (followers, video count, total likes)
- 🎯 Engagement Rate per video + average
- 🛒 Phát hiện TikTok Shop / affiliate video
- 💰 Ước tính clicks / purchases / doanh thu (dựa trên benchmark VN: CTR 1.2-4%, CVR 0.8-2.8%, AOV 195k₫, hoa hồng 5.8%)
- 💡 AI-style insights (top video, tần suất đăng, shop vs content thường)
- 📅 Lọc theo khoảng thời gian (7 ngày / 30 ngày / 90 ngày / 6 tháng / 1 năm / tuỳ chỉnh)
- ⬇ Export CSV
- 💾 Tự động cache vào localStorage (F5 không mất data)

## Lưu ý

- Số liệu affiliate là **ước tính** dựa trên benchmark thị trường, không phải số thật
- Cửa sổ Chrome phải hiện (không thể headless) vì TikTok detect bot
- Một số profile lớn (>1000 video) sẽ không lấy được hết do TikTok giới hạn pagination

## Cấu trúc

```
tiktok-analyzer/
├── app.py              # Flask backend
├── scraper.py          # TikTok scraping logic (Playwright)
├── templates/
│   └── index.html      # UI
├── requirements.txt    # Python deps
├── start.bat           # One-click launcher (auto-installs if needed)
└── setup.bat           # Manual setup (nếu start.bat fail)
```
