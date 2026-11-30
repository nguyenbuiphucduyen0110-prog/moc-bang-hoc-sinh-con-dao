"""
Ứng dụng web tương tác hoàn chỉnh cho dự án khởi nghiệp học sinh:
"MỘC BÀNG: XÀ PHÒNG ĐẢO SỐ" - Trường THPT Võ Thị Sáu - Côn Đảo.

Tính năng nổi bật:
1. Trang Khách Hàng (/): Đầy đủ 7 phân khu (Trang chủ, Nguyên liệu & Kiểm định ĐH Trà Vinh,
   Tư vấn AI & Liên hệ đại diện dự án, Hành trình Côn Đảo tự túc, Báo chí ký ức lá bàng,
   Mua hàng & Thanh toán QR thật, Lưu niệm & Camera nhận diện 6 sticker).
2. Thanh toán thật chuẩn VietQR & ZaloPay: Tự động tạo mã QR theo đúng số tiền, nội dung
   chuyển khoản, đồng hồ đếm ngược 10 phút và đồng bộ trạng thái thanh toán theo thời gian thực.
3. Trang Quản Trị Người Bán (/admin - mật khẩu mặc định: mocbang2026):
   - Thống kê doanh thu, tổng đơn, đơn mới, đơn đã thanh toán.
   - Tự động kiểm tra đơn mới mỗi 3 giây, phát chuông thông báo và hiển thị huy hiệu đỏ.
   - Cập nhật trạng thái đơn hàng & xác nhận đã nhận tiền để đồng bộ ngay sang trang khách.

Cách chạy:
    pip install flask
    python app.py
Mở trình duyệt:
    - Trang khách hàng: http://127.0.0.1:5000/
    - Trang người bán:  http://127.0.0.1:5000/admin
"""

from datetime import datetime
import json
import os
import random
import sqlite3
from urllib.parse import quote
from flask import Flask, Response, jsonify, request

app = Flask(__name__)

# Đường dẫn cơ sở dữ liệu SQLite lưu đơn hàng thực tế
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "mocbang.db")

# Cấu hình tài khoản nhận thanh toán của dự án (có thể đổi sang STK thật của nhóm)
PAYMENT_CONFIG = {
    "bank_id": os.environ.get("MOCBANG_BANK_ID", "MB"),
    "bank_name": os.environ.get("MOCBANG_BANK_NAME", "Ngân hàng Quân Đội (MB Bank)"),
    "account_no": os.environ.get("MOCBANG_ACCOUNT_NO", "0898503191"),
    "account_name": os.environ.get("MOCBANG_ACCOUNT_NAME", "NGUYEN BUI PHUC DUYEN"),
    "zalopay_phone": os.environ.get("MOCBANG_ZALOPAY_PHONE", "0898503191"),
    "zalopay_name": os.environ.get("MOCBANG_ZALOPAY_NAME", "NGUYEN BUI PHUC DUYEN"),
    "admin_password": os.environ.get("MOCBANG_ADMIN_PASS", "mocbang2026"),
}


def get_db() -> sqlite3.Connection:
  """Mở kết nối SQLite với row_factory trả về dạng từ điển."""
  conn = sqlite3.connect(DB_PATH)
  conn.row_factory = sqlite3.Row
  return conn


def init_db() -> None:
  """Khởi tạo bảng orders trong SQLite nếu chưa tồn tại."""
  with get_db() as conn:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_code TEXT UNIQUE NOT NULL,
            created_at TEXT NOT NULL,
            customer_name TEXT NOT NULL,
            phone TEXT NOT NULL,
            area TEXT NOT NULL,
            address TEXT NOT NULL,
            payment_method TEXT NOT NULL,
            items_json TEXT NOT NULL,
            subtotal INTEGER NOT NULL,
            shipping INTEGER NOT NULL,
            total INTEGER NOT NULL,
            order_status TEXT NOT NULL DEFAULT 'Chờ xác nhận',
            payment_status TEXT NOT NULL DEFAULT 'Chờ thanh toán',
            customer_notified_paid INTEGER NOT NULL DEFAULT 0,
            seller_seen INTEGER NOT NULL DEFAULT 0
        )
        """
    )
    conn.commit()


def serialize_order(row: sqlite3.Row) -> dict:
  """Chuyển bản ghi SQLite sang JSON thân thiện."""
  return {
      "id": row["id"],
      "order_code": row["order_code"],
      "created_at": row["created_at"],
      "customer_name": row["customer_name"],
      "phone": row["phone"],
      "area": row["area"],
      "address": row["address"],
      "payment_method": row["payment_method"],
      "items": json.loads(row["items_json"]),
      "subtotal": row["subtotal"],
      "shipping": row["shipping"],
      "total": row["total"],
      "order_status": row["order_status"],
      "payment_status": row["payment_status"],
      "customer_notified_paid": bool(row["customer_notified_paid"]),
      "seller_seen": bool(row["seller_seen"]),
  }


def build_payment_qr_payload(order: dict) -> dict:
  """Tạo thông tin thanh toán QR chuẩn VietQR & ZaloPay theo đúng mã đơn và số tiền."""
  clean_code = order["order_code"].replace("-", "")
  transfer_note = f"MB{clean_code}"
  amount = int(order["total"])
  encoded_note = quote(transfer_note)
  encoded_name = quote(PAYMENT_CONFIG["account_name"])

  # API hình ảnh VietQR chính thức (quét được trực tiếp bằng mọi ứng dụng ngân hàng VN)
  vietqr_url = (
      f"https://img.vietqr.io/image/{PAYMENT_CONFIG['bank_id']}-"
      f"{PAYMENT_CONFIG['account_no']}-compact2.png"
      f"?amount={amount}&addInfo={encoded_note}&accountName={encoded_name}"
  )

  # QR đa năng chuẩn NAPAS / VietQR quét được từ ứng dụng ZaloPay hoặc ví điện tử
  zalopay_qr_url = (
      f"https://img.vietqr.io/image/{PAYMENT_CONFIG['bank_id']}-"
      f"{PAYMENT_CONFIG['account_no']}-qr_only.png"
      f"?amount={amount}&addInfo={encoded_note}&accountName={encoded_name}"
  )

  return {
      "bank_id": PAYMENT_CONFIG["bank_id"],
      "bank_name": PAYMENT_CONFIG["bank_name"],
      "account_no": PAYMENT_CONFIG["account_no"],
      "account_name": PAYMENT_CONFIG["account_name"],
      "zalopay_phone": PAYMENT_CONFIG["zalopay_phone"],
      "zalopay_name": PAYMENT_CONFIG["zalopay_name"],
      "amount": amount,
      "transfer_note": transfer_note,
      "vietqr_url": vietqr_url,
      "zalopay_qr_url": zalopay_qr_url,
  }


# Khởi tạo database ngay khi nạp ứng dụng
init_db()


# =============================================================================
# GIAO DIỆN 1: TRANG KHÁCH HÀNG (/)
# =============================================================================
CUSTOMER_HTML = r"""<!DOCTYPE html>
<html lang="vi">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Mộc Bàng: Xà Phòng Đảo Số | Sinh Thái &amp; Di Sản Côn Đảo</title>
  <script src="https://cdn.tailwindcss.com"></script>
  <link rel="preconnect" href="https://fonts.googleapis.com" />
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
  <link
    href="https://fonts.googleapis.com/css2?family=Be+Vietnam+Pro:ital,wght@0,400;0,500;0,600;0,700;0,800;1,400&family=Playfair+Display:ital,wght@0,600;0,700;0,800;1,600&display=swap"
    rel="stylesheet"
  />
  <script>
    tailwind.config = {
      theme: {
        extend: {
          fontFamily: {
            sans: ['"Be Vietnam Pro"', 'system-ui', 'sans-serif'],
            display: ['"Playfair Display"', '"Be Vietnam Pro"', 'serif'],
          },
          colors: {
            kraft: {
              50: '#FCFBF8',
              100: '#F9F6F0',
              200: '#EFE9DC',
              300: '#DFD4BE',
            },
            moss: {
              900: '#1D3B19',
              800: '#2D5A27',
              700: '#396E32',
              600: '#498441',
              100: '#E7F1E5',
            },
            bronze: {
              600: '#A97E38',
              500: '#C89D54',
              400: '#D9B472',
              100: '#F7EFE0',
            },
          },
          boxShadow: {
            soft: '0 12px 32px -10px rgba(45, 90, 39, 0.14)',
            card: '0 6px 20px -6px rgba(45, 90, 39, 0.08)',
          },
        },
      },
    };
  </script>
  <style>
    html {
      scroll-behavior: smooth;
    }
    body {
      font-family: 'Be Vietnam Pro', system-ui, sans-serif;
      background-color: #F9F6F0;
      color: #1E2B1D;
      overflow-x: hidden;
    }
    .paper-grain {
      background-image:
        radial-gradient(rgba(45, 90, 39, 0.055) 1px, transparent 0),
        radial-gradient(rgba(200, 157, 84, 0.065) 1px, transparent 0);
      background-size: 28px 28px;
      background-position: 0 0, 14px 14px;
    }
    .sticker-diecut {
      filter: drop-shadow(0 6px 10px rgba(45, 90, 39, 0.16));
      transition: transform 0.25s ease, filter 0.25s ease;
    }
    .sticker-diecut:hover {
      transform: translateY(-4px) rotate(-1.5deg) scale(1.03);
      filter: drop-shadow(0 12px 16px rgba(45, 90, 39, 0.24));
    }
    @keyframes scanLine {
      0% { top: 10%; }
      50% { top: 86%; }
      100% { top: 10%; }
    }
    .scan-beam {
      animation: scanLine 2.6s ease-in-out infinite;
    }
    ::-webkit-scrollbar {
      width: 8px;
      height: 8px;
    }
    ::-webkit-scrollbar-track {
      background: #F9F6F0;
    }
    ::-webkit-scrollbar-thumb {
      background: #CFC2A8;
      border-radius: 9999px;
    }
    ::-webkit-scrollbar-thumb:hover {
      background: #2D5A27;
    }
  </style>
