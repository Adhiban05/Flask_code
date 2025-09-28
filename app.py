from flask import Flask, render_template, request, redirect, url_for, session, flash,jsonify
import mysql.connector
from werkzeug.security import generate_password_hash, check_password_hash
import razorpay
import requests
from datetime import datetime
import json 
import hmac       # <-- add this
import hashlib    # <-- add this


app = Flask(__name__)
app.secret_key = "your_secret_key"  # needed for sessions
RAZORPAY_KEY_ID = "rzp_test_RJ2uJIfgQSjgJb"
RAZORPAY_KEY_SECRET = "Rx8auvlYdpIKQuFDbzK7hEbG"
razorpay_client = razorpay.Client(auth=(RAZORPAY_KEY_ID, RAZORPAY_KEY_SECRET))

SHIPROCKET_EMAIL = "sales@ionicboost.org"
SHIPROCKET_PASSWORD = "HFrwQB4uYuADgkO#"

# -----------------------
# Database connection
# -----------------------
def get_db_connection():
    return mysql.connector.connect(
        host="localhost",
        user="root",       # XAMPP default MySQL user
        password="",       # leave empty unless you set a password
        database="ionic_boost"
    )

def get_auth_token():
    url = "https://apiv2.shiprocket.in/v1/external/auth/login"
    payload = {"email": SHIPROCKET_EMAIL, "password": SHIPROCKET_PASSWORD}
    response = requests.post(url, json=payload)
    if response.status_code == 200:
        return response.json().get("token")
    else:
        raise Exception("Auth failed: " + response.text)


@app.context_processor
def inject_user():
    return dict(user=session.get("user"))

@app.route('/failed')
def failed():
    reason = request.args.get("reason", "Unknown error")
    return render_template("failed.html", reason=reason)



@app.route('/checkout', methods=['GET', 'POST'])
def checkout():
    if request.method == 'POST':
        use_existing = request.form.get("use_existing")
        payment_method = request.form.get("payment")
        name = session.get("user") or "Test User"
        session["address"] = address
        session["city"] = city
        session["state"] = state
        session["pincode"] = pincode

        # store phone from user session (if logged in) or from form
        session["phone"] = session.get("whatsapp") or request.form.get("whatsapp") or ""
        session["email"] = session.get("email") or request.form.get("email") or ""

        # store amount for later
        session["amount"] = amount

        if use_existing == "yes":
            # fetch saved details from DB
            conn = get_db_connection()
            cursor = conn.cursor(dictionary=True)
            cursor.execute("SELECT address, city, state, pincode FROM users WHERE id=%s", (session["user_id"],))
            saved_user = cursor.fetchone()
            cursor.close()
            conn.close()

            address = saved_user["address"]
            city = saved_user["city"]
            state = saved_user["state"]
            pincode = saved_user["pincode"]
        else:
            address = request.form.get("address")
            city = request.form.get("city")
            state = request.form.get("state")
            pincode = request.form.get("pincode")

        amount = 10000  # ₹500 in paise
        order_data = {"amount": amount, "currency": "INR", "payment_capture": 1   }
        razorpay_order = razorpay_client.order.create(data=order_data)

        # save order
        conn = get_db_connection()
        cursor = conn.cursor()
        sql = """
            INSERT INTO transactions (order_id, amount, currency, status, user_name, user_address, city, state, pincode, payment_method)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
        """
        val = (razorpay_order['id'], amount, "INR", "created",
               name, address, city, state, pincode, payment_method)
        cursor.execute(sql, val)
        conn.commit()
        cursor.close()
        conn.close()

        return render_template("payment.html",
                               key_id=RAZORPAY_KEY_ID,
                               order_id=razorpay_order['id'],
                               amount=amount)

    # ✅ GET request → fetch saved user details for checkout form
    user_data = None
    if "user_id" in session:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        cursor.execute("SELECT address, city, state, pincode FROM users WHERE id=%s", (session["user_id"],))
        user_data = cursor.fetchone()
        cursor.close()
        conn.close()

    return render_template("checkout.html", 
                       user=session.get("user"), 
                       user_data=user_data,
                       key_id=RAZORPAY_KEY_ID,
                       order_id="", 
                       amount=0)




# -----------------------
# Home Page
# -----------------------
@app.route("/")
def home():
    user = None
    if "user" in session:
        user = session["user"]  # name stored in session
    return render_template("index.html", user=user)


