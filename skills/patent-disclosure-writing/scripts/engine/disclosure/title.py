import re


MAX_TITLE_CHARS = 120
FORBIDDEN_TITLE_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
WINDOWS_RESERVED_NAMES = {
    "CON",
    "PRN",
    "AUX",
    "NUL",
    *{f"COM{index}" for index in range(1, 10)},
    *{f"LPT{index}" for index in range(1, 10)},
}


def validate_disclosure_title(title: str) -> None:
    if not title or title != title.strip():
        raise ValueError("标题不能为空，且首尾不能包含空格")
    if len(title) > MAX_TITLE_CHARS:
        raise ValueError(f"标题不得超过 {MAX_TITLE_CHARS} 个字符：{title}")
    if FORBIDDEN_TITLE_CHARS.search(title):
        raise ValueError(f"标题包含 Windows 文件名非法字符：{title}")
    if title.endswith((".", " ")):
        raise ValueError(f"标题不能以句点或空格结尾：{title}")
    if title.split(".", 1)[0].rstrip().upper() in WINDOWS_RESERVED_NAMES:
        raise ValueError(f"标题不能使用 Windows 保留名称：{title}")
    if title.endswith("技术交底书"):
        raise ValueError(f"标题不应包含“技术交底书”后缀：{title}")
