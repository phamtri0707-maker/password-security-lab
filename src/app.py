"""Route của module xác thực V2: đọc form -> kiểm tra -> gọi hàm -> trả trang."""

import secrets
import sqlite3
import sys
import time
from pathlib import Path

from flask import Flask, abort, flash, make_response, redirect, render_template, request, session, url_for

# Cho phép cả python src/app.py và python -m src.app dùng cùng một bộ module.
if not __package__:
    project_root = Path(__file__).resolve().parent.parent
    sys.path.insert(0, str(project_root))

from src import config, database, init_db, security
from src.https_server import LocalHTTPSContext, LocalHTTPSRequestHandler, run_https


app = Flask(__name__)
DB_PATH = config.DB_PATH
PASSWORD_HASHER = security.PASSWORD_HASHER
PEPPER = config.required_environment("PASSWORD_PEPPER")
app.secret_key = config.required_environment("FLASK_SECRET_KEY")
app.config.update(
    SESSION_COOKIE_NAME="secure_login_v2",
    SESSION_COOKIE_SECURE=True,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    PERMANENT_SESSION_LIFETIME=1800,
    MAX_CONTENT_LENGTH=config.MAX_REQUEST_BYTES,
)

# Username không tồn tại vẫn phải qua một phép verify với cùng cost Argon2id.
DUMMY_HASH = security.hash_password(secrets.token_urlsafe(32), PEPPER)
LOGIN_ERROR = "Username hoặc password không đúng."
LIMIT_ERROR = "Có quá nhiều lần thử. Vui lòng thử lại sau."

EVENT_LABELS = {
    "register_success": "Đăng ký tài khoản",
    "login_success": "Đăng nhập thành công",
    "login_failure": "Đăng nhập thất bại",
    "login_limited": "Giới hạn lượt xác thực",
    "password_change_success": "Đổi mật khẩu thành công",
    "password_change_failure": "Đổi mật khẩu thất bại",
    "logout": "Đăng xuất",
}
app.jinja_env.globals["event_labels"] = EVENT_LABELS


def current_time():
    """Một mốc giây Unix từ server; test có thể thay mốc này mà không cần chờ."""
    return int(time.time())


def reset_session():
    """Xóa xác thực cũ và tạo token mới cho form tiếp theo."""
    session.clear()
    session["csrf_token"] = security.new_csrf_token()


def get_current_user():
    """Chỉ tin cookie có chữ ký và phiên bản khớp tài khoản hiện tại trong DB."""
    user_id = session.get("user_id")
    if user_id is None:
        return None
    user = database.get_user_by_id(DB_PATH, user_id)
    if user is None:
        reset_session()
        return None
    if user["status"] != "active":
        reset_session()
        return None
    if session.get("auth_version") != user["auth_version"]:
        reset_session()
        return None
    return user


@app.before_request
def protect_forms():
    # Mọi POST, kể cả logout và đổi mật khẩu, phải có token của phiên hiện tại.
    if request.method == "POST":
        expected = session.get("csrf_token", "")
        submitted = request.form.get("csrf_token", "")
        if not security.csrf_token_matches(expected, submitted):
            abort(400)
    if "csrf_token" not in session:
        session["csrf_token"] = security.new_csrf_token()


@app.after_request
def prevent_page_cache(response):
    if request.endpoint != "static":
        response.headers["Cache-Control"] = "no-store"
    return response


@app.errorhandler(400)
def bad_request(error):
    return render_template(
        "error.html",
        title="Không thể gửi form",
        message="Form không hợp lệ hoặc phiên đã thay đổi. Hãy mở lại trang rồi thử lại.",
    ), 400


@app.errorhandler(413)
def request_too_large(error):
    return render_template(
        "error.html",
        title="Dữ liệu quá lớn",
        message="Form vượt giới hạn 16 KiB. Hãy kiểm tra lại dữ liệu đã nhập.",
    ), 413


@app.route("/", methods=["GET", "POST"])
def login():
    if get_current_user() is not None:
        return redirect(url_for("home"))
    if request.method != "POST":
        return render_template("login.html", message=None)

    # 1. Đọc form; chỉ username được bỏ khoảng trắng hai đầu.
    username = request.form.get("username", "").strip()
    password = request.form.get("password", "")
    now = current_time()
    source_ip = request.remote_addr
    if not source_ip:
        source_ip = "unknown"

    # 2. Dùng IP kết nối thật, đặt chỗ trước verify để không vượt ngưỡng khi chạy đồng thời.
    attempt_id, retry_after = database.reserve_login_attempt(
        DB_PATH, username, source_ip, now
    )
    user = database.get_user_by_username(DB_PATH, username)
    user_id = None
    if user is not None:
        user_id = user["id"]
    if attempt_id is None:
        database.record_event(DB_PATH, user_id, "login_limited", "blocked", now)
        response = make_response(render_template("login.html", message=LIMIT_ERROR), 429)
        response.headers["Retry-After"] = str(retry_after)
        return response

    # 3. Username không tồn tại cũng đi qua Argon2 bằng hash giả.
    if user is not None:
        stored_hash = user["password_hash"]
    else:
        stored_hash = DUMMY_HASH
    valid_password = security.verify_password(stored_hash, password, PEPPER)

    # 4. DB kiểm tra lại version/status trước khi công nhận kết quả verify.
    authenticated_user = None
    if user is not None and valid_password and user["status"] == "active":
        authenticated_user = database.complete_login(
            DB_PATH, user["id"], username, source_ip, attempt_id, now,
            user["auth_version"],
        )
    if authenticated_user is None:
        database.record_event(DB_PATH, user_id, "login_failure", "failure", now)
        return render_template("login.html", message=LOGIN_ERROR)

    # 5. Chỉ sau khi xác thực thành công mới tạo phiên mới.
    reset_session()
    session["user_id"] = authenticated_user["id"]
    session["username"] = authenticated_user["username"]
    session["auth_version"] = authenticated_user["auth_version"]
    return redirect(url_for("home"))


