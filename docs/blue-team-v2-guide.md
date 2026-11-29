# Học mã nguồn Blue Team V2 — Password Security Lab

Đề tài: **Thiết kế và xây dựng Module xác thực người dùng an toàn trên cơ sở đánh giá các thuật toán băm mật khẩu.**

Tài liệu này giải thích mã nguồn trên nhánh `develop-v2`. Đây là ứng dụng minh họa chạy local, chưa phải hệ thống production. Khi học, mở song song tài liệu và các file được nhắc tới; bắt đầu từ một route trong `src/app.py`, rồi chỉ mở hàm mà route đó gọi.

## 1. Ứng dụng làm gì và kiến trúc tổng quan

V2 có đăng ký, đăng nhập, quản lý tài khoản cá nhân, đổi mật khẩu, đăng xuất, giới hạn lượt xác thực sai và nhật ký bảo mật. Các thí nghiệm MD5/bcrypt/Argon2id chỉ là phần hỗ trợ đề tài; đợt V2 không thay đổi dữ liệu hoặc kết quả thực nghiệm đó.

```text
Browser: HTML form + cookie
              |
              | HTTPS, GET/POST
              v
src/https_server.py: nhận kết nối TLS
              |
              v
src/app.py: route, đọc form, kiểm tra luồng, trả HTML/redirect
       |                         |
       v                         v
src/security.py             src/database.py
policy, CSRF, hash, verify   truy vấn SQL, transaction, limiter, sự kiện
       |                         |
       v                         v
Argon2id + salt + pepper     users-v2.db

src/config.py: đường dẫn và tham số dùng chung
```

**Route** là hàm được Flask gọi khi có yêu cầu tới một URL. **Request** là yêu cầu browser gửi lên. **Response** là kết quả server trả lại. **Redirect** là response bảo browser mở URL khác. **Transaction** là nhóm câu lệnh database được chấp nhận cùng nhau bằng `commit()`, hoặc hủy bằng `rollback()` khi có lỗi.

### 1.1. Browser, Flask server và SQLite là ba phần khác nhau

- **Browser** là Chrome hoặc Edge: hiển thị trang, cho nhập form, gửi request và giữ cookie.
- **Flask server** là chương trình Python đang chạy trong terminal: nhận request, chạy các hàm và trả kết quả. Phải giữ terminal đó mở thì browser mới kết nối được.
- **SQLite** là file database mà Python đọc/ghi. Browser không tự mở `users-v2.db`; mọi truy cập dữ liệu phải đi qua code Flask.

Trong URL `https://127.0.0.1:5000/register`, `127.0.0.1` là chính máy đang dùng, `5000` là cổng server đang nghe, `/register` chọn trang/chức năng. Cùng một máy có thể chạy cả browser và server, nhưng hai phần vẫn gửi request/response qua kết nối HTTPS.

**HTML** mô tả nội dung và form; **CSS** quyết định cách trình bày. Code Python phía server mới quyết định có được tạo tài khoản hoặc đổi mật khẩu hay không. Việc browser hiển thị nút hoặc kiểm tra độ dài input không thay thế kiểm tra backend.

### 1.2. GET mở trang, POST gửi dữ liệu form

| Hành động | Browser gửi | Flask làm gì? |
| --- | --- | --- |
| Gõ URL `/register` hoặc bấm link Register | GET `/register` | Trả HTML có form trống. |
| Nhập rồi bấm Register | POST `/register` kèm các trường form | Kiểm tra dữ liệu, băm và ghi DB nếu hợp lệ. |
| Login thành công | Nhận redirect rồi tự gửi GET `/home` | Kiểm tra phiên trước khi trả trang tài khoản. |

Ví dụ input có `name="username"` thì server đọc bằng `request.form.get("username", "")`. `name` là tên trường được gửi, còn `id` chủ yếu nối input với label và chọn phần tử trên trang. Giá trị mặc định `""` giúp code có chuỗi rỗng để kiểm tra khi client không gửi trường đó.

POST tự nó không mã hóa password; HTTPS bảo vệ dữ liệu đang truyền. Server vẫn nhận được password để kiểm tra và băm. DevTools của chính browser có thể xem form vì browser là một đầu của kết nối.

### 1.3. Một request đi qua những bước nào?

```text
Browser gửi request
        |
        v
Flask gọi protect_forms() trước route
        |-- POST sai/thiếu CSRF -> trang lỗi 400; không chạy nghiệp vụ
        v
Flask chọn route theo URL và GET/POST
        |
        v
Route đọc dữ liệu -> gọi security/database khi cần
        |
        v
Route trả HTML hoặc redirect
        |
        v
prevent_page_cache() thêm no-store cho trang động
        |
        v
Browser nhận response
```

`@app.before_request` và `@app.route(...)` là cách Flask đăng ký các hàm với framework. Khi browser gửi request, Flask tự gọi chúng theo vai trò; không phải browser gọi trực tiếp hàm Python. V2 không tạo decorator riêng.

### 1.4. Render và redirect khác nhau thế nào?

`render_template("login.html", message=...)` dùng Jinja ghép dữ liệu vào HTML rồi trả trang trong request đang xử lý. `redirect(url_for("home"))` trả hướng dẫn mở URL; browser phải gửi **một GET mới** tới `/home`. Vì vậy login thành công gồm POST login và GET trang tài khoản, không phải một lần chạy hàm duy nhất.

Một số mã HTTP cần nhận ra trong DevTools:

| Mã | Ý nghĩa trong ứng dụng |
| --- | --- |
| 200 | Server trả trang; có thể là form có thông báo lỗi, không đồng nghĩa password đúng. |
| 302 | Browser được yêu cầu mở URL khác sau đăng ký/login/đổi mật khẩu/logout. |
| 400 | Form không hợp lệ, thường do thiếu/sai CSRF hoặc phiên đã đổi. |
| 413 | Dữ liệu gửi vượt giới hạn 16 KiB. |
| 429 | Hết lượt xác thực trong cửa sổ thời gian; xem `Retry-After`. |

Cookie là dữ liệu browser tự gửi lại cho server ở request sau. Session của Flask trong ứng dụng này nằm trong cookie có chữ ký; chữ ký giúp phát hiện sửa cookie, còn `get_current_user()` đối chiếu tài khoản và phiên bản trong DB để quyết định quyền truy cập.

## 2. Cấu trúc thư mục cần học

```text
password-security-lab/
├── src/
│   ├── app.py
│   ├── config.py
│   ├── database.py
│   ├── security.py
│   ├── https_server.py
│   ├── init_db.py
│   ├── argon2_config.json
│   ├── templates/
│   │   ├── base.html
│   │   ├── login.html
│   │   ├── register.html
│   │   ├── home.html
│   │   ├── change_password.html
│   │   └── error.html
│   └── static/style.css
├── scripts/create_demo_user.py
├── tests/
│   ├── test_login.py
│   ├── test_https.py
│   ├── test_account_v2.py
│   └── test_redteam_dataset.py
├── docs/
│   ├── blue-team-v2-guide.md
│   └── https-local.md
├── requirements.txt
├── users.db                 # V1, không sửa trong chuyển đổi
├── users-v2.db              # dữ liệu tài khoản và nhật ký V2
└── backups/                 # bản sao lưu local, không đưa vào Git
```

Các thư mục `data/`, phần còn lại của `scripts/` và `lab/` tiếp tục được giữ cho thực nghiệm. `.venv/` là môi trường Python riêng. Database, bản sao lưu và các khóa bí mật bị `.gitignore` loại khỏi Git.

## 3. Vai trò file và công nghệ

