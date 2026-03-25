from flask import Flask, request, jsonify, render_template
from flask_cors import CORS
import mysql.connector
from mysql.connector import Error

app = Flask(__name__)
CORS(app)

# --- КОНФИГУРАЦИЯ БД ---
DB_CONFIG = {
    "host": "localhost",
    "database": "restaurant_db",
    "user": "root",
    "password": "1234"  # <--- ВВЕДИ СВОЙ ПАРОЛЬ ОТ MYSQL
}


def get_db_connection():
    try:
        return mysql.connector.connect(**DB_CONFIG)
    except Error as e:
        print(f"Ошибка БД: {e}")
        return None


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/login", methods=["POST"])
def login():
    data = request.json
    u, p = data.get("username"), data.get("password")
    if u == "guest":
        return jsonify({"user": {"id": 0, "username": "Гость", "role": "гость"}}), 200

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT id, username, role FROM users WHERE username=%s AND password=%s", (u, p))
    user = cursor.fetchone()
    conn.close()

    if user: return jsonify({"user": user}), 200
    return jsonify({"message": "Неверные данные"}), 401


@app.route("/api/stats", methods=["GET"])
def get_stats():
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT COUNT(*) FROM tables WHERE status='свободен'")
    free = cursor.fetchone()[0]
    cursor.execute("SELECT COUNT(*) FROM tables WHERE status='занят'")
    busy = cursor.fetchone()[0]
    cursor.execute("SELECT COUNT(*) FROM reservations WHERE DATE(reservation_datetime)=CURDATE()")
    res = cursor.fetchone()[0]
    cursor.execute("SELECT COUNT(*) FROM orders WHERE status='открыт'")
    ord_act = cursor.fetchone()[0]
    conn.close()
    return jsonify({"free_tables": free, "busy_tables": busy, "today_reservations": res, "active_orders": ord_act})


# --- НОВОЕ: АНАЛИТИКА ДЛЯ ГРАФИКОВ ---
@app.route("/api/analytics", methods=["GET"])
def get_analytics():
    conn = get_db_connection()
    if not conn: return jsonify({}), 500
    cursor = conn.cursor(dictionary=True)

    # 1. Выручка по дням
    cursor.execute("""
        SELECT DATE(o.order_datetime) as date, SUM(oi.quantity * m.price) as total_revenue
        FROM orders o
        JOIN order_items oi ON o.id = oi.order_id
        JOIN menu m ON oi.dish_name = m.name
        WHERE o.status = 'закрыт'
        GROUP BY DATE(o.order_datetime)
        ORDER BY date ASC LIMIT 7
    """)
    revenue_data = cursor.fetchall()

    # 2. Популярные блюда
    cursor.execute("""
        SELECT dish_name, SUM(quantity) as total_sold
        FROM order_items
        GROUP BY dish_name
        ORDER BY total_sold DESC LIMIT 5
    """)
    popular_data = cursor.fetchall()

    conn.close()
    return jsonify({"revenue": revenue_data, "popular": popular_data})


@app.route("/api/tables", methods=["GET"])
def get_tables():
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT * FROM tables")
    tables = cursor.fetchall()
    conn.close()
    return jsonify(tables)


@app.route("/api/tables/<int:id>", methods=["PUT"])
def update_table(id):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("UPDATE tables SET status=%s WHERE id=%s", (request.json.get("status"), id))
    conn.commit()
    conn.close()
    return jsonify({"message": "Обновлено"}), 200


@app.route("/api/reservations", methods=["GET", "POST"])
def handle_reservations():
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    if request.method == "GET":
        cursor.execute(
            "SELECT r.*, t.table_number FROM reservations r JOIN tables t ON r.table_id = t.id ORDER BY r.reservation_datetime")
        data = cursor.fetchall()
        for d in data: d["reservation_datetime"] = d["reservation_datetime"].strftime("%Y-%m-%d %H:%M")
        conn.close()
        return jsonify(data)
    else:
        d = request.json
        uid = d.get("user_id") if d.get("user_id") != 0 else None
        cursor.execute(
            "INSERT INTO reservations (client_name, client_phone, reservation_datetime, table_id, created_by) VALUES (%s, %s, %s, %s, %s)",
            (d["client_name"], d["client_phone"], d["datetime"], d["table_id"], uid))
        cursor.execute("UPDATE tables SET status='занят' WHERE id=%s", (d["table_id"],))
        conn.commit()
        conn.close()
        return jsonify({"message": "Создано"}), 201