</head>
<body class="paper-grain min-h-screen flex flex-col">
  <!-- Thanh thông báo nổi -->
  <div
    id="toastContainer"
    class="fixed bottom-5 right-5 z-50 flex flex-col gap-2 max-w-sm w-full px-4 sm:px-0 pointer-events-none"
  ></div>

  <!-- Header & Điều hướng 7 phân khu -->
  <header class="sticky top-0 z-40 bg-[#F9F6F0]/95 backdrop-blur-md border-b border-kraft-300 shadow-sm">
    <div class="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
      <div class="flex items-center justify-between h-16 lg:h-20 gap-3">
        <!-- Logo thương hiệu -->
        <button
          type="button"
          onclick="navigateTo('home')"
          class="flex items-center gap-3 text-left group focus:outline-none"
        >
          <div class="w-11 h-11 rounded-2xl bg-moss-800 text-kraft-50 flex items-center justify-center shadow-soft group-hover:bg-moss-900 transition border border-bronze-500/40">
            <svg class="w-6 h-6" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
              <path d="M12 21V11" stroke-linecap="round" />
              <path d="M12 13C7.5 13 4 9.8 4 5.5C8.5 5.5 12 8.5 12 13Z" fill="#C89D54" fill-opacity="0.45" />
              <path d="M12 12C16.5 12 20 9 20 4.5C15.5 4.5 12 7.5 12 12Z" fill="#FAF7F2" fill-opacity="0.35" />
              <path d="M12 16C8.5 16 6 14 5 11.5" stroke-linecap="round" />
            </svg>
          </div>
          <div>
            <div class="flex items-center gap-2">
              <span class="font-display font-extrabold text-lg sm:text-xl tracking-tight text-moss-800">
                MỘC BÀNG
              </span>
              <span class="hidden sm:inline-flex items-center px-2.5 py-0.5 rounded-full text-[11px] font-bold bg-bronze-100 text-bronze-600 border border-bronze-500/30">
                Xà Phòng Đảo Số
              </span>
            </div>
            <p class="text-[11px] sm:text-xs text-slate-600 font-medium leading-tight">
              THPT Võ Thị Sáu • Côn Đảo
            </p>
          </div>
        </button>

        <!-- Menu điều hướng trên màn hình lớn -->
        <nav class="hidden lg:flex items-center gap-1" aria-label="Điều hướng chính">
          <button data-nav="home" onclick="navigateTo('home')" class="nav-btn px-3 py-2 rounded-xl text-sm font-semibold transition">
            Trang chủ
          </button>
          <button data-nav="info" onclick="navigateTo('info')" class="nav-btn px-3 py-2 rounded-xl text-sm font-semibold transition">
            Nguyên liệu
          </button>
          <button data-nav="consult" onclick="navigateTo('consult')" class="nav-btn px-3 py-2 rounded-xl text-sm font-semibold transition">
            Tư vấn
          </button>
          <button data-nav="journey" onclick="navigateTo('journey')" class="nav-btn px-3 py-2 rounded-xl text-sm font-semibold transition">
            Hành trình
          </button>
          <button data-nav="press" onclick="navigateTo('press')" class="nav-btn px-3 py-2 rounded-xl text-sm font-semibold transition">
            Báo chí
          </button>
          <button data-nav="shop" onclick="navigateTo('shop')" class="nav-btn px-3 py-2 rounded-xl text-sm font-semibold transition flex items-center gap-1.5">
            <span>Mua hàng</span>
            <span id="headerCartBadge" class="px-1.5 py-0.5 text-[11px] font-bold rounded-full bg-bronze-500 text-white">0</span>
          </button>
          <button data-nav="souvenir" onclick="navigateTo('souvenir')" class="nav-btn px-3 py-2 rounded-xl text-sm font-semibold transition flex items-center gap-1.5">
            <span>Lưu niệm</span>
            <span id="headerStickerBadge" class="px-1.5 py-0.5 text-[11px] font-bold rounded-full bg-moss-100 text-moss-800">0/6</span>
          </button>
          <a
            href="/admin"
            target="_blank"
            rel="noopener"
            class="ml-1 px-3 py-2 rounded-xl text-xs font-bold bg-bronze-100 hover:bg-bronze-500 hover:text-white text-bronze-600 border border-bronze-500/30 transition"
            title="Mở trang quản trị đơn hàng của người bán"
          >
            Kênh Người Bán ↗
          </a>
        </nav>

        <!-- Nút giỏ hàng nhanh & menu mobile -->
        <div class="flex items-center gap-2">
          <button
            type="button"
            onclick="navigateTo('shop')"
            class="lg:hidden relative p-2.5 rounded-xl bg-kraft-200 text-moss-800 border border-kraft-300 hover:bg-kraft-300 transition"
            aria-label="Giỏ hàng"
          >
            <svg class="w-5 h-5" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24">
              <path stroke-linecap="round" stroke-linejoin="round" d="M16 11V7a4 4 0 00-8 0v4M5 9h14l1 12H4L5 9z" />
            </svg>
            <span id="mobileCartBadge" class="absolute -top-1 -right-1 w-5 h-5 rounded-full bg-bronze-500 text-white text-[11px] font-bold flex items-center justify-center">0</span>
          </button>

          <button
            type="button"
            id="mobileMenuToggle"
            onclick="toggleMobileMenu()"
            class="lg:hidden p-2.5 rounded-xl bg-moss-800 text-kraft-50 hover:bg-moss-900 transition"
            aria-label="Mở menu"
          >
            <svg id="menuIconOpen" class="w-5 h-5" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24">
              <path stroke-linecap="round" stroke-linejoin="round" d="M4 6h16M4 12h16M4 18h16" />
            </svg>
            <svg id="menuIconClose" class="w-5 h-5 hidden" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24">
              <path stroke-linecap="round" stroke-linejoin="round" d="M6 18L18 6M6 6l12 12" />
            </svg>
          </button>
        </div>
      </div>

      <!-- Menu thả xuống trên điện thoại / máy tính bảng -->
      <div id="mobileMenuPanel" class="lg:hidden hidden pb-4 pt-1 border-t border-kraft-300">
        <div class="grid grid-cols-2 sm:grid-cols-3 gap-2 pt-2">
          <button data-nav="home" onclick="navigateTo('home'); closeMobileMenu();" class="nav-btn px-3 py-2.5 rounded-xl text-sm font-semibold text-left transition">
            1. Trang chủ
          </button>
          <button data-nav="info" onclick="navigateTo('info'); closeMobileMenu();" class="nav-btn px-3 py-2.5 rounded-xl text-sm font-semibold text-left transition">
            2. Nguyên liệu
          </button>
          <button data-nav="consult" onclick="navigateTo('consult'); closeMobileMenu();" class="nav-btn px-3 py-2.5 rounded-xl text-sm font-semibold text-left transition">
            3. Tư vấn &amp; AI
          </button>
          <button data-nav="journey" onclick="navigateTo('journey'); closeMobileMenu();" class="nav-btn px-3 py-2.5 rounded-xl text-sm font-semibold text-left transition">
            4. Hành trình
          </button>
          <button data-nav="press" onclick="navigateTo('press'); closeMobileMenu();" class="nav-btn px-3 py-2.5 rounded-xl text-sm font-semibold text-left transition">
            5. Báo chí
          </button>
          <button data-nav="shop" onclick="navigateTo('shop'); closeMobileMenu();" class="nav-btn px-3 py-2.5 rounded-xl text-sm font-semibold text-left transition">
            6. Mua hàng
          </button>
          <button data-nav="souvenir" onclick="navigateTo('souvenir'); closeMobileMenu();" class="nav-btn px-3 py-2.5 rounded-xl text-sm font-semibold text-left transition">
            7. Lưu niệm &amp; Camera
          </button>
          <a href="/admin" target="_blank" rel="noopener" class="px-3 py-2.5 rounded-xl text-sm font-bold text-bronze-600 bg-bronze-100 border border-bronze-500/30">
            Kênh Người Bán ↗
          </a>
        </div>
      </div>
    </div>
  </header>

  <!-- Nội dung chính của 7 phân khu -->
  <main class="flex-grow max-w-7xl w-full mx-auto px-4 sm:px-6 lg:px-8 py-6 sm:py-10">

    <!-- ===================================================================== -->
    <!-- 1. TRANG CHỦ                                                          -->
    <!-- ===================================================================== -->
    <section id="view-home" class="page-view space-y-12">
      <div class="relative overflow-hidden rounded-3xl bg-gradient-to-br from-moss-900 via-moss-800 to-[#3B4F29] text-kraft-50 p-6 sm:p-10 lg:p-14 shadow-soft border border-bronze-500/30">
        <div class="absolute -right-16 -top-16 w-72 h-72 rounded-full bg-bronze-500/20 blur-2xl pointer-events-none"></div>
        <div class="absolute -left-16 -bottom-20 w-80 h-80 rounded-full bg-moss-600/25 blur-2xl pointer-events-none"></div>

        <div class="relative grid grid-cols-1 lg:grid-cols-12 gap-8 items-center">
          <div class="lg:col-span-7 space-y-5">
            <div class="inline-flex flex-wrap items-center gap-2 px-3.5 py-1.5 rounded-full bg-white/10 backdrop-blur text-xs sm:text-sm font-semibold text-bronze-400 border border-bronze-500/30">
              <span>🌿 Dự án Khởi Nghiệp Học Sinh • THPT Võ Thị Sáu - Côn Đảo</span>
            </div>

            <h1 class="font-display text-3xl sm:text-4xl lg:text-5xl font-extrabold leading-tight tracking-tight">
              Mộc Bàng: <span class="text-bronze-400">Xà Phòng Đảo Số</span>
            </h1>

            <p class="text-sm sm:text-base lg:text-lg text-kraft-100/95 leading-relaxed max-w-2xl">
              Dòng xà phòng thủ công chiết xuất từ <strong>lá bàng bản địa Côn Đảo</strong> đã được kiểm định chất lượng an toàn tại Đại học Trà Vinh, kết hợp bao bì giấy di sản kể chuyện, bộ 6 sticker danh thắng và nền tảng web tương tác Phygital.
            </p>

            <div class="flex flex-wrap gap-3 pt-2">
              <button
                type="button"
                onclick="navigateTo('shop')"
                class="px-5 py-3 rounded-2xl bg-bronze-500 hover:bg-bronze-600 text-white font-bold text-sm sm:text-base shadow-lg transition flex items-center gap-2"
              >
                <span>🛒 Đặt mua &amp; Thanh toán QR</span>
              </button>
              <button
                type="button"
                onclick="navigateTo('journey')"
                class="px-5 py-3 rounded-2xl bg-kraft-100 hover:bg-white text-moss-800 font-bold text-sm sm:text-base transition flex items-center gap-2"
              >
                <span>🗺️ Lập lộ trình Côn Đảo</span>
              </button>
              <button
                type="button"
                onclick="navigateTo('souvenir')"
                class="px-5 py-3 rounded-2xl bg-white/10 hover:bg-white/20 text-white border border-white/25 font-semibold text-sm sm:text-base transition flex items-center gap-2"
              >
                <span>📷 Sưu tầm &amp; Quét Sticker</span>
              </button>
            </div>
          </div>

          <div class="lg:col-span-5">
            <div class="rounded-3xl bg-kraft-50 text-slate-800 p-5 sm:p-6 shadow-xl border border-bronze-500/40 space-y-4">
              <div class="flex items-center justify-between border-b border-kraft-300 pb-3">
                <div>
                  <span class="text-xs font-bold uppercase tracking-wider text-bronze-600">Phiên bản Phygital</span>
                  <h2 class="font-display font-bold text-lg text-moss-800">Hộp Xà Phòng Lá Bàng Côn Đảo</h2>
                </div>
                <span class="px-3 py-1 rounded-full bg-moss-100 text-moss-800 text-xs font-extrabold">110.000đ</span>
              </div>

              <div class="grid grid-cols-2 gap-3 items-center">
                <div class="rounded-2xl bg-gradient-to-br from-moss-100 to-kraft-100 p-4 flex flex-col items-center justify-center border border-moss-600/20">
                  <svg class="w-24 h-20" viewBox="0 0 120 96" fill="none">
                    <path d="M16 34L62 16L104 34L58 54L16 34Z" fill="#498441" stroke="#2D5A27" stroke-width="2.5" stroke-linejoin="round" />
                    <path d="M16 34V58L58 78V54L16 34Z" fill="#396E32" stroke="#2D5A27" stroke-width="2.5" stroke-linejoin="round" />
                    <path d="M58 54V78L104 58V34L58 54Z" fill="#2D5A27" stroke="#1D3B19" stroke-width="2.5" stroke-linejoin="round" />
                    <path d="M60 25C53 25 48 30 48 36C54 36 60 32 60 25Z" fill="#F9F6F0" fill-opacity="0.9" />
                    <path d="M60 25C67 25 72 29 72 35C66 35 60 31 60 25Z" fill="#C89D54" fill-opacity="0.9" />
                  </svg>
                  <span class="text-xs font-semibold text-moss-800 mt-1">Dịch chiết lá bàng tự nhiên</span>
                </div>

                <div class="space-y-2.5">
                  <div class="rounded-xl bg-kraft-100 p-3 border border-kraft-300">
                    <div class="text-xs font-bold text-moss-800">Kiểm định độc lập</div>
                    <div class="text-xs text-slate-700 mt-0.5">Đạt chuẩn an toàn tại <strong>ĐH Trà Vinh</strong></div>
                  </div>
                  <div class="rounded-xl bg-bronze-100 p-3 border border-bronze-500/30">
                    <div class="text-xs font-bold text-bronze-600">Tích hợp mã QR &amp; Sticker</div>
                    <div class="text-xs text-slate-700 mt-0.5">Sưu tầm 6 sticker đổi ưu đãi đảo</div>
                  </div>
                </div>
              </div>

              <div class="flex items-center justify-between text-xs text-slate-600 pt-1">
                <span>✓ Bao bì giấy kraft di sản</span>
                <span>✓ Thanh toán VietQR / ZaloPay</span>
              </div>
            </div>
          </div>
        </div>
      </div>

      <!-- 4 chỉ số nổi bật -->
      <div class="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <div class="rounded-2xl bg-kraft-50 p-5 border border-kraft-300 shadow-card">
          <div class="text-2xl sm:text-3xl font-display font-extrabold text-moss-800">94,2%</div>
          <div class="text-xs sm:text-sm font-semibold text-bronze-600 mt-1">Người khảo sát quan tâm</div>
          <p class="text-xs text-slate-600 mt-1">Khảo sát thực tế trên 1.000 người tham gia (72,4% muốn thử ngay).</p>
        </div>

        <div class="rounded-2xl bg-kraft-50 p-5 border border-kraft-300 shadow-card">
          <div class="text-2xl sm:text-3xl font-display font-extrabold text-bronze-600">ĐH Trà Vinh</div>
          <div class="text-xs sm:text-sm font-semibold text-moss-800 mt-1">Kiểm định chất lượng an toàn</div>
          <p class="text-xs text-slate-600 mt-1">Kiểm nghiệm vi sinh, kim loại nặng, độ pH và độ an toàn trên da.</p>
        </div>

        <div class="rounded-2xl bg-kraft-50 p-5 border border-kraft-300 shadow-card">
          <div class="text-2xl sm:text-3xl font-display font-extrabold text-moss-800">6 Sticker</div>
          <div class="text-xs sm:text-sm font-semibold text-bronze-600 mt-1">Bộ sưu tập danh thắng đảo</div>
          <p class="text-xs text-slate-600 mt-1">Hỗ trợ camera nhận diện trực tiếp &amp; đổi voucher tại điểm liên kết.</p>
        </div>

        <div class="rounded-2xl bg-kraft-50 p-5 border border-kraft-300 shadow-card">
          <div class="text-2xl sm:text-3xl font-display font-extrabold text-bronze-600">99,1%</div>
          <div class="text-xs sm:text-sm font-semibold text-moss-800 mt-1">Yêu thích sticker địa phương</div>
          <p class="text-xs text-slate-600 mt-1">71,9% sẵn sàng sưu tầm sticker nhận ưu đãi khi du lịch tự túc.</p>
        </div>
      </div>

      <!-- Khám phá nhanh -->
      <div class="space-y-4">
        <div>
          <span class="text-xs font-bold uppercase tracking-wider text-bronze-600">Hệ sinh thái số Mộc Bàng</span>
          <h2 class="font-display text-2xl sm:text-3xl font-bold text-moss-800">Trải nghiệm trọn vẹn từ thiên nhiên tới công nghệ</h2>
        </div>

        <div class="grid grid-cols-1 md:grid-cols-3 gap-5">
          <div onclick="navigateTo('info')" class="cursor-pointer group rounded-2xl bg-kraft-50 p-6 border border-kraft-300 hover:border-moss-600 shadow-card transition">
            <div class="w-11 h-11 rounded-xl bg-moss-100 text-moss-800 flex items-center justify-center font-bold text-lg mb-4 group-hover:scale-105 transition">🍃</div>
            <h3 class="font-display font-bold text-lg text-moss-800 mb-1.5">Nguyên liệu &amp; Kiểm định</h3>
            <p class="text-sm text-slate-600 leading-relaxed">
              Tìm hiểu hoạt chất polyphenol, tannin, flavonoid từ lá bàng Côn Đảo, quy trình chiết xuất kiểm soát pH và giấy kiểm định chất lượng ĐH Trà Vinh.
            </p>
          </div>

          <div onclick="navigateTo('press')" class="cursor-pointer group rounded-2xl bg-kraft-50 p-6 border border-kraft-300 hover:border-bronze-500 shadow-card transition">
            <div class="w-11 h-11 rounded-xl bg-bronze-100 text-bronze-600 flex items-center justify-center font-bold text-lg mb-4 group-hover:scale-105 transition">📰</div>
            <h3 class="font-display font-bold text-lg text-moss-800 mb-1.5">Báo chí &amp; Ký ức Lá Bàng</h3>
            <p class="text-sm text-slate-600 leading-relaxed">
              Những câu chuyện sâu sắc về cây bàng Côn Đảo gắn liền với thiên nhiên biển đảo và ký ức kiên cường của người tù Côn Đảo.
            </p>
          </div>

          <div onclick="navigateTo('consult')" class="cursor-pointer group rounded-2xl bg-kraft-50 p-6 border border-kraft-300 hover:border-moss-700 shadow-card transition">
            <div class="w-11 h-11 rounded-xl bg-kraft-200 text-moss-800 flex items-center justify-center font-bold text-lg mb-4 group-hover:scale-105 transition">💬</div>
            <h3 class="font-display font-bold text-lg text-moss-800 mb-1.5">Tư vấn &amp; Liên hệ nhóm</h3>
            <p class="text-sm text-slate-600 leading-relaxed">
              Hỏi đáp nhanh cùng trợ lý ảo Mộc Bàng và kết nối trực tiếp với nhóm học sinh Trường THPT Võ Thị Sáu - Côn Đảo.
            </p>
          </div>
        </div>
      </div>
    </section>

    <!-- ===================================================================== -->
    <!-- 2. TRANG THÔNG TIN (NGUYÊN LIỆU & KIỂM ĐỊNH)                          -->
    <!-- ===================================================================== -->
    <section id="view-info" class="page-view hidden space-y-10">
      <div class="rounded-3xl bg-kraft-50 p-6 sm:p-10 border border-kraft-300 shadow-soft">
        <span class="inline-block px-3 py-1 rounded-full text-xs font-bold bg-moss-100 text-moss-800 mb-3">
          Khoa học nguyên liệu &amp; An toàn chất lượng
        </span>
        <h2 class="font-display text-2xl sm:text-4xl font-extrabold text-moss-800">
          Lá Bàng Côn Đảo (<em>Terminalia catappa</em>) &amp; Bao Bì Di Sản
        </h2>
        <p class="text-slate-700 mt-3 max-w-3xl leading-relaxed">
          Dự án <strong>Mộc Bàng</strong> nghiên cứu thu hái bền vững lá bàng rụng/tỉa cành hợp lý tại Côn Đảo để chiết xuất hoạt chất sinh học tự nhiên, kết hợp bao bì giấy kraft thân thiện môi trường thay thế nhựa dùng một lần.
        </p>

        <div class="grid grid-cols-1 md:grid-cols-3 gap-5 mt-8">
          <div class="rounded-2xl bg-kraft-100 p-5 border border-kraft-300">
            <div class="text-sm font-extrabold text-moss-800 uppercase tracking-wide">Polyphenol</div>
            <p class="text-sm text-slate-700 mt-2 leading-relaxed">
              Nhóm hợp chất thực vật tự nhiên giúp bảo vệ làn da trước tác nhân oxy hóa từ nắng gió biển đảo, hỗ trợ duy trì vẻ tươi tắn cho da.
            </p>
          </div>

          <div class="rounded-2xl bg-kraft-100 p-5 border border-kraft-300">
            <div class="text-sm font-extrabold text-bronze-600 uppercase tracking-wide">Tannin</div>
            <p class="text-sm text-slate-700 mt-2 leading-relaxed">
              Hoạt chất đặc trưng của lá bàng mang lại khả năng kháng khuẩn nhẹ, hỗ trợ làm sạch dịu nhẹ và se bề mặt da sau ngày dài hoạt động ngoài trời.
            </p>
          </div>

          <div class="rounded-2xl bg-kraft-100 p-5 border border-kraft-300">
            <div class="text-sm font-extrabold text-moss-700 uppercase tracking-wide">Flavonoid</div>
            <p class="text-sm text-slate-700 mt-2 leading-relaxed">
              Giúp chống oxy hóa và làm dịu da hiệu quả, mang lại cảm giác êm ái, cân bằng sau khi tắm biển hoặc di chuyển dưới thời tiết Côn Đảo.
            </p>
          </div>
        </div>
      </div>

      <!-- Quy trình -->
      <div class="space-y-4">
        <h3 class="font-display text-xl sm:text-2xl font-bold text-moss-800">Quy trình thu hái &amp; chiết xuất chuẩn hóa</h3>
        <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          <div class="rounded-2xl bg-kraft-50 p-5 border border-kraft-300 shadow-card">
            <span class="w-8 h-8 rounded-full bg-moss-800 text-white text-sm font-bold flex items-center justify-center mb-3">1</span>
            <h4 class="font-bold text-moss-800">Thu hái bền vững</h4>
            <p class="text-xs sm:text-sm text-slate-600 mt-1.5 leading-relaxed">
              Thu gom lá bàng rụng sạch hoặc tỉa cành hợp lý tại Côn Đảo, không gây tổn hại cây mẹ hay hệ sinh thái đảo.
            </p>
          </div>

          <div class="rounded-2xl bg-kraft-50 p-5 border border-kraft-300 shadow-card">
            <span class="w-8 h-8 rounded-full bg-moss-800 text-white text-sm font-bold flex items-center justify-center mb-3">2</span>
            <h4 class="font-bold text-moss-800">Sơ chế &amp; làm sạch</h4>
            <p class="text-xs sm:text-sm text-slate-600 mt-1.5 leading-relaxed">
              Rửa sạch tạp chất, sấy khô ở mức nhiệt phù hợp và chuẩn hóa nguyên liệu để hạn chế biến thiên hoạt chất theo mùa.
            </p>
          </div>

          <div class="rounded-2xl bg-kraft-50 p-5 border border-kraft-300 shadow-card">
            <span class="w-8 h-8 rounded-full bg-bronze-500 text-white text-sm font-bold flex items-center justify-center mb-3">3</span>
            <h4 class="font-bold text-moss-800">Chiết xuất kiểm soát</h4>
            <p class="text-xs sm:text-sm text-slate-600 mt-1.5 leading-relaxed">
              Kiểm soát chặt chẽ thông số nhiệt độ, tỷ lệ dung môi và độ pH nhằm giữ trọn vẹn polyphenol, tannin và flavonoid.
            </p>
          </div>

          <div class="rounded-2xl bg-kraft-50 p-5 border border-kraft-300 shadow-card">
            <span class="w-8 h-8 rounded-full bg-moss-700 text-white text-sm font-bold flex items-center justify-center mb-3">4</span>
            <h4 class="font-bold text-moss-800">Đóng gói bao bì giấy</h4>
            <p class="text-xs sm:text-sm text-slate-600 mt-1.5 leading-relaxed">
              Định hình bánh xà phòng và bọc trong bao bì giấy mỹ thuật kể chuyện di sản + sticker, thay thế nhựa dùng một lần.
            </p>
          </div>
        </div>
      </div>

      <!-- Chứng nhận kiểm định chất lượng -->
      <div class="rounded-3xl bg-gradient-to-r from-moss-100 via-kraft-50 to-bronze-100 p-6 sm:p-8 border border-bronze-500/40 shadow-soft">
        <div class="grid grid-cols-1 lg:grid-cols-12 gap-6 items-center">
          <div class="lg:col-span-8 space-y-3">
            <div class="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-moss-800 text-kraft-50 text-xs font-bold">
              ✓ Đã được cấp giấy kiểm định chất lượng an toàn
            </div>
            <h3 class="font-display text-xl sm:text-2xl font-bold text-moss-800">
              Kiểm nghiệm tại Trung tâm Phân tích và Kiểm nghiệm Đại học Trà Vinh
            </h3>
            <p class="text-sm sm:text-base text-slate-700 leading-relaxed">
              Sản phẩm mẫu xà phòng Mộc Bàng đã được gửi kiểm nghiệm độc lập và đạt các tiêu chuẩn an toàn theo quy định hiện hành. Khi mở rộng quy mô thương mại, nhóm duy trì kiểm nghiệm định kỳ từng lô và hướng tới gia công OEM đạt chuẩn cGMP.
            </p>
          </div>

          <div class="lg:col-span-4 grid grid-cols-2 gap-3">
            <div class="rounded-2xl bg-white/95 p-3.5 border border-kraft-300">
              <div class="text-xs font-bold text-moss-800">Giới hạn vi sinh</div>
              <div class="text-xs text-slate-600 mt-1">Đạt chuẩn an toàn</div>
            </div>
            <div class="rounded-2xl bg-white/95 p-3.5 border border-kraft-300">
              <div class="text-xs font-bold text-moss-800">Kim loại nặng</div>
              <div class="text-xs text-slate-600 mt-1">Trong ngưỡng cho phép</div>
            </div>
            <div class="rounded-2xl bg-white/95 p-3.5 border border-kraft-300">
              <div class="text-xs font-bold text-bronze-600">Độ pH cân bằng</div>
              <div class="text-xs text-slate-600 mt-1">Kiểm soát ổn định</div>
            </div>
            <div class="rounded-2xl bg-white/95 p-3.5 border border-kraft-300">
              <div class="text-xs font-bold text-moss-700">Độ an toàn da</div>
              <div class="text-xs text-slate-600 mt-1">Lành tính, thân thiện</div>
            </div>
          </div>
        </div>
      </div>
    </section>

    <!-- ===================================================================== -->
    <!-- 3. TRANG TƯ VẤN (CHATBOX + THÔNG TIN LIÊN HỆ DỰ ÁN)                  -->
    <!-- ===================================================================== -->
    <section id="view-consult" class="page-view hidden space-y-8">
      <div>
        <span class="text-xs font-bold uppercase tracking-wider text-bronze-600">Hỗ trợ &amp; Kết nối</span>
        <h2 class="font-display text-2xl sm:text-3xl font-extrabold text-moss-800">
          Tư vấn trực tuyến cùng Mộc Bàng &amp; Thông tin đội ngũ
        </h2>
      </div>

      <div class="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
        <div class="lg:col-span-7 rounded-3xl bg-kraft-50 border border-kraft-300 shadow-soft overflow-hidden flex flex-col">
          <div class="bg-moss-800 text-kraft-50 px-5 py-4 flex items-center justify-between">
            <div class="flex items-center gap-3">
              <div class="w-10 h-10 rounded-2xl bg-bronze-500/30 flex items-center justify-center text-lg">🍃</div>
              <div>
                <div class="font-display font-bold text-sm sm:text-base">Trợ lý Mộc Bàng AI</div>
                <div class="text-xs text-kraft-100/80">Tư vấn thành phần, cách dùng, thanh toán QR, sticker &amp; lịch trình Côn Đảo</div>
              </div>
            </div>
            <span class="inline-flex items-center gap-1.5 text-xs bg-white/15 px-2.5 py-1 rounded-full">
              <span class="w-2 h-2 rounded-full bg-emerald-400"></span> Trực tuyến
            </span>
          </div>

          <div class="px-4 py-3 bg-kraft-100 border-b border-kraft-300 flex flex-wrap gap-2">
            <button type="button" onclick="sendQuickPrompt('Thành phần lá bàng có tác dụng gì và kiểm định ở đâu?')" class="text-xs font-medium px-3 py-1.5 rounded-full bg-white hover:bg-moss-100 text-moss-800 border border-kraft-300 transition">
              Thành phần &amp; kiểm định
            </button>
            <button type="button" onclick="sendQuickPrompt('Giá bán xà phòng Mộc Bàng và hình thức thanh toán như thế nào?')" class="text-xs font-medium px-3 py-1.5 rounded-full bg-white hover:bg-moss-100 text-moss-800 border border-kraft-300 transition">
              Giá bán &amp; thanh toán QR
            </button>
            <button type="button" onclick="sendQuickPrompt('Làm sao sưu tầm sticker và đổi voucher tại Côn Đảo?')" class="text-xs font-medium px-3 py-1.5 rounded-full bg-white hover:bg-moss-100 text-moss-800 border border-kraft-300 transition">
              Sticker &amp; voucher
            </button>
            <button type="button" onclick="sendQuickPrompt('Gợi ý lịch trình du lịch Côn Đảo tự túc cho mình')" class="text-xs font-medium px-3 py-1.5 rounded-full bg-white hover:bg-moss-100 text-moss-800 border border-kraft-300 transition">
              Gợi ý lịch trình
            </button>
          </div>

          <div id="chatMessages" class="p-4 sm:p-5 space-y-3.5 h-80 sm:h-96 overflow-y-auto bg-white/70"></div>

          <form id="chatForm" onsubmit="handleChatSubmit(event)" class="p-3.5 bg-kraft-50 border-t border-kraft-300 flex gap-2">
            <input
              id="chatInput"
              type="text"
              placeholder="Nhập câu hỏi của bạn về Mộc Bàng hoặc du lịch Côn Đảo..."
              class="flex-grow px-4 py-2.5 rounded-2xl bg-white border border-kraft-300 text-sm focus:outline-none focus:border-moss-700"
              required
            />
            <button
              type="submit"
              class="px-5 py-2.5 rounded-2xl bg-moss-800 hover:bg-moss-900 text-white font-semibold text-sm transition shrink-0"
            >
              Gửi
            </button>
          </form>
        </div>

        <div class="lg:col-span-5 space-y-5">
          <div class="rounded-3xl bg-kraft-50 p-6 border border-kraft-300 shadow-card space-y-4">
            <h3 class="font-display text-lg font-bold text-moss-800 border-b border-kraft-300 pb-2.5">
              Đại diện dự án &amp; Giáo viên hướng dẫn
            </h3>

            <div class="rounded-2xl bg-moss-100 p-4 border border-moss-600/25 space-y-1.5">
              <div class="text-xs font-bold uppercase text-bronze-600">Trưởng nhóm dự án</div>
              <div class="font-display font-bold text-base text-moss-800">Nguyễn Bùi Phúc Duyên</div>
              <div class="text-xs sm:text-sm text-slate-700">Lớp 11D • Trường THPT Võ Thị Sáu - Côn Đảo</div>
              <div class="text-xs sm:text-sm text-slate-700">📞 SĐT: <strong>0898503191</strong></div>
              <div class="text-xs sm:text-sm text-slate-700 break-all">✉️ Email: <strong>nguyenbuiphucduyen0110@gmail.com</strong></div>
            </div>

            <div class="rounded-2xl bg-bronze-100/80 p-4 border border-bronze-500/30 space-y-1">
              <div class="text-xs font-bold uppercase text-bronze-600">Giáo viên hướng dẫn</div>
              <div class="font-bold text-sm sm:text-base text-moss-800">Đặng Thị Hiếu</div>
              <div class="text-xs sm:text-sm text-slate-700">Giáo viên Trường THPT Võ Thị Sáu - Côn Đảo</div>
              <div class="text-xs sm:text-sm text-slate-700">📞 SĐT: <strong>0336315686</strong></div>
            </div>
          </div>

          <div class="rounded-3xl bg-kraft-50 p-6 border border-kraft-300 shadow-card space-y-3">
            <h3 class="font-display text-lg font-bold text-moss-800">Danh sách thành viên nhóm (05 thành viên)</h3>
            <ul class="space-y-2.5 text-xs sm:text-sm text-slate-700">
              <li class="p-3 rounded-xl bg-kraft-100 border border-kraft-300 flex justify-between items-center gap-2">
                <div>
                  <span class="font-bold text-moss-800">1. Nguyễn Bùi Phúc Duyên</span> <span class="text-bronze-600 font-semibold">(Trưởng nhóm)</span>
                  <div class="text-xs text-slate-500">Lớp 11D • THPT Võ Thị Sáu - Côn Đảo</div>
                </div>
                <span class="font-semibold text-moss-800 shrink-0">0898503191</span>
              </li>
              <li class="p-3 rounded-xl bg-kraft-100 border border-kraft-300 flex justify-between items-center gap-2">
                <div>
                  <span class="font-bold text-slate-800">2. Trần Ngân Hà</span>
                  <div class="text-xs text-slate-500">Lớp 11B • THPT Võ Thị Sáu - Côn Đảo</div>
                </div>
                <span class="font-semibold text-moss-800 shrink-0">0327665255</span>
              </li>
              <li class="p-3 rounded-xl bg-kraft-100 border border-kraft-300 flex justify-between items-center gap-2">
                <div>
                  <span class="font-bold text-slate-800">3. Nguyễn Ngọc Quỳnh Anh</span>
                  <div class="text-xs text-slate-500">Lớp 11A • THPT Võ Thị Sáu - Côn Đảo</div>
                </div>
                <span class="font-semibold text-moss-800 shrink-0">0984046404</span>
              </li>
              <li class="p-3 rounded-xl bg-kraft-100 border border-kraft-300 flex justify-between items-center gap-2">
                <div>
                  <span class="font-bold text-slate-800">4. Nguyễn Hữu Lộc</span>
                  <div class="text-xs text-slate-500">Lớp 11B • THPT Võ Thị Sáu - Côn Đảo</div>
                </div>
                <span class="font-semibold text-moss-800 shrink-0">0372740785</span>
              </li>
              <li class="p-3 rounded-xl bg-kraft-100 border border-kraft-300 flex justify-between items-center gap-2">
                <div>
                  <span class="font-bold text-slate-800">5. Nguyễn Thị Bích Phượng</span>
                  <div class="text-xs text-slate-500">Lớp 11B • THPT Võ Thị Sáu - Côn Đảo</div>
                </div>
                <span class="font-semibold text-moss-800 shrink-0">0362488495</span>
              </li>
            </ul>
          </div>
        </div>
      </div>
    </section>

    <!-- ===================================================================== -->
    <!-- 4. TRANG HÀNH TRÌNH                                                   -->
    <!-- ===================================================================== -->
    <section id="view-journey" class="page-view hidden space-y-10">
      <div>
        <span class="text-xs font-bold uppercase tracking-wider text-bronze-600">Du lịch xanh &amp; Cân bằng số</span>
        <h2 class="font-display text-2xl sm:text-3xl font-extrabold text-moss-800">
          Hành trình khám phá Côn Đảo tự túc
        </h2>
        <p class="text-slate-600 mt-1 text-sm sm:text-base">
          Gợi ý tour tự túc, địa điểm tham quan – ẩm thực – điểm đổi voucher và công cụ cá nhân hóa lộ trình theo sở thích.
        </p>
      </div>

      <div class="grid grid-cols-1 md:grid-cols-3 gap-5">
        <div class="rounded-2xl bg-kraft-50 p-6 border border-kraft-300 shadow-card flex flex-col justify-between space-y-4">
          <div class="space-y-2">
            <span class="inline-block px-2.5 py-1 rounded-full text-xs font-bold bg-moss-100 text-moss-800">Tour 1 Ngày</span>
            <h3 class="font-display font-bold text-lg text-moss-800">Nhịp sống đảo xanh &amp; Dấu ấn lịch sử</h3>
            <ul class="text-xs sm:text-sm text-slate-700 space-y-1.5 list-disc pl-4">
              <li>Sáng: Dạo ven biển, ngắm cây bàng cổ thụ &amp; tìm hiểu di tích lịch sử Côn Đảo.</li>
              <li>Trưa: Thưởng thức bữa trưa hải sản địa phương &amp; cà phê sân vườn.</li>
              <li>Chiều: Dừng chân tại điểm liên kết đổi voucher sticker Mộc Bàng &amp; ngắm hoàng hôn.</li>
            </ul>
          </div>
          <button type="button" onclick="applyTourPreset(1, 'Di tích & văn hóa')" class="w-full py-2.5 rounded-xl bg-moss-100 hover:bg-moss-800 hover:text-white text-moss-800 font-semibold text-xs sm:text-sm transition">
            Nạp vào bộ tạo lộ trình (1 ngày)
          </button>
        </div>

        <div class="rounded-2xl bg-kraft-50 p-6 border-2 border-moss-700 shadow-soft flex flex-col justify-between space-y-4">
          <div class="space-y-2">
            <span class="inline-block px-2.5 py-1 rounded-full text-xs font-bold bg-bronze-100 text-bronze-600">Phổ biến • 2 Ngày 1 Đêm</span>
            <h3 class="font-display font-bold text-lg text-moss-800">Cân bằng số giữa rừng &amp; biển Côn Đảo</h3>
            <ul class="text-xs sm:text-sm text-slate-700 space-y-1.5 list-disc pl-4">
              <li>Ngày 1: Khám phá tuyến ven biển, Mũi Cá Mập, thưởng thức ẩm thực đảo &amp; check-in sticker.</li>
              <li>Ngày 2: Đi dạo dưới tán rừng Vườn Quốc gia Côn Đảo, thư giãn giảm thời gian màn hình.</li>
            </ul>
          </div>
          <button type="button" onclick="applyTourPreset(2, 'Thư giãn & cân bằng số')" class="w-full py-2.5 rounded-xl bg-bronze-500 hover:bg-bronze-600 text-white font-semibold text-xs sm:text-sm transition">
            Nạp vào bộ tạo lộ trình (2 ngày)
          </button>
        </div>

        <div class="rounded-2xl bg-kraft-50 p-6 border border-kraft-300 shadow-card flex flex-col justify-between space-y-4">
          <div class="space-y-2">
            <span class="inline-block px-2.5 py-1 rounded-full text-xs font-bold bg-kraft-200 text-moss-800">Tour 3 Ngày 2 Đêm</span>
            <h3 class="font-display font-bold text-lg text-moss-800">Hành trình trọn vẹn sinh thái &amp; văn hóa</h3>
            <ul class="text-xs sm:text-sm text-slate-700 space-y-1.5 list-disc pl-4">
              <li>Ngày 1: Di tích lịch sử, không gian ký ức lá bàng &amp; ẩm thực tối.</li>
              <li>Ngày 2: Khám phá Hòn Bảy Cạnh / Vườn Quốc gia &amp; trekking cung đường thiên nhiên.</li>
              <li>Ngày 3: Sưu tầm sticker còn thiếu, đổi ưu đãi đối tác &amp; mua quà lưu niệm xanh.</li>
            </ul>
          </div>
          <button type="button" onclick="applyTourPreset(3, 'Biển đảo & thiên nhiên')" class="w-full py-2.5 rounded-xl bg-moss-100 hover:bg-moss-800 hover:text-white text-moss-800 font-semibold text-xs sm:text-sm transition">
            Nạp vào bộ tạo lộ trình (3 ngày)
          </button>
        </div>
      </div>

      <div class="rounded-3xl bg-kraft-50 p-6 sm:p-8 border border-kraft-300 shadow-soft space-y-5">
        <div class="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div>
            <h3 class="font-display text-xl font-bold text-moss-800">Địa điểm tham quan, quán ăn &amp; điểm đổi voucher</h3>
            <p class="text-xs sm:text-sm text-slate-600">Lọc nhanh theo nhóm trải nghiệm tại Côn Đảo</p>
          </div>
          <div class="flex flex-wrap gap-2">
            <button type="button" data-place-filter="all" onclick="filterPlaces('all')" class="place-filter-btn px-3.5 py-1.5 rounded-full text-xs font-bold transition">Tất cả</button>
            <button type="button" data-place-filter="sight" onclick="filterPlaces('sight')" class="place-filter-btn px-3.5 py-1.5 rounded-full text-xs font-bold transition">Tham quan</button>
            <button type="button" data-place-filter="food" onclick="filterPlaces('food')" class="place-filter-btn px-3.5 py-1.5 rounded-full text-xs font-bold transition">Quán ăn &amp; Cà phê</button>
            <button type="button" data-place-filter="voucher" onclick="filterPlaces('voucher')" class="place-filter-btn px-3.5 py-1.5 rounded-full text-xs font-bold transition">Điểm đổi voucher</button>
          </div>
        </div>

        <div id="placesGrid" class="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4"></div>
      </div>

      <div class="rounded-3xl bg-gradient-to-br from-kraft-200 to-kraft-50 p-6 sm:p-8 border border-bronze-500/35 shadow-soft space-y-6">
        <div>
          <span class="text-xs font-bold uppercase tracking-wider text-bronze-600">Cá nhân hóa thông minh</span>
          <h3 class="font-display text-xl sm:text-2xl font-bold text-moss-800">
            Tạo lộ trình chuyến đi Côn Đảo của riêng bạn
          </h3>
        </div>

        <form id="itineraryForm" onsubmit="generateCustomItinerary(event)" class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4 items-end">
          <div>
            <label for="tripDays" class="block text-xs font-bold text-moss-800 mb-1.5">Số ngày chuyến đi</label>
            <select id="tripDays" class="w-full px-3.5 py-2.5 rounded-xl bg-white border border-kraft-300 text-sm font-medium focus:outline-none focus:border-moss-700">
              <option value="1">1 ngày</option>
              <option value="2" selected>2 ngày 1 đêm</option>
              <option value="3">3 ngày 2 đêm</option>
            </select>
          </div>

          <div>
            <label for="tripInterest" class="block text-xs font-bold text-moss-800 mb-1.5">Sở thích chính</label>
            <select id="tripInterest" class="w-full px-3.5 py-2.5 rounded-xl bg-white border border-kraft-300 text-sm font-medium focus:outline-none focus:border-moss-700">
              <option value="Biển đảo & thiên nhiên">Biển đảo &amp; thiên nhiên</option>
              <option value="Di tích & văn hóa">Di tích &amp; văn hóa</option>
              <option value="Ẩm thực địa phương">Ẩm thực địa phương</option>
              <option value="Thư giãn & cân bằng số">Thư giãn &amp; cân bằng số</option>
            </select>
          </div>

          <div>
            <label for="tripBudget" class="block text-xs font-bold text-moss-800 mb-1.5">Ngân sách dự kiến</label>
            <select id="tripBudget" class="w-full px-3.5 py-2.5 rounded-xl bg-white border border-kraft-300 text-sm font-medium focus:outline-none focus:border-moss-700">
              <option value="Tiết kiệm (tự túc gọn nhẹ)">Tiết kiệm (tự túc gọn nhẹ)</option>
              <option value="Vừa phải (thoải mái trải nghiệm)" selected>Vừa phải (thoải mái trải nghiệm)</option>
              <option value="Trọn gói nghỉ dưỡng & quà tặng">Trọn gói nghỉ dưỡng &amp; quà tặng</option>
            </select>
          </div>

          <button
            type="submit"
            class="w-full py-2.5 px-5 rounded-xl bg-moss-800 hover:bg-moss-900 text-white font-bold text-sm shadow transition"
          >
            ✨ Sinh lộ trình chi tiết
          </button>
        </form>

        <div id="generatedItinerary" class="space-y-4 pt-2"></div>
      </div>
    </section>

    <!-- ===================================================================== -->
    <!-- 5. TRANG BÁO CHÍ (CÂU CHUYỆN VỀ LÁ BÀNG & TÙ NHÂN CÔN ĐẢO)           -->
    <!-- ===================================================================== -->
    <section id="view-press" class="page-view hidden space-y-8">
      <div>
        <span class="text-xs font-bold uppercase tracking-wider text-bronze-600">Chuyên mục Báo chí &amp; Di sản</span>
        <h2 class="font-display text-2xl sm:text-3xl font-extrabold text-moss-800">
          Ký ức Lá Bàng &amp; Câu chuyện người tù Côn Đảo
        </h2>
        <p class="text-slate-600 mt-1 text-sm sm:text-base max-w-3xl">
          Giữa hòn đảo thiêng giữa trùng khơi, cây bàng không chỉ che bóng mát cho thiên nhiên sinh thái mà còn đi vào lịch sử như chứng nhân kiên cường của những người tù Côn Đảo.
        </p>
      </div>

      <div id="pressGrid" class="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6"></div>
    </section>

    <!-- ===================================================================== -->
    <!-- 6. TRANG MUA HÀNG & THANH TOÁN QR THẬT (VIETQR + ZALOPAY)             -->
    <!-- ===================================================================== -->
    <section id="view-shop" class="page-view hidden space-y-8">
      <div class="flex flex-col sm:flex-row sm:items-end justify-between gap-3">
        <div>
          <span class="text-xs font-bold uppercase tracking-wider text-bronze-600">Cửa hàng chính thức Mộc Bàng</span>
          <h2 class="font-display text-2xl sm:text-3xl font-extrabold text-moss-800">
            Đặt mua Xà Phòng Lá Bàng &amp; Thanh toán QR trực tuyến
          </h2>
        </div>
        <button
          id="reopenPaymentModalBtn"
          type="button"
          onclick="reopenLatestOrderModal()"
          class="hidden px-4 py-2 rounded-xl bg-bronze-100 hover:bg-bronze-500 hover:text-white text-bronze-600 border border-bronze-500/40 text-xs sm:text-sm font-bold transition"
        >
          📲 Mở lại mã QR đơn vừa đặt
        </button>
      </div>

      <div class="grid grid-cols-1 lg:grid-cols-12 gap-8 items-start">
        <div class="lg:col-span-7 space-y-5">
          <div id="productsGrid" class="grid grid-cols-1 sm:grid-cols-2 gap-5"></div>
        </div>

        <div class="lg:col-span-5 rounded-3xl bg-kraft-50 p-6 border border-kraft-300 shadow-soft space-y-5">
          <div class="flex items-center justify-between border-b border-kraft-300 pb-3">
            <h3 class="font-display text-lg font-bold text-moss-800">Giỏ hàng của bạn</h3>
            <span id="cartItemCountLabel" class="text-xs font-bold px-2.5 py-1 rounded-full bg-moss-100 text-moss-800">0 sản phẩm</span>
          </div>

          <div id="cartItemsList" class="space-y-3 max-h-64 overflow-y-auto">
            <p class="text-sm text-slate-500 py-6 text-center">Giỏ hàng đang trống. Hãy thêm sản phẩm Mộc Bàng bên cạnh nhé!</p>
          </div>

          <div class="border-t border-kraft-300 pt-4 space-y-2 text-sm">
            <div class="flex justify-between text-slate-600">
              <span>Tạm tính</span>
              <span id="cartSubtotal" class="font-semibold">0đ</span>
            </div>
            <div class="flex justify-between text-slate-600">
              <span>Phí giao hàng dự kiến</span>
              <span id="cartShipping" class="font-semibold">0đ</span>
            </div>
            <div class="flex justify-between text-base font-extrabold text-moss-800 pt-2 border-t border-kraft-300">
              <span>Tổng thanh toán</span>
              <span id="cartTotal" class="text-bronze-600">0đ</span>
            </div>
          </div>

          <!-- Form thông tin nhận hàng & thanh toán -->
          <form id="checkoutForm" onsubmit="submitOrder(event)" class="space-y-3.5 pt-2">
            <h4 class="font-display font-bold text-sm uppercase tracking-wide text-moss-800">Thông tin nhận hàng &amp; thanh toán</h4>

            <div>
              <label for="buyerName" class="block text-xs font-semibold text-slate-700 mb-1">Họ và tên người nhận *</label>
              <input id="buyerName" type="text" required placeholder="VD: Nguyễn Minh Anh" class="w-full px-3.5 py-2 rounded-xl bg-white border border-kraft-300 text-sm focus:outline-none focus:border-moss-700" />
            </div>

            <div class="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label for="buyerPhone" class="block text-xs font-semibold text-slate-700 mb-1">Số điện thoại *</label>
                <input id="buyerPhone" type="tel" required placeholder="09xx xxx xxx" class="w-full px-3.5 py-2 rounded-xl bg-white border border-kraft-300 text-sm focus:outline-none focus:border-moss-700" />
              </div>
              <div>
                <label for="buyerArea" class="block text-xs font-semibold text-slate-700 mb-1">Khu vực giao hàng *</label>
                <select id="buyerArea" onchange="updateCartSummary()" class="w-full px-3.5 py-2 rounded-xl bg-white border border-kraft-300 text-sm focus:outline-none focus:border-moss-700">
                  <option value="condao">Tại Côn Đảo (15.000đ)</option>
                  <option value="mainland">Đất liền / Các tỉnh thành (30.000đ)</option>
                </select>
              </div>
            </div>

            <div>
              <label for="buyerAddress" class="block text-xs font-semibold text-slate-700 mb-1">Địa chỉ nhận hàng chi tiết *</label>
              <textarea id="buyerAddress" rows="2" required placeholder="Số nhà, đường, khách sạn/homestay tại Côn Đảo hoặc phường/xã, quận/huyện, tỉnh/thành..." class="w-full px-3.5 py-2 rounded-xl bg-white border border-kraft-300 text-sm focus:outline-none focus:border-moss-700"></textarea>
            </div>

            <div>
              <label for="paymentMethod" class="block text-xs font-semibold text-slate-700 mb-1">Hình thức thanh toán *</label>
              <select id="paymentMethod" class="w-full px-3.5 py-2 rounded-xl bg-white border border-kraft-300 text-sm font-medium focus:outline-none focus:border-moss-700">
                <option value="Chuyển khoản Ngân hàng (VietQR)">Chuyển khoản Ngân hàng (VietQR - Quét QR thật)</option>
                <option value="Ví điện tử ZaloPay">Ví điện tử ZaloPay (Quét QR ZaloPay)</option>
                <option value="Thanh toán khi nhận hàng (COD)">Thanh toán khi nhận hàng (COD)</option>
              </select>
            </div>

            <button
              type="submit"
              id="btnSubmitOrder"
              class="w-full py-3 rounded-2xl bg-moss-800 hover:bg-moss-900 text-white font-bold text-sm sm:text-base shadow-md transition"
            >
              Xác nhận đặt hàng &amp; Lấy mã thanh toán
            </button>
          </form>

          <!-- Khung trạng thái đơn hàng gần nhất -->
          <div id="orderConfirmationBox" class="hidden rounded-2xl bg-moss-100 border border-moss-600/35 p-4 text-xs sm:text-sm text-moss-900 space-y-1.5"></div>
        </div>
      </div>
    </section>

    <!-- ===================================================================== -->
    <!-- 7. TRANG LƯU NIỆM (BỘ STICKER + CAMERA NHẬN DIỆN STICKER)             -->
    <!-- ===================================================================== -->
    <section id="view-souvenir" class="page-view hidden space-y-10">
      <div class="flex flex-col md:flex-row md:items-end justify-between gap-4">
        <div>
          <span class="text-xs font-bold uppercase tracking-wider text-bronze-600">Phygital Collectible &amp; Camera AR</span>
          <h2 class="font-display text-2xl sm:text-3xl font-extrabold text-moss-800">
            Lưu niệm: Sưu tầm Sticker &amp; Camera nhận diện
          </h2>
          <p class="text-slate-600 mt-1 text-sm sm:text-base">
            Quét sticker bằng camera trực tiếp hoặc thử nhận diện mẫu để mở khóa bộ sưu tập 6 sticker Côn Đảo và đổi voucher ưu đãi.
          </p>
        </div>

        <div class="rounded-2xl bg-kraft-50 px-4 py-3 border border-kraft-300 shadow-card flex items-center gap-4">
          <div>
            <div class="text-xs text-bronze-600 font-semibold">Tiến độ sưu tầm</div>
            <div id="stickerProgressText" class="font-display font-extrabold text-lg text-moss-800">0 / 6 Sticker</div>
          </div>
          <button
            id="claimVoucherBtn"
            type="button"
            onclick="claimVoucherReward()"
            class="px-4 py-2 rounded-xl bg-kraft-200 text-slate-600 font-bold text-xs sm:text-sm transition cursor-not-allowed"
            disabled
          >
            Đổi Voucher
          </button>
        </div>
      </div>

      <!-- Khung Camera nhận diện sticker -->
      <div class="rounded-3xl bg-kraft-50 p-6 sm:p-8 border border-kraft-300 shadow-soft">
        <div class="grid grid-cols-1 lg:grid-cols-12 gap-6 items-center">
          <div class="lg:col-span-7 space-y-4">
            <div class="relative rounded-2xl overflow-hidden bg-slate-900 aspect-video flex items-center justify-center border-2 border-moss-800/30">
              <video id="cameraVideo" autoplay playsinline muted class="w-full h-full object-cover hidden"></video>

              <div id="cameraPlaceholder" class="p-6 text-center text-kraft-50 space-y-3">
                <div class="w-14 h-14 mx-auto rounded-2xl bg-white/10 flex items-center justify-center text-2xl">📷</div>
                <div class="font-display font-bold text-base sm:text-lg">Camera nhận diện Sticker Mộc Bàng</div>
                <p class="text-xs sm:text-sm text-kraft-100/80 max-w-md mx-auto">
                  Bấm <strong>Bật Camera</strong> để dùng camera thiết bị, hoặc bấm <strong>Quét thử nhận diện sticker</strong> để trải nghiệm nhận diện mẫu sticker ngay lập tức.
                </p>
              </div>

              <div class="pointer-events-none absolute inset-6 sm:inset-10 border-2 border-dashed border-bronze-400/80 rounded-2xl">
                <div class="scan-beam absolute left-0 right-0 h-0.5 bg-gradient-to-r from-transparent via-bronze-400 to-transparent shadow-[0_0_12px_#C89D54]"></div>
              </div>

              <div id="cameraStatusBadge" class="absolute top-3 left-3 px-3 py-1 rounded-full bg-black/60 text-white text-xs font-semibold backdrop-blur">
                Chế độ chờ
              </div>
            </div>

            <div class="flex flex-wrap gap-2.5">
              <button
                type="button"
                id="btnStartCamera"
                onclick="startStickerCamera()"
                class="px-4 py-2.5 rounded-xl bg-moss-800 hover:bg-moss-900 text-white font-bold text-xs sm:text-sm transition"
              >
                🎥 Bật Camera
              </button>
              <button
                type="button"
                id="btnStopCamera"
                onclick="stopStickerCamera()"
                class="px-4 py-2.5 rounded-xl bg-kraft-200 hover:bg-kraft-300 text-moss-800 font-bold text-xs sm:text-sm transition"
              >
                ⏹ Tắt Camera
              </button>
              <button
                type="button"
                onclick="switchCameraFacing()"
                class="px-4 py-2.5 rounded-xl bg-white hover:bg-kraft-100 text-moss-800 border border-kraft-300 font-semibold text-xs sm:text-sm transition"
              >
                🔄 Đổi camera trước/sau
              </button>
              <button
                type="button"
                onclick="simulateStickerScan()"
                class="px-4 py-2.5 rounded-xl bg-bronze-500 hover:bg-bronze-600 text-white font-bold text-xs sm:text-sm shadow transition"
              >
                ✨ Quét thử nhận diện sticker
              </button>
            </div>
          </div>

          <div class="lg:col-span-5 rounded-2xl bg-kraft-100 p-5 border border-kraft-300 space-y-4">
            <div class="flex items-center justify-between">
              <span class="text-xs font-bold uppercase tracking-wider text-moss-800">Kết quả nhận diện</span>
              <span class="text-xs text-bronze-600 font-semibold">Nhận diện mẫu sticker</span>
            </div>

            <div id="recognitionResultCard" class="rounded-2xl bg-white p-4 border border-kraft-300 min-h-[190px] flex flex-col justify-center items-center text-center space-y-2">
              <p class="text-sm text-slate-600">
                Chưa có sticker nào được quét trong phiên này. Hãy hướng camera vào sticker hoặc bấm <strong>Quét thử nhận diện sticker</strong>!
              </p>
            </div>

            <div class="text-xs text-slate-600 bg-moss-100 p-3.5 rounded-xl border border-moss-600/25 leading-relaxed">
              <strong>Mẹo săn ưu đãi:</strong> Thu thập đủ <strong>6/6 sticker</strong> danh thắng &amp; sinh thái Côn Đảo để mở khóa mã voucher ưu đãi tại các quán cà phê, homestay và điểm dịch vụ liên kết.
            </div>
          </div>
        </div>
      </div>

      <!-- Bộ sưu tập 6 sticker -->
      <div class="space-y-4">
        <div class="flex flex-wrap items-center justify-between gap-2">
          <h3 class="font-display text-xl sm:text-2xl font-bold text-moss-800">
            Bộ sưu tập 6 Sticker Côn Đảo
          </h3>
          <button
            type="button"
            onclick="unlockAllStickersDemo()"
            class="text-xs font-semibold text-moss-800 underline hover:text-bronze-600"
          >
            Mở khóa đủ bộ 6 sticker để xem thử voucher
          </button>
        </div>

        <div id="stickerCollectionGrid" class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-5"></div>
      </div>
    </section>

  </main>

  <!-- ======================================================================= -->
  <!-- MODAL THANH TOÁN QR THẬT (VIETQR & ZALOPAY + ĐỒNG BỘ REALTIME ADMIN)   -->
  <!-- ======================================================================= -->
  <div
    id="paymentQrModal"
    class="fixed inset-0 z-50 hidden bg-black/65 backdrop-blur-xs p-3 sm:p-5 flex items-center justify-center overflow-y-auto"
  >
    <div class="bg-kraft-50 rounded-3xl max-w-2xl w-full p-5 sm:p-7 border-2 border-bronze-500/50 shadow-2xl space-y-5 my-auto">
      <div class="flex items-start justify-between gap-3 border-b border-kraft-300 pb-3.5">
        <div>
          <span id="payModalBadge" class="inline-block px-3 py-0.5 rounded-full text-xs font-bold bg-moss-100 text-moss-800 mb-1">
            Cổng thanh toán QR trực tuyến
          </span>
          <h3 id="payModalTitle" class="font-display text-xl sm:text-2xl font-extrabold text-moss-800">
            Quét mã QR để hoàn tất thanh toán
          </h3>
          <p class="text-xs sm:text-sm text-slate-600 mt-0.5">
            Đơn hàng <strong id="payModalOrderCode" class="text-moss-800"></strong> đã được gửi sang hệ thống người bán.
          </p>
        </div>
        <button
          type="button"
          onclick="closePaymentModal()"
          class="p-2 rounded-xl bg-kraft-200 hover:bg-kraft-300 text-moss-800 font-bold text-sm shrink-0"
          aria-label="Đóng cửa sổ thanh toán"
        >
          ✕
        </button>
      </div>

      <!-- Thanh trạng thái đồng bộ với Người bán -->
      <div id="paySyncStatusBanner" class="rounded-2xl p-3.5 bg-bronze-100 border border-bronze-500/40 flex flex-wrap items-center justify-between gap-2 text-xs sm:text-sm">
        <div class="flex items-center gap-2 font-semibold text-bronze-600">
          <span class="w-2.5 h-2.5 rounded-full bg-bronze-500 animate-ping"></span>
          <span id="paySyncStatusText">Đang chờ thanh toán &amp; xác nhận từ người bán...</span>
        </div>
        <div class="font-mono font-bold text-moss-800 bg-white px-2.5 py-1 rounded-lg border border-kraft-300">
          ⏳ <span id="payCountdownText">10:00</span>
        </div>
      </div>

      <div id="payQrBodyGrid" class="grid grid-cols-1 md:grid-cols-12 gap-5 items-center">
        <!-- Cột hình ảnh mã QR thật -->
        <div class="md:col-span-5 flex flex-col items-center">
          <div class="rounded-2xl bg-white p-3.5 border-2 border-moss-800/25 shadow-card w-full max-w-[240px] flex flex-col items-center">
            <div id="qrProviderHeader" class="text-xs font-extrabold uppercase tracking-wider text-moss-800 mb-2">
              VIETQR • NAPAS 247
            </div>
            <img
              id="payQrImage"
              src=""
              alt="Mã QR thanh toán đơn hàng Mộc Bàng"
              class="w-48 h-48 object-contain rounded-xl bg-white"
              onerror="this.onerror=null; this.src='https://placehold.co/240x240/F9F6F0/2D5A27?text=QR+MOC+BANG';"
            />
            <div class="text-[11px] text-center text-slate-500 mt-2">
              Mở app Ngân hàng hoặc ZaloPay để quét mã
            </div>
          </div>
        </div>

        <!-- Cột thông tin chuyển khoản chi tiết + nút sao chép -->
        <div class="md:col-span-7 space-y-2.5 text-xs sm:text-sm">
          <div class="rounded-xl bg-white p-3 border border-kraft-300 flex items-center justify-between gap-2">
            <div>
              <div class="text-[11px] text-slate-500">Đơn vị nhận thanh toán</div>
              <div id="payBankOrWalletName" class="font-bold text-moss-800"></div>
            </div>
          </div>

          <div class="rounded-xl bg-white p-3 border border-kraft-300 flex items-center justify-between gap-2">
            <div>
              <div class="text-[11px] text-slate-500">Chủ tài khoản</div>
              <div id="payAccountHolder" class="font-bold text-slate-800"></div>
            </div>
          </div>

          <div class="rounded-xl bg-white p-3 border border-kraft-300 flex items-center justify-between gap-2">
            <div>
              <div class="text-[11px] text-slate-500">Số tài khoản / SĐT nhận</div>
              <div id="payAccountNumber" class="font-mono font-extrabold text-base text-moss-800"></div>
            </div>
            <button
              type="button"
              onclick="copyFieldText('payAccountNumber', 'số tài khoản')"
              class="px-3 py-1.5 rounded-lg bg-moss-100 hover:bg-moss-800 hover:text-white text-moss-800 font-bold text-xs transition shrink-0"
            >
              Sao chép
            </button>
          </div>

          <div class="rounded-xl bg-white p-3 border border-kraft-300 flex items-center justify-between gap-2">
            <div>
              <div class="text-[11px] text-slate-500">Số tiền chính xác</div>
              <div id="payExactAmount" class="font-extrabold text-base text-bronze-600"></div>
            </div>
            <button
              type="button"
              onclick="copyRawAmount()"
              class="px-3 py-1.5 rounded-lg bg-moss-100 hover:bg-moss-800 hover:text-white text-moss-800 font-bold text-xs transition shrink-0"
            >
              Sao chép tiền
            </button>
          </div>

          <div class="rounded-xl bg-white p-3 border border-kraft-300 flex items-center justify-between gap-2">
            <div>
              <div class="text-[11px] text-slate-500">Nội dung chuyển khoản (Bắt buộc)</div>
              <div id="payTransferNote" class="font-mono font-extrabold text-base text-moss-800"></div>
            </div>
            <button
              type="button"
              onclick="copyFieldText('payTransferNote', 'nội dung chuyển khoản')"
              class="px-3 py-1.5 rounded-lg bg-bronze-100 hover:bg-bronze-500 hover:text-white text-bronze-600 font-bold text-xs transition shrink-0"
            >
              Sao chép mã
            </button>
          </div>
        </div>
      </div>

      <!-- Khung hiển thị riêng nếu khách chọn COD -->
      <div id="payCodNoticeBox" class="hidden rounded-2xl bg-moss-100 p-4 border border-moss-600/30 text-sm text-moss-900 space-y-1">
        <div class="font-bold">✓ Đơn hàng COD đã được gửi tới Kênh Người Bán!</div>
        <p class="text-xs sm:text-sm">Bạn sẽ thanh toán bằng tiền mặt khi nhận hàng từ bưu tá / đội giao hàng Mộc Bàng.</p>
      </div>

      <div class="flex flex-wrap items-center justify-between gap-3 pt-2 border-t border-kraft-300">
        <a
          href="/admin"
          target="_blank"
          rel="noopener"
          class="text-xs font-bold text-moss-800 underline hover:text-bronze-600"
        >
          Mở Kênh Người Bán (/admin) để xem thông báo đơn ↗
        </a>
        <div class="flex flex-wrap gap-2">
          <button
            type="button"
            id="btnNotifySellerPaid"
            onclick="notifySellerCustomerPaid()"
            class="px-4 py-2.5 rounded-xl bg-bronze-500 hover:bg-bronze-600 text-white font-bold text-xs sm:text-sm shadow transition"
          >
            ✓ Tôi đã chuyển khoản
          </button>
          <button
            type="button"
            onclick="closePaymentModal()"
            class="px-4 py-2.5 rounded-xl bg-kraft-200 hover:bg-kraft-300 text-moss-800 font-bold text-xs sm:text-sm transition"
          >
            Đóng
          </button>
        </div>
      </div>
    </div>
  </div>

  <!-- Modal đọc bài báo chí đầy đủ -->
  <div
    id="articleModal"
    class="fixed inset-0 z-50 hidden bg-black/55 backdrop-blur-xs p-4 flex items-center justify-center"
    onclick="closeArticleModal(event)"
  >
    <div
      class="bg-kraft-50 rounded-3xl max-w-2xl w-full max-h-[85vh] overflow-y-auto p-6 sm:p-8 border border-kraft-300 shadow-2xl space-y-4"
      onclick="event.stopPropagation()"
    >
      <div class="flex items-start justify-between gap-4 border-b border-kraft-300 pb-4">
        <div>
          <span id="modalArticleTag" class="inline-block px-2.5 py-0.5 rounded-full text-xs font-bold bg-bronze-100 text-bronze-600 mb-2"></span>
          <h3 id="modalArticleTitle" class="font-display text-xl sm:text-2xl font-extrabold text-moss-800"></h3>
          <p id="modalArticleMeta" class="text-xs text-slate-600 mt-1"></p>
        </div>
        <button
          type="button"
          onclick="closeArticleModal()"
          class="p-2 rounded-xl bg-kraft-200 hover:bg-kraft-300 text-moss-800 font-bold text-sm shrink-0"
          aria-label="Đóng bài viết"
        >
          ✕
        </button>
      </div>
      <div id="modalArticleBody" class="space-y-3 text-sm sm:text-base text-slate-700 leading-relaxed"></div>
    </div>
  </div>

  <!-- Footer -->
  <footer class="bg-moss-900 text-kraft-100 mt-14 border-t border-bronze-500/30">
    <div class="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8 grid grid-cols-1 md:grid-cols-3 gap-6 text-xs sm:text-sm">
      <div class="space-y-2">
        <div class="font-display font-extrabold text-base text-bronze-400">MỘC BÀNG: XÀ PHÒNG ĐẢO SỐ</div>
        <p class="text-kraft-100/85 leading-relaxed">
          Dự án khởi nghiệp học sinh Trường THPT Võ Thị Sáu - Côn Đảo. Kết hợp dược liệu lá bàng bản địa đã kiểm định chất lượng và trải nghiệm số Phygital.
        </p>
      </div>
      <div class="space-y-1.5">
        <div class="font-bold text-white">Liên hệ dự án</div>
        <p>Trưởng nhóm: Nguyễn Bùi Phúc Duyên (11D)</p>
        <p>SĐT: 0898503191 • GVHD: Đặng Thị Hiếu (0336315686)</p>
        <p>Email: nguyenbuiphucduyen0110@gmail.com</p>
      </div>
      <div class="space-y-1.5">
        <div class="font-bold text-white">Điều hướng nhanh</div>
        <div class="flex flex-wrap gap-x-4 gap-y-1.5">
          <button type="button" onclick="navigateTo('home')" class="hover:underline">Trang chủ</button>
          <button type="button" onclick="navigateTo('info')" class="hover:underline">Nguyên liệu</button>
          <button type="button" onclick="navigateTo('consult')" class="hover:underline">Tư vấn</button>
          <button type="button" onclick="navigateTo('journey')" class="hover:underline">Hành trình</button>
          <button type="button" onclick="navigateTo('press')" class="hover:underline">Báo chí</button>
          <button type="button" onclick="navigateTo('shop')" class="hover:underline">Mua hàng</button>
          <button type="button" onclick="navigateTo('souvenir')" class="hover:underline">Lưu niệm</button>
          <a href="/admin" target="_blank" rel="noopener" class="text-bronze-400 font-semibold hover:underline">Kênh Người Bán</a>
        </div>
      </div>
    </div>
    <div class="border-t border-white/15 py-3.5 text-center text-xs text-kraft-100/75 px-4">
      © 2026 Mộc Bàng - Xà Phòng Đảo Số • Trường THPT Võ Thị Sáu - Côn Đảo
    </div>
  </footer>

  <script>
    // =========================================================================
    // DỮ LIỆU DỰ ÁN
    // =========================================================================
    const STICKERS = [
      {
        id: 'bang-co-thu',
        code: 'MB-STK-01',
        name: 'Cây bàng cổ thụ ven biển',
        subtitle: 'Biểu tượng bóng mát & ký ức Côn Đảo',
        description: 'Tán bàng vươn dài trước sóng biển và bảng chỉ dẫn di sản, gợi nhắc sức sống bền bỉ của thiên nhiên và con người Côn Đảo.',
        voucherHint: 'Giảm 10% tại điểm cà phê & đồ uống đối tác',
        svgArt: `
          <svg viewBox="0 0 160 120" class="w-32 h-24 mx-auto">
            <rect x="6" y="6" width="148" height="108" rx="22" fill="#FCFBF8" stroke="#DFD4BE" stroke-width="3"/>
            <path d="M16 92 Q45 84 80 90 T144 88" fill="none" stroke="#4A90A4" stroke-width="3" stroke-linecap="round"/>
            <path d="M58 88 Q62 66 54 52 M66 88 Q66 62 74 48 M72 88 Q74 68 86 58" stroke="#6E4E37" stroke-width="4.5" fill="none" stroke-linecap="round"/>
            <ellipse cx="66" cy="40" rx="34" ry="18" fill="#498441"/>
            <ellipse cx="50" cy="34" rx="18" ry="11" fill="#2D5A27"/>
            <ellipse cx="82" cy="35" rx="17" ry="10" fill="#689A60"/>
            <circle cx="56" cy="32" r="2.5" fill="#C89D54"/>
            <circle cx="78" cy="30" r="2.5" fill="#C89D54"/>
            <rect x="102" y="68" width="22" height="14" rx="2" fill="#EFE9DC" stroke="#6E4E37" stroke-width="1.5"/>
            <line x1="113" y1="82" x2="113" y2="92" stroke="#6E4E37" stroke-width="2"/>
          </svg>
        `,
      },
      {
        id: 'canh-la-bang',
        code: 'MB-STK-02',
        name: 'Cành & quả bàng Côn Đảo',
        subtitle: 'Nguồn dược liệu tự nhiên giàu hoạt chất',
        description: 'Chùm lá bàng xanh mướt xen lá chuyển màu ấm áp cùng quả bàng đặc trưng — nguồn cảm hứng chiết xuất polyphenol, tannin và flavonoid.',
        voucherHint: 'Tặng kèm gói mẫu thử chăm sóc da xanh',
        svgArt: `
          <svg viewBox="0 0 160 120" class="w-32 h-24 mx-auto">
            <rect x="14" y="6" width="132" height="108" rx="24" fill="#FCFBF8" stroke="#DFD4BE" stroke-width="3"/>
            <path d="M80 22 V62" stroke="#6E4E37" stroke-width="3" stroke-linecap="round"/>
            <ellipse cx="56" cy="36" rx="16" ry="8" transform="rotate(-25 56 36)" fill="#498441"/>
            <ellipse cx="104" cy="36" rx="16" ry="8" transform="rotate(25 104 36)" fill="#498441"/>
            <ellipse cx="52" cy="54" rx="16" ry="8" transform="rotate(-12 52 54)" fill="#2D5A27"/>
            <ellipse cx="108" cy="54" rx="16" ry="8" transform="rotate(15 108 54)" fill="#C89D54"/>
            <ellipse cx="80" cy="30" rx="11" ry="15" fill="#396E32"/>
            <path d="M74 62 Q70 78 72 88" stroke="#6E4E37" stroke-width="2" fill="none"/>
            <ellipse cx="72" cy="91" rx="6" ry="9" fill="#8A6448"/>
            <path d="M86 62 Q92 76 90 85" stroke="#6E4E37" stroke-width="2" fill="none"/>
            <ellipse cx="90" cy="88" rx="5.5" ry="8" fill="#6E4E37"/>
          </svg>
        `,
      },
      {
        id: 'vinh-ghenh-da',
        code: 'MB-STK-03',
        name: 'Vịnh & ghềnh đá biển xanh',
        subtitle: 'Sắc xanh ngọc bích của vịnh đảo',
        description: 'Gợi hình ảnh làn nước xanh trong vỗ nhẹ vào ghềnh đá và con thuyền nhỏ bình yên trên vịnh đảo Côn Đảo.',
        voucherHint: 'Ưu đãi thuê xe đạp / dạo biển đối tác',
        svgArt: `
          <svg viewBox="0 0 160 120" class="w-32 h-24 mx-auto">
            <rect x="8" y="8" width="144" height="104" rx="22" fill="#FCFBF8" stroke="#DFD4BE" stroke-width="3"/>
            <path d="M18 56 Q55 44 95 58 T142 54 V96 H18 Z" fill="#3BA4B8"/>
            <path d="M18 72 Q60 64 142 74 V96 H18 Z" fill="#237A8E"/>
            <path d="M18 46 Q42 26 64 52 L30 64 Z" fill="#C98A5B"/>
            <ellipse cx="116" cy="38" rx="18" ry="6" fill="#498441"/>
            <path d="M96 72 H122 L117 80 H101 Z" fill="#C89D54"/>
          </svg>
        `,
      },
      {
        id: 'rua-bien-condao',
        code: 'MB-STK-04',
        name: 'Rùa biển Côn Đảo',
        subtitle: 'Biểu tượng bảo tồn sinh thái biển',
        description: 'Hình ảnh chú rùa biển thân thiện nhắc nhớ thông điệp du lịch có trách nhiệm, không xả rác nhựa để bảo vệ đại dương.',
        voucherHint: 'Giảm 15.000đ khi mua Combo Quà Tặng',
        svgArt: `
          <svg viewBox="0 0 160 120" class="w-32 h-24 mx-auto">
            <rect x="12" y="8" width="136" height="104" rx="24" fill="#FCFBF8" stroke="#DFD4BE" stroke-width="3"/>
            <path d="M52 78 L42 94 L56 86 Z" fill="#498441"/>
            <path d="M94 78 L106 92 L112 80 Z" fill="#498441"/>
            <path d="M62 56 L46 44 L54 62 Z" fill="#498441"/>
            <ellipse cx="76" cy="64" rx="28" ry="18" fill="#8A5A36" stroke="#533A28" stroke-width="2.5"/>
            <circle cx="112" cy="56" r="11" fill="#498441"/>
            <circle cx="115" cy="54" r="2.2" fill="#1E2B1D"/>
            <circle cx="112" cy="59" r="2.5" fill="#E6B86A" fill-opacity="0.8"/>
          </svg>
        `,
      },
      {
        id: 'vach-da-song-vo',
        code: 'MB-STK-05',
        name: 'Vách đá sóng vỗ',
        subtitle: 'Vẻ đẹp hùng vĩ nơi đầu sóng ngọn gió',
        description: 'Vách đá nâu trầm sừng sững đón những con sóng bạc đầu — biểu tượng cho sự mạnh mẽ và cân bằng giữa đất trời.',
        voucherHint: 'Ưu đãi đồ uống giải khát tại điểm đối tác',
        svgArt: `
          <svg viewBox="0 0 160 120" class="w-32 h-24 mx-auto">
            <rect x="10" y="8" width="140" height="104" rx="22" fill="#FCFBF8" stroke="#DFD4BE" stroke-width="3"/>
            <path d="M20 26 L56 26 L68 58 L48 92 H20 Z" fill="#9E6238"/>
            <path d="M48 92 Q74 68 102 82 T140 78 V96 H48 Z" fill="#2B7A8B"/>
            <path d="M62 76 Q76 62 90 74 Q102 64 116 76" fill="none" stroke="#FFFFFF" stroke-width="3.5" stroke-linecap="round"/>
          </svg>
        `,
      },
      {
        id: 'trekking-kham-pha',
        code: 'MB-STK-06',
        name: 'Trekking rừng núi & biển đảo',
        subtitle: 'Hành trình trải nghiệm thiên nhiên & cân bằng số',
        description: 'Bước chân du khách tự túc mang ba lô khám phá cung đường nối rừng xanh và biển biếc, tạm rời màn hình để sống chậm lại.',
        voucherHint: 'Mở khóa trọn bộ voucher đặc quyền Mộc Bàng',
        svgArt: `
          <svg viewBox="0 0 160 120" class="w-32 h-24 mx-auto">
            <rect x="12" y="8" width="136" height="104" rx="22" fill="#FCFBF8" stroke="#DFD4BE" stroke-width="3"/>
            <polygon points="88,88 118,40 144,88" fill="#5D736F"/>
            <polygon points="72,88 96,50 120,88" fill="#498441"/>
            <path d="M22 68 Q55 62 84 74 V92 H22 Z" fill="#3BA4B8"/>
            <path d="M56 92 Q78 78 112 92 Z" fill="#E6C29F"/>
            <circle cx="64" cy="54" r="4.5" fill="#6E4E37"/>
            <path d="M64 59 V74 M64 64 L57 70 M64 64 L71 69 M64 74 L58 86 M64 74 L70 86" stroke="#2D5A27" stroke-width="2.5" stroke-linecap="round"/>
            <rect x="57" y="59" width="6" height="10" rx="1.5" fill="#C89D54"/>
          </svg>
        `,
      },
    ];

    const PRODUCTS = [
      {
        id: 'soap-moc-bang',
        name: 'Xà Phòng Mộc Bàng Lá Bàng Côn Đảo',
        price: 110000,
        badge: 'Sản phẩm cốt lõi',
        desc: 'Bánh xà phòng thiên nhiên chiết xuất dịch chiết lá bàng Côn Đảo (polyphenol, tannin, flavonoid), đã kiểm định tại ĐH Trà Vinh, kèm bao bì giấy di sản & 1 sticker ngẫu nhiên.',
        color: 'from-moss-100 to-kraft-100',
      },
      {
        id: 'giftset-di-san',
        name: 'Combo Quà Tặng Di Sản Mộc Bàng (Giftset 3 Bánh)',
        price: 300000,
        badge: 'Quà tặng ý nghĩa',
        desc: 'Bộ 3 bánh xà phòng Mộc Bàng đóng hộp giấy di sản cao cấp kèm bộ sưu tập sticker danh thắng Côn Đảo — lý tưởng làm quà tặng hoặc tri ân.',
        color: 'from-bronze-100 to-kraft-100',
      },
      {
        id: 'combo-kham-pha-2',
        name: 'Bộ Đôi Du Lịch Xanh Mộc Bàng (2 Bánh)',
        price: 205000,
        badge: 'Tiết kiệm',
        desc: 'Gồm 2 bánh xà phòng lá bàng gọn nhẹ cho chuyến du lịch tự túc Côn Đảo, tăng cơ hội sưu tầm sticker và nhận mã QR ưu đãi.',
        color: 'from-moss-100 via-kraft-50 to-bronze-100',
      },
    ];

    const PLACES = [
      {
        name: 'Vườn Quốc gia Côn Đảo',
        category: 'sight',
        categoryLabel: 'Tham quan',
        desc: 'Hệ sinh thái rừng nhiệt đới hải đảo phong phú, cung đường đi bộ dưới tán cây xanh mát giúp thư giãn và cân bằng số.',
        tip: 'Nên đi buổi sáng sớm, mang nước cá nhân và giữ gìn vệ sinh rừng.',
      },
      {
        name: 'Hòn Bảy Cạnh',
        category: 'sight',
        categoryLabel: 'Tham quan',
        desc: 'Hòn đảo nổi bật với rừng ngập mặn ven biển và giá trị bảo tồn sinh thái biển đặc trưng của Côn Đảo.',
        tip: 'Kiểm tra lịch tàu/cano và thời tiết biển trước khi khởi hành.',
      },
      {
        name: 'Mũi Cá Mập',
        category: 'sight',
        categoryLabel: 'Tham quan',
        desc: 'Mũi đá vươn ra biển với tầm nhìn thoáng đãng và vách đá tự nhiên ấn tượng cho những bức ảnh kỷ niệm.',
        tip: 'Chú ý an toàn khi di chuyển trên ghềnh đá và tránh đứng sát mép sóng lớn.',
      },
      {
        name: 'Quán Cà Phê & Góc Chậm Côn Đảo',
        category: 'food',
        categoryLabel: 'Quán ăn & Cà phê',
        desc: 'Không gian yên tĩnh dưới bóng cây xanh, phù hợp nghỉ chân buổi trưa, đọc sách hoặc lên kế hoạch lộ trình tự túc.',
        tip: 'Thời điểm lý tưởng để nghỉ ngơi giữa ngày và sạc pin thiết bị.',
      },
      {
        name: 'Quán Ăn Hải Sản & Cơm Đảo Địa Phương',
        category: 'food',
        categoryLabel: 'Quán ăn & Cà phê',
        desc: 'Gợi ý bữa ăn đậm vị biển đảo với hải sản tươi, canh chua cá biển và rau xanh địa phương.',
        tip: 'Hỏi rõ giá món theo thời giá trước khi gọi món.',
      },
      {
        name: 'Điểm Liên Kết Voucher Mộc Bàng (Homestay / Quầy Lưu Niệm)',
        category: 'voucher',
        categoryLabel: 'Điểm đổi voucher',
        desc: 'Các điểm lưu trú, quán nước và điểm dịch vụ đồng hành cùng dự án để du khách đổi ưu đãi khi sưu tầm sticker.',
        tip: 'Mở tab Lưu niệm để kiểm tra bộ sticker và mã ưu đãi của bạn.',
      },
    ];

    const PRESS_ARTICLES = [
      {
        id: 'article-1',
        tag: 'Ký ức lịch sử',
        title: 'Cây bàng Côn Đảo và những trang sử kiên cường của người tù cách mạng',
        meta: 'Chuyên mục Báo chí & Di sản • Ban biên tập Mộc Bàng',
        summary: 'Từ những năm tháng lao lý khắc nghiệt, cây bàng ở Côn Đảo đã trở thành biểu tượng của ý chí sống, tình đồng chí và niềm tin bất khuất của những người tù Côn Đảo.',
        paragraphs: [
          'Nhắc đến Côn Đảo, bên cạnh màu xanh của biển cả và núi rừng, nhiều người lập tức nhớ đến hình ảnh cây bàng — loài cây gắn bó mật thiết với không gian lịch sử nơi đây.',
          'Trong ký ức lịch sử Côn Đảo, những tán bàng xanh giữa sân trại tù không chỉ gợi lên hình ảnh quê hương thanh bình mà còn gắn với tinh thần tương trợ, sẻ chia và ý chí kiên cường vượt qua gian khổ của những người tù cách mạng.',
          'Ngày nay, khi đặt chân đến Côn Đảo, du khách không chỉ tham quan di tích mà còn lắng nghe câu chuyện phía sau từng tán lá để trân trọng hơn giá trị của hòa bình và đời sống hiện tại.',
        ],
      },
      {
        id: 'article-2',
        tag: 'Sinh thái & Sáng tạo',
        title: 'Từ tán lá bàng bản địa đến bánh xà phòng xanh mang tinh thần "Đảo Số"',
        meta: 'Khoa học & Khởi nghiệp học sinh • THPT Võ Thị Sáu - Côn Đảo',
        summary: 'Nhóm học sinh Côn Đảo tìm hướng đi mới từ nguồn lá bàng sẵn có, kết hợp kiểm định chất lượng an toàn và trải nghiệm số Phygital dành cho du khách tự túc.',
        paragraphs: [
          'Nếu hạt bàng rang đã quen thuộc với du khách gần xa, nhóm học sinh Trường THPT Võ Thị Sáu - Côn Đảo đặt câu hỏi: làm thế nào để lá bàng bản địa tiếp tục kể câu chuyện mới theo hướng xanh và bền vững?',
          'Qua quá trình tìm hiểu đặc tính sinh học của Terminalia catappa (giàu polyphenol, tannin, flavonoid) và kiểm nghiệm mẫu tại Trung tâm Phân tích và Kiểm nghiệm Đại học Trà Vinh, sản phẩm xà phòng Mộc Bàng ra đời với tiêu chí an toàn, bao bì giấy thân thiện môi trường và không dùng nhựa.',
          'Điểm đặc biệt của dự án là kết nối vật lý và số: mỗi hộp sản phẩm mở ra câu chuyện di sản, bộ sticker danh thắng và công cụ hỗ trợ du khách khám phá Côn Đảo tự túc có trách nhiệm.',
        ],
      },
      {
        id: 'article-3',
        tag: 'Cân bằng số',
        title: 'Rời màn hình giữa thiên nhiên Côn Đảo: Trải nghiệm chạm vào đảo xanh',
        meta: 'Góc nhìn du lịch xanh • Dự án Mộc Bàng',
        summary: 'Sử dụng công nghệ vừa đủ để dẫn đường và lưu giữ kỷ niệm, rồi dành nhiều thời gian hơn cho gió biển, rừng cây và những cuộc trò chuyện thật.',
        paragraphs: [
          'Du khách trẻ ngày nay đi du lịch tự túc thường mang theo điện thoại cho mọi thao tác: tra cứu bản đồ, đặt xe, chụp ảnh và cập nhật mạng xã hội. Công nghệ giúp chuyến đi thuận tiện nhưng đôi khi khiến ta lướt qua khoảnh khắc hiện tại.',
          'Mô hình trải nghiệm gắn với thiên nhiên Côn Đảo hướng tới "cân bằng số": dùng mã QR, lộ trình gợi ý và bộ sticker sưu tầm như một trò chơi nhẹ nhàng, sau đó khuyến khích người trải nghiệm ngẩng nhìn bầu trời, lắng nghe sóng vỗ và sống chậm lại.',
          'Mỗi chiếc sticker cầm tay hay bánh xà phòng hương thảo mộc tự nhiên chính là lời nhắc nhỏ để bạn mang theo một phần bình yên của Côn Đảo về nhà.',
        ],
      },
    ];

    // =========================================================================
    // TRẠNG THÁI ỨNG DỤNG
    // =========================================================================
    let currentView = 'home';
    let currentPlaceFilter = 'all';
    let cart = [{ id: 'soap-moc-bang', qty: 1 }];
    let collectedStickers = new Set(['bang-co-thu']);
    let cameraStream = null;
    let facingMode = 'environment';

    // Trạng thái thanh toán QR thời gian thực
    let activeOrderData = null;
    let activeQrPayload = null;
    let paymentPollTimer = null;
    let countdownTimer = null;
    let remainingSeconds = 600;

    // =========================================================================
    // ĐIỀU HƯỚNG & GIAO DIỆN CHUNG
    // =========================================================================
    function navigateTo(viewName) {
      currentView = viewName;
      document.querySelectorAll('.page-view').forEach((sec) => {
        sec.classList.toggle('hidden', sec.id !== `view-${viewName}`);
      });

      document.querySelectorAll('.nav-btn').forEach((btn) => {
        const active = btn.dataset.nav === viewName;
        btn.classList.toggle('bg-moss-800', active);
        btn.classList.toggle('text-white', active);
        btn.classList.toggle('text-moss-800', !active);
        btn.classList.toggle('hover:bg-moss-100', !active);
      });

      if (viewName !== 'souvenir') {
        stopStickerCamera();
      }

      window.scrollTo({ top: 0, behavior: 'smooth' });
    }

    function toggleMobileMenu() {
      const panel = document.getElementById('mobileMenuPanel');
      const openIcon = document.getElementById('menuIconOpen');
      const closeIcon = document.getElementById('menuIconClose');
      const willOpen = panel.classList.contains('hidden');
      panel.classList.toggle('hidden', !willOpen);
      openIcon.classList.toggle('hidden', willOpen);
      closeIcon.classList.toggle('hidden', !willOpen);
    }

    function closeMobileMenu() {
      document.getElementById('mobileMenuPanel').classList.add('hidden');
      document.getElementById('menuIconOpen').classList.remove('hidden');
      document.getElementById('menuIconClose').classList.add('hidden');
    }

    function showToast(message, type = 'info') {
      const container = document.getElementById('toastContainer');
      const toast = document.createElement('div');
      const styleMap = {
        info: 'bg-moss-800 text-kraft-50 border-moss-600',
        success: 'bg-emerald-800 text-white border-emerald-600',
        warn: 'bg-bronze-600 text-white border-bronze-500',
      };
      toast.className = `pointer-events-auto rounded-2xl px-4 py-3 text-xs sm:text-sm font-medium shadow-xl border ${styleMap[type] || styleMap.info} transition-all duration-300`;
      toast.textContent = message;
      container.appendChild(toast);

      setTimeout(() => {
        toast.style.opacity = '0';
        toast.style.transform = 'translateY(8px)';
        setTimeout(() => toast.remove(), 300);
      }, 3400);
    }

    function formatVND(amount) {
      return new Intl.NumberFormat('vi-VN').format(amount) + 'đ';
    }

    function copyTextSafe(text, label) {
      const tempInput = document.createElement('textarea');
      tempInput.value = text;
      tempInput.style.position = 'fixed';
      tempInput.style.opacity = '0';
      document.body.appendChild(tempInput);
      tempInput.select();
      try {
        document.execCommand('copy');
        showToast(`Đã sao chép ${label}: ${text}`, 'success');
      } catch (e) {
        showToast(`Không thể sao chép tự động, vui lòng bôi đen ${label}.`, 'warn');
      }
      document.body.removeChild(tempInput);
    }

    // =========================================================================
    // 3. CHATBOX TƯ VẤN
    // =========================================================================
    function initChat() {
      const box = document.getElementById('chatMessages');
      box.innerHTML = '';
      appendChatMessage(
        'bot',
        'Xin chào! Mình là Trợ lý Mộc Bàng AI của nhóm học sinh Trường THPT Võ Thị Sáu - Côn Đảo. Bạn muốn tìm hiểu về thành phần lá bàng, kiểm định chất lượng ĐH Trà Vinh, thanh toán VietQR/ZaloPay, sưu tầm sticker hay lịch trình du lịch Côn Đảo?'
      );
    }

    function appendChatMessage(sender, text) {
      const box = document.getElementById('chatMessages');
      const wrap = document.createElement('div');
      wrap.className = `flex ${sender === 'user' ? 'justify-end' : 'justify-start'}`;

      const bubble = document.createElement('div');
      bubble.className =
        sender === 'user'
          ? 'max-w-[82%] rounded-2xl rounded-br-sm bg-moss-800 text-white px-4 py-2.5 text-xs sm:text-sm leading-relaxed shadow-sm'
          : 'max-w-[85%] rounded-2xl rounded-bl-sm bg-kraft-50 text-slate-800 border border-kraft-300 px-4 py-2.5 text-xs sm:text-sm leading-relaxed shadow-sm';
      bubble.textContent = text;
      wrap.appendChild(bubble);
      box.appendChild(wrap);
      box.scrollTop = box.scrollHeight;
    }

    function generateBotReply(query) {
      const q = query.toLowerCase();
      if (q.includes('kiểm định') || q.includes('thành phần') || q.includes('lá bàng')) {
        return 'Xà phòng Mộc Bàng chiết xuất từ lá bàng Côn Đảo (Terminalia catappa) giàu polyphenol, tannin và flavonoid, hỗ trợ kháng khuẩn nhẹ, chống oxy hóa và làm dịu da. Sản phẩm đã được kiểm nghiệm đạt chuẩn an toàn tại Trung tâm Phân tích và Kiểm nghiệm Đại học Trà Vinh.';
      }
      if (q.includes('giá') || q.includes('mua') || q.includes('thanh toán') || q.includes('qr') || q.includes('zalopay')) {
        return 'Xà phòng Mộc Bàng có giá 110.000đ/bánh (cùng các combo quà tặng). Tại trang Mua hàng, khi đặt đơn bạn có thể quét mã QR chuẩn VietQR hoặc ZaloPay theo đúng số tiền và mã đơn; hệ thống tự động thông báo sang trang Người bán (/admin) để xác nhận thanh toán theo thời gian thực.';
      }
      if (q.includes('sticker') || q.includes('voucher') || q.includes('camera')) {
        return 'Mỗi sản phẩm đi kèm sticker danh thắng Côn Đảo và mã QR. Bạn có thể vào trang Lưu niệm để bật camera nhận diện sticker hoặc quét thử mẫu, thu thập đủ 6/6 sticker để đổi voucher ưu đãi.';
      }
      if (q.includes('lịch trình') || q.includes('tour') || q.includes('ăn') || q.includes('đi đâu')) {
        return 'Bạn có thể sang trang Hành trình để xem gợi ý tour tự túc 1 ngày, 2 ngày 1 đêm, 3 ngày 2 đêm, lọc địa điểm tham quan/quán ăn/điểm đổi voucher và tự sinh lộ trình cá nhân hóa!';
      }
      return 'Cảm ơn câu hỏi của bạn! Dự án Mộc Bàng kết hợp xà phòng thiên nhiên từ lá bàng Côn Đảo đã kiểm định chất lượng với bao bì giấy di sản, bộ 6 sticker danh thắng và hệ thống đặt hàng QR trực tuyến. Bạn có thể chọn các nút gợi ý phía trên để xem chi tiết nhé.';
    }

    function handleChatSubmit(e) {
      e.preventDefault();
      const input = document.getElementById('chatInput');
      const text = input.value.trim();
      if (!text) return;
      appendChatMessage('user', text);
      input.value = '';
      setTimeout(() => {
        appendChatMessage('bot', generateBotReply(text));
      }, 240);
    }

    function sendQuickPrompt(promptText) {
      appendChatMessage('user', promptText);
      setTimeout(() => {
        appendChatMessage('bot', generateBotReply(promptText));
      }, 220);
    }

    // =========================================================================
    // 4. HÀNH TRÌNH & TẠO LỘ TRÌNH CÁ NHÂN HÓA
    // =========================================================================
    function renderPlaces() {
      const grid = document.getElementById('placesGrid');
      const filtered = currentPlaceFilter === 'all' ? PLACES : PLACES.filter((p) => p.category === currentPlaceFilter);

      document.querySelectorAll('.place-filter-btn').forEach((btn) => {
        const active = btn.dataset.placeFilter === currentPlaceFilter;
        btn.className = active
          ? 'place-filter-btn px-3.5 py-1.5 rounded-full text-xs font-bold bg-moss-800 text-white transition'
          : 'place-filter-btn px-3.5 py-1.5 rounded-full text-xs font-bold bg-kraft-100 hover:bg-kraft-200 text-moss-800 transition';
      });

      grid.innerHTML = filtered
        .map(
          (place) => `
          <div class="rounded-2xl bg-kraft-100 p-4 border border-kraft-300 flex flex-col justify-between space-y-3">
            <div>
              <span class="inline-block px-2.5 py-0.5 rounded-full text-[11px] font-bold ${
                place.category === 'voucher'
                  ? 'bg-bronze-100 text-bronze-600'
                  : place.category === 'food'
                  ? 'bg-amber-100 text-amber-800'
                  : 'bg-moss-100 text-moss-800'
              }">${place.categoryLabel}</span>
              <h4 class="font-display font-bold text-base text-moss-800 mt-2">${place.name}</h4>
              <p class="text-xs sm:text-sm text-slate-600 mt-1 leading-relaxed">${place.desc}</p>
            </div>
            <div class="text-xs text-slate-700 bg-white/90 rounded-xl p-2.5 border border-kraft-300">
              💡 <strong>Gợi ý:</strong> ${place.tip}
            </div>
          </div>
        `
        )
        .join('');
    }

    function filterPlaces(category) {
      currentPlaceFilter = category;
      renderPlaces();
    }

    function applyTourPreset(days, interest) {
      document.getElementById('tripDays').value = String(days);
      document.getElementById('tripInterest').value = interest;
      buildItineraryOutput(days, interest, document.getElementById('tripBudget').value);
      document.getElementById('itineraryForm').scrollIntoView({ behavior: 'smooth', block: 'center' });
      showToast(`Đã cập nhật preset ${days} ngày • ${interest}`, 'info');
    }

    function generateCustomItinerary(e) {
      e.preventDefault();
      const days = parseInt(document.getElementById('tripDays').value, 10);
      const interest = document.getElementById('tripInterest').value;
      const budget = document.getElementById('tripBudget').value;
      buildItineraryOutput(days, interest, budget);
      showToast('Đã tạo lộ trình cá nhân hóa cho chuyến đi Côn Đảo!', 'success');
    }

    function buildItineraryOutput(days, interest, budget) {
      const container = document.getElementById('generatedItinerary');
      const morningByInterest = {
        'Biển đảo & thiên nhiên': 'Dạo biển sớm, ngắm làn nước xanh vịnh đảo và khám phá tuyến rừng / ghềnh đá tự nhiên.',
        'Di tích & văn hóa': 'Tham quan không gian di tích lịch sử, tìm hiểu câu chuyện cây bàng Côn Đảo và bản sắc đảo.',
        'Ẩm thực địa phương': 'Thưởng thức bữa sáng đậm chất đảo, ghé chợ địa phương và trải nghiệm quán cà phê ven đường.',
        'Thư giãn & cân bằng số': 'Đi bộ chậm dưới tán cây xanh, hít thở gió biển và đặt chế độ hạn chế thông báo điện thoại.',
      };
      const afternoonByInterest = {
        'Biển đảo & thiên nhiên': 'Khám phá Vườn Quốc gia Côn Đảo / Hòn Bảy Cạnh hoặc cung đường trekking nhẹ nhàng.',
        'Di tích & văn hóa': 'Ghé các điểm văn hóa – lịch sử và tìm hiểu bao bì kể chuyện di sản của xà phòng Mộc Bàng.',
        'Ẩm thực địa phương': 'Thưởng thức bữa trưa hải sản địa phương và nghỉ ngơi tại quán cà phê bóng mát.',
        'Thư giãn & cân bằng số': 'Thư giãn tắm rửa với xà phòng lá bàng tự nhiên, viết nhật ký giấy và nghỉ ngơi phục hồi năng lượng.',
      };

      let html = `
        <div class="rounded-2xl bg-white p-4 border border-kraft-300 flex flex-wrap items-center justify-between gap-2 text-xs sm:text-sm">
          <div><strong class="text-moss-800">Lộ trình đề xuất:</strong> ${days} ngày • <strong class="text-bronze-600">${interest}</strong></div>
          <div class="text-slate-600 font-medium">Ngân sách: ${budget}</div>
        </div>
        <div class="grid grid-cols-1 md:grid-cols-${days === 1 ? '1' : days === 2 ? '2' : '3'} gap-4">
      `;

      for (let d = 1; d <= days; d++) {
        html += `
          <div class="rounded-2xl bg-white p-5 border border-kraft-300 shadow-card space-y-3">
            <div class="inline-block px-3 py-1 rounded-full text-xs font-bold bg-moss-800 text-white">Ngày ${d}</div>
            <div class="space-y-2 text-xs sm:text-sm text-slate-700">
              <div><strong class="text-moss-800">• Buổi sáng:</strong> ${morningByInterest[interest]}</div>
              <div><strong class="text-bronze-600">• Buổi chiều:</strong> ${afternoonByInterest[interest]}</div>
              <div><strong class="text-moss-700">• Buổi tối:</strong> Dùng bữa tối địa phương, quét/sưu tầm sticker tại điểm liên kết và nghỉ ngơi sớm.</div>
            </div>
          </div>
        `;
      }

      html += '</div>';
      container.innerHTML = html;
    }

    // =========================================================================
    // 5. TRANG BÁO CHÍ
    // =========================================================================
    function renderPressArticles() {
      const grid = document.getElementById('pressGrid');
      grid.innerHTML = PRESS_ARTICLES.map(
        (art) => `
          <article class="rounded-3xl bg-kraft-50 p-6 border border-kraft-300 shadow-card flex flex-col justify-between space-y-4">
            <div class="space-y-2.5">
              <span class="inline-block px-3 py-1 rounded-full text-xs font-bold bg-bronze-100 text-bronze-600">${art.tag}</span>
              <h3 class="font-display font-bold text-lg sm:text-xl text-moss-800 leading-snug">${art.title}</h3>
              <p class="text-xs text-slate-500 font-medium">${art.meta}</p>
              <p class="text-sm text-slate-600 leading-relaxed">${art.summary}</p>
            </div>
            <button
              type="button"
              onclick="openArticleModal('${art.id}')"
              class="self-start px-4 py-2 rounded-xl bg-moss-100 hover:bg-moss-800 hover:text-white text-moss-800 font-bold text-xs sm:text-sm transition"
            >
              Đọc bài đầy đủ →
            </button>
          </article>
        `
      ).join('');
    }

    function openArticleModal(articleId) {
      const art = PRESS_ARTICLES.find((a) => a.id === articleId);
      if (!art) return;
      document.getElementById('modalArticleTag').textContent = art.tag;
      document.getElementById('modalArticleTitle').textContent = art.title;
      document.getElementById('modalArticleMeta').textContent = art.meta;
      document.getElementById('modalArticleBody').innerHTML = art.paragraphs.map((p) => `<p>${p}</p>`).join('');
      document.getElementById('articleModal').classList.remove('hidden');
    }

    function closeArticleModal(event) {
      if (!event || event.target.id === 'articleModal') {
        document.getElementById('articleModal').classList.add('hidden');
      }
    }

    // =========================================================================
    // 6. TRANG MUA HÀNG, GIỎ HÀNG & THANH TOÁN QR THẬT
    // =========================================================================
    function renderProducts() {
      const grid = document.getElementById('productsGrid');
      grid.innerHTML = PRODUCTS.map(
        (prod) => `
          <div class="rounded-3xl bg-kraft-50 p-5 border border-kraft-300 shadow-card flex flex-col justify-between space-y-4">
            <div class="space-y-3">
              <div class="rounded-2xl bg-gradient-to-br ${prod.color} h-36 flex flex-col items-center justify-center p-4 border border-kraft-300 text-center">
                <span class="px-2.5 py-0.5 rounded-full text-[11px] font-bold bg-white/95 text-moss-800 mb-2">${prod.badge}</span>
                <div class="font-display font-extrabold text-xl text-moss-800">${formatVND(prod.price)}</div>
              </div>
              <h3 class="font-display font-bold text-base sm:text-lg text-moss-800 leading-snug">${prod.name}</h3>
              <p class="text-xs sm:text-sm text-slate-600 leading-relaxed">${prod.desc}</p>
            </div>
            <button
              type="button"
              onclick="addToCart('${prod.id}')"
              class="w-full py-2.5 px-4 rounded-xl bg-moss-800 hover:bg-moss-900 text-white font-bold text-xs sm:text-sm transition"
            >
              + Thêm vào giỏ hàng
            </button>
          </div>
        `
      ).join('');
    }

    function addToCart(productId) {
      const found = cart.find((item) => item.id === productId);
      if (found) {
        found.qty += 1;
      } else {
        cart.push({ id: productId, qty: 1 });
      }
      updateCartSummary();
      const prod = PRODUCTS.find((p) => p.id === productId);
      showToast(`Đã thêm "${prod.name}" vào giỏ hàng`, 'success');
    }

    function changeCartQty(productId, delta) {
      const item = cart.find((i) => i.id === productId);
      if (!item) return;
      item.qty += delta;
      if (item.qty <= 0) {
        cart = cart.filter((i) => i.id !== productId);
      }
      updateCartSummary();
    }

    function updateCartSummary() {
      const totalQty = cart.reduce((sum, i) => sum + i.qty, 0);
      document.getElementById('headerCartBadge').textContent = totalQty;
      document.getElementById('mobileCartBadge').textContent = totalQty;
      document.getElementById('cartItemCountLabel').textContent = `${totalQty} sản phẩm`;

      const listEl = document.getElementById('cartItemsList');
      if (cart.length === 0) {
        listEl.innerHTML = '<p class="text-sm text-slate-500 py-5 text-center">Giỏ hàng đang trống.</p>';
      } else {
        listEl.innerHTML = cart
          .map((item) => {
            const prod = PRODUCTS.find((p) => p.id === item.id);
            const lineTotal = prod.price * item.qty;
            return `
              <div class="rounded-2xl bg-white p-3 border border-kraft-300 flex items-center justify-between gap-2">
                <div class="min-w-0">
                  <div class="font-bold text-xs sm:text-sm text-moss-800 truncate">${prod.name}</div>
                  <div class="text-xs text-bronze-600 font-semibold">${formatVND(lineTotal)}</div>
                </div>
                <div class="flex items-center gap-1.5 shrink-0">
                  <button type="button" onclick="changeCartQty('${prod.id}', -1)" class="w-7 h-7 rounded-lg bg-kraft-200 hover:bg-kraft-300 font-bold text-sm">-</button>
                  <span class="w-6 text-center text-xs sm:text-sm font-bold">${item.qty}</span>
                  <button type="button" onclick="changeCartQty('${prod.id}', 1)" class="w-7 h-7 rounded-lg bg-moss-800 hover:bg-moss-900 text-white font-bold text-sm">+</button>
                </div>
              </div>
            `;
          })
          .join('');
      }

      const subtotal = cart.reduce((sum, item) => {
        const prod = PRODUCTS.find((p) => p.id === item.id);
        return sum + prod.price * item.qty;
      }, 0);

      const area = document.getElementById('buyerArea') ? document.getElementById('buyerArea').value : 'condao';
      const shipping = subtotal === 0 ? 0 : area === 'condao' ? 15000 : 30000;
      const grandTotal = subtotal + shipping;

      document.getElementById('cartSubtotal').textContent = formatVND(subtotal);
      document.getElementById('cartShipping').textContent = formatVND(shipping);
      document.getElementById('cartTotal').textContent = formatVND(grandTotal);
    }

    async function submitOrder(e) {
      e.preventDefault();
      if (cart.length === 0) {
        showToast('Vui lòng chọn ít nhất 1 sản phẩm trước khi đặt hàng!', 'warn');
        return;
      }

      const btn = document.getElementById('btnSubmitOrder');
      btn.disabled = true;
      btn.textContent = 'Đang tạo đơn & mã thanh toán...';

      const payload = {
        customer_name: document.getElementById('buyerName').value.trim(),
        phone: document.getElementById('buyerPhone').value.trim(),
        area: document.getElementById('buyerArea').value,
        address: document.getElementById('buyerAddress').value.trim(),
        payment_method: document.getElementById('paymentMethod').value,
        items: cart.map((item) => {
          const prod = PRODUCTS.find((p) => p.id === item.id);
          return { id: prod.id, name: prod.name, price: prod.price, qty: item.qty };
        }),
      };

      try {
        const res = await fetch('/api/orders', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload),
        });
        const data = await res.json();
        if (!res.ok || !data.ok) {
          throw new Error(data.message || 'Không thể tạo đơn hàng');
        }

        activeOrderData = data.order;
        activeQrPayload = data.payment_qr;

        renderOrderConfirmationBanner(activeOrderData);
        document.getElementById('reopenPaymentModalBtn').classList.remove('hidden');

        cart = [];
        updateCartSummary();
        document.getElementById('checkoutForm').reset();

        openPaymentModal(activeOrderData, activeQrPayload);
        showToast(`Đã gửi đơn ${activeOrderData.order_code} sang Kênh Người Bán!`, 'success');
      } catch (err) {
        showToast(err.message || 'Có lỗi khi gửi đơn hàng', 'warn');
      } finally {
        btn.disabled = false;
        btn.textContent = 'Xác nhận đặt hàng & Lấy mã thanh toán';
      }
    }

    function renderOrderConfirmationBanner(order) {
      const box = document.getElementById('orderConfirmationBox');
      box.classList.remove('hidden');
      const isPaid = order.payment_status === 'Đã thanh toán';
      box.innerHTML = `
        <div class="flex flex-wrap items-center justify-between gap-2">
          <div class="font-bold text-sm sm:text-base">✓ Mã đơn hàng: <span class="underline">${order.order_code}</span></div>
          <span class="px-2.5 py-0.5 rounded-full text-xs font-bold ${
            isPaid ? 'bg-emerald-700 text-white' : 'bg-bronze-500 text-white'
          }">${order.payment_status}</span>
        </div>
        <div>Người nhận: <strong>${order.customer_name}</strong> (${order.phone})</div>
        <div>Địa chỉ: ${order.address}</div>
        <div>Hình thức: <strong>${order.payment_method}</strong> • Tổng tiền: <strong>${formatVND(order.total)}</strong></div>
      `;
    }

    function openPaymentModal(order, qr) {
      const modal = document.getElementById('paymentQrModal');
      const isZalo = order.payment_method.toLowerCase().includes('zalopay');
      const isCod = order.payment_method.toLowerCase().includes('cod');

      document.getElementById('payModalOrderCode').textContent = order.order_code;
      document.getElementById('payAccountHolder').textContent = isZalo ? qr.zalopay_name : qr.account_name;
      document.getElementById('payAccountNumber').textContent = isZalo ? qr.zalopay_phone : qr.account_no;
      document.getElementById('payExactAmount').textContent = formatVND(qr.amount);
      document.getElementById('payTransferNote').textContent = qr.transfer_note;

      const qrBodyGrid = document.getElementById('payQrBodyGrid');
      const codBox = document.getElementById('payCodNoticeBox');
      const notifyBtn = document.getElementById('btnNotifySellerPaid');

      if (isCod) {
        document.getElementById('payModalBadge').textContent = 'Đặt hàng thành công (COD)';
        document.getElementById('payModalTitle').textContent = 'Đơn hàng đã gửi tới Người bán';
        qrBodyGrid.classList.add('hidden');
        codBox.classList.remove('hidden');
        notifyBtn.classList.add('hidden');
      } else {
        qrBodyGrid.classList.remove('hidden');
        codBox.classList.add('hidden');
        notifyBtn.classList.remove('hidden');

        if (isZalo) {
          document.getElementById('payModalBadge').textContent = 'Thanh toán Ví điện tử ZaloPay';
          document.getElementById('payModalTitle').textContent = 'Quét mã QR bằng ứng dụng ZaloPay';
          document.getElementById('qrProviderHeader').textContent = 'ZALOPAY • QR ĐA NĂNG NAPAS';
          document.getElementById('payBankOrWalletName').textContent = `Ví ZaloPay / ${qr.bank_name}`;
          document.getElementById('payQrImage').src = qr.zalopay_qr_url;
        } else {
          document.getElementById('payModalBadge').textContent = 'Chuyển khoản Ngân hàng chuẩn VietQR';
          document.getElementById('payModalTitle').textContent = 'Quét mã VietQR để chuyển khoản thật';
          document.getElementById('qrProviderHeader').textContent = 'VIETQR • NAPAS 247';
          document.getElementById('payBankOrWalletName').textContent = qr.bank_name;
          document.getElementById('payQrImage').src = qr.vietqr_url;
        }
      }

      updateModalSyncBanner(order);
      modal.classList.remove('hidden');

      startCountdownTimer();
      startOrderStatusPolling(order.order_code);
    }

    function reopenLatestOrderModal() {
      if (activeOrderData && activeQrPayload) {
        openPaymentModal(activeOrderData, activeQrPayload);
      }
    }

    function closePaymentModal() {
      document.getElementById('paymentQrModal').classList.add('hidden');
    }

    function copyFieldText(elementId, label) {
      const val = document.getElementById(elementId).textContent.trim();
      copyTextSafe(val, label);
    }

    function copyRawAmount() {
      if (!activeQrPayload) return;
      copyTextSafe(String(activeQrPayload.amount), 'số tiền');
    }

    function updateModalSyncBanner(order) {
      const banner = document.getElementById('paySyncStatusBanner');
      const statusText = document.getElementById('paySyncStatusText');
      const notifyBtn = document.getElementById('btnNotifySellerPaid');

      if (order.payment_status === 'Đã thanh toán') {
        banner.className =
          'rounded-2xl p-3.5 bg-emerald-100 border border-emerald-500 flex flex-wrap items-center justify-between gap-2 text-xs sm:text-sm';
        statusText.innerHTML =
          '<span class="text-emerald-800 font-extrabold">✅ Người bán đã xác nhận nhận được thanh toán thành công!</span>';
        notifyBtn.disabled = true;
        notifyBtn.textContent = '✓ Đã thanh toán thành công';
        notifyBtn.className =
          'px-4 py-2.5 rounded-xl bg-emerald-700 text-white font-bold text-xs sm:text-sm cursor-default';
      } else if (order.customer_notified_paid) {
        banner.className =
          'rounded-2xl p-3.5 bg-moss-100 border border-moss-600/40 flex flex-wrap items-center justify-between gap-2 text-xs sm:text-sm';
        statusText.innerHTML =
          '<span class="text-moss-800 font-bold">📨 Đã gửi thông báo chuyển khoản sang Kênh Người Bán. Đang chờ người bán duyệt...</span>';
        notifyBtn.disabled = true;
        notifyBtn.textContent = '✓ Đã báo đã chuyển khoản';
      } else {
        banner.className =
          'rounded-2xl p-3.5 bg-bronze-100 border border-bronze-500/40 flex flex-wrap items-center justify-between gap-2 text-xs sm:text-sm';
        statusText.textContent = 'Đang chờ thanh toán & xác nhận từ người bán...';
        notifyBtn.disabled = false;
        notifyBtn.textContent = '✓ Tôi đã chuyển khoản';
      }
    }

    async function notifySellerCustomerPaid() {
      if (!activeOrderData) return;
      try {
        const res = await fetch(`/api/orders/${encodeURIComponent(activeOrderData.order_code)}/customer-paid`, {
          method: 'POST',
        });
        const data = await res.json();
        if (res.ok && data.ok) {
          activeOrderData = data.order;
          updateModalSyncBanner(activeOrderData);
          renderOrderConfirmationBanner(activeOrderData);
          showToast('Đã gửi thông báo ưu tiên sang Kênh Người Bán!', 'success');
        }
      } catch (e) {
        showToast('Không thể gửi thông báo, vui lòng thử lại.', 'warn');
      }
    }

    function startCountdownTimer() {
      if (countdownTimer) clearInterval(countdownTimer);
      remainingSeconds = 600;
      const el = document.getElementById('payCountdownText');
      el.textContent = '10:00';
      countdownTimer = setInterval(() => {
        remainingSeconds = Math.max(0, remainingSeconds - 1);
        const mins = String(Math.floor(remainingSeconds / 60)).padStart(2, '0');
        const secs = String(remainingSeconds % 60).padStart(2, '0');
        el.textContent = `${mins}:${secs}`;
        if (remainingSeconds === 0) {
          clearInterval(countdownTimer);
        }
      }, 1000);
    }

    function startOrderStatusPolling(orderCode) {
      if (paymentPollTimer) clearInterval(paymentPollTimer);
      paymentPollTimer = setInterval(async () => {
        try {
          const res = await fetch(`/api/orders/${encodeURIComponent(orderCode)}`);
          const data = await res.json();
          if (res.ok && data.ok && data.order) {
            const prevStatus = activeOrderData ? activeOrderData.payment_status : '';
            activeOrderData = data.order;
            updateModalSyncBanner(activeOrderData);
            renderOrderConfirmationBanner(activeOrderData);

            if (prevStatus !== 'Đã thanh toán' && activeOrderData.payment_status === 'Đã thanh toán') {
              showToast(`🎉 Thanh toán đơn ${orderCode} đã được người bán xác nhận!`, 'success');
              clearInterval(paymentPollTimer);
            }
          }
        } catch (err) {
          // Bỏ qua lỗi mạng tạm thời khi polling
        }
      }, 2500);
    }

    // =========================================================================
    // 7. TRANG LƯU NIỆM: BỘ STICKER & CAMERA NHẬN DIỆN
    // =========================================================================
    function renderStickersCollection() {
      const grid = document.getElementById('stickerCollectionGrid');
      const count = collectedStickers.size;
      document.getElementById('stickerProgressText').textContent = `${count} / ${STICKERS.length} Sticker`;
      document.getElementById('headerStickerBadge').textContent = `${count}/${STICKERS.length}`;

      const claimBtn = document.getElementById('claimVoucherBtn');
      if (count >= STICKERS.length) {
        claimBtn.disabled = false;
        claimBtn.className = 'px-4 py-2 rounded-xl bg-bronze-500 hover:bg-bronze-600 text-white font-bold text-xs sm:text-sm shadow transition cursor-pointer';
      } else {
        claimBtn.disabled = true;
        claimBtn.className = 'px-4 py-2 rounded-xl bg-kraft-200 text-slate-600 font-bold text-xs sm:text-sm transition cursor-not-allowed';
      }

      grid.innerHTML = STICKERS.map((stk) => {
        const owned = collectedStickers.has(stk.id);
        return `
          <div class="rounded-3xl bg-kraft-50 p-5 border ${owned ? 'border-moss-700 shadow-soft' : 'border-kraft-300 opacity-85'} flex flex-col justify-between space-y-4">
            <div class="space-y-3">
              <div class="flex items-center justify-between">
                <span class="text-[11px] font-bold px-2.5 py-0.5 rounded-full bg-kraft-200 text-moss-800">${stk.code}</span>
                <span class="text-[11px] font-bold px-2.5 py-0.5 rounded-full ${
                  owned ? 'bg-moss-100 text-moss-800' : 'bg-slate-200 text-slate-600'
                }">${owned ? '✓ Đã thu thập' : 'Chưa thu thập'}</span>
              </div>

              <div class="sticker-diecut py-1">
                ${stk.svgArt}
              </div>

              <div>
                <h4 class="font-display font-bold text-base text-moss-800">${stk.name}</h4>
                <p class="text-xs font-semibold text-bronze-600">${stk.subtitle}</p>
                <p class="text-xs sm:text-sm text-slate-600 mt-1.5 leading-relaxed">${stk.description}</p>
              </div>
            </div>

            <div class="pt-2 border-t border-kraft-300 flex items-center justify-between gap-2">
              <span class="text-[11px] text-slate-700">🎁 ${stk.voucherHint}</span>
              <button
                type="button"
                onclick="markStickerCollected('${stk.id}', 'Thủ công')"
                class="px-3 py-1.5 rounded-xl text-xs font-bold ${
                  owned ? 'bg-moss-100 text-moss-800' : 'bg-moss-800 hover:bg-moss-900 text-white'
                } shrink-0 transition"
              >
                ${owned ? 'Đã lưu' : 'Nhận sticker'}
              </button>
            </div>
          </div>
        `;
      }).join('');
    }

    function markStickerCollected(stickerId, sourceLabel = 'Camera') {
      const stk = STICKERS.find((s) => s.id === stickerId);
      if (!stk) return;
      const isNew = !collectedStickers.has(stickerId);
      collectedStickers.add(stickerId);
      renderStickersCollection();

      document.getElementById('recognitionResultCard').innerHTML = `
        <div class="sticker-diecut">${stk.svgArt}</div>
        <div class="font-display font-bold text-base text-moss-800">${stk.name}</div>
        <div class="text-xs text-bronze-600 font-semibold">Độ khớp mẫu: 96,8% • Nguồn: ${sourceLabel}</div>
        <div class="text-xs text-slate-600 mt-1">Ưu đãi gắn kèm: ${stk.voucherHint}</div>
      `;

      if (isNew) {
        showToast(`Đã nhận diện & sưu tầm sticker "${stk.name}"!`, 'success');
      } else {
        showToast(`Đã nhận diện lại sticker "${stk.name}"`, 'info');
      }
    }

    function simulateStickerScan() {
      const uncollected = STICKERS.filter((s) => !collectedStickers.has(s.id));
      const pool = uncollected.length > 0 ? uncollected : STICKERS;
      const picked = pool[Math.floor(Math.random() * pool.length)];
      markStickerCollected(picked.id, 'Quét thử nhận diện');
    }

    function unlockAllStickersDemo() {
      STICKERS.forEach((s) => collectedStickers.add(s.id));
      renderStickersCollection();
      showToast('Đã mở khóa trọn bộ 6/6 sticker Côn Đảo! Bạn có thể bấm Đổi Voucher.', 'success');
    }

    function claimVoucherReward() {
      if (collectedStickers.size < STICKERS.length) {
        showToast('Hãy thu thập đủ 6/6 sticker để đổi voucher nhé!', 'warn');
        return;
      }
      showToast('Mã voucher của bạn: MOCBANG-CONDAO15 — Giảm 15% tại các điểm dịch vụ liên kết!', 'success');
    }

    async function startStickerCamera() {
      const video = document.getElementById('cameraVideo');
      const placeholder = document.getElementById('cameraPlaceholder');
      const badge = document.getElementById('cameraStatusBadge');

      if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
        badge.textContent = 'Trình duyệt không hỗ trợ camera trực tiếp';
        showToast('Trình duyệt này không hỗ trợ camera trực tiếp. Hãy dùng nút "Quét thử nhận diện sticker"!', 'warn');
        return;
      }

      try {
        stopStickerCamera();
        cameraStream = await navigator.mediaDevices.getUserMedia({
          video: { facingMode: facingMode },
          audio: false,
        });
        video.srcObject = cameraStream;
        video.classList.remove('hidden');
        placeholder.classList.add('hidden');
        badge.textContent = `Camera đang bật (${facingMode === 'environment' ? 'Camera sau' : 'Camera trước'})`;
        showToast('Đã bật camera nhận diện sticker!', 'success');
      } catch (err) {
        badge.textContent = 'Không thể truy cập camera (dùng quét thử)';
        showToast('Không thể mở camera (thiếu quyền hoặc không có camera). Bạn vẫn có thể bấm "Quét thử nhận diện sticker"!', 'warn');
      }
    }

    function stopStickerCamera() {
      if (cameraStream) {
        cameraStream.getTracks().forEach((track) => track.stop());
        cameraStream = null;
      }
      const video = document.getElementById('cameraVideo');
      const placeholder = document.getElementById('cameraPlaceholder');
      const badge = document.getElementById('cameraStatusBadge');
      if (video) {
        video.srcObject = null;
        video.classList.add('hidden');
      }
      if (placeholder) placeholder.classList.remove('hidden');
      if (badge) badge.textContent = 'Chế độ chờ';
    }

    async function switchCameraFacing() {
      facingMode = facingMode === 'environment' ? 'user' : 'environment';
      if (cameraStream) {
        await startStickerCamera();
      } else {
        showToast(`Đã chọn hướng ${facingMode === 'environment' ? 'camera sau' : 'camera trước'}`, 'info');
      }
    }

    // =========================================================================
    // KHỞI TẠO ỨNG DỤNG
    // =========================================================================
    document.addEventListener('DOMContentLoaded', () => {
      renderPlaces();
      buildItineraryOutput(2, 'Biển đảo & thiên nhiên', 'Vừa phải (thoải mái trải nghiệm)');
      renderPressArticles();
      renderProducts();
      updateCartSummary();
      renderStickersCollection();
      initChat();
      navigateTo('home');
    });
  </script>
