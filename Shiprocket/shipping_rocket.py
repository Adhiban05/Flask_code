from flask import Flask, jsonify
import requests
from datetime import datetime

app = Flask(__name__)

# Shiprocket credentials
SHIPROCKET_EMAIL = "sales@ionicboost.org"
SHIPROCKET_PASSWORD = "HFrwQB4uYuADgkO#"
# ---- helpers ----
def get_auth_token():
    """Authenticate and get Shiprocket token"""
    url = "https://apiv2.shiprocket.in/v1/external/auth/login"
    payload = {"email": SHIPROCKET_EMAIL, "password": SHIPROCKET_PASSWORD}
    resp = requests.post(url, json=payload)
    resp.raise_for_status()
    return resp.json().get("token")

def create_order(token):
    """Create order in Shiprocket"""
    url = "https://apiv2.shiprocket.in/v1/external/orders/create/adhoc"
    headers = {"Authorization": f"Bearer {token}"}

    payload = {
        "order_id": f"TEST{datetime.now().strftime('%H%M%S')}",  # random ID each call
        "order_date": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "pickup_location": "warehouse",  # EXACT nickname from your dashboard

        # customer details
        "billing_customer_name": "Adhiban",
        "billing_last_name": "-",  # Shiprocket sometimes requires non-empty last name
        "billing_address": "207/49A, Theni Rd, Chavadi, VOC Nagar, North Street",
        "billing_city": "Madurai",
        "billing_pincode": "625016",
        "billing_state": "Tamil Nadu",
        "billing_country": "India",
        "billing_email": "support@quantanics.in",
        "billing_phone": "07010897188",
        "shipping_is_billing": True,

        # item details
        "order_items": [
            {"name": "Test Product", "sku": "sku123", "units": 1, "selling_price": "500"}
        ],
        "payment_method": "Prepaid",
        "sub_total": 500,

        # package dimensions
        "length": 10,
        "breadth": 10,
        "height": 10,
        "weight": 1.0,
    }

    resp = requests.post(url, json=payload, headers=headers)
    resp.raise_for_status()
    return resp.json()

def generate_awb(token, shipment_id):
    """Generate AWB (assign courier) for the shipment"""
    url = "https://apiv2.shiprocket.in/v1/external/courier/assign/awb"
    headers = {"Authorization": f"Bearer {token}"}
    payload = {"shipment_id": [shipment_id]}  # auto-assign courier
    resp = requests.post(url, json=payload, headers=headers)
    resp.raise_for_status()
    return resp.json()

# ---- Flask endpoint ----
@app.route("/shiprocket-order")
def shiprocket_order():
    try:
        token = get_auth_token()
        order_resp = create_order(token)

        shipment_id = order_resp.get("shipment_id")
        if not shipment_id:
            return jsonify({"error": "No shipment_id returned", "raw": order_resp}), 400

        # generate AWB immediately
        awb_resp = generate_awb(token, shipment_id)

        # try to extract tracking URL
        tracking_url = (
            awb_resp.get("tracking_url")
            or awb_resp.get("response", {}).get("tracking_url")
        )

        print("Order Response:", order_resp)
        print("AWB Response:", awb_resp)
        print("Tracking URL:", tracking_url)

        return jsonify({
            "status": "success",
            "tracking_url": tracking_url or "AWB generated but no tracking URL yet",
            "order_raw": order_resp,
            "awb_raw": awb_resp
        })

    except Exception as e:
        return jsonify({"error": str(e)}), 400

if __name__ == "__main__":
    app.run(debug=True)
