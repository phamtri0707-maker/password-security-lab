# Thực nghiệm hash mật khẩu

Phần này hỗ trợ giải thích lựa chọn thuật toán cho module xác thực. Dữ liệu hoàn toàn tổng hợp: ba mật khẩu mục tiêu và một wordlist 1.000 ứng viên. Thực nghiệm gồm MD5, bcrypt, Argon2id, PBKDF2-HMAC-SHA256 và scrypt. MD5 chỉ để minh họa, không phù hợp lưu mật khẩu.

## Chuẩn bị

Trong PowerShell ở thư mục gốc của dự án:

```powershell
cd C:\password-security-lab
py -3.14 -m venv .venv  # Chỉ cần nếu chưa có .venv
.\.venv\Scripts\python.exe -m pip install -r scripts/requirements-redteam.txt
```

`bcrypt` và `argon2-cffi` là thư viện ngoài; PBKDF2 và scrypt dùng `hashlib` có sẵn trong Python. Phần này không đọc database, pepper hoặc cấu hình Argon2id của ứng dụng.

## Dataset và cách sinh lại

`data/targets.txt` có ba mục tiêu. Mục tiêu thứ nhất và thứ hai ở dòng 25 và 650 của `data/wordlist.txt`; mục tiêu thứ ba không nằm trong wordlist. `targets_metadata.csv` mô tả nhóm và vị trí mục tiêu. Wordlist có 1.000 dòng khác nhau. Script `generate_dataset.py` dùng seed `7007` để tạo lại thứ tự; seed này chỉ để tái lập dataset tổng hợp, không dùng sinh salt mật mã.

Dữ liệu đã có sẵn. **Chỉ chạy khi muốn ghi đè các file dataset và hash**:

```powershell
.\.venv\Scripts\python.exe scripts/generate_dataset.py
.\.venv\Scripts\python.exe scripts/generate_hashes.py
```

Nếu chỉ cần tạo hash mới từ `targets.txt`, chạy riêng lệnh thứ hai. Script hash ghi đè cả năm file; salt ngẫu nhiên làm hash có salt thay đổi. Lưu lại bộ cũ trước khi sinh lại nếu cần đối chiếu các ảnh thực nghiệm cũ. Dataset có thể tái lập về nội dung và thứ tự, nhưng ký tự kết thúc dòng có thể khác giữa Windows và hệ khác.

Năm file trong `data/hashes/` là `md5.txt`, `bcrypt.txt`, `argon2id-p4.txt`, `pbkdf2.txt` và `scrypt.txt`. Mỗi file chứa ba dòng; dòng thứ nhất, thứ hai, thứ ba tương ứng với cùng dòng trong `targets.txt`. Tổng cộng có 15 hash. Không có header hoặc mật khẩu gốc trong file hash.

## Đọc hai script theo thứ tự

Trong `generate_dataset.py`:

- `random_candidate(rng, length)` ghép chữ, số và ký hiệu để tạo một ứng viên tổng hợp.
- `build_dataset()` tạo 400 ứng viên nhóm dễ, 350 nhóm trung bình và 250 nhóm khó hơn; kiểm tra trùng, chọn ba mục tiêu và trả về wordlist, mục tiêu, metadata. Cùng seed sẽ tái lập các bước chọn và thứ tự.
- `write_dataset(data_dir)` gọi `build_dataset()`, rồi ghi ba kết quả thành file. `main()` chọn thư mục `data/` của dự án và gọi hàm ghi.

Trong `generate_hashes.py`:

- `read_targets(path)` đọc từng dòng rồi gọi `validate_targets()` kiểm tra đủ ba mật khẩu khác nhau, không rỗng và không vượt giới hạn 72 byte của bcrypt.
- Các hàm `hash_md5`, `hash_bcrypt`, `hash_argon2id`, `hash_pbkdf2`, `hash_scrypt` lần lượt nhận một mật khẩu và trả về một dòng hash. Các thuật toán có salt tạo salt mới bằng thư viện mật mã; PBKDF2 và scrypt lưu thêm salt và tham số trong dòng kết quả.
- `generate_hashes(targets)` gọi năm hàm trên cho từng mật khẩu theo đúng thứ tự. `write_hashes(data_dir)` đọc mục tiêu, tạo và kiểm tra kết quả trước, sau đó ghi năm file. `main()` gọi hàm ghi với thư mục của dự án.

Các phép mật mã do `hashlib`, `bcrypt` và `argon2-cffi` thực hiện. Script không tự viết lại thuật toán. Test kiểm tra lại cả mật khẩu đúng và sai.

## Cấu hình và định dạng