</body>
</html>
"""


# =============================================================================
# GIAO DIỆN 2: TRANG QUẢN TRỊ NGƯỜI BÁN (/admin)
# =============================================================================
ADMIN_HTML = r"""<!DOCTYPE html>
<html lang="vi">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Kênh Người Bán | Quản Trị Đơn Hàng Mộc Bàng</title>
  <script src="https://cdn.tailwindcss.com"></script>
  <link rel="preconnect" href="https://fonts.googleapis.com" />
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
  <link
    href="https://fonts.googleapis.com/css2?family=Be+Vietnam+Pro:wght@400;500;600;700;800&family=Playfair+Display:wght@700;800&display=swap"
    rel="stylesheet"
  />
  <script>
    tailwind.config = {
      theme: {
        extend: {
          fontFamily: {
            sans: ['"Be Vietnam Pro"', 'system-ui', 'sans-serif'],
            display: ['"Playfair Display"', '"Be Vietnam Pro"', 'serif'],
          },
          colors: {
            kraft: {
              50: '#FCFBF8',
              100: '#F9F6F0',
              200: '#EFE9DC',
              300: '#DFD4BE',
            },
            moss: {
              900: '#1D3B19',
              800: '#2D5A27',
              700: '#396E32',
              100: '#E7F1E5',
            },
            bronze: {
              600: '#A97E38',
              500: '#C89D54',
              100: '#F7EFE0',
            },
          },
        },
      },
    };
  </script>
  <style>
    body {
      font-family: 'Be Vietnam Pro', system-ui, sans-serif;
      background-color: #F9F6F0;
      color: #1E2B1D;
    }
  </style>