| File/công nghệ | Vai trò và lý do sử dụng |
| --- | --- |
| `src/app.py` | Một ứng dụng Flask, chứa route và thứ tự xử lý nhìn được từ đầu đến cuối. Không dùng Blueprint hoặc Application Factory. |
| `src/config.py` | Đường dẫn database, giới hạn, cost và `required_environment()`. Không chứa giá trị pepper hoặc secret key. |
| `src/security.py` | Dùng chung chính sách mật khẩu, hàm hash/verify và CSRF; tránh Register và Change Password băm theo hai cách khác nhau. |
| `src/database.py` | Chỉ chứa SQL dùng khi web hoạt động: tài khoản, sự kiện và giới hạn lượt thử. Mỗi hàm tự đóng kết nối. |
| `src/init_db.py` | Chứa kiểm tra schema, tạo schema V2 và nhập tài khoản V1. Web chỉ gọi hàm kiểm tra trước khi bắt đầu phục vụ request; không tự tạo hoặc nhập tài khoản trong route. |
| `src/https_server.py` | Chạy Flask development server bằng certificate/key thật; giữ cách xử lý TLS không treo vì kết nối mở sẵn. |
| `src/argon2_config.json` | Giữ cấu hình `memory_cost=65536`, `time_cost=3`, `parallelism=4`. |
| HTML/Jinja + CSS | Hiển thị form, thông báo và dữ liệu tài khoản. Jinja tạo HTML ở server; không cần frontend framework. |
| Flask | Nhận request, quản lý session/cookie, render template và điều hướng. |
| SQLite | Database là một file, phù hợp demo local; dùng thư viện chuẩn `sqlite3`, không cần ORM. |
| `argon2-cffi` | Cài đặt Argon2id đáng tin cậy; ứng dụng không tự viết thuật toán mật mã. |
| Thư viện chuẩn | `secrets` sinh token; `hmac` so sánh token; `ssl` xử lý TLS; `time`/`datetime` xử lý thời gian; `pathlib` xử lý đường dẫn. |
| `scripts/create_demo_user.py` | Tạo tài khoản `demo` trong V2 bằng cùng policy và hàm băm với web. |

Blue Team không cần thêm thư viện ngoài `requirements.txt`. Dependency thực nghiệm tiếp tục nằm riêng trong `scripts/requirements-redteam.txt`.

## 4. Database V2 và quan hệ giữa các bảng

File mặc định là `C:\password-security-lab\users-v2.db`. `config.DB_PATH` được tính từ vị trí mã nguồn, không phụ thuộc terminal đang đứng ở thư mục nào. `PRAGMA user_version=2` đánh dấu schema V2; `init_db.check_database()` kiểm tra schema trước khi chạy web.

`init_db.check_schema()` viết riêng ba câu `SELECT ... LIMIT 0`: mỗi câu nêu rõ các cột cần có của một bảng. `LIMIT 0` không lấy bản ghi tài khoản; nó chỉ để SQLite báo lỗi nếu bảng/cột không tồn tại. Sau đó code kiểm tra `user_version`. Cách kiểm tra này xác nhận các cột cần thiết và số phiên bản, không phải công cụ so sánh toàn bộ schema hoặc tự sửa schema lạ.

### Bảng `users`

| Cột | Ý nghĩa |
| --- | --- |
| `id` | ID tài khoản, khóa chính. |
| `username` | Tên đăng nhập, không trùng; phân biệt chữ hoa/thường theo so sánh SQLite hiện tại. |
| `password_hash` | Chuỗi Argon2id gồm tham số, salt và kết quả băm; không phải password gốc. |
| `created_at` | Thời gian UTC lúc đăng ký V2; có thể `NULL` đối với tài khoản nhập từ V1. |
| `last_login_at` | Thời gian đăng nhập thành công mới nhất; ban đầu `NULL`. |
| `status` | `active` hoặc `disabled`. Web hiện không có chức năng quản trị thay đổi trạng thái. |
| `auth_version` | Số phiên bản xác thực, ban đầu 1; tăng khi đổi mật khẩu để từ chối cookie cũ. |

V1 chỉ có `id`, `username`, `password_hash`. Không có dữ liệu để suy ra ngày tạo tài khoản V1, nên giao diện ghi **“V1 chưa ghi nhận”** thay vì bịa ngày tạo bằng ngày chuyển đổi.

### Bảng `security_events`

| Cột | Ý nghĩa |
| --- | --- |
| `id` | ID sự kiện, khóa chính. |
| `user_id` | Tham chiếu `users.id`; `NULL` khi chưa xác định được tài khoản. |
| `event_type` | Một loại sự kiện cố định trong `database.EVENT_TYPES`. |
| `occurred_at` | Thời gian UTC dễ đọc, dạng `YYYY-MM-DD HH:MM:SS UTC`. |
| `status` | `success`, `failure` hoặc `blocked`. |

Một tài khoản có nhiều sự kiện. Truy vấn lịch sử luôn dùng `WHERE user_id = ?` với ID lấy từ phiên đã kiểm tra. Bảng này không có cột password, hash, pepper, cookie hoặc CSRF token.

### Bảng `login_attempts`

| Cột | Ý nghĩa |
| --- | --- |
| `id` | ID lượt thử tự tăng; không tái sử dụng ID cũ sau khi xóa. |
| `username` | Username đang được thử, kể cả tên không tồn tại. |
| `source_ip` | Địa chỉ từ `request.remote_addr`, không lấy từ header client tự khai. |
| `occurred_at` | Số giây Unix từ server, dùng tính cửa sổ 60 giây. |

Bảng này là trạng thái giới hạn lượt thử, khác với nhật ký hiển thị cho người dùng. Không đặt khóa ngoại cho username vì cần tính cả tài khoản không tồn tại. Các index giúp tra cứu theo user, cặp username/IP và nguồn IP. SQLite còn có bảng nội bộ `sqlite_sequence` do `AUTOINCREMENT`; đó không phải chức năng nghiệp vụ thứ tư.

## 5. Danh sách route

| URL | Method | Hàm trong `app.py` | Kết quả chính |
| --- | --- | --- | --- |
| `/` | GET/POST | `login()` | Form login; thành công chuyển `/home`. |
| `/register` | GET/POST | `register()` | Form đăng ký; thành công chuyển login và thông báo. |
| `/home` | GET | `home()` | Trang quản lý tài khoản của chính người đang đăng nhập. |
| `/account` | GET | `home()` | URL khác của cùng trang quản lý, cùng kiểm soát truy cập. |
| `/change-password` | GET/POST | `change_password()` | Xác minh mật khẩu hiện tại, cập nhật mật khẩu mới, yêu cầu login lại. |
| `/logout` | POST | `logout()` | Ghi sự kiện rồi xóa session hiện tại. GET không thực hiện logout. |
| `/static/style.css` | GET | Flask phục vụ file tĩnh | CSS dùng chung. |

Mọi POST phải qua `protect_forms()` trước route. Sau route, `prevent_page_cache()` thêm `Cache-Control: no-store` cho trang không phải file tĩnh.

## 6. Các hàm quan trọng và cách chúng liên hệ

### 6.1. Các hàm dùng khi chạy web

| File/hàm | Nhận gì? | Làm gì/trả gì? |
| --- | --- | --- |
| `app.current_time()` | Không có input từ client | Trả số giây server; test có thể thay hàm này để mô phỏng hết hạn. |
| `app.reset_session()` | Session hiện tại | Xóa dữ liệu phiên và tạo CSRF token mới. |
| `app.get_current_user()` | `user_id`, `auth_version` trong session | Đọc user từ DB, kiểm tra trạng thái/phiên bản; trả user hoặc `None`. |
| `security.hash_password()` | Password và pepper | Trả hash Argon2id có salt mới. |
| `security.verify_password()` | Hash, password, pepper | Trả `True`/`False`; bắt lỗi hash hoặc verify không hợp lệ. |
| `security.username_error()` | Username đã bỏ khoảng trắng hai đầu | Trả thông báo lỗi hoặc `None`. |
| `security.password_error()` | Password và xác nhận | Kiểm tra policy; trả thông báo hoặc `None`, không sửa password. |
| `security.new_csrf_token()` | Không có input | Sinh token ngẫu nhiên. |
| `security.csrf_token_matches()` | Token trong session và form | So sánh bytes bằng `hmac.compare_digest()`. |
| `database.connect_database()` | Đường dẫn | Mở DB đã có ở `mode=rw`, bật foreign key và timeout; không âm thầm tạo DB rỗng khi sai đường dẫn. |
| `database.get_user_by_username()` / `get_user_by_id()` | Username hoặc ID | SELECT bằng tham số; trả một `sqlite3.Row` hoặc `None`. |
| `database.create_user()` | Username, hash, thời gian | INSERT user và sự kiện đăng ký trong cùng transaction; trả ID. |
| `database.reserve_login_attempt()` | Username, IP thật, thời gian | Đếm/đặt chỗ nguyên tử; trả `(attempt_id, 0)` hoặc `(None, retry_after)`. |
| `database.complete_login()` | User, cặp nguồn, lượt thử, auth version vừa verify | Cập nhật lần login, ghi sự kiện, xóa lượt cũ của cặp; trả user mới hoặc `None` nếu phiên bản đã đổi. |
| `database.clear_login_attempts()` | Username, IP, `through_id` | Chỉ xóa lượt của cặp có ID không lớn hơn lượt đang hoàn tất. |
| `database.change_password()` | ID, hash mới, auth version mong đợi | UPDATE có điều kiện, tăng version và ghi sự kiện cùng transaction; trả `True`/`False`. |
| `database.record_event()` / `insert_event()` | ID, loại/trạng thái cố định, thời gian | Ghi nhật ký; từ chối loại không nằm trong danh sách cho phép. |
| `database.get_recent_events()` | ID đã xác thực, giới hạn | Trả sự kiện của riêng ID đó, mới nhất trước, mặc định 10. |
| `https_server.run_https()` | Flask app | Đọc đường dẫn cert/key từ môi trường rồi chạy server TLS local. |