@app.route("/api/reservations/<int:id>", methods=["DELETE"])
def delete_reservation(id):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM reservations WHERE id=%s", (id,))
    conn.commit()
    conn.close()
    return jsonify({"message": "Удалено"}), 200


@app.route("/api/menu", methods=["GET", "POST"])
def handle_menu():
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    if request.method == "GET":
        cursor.execute(
            "SELECT m.*, IFNULL(ROUND(AVG(r.rating), 1), 0) as avg_rating, COUNT(r.id) as review_count FROM menu m LEFT JOIN reviews r ON m.id = r.dish_id GROUP BY m.id ORDER BY m.category, m.name")
        menu = cursor.fetchall()
        conn.close()
        return jsonify(menu)
    else:
        d = request.json
        cursor.execute("INSERT INTO menu (name, price, category) VALUES (%s, %s, %s)",
                       (d["name"], d["price"], d["category"]))
        conn.commit()
        conn.close()
        return jsonify({"message": "Добавлено"}), 201


@app.route("/api/menu/<int:id>", methods=["DELETE"])
def delete_menu_item(id):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM menu WHERE id=%s", (id,))
    conn.commit()
    conn.close()
    return jsonify({"message": "Удалено"}), 200


@app.route("/api/reviews", methods=["POST"])
def add_review():
    d = request.json
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("INSERT INTO reviews (dish_id, client_name, rating, comment) VALUES (%s, %s, %s, %s)",
                   (d["dish_id"], d["client_name"], d["rating"], d["comment"]))
    conn.commit()
    conn.close()
    return jsonify({"message": "Отзыв добавлен"}), 201


@app.route("/api/all_reviews", methods=["GET"])
def get_all_reviews():
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute(
        "SELECT r.*, m.name as dish_name FROM reviews r JOIN menu m ON r.dish_id = m.id ORDER BY r.created_at DESC")
    res = cursor.fetchall()
    for r in res:
        if r['created_at']: r['created_at'] = r['created_at'].strftime('%d.%m.%Y %H:%M')
    conn.close()
    return jsonify(res)


@app.route("/api/orders", methods=["GET", "POST"])
def handle_orders():
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    if request.method == "GET":
        cursor.execute(
            "SELECT o.id, t.table_number, o.status, o.order_datetime, GROUP_CONCAT(CONCAT(oi.dish_name, ' x', oi.quantity) SEPARATOR ', ') as dishes FROM orders o JOIN tables t ON o.table_id = t.id JOIN order_items oi ON o.id = oi.order_id GROUP BY o.id ORDER BY o.order_datetime DESC")
        orders = cursor.fetchall()
        for o in orders:
            if o["order_datetime"]: o["order_datetime"] = o["order_datetime"].strftime("%H:%M")
        conn.close()
        return jsonify(orders)
    else:
        d = request.json
        uid = d.get("user_id") if d.get("user_id") != 0 else None
        cursor.execute("INSERT INTO orders (table_id, created_by) VALUES (%s, %s)", (d["table_id"], uid))
        oid = cursor.lastrowid
        for item in d["cart"]:
            cursor.execute("INSERT INTO order_items (order_id, dish_name, quantity) VALUES (%s, %s, %s)",
                           (oid, item["name"], item["quantity"]))
        cursor.execute("UPDATE tables SET status='занят' WHERE id=%s", (d["table_id"],))
        conn.commit()
        conn.close()
        return jsonify({"message": "Заказ создан"}), 201


@app.route("/api/orders/<int:id>/bill", methods=["GET"])
def get_order_bill(id):
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute(
        "SELECT oi.dish_name, oi.quantity, m.price, (oi.quantity * m.price) as item_total FROM order_items oi JOIN menu m ON oi.dish_name = m.name WHERE oi.order_id = %s",
        (id,))
    items = cursor.fetchall()
    subtotal = sum(i["item_total"] for i in items)
    tax = round(subtotal * 0.1, 2)
    conn.close()
    return jsonify({"items": items, "subtotal": subtotal, "tax": tax, "total": subtotal + tax})


@app.route("/api/orders/<int:id>/close", methods=["PUT"])
def close_order(id):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("UPDATE tables SET status='свободен' WHERE id=(SELECT table_id FROM orders WHERE id=%s)", (id,))
    cursor.execute("UPDATE orders SET status='закрыт' WHERE id=%s", (id,))
    conn.commit()
    conn.close()
    return jsonify({"message": "Заказ закрыт"}), 200


if __name__ == '__main__':
    # host='0.0.0.0' — это обязательно, чтобы компьютер принимал запросы с телефона
    app.run(debug=True, host='0.0.0.0', port=5000)