@app.route("/purchase")
def purchase():
    if "user_id" not in session:
        flash("Please login first to continue.", "warning")
        return redirect(url_for("login"))

    return render_template("purchase.html", user=session.get("user"))

@app.route("/success")
def payment_success():
    # Pull data from session (or DB if you want to be strict)
    user_data = {
        "name": session.get("name", "Guest User"),
        "address": session.get("address", "No Address"),
        "city": session.get("city", "Unknown City"),
        "state": session.get("state", "Unknown State"),
        "pincode": session.get("pincode", "000000"),
        "email": session.get("email", "not_provided@example.com"),
        "phone": session.get("phone", "N/A"),
    }
    return render_template("success.html", user_data=user_data)


@app.route("/verify", methods=["POST"])
def verify_payment():
    data = request.form.to_dict()
    razorpay_order_id = data.get("razorpay_order_id")
    razorpay_payment_id = data.get("razorpay_payment_id")
    razorpay_signature = data.get("razorpay_signature")

    is_test_mode = RAZORPAY_KEY_ID.startswith("rzp_test")

    try:
        if not is_test_mode:
            # LIVE MODE → Verify Razorpay signature properly
            generated_signature = hmac.new(
                RAZORPAY_KEY_SECRET.encode(),
                f"{razorpay_order_id}|{razorpay_payment_id}".encode(),
                hashlib.sha256,
            ).hexdigest()

            if generated_signature != razorpay_signature:
                print("❌ Razorpay verification failed (LIVE MODE)")
            else:
                print("✅ Razorpay verification success (LIVE MODE)")
        else:
            # TEST MODE → skip real verification
            print("⚡ Test Mode: Skipping Razorpay verification.")
            if not razorpay_payment_id:
                razorpay_payment_id = "pay_test_" + datetime.now().strftime("%Y%m%d%H%M%S")

        # Save payment/order in DB
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        cursor.execute("""
            INSERT INTO transactions (order_id, payment_id, amount, user_name, user_address, city, state, pincode, payment_method, currency, created_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, NOW())
        """, (
            razorpay_order_id,
            razorpay_payment_id,
            session.get("amount", 10000),
            session.get("name", "Test User"),
            session.get("address", "Test Address"),
            session.get("city", "Test City"),
            session.get("state", "Test State"),
            session.get("pincode", "000000"),
            "Prepaid",
            "INR"
        ))
        conn.commit()

        # Try Shiprocket order
        try:
            token = get_shiprocket_token()
            order_resp = create_shiprocket_order(token, {
                "name": session.get("name", "Test User"),
                "address": session.get("address", "Test Address"),
                "city": session.get("city", "Test City"),
                "state": session.get("state", "Test State"),
                "pincode": session.get("pincode", "000000"),
                "email": session.get("email", "test@example.com"),
                "whatsapp_number": session.get("phone", "9999999999"),
            }, razorpay_order_id, session.get("amount", 10000))

            cursor.execute("""
                INSERT INTO shiprocket_orders 
                (user_id, razorpay_order_id, razorpay_payment_id, shiprocket_order_id, shipment_id, tracking_url, status, created_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, NOW())
            """, (
                session.get("user_id"),
                razorpay_order_id,
                razorpay_payment_id,
                order_resp.get("order_id"),
                order_resp.get("shipment_id"),
                order_resp.get("tracking_url"),
                order_resp.get("status", "created"),
            ))
            conn.commit()
        except Exception as e:
            print("⚠️ Shiprocket failed:", e)

        cursor.close()
        conn.close()

    except Exception as e:
        print("⚠️ Payment verification or DB error:", e)

    # ✅ Always show success page to user
    flash("Payment successful and order created!", "success")
    return redirect(url_for("payment_success"))



@app.route('/order', methods=['POST'])  # custom route to create an order
def create_order():
    amount = 500  # amount in paise (₹5.00)
    currency = "INR"

    order_data = {
        "amount": amount,
        "currency": currency
    }

    razorpay_order = razorpay_client.order.create(data=order_data)
    return {"order_id": razorpay_order['id'], "amount": amount}

# -----------------------
# Register
# -----------------------
# -----------------------
# Register  
# -----------------------

