"""Tạo dữ liệu giả lập có thể sinh lại giống nhau cho bài thực nghiệm."""

import csv
import random
import string
from pathlib import Path


ROOT_DIR = Path(__file__).resolve().parent.parent

# Seed cố định giúp mỗi lần chạy tạo ra cùng dữ liệu và cùng thứ tự.
# random chỉ dùng cho dữ liệu giả lập, không dùng để tạo mật khẩu thật hoặc salt.
SEED = 7007
GROUP_SIZES = {"easy": 400, "medium": 350, "harder": 250}
WORDS = (
    "moon", "sun", "star", "cloud", "rain", "wind", "river", "ocean",
    "stone", "leaf", "tree", "moss", "fern", "reed", "rose", "iris",
    "cedar", "maple", "coral", "amber",
)
SYMBOLS = "!@#$%&*?"


def random_candidate(rng, length):
    """Tạo một chuỗi giả lập với chữ thường, chữ hoa, số và ký hiệu."""
    characters = []
    characters.append(rng.choice(string.ascii_lowercase))
    characters.append(rng.choice(string.ascii_uppercase))
    characters.append(rng.choice(string.digits))
    characters.append(rng.choice(SYMBOLS))

    alphabet = string.ascii_letters + string.digits + SYMBOLS
    for _ in range(length - 4):
        characters.append(rng.choice(alphabet))

    rng.shuffle(characters)
    return "".join(characters)


def build_dataset():
    """Trả về wordlist, ba mật khẩu mục tiêu và thông tin về các mục tiêu."""
    rng = random.Random(SEED)
    wordlist = []

    # Nhóm dễ: ghép tiền tố lab, một từ và số từ 00 đến 19.
    for word in WORDS:
        for number in range(20):
            candidate = f"lab{word}{number:02d}"
            wordlist.append(candidate)
    rng.shuffle(wordlist)

    # seen giúp kiểm tra trùng lặp; wordlist vẫn giữ nguyên thứ tự thêm vào.
    seen = set(wordlist)

    # Nhóm trung bình: hai từ viết hoa chữ đầu, bốn chữ số và một ký hiệu.
    added = 0
    while added < GROUP_SIZES["medium"]:
        first_word = rng.choice(WORDS).capitalize()
        second_word = rng.choice(WORDS).capitalize()
        number = rng.randrange(10000)
        symbol = rng.choice(SYMBOLS)
        candidate = first_word + second_word + f"{number:04d}" + symbol
        if candidate not in seen:
            seen.add(candidate)
            wordlist.append(candidate)
            added += 1

    # Nhóm khó hơn: chuỗi 18 ký tự giả lập, không trùng ứng viên đã có.
    added = 0
    while added < GROUP_SIZES["harder"]:
        candidate = random_candidate(rng, 18)
        if candidate not in seen:
            seen.add(candidate)
            wordlist.append(candidate)
            added += 1

    # Hai mục tiêu đầu nằm tại dòng 25 và 650 (đánh số dòng từ 1).
    # Mục tiêu thứ ba được tạo riêng và chắc chắn không có trong wordlist.
    absent_target = random_candidate(rng, 20)
    while absent_target in seen:
        absent_target = random_candidate(rng, 20)
    targets = [wordlist[24], wordlist[649], absent_target]

    metadata = [
        {"target_id": "target_1", "target_line": 1,
         "difficulty": "easy", "wordlist_line": 25},
        {"target_id": "target_2", "target_line": 2,
         "difficulty": "medium", "wordlist_line": 650},
        {"target_id": "target_3", "target_line": 3,
         "difficulty": "harder", "wordlist_line": ""},
    ]
    return wordlist, targets, metadata


def write_dataset(data_dir):
    """Sinh và ghi ba file dữ liệu vào thư mục được truyền vào."""
    data_dir = Path(data_dir)
    wordlist, targets, metadata = build_dataset()
    data_dir.mkdir(parents=True, exist_ok=True)

    # Mỗi mật khẩu nằm trên một dòng; dùng LF để kết quả có thể tái lập.
    wordlist_text = "\n".join(wordlist) + "\n"
    targets_text = "\n".join(targets) + "\n"
    (data_dir / "wordlist.txt").write_text(
        wordlist_text, encoding="utf-8", newline="\n"
    )
    (data_dir / "targets.txt").write_text(
        targets_text, encoding="utf-8", newline="\n"
    )

    # CSV mô tả nhóm và vị trí từng mục tiêu, không chứa hash.
    columns = ["target_id", "target_line", "difficulty", "wordlist_line"]
    with (data_dir / "targets_metadata.csv").open(
        "w", encoding="utf-8", newline=""
    ) as output:
        writer = csv.DictWriter(output, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        for row in metadata:
            writer.writerow(row)


def main():
    write_dataset(ROOT_DIR / "data")
    print(f"Created 1000 unique synthetic candidates and 3 targets (seed={SEED}).")
    print("Wordlist positions (1-based): target_1=25, target_2=650, target_3=absent.")
    print("Next: python scripts/generate_hashes.py (refresh hashes after inputs change).")


if __name__ == "__main__":
    main()
