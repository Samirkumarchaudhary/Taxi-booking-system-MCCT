"""
Nepali Yatri - Taxi Booking System
Python + Tkinter + SQLite (standard library only)

Run with:  python main.py
"""
import hashlib
import hmac
import math
import os
import re
import sqlite3
import sys
import tkinter as tk
from contextlib import closing
from datetime import datetime
from tkinter import messagebox, simpledialog, ttk

APP_NAME = "Nepali Yatri"
DB_FILE = "taxi_booking.db"

# base fare, rate per km, minimum fare (all in Nepali Rupees)
VEHICLES = {
    "Mini Taxi": (80, 35, 150),
    "Standard Sedan": (120, 45, 200),
    "Comfort SUV": (180, 65, 300),
}

# rough lat/lon of some places around Kathmandu valley
LOCATIONS = {
    "Tribhuvan Airport": (27.6966, 85.3591),
    "Thamel": (27.7154, 85.3123),
    "Boudhanath Stupa": (27.7215, 85.3620),
    "Patan Durbar Square": (27.6728, 85.3250),
    "Swayambhunath": (27.7149, 85.2904),
    "Bhaktapur Durbar Square": (27.6722, 85.4298),
    "New Baneshwor": (27.6915, 85.3420),
    "Kalanki": (27.6934, 85.2813),
    "Koteshwor": (27.6786, 85.3495),
    "Budhanilkantha": (27.7784, 85.3640),
    "Lagankhel": (27.6667, 85.3222),
}

NIGHT_SURCHARGE = 1.20  # +20% between 10pm and 5am
FONT = "Segoe UI" if sys.platform.startswith("win") else "Helvetica"

NAVY = "#0F172A"
AMBER = "#F59E0B"
BG = "#F1F5F9"


# ---------------------------------------------------------------------------
# helper functions (no GUI in here so they are easy to test)
# ---------------------------------------------------------------------------
PBKDF2_ROUNDS = 600_000  # OWASP recommends 600,000+ for PBKDF2-HMAC-SHA256


def hash_password(password, salt=None, rounds=None):
    """Return 'rounds$salt$hash' using PBKDF2. A new random salt is made if none is given."""
    salt = salt or os.urandom(16).hex()
    rounds = rounds or PBKDF2_ROUNDS
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), rounds)
    return f"{rounds}${salt}${digest.hex()}"


def check_password(password, stored):
    rounds, salt, _ = stored.split("$")
    return hmac.compare_digest(hash_password(password, salt, int(rounds)), stored)


def estimate_distance(pickup, dropoff):
    """Straight line distance (haversine) x 1.3 to roughly match road distance."""
    lat1, lon1 = map(math.radians, LOCATIONS[pickup])
    lat2, lon2 = map(math.radians, LOCATIONS[dropoff])
    a = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    straight = 6371 * 2 * math.asin(math.sqrt(a))
    return round(straight * 1.3, 1)

 
def is_night(when):
    return when.hour >= 22 or when.hour < 5


def calculate_fare(vehicle, km, when=None):
    """base + km * rate, at least the minimum fare, rounded to nearest Rs 5."""
    base, rate, minimum = VEHICLES[vehicle]
    fare = max(minimum, base + km * rate)
    if when is not None and is_night(when):
        fare *= NIGHT_SURCHARGE
    return int(5 * round(fare / 5))


def money(amount):
    return f"Rs. {amount:,.0f}"


def valid_phone(phone):
    return re.fullmatch(r"\+?\d{7,15}", phone) is not None


def valid_username(name):
    return re.fullmatch(r"[A-Za-z0-9_]{3,20}", name) is not None