`sqlite3.Row` cho phép viết `user["username"]` thay vì nhớ vị trí cột. `DB_PATH` và pepper được truyền tường minh vào các hàm cần chúng; không có đối tượng dịch vụ hoặc nhiều tầng gọi trung gian.

`None` nghĩa là hàm không tìm được user hoặc không có thông báo lỗi, tùy tên hàm. Ví dụ `get_user_by_username()` trả `None` khi không có tài khoản; `password_error()` trả `None` khi password không vi phạm policy. Vì vậy phải đọc ý nghĩa của hàm, không coi mọi `None` là lỗi giống nhau. `verify_password()` trả `True` hoặc `False`, thể hiện trực tiếp kết quả kiểm tra mật khẩu.

### 6.2. Các hàm chỉ phục vụ kiểm tra, khởi tạo và nhập tài khoản

Tất cả các hàm dưới đây nằm trong `src/init_db.py`, tách khỏi SQL chạy thường xuyên trong `database.py`:

| Hàm | Input | Công việc/output |
| --- | --- | --- |
| `check_schema(connection)` | Kết nối SQLite đang mở | Ba SELECT kiểm tra cột và kiểm tra phiên bản 2; không đọc nội dung tài khoản; có vấn đề thì báo lỗi. |
| `check_database(db_path)` | Đường dẫn V2 | Kiểm tra file có sẵn, mở bằng helper DB, gọi `check_schema()` rồi đóng. Không tạo hoặc sửa DB. |
| `initialize_database(db_path)` | Đường dẫn V2 | Từ chối đường dẫn V1; kiểm tra schema đã có hoặc tạo ba bảng/index và đặt version 2. |
| `import_legacy_users(source_path, destination_path)` | Đường dẫn V1 và V2 | Đọc V1 `mode=ro`; nhập nguyên ID/username/hash vào V2 rỗng, trả số tài khoản. |
| `init_db()` | Dùng `DB_PATH` trong module | Gọi `initialize_database()` và in đường dẫn. |
| `main()` | Tham số dòng lệnh | Chạy khởi tạo; chỉ gọi nhập V1 khi có `--import-legacy`; lỗi được trình bày thành thông báo terminal. |

### 6.3. Ba thời điểm chạy khác nhau

```text
CHẠY WEB: python src/app.py
  đọc config + secret từ môi trường; tạo DUMMY_HASH
  -> init_db.check_database(DB_PATH)   [chỉ kiểm tra trước khi chạy]
  -> https_server.run_https(app)      [bắt đầu nhận request]
  -> mỗi request: protect_forms -> route -> helper cần thiết -> response

SETUP/IMPORT: python src/init_db.py [--import-legacy]
  main -> init_db -> initialize_database
  nếu có --import-legacy -> import_legacy_users
  kết thúc; không mở web server

TESTS: python -B -m unittest discover ...
  unittest tìm hàm test
  -> tạo database, pepper và secret key tạm
  -> khởi tạo schema trong DB tạm và gọi route/helper cần kiểm tra
  -> assert kết quả -> dọn dữ liệu tạm
```

Code kiểm thử mô phỏng dữ liệu/thời gian và so sánh kết quả bằng `assert`. Nó không phải một bước mà người dùng phải thực hiện trong mỗi lần login. Các class kế thừa `unittest.TestCase` trong test phục vụ công cụ kiểm thử, không tạo thêm tầng xử lý của ứng dụng web.

Ví dụ muốn lần theo Login, chỉ cần đi đường này:

```text
login.html --POST--> protect_forms() -> login()
  -> database.reserve_login_attempt()
  -> database.get_user_by_username()
  -> security.verify_password()
  -> database.complete_login()
  -> reset_session() + ghi user_id/username/auth_version
  -> redirect /home
Browser --GET /home--> protect_forms() -> home()
  -> get_current_user() -> database.get_user_by_id()
  -> database.get_recent_events()
  -> render home.html -> prevent_page_cache() -> HTML về browser
```

## 7. Luồng đăng ký

Đối chiếu `templates/register.html` → `app.register()` → `security.py` → `database.create_user()`.

| Bước | Dữ liệu và xử lý thực tế |
| --- | --- |
| Người dùng | Mở Register, nhập username, password và xác nhận. |
| Browser gửi | POST `/register`: `username`, `password`, `confirm_password`, `csrf_token` và cookie phiên. |
| Vào Flask | `protect_forms()` kiểm tra CSRF trước; `register()` chuyển người đã đăng nhập về trang tài khoản. |
| Kiểm tra | Username bỏ khoảng trắng hai đầu, không rỗng, tối đa 64 ký tự in được. `password_error()` kiểm tra policy và xác nhận. Password giữ nguyên nội dung. |
| Hàm gọi | `get_user_by_username()` kiểm tra tên trùng; `hash_password(password, PEPPER)` băm; `create_user()` lưu. |
| Database | INSERT user có ngày tạo UTC; INSERT `register_success`. UNIQUE tiếp tục chặn trùng khi hai request tới cùng lúc. |
| Bảo vệ | HTTPS, CSRF, Argon2id/salt/pepper và SQL tham số hóa. Password gốc không được INSERT. |
| Kết quả/lỗi | Thành công: thông báo rồi redirect login, chưa tự login. Lỗi: hiện lại form, giữ username, không điền lại password. |

## 8. Luồng đăng nhập — phần nên học kỹ nhất

Đọc nguyên hàm `app.login()` theo thứ tự dưới đây, không bắt đầu từ thư viện Argon2.

| Bước | Dữ liệu và xử lý thực tế |
| --- | --- |
| Người dùng | Nhập username/password trên trang login. |
| Browser gửi | POST `/`: hai trường trên, CSRF token và cookie. |
| Vào Flask | Kiểm tra CSRF; `get_current_user()` nhận ra phiên đang hợp lệ thì chuyển `/home`. |
| Giới hạn | Lấy `now=current_time()` và `request.remote_addr`; `reserve_login_attempt()` đặt chỗ trước khi verify. Vượt giới hạn: 429 và `Retry-After`, ghi `login_limited`. |
| Truy vấn/hàm gọi | `get_user_by_username()` trả tài khoản hoặc `None`. Dùng hash thật nếu có, nếu không dùng `DUMMY_HASH`. Cả hai đi qua `verify_password()`. |
| Database | Nếu đúng và active, `complete_login()` kiểm tra lại `auth_version`, cập nhật `last_login_at`, ghi `login_success`, xóa lượt cũ của riêng cặp nguồn. |
| Tạo phiên | `reset_session()` bỏ trạng thái cũ; lưu `user_id`, `username`, `auth_version`; CSRF token mới cũng nằm trong phiên. |
| Kết quả/lỗi | Thành công: redirect `/home`. Sai password, username không tồn tại hoặc user disabled: cùng thông báo `Username hoặc password không đúng.`, ghi `login_failure` nếu được phép thử. |

Không áp dụng lại min 15 ký tự khi login: tài khoản nhập từ V1 có mật khẩu ngắn vẫn cần verify được. Policy mới áp dụng khi chọn mật khẩu mới. `DUMMY_HASH` được tạo một lần lúc app khởi động với cùng cost và pepper; nó giảm khác biệt xử lý giữa có/không có username, không chứng minh toàn bộ request có thời gian tuyệt đối bằng nhau.

`complete_login()` kiểm tra lại phiên bản vì một request khác có thể đã đổi mật khẩu trong lúc Argon2 đang verify. Nếu version đổi, không được tạo phiên bằng kết quả verify cũ.