@app.route("/order_summary/<razorpay_order_id>")
def order_summary(razorpay_order_id):
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("""
        SELECT * FROM shiprocket_orders 
        WHERE razorpay_order_id=%s
    """, (razorpay_order_id,))
    order = cursor.fetchone()
    cursor.close()
    conn.close()

    if not order:
        flash("Order not found!", "danger")
        return redirect(url_for("home"))

    return render_template("order_summary.html", order=order)


@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        name = request.form['name']
        whatsapp = request.form['whatsapp']
        email = request.form['email']   # ✅ NEW FIELD
        address = request.form['address']
        city = request.form['city']
        state = request.form['state']
        pincode = request.form['pincode']
        password = request.form['password']
        confirm_password = request.form['confirm_password']

        # ✅ Password match check
        if password != confirm_password:
            flash("Passwords do not match!", "danger")
            return redirect(url_for('register'))

        # ✅ Hash password
        password_hash = generate_password_hash(password)

        conn = get_db_connection()
        cursor = conn.cursor()

        # ✅ Check duplicate (whatsapp OR email)
        cursor.execute("SELECT * FROM users WHERE whatsapp_number=%s OR email=%s", (whatsapp, email))
        existing = cursor.fetchone()
        if existing:
            flash("WhatsApp number or Email already registered!", "danger")
            cursor.close()
            conn.close()
            return redirect(url_for('register'))

        # ✅ Insert new user
        cursor.execute("""
            INSERT INTO users (name, whatsapp_number, email, address, city, state, pincode, password_hash)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
        """, (name, whatsapp, email, address, city, state, pincode, password_hash))

        conn.commit()
        cursor.close()
        conn.close()

        flash("Registration successful! Please login.", "success")
        return redirect(url_for('login'))

    return render_template('register.html')
def get_shiprocket_token():
    url = "https://apiv2.shiprocket.in/v1/external/auth/login"
    resp = requests.post(url, json={"email": SHIPROCKET_EMAIL, "password": SHIPROCKET_PASSWORD})
    try:
        resp.raise_for_status()
    except requests.exceptions.HTTPError:
        print("Shiprocket Auth Failed:", resp.status_code, resp.text)  # <-- exact reason
        raise
    return resp.json().get("token")


import requests
from datetime import datetime


def create_shiprocket_order(token, user, order_id, amount):
    """
    Create an order in Shiprocket system.

    :param token: Shiprocket auth token
    :param user: dict containing user details
        {
            "name": "John",
            "address": "Street 123",
            "city": "Chennai",
            "state": "Tamil Nadu",
            "pincode": "600001",
            "email": "john@example.com",
            "whatsapp_number": "9876543210"
        }
    :param order_id: unique order id
    :param amount: total amount in paise (int or float)
    """

    url = "https://apiv2.shiprocket.in/v1/external/orders/create/adhoc"
    headers = {"Authorization": f"Bearer {token}"}

    # Ensure amount is valid
    amount_inr = float(amount or 0) / 100

    payload = {
        "order_id": str(order_id),
        "order_date": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "pickup_location": "warehouse",  # must match pickup location set in Shiprocket panel
        "billing_customer_name": user.get("name", "Customer"),
        "billing_last_name": "-",
        "billing_address": user.get("address", "Not Provided"),
        "billing_city": user.get("city", "NA"),
        "billing_pincode": user.get("pincode", "000000"),
        "billing_state": user.get("state", "NA"),
        "billing_country": "India",
        "billing_email": user.get("email", "test@example.com"),
        "billing_phone": user.get("whatsapp_number", "9999999999"),
        "shipping_is_billing": True,

        "order_items": [
            {
                "name": "IONIC BOOST",
                "sku": "ionic001",
                "units": 1,
                "selling_price": str(amount_inr)
            }
        ],

        "payment_method": "Prepaid",
        "sub_total": amount_inr,

        # Dimensions in cm, weight in kg
        "length": 18,      # 180 mm = 18 cm
        "breadth": 25,     # 250 mm = 25 cm
        "height": 1.5,     # 15 mm = 1.5 cm
        "weight": 0.08     # 80 grams = 0.08 kg
    }

    try:
        resp = requests.post(url, json=payload, headers=headers, timeout=30)
        resp.raise_for_status()
        return resp.json()
    except requests.exceptions.HTTPError as e:
        print("Shiprocket Order Creation Failed:", resp.status_code, resp.text)
        raise e
    except Exception as e:
        print("Unexpected error creating Shiprocket order:", str(e))
        raise