# ---------------------------------------------------------------------------
# database
# ---------------------------------------------------------------------------
class Database:
    def __init__(self, path=DB_FILE):
        self.path = path
        self.create_tables()
        self.seed()

    def _connect(self):
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row  # lets us use user["full_name"] instead of index numbers
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def _select(self, sql, args=()):
        with closing(self._connect()) as conn:
            return conn.execute(sql, args).fetchall()

    def _write(self, sql, args=()):
        """Run an insert/update. Returns (rows changed, last row id)."""
        with closing(self._connect()) as conn:
            with conn:  # commits on success
                cur = conn.execute(sql, args)
                return cur.rowcount, cur.lastrowid

    def create_tables(self):
        self._write("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                password TEXT NOT NULL,
                full_name TEXT NOT NULL,
                phone TEXT NOT NULL,
                role TEXT NOT NULL CHECK(role IN ('Customer', 'Driver', 'Admin')),
                plate TEXT,
                active INTEGER NOT NULL DEFAULT 1
            )""")
        self._write("""
            CREATE TABLE IF NOT EXISTS bookings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                customer_id INTEGER NOT NULL,
                driver_id INTEGER,
                pickup TEXT NOT NULL,
                dropoff TEXT NOT NULL,
                vehicle TEXT NOT NULL,
                distance_km REAL NOT NULL,
                fare INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'Pending'
                    CHECK(status IN ('Pending', 'Accepted', 'Completed', 'Cancelled')),
                rating INTEGER CHECK(rating BETWEEN 1 AND 5),
                created_at TEXT NOT NULL,
                FOREIGN KEY (customer_id) REFERENCES users(id),
                FOREIGN KEY (driver_id) REFERENCES users(id)
            )""")

    def seed(self):
        if self._select("SELECT 1 FROM users LIMIT 1"):
            return
        people = [
            ("admin", "admin123", "Sita Sharma", "9801000001", "Admin", None),
            ("driver1", "pass123", "Ram Bahadur Thapa", "9841000002", "Driver", "Ba 2 Ja 1234"),
            ("driver2", "pass123", "Bikash Gurung", "9851000003", "Driver", "Ba 5 Cha 5678"),
            ("customer1", "pass123", "Anita Karki", "9861000004", "Customer", None),
            ("customer2", "pass123", "Suresh Rai", "9808000005", "Customer", None),
        ]
        for username, pw, name, phone, role, plate in people:
            self._write(
                "INSERT INTO users (username, password, full_name, phone, role, plate) VALUES (?,?,?,?,?,?)",
                (username, hash_password(pw), name, phone, role, plate),
            )

        def uid(username):
            return self._select("SELECT id FROM users WHERE username = ?", (username,))[0][0]

        # customer, driver, pickup, dropoff, vehicle, status, rating
        samples = [
            ("customer1", "driver1", "Thamel", "Tribhuvan Airport", "Standard Sedan", "Completed", 5),
            ("customer2", "driver2", "New Baneshwor", "Patan Durbar Square", "Mini Taxi", "Completed", 4),
            ("customer2", "driver2", "Kalanki", "Thamel", "Mini Taxi", "Accepted", None),
            ("customer1", None, "Boudhanath Stupa", "Bhaktapur Durbar Square", "Comfort SUV", "Pending", None),
        ]
        now = datetime.now().strftime("%Y-%m-%d %H:%M")
        for cust, drv, pick, drop, veh, status, rating in samples:
            km = estimate_distance(pick, drop)
            self._write(
                """INSERT INTO bookings (customer_id, driver_id, pickup, dropoff, vehicle,
                       distance_km, fare, status, rating, created_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?)""",
                (uid(cust), uid(drv) if drv else None, pick, drop, veh, km,
                 calculate_fare(veh, km), status, rating, now),
            )

    # ----- accounts -----
    def login(self, username, password, role):
        """Returns (user_row, error_message). One of the two is None."""
        rows = self._select(
            "SELECT id, username, password, full_name, phone, role, plate, active FROM users WHERE username = ?",
            (username,),
        )
        if not rows or not check_password(password, rows[0][2]):
            return None, "Wrong username or password."
        user = rows[0]
        if user[5] != role:
            return None, f"This account is not a {role} account. Use the {user[5]} login instead."
        if not user[7]:
            return None, "This account has been disabled. Please contact the admin."
        return user, None

    def register(self, username, password, full_name, phone, role, plate=None):
        if role not in ("Customer", "Driver"):
            return False
        try:
            self._write(
                "INSERT INTO users (username, password, full_name, phone, role, plate) VALUES (?,?,?,?,?,?)",
                (username, hash_password(password), full_name, phone, role, plate),
            )
            return True
        except sqlite3.IntegrityError:
            return False

    def set_user_active(self, user_id, active):
        changed, _ = self._write(
            "UPDATE users SET active = ? WHERE id = ? AND role != 'Admin'", (1 if active else 0, user_id)
        )
        return changed > 0

    def get_all_users(self):
        return self._select("""
            SELECT u.id, u.username, u.full_name, u.phone, u.role, COALESCE(u.plate, '-'),
                   CASE u.active WHEN 1 THEN 'Active' ELSE 'Disabled' END,
                   COALESCE(ROUND(AVG(b.rating), 1), '-')
            FROM users u LEFT JOIN bookings b ON b.driver_id = u.id
            GROUP BY u.id ORDER BY u.role, u.id""")

    # ----- bookings -----
    def create_booking(self, customer_id, pickup, dropoff, vehicle):
        """Works out distance and fare itself, so the numbers can't be faked from the GUI."""
        km = estimate_distance(pickup, dropoff)
        now = datetime.now()
        fare = calculate_fare(vehicle, km, now)
        _, booking_id = self._write(
            """INSERT INTO bookings (customer_id, pickup, dropoff, vehicle, distance_km, fare, created_at)
               VALUES (?,?,?,?,?,?,?)""",
            (customer_id, pickup, dropoff, vehicle, km, fare, now.strftime("%Y-%m-%d %H:%M")),
        )
        return booking_id

    def customer_bookings(self, customer_id):
        return self._select("""
            SELECT b.id, b.pickup, b.dropoff, b.vehicle, b.distance_km, b.fare,
                   COALESCE(d.full_name, 'Not assigned'), b.status, COALESCE(b.rating, '-'), b.created_at
            FROM bookings b LEFT JOIN users d ON d.id = b.driver_id
            WHERE b.customer_id = ? ORDER BY b.id DESC""", (customer_id,))

    def cancel_booking(self, booking_id, customer_id):
        changed, _ = self._write(
            "UPDATE bookings SET status = 'Cancelled' WHERE id = ? AND customer_id = ? AND status = 'Pending'",
            (booking_id, customer_id),
        )
        return changed > 0

    def rate_booking(self, booking_id, customer_id, stars):
        if not 1 <= stars <= 5:
            return False
        changed, _ = self._write(
            """UPDATE bookings SET rating = ?
               WHERE id = ? AND customer_id = ? AND status = 'Completed' AND rating IS NULL""",
            (stars, booking_id, customer_id),
        )
        return changed > 0

    def pending_bookings(self):
        return self._select("""
            SELECT b.id, c.full_name, c.phone, b.pickup, b.dropoff, b.vehicle,
                   b.distance_km, b.fare, b.created_at
            FROM bookings b JOIN users c ON c.id = b.customer_id
            WHERE b.status = 'Pending' ORDER BY b.id""")

    def driver_bookings(self, driver_id):
        return self._select("""
            SELECT b.id, c.full_name, c.phone, b.pickup, b.dropoff, b.vehicle,
                   b.distance_km, b.fare, b.status, b.created_at
            FROM bookings b JOIN users c ON c.id = b.customer_id
            WHERE b.driver_id = ? ORDER BY b.id DESC""", (driver_id,))

    def accept_booking(self, booking_id, driver_id):
        """Returns (ok, message). A driver can only hold one active ride at a time."""
        busy = self._select(
            "SELECT 1 FROM bookings WHERE driver_id = ? AND status = 'Accepted'", (driver_id,)
        )
        if busy:
            return False, "Finish your current ride before accepting a new one."
        changed, _ = self._write(
            "UPDATE bookings SET driver_id = ?, status = 'Accepted' WHERE id = ? AND status = 'Pending'",
            (driver_id, booking_id),
        )
        if changed == 0:
            return False, "Someone else took this ride, or the customer cancelled it."
        return True, f"You are now assigned to booking #{booking_id}."

    def complete_booking(self, booking_id, driver_id):
        changed, _ = self._write(
            "UPDATE bookings SET status = 'Completed' WHERE id = ? AND driver_id = ? AND status = 'Accepted'",
            (booking_id, driver_id),
        )
        return changed > 0

    def driver_earnings(self, driver_id):
        return self._select(
            "SELECT COALESCE(SUM(fare), 0) FROM bookings WHERE driver_id = ? AND status = 'Completed'",
            (driver_id,),
        )[0][0]

    def all_bookings(self, status=None):
        sql = """
            SELECT b.id, c.full_name, COALESCE(d.full_name, 'Not assigned'), b.pickup, b.dropoff,
                   b.vehicle, b.distance_km, b.fare, b.status, b.created_at
            FROM bookings b
            JOIN users c ON c.id = b.customer_id
            LEFT JOIN users d ON d.id = b.driver_id"""
        args = ()
        if status and status != "All":
            sql += " WHERE b.status = ?"
            args = (status,)
        return self._select(sql + " ORDER BY b.id DESC", args)

    def admin_cancel_booking(self, booking_id):
        changed, _ = self._write(
            "UPDATE bookings SET status = 'Cancelled' WHERE id = ? AND status IN ('Pending', 'Accepted')",
            (booking_id,),
        )
        return changed > 0

    def stats(self):
        def one(sql):
            return self._select(sql)[0][0]
        return {
            "total": one("SELECT COUNT(*) FROM bookings"),
            "pending": one("SELECT COUNT(*) FROM bookings WHERE status = 'Pending'"),
            "completed": one("SELECT COUNT(*) FROM bookings WHERE status = 'Completed'"),
            "revenue": one("SELECT COALESCE(SUM(fare), 0) FROM bookings WHERE status = 'Completed'"),
            "drivers": one("SELECT COUNT(*) FROM users WHERE role = 'Driver' AND active = 1"),
        }


