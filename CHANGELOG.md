# Changelog

Các mốc dưới đây dựa trên commit thực tế trong lịch sử dẫn tới nhánh `feature/hash-lab`, đến `2290057`. Ngày lấy theo Git, múi giờ +07:00; đây là ngày commit, không nhất thiết trùng thời điểm chụp ảnh/chạy thí nghiệm. Chưa có số phiên bản phát hành riêng.

Lịch sử ở các nhánh khác chưa được merge vào nhánh này không được ghi nhận như tính năng đã triển khai ở đây.

Nhánh chính thức hiện tại là `develop`. Các mô tả Rules/Mask trong những commit cũ bên dưới chỉ ghi lại lịch sử; chúng đã được loại khỏi phạm vi hiện tại.

## Chưa phát hành

- Đồng bộ cấu hình thực nghiệm Argon2id `m=65536 KiB`, `t=3`, `p=4` và tên file `argon2id-p4.txt`; giữ nguyên các hash và ảnh hiện có.
- Ở đợt thu gọn thực nghiệm V2 ban đầu, giữ ba mục tiêu và wordlist 1.000 ứng viên, mở rộng lên năm thuật toán và 15 hash; khi đó giữ nguyên chín hash cũ.
- Đơn giản hóa hai script sinh dữ liệu và hash; bổ sung kiểm thử PBKDF2, scrypt, salt và xử lý khác biệt kết thúc dòng.
- Xóa các script, kết quả và hướng dẫn đo hiệu năng cũ; giữ nguyên `src/argon2_config.json` và mã nguồn ứng dụng.

### Blue Team V2 — 28/11/2026

- Tách cấu hình, SQL, bảo mật và TLS khỏi các route; dùng hàm tuần tự, không thêm Blueprint, ORM hoặc frontend framework.
- Thêm trang quản lý tài khoản, đổi mật khẩu, policy 15–128 ký tự, giới hạn xác thực bằng SQLite và nhật ký cá nhân.
- Dùng `users-v2.db` riêng; sao lưu và giữ nguyên `users.db`, nhập đúng ID/username/hash của 5 tài khoản V1. Không suy đoán ngày tạo tài khoản cũ.
- Đổi mật khẩu tăng `auth_version` để từ chối cookie cũ ở lần kiểm tra quyền truy cập tiếp theo; logout thông thường chỉ xóa phiên hiện tại.
- Kiểm tra 61 test Blue Team thành công và thao tác Chrome HTTPS trên database tạm. Lỗi CRLF/LF của test dataset có sẵn từ baseline và không được sửa bằng cách đổi dữ liệu thực nghiệm.
- Thêm tài liệu học mã nguồn, luồng demo và giới hạn bảo mật tại `docs/blue-team-v2-guide.md`. Chưa commit hoặc phát hành V2.

## 2026-11-09

- `2290057` — `chore: remove unused users file`: xóa file `users` rỗng, không phải database `users.db`.
- `0c30cc7` — `fix: update Bcrypt and Argon2id`: cập nhật/sắp xếp evidence bcrypt và Argon2id, đổi tên ảnh Rules, bổ sung ảnh Mask; cập nhật CSV benchmark và biểu đồ. Ảnh kết quả Argon2id mới ghi nhận 2/3 hash tìm mới; ảnh khởi tạo lượt cũ có potfile vẫn được giữ riêng.
- `40959da` — `feat: complete hashing benchmark`: thêm benchmark hashing time/cost tuning MD5, bcrypt, Argon2id và script vẽ riêng; lưu `benchmark_summary.csv`, `cost_trends.png`; thêm matplotlib, hướng dẫn benchmark và ảnh Rules. Phiên bản đã commit dùng vòng lặp đơn giản, không có benchmark verify hoặc hệ thống metadata/timestamp.

## 2026-11-06

- `269425c` — `docs: add hashcat craking evidence`: bổ sung các ảnh Hashcat Wordlist cho MD5, bcrypt và Argon2id. Một số tên/nội dung ảnh được cập nhật sau đó; xem phạm vi hiện tại trong [lab/setup.md](lab/setup.md).

## 2026-11-04

- `1b39079` — `feat: add synthetic password dataset and hash generation`: tạo wordlist 1.000 mật khẩu tổng hợp, ba mục tiêu, metadata, chín hash MD5/bcrypt/Argon2id; thêm hai script sinh dữ liệu/hash, dependency Red Team, hướng dẫn và test dataset.

## 2026-10-28

- `2812fc4` — merge PR #2 từ `feature/database`: tích hợp Blue Team vào `develop`. Đây là merge đã có trong lịch sử, không phải merge Red Team.

## 2026-10-24

- `ef1fed0` — `feat: add HTTPS support and improve secure login UI`: bổ sung HTTPS local bằng certificate/private key bên ngoài repository, xử lý TLS handshake trong worker và timeout; cải thiện giao diện Register/Login/Home; thêm hướng dẫn TLS và kiểm thử HTTPS.

## 2026-10-22

- `0b74dc4` — `feat: complete secure login with Argon2id`: hoàn thiện Register/Login/Logout, session, CSRF, truy vấn SQL có tham số; Argon2id + salt + pepper, cấu hình cost, script tạo tài khoản demo/tune cost và test đăng nhập.
- `db292d4` — `fix: correct gitignore`: chỉnh quy tắc ignore.
- `353d151` — `fix: ignore local database`: bỏ theo dõi `users.db` trong cây Git hiện tại và thêm quy tắc ignore database local.
- `c4d2845` — `feat: add initial database and login page`: tạo schema SQLite và trang đăng nhập ban đầu.
- `51b7f2c` — `lab: initialize project structure`: khởi tạo cấu trúc repository cùng các file nền tảng.

## Phạm vi phiên bản hiện tại

Module xác thực là sản phẩm trung tâm. Thực nghiệm hỗ trợ giải thích việc chọn Argon2id qua dữ liệu tổng hợp, năm thuật toán và wordlist; không kết luận sức mạnh chỉ từ số mật khẩu tìm được.

Xem [README](README.md) và [hướng dẫn thực nghiệm](lab/setup.md). Các mục bên trên là lịch sử, không phải hướng dẫn sử dụng phiên bản hiện tại.
