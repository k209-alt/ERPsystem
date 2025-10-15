from flask import Flask, render_template, request, jsonify, send_file, session, redirect, url_for
import sqlite3, datetime, os, time, json
from flask_session import Session
from reportlab.pdfgen import canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

# ==== APP ====
app = Flask(__name__)
app.secret_key = os.urandom(32)  # безопасный случайный ключ для сессий
app.config["SESSION_TYPE"] = "filesystem"
app.config["SESSION_PERMANENT"] = False
Session(app)

# ==== PATHS ====
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")

# Все данные хранятся в data/
COMPANIES_DIR = os.path.join(DATA_DIR, "companies")
USERS_DB = os.path.join(DATA_DIR, "users.sqlite")
RECEIPTS_DIR = os.path.join(DATA_DIR, "receipts")
TARIFFS_PATH = os.path.join(DATA_DIR, "tariffs.json")

os.makedirs(COMPANIES_DIR, exist_ok=True)
os.makedirs(RECEIPTS_DIR, exist_ok=True)

LOGO_PATH = os.path.join(BASE_DIR, "logo.jpg")

# ==== FONTS ====
try:
    pdfmetrics.registerFont(TTFont("Arial", "C:/Windows/Fonts/arial.ttf"))
    pdfmetrics.registerFont(TTFont("Arial-Bold", "C:/Windows/Fonts/arialbd.ttf"))
    DEFAULT_FONT = "Arial"
    BOLD_FONT = "Arial-Bold"
except Exception:
    DEFAULT_FONT = "Helvetica"
    BOLD_FONT = "Helvetica-Bold"

# ==== HELPERS ====
def get_company_info(name):
    """Получить данные компании по названию или ID"""
    with sqlite3.connect(USERS_DB) as conn:
        conn.row_factory = sqlite3.Row
        c = conn.cursor()
        c.execute("""
            SELECT ID_of_user, company_name, password, tariff, is_active
            FROM users
            WHERE LOWER(company_name) = LOWER(?) OR ID_of_user = ?
        """, (name, name))
        return c.fetchone()

def get_tariff_data(tariff):
    """Загрузить данные тарифа"""
    if not os.path.exists(TARIFFS_PATH):
        return {}
    with open(TARIFFS_PATH, "r", encoding="utf-8") as f:
        data = json.load(f)
    return data.get(tariff, {})

def get_db_path():
    company = session.get("company")
    db_path = os.path.join(DATA_DIR, f"company_{company.lower().replace(' ', '_')}.sqlite")
    if not os.path.exists(db_path):
        raise FileNotFoundError(f"База компании {company} не найдена. Ожидался файл: {db_path}")
    return db_path

# ==== DB HELPERS ====
def get_product_by_code(product_id):
    with sqlite3.connect(get_db_path()) as conn:
        c = conn.cursor()
        c.execute("SELECT id, name, price FROM products WHERE product_id=?", (product_id,))
        return c.fetchone()

def get_discount(product_id):
    with sqlite3.connect(get_db_path()) as conn:
        c = conn.cursor()
        c.execute("SELECT discount FROM discounts WHERE product_id=?", (product_id,))
        row = c.fetchone()
        return row[0] if row else 0

def get_stock(product_id):
    with sqlite3.connect(get_db_path()) as conn:
        c = conn.cursor()
        c.execute("SELECT quantity FROM products WHERE product_id=?", (product_id,))
        row = c.fetchone()
        return row[0] if row else 0

def decrease_stock_for_cart(cart_dict):
    with sqlite3.connect(get_db_path()) as conn:
        c = conn.cursor()
        for pid, item in cart_dict.items():
            c.execute("UPDATE products SET quantity = quantity - ? WHERE product_id=?", (item["qty"], pid))
        conn.commit()

# ==== CART HELPERS ====
def get_cart():
    return session.setdefault("cart", {})

def save_cart(cart):
    session["cart"] = cart
    session.modified = True