# ---------------------------------------------------------------------------
# GUI
# ---------------------------------------------------------------------------
def draw_taxi(canvas, x, y):
    """Draws a simple taxi with a shadow and a darker lower strip for a bit of depth."""
    canvas.create_oval(x + 20, y + 118, x + 330, y + 140, fill="#CBD5E1", outline="")        # shadow
    canvas.create_polygon(x + 80, y + 70, x + 110, y + 28, x + 240, y + 28, x + 275, y + 70,
                          fill="#FCD34D", outline="#B45309", width=2, smooth=False)            # cabin
    canvas.create_polygon(x + 92, y + 68, x + 116, y + 36, x + 160, y + 36, x + 160, y + 68,
                          fill="#BAE6FD", outline="#0369A1")                                    # window 1
    canvas.create_polygon(x + 170, y + 68, x + 170, y + 36, x + 235, y + 36, x + 260, y + 68,
                          fill="#BAE6FD", outline="#0369A1")                                    # window 2
    canvas.create_rectangle(x + 150, y + 14, x + 205, y + 28, fill="#111827", outline="")       # roof sign
    canvas.create_text(x + 177, y + 21, text="TAXI", fill=AMBER, font=(FONT, 8, "bold"))
    canvas.create_rectangle(x + 20, y + 68, x + 320, y + 122, fill="#FBBF24", outline="#B45309", width=2)
    canvas.create_rectangle(x + 20, y + 106, x + 320, y + 122, fill="#D97706", outline="")      # darker bottom
    canvas.create_rectangle(x + 20, y + 84, x + 320, y + 90, fill="#111827", outline="")        # stripe
    canvas.create_rectangle(x + 305, y + 76, x + 322, y + 90, fill="#FEF9C3", outline="#CA8A04")  # headlight
    for wx in (x + 80, x + 260):
        canvas.create_oval(wx - 26, y + 98, wx + 26, y + 150, fill="#111827", outline="")
        canvas.create_oval(wx - 12, y + 112, wx + 12, y + 136, fill="#9CA3AF", outline="#6B7280")