Salt là dữ liệu ngẫu nhiên công khai gắn với mỗi hash; nó không phải pepper. Ngoài MD5 không có salt, mỗi thuật toán tạo salt riêng cho từng mật khẩu. Đầu ra PBKDF2 và scrypt dài 32 byte; `base64` chỉ biến byte thành văn bản, không phải mã hóa bảo mật.

| Thuật toán | Cấu hình trong bộ thực nghiệm | Dạng một dòng | Hashcat |
| --- | --- | --- | --- |
| MD5 | digest 16 byte, không salt | 32 ký tự hex | mode `0` |
| bcrypt | cost 10, salt 16 byte | `$2b$10$...` | mode `3200` |
| Argon2id | version 19, 64 MiB, t=3, p=4; salt 16 byte | `$argon2id$v=19$m=65536,t=3,p=4$...` | mode `34000`, Hashcat từ 7.0 |
| PBKDF2-HMAC-SHA256 | 600.000 vòng, salt 16 byte, đầu ra 32 byte | `sha256:600000:<salt-base64>:<hash-base64>` | mode `10900` |
| scrypt | N=131072 (2^17), r=8, p=1; salt 16 byte, đầu ra 32 byte | `SCRYPT:131072:8:1:<salt-base64>:<hash-base64>` | mode `8900` |

PBKDF2 và scrypt chọn theo [OWASP Password Storage Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html). scrypt cần khoảng 128 MiB RAM mỗi phép; `maxmem` trong script là giới hạn 256 MiB để OpenSSL cho phép cấp phát, không phải cost của hash. Argon2id thực nghiệm và ứng dụng cùng dùng `m=65536 KiB`, `t=3`, `p=4`; ứng dụng dùng thêm pepper, còn thực nghiệm không dùng pepper. Cấu hình ứng dụng nằm trong `src/argon2_config.json` và không bị thay đổi.

Định dạng/mode được đối chiếu với [ví dụ Hashcat chính thức](https://hashcat.net/wiki/doku.php?id=example_hashes), cùng mã giải định dạng của Hashcat 7.1.2 cho [PBKDF2](https://github.com/hashcat/hashcat/blob/v7.1.2/src/modules/module_10900.c) và [scrypt](https://github.com/hashcat/hashcat/blob/v7.1.2/src/modules/module_08900.c); [ghi chú phát hành 7.0](https://github.com/hashcat/hashcat/blob/master/docs/releases_notes_v7.0.0.md) xác nhận hỗ trợ Argon2. Khi chạy thực nghiệm, cần dùng phiên bản và thiết bị có đủ hỗ trợ/tài nguyên; tham số scrypt cao có thể yêu cầu nhiều bộ nhớ GPU.

Theo mã nguồn mode 10900 của Hashcat 7.1.2, bộ đọc dùng 16 byte đầu của digest PBKDF2 để đối chiếu; file của lab vẫn lưu đủ 32 byte. Kiểm thử Python của dự án xác minh cả 32 byte. Nếu dùng kết quả Hashcat sau này, có thể dùng phép kiểm tra đầy đủ trong test để đối chiếu lại.

## Ý nghĩa thực nghiệm

Wordlist Attack thử lần lượt các ứng viên trong wordlist trên hash tổng hợp. Các ảnh tại `lab/evidence/` là minh chứng thực nghiệm hiện có của nhóm; cần đối chiếu từng ảnh với bộ hash và phiên chạy tương ứng trước khi sử dụng. Kết quả tìm được hay không phụ thuộc việc mật khẩu có trong wordlist, cấu hình, công cụ và điều kiện chạy. Không thể kết luận thuật toán mạnh nhất chỉ từ số mật khẩu tìm thấy trong ba mục tiêu.

Ứng dụng chọn Argon2id vì được thiết kế cho lưu mật khẩu và có chi phí bộ nhớ/tính toán điều chỉnh được; kết hợp salt và pepper, nó hỗ trợ bảo vệ hash khi database bị lộ. HTTPS bảo vệ thông tin trên đường truyền, có vai trò khác. Xem [hướng dẫn Blue Team](../docs/blue-team-v2-guide.md) để học luồng ứng dụng.

## Kiểm thử

```powershell
.\.venv\Scripts\python.exe -B -m unittest discover -s tests -v
```

Test dataset kiểm tra dữ liệu, thứ tự, số lượng, salt và xác minh mật khẩu đúng/sai cho năm thuật toán. Test dùng thư mục và database tạm; không cần thay đổi database thật. Chỉ dùng mật khẩu tổng hợp do nhóm tạo trong môi trường được phép.