# ==== PDF RECEIPT ====
def generate_receipt_pdf(receipt_number, items, total, date_str):
    """Генерация PDF чека в профессиональном стиле"""
    try:
        from datetime import datetime
        from reportlab.pdfgen import canvas
        from reportlab.lib.units import mm

        # === Настройки ===
        font_family = DEFAULT_FONT  # используется тот же шрифт, что и в app.py
        path = os.path.join(RECEIPTS_DIR, f"receipt_{receipt_number}.pdf")

        # Рассчитываем динамическую высоту
        base_height = 110 * mm
        item_height = 15 * mm
        total_items_height = len(items) * item_height
        page_height = base_height + total_items_height
        page_width = 80 * mm

        c = canvas.Canvas(path, pagesize=(page_width, page_height))
        width, height = page_width, page_height
        y = height - 10 * mm

        # === Шапка с логотипом ===
        logo_path = LOGO_PATH if os.path.exists(LOGO_PATH) else None
        if logo_path:
            try:
                logo_width = 30 * mm
                logo_height = 15 * mm
                c.drawImage(logo_path, width/2 - logo_width/2, y - logo_height, logo_width, logo_height, preserveAspectRatio=True)
                y -= logo_height + 5 * mm
            except Exception as e:
                print(f"⚠️ Ошибка отображения логотипа: {e}")
                c.setFont(f"{font_family}-Bold", 12)
                c.drawCentredString(width/2, y - 10*mm, "🛒 МАГАЗИН")
                y -= 20 * mm
        else:
            c.setFont(f"{font_family}-Bold", 12)
            c.drawCentredString(width/2, y - 5*mm, "🛒 МАГАЗИН")
            y -= 15 * mm

        # === Информация о чеке ===
        c.setFont(font_family, 9)
        c.drawCentredString(width/2, y, "Кассовый чек")
        y -= 6 * mm

        c.setFont(font_family, 8)
        c.drawString(10*mm, y, f"Чек №: {receipt_number}")
        y -= 5 * mm
        c.drawString(10*mm, y, f"Дата: {datetime.now().strftime('%d.%m.%Y %H:%M:%S')}")
        y -= 6 * mm

        c.line(10*mm, y, width-10*mm, y)
        y -= 10 * mm

        # === Список товаров ===
        subtotal = 0
        total_discount_sum = 0

        for item in items:
            name = item["name"]
            qty = item["qty"]
            base_price = item["price"]
            discount = item.get("discount", 0) or 0
            final_price = int(base_price * (100 - discount) / 100)

            line_sum = final_price * qty
            subtotal += base_price * qty
            total_discount_sum += (base_price - final_price) * qty

            # Название
            c.setFont(f"{font_family}-Bold", 9)
            display_name = name[:25] + "..." if len(name) > 25 else name
            c.drawString(10*mm, y, display_name)
            y -= 4 * mm

            # Детали
            c.setFont(font_family, 8)
            if qty > 1:
                c.drawString(12*mm, y, f"{qty} шт × {base_price:,} = {line_sum:,} сум".replace(",", " "))
            else:
                c.drawString(12*mm, y, f"1 шт × {base_price:,} = {line_sum:,} сум".replace(",", " "))
            y -= 4 * mm

            # Скидка
            if discount:
                c.setFont(font_family, 7)
                c.drawString(12*mm, y, f"Скидка: -{discount}%")
                y -= 4 * mm

            y -= 4 * mm

        # === Итоги ===
        c.line(10*mm, y, width-10*mm, y)
        y -= 8 * mm

        c.setFont(font_family, 9)
        c.drawString(10*mm, y, "Подитог:")
        c.drawRightString(width-10*mm, y, f"{subtotal:,.0f} сум".replace(",", " "))
        y -= 6 * mm

        if total_discount_sum > 0:
            c.drawString(10*mm, y, "Скидка:")
            c.drawRightString(width-10*mm, y, f"-{total_discount_sum:,.0f} сум".replace(",", " "))
            y -= 6 * mm

        c.setFont(f"{font_family}-Bold", 11)
        c.drawString(10*mm, y, "ИТОГО:")
        c.drawRightString(width-10*mm, y, f"{total:,.0f} сум".replace(",", " "))
        y -= 12 * mm

        # === Подвал ===
        c.setFont(font_family, 8)
        c.drawCentredString(width/2, y, "Спасибо за покупку!")
        y -= 5 * mm
        c.drawCentredString(width/2, y, "Возврат в течение 10 дней")

        c.save()
        return path

    except Exception as e:
        print(f"⚠️ Ошибка генерации PDF: {e}")
        return None
    
