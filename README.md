# Password Security Lab

Bài tập lớn Cơ sở An toàn thông tin, nhóm 7 — **Ứng dụng xác thực người dùng và bảo mật mật khẩu**.
Ứng dụng đăng ký/đăng nhập local (Blue Team) là sản phẩm trung tâm. Phần thực nghiệm hỗ trợ tìm hiểu MD5, bcrypt, Argon2id, PBKDF2-HMAC-SHA256 và scrypt với ba mật khẩu tổng hợp và một wordlist.

## Cấu trúc project

| Vị trí | Nội dung |
| --- | --- |
| `src/` | Flask, giao diện HTML/CSS, khởi tạo SQLite và cấu hình Argon2id Blue Team. |
| `scripts/create_demo_user.py` | Tạo tài khoản demo cho Blue Team. |
| `scripts/generate_dataset.py`, `scripts/generate_hashes.py` | Sinh dữ liệu tổng hợp và 15 hash thực nghiệm. |
| `data/` | `wordlist.txt`, `targets.txt`, `targets_metadata.csv` và `hashes/`. |
| `lab/setup.md` | Hướng dẫn dataset, định dạng và tham số hash thực nghiệm. |
| `lab/evidence/` | Các ảnh minh chứng thực nghiệm hiện có của nhóm. |
| `docs/blue-team-v2-guide.md`, `docs/https-local.md`, `tests/` | Học mã nguồn V2, chạy TLS và kiểm thử. |

## Cài đặt Python

Môi trường đã dùng: Windows 11, Python **3.14.7**.
Tại thư mục gốc, tạo `.venv` một lần nếu chưa có, rồi cài dependency:

```powershell
cd C:\password-security-lab
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt -r scripts/requirements-redteam.txt
```

`requirements.txt` chứa Flask/argon2-cffi; `scripts/requirements-redteam.txt` chứa bcrypt/argon2-cffi.
Nếu không dùng được `py`, dùng đường dẫn đến Python cài trên máy.
Muốn gõ ngắn, kích hoạt `.\.venv\Scripts\Activate.ps1` rồi dùng `python` thay đường dẫn dài.
Hashcat/PoCL cài riêng trên Kali; không sao chép `.venv` Windows sang VM.

## Blue Team V2

[Hướng dẫn học mã nguồn và bảo vệ Blue Team V2](docs/blue-team-v2-guide.md) giải thích kiến trúc, database, từng route/hàm, luồng dữ liệu, cơ chế bảo mật, giới hạn và kịch bản demo.

### Chức năng và cấu trúc

- Register kiểm tra username, xác nhận và policy mật khẩu mới **15–128 ký tự**; cho phép khoảng trắng/ký tự in được, không tự sửa password; từ chối một danh sách mật khẩu phổ biến nhỏ.
- Login có thông báo lỗi thống nhất, DUMMY_HASH, giới hạn **5 lượt/cặp username + IP trong 60 giây** và **20 lượt/nguồn IP trong 60 giây**.
- `/home` hoặc `/account` hiển thị tài khoản và 10 sự kiện bảo mật gần nhất của chính người đang đăng nhập.
- Change Password xác minh mật khẩu hiện tại, áp dụng policy mới, tạo salt/hash mới và yêu cầu login lại. `auth_version` làm cookie cũ bị từ chối khi truy cập trang được bảo vệ tiếp theo.
- Logout dùng POST, ghi sự kiện và xóa phiên hiện tại; không tuyên bố thu hồi mọi cookie chỉ bằng logout.
- Giữ HTTPS local, SQL có tham số, CSRF, cookie `secure_login_v2` có `Secure`, `HttpOnly`, `SameSite=Lax`, hạn tuổi chữ ký 30 phút và trang động `no-store`.

`app.py` chứa route; `database.py` chỉ chứa SQL/nhật ký/limiter dùng khi chạy web; `init_db.py` giữ kiểm tra/tạo schema và nhập V1; `security.py` dùng chung hash/verify/policy/CSRF; `config.py` chứa đường dẫn/ngưỡng; `https_server.py` giữ xử lý TLS. Không dùng Blueprint, ORM hoặc frontend framework.

Salt được thư viện sinh ngẫu nhiên và nằm trong hash; pepper lấy từ `PASSWORD_PEPPER`, không lưu trong database.
Cấu hình ở `src/argon2_config.json` vẫn là **64 MiB, t=3, p=4**. Policy mới không cản việc login bằng mật khẩu ngắn của tài khoản V1 đã được nhập.

### Database V2 và bảo toàn tài khoản V1

Ứng dụng V2 dùng **`users-v2.db`**, gồm `users`, `security_events`, `login_attempts`. File `users.db` của V1 được giữ nguyên; bản sao lưu local nằm trong `backups/users-v1-before-v2-*.db`. Các database/bản sao lưu không đưa vào Git.

Khởi tạo hoặc kiểm tra schema V2 mà không xóa dữ liệu đang có:

```powershell
$pythonExe = (Resolve-Path ".\.venv\Scripts\python.exe").Path
& $pythonExe src\init_db.py
```

Chỉ khi V2 còn rỗng và muốn chuyển tài khoản V1, dùng:

```powershell
& $pythonExe src\init_db.py --import-legacy
```

Nếu đã chuyển tài khoản trong lần nâng cấp này thì **bỏ qua lệnh nhập**. Lệnh nhập giữ ID/username/hash, đọc V1 ở chế độ chỉ đọc và từ chối nhập đè V2 có dữ liệu. V1 không có ngày tạo tài khoản nên tài khoản nhập hiển thị “V1 chưa ghi nhận”.