## 9. Luồng đăng xuất

Đối chiếu form Logout → `app.logout()` → `record_event()` và `reset_session()`.

| Bước | Dữ liệu và xử lý thực tế |
| --- | --- |
| Người dùng | Bấm Logout trên trang quản lý. |
| Browser gửi | POST `/logout` với CSRF token và cookie hiện tại. |
| Vào Flask/hàm gọi | Kiểm tra CSRF; `get_current_user()` xác định tài khoản còn hợp lệ. |
| Database | Nếu còn user hợp lệ, ghi `logout` với status `success`; không sửa hash. |
| Xử lý phiên | `reset_session()` xóa xác thực, tạo token mới; thông báo đã đăng xuất. |
| Bảo vệ | Logout dùng POST và CSRF; trang tài khoản tiếp tục kiểm tra session ở lần truy cập sau. |
| Kết quả | Redirect về login. Mở `/home` hoặc `/account` khi chưa xác thực bị đưa về login. |
| Giới hạn | Logout xóa cookie xác thực ở browser hiện tại; không tăng `auth_version` và không bảo đảm vô hiệu ngay bản cookie đã bị sao chép trước đó. |

## 10. Luồng đổi mật khẩu và thu hồi phiên cũ

Đối chiếu `templates/change_password.html` → `app.change_password()` → hàm hash/verify chung → `database.change_password()`.

| Bước | Dữ liệu và xử lý thực tế |
| --- | --- |
| Người dùng | Đã login, mở Change Password, nhập mật khẩu hiện tại, mới và xác nhận. |
| Browser gửi | POST `/change-password`: `current_password`, `new_password`, `confirm_password`, CSRF token và cookie. |
| Vào Flask | CSRF phải đúng; `get_current_user()` phải trả user active, có auth version khớp DB. |
| Xác minh | Đặt chỗ trong cùng limiter username/IP rồi `verify_password()` mật khẩu hiện tại. Sai: giữ lượt thử và ghi `password_change_failure`. |
| Chính sách | Nếu mật khẩu hiện tại đúng, xóa lượt cũ của cặp; kiểm tra policy cho mật khẩu mới và yêu cầu khác mật khẩu hiện tại. Lỗi policy không bị tính như thử sai mật khẩu hiện tại. |
| Database | Băm mật khẩu mới với salt mới; UPDATE chỉ khi `auth_version` vẫn bằng version đã đọc; tăng version và ghi `password_change_success` trong cùng transaction. |
| Phiên/bảo vệ | Xóa phiên hiện tại và yêu cầu login lại. Cookie khác vẫn mang version cũ nên `get_current_user()` từ chối ở lần truy cập trang được bảo vệ tiếp theo. |
| Kết quả/lỗi | Thành công: về login có thông báo. Sai mật khẩu/policy: hiện lại form, không lộ hash hoặc password. Nếu tài khoản đổi đồng thời: xóa phiên và yêu cầu login lại. |

Ví dụ: DB có `auth_version=1`, hai browser đều giữ version 1. Đổi mật khẩu làm DB thành 2. Browser thứ hai gửi lại cookie version 1 thì bị từ chối. Server không điều khiển browser khác để xóa ngay màn hình đang mở; cơ chế có hiệu lực khi có request mới và được kiểm tra phiên.

## 11. Luồng quản lý tài khoản và cách ly người dùng

| Bước | Dữ liệu và xử lý thực tế |
| --- | --- |
| Người dùng | Sau login hoặc tự mở `/home` hay `/account`. |
| Browser gửi | GET kèm cookie; không gửi ID tài khoản cần xem trong form. |
| Vào Flask | `home()` gọi `get_current_user()`. |
| Hàm gọi | Đọc user theo `session.user_id`, kiểm tra active và version. `get_recent_events()` nhận chính ID đã được kiểm tra. |
| Database | SELECT user; SELECT 10 sự kiện mới nhất `WHERE user_id = ?`. |
| Bảo vệ | Không dùng `?user_id=...` của client làm chủ thể truy vấn. Password hash và auth version không được đưa lên giao diện. |
| Kết quả | Render `home.html`: username, ngày tạo, trạng thái, lần login mới nhất, hoạt động, link đổi mật khẩu và Logout. |
| Dữ liệu không hợp lệ | Không có phiên, tài khoản mất/disabled hoặc version sai: reset phiên rồi redirect login. |

`last_login_at` là lần đăng nhập thành công mới nhất, gồm chính lần đăng nhập vừa thực hiện. Không diễn giải nó là “lần đăng nhập trước lần hiện tại”.

## 12. Thuật toán giới hạn đăng nhập

Cấu hình lab trong `config.py`: **5 lượt/cặp username + IP trong 60 giây**, đồng thời **20 lượt/nguồn IP trong 60 giây**. Ngưỡng này phục vụ demo, không phải mức an toàn tuyệt đối.

| Bước | Dữ liệu và xử lý thực tế |
| --- | --- |
| Người dùng/nguồn | Gửi một POST login hoặc xác minh mật khẩu hiện tại khi đổi mật khẩu. |
| Browser gửi | Form bình thường; header `X-Forwarded-For` không được dùng để quyết định IP. |
| Vào route | Route lấy username, IP thật và số giây server rồi gọi `reserve_login_attempt()`. |
| Transaction | `BEGIN IMMEDIATE` giữ quyền ghi trong lúc xóa lượt hết hạn, đếm và đặt chỗ. Request khác phải chờ transaction ngắn này hoàn tất. |
| Database | Xóa `occurred_at <= now - 60`; đếm cặp và toàn IP. Nếu chưa tới ngưỡng, INSERT một lượt đặt chỗ trước Argon2. |
| Bảo vệ | Đặt chỗ nguyên tử ngăn nhiều request song song cùng thấy bộ đếm cũ và đồng loạt qua. Lượt đang xử lý cũng tạm chiếm ngân sách. |
| Kết quả | Còn lượt: verify tiếp. Hết lượt: không verify hash, trả 429 kèm số giây `Retry-After`, ghi sự kiện giới hạn. |
| Hết hạn/thành công | Lượt tự hết ảnh hưởng khi qua 60 giây. Login đúng xóa các lượt cũ của riêng cặp, không xóa lượt của username/IP khác hoặc lượt mới hơn đang xử lý. |

Ví dụ gửi sai 5 lần cho cùng username/IP trong một phút: 5 lần được kiểm tra, lần thứ 6 bị hạn chế. Đổi tên tài khoản liên tục vẫn gặp ngưỡng 20 của nguồn IP. Không có khóa vĩnh viễn theo tài khoản, nên một IP khác không trực tiếp khóa toàn bộ tài khoản cho mọi nguồn.

Phần đếm trong `reserve_login_attempt()` chỉ đọc các lượt của nguồn IP hiện tại, sắp từ cũ đến mới bằng `ORDER BY occurred_at, id`. `source_count` là độ dài danh sách đó. Một vòng `for` đếm các dòng có cùng username thành `pair_count` và nhớ thời gian đầu tiên của cặp. Nếu cả hai ngưỡng đều chạm, code lấy thời gian chờ lớn hơn để cả hai ngưỡng đều cho phép thử lại. Không có bộ đếm ẩn trong RAM hoặc một lớp dịch vụ khác cần lần theo.

Thời gian dùng số giây Unix từ server, lưu trong SQLite nên trạng thái không biến mất chỉ vì restart app. Request mới dọn lượt hết hạn. Đồng hồ máy thay đổi có thể ảnh hưởng thời gian chờ; cần giữ đồng hồ đúng.

Giới hạn còn lại: nhiều người cùng IP có thể ảnh hưởng nhau; nhiều IP phân tán có thể vượt qua phạm vi bảo vệ này. Các IP localhost trong lab thường đều là `127.0.0.1`. SQLite vẫn chỉ phù hợp tải demo nhỏ; việc giữ transaction ngắn giúp tránh khóa DB trong toàn bộ thời gian Argon2.

## 13. Ghi và hiển thị nhật ký bảo mật