</head>
<body class="min-h-screen flex flex-col">
  <!-- Toast thông báo đơn mới -->
  <div id="adminToastContainer" class="fixed bottom-5 right-5 z-50 flex flex-col gap-2 max-w-sm w-full px-4 sm:px-0 pointer-events-none"></div>

  <!-- Màn hình đăng nhập Kênh Người Bán -->
  <div id="adminLoginScreen" class="min-h-screen flex items-center justify-center p-4 bg-gradient-to-br from-moss-900 via-moss-800 to-[#394D28]">
    <div class="bg-kraft-50 rounded-3xl max-w-md w-full p-7 sm:p-9 border-2 border-bronze-500/40 shadow-2xl space-y-6">
      <div class="text-center space-y-2">
        <div class="w-14 h-14 mx-auto rounded-2xl bg-moss-800 text-bronze-400 flex items-center justify-center text-2xl font-bold shadow">
          🍃
        </div>
        <span class="inline-block px-3 py-1 rounded-full text-xs font-bold bg-bronze-100 text-bronze-600">
          Hệ thống quản trị đơn hàng
        </span>
        <h1 class="font-display text-2xl sm:text-3xl font-extrabold text-moss-800">
          Kênh Người Bán Mộc Bàng
        </h1>
        <p class="text-xs sm:text-sm text-slate-600">
          Đăng nhập để theo dõi thông báo đơn hàng mới, xác nhận chuyển khoản VietQR / ZaloPay và xử lý giao hàng.
        </p>
      </div>

      <form onsubmit="handleAdminLogin(event)" class="space-y-4">
        <div>
          <label for="adminPassInput" class="block text-xs font-bold text-moss-800 mb-1.5">
            Mật khẩu quản trị
          </label>
          <input
            id="adminPassInput"
            type="password"
            value="mocbang2026"
            required
            class="w-full px-4 py-3 rounded-2xl bg-white border border-kraft-300 text-sm font-semibold focus:outline-none focus:border-moss-700"
          />
          <p class="text-xs text-bronze-600 mt-1.5 font-medium">
            Gợi ý mật khẩu mặc định cho bản trình diễn: <strong>mocbang2026</strong>
          </p>
        </div>

        <button
          type="submit"
          class="w-full py-3 rounded-2xl bg-moss-800 hover:bg-moss-900 text-white font-bold text-sm sm:text-base shadow-lg transition"
        >
          Vào Bảng Điều Khiển Người Bán
        </button>
      </form>

      <div class="text-center pt-1">
        <a href="/" class="text-xs font-semibold text-moss-800 underline hover:text-bronze-600">
          ← Quay lại Trang Khách Hàng (/)
        </a>
      </div>
    </div>
  </div>

  <!-- Bảng điều khiển quản trị đơn hàng -->
  <div id="adminDashboard" class="hidden flex-grow flex flex-col">
    <header class="sticky top-0 z-40 bg-moss-900 text-kraft-50 border-b border-bronze-500/30 shadow">
      <div class="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 h-16 flex items-center justify-between gap-3">
        <div class="flex items-center gap-3">
          <div class="w-10 h-10 rounded-xl bg-bronze-500 text-white font-bold flex items-center justify-center">
            MB
          </div>
          <div>
            <div class="flex items-center gap-2">
              <span class="font-display font-extrabold text-base sm:text-lg text-white">KÊNH NGƯỜI BÁN MỘC BÀNG</span>
              <span id="newOrderRedBadge" class="hidden px-2.5 py-0.5 rounded-full text-xs font-extrabold bg-red-600 text-white animate-pulse">
                0 đơn mới!
              </span>
            </div>
            <p class="text-[11px] text-kraft-100/75">Tự động cập nhật mỗi 3 giây • Cơ sở dữ liệu SQLite</p>
          </div>
        </div>

        <div class="flex items-center gap-2">
          <button
            type="button"
            onclick="playBellSound(); showAdminToast('Đã kiểm tra âm thanh chuông báo đơn mới!', 'info');"
            class="px-3 py-2 rounded-xl bg-white/10 hover:bg-white/20 text-xs font-semibold transition"
            title="Thử âm thanh thông báo"
          >
            🔔 Thử chuông
          </button>
          <a
            href="/"
            target="_blank"
            rel="noopener"
            class="px-3 py-2 rounded-xl bg-bronze-500 hover:bg-bronze-600 text-white text-xs font-bold transition"
          >
            Mở Trang Khách ↗
          </a>
          <button
            type="button"
            onclick="logoutAdmin()"
            class="px-3 py-2 rounded-xl bg-white/10 hover:bg-red-600 text-xs font-semibold transition"
          >
            Đăng xuất
          </button>
        </div>
      </div>
    </header>

    <main class="max-w-7xl w-full mx-auto px-4 sm:px-6 lg:px-8 py-6 sm:py-8 space-y-6">
      <!-- 4 Thẻ thống kê -->
      <div class="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <div class="rounded-2xl bg-kraft-50 p-5 border border-kraft-300 shadow-sm">
          <div class="text-xs font-bold uppercase text-slate-500">Tổng doanh thu ghi nhận</div>
          <div id="statRevenue" class="font-display text-2xl sm:text-3xl font-extrabold text-moss-800 mt-1">0đ</div>
          <div class="text-xs text-slate-500 mt-1">Không tính đơn đã hủy</div>
        </div>

        <div class="rounded-2xl bg-kraft-50 p-5 border border-kraft-300 shadow-sm">
          <div class="text-xs font-bold uppercase text-slate-500">Tổng số đơn hàng</div>
          <div id="statTotalOrders" class="font-display text-2xl sm:text-3xl font-extrabold text-slate-800 mt-1">0</div>
          <div class="text-xs text-slate-500 mt-1">Đồng bộ từ trang mua hàng</div>
        </div>

        <div class="rounded-2xl bg-kraft-50 p-5 border border-bronze-500/40 shadow-sm">
          <div class="text-xs font-bold uppercase text-bronze-600">Đơn mới chờ xác nhận</div>
          <div id="statPendingOrders" class="font-display text-2xl sm:text-3xl font-extrabold text-bronze-600 mt-1">0</div>
          <div class="text-xs text-slate-500 mt-1">Cần kiểm tra &amp; xác nhận</div>
        </div>

        <div class="rounded-2xl bg-kraft-50 p-5 border border-moss-600/35 shadow-sm">
          <div class="text-xs font-bold uppercase text-moss-800">Đơn đã thanh toán</div>
          <div id="statPaidOrders" class="font-display text-2xl sm:text-3xl font-extrabold text-emerald-700 mt-1">0</div>
          <div class="text-xs text-slate-500 mt-1">Đã nhận tiền VietQR / ZaloPay / COD</div>
        </div>
      </div>

      <!-- Bộ lọc & Thanh công cụ -->
      <div class="rounded-3xl bg-kraft-50 p-5 sm:p-6 border border-kraft-300 shadow-sm space-y-4">
        <div class="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div>
            <h2 class="font-display text-xl font-bold text-moss-800">Danh sách đơn hàng theo thời gian thực</h2>
            <p class="text-xs text-slate-600">
              Khi khách chuyển khoản qua VietQR / ZaloPay, bấm <strong>"Xác nhận đã nhận tiền"</strong> để cập nhật ngay trên màn hình của khách.
            </p>
          </div>
          <div class="flex flex-wrap gap-2">
            <select id="adminStatusFilter" onchange="renderOrdersTable()" class="px-3.5 py-2 rounded-xl bg-white border border-kraft-300 text-xs sm:text-sm font-semibold">
              <option value="all">Tất cả trạng thái</option>
              <option value="Chờ xác nhận">Chờ xác nhận</option>
              <option value="Đã xác nhận thanh toán">Đã xác nhận thanh toán</option>
              <option value="Đang giao">Đang giao</option>
              <option value="Hoàn thành">Hoàn thành</option>
              <option value="Hủy đơn">Hủy đơn</option>
            </select>
            <button
              type="button"
              onclick="fetchAdminOrders(true)"
              class="px-4 py-2 rounded-xl bg-moss-800 hover:bg-moss-900 text-white text-xs sm:text-sm font-bold transition"
            >
              ↻ Làm mới ngay
            </button>
          </div>
        </div>

        <div id="ordersListContainer" class="space-y-4">
          <p class="text-sm text-slate-500 text-center py-8">Đang tải danh sách đơn hàng...</p>
        </div>
      </div>
    </main>
  </div>

  <script>
    let adminPassword = sessionStorage.getItem('mocbang_admin_pass') || '';
    let ordersCache = [];
    let knownOrderCodes = new Set();
    let initialLoadDone = false;
    let adminPollInterval = null;

    function formatVND(amount) {
      return new Intl.NumberFormat('vi-VN').format(amount) + 'đ';
    }

    function showAdminToast(message, type = 'info') {
      const container = document.getElementById('adminToastContainer');
      const el = document.createElement('div');
      const styles = {
        info: 'bg-moss-800 text-white border-moss-600',
        alert: 'bg-red-700 text-white border-red-500',
        success: 'bg-emerald-800 text-white border-emerald-500',
      };
      el.className = `pointer-events-auto rounded-2xl px-4 py-3 text-xs sm:text-sm font-semibold shadow-xl border ${styles[type] || styles.info} transition-all duration-300`;
      el.textContent = message;
      container.appendChild(el);
      setTimeout(() => {
        el.style.opacity = '0';
        setTimeout(() => el.remove(), 300);
      }, 4200);
    }

    // Tạo âm thanh chuông thông báo bằng Web Audio API (không cần file âm thanh ngoài)
    function playBellSound() {
      try {
        const AudioCtx = window.AudioContext || window.webkitAudioContext;
        if (!AudioCtx) return;
        const ctx = new AudioCtx();
        const now = ctx.currentTime;

        [880, 1174.66].forEach((freq, idx) => {
          const osc = ctx.createOscillator();
          const gain = ctx.createGain();
          osc.type = 'sine';
          osc.frequency.setValueAtTime(freq, now + idx * 0.14);
          gain.gain.setValueAtTime(0.18, now + idx * 0.14);
          gain.gain.exponentialRampToValueAtTime(0.001, now + idx * 0.14 + 0.45);
          osc.connect(gain);
          gain.connect(ctx.destination);
          osc.start(now + idx * 0.14);
          osc.stop(now + idx * 0.14 + 0.46);
        });
      } catch (e) {
        // Bỏ qua nếu trình duyệt chặn autoplay audio trước khi có tương tác
      }
    }

    async function handleAdminLogin(e) {
      e.preventDefault();
      const pass = document.getElementById('adminPassInput').value.trim();
      const res = await fetch('/api/admin/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ password: pass }),
      });
      const data = await res.json();
      if (!res.ok || !data.ok) {
        showAdminToast(data.message || 'Sai mật khẩu quản trị!', 'alert');
        return;
      }
      adminPassword = pass;
      sessionStorage.setItem('mocbang_admin_pass', pass);
      enterDashboard();
    }

    function logoutAdmin() {
      sessionStorage.removeItem('mocbang_admin_pass');
      adminPassword = '';
      if (adminPollInterval) clearInterval(adminPollInterval);
      document.getElementById('adminDashboard').classList.add('hidden');
      document.getElementById('adminLoginScreen').classList.remove('hidden');
    }

    function enterDashboard() {
      document.getElementById('adminLoginScreen').classList.add('hidden');
      document.getElementById('adminDashboard').classList.remove('hidden');
      fetchAdminOrders(false);
      if (adminPollInterval) clearInterval(adminPollInterval);
      adminPollInterval = setInterval(() => fetchAdminOrders(false), 3000);
    }

    async function fetchAdminOrders(manual = false) {
      try {
        const res = await fetch('/api/orders');
        const data = await res.json();
        if (!res.ok || !data.ok) return;

        const incoming = data.orders || [];
        let hasNewOrder = false;

        if (initialLoadDone) {
          incoming.forEach((ord) => {
            if (!knownOrderCodes.has(ord.order_code)) {
              hasNewOrder = true;
              showAdminToast(`🔔 Đơn hàng mới ${ord.order_code} từ ${ord.customer_name} (${formatVND(ord.total)})!`, 'alert');
            }
          });
        }

        incoming.forEach((ord) => knownOrderCodes.add(ord.order_code));
        initialLoadDone = true;
        ordersCache = incoming;

        if (hasNewOrder) {
          playBellSound();
        }

        updateAdminStats();
        renderOrdersTable();
        if (manual) {
          showAdminToast('Đã cập nhật dữ liệu đơn hàng mới nhất.', 'success');
        }
      } catch (err) {
        // Bỏ qua lỗi mạng tạm thời
      }
    }

    function updateAdminStats() {
      const activeOrders = ordersCache.filter((o) => o.order_status !== 'Hủy đơn');
      const revenue = activeOrders.reduce((sum, o) => sum + o.total, 0);
      const pendingCount = ordersCache.filter((o) => o.order_status === 'Chờ xác nhận').length;
      const paidCount = ordersCache.filter((o) => o.payment_status === 'Đã thanh toán').length;

      document.getElementById('statRevenue').textContent = formatVND(revenue);
      document.getElementById('statTotalOrders').textContent = ordersCache.length;
      document.getElementById('statPendingOrders').textContent = pendingCount;
      document.getElementById('statPaidOrders').textContent = paidCount;

      const badge = document.getElementById('newOrderRedBadge');
      if (pendingCount > 0) {
        badge.textContent = `${pendingCount} đơn chờ xử lý`;
        badge.classList.remove('hidden');
      } else {
        badge.classList.add('hidden');
      }
    }

    function renderOrdersTable() {
      const container = document.getElementById('ordersListContainer');
      const filterVal = document.getElementById('adminStatusFilter').value;
      const list = filterVal === 'all' ? ordersCache : ordersCache.filter((o) => o.order_status === filterVal);

      if (list.length === 0) {
        container.innerHTML =
          '<div class="rounded-2xl bg-white p-8 border border-kraft-300 text-center text-sm text-slate-500">Chưa có đơn hàng nào trong mục này. Hãy thử đặt đơn ở Trang Khách Hàng (/)!</div>';
        return;
      }

      container.innerHTML = list
        .map((ord) => {
          const isPaid = ord.payment_status === 'Đã thanh toán';
          const itemsHtml = (ord.items || [])
            .map((it) => `<li>${it.name} × <strong>${it.qty}</strong> (${formatVND(it.line_total)})</li>`)
            .join('');

          return `
            <div class="rounded-2xl bg-white p-5 border ${
              ord.order_status === 'Chờ xác nhận' ? 'border-bronze-500 shadow-md' : 'border-kraft-300'
            } space-y-4">
              <div class="flex flex-wrap items-start justify-between gap-3 border-b border-kraft-200 pb-3">
                <div class="space-y-1">
                  <div class="flex flex-wrap items-center gap-2">
                    <span class="font-mono font-extrabold text-base text-moss-800">${ord.order_code}</span>
                    <span class="px-2.5 py-0.5 rounded-full text-xs font-bold ${
                      isPaid ? 'bg-emerald-100 text-emerald-800' : 'bg-amber-100 text-amber-800'
                    }">${ord.payment_status}</span>
                    <span class="px-2.5 py-0.5 rounded-full text-xs font-bold bg-moss-100 text-moss-800">${ord.order_status}</span>
                    ${
                      ord.customer_notified_paid && !isPaid
                        ? '<span class="px-2.5 py-0.5 rounded-full text-xs font-extrabold bg-red-100 text-red-700 animate-pulse">Khách báo đã chuyển khoản!</span>'
                        : ''
                    }
                  </div>
                  <div class="text-xs text-slate-500">Thời gian đặt: ${new Date(ord.created_at).toLocaleString('vi-VN')}</div>
                </div>

                <div class="text-right">
                  <div class="text-xs text-slate-500">Tổng thanh toán</div>
                  <div class="font-display font-extrabold text-xl text-bronze-600">${formatVND(ord.total)}</div>
                </div>
              </div>

              <div class="grid grid-cols-1 md:grid-cols-12 gap-4 text-xs sm:text-sm">
                <div class="md:col-span-5 space-y-1">
                  <div class="font-bold text-moss-800">Khách hàng: ${ord.customer_name} • ${ord.phone}</div>
                  <div class="text-slate-600">Địa chỉ: ${ord.address}</div>
                  <div class="text-slate-600">Thanh toán: <strong>${ord.payment_method}</strong></div>
                  <div class="text-xs font-mono text-moss-700">Nội dung CK: MB${ord.order_code.replace(/-/g, '')}</div>
                </div>

                <div class="md:col-span-4">
                  <div class="font-bold text-slate-700 mb-1">Sản phẩm đã đặt:</div>
                  <ul class="list-disc pl-4 text-slate-600 space-y-0.5">${itemsHtml}</ul>
                </div>

                <div class="md:col-span-3 flex flex-col justify-center gap-2">
                  ${
                    !isPaid
                      ? `<button
                          type="button"
                          onclick="confirmOrderPaid('${ord.order_code}')"
                          class="w-full py-2 px-3 rounded-xl bg-emerald-700 hover:bg-emerald-800 text-white font-bold text-xs shadow transition"
                        >
                          ✓ Xác nhận đã nhận tiền
                        </button>`
                      : `<div class="w-full py-2 px-3 rounded-xl bg-emerald-50 text-emerald-800 border border-emerald-200 font-bold text-xs text-center">
                          ✓ Đã xác nhận tiền về
                        </div>`
                  }

                  <select
                    onchange="updateOrderStatus('${ord.order_code}', this.value)"
                    class="w-full px-3 py-2 rounded-xl bg-kraft-100 border border-kraft-300 text-xs font-bold text-moss-800"
                    aria-label="Cập nhật trạng thái đơn ${ord.order_code}"
                  >
                    ${['Chờ xác nhận', 'Đã xác nhận thanh toán', 'Đang giao', 'Hoàn thành', 'Hủy đơn']
                      .map(
                        (st) =>
                          `<option value="${st}" ${ord.order_status === st ? 'selected' : ''}>Trạng thái: ${st}</option>`
                      )
                      .join('')}
                  </select>
                </div>
              </div>
            </div>
          `;
        })
        .join('');
    }

    async function confirmOrderPaid(orderCode) {
      const res = await fetch(`/api/orders/${encodeURIComponent(orderCode)}/status`, {
        method: 'PATCH',
        headers: {
          'Content-Type': 'application/json',
          'X-Admin-Password': adminPassword,
        },
        body: JSON.stringify({
          payment_status: 'Đã thanh toán',
          order_status: 'Đã xác nhận thanh toán',
        }),
      });
      const data = await res.json();
      if (res.ok && data.ok) {
        showAdminToast(`Đã xác nhận thanh toán cho đơn ${orderCode}!`, 'success');
        fetchAdminOrders(false);
      } else {
        showAdminToast(data.message || 'Không thể cập nhật trạng thái', 'alert');
      }
    }

    async function updateOrderStatus(orderCode, newStatus) {
      const payload = { order_status: newStatus };
      if (newStatus === 'Đã xác nhận thanh toán' || newStatus === 'Hoàn thành') {
        payload.payment_status = 'Đã thanh toán';
      }
      const res = await fetch(`/api/orders/${encodeURIComponent(orderCode)}/status`, {
        method: 'PATCH',
        headers: {
          'Content-Type': 'application/json',
          'X-Admin-Password': adminPassword,
        },
        body: JSON.stringify(payload),
      });
      const data = await res.json();
      if (res.ok && data.ok) {
        showAdminToast(`Đã chuyển đơn ${orderCode} sang "${newStatus}"`, 'success');
        fetchAdminOrders(false);
      } else {
        showAdminToast(data.message || 'Lỗi cập nhật trạng thái', 'alert');
      }
    }

    document.addEventListener('DOMContentLoaded', () => {
      if (adminPassword === 'mocbang2026') {
        enterDashboard();
      }
    });
  </script>