@app.route("/register", methods=["GET", "POST"])
def register():
    if get_current_user() is not None:
        return redirect(url_for("home"))
    if request.method != "POST":
        return render_template("register.html", message=None, username="")

    # 1. Đọc và kiểm tra dữ liệu; helper chỉ trả lỗi, không sửa password.
    username = request.form.get("username", "").strip()
    password = request.form.get("password", "")
    confirmation = request.form.get("confirm_password", "")
    message = security.username_error(username)
    if message is None:
        message = security.password_error(password, confirmation)
    if message is None:
        existing_user = database.get_user_by_username(DB_PATH, username)
        if existing_user is not None:
            message = "Username đã được sử dụng."
    if message is not None:
        return render_template("register.html", message=message, username=username)

    # 2. Chỉ băm khi dữ liệu hợp lệ; UNIQUE vẫn chặn hai request đăng ký trùng cùng lúc.
    password_hash = security.hash_password(password, PEPPER)
    try:
        database.create_user(DB_PATH, username, password_hash, current_time())
    except sqlite3.IntegrityError:
        return render_template(
            "register.html", message="Username đã được sử dụng.", username=username
        )

    # 3. Chưa đăng nhập ngay sau đăng ký; quay về form login.
    flash("Đăng ký thành công. Bạn có thể đăng nhập.", "success")
    return redirect(url_for("login"))


@app.get("/account")
@app.get("/home")
def home():
    user = get_current_user()
    if user is None:
        return redirect(url_for("login"))
    # ID lấy từ phiên đã kiểm tra, không lấy từ URL hoặc form của client.
    events = database.get_recent_events(DB_PATH, user["id"], limit=10)
    # Chỉ chuyển các trường cần hiển thị sang template, không chuyển password_hash.
    account_details = {
        "username": user["username"],
        "created_at": user["created_at"],
        "last_login_at": user["last_login_at"],
        "status": user["status"],
    }
    return render_template(
        "home.html", username=user["username"], account=account_details, events=events
    )


@app.route("/change-password", methods=["GET", "POST"])
def change_password():
    user = get_current_user()
    if user is None:
        return redirect(url_for("login"))
    if request.method != "POST":
        return render_template("change_password.html", message=None)

    # 1. Lấy thông tin tài khoản từ phiên đã kiểm tra, password lấy nguyên từ form.
    current_password = request.form.get("current_password", "")
    new_password = request.form.get("new_password", "")
    confirmation = request.form.get("confirm_password", "")
    now = current_time()
    source_ip = request.remote_addr
    if not source_ip:
        source_ip = "unknown"

    # 2. Xác minh mật khẩu hiện tại cũng phải chịu giới hạn thử sai.
    attempt_id, retry_after = database.reserve_login_attempt(
        DB_PATH, user["username"], source_ip, now
    )
    if attempt_id is None:
        database.record_event(DB_PATH, user["id"], "login_limited", "blocked", now)
        response = make_response(
            render_template("change_password.html", message=LIMIT_ERROR), 429
        )
        response.headers["Retry-After"] = str(retry_after)
        return response

    # 3. Sai mật khẩu hiện tại giữ nguyên lượt thử; đúng thì xóa lượt của cặp này.
    valid_current_password = security.verify_password(
        user["password_hash"], current_password, PEPPER
    )
    if not valid_current_password:
        message = "Mật khẩu hiện tại không đúng."
    else:
        database.clear_login_attempts(DB_PATH, user["username"], source_ip, attempt_id)
        message = security.password_error(new_password, confirmation)
        if message is None and new_password == current_password:
            message = "Mật khẩu mới phải khác mật khẩu hiện tại."
    if message is not None:
        database.record_event(
            DB_PATH, user["id"], "password_change_failure", "failure", now
        )
        return render_template("change_password.html", message=message)

    # 4. Hash mới có salt mới; UPDATE có điều kiện để không ghi đè lần đổi mới hơn.
    new_hash = security.hash_password(new_password, PEPPER)
    changed = database.change_password(
        DB_PATH, user["id"], new_hash, user["auth_version"], now
    )
    if not changed:
        reset_session()
        flash("Phiên đã thay đổi. Vui lòng đăng nhập lại.", "error")
        return redirect(url_for("login"))

    # 5. Tăng auth_version ở DB đã làm cookie cũ hết hiệu lực khi kiểm tra lại phiên.
    reset_session()
    flash("Đổi mật khẩu thành công. Vui lòng đăng nhập lại.", "success")
    return redirect(url_for("login"))


@app.post("/logout")
def logout():
    user = get_current_user()
    if user is not None:
        database.record_event(DB_PATH, user["id"], "logout", "success", current_time())
    reset_session()
    flash("Đã đăng xuất.", "success")
    return redirect(url_for("login"))


if __name__ == "__main__":
    init_db.check_database(DB_PATH)
    run_https(app)