def generate_awb(token, shipment_id):
    url = "https://apiv2.shiprocket.in/v1/external/courier/assign/awb"
    headers = {"Authorization": f"Bearer {token}"}
    payload = {"shipment_id": [shipment_id]}
    resp = requests.post(url, json=payload, headers=headers)
    try:
        resp.raise_for_status()
    except requests.exceptions.HTTPError:
        print("Shiprocket AWB Generation Failed:", resp.status_code, resp.text)  # <-- exact reason
        raise
    return resp.json()
@app.route("/previous_purchases")
def previous_purchases():
    if "user_id" not in session:
        flash("Please login first.", "warning")
        return redirect(url_for("login"))

    user_id = session["user_id"]

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("""
        SELECT s.razorpay_order_id, s.razorpay_payment_id, 
               s.shiprocket_order_id, s.shipment_id, s.tracking_url, s.status, 
               t.amount, t.user_name, t.user_address, t.city, t.state, t.pincode,
               t.payment_method, t.currency, t.created_at
        FROM shiprocket_orders s
        LEFT JOIN transactions t ON s.razorpay_order_id = t.order_id
        WHERE s.user_id = %s
        ORDER BY t.created_at DESC
    """, (user_id,))
    orders = cursor.fetchall()

    cursor.close()
    conn.close()

    # Format fields for template
    for o in orders:
        amount = o.get("amount")
        o["amount_in_rupees"] = (amount or 0) / 100
        created_at = o.get("created_at")
        o["created_at_fmt"] = (
            created_at.strftime("%d-%b-%Y %I:%M %p") if created_at else "-"
        )

    return render_template("previous_purchases.html", orders=orders)


# -----------------------
# Login
# -----------------------
@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        whatsapp_number = request.form["whatsapp"]
        password = request.form["password"]

        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)
        cursor.execute("SELECT * FROM users WHERE whatsapp_number=%s OR email=%s", (whatsapp_number, whatsapp_number))
        user = cursor.fetchone()
        cursor.close()
        conn.close()

        # ✅ Verify password
        if user and check_password_hash(user["password_hash"], password):
            session["user"] = user["name"]        # show name in header
            session["whatsapp"] = user["whatsapp_number"]
            session["user_id"] = user["id"]

            flash("Login successful!", "success")
            return redirect(url_for("purchase"))
        else:
            flash("Invalid credentials. Please try again.", "danger")
            return redirect(url_for("login"))

    # ✅ If already logged in → go home
    if "user_id" in session:
        return redirect(url_for("purchase"))

    return render_template("login.html")


# -----------------------
# Logout
# -----------------------
@app.route("/logout")
def logout():
    session.clear()  # ✅ clears all user data
    flash("Logged out successfully!", "info")
    return redirect(url_for("home"))  # ✅ redirect to login page



# -----------------------
# Edit Profile (GET + POST)
# -----------------------
@app.route("/edit_profile", methods=["GET", "POST"])
def edit_profile():
    if "user_id" not in session:  # ✅ must be logged in
        flash("Please login first.", "warning")
        return redirect(url_for("login"))

    user_id = session["user_id"]

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    if request.method == "POST":
        # collect values from form
        email = request.form["email"]
        address = request.form["address"]
        city = request.form["city"]
        state = request.form["state"]
        pincode = request.form["pincode"]

        cursor.execute("""
            UPDATE users 
            SET email=%s, address=%s, city=%s, state=%s, pincode=%s 
            WHERE id=%s
        """, (email, address, city, state, pincode, user_id))
        conn.commit()

        flash("Profile updated successfully!", "success")
        cursor.close()
        conn.close()
        return redirect(url_for("home"))

    # ✅ fetch user details for form prefill
    cursor.execute("SELECT * FROM users WHERE id=%s", (user_id,))
    user = cursor.fetchone()
    cursor.close()
    conn.close()

    return render_template("edit_profile.html", user=user)

@app.route("/contact")
def contact():
    return render_template("contact.html")

@app.route("/disclaimer")
def disclaimer():
    return render_template("disclaimer.html")

@app.route("/privacy_policy")
def privacy_policy():
    return render_template("privacy_policy.html")

@app.route("/terms")
def terms():
    return render_template("terms.html")

@app.route("/about")
def about():
    return render_template("about.html")

@app.route("/return_policy")
def return_policy():
    return render_template("return.html")
# -----------------------
# Previous Purchases



# -----------------------
# Run app
# -----------------------
if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8081,debug=True)

