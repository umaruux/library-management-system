import os
import sqlite3
from datetime import datetime
from functools import wraps

from flask import (
    Flask, flash, g, redirect, render_template, request, session, url_for, abort
)
from werkzeug.security import check_password_hash, generate_password_hash

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "app.db")

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "change-this-secret-key")
app.config["DATABASE"] = DB_PATH


# ---------------------- DB helpers ----------------------

def get_db():
    if "db" not in g:
        conn = sqlite3.connect(app.config["DATABASE"])
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        g.db = conn
    return g.db


@app.teardown_appcontext
def close_db(_exc):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    db = get_db()
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'user' CHECK(role IN ('admin','user')),
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS categories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE,
            description TEXT NOT NULL DEFAULT ''
        );

        CREATE TABLE IF NOT EXISTS books (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            author TEXT NOT NULL,
            category_id INTEGER,
            isbn TEXT UNIQUE,
            total_copies INTEGER NOT NULL DEFAULT 1 CHECK(total_copies >= 0),
            available_copies INTEGER NOT NULL DEFAULT 1 CHECK(available_copies >= 0),
            created_at TEXT NOT NULL,
            FOREIGN KEY(category_id) REFERENCES categories(id) ON DELETE SET NULL
        );

        CREATE TABLE IF NOT EXISTS loans (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            book_id INTEGER NOT NULL,
            issue_date TEXT NOT NULL,
            due_date TEXT NOT NULL,
            return_date TEXT,
            status TEXT NOT NULL DEFAULT 'issued' CHECK(status IN ('issued','returned')),
            notes TEXT NOT NULL DEFAULT '',
            FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE,
            FOREIGN KEY(book_id) REFERENCES books(id) ON DELETE CASCADE
        );

        CREATE INDEX IF NOT EXISTS idx_loans_user ON loans(user_id);
        CREATE INDEX IF NOT EXISTS idx_loans_book ON loans(book_id);
        CREATE INDEX IF NOT EXISTS idx_loans_status ON loans(status);
        """
    )
    # seed admin
    admin = db.execute("SELECT id FROM users WHERE email = ?", ("admin@library.com",)).fetchone()
    if not admin:
        db.execute(
            "INSERT INTO users (name, email, password_hash, role, created_at) VALUES (?,?,?,?,?)",
            (
                "Admin",
                "admin@library.com",
                generate_password_hash("admin123"),
                "admin",
                datetime.utcnow().isoformat(timespec="seconds"),
            ),
        )
    # seed demo user
    user = db.execute("SELECT id FROM users WHERE email = ?", ("user@library.com",)).fetchone()
    if not user:
        db.execute(
            "INSERT INTO users (name, email, password_hash, role, created_at) VALUES (?,?,?,?,?)",
            (
                "Demo User",
                "user@library.com",
                generate_password_hash("user123"),
                "user",
                datetime.utcnow().isoformat(timespec="seconds"),
            ),
        )
    # seed categories/books if empty
    cat_count = db.execute("SELECT COUNT(*) AS c FROM categories").fetchone()["c"]
    if cat_count == 0:
        cats = [
            ("Computer Science", "Programming, databases, AI"),
            ("Mathematics", "Math and statistics"),
            ("Literature", "Novels and classics"),
        ]
        for name, desc in cats:
            db.execute("INSERT INTO categories (name, description) VALUES (?,?)", (name, desc))
        db.commit()
        cs = db.execute("SELECT id FROM categories WHERE name='Computer Science'").fetchone()["id"]
        lit = db.execute("SELECT id FROM categories WHERE name='Literature'").fetchone()["id"]
        now = datetime.utcnow().isoformat(timespec="seconds")
        books = [
            ("Database System Concepts", "Silberschatz", cs, "9780078022159", 3, 3, now),
            ("Clean Code", "Robert C. Martin", cs, "9780132350884", 2, 2, now),
            ("Introduction to Algorithms", "Cormen et al.", cs, "9780262033848", 2, 2, now),
            ("The Pragmatic Programmer", "Hunt & Thomas", cs, "9780201616224", 1, 1, now),
            ("1984", "George Orwell", lit, "9780451524935", 2, 2, now),
        ]
        for b in books:
            db.execute(
                """INSERT INTO books (title,author,category_id,isbn,total_copies,available_copies,created_at)
                   VALUES (?,?,?,?,?,?,?)""",
                b,
            )
    db.commit()


def query(sql, args=(), one=False):
    cur = get_db().execute(sql, args)
    rows = cur.fetchall()
    cur.close()
    return (rows[0] if rows else None) if one else rows


def execute(sql, args=()):
    db = get_db()
    cur = db.execute(sql, args)
    db.commit()
    return cur


# ---------------------- auth helpers ----------------------

def current_user():
    uid = session.get("user_id")
    if not uid:
        return None
    return query("SELECT id, name, email, role FROM users WHERE id = ?", (uid,), one=True)


@app.context_processor
def inject_user():
    return {"me": current_user()}


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not current_user():
            flash("Please log in to continue.", "warning")
            return redirect(url_for("login", next=request.path))
        return view(*args, **kwargs)
    return wrapped


def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        me = current_user()
        if not me:
            flash("Please log in to continue.", "warning")
            return redirect(url_for("login", next=request.path))
        if me["role"] != "admin":
            abort(403)
        return view(*args, **kwargs)
    return wrapped


# ---------------------- auth routes ----------------------

@app.route("/")
def index():
    if current_user():
        return redirect(url_for("dashboard"))
    stats = {
        "books": query("SELECT COUNT(*) c FROM books", one=True)["c"],
        "users": query("SELECT COUNT(*) c FROM users", one=True)["c"],
        "loans": query("SELECT COUNT(*) c FROM loans WHERE status='issued'", one=True)["c"],
    }
    return render_template("index.html", stats=stats)


@app.route("/register", methods=["GET", "POST"])
def register():
    if current_user():
        return redirect(url_for("dashboard"))
    if request.method == "POST":
        name = (request.form.get("name") or "").strip()
        email = (request.form.get("email") or "").strip().lower()
        password = request.form.get("password") or ""
        if not name or not email or len(password) < 6:
            flash("Name, valid email, and password (min 6 chars) are required.", "danger")
        elif query("SELECT id FROM users WHERE email = ?", (email,), one=True):
            flash("Email is already registered.", "danger")
        else:
            execute(
                "INSERT INTO users (name,email,password_hash,role,created_at) VALUES (?,?,?,?,?)",
                (name, email, generate_password_hash(password), "user", datetime.utcnow().isoformat(timespec="seconds")),
            )
            flash("Account created. Please log in.", "success")
            return redirect(url_for("login"))
    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if current_user():
        return redirect(url_for("dashboard"))
    if request.method == "POST":
        email = (request.form.get("email") or "").strip().lower()
        password = request.form.get("password") or ""
        user = query("SELECT * FROM users WHERE email = ?", (email,), one=True)
        if not user or not check_password_hash(user["password_hash"], password):
            flash("Invalid email or password.", "danger")
        else:
            session.clear()
            session["user_id"] = user["id"]
            flash(f"Welcome, {user['name']}!", "success")
            nxt = request.args.get("next")
            return redirect(nxt or url_for("dashboard"))
    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    flash("Logged out.", "info")
    return redirect(url_for("index"))


# ---------------------- dashboard ----------------------

@app.route("/dashboard")
@login_required
def dashboard():
    me = current_user()
    if me["role"] == "admin":
        stats = {
            "books": query("SELECT COUNT(*) c FROM books", one=True)["c"],
            "members": query("SELECT COUNT(*) c FROM users WHERE role='user'", one=True)["c"],
            "issued": query("SELECT COUNT(*) c FROM loans WHERE status='issued'", one=True)["c"],
            "overdue": query(
                "SELECT COUNT(*) c FROM loans WHERE status='issued' AND due_date < ?",
                (datetime.utcnow().date().isoformat(),),
                one=True,
            )["c"],
        }
        recent_loans = query(
            """
            SELECT l.*, u.name AS user_name, b.title AS book_title
            FROM loans l
            JOIN users u ON u.id = l.user_id
            JOIN books b ON b.id = l.book_id
            ORDER BY l.id DESC LIMIT 8
            """
        )
        return render_template("dashboard_admin.html", stats=stats, recent_loans=recent_loans)
    else:
        my_issued = query(
            """
            SELECT l.*, b.title AS book_title, b.author AS book_author
            FROM loans l JOIN books b ON b.id = l.book_id
            WHERE l.user_id = ? AND l.status='issued'
            ORDER BY l.due_date ASC
            """,
            (me["id"],),
        )
        my_history = query(
            """
            SELECT l.*, b.title AS book_title, b.author AS book_author
            FROM loans l JOIN books b ON b.id = l.book_id
            WHERE l.user_id = ? AND l.status='returned'
            ORDER BY l.return_date DESC LIMIT 10
            """,
            (me["id"],),
        )
        return render_template("dashboard_user.html", my_issued=my_issued, my_history=my_history)


# ---------------------- books (admin manage, all view) ----------------------

@app.route("/books")
@login_required
def books():
    q = (request.args.get("q") or "").strip()
    category_id = request.args.get("category") or ""
    sql = """
        SELECT b.*, c.name AS category_name
        FROM books b LEFT JOIN categories c ON c.id = b.category_id
        WHERE 1=1
    """
    args = []
    if q:
        sql += " AND (b.title LIKE ? OR b.author LIKE ? OR b.isbn LIKE ?)"
        like = f"%{q}%"
        args.extend([like, like, like])
    if category_id:
        sql += " AND b.category_id = ?"
        args.append(category_id)
    sql += " ORDER BY b.title"
    rows = query(sql, args)
    categories = query("SELECT * FROM categories ORDER BY name")
    return render_template("books.html", books=rows, categories=categories, q=q, category_id=category_id)


@app.route("/books/new", methods=["GET", "POST"])
@admin_required
def book_new():
    categories = query("SELECT * FROM categories ORDER BY name")
    if request.method == "POST":
        title = (request.form.get("title") or "").strip()
        author = (request.form.get("author") or "").strip()
        category_id = request.form.get("category_id") or None
        isbn = (request.form.get("isbn") or "").strip() or None
        try:
            total = max(0, int(request.form.get("total_copies") or 1))
        except ValueError:
            total = 1
        if not title or not author:
            flash("Title and author are required.", "danger")
        else:
            try:
                execute(
                    """INSERT INTO books (title,author,category_id,isbn,total_copies,available_copies,created_at)
                       VALUES (?,?,?,?,?,?,?)""",
                    (title, author, category_id, isbn, total, total, datetime.utcnow().isoformat(timespec="seconds")),
                )
                flash("Book added.", "success")
                return redirect(url_for("books"))
            except sqlite3.IntegrityError as e:
                flash(f"Could not add book: {e}", "danger")
    return render_template("book_form.html", book=None, categories=categories)


@app.route("/books/<int:book_id>/edit", methods=["GET", "POST"])
@admin_required
def book_edit(book_id):
    book = query("SELECT * FROM books WHERE id = ?", (book_id,), one=True)
    if not book:
        abort(404)
    categories = query("SELECT * FROM categories ORDER BY name")
    if request.method == "POST":
        title = (request.form.get("title") or "").strip()
        author = (request.form.get("author") or "").strip()
        category_id = request.form.get("category_id") or None
        isbn = (request.form.get("isbn") or "").strip() or None
        try:
            total = max(0, int(request.form.get("total_copies") or book["total_copies"]))
        except ValueError:
            total = book["total_copies"]
        issued_count = query("SELECT COUNT(*) c FROM loans WHERE book_id=? AND status='issued'", (book_id,), one=True)["c"]
        if total < issued_count:
            flash(f"Total copies cannot be less than currently issued ({issued_count}).", "danger")
        elif not title or not author:
            flash("Title and author are required.", "danger")
        else:
            available = total - issued_count
            try:
                execute(
                    """UPDATE books SET title=?,author=?,category_id=?,isbn=?,total_copies=?,available_copies=? WHERE id=?""",
                    (title, author, category_id, isbn, total, available, book_id),
                )
                flash("Book updated.", "success")
                return redirect(url_for("books"))
            except sqlite3.IntegrityError as e:
                flash(f"Could not update book: {e}", "danger")
    return render_template("book_form.html", book=book, categories=categories)


@app.route("/books/<int:book_id>/delete", methods=["POST"])
@admin_required
def book_delete(book_id):
    issued = query("SELECT COUNT(*) c FROM loans WHERE book_id=? AND status='issued'", (book_id,), one=True)["c"]
    if issued:
        flash("Cannot delete a book that has issued copies.", "danger")
    else:
        execute("DELETE FROM books WHERE id=?", (book_id,))
        flash("Book deleted.", "success")
    return redirect(url_for("books"))


# ---------------------- categories (admin) ----------------------

@app.route("/categories", methods=["GET", "POST"])
@admin_required
def categories():
    if request.method == "POST":
        name = (request.form.get("name") or "").strip()
        desc = (request.form.get("description") or "").strip()
        if not name:
            flash("Category name is required.", "danger")
        else:
            try:
                execute("INSERT INTO categories (name, description) VALUES (?,?)", (name, desc))
                flash("Category added.", "success")
            except sqlite3.IntegrityError:
                flash("Category already exists.", "danger")
        return redirect(url_for("categories"))
    rows = query("SELECT c.*, (SELECT COUNT(*) FROM books b WHERE b.category_id=c.id) AS book_count FROM categories c ORDER BY c.name")
    return render_template("categories.html", categories=rows)


@app.route("/categories/<int:cat_id>/delete", methods=["POST"])
@admin_required
def category_delete(cat_id):
    execute("DELETE FROM categories WHERE id=?", (cat_id,))
    flash("Category deleted.", "success")
    return redirect(url_for("categories"))


# ---------------------- loans / issue-return ----------------------

@app.route("/loans")
@login_required
def loans():
    me = current_user()
    status = request.args.get("status") or ""
    sql = """
        SELECT l.*, u.name AS user_name, u.email AS user_email, b.title AS book_title, b.author AS book_author
        FROM loans l
        JOIN users u ON u.id = l.user_id
        JOIN books b ON b.id = l.book_id
        WHERE 1=1
    """
    args = []
    if me["role"] != "admin":
        sql += " AND l.user_id = ?"
        args.append(me["id"])
    if status in ("issued", "returned"):
        sql += " AND l.status = ?"
        args.append(status)
    sql += " ORDER BY l.id DESC"
    rows = query(sql, args)
    return render_template("loans.html", loans=rows, status=status)


@app.route("/loans/issue", methods=["GET", "POST"])
@admin_required
def loan_issue():
    users = query("SELECT id, name, email FROM users WHERE role='user' ORDER BY name")
    books = query("SELECT id, title, author, available_copies FROM books WHERE available_copies > 0 ORDER BY title")
    if request.method == "POST":
        user_id = request.form.get("user_id")
        book_id = request.form.get("book_id")
        due_date = request.form.get("due_date")
        notes = (request.form.get("notes") or "").strip()
        if not user_id or not book_id or not due_date:
            flash("User, book, and due date are required.", "danger")
            return render_template("loan_issue.html", users=users, books=books)
        book = query("SELECT * FROM books WHERE id=?", (book_id,), one=True)
        if not book or book["available_copies"] <= 0:
            flash("Selected book is not available.", "danger")
            return render_template("loan_issue.html", users=users, books=books)
        execute(
            """INSERT INTO loans (user_id, book_id, issue_date, due_date, status, notes)
               VALUES (?,?,?,?, 'issued', ?)""",
            (user_id, book_id, datetime.utcnow().date().isoformat(), due_date, notes),
        )
        execute("UPDATE books SET available_copies = available_copies - 1 WHERE id=?", (book_id,))
        flash("Book issued successfully.", "success")
        return redirect(url_for("loans"))
    # default due date +14 days
    from datetime import timedelta
    default_due = (datetime.utcnow().date() + timedelta(days=14)).isoformat()
    return render_template("loan_issue.html", users=users, books=books, default_due=default_due)


@app.route("/loans/<int:loan_id>/return", methods=["POST"])
@admin_required
def loan_return(loan_id):
    loan = query("SELECT * FROM loans WHERE id=?", (loan_id,), one=True)
    if not loan:
        abort(404)
    if loan["status"] == "returned":
        flash("Loan already returned.", "info")
    else:
        execute(
            "UPDATE loans SET status='returned', return_date=? WHERE id=?",
            (datetime.utcnow().date().isoformat(), loan_id),
        )
        execute("UPDATE books SET available_copies = available_copies + 1 WHERE id=?", (loan["book_id"],))
        flash("Book marked as returned.", "success")
    return redirect(url_for("loans"))


# ---------------------- members (admin) ----------------------

@app.route("/members")
@admin_required
def members():
    rows = query(
        """
        SELECT u.id, u.name, u.email, u.role, u.created_at,
               (SELECT COUNT(*) FROM loans l WHERE l.user_id=u.id AND l.status='issued') AS issued_count
        FROM users u ORDER BY u.created_at DESC
        """
    )
    return render_template("members.html", members=rows)


# ---------------------- errors & init ----------------------

@app.errorhandler(403)
def forbidden(_e):
    return render_template("error.html", code=403, message="You don't have permission to access this page."), 403


@app.errorhandler(404)
def not_found(_e):
    return render_template("error.html", code=404, message="Page not found."), 404


@app.cli.command("init-db")
def init_db_command():
    init_db()
    print("Database initialized.")


# init on startup (safe for simple deployment)
with app.app_context():
    init_db()


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=os.environ.get("FLASK_DEBUG") == "1")
