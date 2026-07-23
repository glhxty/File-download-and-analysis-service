"""Подсчёт частоты цифр по выбранным файлам."""
import db

DIGITS = [str(d) for d in range(10)]


def _count_digits(text: str) -> dict[str, int]:
    counts = {d: 0 for d in DIGITS}
    for ch in text:
        if ch in counts:
            counts[ch] += 1
    return counts


def calculate(names: list[str]) -> dict:
    """Вернуть общую и пофайловую статистику цифр по заданным именам."""
    contents = db.get_contents(names)
    per_file = []
    total = {d: 0 for d in DIGITS}
    missing = []

    for name in names:
        text = contents.get(name)
        if text is None:
            missing.append(name)
            continue
        counts = _count_digits(text)
        for d in DIGITS:
            total[d] += counts[d]
        per_file.append({
            "name": name,
            "length": len(text),
            "counts": counts,
        })

    return {
        "digits": DIGITS,
        "total": total,
        "grand_total": sum(total.values()),
        "files_count": len(per_file),
        "per_file": per_file,
        "missing": missing,
    }