class App(tk.Tk):
    def __init__(self, db=None):
        super().__init__()
        self.title(f"{APP_NAME} - Taxi Booking System")
        self.geometry("1280x720")
        self.minsize(1100, 620)
        self.configure(bg=BG)

        self.db = db or Database()
        self.user = None
        self.refresh_job = None

        self.setup_styles()
        self.show_home()

    # ----- shared bits -----
    def setup_styles(self):
        s = ttk.Style(self)
        s.theme_use("clam")
        s.configure("TFrame", background=BG)
        s.configure("Card.TFrame", background="white", relief="solid", borderwidth=1)
        s.configure("Bar.TFrame", background=NAVY)
        s.configure("TLabel", background=BG, foreground=NAVY, font=(FONT, 10))
        s.configure("Card.TLabel", background="white", foreground=NAVY, font=(FONT, 10))
        s.configure("Muted.TLabel", background="white", foreground="#64748B", font=(FONT, 9))
        s.configure("Bar.TLabel", background=NAVY, foreground="white", font=(FONT, 15, "bold"))
        s.configure("BarSmall.TLabel", background=NAVY, foreground="#CBD5E1", font=(FONT, 10))
        s.configure("Heading.TLabel", background="white", foreground=NAVY, font=(FONT, 13, "bold"))
        s.configure("Big.TLabel", background="white", foreground="#B45309", font=(FONT, 20, "bold"))
        s.configure("Accent.TButton", font=(FONT, 10, "bold"), padding=8, background=AMBER, foreground=NAVY)
        s.map("Accent.TButton", background=[("active", "#FBBF24")])
        s.configure("Role.TButton", font=(FONT, 12, "bold"), padding=12)
        s.configure("TNotebook.Tab", font=(FONT, 10, "bold"), padding=[12, 6])
        s.configure("Treeview", font=(FONT, 9), rowheight=26)
        s.configure("Treeview.Heading", font=(FONT, 9, "bold"))

    def clear(self):
        if self.refresh_job:
            self.after_cancel(self.refresh_job)
            self.refresh_job = None
        for w in self.winfo_children():
            w.destroy()

    def top_bar(self):
        bar = ttk.Frame(self, style="Bar.TFrame", padding=(20, 12))
        bar.pack(fill="x")
        ttk.Label(bar, text=f"\U0001F695  {APP_NAME}", style="Bar.TLabel").pack(side="left")
        if self.user:
            right = ttk.Frame(bar, style="Bar.TFrame")
            right.pack(side="right")
            ttk.Label(right, text=f"{self.user['full_name']}  ({self.user['role']})",
                      style="BarSmall.TLabel").pack(side="left", padx=(0, 14))
            ttk.Button(right, text="Logout", command=self.logout).pack(side="left")

    def logout(self):
        self.user = None
        self.show_home()

    def make_table(self, parent, columns, widths):
        holder = ttk.Frame(parent, style="Card.TFrame")
        holder.pack(fill="both", expand=True)
        tree = ttk.Treeview(holder, columns=columns, show="headings", selectmode="browse")
        bar = ttk.Scrollbar(holder, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=bar.set)
        for col, w in zip(columns, widths):
            tree.heading(col, text=col)
            tree.column(col, width=w, anchor="w")
        tree.pack(side="left", fill="both", expand=True)
        bar.pack(side="right", fill="y")
        tree.tag_configure("Pending", foreground="#B45309")
        tree.tag_configure("Accepted", foreground="#1D4ED8")
        tree.tag_configure("Completed", foreground="#15803D")
        tree.tag_configure("Cancelled", foreground="#B91C1C")
        return tree

    @staticmethod
    def fill_table(tree, rows, money_col=None, status_col=None):
        tree.delete(*tree.get_children())
        for row in rows:
            values = list(row)
            if money_col is not None:
                values[money_col] = money(values[money_col])
            tag = (values[status_col],) if status_col is not None else ()
            tree.insert("", "end", values=values, tags=tag)

    @staticmethod
    def selected_id(tree, what):
        sel = tree.selection()
        if not sel:
            messagebox.showwarning("Nothing selected", f"Please select a {what} from the table first.")
            return None
        return tree.item(sel[0])["values"][0]

    # ----- home / login / register -----
    def show_home(self):
        self.clear()
        self.top_bar()

        wrap = ttk.Frame(self)
        wrap.pack(expand=True)

        canvas = tk.Canvas(wrap, width=360, height=170, bg=BG, highlightthickness=0)
        canvas.pack(pady=(10, 0))
        draw_taxi(canvas, 10, 10)

        ttk.Label(wrap, text="Namaste! Where are you going today?",
                  font=(FONT, 18, "bold")).pack(pady=(5, 2))
        ttk.Label(wrap, text="Choose how you want to sign in").pack(pady=(0, 18))

        row = ttk.Frame(wrap)
        row.pack()
        roles = [("\U0001F464  Customer Login", "Customer"),
                 ("\U0001F698  Driver Login", "Driver"),
                 ("\U0001F6E1  Admin Login", "Admin")]
        for text, role in roles:
            ttk.Button(row, text=text, style="Role.TButton",
                       command=lambda r=role: self.show_login(r)).pack(side="left", padx=8)

        ttk.Button(wrap, text="New here? Create an account", command=self.show_register).pack(pady=22)

    def show_login(self, role):
        self.clear()
        self.top_bar()

        card = ttk.Frame(self, style="Card.TFrame", padding=28)
        card.pack(expand=True)

        ttk.Label(card, text=f"{role} Login", style="Heading.TLabel").grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 14))

        user_var, pass_var = tk.StringVar(), tk.StringVar()
        ttk.Label(card, text="Username", style="Card.TLabel").grid(row=1, column=0, sticky="w", pady=6)
        user_entry = ttk.Entry(card, textvariable=user_var, width=30)
        user_entry.grid(row=1, column=1, padx=(10, 0))
        ttk.Label(card, text="Password", style="Card.TLabel").grid(row=2, column=0, sticky="w", pady=6)
        pass_entry = ttk.Entry(card, textvariable=pass_var, show="*", width=30)
        pass_entry.grid(row=2, column=1, padx=(10, 0))

        def submit(event=None):
            username, password = user_var.get().strip(), pass_var.get()
            if not username or not password:
                messagebox.showwarning("Missing details", "Please enter your username and password.")
                return
            user, error = self.db.login(username, password, role)
            if error:
                messagebox.showerror("Login failed", error)
                pass_var.set("")
                return
            self.user = user
            {"Customer": self.show_customer, "Driver": self.show_driver, "Admin": self.show_admin}[role]()

        ttk.Button(card, text="Sign In", style="Accent.TButton", command=submit).grid(
            row=3, column=0, columnspan=2, sticky="ew", pady=(16, 6))
        ttk.Button(card, text="Back", command=self.show_home).grid(row=4, column=0, columnspan=2, sticky="ew")

        demo = {"Customer": "customer1 / pass123", "Driver": "driver1 / pass123", "Admin": "admin / admin123"}
        ttk.Label(card, text=f"Demo account: {demo[role]}", style="Muted.TLabel").grid(
            row=5, column=0, columnspan=2, pady=(14, 0))

        user_entry.focus()
        self.bind("<Return>", submit)

    def show_register(self):
        self.clear()
        self.top_bar()
        self.unbind("<Return>")

        card = ttk.Frame(self, style="Card.TFrame", padding=28)
        card.pack(expand=True)
        ttk.Label(card, text="Create an Account", style="Heading.TLabel").grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 12))

        v = {k: tk.StringVar() for k in ("name", "phone", "username", "password", "plate")}
        role_var = tk.StringVar(value="Customer")

        fields = [("Full name", "name", ""), ("Phone number", "phone", ""), ("Username", "username", ""),
                  ("Password (min 6)", "password", "*")]
        for i, (label, key, mask) in enumerate(fields, start=1):
            ttk.Label(card, text=label, style="Card.TLabel").grid(row=i, column=0, sticky="w", pady=5)
            ttk.Entry(card, textvariable=v[key], show=mask, width=30).grid(row=i, column=1, padx=(10, 0))

        ttk.Label(card, text="I am a", style="Card.TLabel").grid(row=5, column=0, sticky="w", pady=5)
        ttk.Combobox(card, textvariable=role_var, values=["Customer", "Driver"],
                     state="readonly", width=27).grid(row=5, column=1, padx=(10, 0))

        ttk.Label(card, text="Vehicle plate (drivers)", style="Card.TLabel").grid(row=6, column=0, sticky="w", pady=5)
        plate_entry = ttk.Entry(card, textvariable=v["plate"], width=30, state="disabled")
        plate_entry.grid(row=6, column=1, padx=(10, 0))
        role_var.trace_add("write", lambda *a: plate_entry.config(
            state="normal" if role_var.get() == "Driver" else "disabled"))

        def submit():
            name, phone = v["name"].get().strip(), v["phone"].get().strip()
            username, password = v["username"].get().strip(), v["password"].get()
            role, plate = role_var.get(), v["plate"].get().strip()
            if not all([name, phone, username, password]):
                messagebox.showwarning("Missing details", "Please fill in all the fields.")
            elif not valid_phone(phone):
                messagebox.showwarning("Phone number", "Enter a valid phone number (digits only, 7-15 digits).")
            elif not valid_username(username):
                messagebox.showwarning("Username", "Username must be 3-20 letters, numbers or underscores.")
            elif len(password) < 6:
                messagebox.showwarning("Password", "Password must be at least 6 characters.")
            elif role == "Driver" and not plate:
                messagebox.showwarning("Vehicle plate", "Drivers must enter their vehicle plate number.")
            elif self.db.register(username, password, name, phone, role, plate or None):
                messagebox.showinfo("Welcome", f"Account created. You can now log in as a {role}.")
                self.show_login(role)
            else:
                messagebox.showerror("Username taken", "That username already exists. Try another one.")

        ttk.Button(card, text="Register", style="Accent.TButton", command=submit).grid(
            row=7, column=0, columnspan=2, sticky="ew", pady=(16, 6))
        ttk.Button(card, text="Back", command=self.show_home).grid(row=8, column=0, columnspan=2, sticky="ew")

    # ----- customer -----
    def show_customer(self):
        self.clear()
        self.top_bar()
        self.unbind("<Return>")

        main = ttk.Frame(self, padding=18)
        main.pack(fill="both", expand=True)

        left = ttk.Frame(main, style="Card.TFrame", padding=18)
        left.pack(side="left", fill="y", padx=(0, 14))
        ttk.Label(left, text="Book a ride", style="Heading.TLabel").grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 12))

        names = list(LOCATIONS)
        pickup, dropoff = tk.StringVar(value=names[1]), tk.StringVar(value=names[0])
        vehicle = tk.StringVar(value="Standard Sedan")
        distance_text, fare_text, note_text = tk.StringVar(), tk.StringVar(), tk.StringVar()

        ttk.Label(left, text="Pickup", style="Card.TLabel").grid(row=1, column=0, sticky="w", pady=6)
        ttk.Combobox(left, textvariable=pickup, values=names, state="readonly", width=24).grid(row=1, column=1, padx=(8, 0))
        ttk.Label(left, text="Drop-off", style="Card.TLabel").grid(row=2, column=0, sticky="w", pady=6)
        ttk.Combobox(left, textvariable=dropoff, values=names, state="readonly", width=24).grid(row=2, column=1, padx=(8, 0))
        ttk.Label(left, text="Vehicle", style="Card.TLabel").grid(row=3, column=0, sticky="nw", pady=6)

        vbox = ttk.Frame(left, style="Card.TFrame")
        vbox.grid(row=3, column=1, sticky="w", padx=(8, 0))
        for name, (base, rate, _) in VEHICLES.items():
            ttk.Radiobutton(vbox, text=f"{name}  (Rs {rate}/km)", variable=vehicle, value=name).pack(anchor="w", pady=2)

        ttk.Separator(left).grid(row=4, column=0, columnspan=2, sticky="ew", pady=14)
        ttk.Label(left, text="Distance", style="Card.TLabel").grid(row=5, column=0, sticky="w")
        ttk.Label(left, textvariable=distance_text, style="Card.TLabel").grid(row=5, column=1, sticky="e")
        ttk.Label(left, text="Estimated fare", style="Card.TLabel").grid(row=6, column=0, sticky="w", pady=(8, 0))
        ttk.Label(left, textvariable=fare_text, style="Big.TLabel").grid(row=6, column=1, sticky="e", pady=(8, 0))
        ttk.Label(left, textvariable=note_text, style="Muted.TLabel").grid(row=7, column=0, columnspan=2, sticky="w")

        def update_preview(*args):
            if pickup.get() == dropoff.get():
                distance_text.set("-")
                fare_text.set("-")
                note_text.set("Pickup and drop-off must be different.")
                return
            km = estimate_distance(pickup.get(), dropoff.get())
            distance_text.set(f"{km} km")
            fare_text.set(money(calculate_fare(vehicle.get(), km, datetime.now())))
            note_text.set("Night rate (+20%) applies." if is_night(datetime.now()) else "Fare may change slightly at pickup.")

        for var in (pickup, dropoff, vehicle):
            var.trace_add("write", update_preview)
        update_preview()

        def book():
            if pickup.get() == dropoff.get():
                messagebox.showwarning("Check route", "Pickup and drop-off cannot be the same place.")
                return
            booking_id = self.db.create_booking(self.user["id"], pickup.get(), dropoff.get(), vehicle.get())
            messagebox.showinfo("Ride requested", f"Booking #{booking_id} created.\nEstimated fare: {fare_text.get()}\n"
                                "A driver will accept it shortly.")
            refresh()

        ttk.Button(left, text="Book Taxi", style="Accent.TButton", command=book).grid(
            row=8, column=0, columnspan=2, sticky="ew", pady=(16, 0))

        right = ttk.Frame(main, style="Card.TFrame", padding=18)
        right.pack(side="right", fill="both", expand=True)
        head = ttk.Frame(right, style="Card.TFrame")
        head.pack(fill="x", pady=(0, 10))
        ttk.Label(head, text="My rides", style="Heading.TLabel").pack(side="left")

        cols = ("ID", "Pickup", "Drop-off", "Vehicle", "km", "Fare", "Driver", "Status", "Rating", "Booked at")
        tree = self.make_table(right, cols, [30, 112, 112, 100, 40, 62, 100, 74, 48, 115])

        def refresh():
            self.fill_table(tree, self.db.customer_bookings(self.user["id"]), money_col=5, status_col=7)

        def cancel():
            bid = self.selected_id(tree, "ride")
            if bid is None:
                return
            if self.db.cancel_booking(bid, self.user["id"]):
                messagebox.showinfo("Cancelled", f"Booking #{bid} cancelled.")
            else:
                messagebox.showerror("Cannot cancel", "Only rides that are still Pending can be cancelled.")
            refresh()

        def rate():
            bid = self.selected_id(tree, "completed ride")
            if bid is None:
                return
            stars = simpledialog.askinteger("Rate your driver", "Rating from 1 (bad) to 5 (great):",
                                            minvalue=1, maxvalue=5, parent=self)
            if stars is None:
                return
            if self.db.rate_booking(bid, self.user["id"], stars):
                messagebox.showinfo("Thank you", "Your rating was saved.")
            else:
                messagebox.showerror("Cannot rate", "You can only rate a completed ride once.")
            refresh()

        ttk.Button(head, text="Rate ride", command=rate).pack(side="right", padx=(6, 0))
        ttk.Button(head, text="Cancel ride", command=cancel).pack(side="right", padx=(6, 0))
        ttk.Button(head, text="Refresh", command=refresh).pack(side="right")
        refresh()

    # ----- driver -----
    def show_driver(self):
        self.clear()
        self.top_bar()
        self.unbind("<Return>")

        main = ttk.Frame(self, padding=18)
        main.pack(fill="both", expand=True)

        info = ttk.Frame(main, style="Card.TFrame", padding=12)
        info.pack(fill="x", pady=(0, 12))
        ttk.Label(info, text=f"Vehicle: {self.user['plate'] or '-'}", style="Card.TLabel").pack(side="left")
        earnings_text = tk.StringVar()
        ttk.Label(info, textvariable=earnings_text, style="Heading.TLabel").pack(side="right")

        top = ttk.Frame(main, style="Card.TFrame", padding=14)
        top.pack(fill="both", expand=True, pady=(0, 12))
        head1 = ttk.Frame(top, style="Card.TFrame")
        head1.pack(fill="x", pady=(0, 8))
        ttk.Label(head1, text="Ride requests (updates every 10 seconds)", style="Heading.TLabel").pack(side="left")
        avail = self.make_table(
            top, ("ID", "Customer", "Phone", "Pickup", "Drop-off", "Vehicle", "km", "Fare", "Requested"),
            [35, 120, 90, 130, 130, 100, 45, 75, 110])

        bottom = ttk.Frame(main, style="Card.TFrame", padding=14)
        bottom.pack(fill="both", expand=True)
        head2 = ttk.Frame(bottom, style="Card.TFrame")
        head2.pack(fill="x", pady=(0, 8))
        ttk.Label(head2, text="My trips", style="Heading.TLabel").pack(side="left")
        mine = self.make_table(
            bottom, ("ID", "Customer", "Phone", "Pickup", "Drop-off", "Vehicle", "km", "Fare", "Status", "Date"),
            [35, 120, 90, 125, 125, 100, 45, 75, 80, 110])

        def refresh():
            self.fill_table(avail, self.db.pending_bookings(), money_col=7)
            self.fill_table(mine, self.db.driver_bookings(self.user["id"]), money_col=7, status_col=8)
            earnings_text.set(f"Earnings: {money(self.db.driver_earnings(self.user['id']))}")

        def auto_refresh():
            refresh()
            self.refresh_job = self.after(10000, auto_refresh)

        def accept():
            bid = self.selected_id(avail, "ride request")
            if bid is None:
                return
            ok, msg = self.db.accept_booking(bid, self.user["id"])
            (messagebox.showinfo if ok else messagebox.showerror)("Accept ride" if ok else "Cannot accept", msg)
            refresh()

        def complete():
            bid = self.selected_id(mine, "trip")
            if bid is None:
                return
            if self.db.complete_booking(bid, self.user["id"]):
                messagebox.showinfo("Trip finished", f"Booking #{bid} marked as completed.")
            else:
                messagebox.showwarning("Cannot complete", "Only an Accepted trip can be completed.")
            refresh()

        ttk.Button(head1, text="Accept selected", style="Accent.TButton", command=accept).pack(side="right", padx=(6, 0))
        ttk.Button(head1, text="Refresh", command=refresh).pack(side="right")
        ttk.Button(head2, text="Mark completed", style="Accent.TButton", command=complete).pack(side="right")
        auto_refresh()

    # ----- admin -----
    def show_admin(self):
        self.clear()
        self.top_bar()
        self.unbind("<Return>")

        main = ttk.Frame(self, padding=18)
        main.pack(fill="both", expand=True)

        kpi_row = ttk.Frame(main)
        kpi_row.pack(fill="x", pady=(0, 12))
        kpi_vars = {}
        for i, (key, label) in enumerate([("total", "Total bookings"), ("pending", "Pending"),
                                          ("completed", "Completed"), ("revenue", "Revenue"),
                                          ("drivers", "Active drivers")]):
            card = ttk.Frame(kpi_row, style="Card.TFrame", padding=12)
            card.pack(side="left", fill="x", expand=True, padx=(0 if i == 0 else 8, 0))
            ttk.Label(card, text=label, style="Muted.TLabel").pack(anchor="w")
            kpi_vars[key] = tk.StringVar()
            ttk.Label(card, textvariable=kpi_vars[key], style="Big.TLabel").pack(anchor="w")

        nb = ttk.Notebook(main)
        nb.pack(fill="both", expand=True)
        b_tab = ttk.Frame(nb, style="Card.TFrame", padding=12)
        u_tab = ttk.Frame(nb, style="Card.TFrame", padding=12)
        nb.add(b_tab, text="  Bookings  ")
        nb.add(u_tab, text="  Users  ")

        b_head = ttk.Frame(b_tab, style="Card.TFrame")
        b_head.pack(fill="x", pady=(0, 8))
        ttk.Label(b_head, text="Show:", style="Card.TLabel").pack(side="left")
        status_var = tk.StringVar(value="All")
        ttk.Combobox(b_head, textvariable=status_var, state="readonly", width=12,
                     values=["All", "Pending", "Accepted", "Completed", "Cancelled"]).pack(side="left", padx=6)
        b_tree = self.make_table(
            b_tab, ("ID", "Customer", "Driver", "Pickup", "Drop-off", "Vehicle", "km", "Fare", "Status", "Created"),
            [35, 110, 110, 120, 120, 100, 45, 75, 80, 110])

        u_head = ttk.Frame(u_tab, style="Card.TFrame")
        u_head.pack(fill="x", pady=(0, 8))
        u_tree = self.make_table(
            u_tab, ("ID", "Username", "Full name", "Phone", "Role", "Plate", "Status", "Avg rating"),
            [40, 110, 160, 100, 80, 110, 80, 80])

        def refresh():
            s = self.db.stats()
            for key, var in kpi_vars.items():
                var.set(money(s[key]) if key == "revenue" else str(s[key]))
            self.fill_table(b_tree, self.db.all_bookings(status_var.get()), money_col=7, status_col=8)
            self.fill_table(u_tree, self.db.get_all_users())

        def cancel_booking():
            bid = self.selected_id(b_tree, "booking")
            if bid is None:
                return
            if self.db.admin_cancel_booking(bid):
                messagebox.showinfo("Cancelled", f"Booking #{bid} cancelled.")
            else:
                messagebox.showwarning("Cannot cancel", "Only Pending or Accepted bookings can be cancelled.")
            refresh()

        def toggle_user(active):
            uid = self.selected_id(u_tree, "user")
            if uid is None:
                return
            if self.db.set_user_active(uid, active):
                refresh()
            else:
                messagebox.showwarning("Not allowed", "Admin accounts cannot be changed here.")

        status_var.trace_add("write", lambda *a: refresh())
        ttk.Button(b_head, text="Cancel selected booking", command=cancel_booking).pack(side="right")
        ttk.Button(u_head, text="Disable selected", command=lambda: toggle_user(False)).pack(side="left")
        ttk.Button(u_head, text="Enable selected", command=lambda: toggle_user(True)).pack(side="left", padx=6)
        refresh()


if __name__ == "__main__":
    App().mainloop()