| Bước | Dữ liệu và xử lý thực tế |
| --- | --- |
| Hành động | Đăng ký/login/đổi mật khẩu/logout hoặc vượt giới hạn tạo sự kiện. |
| Dữ liệu từ browser | Dùng form để xử lý chức năng; không chuyển cả form thành nội dung log. |
| Route/hàm gọi | Route gọi `record_event()`, hoặc hàm DB như `create_user()`, `complete_login()`, `change_password()` ghi cùng transaction chính. |
| Dữ liệu log | Chỉ ID tài khoản nếu biết, loại cố định, thời gian UTC và trạng thái cố định. |
| Database | INSERT vào `security_events`; `insert_event()` kiểm tra danh sách cho phép trước khi INSERT. |
| Bảo vệ | Không ghi password/hash, pepper, secret key, cookie, token CSRF hoặc lỗi chi tiết chứa form. Username/IP phục vụ limiter nằm ở bảng riêng. |
| Hiển thị | `home()` lấy 10 sự kiện mới nhất của chính tài khoản; `EVENT_LABELS` đổi mã kỹ thuật thành nhãn tiếng Việt. |
| Không xác định user | Sự kiện có `user_id=NULL`; không gán cho tài khoản bất kỳ và không hiện trong lịch sử cá nhân. |

Thời gian trong UI ghi UTC để không hiểu nhầm với múi giờ máy. Lưu 10 sự kiện trên giao diện không có nghĩa database chỉ lưu 10; hiện chưa có chính sách tự xóa nhật ký cũ.

## 14. Dữ liệu đi từ browser đến SQLite như thế nào?

Với Register: các input có thuộc tính `name` trở thành trường form POST. HTTPS mã hóa dữ liệu đang truyền. Flask nhận dữ liệu đã giải mã tại server; `request.form.get()` lấy chuỗi. Sau kiểm tra, chỉ hash và username cùng metadata tài khoản được ghi DB. Password chỉ cần ở bộ nhớ trong thời gian xử lý.

Với Login: username dùng làm tham số SELECT; password không được gửi vào câu SQL. Python lấy hash rồi đưa password + pepper cho Argon2 verify. Khi đúng, Flask ký nội dung session và đặt cookie trong response. Request sau gửi cookie, `get_current_user()` đối chiếu DB.

Với Change Password: browser gửi cả mật khẩu hiện tại và mới qua HTTPS; server verify cái hiện tại, băm cái mới, UPDATE hash. Không có chức năng giải mã hash để tìm mật khẩu cũ.

Jinja tự escape các giá trị được chèn bằng `{{ ... }}` trong template HTML. Username được hiển thị như dữ liệu; không thêm `|safe` cho input người dùng. SQL dùng `?` và tuple tham số, không nối username vào chuỗi truy vấn.

### SQL có tham số khác nối chuỗi ở đâu?

Đọc câu lệnh thật trong `database.get_user_by_username()`:

```python
connection.execute(
    "SELECT * FROM users WHERE username = ?", (username,)
)
```

Chuỗi SQL là câu lệnh cố định. Dấu `?` là vị trí đặt **giá trị dữ liệu**; `(username,)` cung cấp một giá trị cho SQLite. Dấu phẩy tạo tuple một phần tử trong Python. Nếu username có dấu nháy, nó vẫn là nội dung username, không được dùng để viết thêm câu SQL. Nối trực tiếp username vào chuỗi SQL sẽ trộn dữ liệu người dùng với cú pháp câu lệnh và có nguy cơ SQL injection.

### Transaction: tại sao cần commit, rollback và close?

Lấy `database.create_user()` làm ví dụ cụ thể:

1. INSERT tài khoản mới vào `users`.
2. Lấy `cursor.lastrowid` làm `user_id`, INSERT sự kiện `register_success` cho tài khoản đó.
3. Chỉ khi cả hai bước thành công mới `commit()`: chấp nhận thay đổi.
4. Nếu bước 2 gặp lỗi, `except` gọi `rollback()`: hủy cả tài khoản vừa INSERT ở bước 1. Không để lại tài khoản được tạo một nửa nhưng thiếu sự kiện đăng ký.
5. `finally` gọi `close()` trong cả trường hợp thành công và lỗi để trả kết nối/tài nguyên.

Các hàm ghi dữ liệu giữ cùng một connection đến lúc commit/rollback. Trong cấu hình `sqlite3` đang dùng, câu INSERT/UPDATE/DELETE đầu tiên tự mở transaction. Vì `complete_login()` và `change_password()` bắt đầu bằng UPDATE có điều kiện `auth_version`/`status`, không cần viết thêm `BEGIN IMMEDIATE` trước UPDATE. `cursor.rowcount == 1` cho biết đúng một tài khoản đã được cập nhật; nếu không khớp, code rollback và trả kết quả thất bại.

Riêng limiter phải **đọc bộ đếm rồi mới ghi lượt thử**, còn setup/import phải **kiểm tra trạng thái rồi mới tạo/nhập dữ liệu**. Các trường hợp đó dùng `BEGIN IMMEDIATE` trước khi đọc để request/lần nhập khác không chen giữa hai bước. Không giữ khóa ghi trong suốt thời gian chạy Argon2id.

## 15. Từng cơ chế bảo mật đang bảo vệ điều gì?

| Cơ chế | Cách mã nguồn sử dụng | Giới hạn cần giải thích |
| --- | --- | --- |
| Argon2id | `hash_password()` và `verify_password()` dùng `argon2-cffi`. | Băm chậm hơn không biến mật khẩu dễ đoán thành mật khẩu mạnh. |
| Salt ngẫu nhiên | Thư viện tự sinh khi hash; salt nằm trong chuỗi hash. | Salt công khai, không cần giấu và không thay thế pepper. |
| Pepper | Đọc `PASSWORD_PEPPER`, ghép với password trước hash/verify; không lưu DB. | Nếu cả DB và pepper bị lộ thì lớp bí mật bổ sung này không còn. Mất/đổi pepper làm hash cũ không verify được. |
| Cost | `argon2_config.json`: 64 MiB, t=3, p=4; verify đọc tham số trong hash cũ. | Tốn tài nguyên server; cấu hình demo không phải bảo đảm cho mọi máy/tải. |
| Policy | Mật khẩu mới 15–128 ký tự in được, cho khoảng trắng, kiểm tra xác nhận, blocklist nhỏ. | Không có kiểm tra mật khẩu rò rỉ đầy đủ; không tuyên bố tuân thủ toàn bộ NIST. |
| DUMMY_HASH/lỗi chung | Tài khoản không tồn tại cũng verify hash tạm; sai login dùng cùng thông báo. | Không chứng minh request có thời gian hoàn toàn bằng nhau; Register vẫn thông báo username trùng. |
| Session có chữ ký | Cookie `secure_login_v2`; chỉ chứa ID, username, version, CSRF token và thông báo tạm khi có. | Chữ ký chống sửa, không mã hóa nội dung cookie; không đưa secret/password vào session. |
| Hạn tuổi cookie | Flask kiểm tra tuổi chữ ký theo `PERMANENT_SESSION_LIFETIME=1800` giây. | Đây là hạn tuổi chữ ký tối đa 30 phút; response ghi lại cookie có thể cấp dấu thời gian mới. Không phải cơ chế logout mọi thiết bị. |
| Cờ cookie | Secure, HttpOnly, SameSite=Lax. | SameSite hỗ trợ hạn chế request từ site khác, vẫn cần CSRF. |
| CSRF | Token ngẫu nhiên trong session/form, so sánh trước mọi POST. | Không phải password; chỉ thêm token đúng vào một request không thay thế quyền truy cập. |
| SQL tham số hóa | Giá trị người dùng đi qua placeholder `?`. | Không chuyển dữ liệu form thành một phần cú pháp SQL. Kiểm tra schema dùng ba SELECT cố định trong `init_db.py`. |
| Kiểm soát truy cập | Mọi trang cá nhân gọi `get_current_user()`, kiểm tra DB/status/version. | Người dùng có thể giữ một trang cũ đang mở; request tiếp theo mới bị từ chối khi version thay đổi. |
| No-store | `prevent_page_cache()` đặt cho trang động. | Không xóa ảnh chụp hoặc mọi bản sao ngoài khả năng kiểm soát của ứng dụng. |
| HTTPS | Server nạp cert/key từ đường dẫn môi trường. | Certificate tự ký cần người dùng nhận diện đúng certificate local. |
| Giới hạn tài nguyên | POST tối đa 16 KiB; limiter kiểm tra trước Argon2. | Không phải giải pháp chống DoS hoàn chỉnh; Register vẫn có thể tiêu tốn Argon2 nếu bị gửi nhiều. |