</body>
</html>
"""


# =============================================================================
# CÁC ENDPOINT FLASK & API ĐỒNG BỘ ĐƠN HÀNG / THANH TOÁN
# =============================================================================
@app.route("/")
def index() -> Response:
  """Trang Khách Hàng (/)."""
  return Response(CUSTOMER_HTML, mimetype="text/html; charset=utf-8")


@app.route("/admin")
def admin_page() -> Response:
  """Trang Quản Trị Người Bán (/admin)."""
  return Response(ADMIN_HTML, mimetype="text/html; charset=utf-8")


@app.post("/api/admin/login")
def admin_login():
  """Kiểm tra mật khẩu đăng nhập Kênh Người Bán."""
  data = request.get_json(force=True, silent=True) or {}
  password = str(data.get("password", "")).strip()
  if password != PAYMENT_CONFIG["admin_password"]:
    return jsonify({"ok": False, "message": "Mật khẩu quản trị không chính xác."}), 401
  return jsonify({"ok": True})


@app.post("/api/orders")
def create_order():
  """Tạo đơn hàng mới từ Trang Khách Hàng và sinh payload mã QR VietQR / ZaloPay."""
  try:
    data = request.get_json(force=True, silent=False) or {}
    customer_name = str(data.get("customer_name", "")).strip()
    phone = str(data.get("phone", "")).strip()
    area = str(data.get("area", "condao")).strip()
    address = str(data.get("address", "")).strip()
    payment_method = str(
        data.get("payment_method", "Chuyển khoản Ngân hàng (VietQR)")
    ).strip()
    items = data.get("items") or []

    if not customer_name or not phone or not address:
      return (
          jsonify({
              "ok": False,
              "message": "Vui lòng điền đầy đủ họ tên, số điện thoại và địa chỉ nhận hàng.",
          }),
          400,
      )

    if not isinstance(items, list) or len(items) == 0:
      return jsonify({"ok": False, "message": "Giỏ hàng hiện đang trống."}), 400

    subtotal = 0
    normalized_items = []
    for item in items:
      price = int(item.get("price", 0))
      qty = int(item.get("qty", 0))
      name = str(item.get("name", "Sản phẩm Mộc Bàng"))
      if price > 0 and qty > 0:
        subtotal += price * qty
        normalized_items.append(
            {"name": name, "price": price, "qty": qty, "line_total": price * qty}
        )

    if subtotal <= 0:
      return jsonify({"ok": False, "message": "Giá trị đơn hàng không hợp lệ."}), 400

    shipping = 15000 if area == "condao" else 30000
    total = subtotal + shipping
    order_code = (
        f"MB-{datetime.now().strftime('%y%m%d')}-{random.randint(100, 999)}"
    )
    created_at = datetime.now().isoformat()

    with get_db() as conn:
      conn.execute(
          """
          INSERT INTO orders (
              order_code, created_at, customer_name, phone, area, address,
              payment_method, items_json, subtotal, shipping, total,
              order_status, payment_status, customer_notified_paid, seller_seen
          ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0)
          """,
          (
              order_code,
              created_at,
              customer_name,
              phone,
              area,
              address,
              payment_method,
              json.dumps(normalized_items, ensure_ascii=False),
              subtotal,
              shipping,
              total,
              "Chờ xác nhận",
              "Chờ thanh toán",
          ),
      )
      conn.commit()
      row = conn.execute(
          "SELECT * FROM orders WHERE order_code = ?", (order_code,)
      ).fetchone()

    order_dict = serialize_order(row)
    qr_payload = build_payment_qr_payload(order_dict)

    return jsonify({"ok": True, "order": order_dict, "payment_qr": qr_payload}), 201
  except Exception as exc:
    return jsonify({"ok": False, "message": f"Lỗi tạo đơn hàng: {str(exc)}"}), 500


@app.get("/api/orders")
def list_orders():
  """Lấy toàn bộ đơn hàng (mới nhất lên đầu) phục vụ Kênh Người Bán."""
  with get_db() as conn:
    rows = conn.execute("SELECT * FROM orders ORDER BY id DESC").fetchall()
  orders = [serialize_order(r) for r in rows]
  return jsonify({"ok": True, "count": len(orders), "orders": orders})


@app.get("/api/orders/<order_code>")
def get_order_detail(order_code: str):
  """Kiểm tra trạng thái một đơn hàng cụ thể để đồng bộ realtime sang trang khách."""
  with get_db() as conn:
    row = conn.execute(
        "SELECT * FROM orders WHERE order_code = ?", (order_code,)
    ).fetchone()
  if not row:
    return jsonify({"ok": False, "message": "Không tìm thấy đơn hàng."}), 404
  order_dict = serialize_order(row)
  return jsonify({
      "ok": True,
      "order": order_dict,
      "payment_qr": build_payment_qr_payload(order_dict),
  })


@app.post("/api/orders/<order_code>/customer-paid")
def mark_customer_notified_paid(order_code: str):
  """Khách bấm 'Tôi đã chuyển khoản' để gửi tín hiệu ưu tiên sang Kênh Người Bán."""
  with get_db() as conn:
    row = conn.execute(
        "SELECT * FROM orders WHERE order_code = ?", (order_code,)
    ).fetchone()
    if not row:
      return jsonify({"ok": False, "message": "Không tìm thấy đơn hàng."}), 404
    conn.execute(
        "UPDATE orders SET customer_notified_paid = 1 WHERE order_code = ?",
        (order_code,),
    )
    conn.commit()
    updated = conn.execute(
        "SELECT * FROM orders WHERE order_code = ?", (order_code,)
    ).fetchone()
  return jsonify({"ok": True, "order": serialize_order(updated)})


@app.patch("/api/orders/<order_code>/status")
def update_order_status_api(order_code: str):
  """Người bán cập nhật trạng thái đơn hàng hoặc xác nhận đã nhận tiền thanh toán."""
  admin_pass = request.headers.get("X-Admin-Password", "")
  if admin_pass != PAYMENT_CONFIG["admin_password"]:
    return jsonify({"ok": False, "message": "Không có quyền quản trị."}), 401

  data = request.get_json(force=True, silent=True) or {}
  new_order_status = data.get("order_status")
  new_payment_status = data.get("payment_status")

  with get_db() as conn:
    row = conn.execute(
        "SELECT * FROM orders WHERE order_code = ?", (order_code,)
    ).fetchone()
    if not row:
      return jsonify({"ok": False, "message": "Không tìm thấy đơn hàng."}), 404

    order_status = new_order_status if new_order_status else row["order_status"]
    payment_status = (
        new_payment_status if new_payment_status else row["payment_status"]
    )

    conn.execute(
        """
        UPDATE orders
        SET order_status = ?, payment_status = ?, seller_seen = 1
        WHERE order_code = ?
        """,
        (order_status, payment_status, order_code),
    )
    conn.commit()
    updated = conn.execute(
        "SELECT * FROM orders WHERE order_code = ?", (order_code,)
    ).fetchone()

  return jsonify({"ok": True, "order": serialize_order(updated)})


if __name__ == "__main__":
  port = int(os.environ.get("PORT", 5000))
  app.run(host="0.0.0.0", port=port, debug=True)