# ==== AUTH ====
@app.before_request
def check_access():
    if request.path.startswith(("/login", "/static")):
        return
    if "logged_in" not in session:
        return redirect(url_for("login"))
    tdata = get_tariff_data(session.get("tariff", ""))
    if not tdata.get("website"):
        return "❌ В вашем тарифе нет доступа к сайту", 403

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        company = request.form.get("company", "").strip()
        password = request.form.get("password", "").strip()
        row = get_company_info(company)
        if not row:
            return render_template("login.html", error="❌ Компания не найдена")

        if str(password) != str(row["password"]):
            return render_template("login.html", error="❌ Неверный пароль")

        if not row["is_active"]:
            return render_template("login.html", error="❌ Аккаунт не активен")

        tariff = row["tariff"]
        tdata = get_tariff_data(tariff)
        if not tdata.get("website"):
            return render_template("login.html", error="❌ В вашем тарифе нет доступа к сайту")

        session["logged_in"] = True
        session["company"] = row["company_name"]
        session["tariff"] = tariff

        print(f"✅ Вход: {row['company_name']} (тариф {tariff})")
        return redirect(url_for("index"))

    return render_template("login.html")

@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))

# ==== ROUTES ====
@app.route("/")
def index():
    return render_template("index.html", company=session.get("company", "—"))

@app.route("/add_to_cart", methods=["POST"])
def add_to_cart():
    cart = get_cart()
    pid = request.json["product_id"].strip()
    product = get_product_by_code(pid)
    if not product:
        return jsonify({"success": False, "message": "❌ Товар не найден"})
    db_id, name, price = product
    discount = get_discount(pid)
    stock = get_stock(pid)
    if stock <= 0:
        return jsonify({"success": False, "message": "❌ Нет на складе"})
    if pid in cart:
        if cart[pid]["qty"] < stock:
            cart[pid]["qty"] += 1
    else:
        cart[pid] = {"name": name, "qty": 1, "price": price, "discount": discount}
    save_cart(cart)
    return jsonify({"success": True, "cart": cart})

@app.route("/update_qty", methods=["POST"])
def update_qty():
    cart = get_cart()
    data = request.json
    pid = data["product_id"]
    new_qty = int(data["qty"])
    stock = get_stock(pid)
    if pid in cart:
        if new_qty <= 0:
            cart.pop(pid)
        elif new_qty <= stock:
            cart[pid]["qty"] = new_qty
        else:
            cart[pid]["qty"] = stock
    save_cart(cart)
    return jsonify({"success": True, "cart": cart})

@app.route("/remove_from_cart", methods=["POST"])
def remove_from_cart():
    cart = get_cart()
    pid = request.json["product_id"]
    if pid in cart:
        del cart[pid]
    save_cart(cart)
    return jsonify({"cart": cart})

@app.route("/checkout", methods=["POST"])
def checkout():
    cart = get_cart()
    if not cart:
        return jsonify({"success": False, "message": "Корзина пуста"})
    total = 0
    for it in cart.values():
        price = it["price"]
        discount = it.get("discount", 0) or 0
        final_price = int(price * (100 - discount) / 100)
        total += final_price * it["qty"]

    items_str = "\n".join([f"{it['name']} x{it['qty']}" for it in cart.values()])

    with sqlite3.connect(get_db_path()) as conn:
        c = conn.cursor()
        c.execute(
            "INSERT INTO receipts(date, items, total) VALUES (?, ?, ?)",
            (datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), items_str, total),
        )
        conn.commit()
        receipt_id = c.lastrowid

    pdf_file = generate_receipt_pdf(
        receipt_id,
        list(cart.values()),
        total,
        datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    )

    decrease_stock_for_cart(cart)
    session.pop("cart", None)
    return jsonify({"success": True, "receipt_id": receipt_id, "total": total, "pdf": f"/receipt/{receipt_id}"})

@app.route("/receipt/<int:receipt_id>")
def get_receipt(receipt_id):
    pdf_file = os.path.join(RECEIPTS_DIR, f"receipt_{receipt_id}.pdf")
    if not os.path.exists(pdf_file):
        return "❌ PDF-файл не найден", 404
    return send_file(pdf_file, as_attachment=True)

def cleanup_receipts(days=30):
    now = time.time()
    cutoff = days * 86400
    for f in os.listdir(RECEIPTS_DIR):
        path = os.path.join(RECEIPTS_DIR, f)
        if os.path.isfile(path) and now - os.path.getmtime(path) > cutoff:
            try:
                os.remove(path)
                print(f"🗑 Удалён старый чек: {f}")
            except Exception as e:
                print(f"Не удалось удалить {f}: {e}")

if __name__ == "__main__":
    print("🔍 USERS_DB =", USERS_DB)
    cleanup_receipts(days=30)
    app.run(debug=True, use_reloader=False)