Chính sách min 15 cho xác thực một yếu tố và hỗ trợ mật khẩu dài tham khảo [NIST SP 800-63B-4](https://pages.nist.gov/800-63-4/sp800-63b/authenticators/). Không bắt buộc trộn hoa/thường/số/ký hiệu; danh sách cục bộ nhỏ chỉ minh họa việc loại giá trị quá phổ biến. Tham khảo thêm [OWASP Authentication](https://cheatsheetseries.owasp.org/cheatsheets/Authentication_Cheat_Sheet.html) và [Flask cookie/session](https://flask.palletsprojects.com/en/stable/web-security/#set-cookie-options).

### Nếu bỏ một cơ chế thì rủi ro gì?

| Cơ chế bị bỏ | Rủi ro mà cơ chế đó đang giảm |
| --- | --- |
| HTTPS | Credential/cookie có thể bị đọc hoặc sửa trên đường truyền không được bảo vệ. |
| Argon2id, salt hoặc pepper | Mật khẩu khi DB bị lộ dễ bị thử hơn; bỏ salt còn làm cùng password dễ nhận ra qua hash giống nhau. Pepper chỉ hỗ trợ khi vẫn giữ bí mật riêng khỏi DB. |
| CSRF và POST cho thao tác thay đổi | Website khác có thể tìm cách khiến browser gửi yêu cầu đổi trạng thái bằng phiên đang có. |
| SQL có tham số | Input có thể bị diễn giải thành cú pháp SQL thay vì một giá trị. |
| `get_current_user()`/lọc ID từ session | Client có thể truy cập trang cá nhân khi chưa xác thực, hoặc yêu cầu dữ liệu của tài khoản khác. |
| `auth_version` | Sau đổi password, các cookie có chữ ký hợp lệ nhưng được cấp trước đó vẫn có thể tiếp tục được dùng đến khi hết hạn. |
| Giới hạn lượt thử | Kẻ thử password có thể gửi nhiều yêu cầu xác thực liên tục; cost của Argon2 cũng gây tải cho server. |
| DUMMY_HASH/lỗi login chung | Phản hồi hoặc chênh lệch công việc xử lý có thể giúp đoán username có tồn tại. |
| No-store | Browser hoặc thành phần cache có thể giữ lại trang tài khoản nhạy cảm. |
| Nhật ký | Người dùng thiếu thông tin về login sai, giới hạn, đổi password và logout; log không tự ngăn các sự kiện đó. |

Giữ các cơ chế này không có nghĩa xóa hết mọi rủi ro. Cần nêu cả giới hạn ở bảng trên và mục 19 khi giải thích sản phẩm.

## 16. Những chỗ V1 đã được đơn giản hóa

- SQL được chuyển từ từng route sang hàm có tên như `get_user_by_username()`, `create_user()` và `change_password()`. Đọc route sẽ thấy thứ tự nghiệp vụ trước, SQL được mở khi cần tìm hiểu chi tiết.
- `database.py` chỉ giữ SQL dùng trong lúc chạy web. Việc kiểm tra/tạo schema và nhập V1 nằm cùng nhau trong `init_db.py`; không phải đọc chúng để hiểu một lần login bình thường.
- Register, Login, Change Password và script demo dùng chung hàm băm/xác minh. Không tự viết lại Argon2 hoặc lưu salt vào cột riêng.
- Biểu thức chọn hash được viết thành `if user is not None: ... else: ...`, đúng hai trường hợp cần giải thích.
- Route trả trang sớm khi là GET. Phần POST được viết thành các bước có số: đọc dữ liệu, kiểm tra, xử lý và trả kết quả; không bọc toàn bộ nghiệp vụ trong nhiều tầng `if`.
- Phần đếm limiter dùng một SELECT và vòng `for` tường minh; kiểm tra schema dùng ba câu SELECT cố định thay cho cấu trúc duyệt bảng/cột lồng nhau.
- `reset_session()` thể hiện rõ việc bỏ trạng thái cũ và tạo CSRF mới. `get_current_user()` kiểm tra từng điều kiện bằng `if`.
- Đường dẫn, ngưỡng và cost tập trung ở `config.py`; bí mật vẫn nằm trong môi trường.
- Hai lớp TLS nhỏ được giữ riêng trong `https_server.py` vì cần mở rộng hành vi của thư viện: dời handshake sang luồng xử lý kết nối và đặt timeout. Chúng không phải kiến trúc hướng đối tượng cho nghiệp vụ.
- Template chung gom phần khung trang và thông báo; CSS thuần, không cần JavaScript để xác thực hoặc kiểm tra policy ở backend.

### Đợt đơn giản hóa cuối

Đợt này không thêm chức năng hoặc file mã nguồn mới. Các hàm kiểm tra/tạo schema và nhập V1 được chuyển từ `database.py` về file `init_db.py` đã có. Khi app import `init_db`, phần gọi `main()` nằm dưới `if __name__ == "__main__"` không tự chạy; `app.py` gọi riêng `check_database()` để kiểm tra. Việc tạo bảng và nhập V1 không tự chạy ở startup web; chúng chỉ chạy khi gọi hàm setup hoặc chạy CLI tương ứng.

Các route trả GET/lỗi sớm, các bước POST được đánh số bằng comment tiếng Việt. Limiter đếm bằng một SELECT và vòng lặp. Các hàm ghi runtime có rollback/close rõ ràng; UPDATE có điều kiện phiên bản vẫn được giữ cùng việc ghi sự kiện trong một transaction. Bỏ `BEGIN IMMEDIATE` dư trước UPDATE không có nghĩa bỏ transaction; giải thích ở mục 14 chỉ rõ chỗ SQLite mở transaction tự động và chỗ cần BEGIN trước khi đọc.

Số dòng vật lý dưới đây là ảnh chụp lịch sử ngay trước/sau đợt đơn giản hóa Blue Team; các file thực nghiệm đã thay đổi hoặc được xóa ở đợt sau, nên bảng không phản ánh cấu trúc hiện tại:

| File | Trước | Sau |
| --- | ---: | ---: |
| `src/app.py` | 300 | 301 |
| `src/database.py` | 368 | 230 |
| `src/init_db.py` | 39 | 191 |
| `scripts/create_demo_user.py` | 50 | 49 |
| `src/config.py` | 29 | 29 |
| `src/security.py` | 81 | 81 |
| `src/https_server.py` | 33 | 33 |
| `scripts/tune_argon2.py` | 63 | 63 |
| `scripts/Benchmark_hash.py` | 115 | 115 |
| `scripts/generate_dataset.py` | 97 | 97 |
| `scripts/generate_hashes.py` | 77 | 77 |
| `scripts/plot_benchmark.py` | 48 | 48 |
| `tests/test_account_v2.py` | 497 | 497 |
| `tests/test_https.py` | 248 | 248 |
| `tests/test_login.py` | 392 | 392 |
| `tests/test_redteam_dataset.py` | 238 | 238 |
| **Tổng các file trên** | **2675** | **2689** |

Phần runtime `app.py` + `database.py` giảm từ 668 xuống 531 dòng; file setup tăng vì nhận các hàm đã có. Tổng dòng không phải mục tiêu cần giảm: cách tách thời điểm chạy và cách viết tuần tự mới là điểm cần hiểu. Không cắt cơ chế bảo mật hoặc bài test để làm số dòng nhỏ hơn.

### Checklist tự học và giải thích mã nguồn

Với mỗi mục, tự trả lời bằng tên file/hàm cụ thể thay vì học thuộc câu mô tả chung:

- [ ] Chỉ ra browser, chương trình server và file SQLite trong một lần chạy demo.
- [ ] Giải thích vì sao GET `/register` và POST `/register` cùng URL nhưng xử lý khác nhau.
- [ ] Từ một input HTML, tìm `name` của nó rồi chỉ ra dòng `request.form.get()` tương ứng.
- [ ] Theo dõi thứ tự `protect_forms()` → route → response → `prevent_page_cache()`.
- [ ] Giải thích trường hợp route trả HTML 200 và trường hợp trả redirect 302 tạo GET tiếp theo.
- [ ] Với mỗi helper, nêu input, output và ý nghĩa của `None`, `True` hoặc `False` mà nó trả.
- [ ] Chỉ ra điều kiện từ chối sớm của Register, Login và Change Password.
- [ ] Theo dõi password gốc chỉ đi tới policy/hash/verify, không đi vào câu INSERT hoặc log.
- [ ] Chỉ ra placeholder SQL, tuple tham số và lý do không ghép input thành SQL.
- [ ] Giải thích `commit()`, `rollback()` và `close()` bằng ví dụ tạo user cùng sự kiện.
- [ ] Đếm bằng tay `source_count`/`pair_count` từ vài lượt thử và tính thời gian `Retry-After`.
- [ ] Giải thích vì sao limiter đặt chỗ trước Argon2 và không giữ transaction khi verify.
- [ ] Chỉ ra ID dùng lấy tài khoản/lịch sử đến từ session, không đến từ query string.
- [ ] Theo dõi `auth_version` từ login đến đổi password và request tiếp theo của cookie cũ.
- [ ] Phân biệt đường chạy web, đường khởi tạo/import và đường chạy unittest.
- [ ] Với từng cơ chế bảo mật, nêu việc nó giảm rủi ro gì và điều nó chưa bảo đảm.

## 17. Cài đặt, database V2 và chạy HTTPS

### Chuẩn bị môi trường

```powershell
cd C:\password-security-lab
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$pythonExe = (Resolve-Path ".\.venv\Scripts\python.exe").Path
```

Nếu `.venv` đã có thì bỏ lệnh tạo lại. App không tự đọc `.env`. Dùng terminal đang có đúng `PASSWORD_PEPPER` và `FLASK_SECRET_KEY`, hoặc cấp lại giá trị đã lưu riêng. Đối với tài khoản V1, không sinh pepper mới. Chỉ ở môi trường hoàn toàn mới chưa có tài khoản/hash cần giữ mới sinh bí mật bằng `secrets`; xem README.

### Bảo toàn V1 và chuyển tài khoản

`users.db` tiếp tục là file V1. Bản sao lưu trước nâng cấp nằm trong `backups/users-v1-before-v2-*.db`, được ignore bởi Git. Đừng chỉnh schema V1 hoặc ghi V2 lên file này.

Nếu bắt đầu V2 trống, chạy:

```powershell
& $pythonExe src\init_db.py
```

Nếu muốn nhập tài khoản V1 vào V2 **chưa có tài khoản, sự kiện hay lượt thử**, dùng:

```powershell
& $pythonExe src\init_db.py --import-legacy
```

Lệnh nhập giữ ID, username và hash; không cần biết password để sao chép hash. V1 mở ở `mode=ro`, không bị cập nhật. V2 đã có dữ liệu thì lệnh nhập từ chối thay vì ghi đè. Lệnh khởi tạo không có `--import-legacy` có thể chạy lại trên schema V2 hợp lệ mà không xóa tài khoản.

Trên máy hiện tại, lần nâng cấp ngày 28/11/2026 đã tạo V2 và nhập 5 tài khoản. Không cần chạy lại `--import-legacy`; chỉ cần cấp đúng pepper cũ và chạy ứng dụng.

Không thể suy ra pepper cũ từ hash hoặc database. Nhập hash thành công chưa chứng minh người vận hành đang cấp đúng pepper; phải đăng nhập bằng tài khoản đã biết để kiểm tra điều đó. Tài khoản V1 có mật khẩu ngắn vẫn login được, nhưng lần đổi mật khẩu tiếp theo phải theo policy V2.

### Chạy web

Giữ certificate/key ngoài repository. Nếu đã có hai file cũ thì dùng lại, không ghi đè:

```powershell
$tlsDir = Join-Path $env:LOCALAPPDATA "SecureLoginLab\tls"
$env:TLS_CERT_FILE = Join-Path $tlsDir "local.crt"
$env:TLS_KEY_FILE = Join-Path $tlsDir "local.key"
& $pythonExe src\app.py
```

Mở **https://127.0.0.1:5000/**. `src/app.py` gọi `init_db.check_database()` để kiểm tra schema, sau đó gọi `https_server.run_https()`. `flask run` thông thường không đi qua đường khởi động này. Thiếu database, secret hoặc file TLS thì dừng và đọc thông báo terminal. Khi sửa code, `Ctrl+C` rồi chạy lại.

Lệnh xem đúng database từ PowerShell, không phụ thuộc thư mục hiện tại:

```powershell
& $pythonExe -m sqlite3 "C:\password-security-lab\users-v2.db"
```

Trong dấu nhắc `sqlite>`, có thể kiểm tra:

```sql
SELECT id, username, created_at, last_login_at, status, auth_version FROM users;
SELECT id, user_id, event_type, occurred_at, status FROM security_events ORDER BY id DESC LIMIT 10;
```

`.quit` để thoát. Không gõ lệnh PowerShell tại dấu nhắc SQLite. Nếu dùng `users.db` tương đối khi đang ở `C:\Users\ADMIN`, có thể mở/tạo nhầm một file rỗng ở thư mục đó.

Hướng dẫn tạo/đối chiếu certificate và giải thích TLS nằm trong [https-local.md](https-local.md).

## 18. Kiểm thử và demo để chuẩn bị ảnh minh chứng

Các test Blue Team dùng database và bí mật tạm. Không nhập mật khẩu thật hoặc pepper thật vào test. Chạy bằng đúng Python của `.venv`:

```powershell
& $pythonExe -B -m unittest discover -s tests -p test_login.py -v
& $pythonExe -B -m unittest discover -s tests -p test_account_v2.py -v
& $pythonExe -B -m unittest discover -s tests -p test_https.py -v
```

`test_https.py` cần OpenSSL để tạo certificate tạm và kiểm tra TLS thật; thiếu công cụ có thể bỏ qua phần này. Test client Flask kiểm tra route/session, không tự chứng minh browser đã tin certificate. Bộ test dataset Red Team độc lập; các file CRLF trong Windows có thể không đáp ứng yêu cầu LF của test dataset. Không sinh lại hash chỉ để sửa định dạng file và không sửa dữ liệu thực nghiệm trong đợt V2.

Ma trận cần đối chiếu khi kiểm tra:

| Nhóm | Tình huống |
| --- | --- |
| Register | Hợp lệ, trùng username, dưới 15/quá 128, mật khẩu phổ biến, xác nhận sai, khoảng trắng/Unicode. |
| Login | Đúng/sai, username không tồn tại, lỗi thống nhất, tài khoản V1 có mật khẩu ngắn. |
| Limiter | 5/60, nguồn 20/60, hết hạn thử lại, login đúng xóa đúng cặp, IP header không vượt giới hạn, request đồng thời. |
| Tài khoản | Chưa login, disabled, version cũ, thử thay `?user_id=` để xem người khác. |
| Change Password | Mật khẩu hiện tại sai, policy sai, thành công, salt mới, cũ thất bại/mới thành công, cookie cũ bị từ chối. |
| Session/form | Logout POST, thiếu/sai CSRF, no-store, cookie Secure/HttpOnly/Lax và giới hạn kích thước form. |
| Database/log | Không lưu password/pepper, event đúng user, lịch sử cách ly, import giữ nguyên V1 và từ chối nhập đè. |
| TLS/UI | Chấp nhận đúng certificate lab, tải trang khi có kết nối mở sẵn, desktop/mobile và thông báo dễ đọc. |

Kết quả kiểm tra thực tế ngày 28/11/2026:

- Trước và sau đợt đơn giản hóa cuối đều chạy cùng 61 test Blue Team và đều pass. Các test dùng database và bí mật tạm:

| Nhóm | Trước đơn giản hóa | Sau đơn giản hóa |
| --- | ---: | ---: |
| `test_login.py` | 26 pass | 26 pass |
| `test_https.py` | 3 pass | 3 pass |
| `test_account_v2.py` | 32 pass | 32 pass |
| **Tổng Blue Team** | **61 pass** | **61 pass** |

- Chrome qua HTTPS đã chạy đăng ký, đăng nhập, đổi mật khẩu, thử mật khẩu cũ/mới, gửi lại cookie cũ và đăng xuất. Cookie cũ bị từ chối sau đổi mật khẩu.
- Chính sách mật khẩu backend được kiểm tra cả khi bỏ qua kiểm tra HTML; bố cục được xem ở 1440px và 320px. Sau khi giới hạn hết hạn theo thời gian thật, Chrome đăng nhập được lại.
- 5 tài khoản thật chỉ được kiểm tra chuyển nguyên vẹn ID/username/hash; không tuyên bố đã thử mật khẩu thật của từng tài khoản vì không biết password/pepper của người vận hành.
- Bộ test dataset ở baseline có lỗi CRLF/LF trong working tree Windows. Dữ liệu, hash, script và test Red Team được giữ nguyên; không lấy kết quả 61 test Blue Team để tuyên bố toàn bộ project PASS.

Kịch bản demo khoảng 5–10 phút, chỉ dùng dữ liệu tổng hợp:

1. Mở trang Register, chụp bố cục và dòng policy. Thử một mật khẩu quá ngắn để chụp thông báo backend.
2. Đăng ký một username demo riêng với cụm mật khẩu tổng hợp từ 15 ký tự trở lên. Chụp thông báo thành công ở login.
3. Login đúng, chụp trang quản lý: username, ngày tạo, trạng thái, lần login và lịch sử của tài khoản đó.
4. Logout, gửi sai 5 lần cho cùng username/IP rồi thêm lần nữa. Chụp thông báo hạn chế/HTTP 429; đợi đủ thời gian theo `Retry-After` rồi login đúng.
5. Đổi mật khẩu: minh họa sai mật khẩu hiện tại trước, sau đó đổi đúng sang cụm mật khẩu mới. Chụp thông báo yêu cầu login lại.
6. Chứng minh mật khẩu cũ thất bại và mới thành công; xem sự kiện đổi mật khẩu trong lịch sử. Các lần thử demo này cũng chịu limiter.
7. Nếu cần chứng minh thu hồi phiên, login cùng tài khoản ở hai browser/profile trước khi đổi. Sau đổi tại browser A, mở lại trang tài khoản ở browser B để thấy yêu cầu login lại.
8. Chụp DevTools thuộc tính cookie `secure_login_v2`; không chụp giá trị cookie, CSRF token, secret hoặc private key. Certificate có thể xem vì là thông tin công khai.

Đây là hướng dẫn chuẩn bị ảnh, không khẳng định đã chụp các ảnh minh chứng mới cho báo cáo.

## 19. Giới hạn hiện tại và vai trò AI

Ứng dụng dùng Flask development server, certificate tự ký và SQLite local; chưa qua đánh giá production, kiểm thử tải lớn hoặc đánh giá bảo mật độc lập. Không có MFA, quên/đặt lại mật khẩu, email/SMS, OAuth/JWT, phân quyền quản trị hoặc dịch vụ xác thực ngoài. Các chức năng này nằm ngoài phạm vi yêu cầu.

Danh sách mật khẩu phổ biến còn nhỏ; limiter không ngăn hoàn toàn tấn công phân tán hoặc DoS. Chưa có chính sách lưu trữ/xóa log dài hạn. Username/IP trong bảng giới hạn là dữ liệu cần được quản lý khi đưa ra khỏi lab. Đổi pepper hiện không có quy trình chuyển hash tự động; phải bảo quản pepper đúng.

Trong demo local, các browser thường cùng có IP `127.0.0.1`, nên cùng chia sẻ ngưỡng 20 lượt thất bại/đang xử lý mỗi 60 giây theo nguồn, dù username khác nhau.

Logout thông thường chỉ xóa phiên hiện tại, không thu hồi ngay cookie đã bị sao chép. Đổi mật khẩu tăng `auth_version` nên phiên version cũ bị từ chối khi kiểm tra quyền truy cập tiếp theo. Chữ ký session có hạn tuổi 30 phút nhưng không mã hóa dữ liệu cookie. `no-store` và HttpOnly hỗ trợ bảo vệ, không làm lộ lọt trên máy người dùng trở nên bất khả thi.

AI đã hỗ trợ đề xuất cấu trúc, viết/tái cấu trúc mã nguồn, xây dựng test, soạn tài liệu và kiểm tra bằng công cụ. Nhóm cung cấp yêu cầu, phản hồi, phạm vi và quyết định sử dụng. Không nên mô tả sản phẩm là được viết hoàn toàn thủ công hoặc coi kết quả AI là bằng chứng bảo mật. Khi bảo vệ, cần tự chạy lại demo, đối chiếu test và giải thích được từng hàm bằng dữ liệu vào/ra của nó. Không bịa số đo, ảnh hoặc kết quả kiểm thử chưa thực hiện.

## 20. Câu hỏi giảng viên có thể đặt ra

1. **Sản phẩm chính là gì?** Module xác thực và quản lý tài khoản local; thực nghiệm hash hỗ trợ lựa chọn/đánh giá cơ chế, không phải hai sản phẩm độc lập.
2. **Tại sao tách `database.py` và `security.py`?** Route giữ thứ tự nghiệp vụ dễ đọc; SQL và hash được dùng lại, không sao chép logic ở nhiều route.
3. **Vì sao vẫn có hai class?** Chúng mở rộng hai lớp của thư viện TLS/server để tránh kẹt handshake và đặt timeout; nghiệp vụ sử dụng hàm thông thường.
4. **Password có được ghi vào SQLite không?** `create_user()` và `change_password()` chỉ nhận hash; password/pepper không có cột riêng và không được ghi log.
5. **Salt lấy ở đâu?** `argon2-cffi` tự sinh khi `hash_password()` gọi `PasswordHasher.hash()`; salt nằm trong chuỗi Argon2id.
6. **Pepper khác salt thế nào?** Salt riêng từng hash và công khai; pepper là bí mật môi trường dùng khi hash/verify, không lưu cùng DB.
7. **Nếu đổi pepper tùy ý thì sao?** Hash cũ cần pepper cũ, nên verify thất bại; chuyển database không giải quyết việc mất pepper.
8. **Cost đang dùng là gì?** `argon2_config.json` đặt 65536 KiB, t=3, p=4; verify hash cũ đọc cost đã nằm trong hash đó.
9. **Tại sao dùng `DUMMY_HASH`?** Username không tồn tại vẫn thực hiện verify để giảm chênh lệch xử lý; đồng thời dùng lỗi login chung.
10. **Tại sao policy là 15–128 và không ép ký hiệu?** Ưu tiên độ dài cho xác thực một yếu tố, hỗ trợ cụm mật khẩu; policy có backend và blocklist nhỏ. Đây chỉ là thiết kế lab có tham khảo NIST.
11. **Mật khẩu có khoảng trắng có bị cắt không?** Không; `strip()` chỉ dùng kiểm tra toàn khoảng trắng. Hash/verify nhận chuỗi gốc.
12. **Tài khoản V1 có mất không?** V1 được giữ riêng; nhập ID/username/hash vào V2 rỗng, không rehash hoặc tự đoán ngày tạo.
13. **Tại sao giới hạn cần transaction?** Nếu nhiều request cùng đếm rồi mới ghi, chúng có thể cùng lọt. `BEGIN IMMEDIATE` giúp đếm và đặt chỗ là một bước nguyên tử.
14. **Tại sao không dùng `X-Forwarded-For`?** Lab kết nối trực tiếp Flask, client có thể tự gửi header đó. App dùng `request.remote_addr`.
15. **Tại sao giới hạn theo cặp và theo IP?** Cặp giảm thử nhiều password vào một tài khoản; ngưỡng IP hạn chế đổi username liên tục. Không khóa tài khoản vĩnh viễn cho mọi nguồn.
16. **Đổi mật khẩu xử lý browser khác thế nào?** DB tăng `auth_version`; cookie cũ có version thấp hơn bị `get_current_user()` từ chối ở lần truy cập được kiểm tra tiếp theo.
17. **Logout có giống đổi mật khẩu không?** Không. Logout xóa phiên hiện tại và ghi log; không tăng version để thu hồi các cookie khác.
18. **Tại sao không xem được lịch sử người khác bằng URL?** `home()` lấy ID từ session đã kiểm tra, không lấy `user_id` từ query string; SQL lọc bằng chính ID đó.
19. **HTTPS và Argon2id có thay nhau được không?** Không. HTTPS bảo vệ dữ liệu khi truyền; Argon2id/salt/pepper bảo vệ bản lưu khi xử lý và lưu password.
20. **Có thể khẳng định ứng dụng an toàn tuyệt đối hoặc đạt production không?** Không. Phạm vi là local lab; còn giới hạn về blocklist, tải, tấn công phân tán, log, cookie replay và kiểm chứng độc lập đã nêu ở mục 19.