### Chạy ứng dụng HTTPS

Nếu đã có tài khoản hoặc nhập hash V1, cấp lại **đúng pepper cũ** và khóa session đã lưu riêng. App không tự đọc `.env`; các biến môi trường chỉ tồn tại trong terminal hiện tại. Không sinh pepper mới cho hash cũ.

**Chỉ với môi trường hoàn toàn mới chưa có tài khoản/hash cần giữ**, có thể sinh bí mật một lần:

```powershell
$env:PASSWORD_PEPPER = & $pythonExe -c "import secrets; print(secrets.token_hex(32))"
$env:FLASK_SECRET_KEY = & $pythonExe -c "import secrets; print(secrets.token_hex(32))"
```

Tạo certificate/private key ngoài repository theo [hướng dẫn HTTPS](docs/https-local.md#2-tạo-certificate-và-private-key-một-lần); nếu hai file cũ vẫn còn thì dùng lại. Chạy trong terminal đã có đúng pepper và secret key:

```powershell
$tlsDir = Join-Path $env:LOCALAPPDATA "SecureLoginLab\tls"
$env:TLS_CERT_FILE = Join-Path $tlsDir "local.crt"
$env:TLS_KEY_FILE = Join-Path $tlsDir "local.key"
& $pythonExe src\app.py
```

Mở **https://127.0.0.1:5000/**. Browser cảnh báo certificate tự ký: chỉ tiếp tục với certificate lab do mình tạo.
Thử **Register → Login → Quản lý tài khoản → Change Password → Login lại → Logout**; `Ctrl+C` để dừng.
Dùng `src/app.py` để kiểm tra schema và áp dụng TLS; `flask run` thông thường không chạy đường khởi động này.

`create_demo_user.py` tạo tài khoản `demo` trong V2 bằng policy và helper hash chung, không bắt buộc khi dùng Register.
Đổi pepper làm hash cũ không khớp; đổi secret key làm các cookie ký bằng khóa cũ không hợp lệ.

## Thực nghiệm so sánh hash

Bộ dữ liệu gồm 1.000 ứng viên khác nhau và ba mật khẩu mục tiêu tổng hợp: hai mục tiêu ở dòng 25 và 650 của wordlist, mục tiêu còn lại không có trong wordlist. Mỗi mục tiêu được băm bằng MD5, bcrypt, Argon2id, PBKDF2-HMAC-SHA256 và scrypt: tổng cộng **15 hash**. Dòng n của mỗi file hash tương ứng dòng n trong `targets.txt`.

| Thuật toán | Tham số thực nghiệm | Mode Hashcat |
| --- | --- | --- |
| MD5 | Không salt; chỉ để minh họa | 0 |
| bcrypt | Cost 10, salt 16 byte | 3200 |
| Argon2id | 64 MiB, t=3, p=4, salt 16 byte | 34000, từ Hashcat 7.0 |
| PBKDF2-HMAC-SHA256 | 600.000 vòng, salt 16 byte | 10900 |
| scrypt | N=131072, r=8, p=1, salt 16 byte | 8900 |

File Argon2id của bộ dữ liệu là `data/hashes/argon2id-p4.txt`. PBKDF2 và scrypt theo [khuyến nghị OWASP](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html). Định dạng và căn cứ tham số có tại [hướng dẫn thực nghiệm](lab/setup.md). Ứng dụng và thực nghiệm cùng dùng cấu hình Argon2id 64 MiB, t=3, p=4; ứng dụng có pepper còn thực nghiệm không dùng pepper.

Dữ liệu đã có sẵn. Khi **chủ động ghi đè**, có thể sinh lại:

```powershell
.\.venv\Scripts\python.exe scripts/generate_dataset.py
.\.venv\Scripts\python.exe scripts/generate_hashes.py
```

Nếu chỉ muốn tạo lại hash từ ba mục tiêu hiện có, chỉ chạy lệnh thứ hai. Script hash ghi đè cả năm file; salt ngẫu nhiên làm hash có salt thay đổi. Giữ bộ hash cũ nếu cần đối chiếu ảnh thực nghiệm cũ.

Các ảnh tại `lab/evidence/` là minh chứng thực nghiệm hiện có của nhóm. Cần đối chiếu từng ảnh với đúng bộ hash và phiên chạy tương ứng trước khi sử dụng. Không suy ra thuật toán mạnh nhất chỉ từ số mật khẩu tìm được trong một thử nghiệm nhỏ; kết quả còn phụ thuộc dữ liệu và cấu hình. Argon2id được chọn cho ứng dụng vì là thuật toán lưu mật khẩu có thể điều chỉnh chi phí tính toán và bộ nhớ.

## Kiểm thử

Sau khi cài cả hai file requirements, chạy tại thư mục gốc:

```powershell
.\.venv\Scripts\python.exe -B -m unittest discover -s tests -v
```

Test Blue Team dùng database và secret tạm. Test dataset kiểm tra thứ tự, 15 hash, salt và xác minh mật khẩu đúng/sai. Một số test HTTPS cần OpenSSL. Không dùng database thật để test.

## Giới hạn

Chỉ dùng mật khẩu tổng hợp do nhóm tạo trong lab được phép. Flask development server và certificate tự ký phục vụ local, không phải cấu hình production. Không đưa database, pepper, khóa session hay private key vào Git.

Lịch sử triển khai: [CHANGELOG.md](CHANGELOG.md).
