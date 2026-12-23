#!/usr/bin/env python3
"""把模板里的 @@NAME@@ 换成 values.env 里的值，输出到 build/。

用法：python3 scripts/render.py [values.env] [build]
缺变量、还留着 CHANGE_ME 都会直接报错退出，不会生成半成品。
"""
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIRS = ("mac", "vm", "host", "relay")


def load(path):
    values = {}
    for n, line in enumerate(path.read_text().splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        key, sep, value = line.partition("=")
        if not sep:
            sys.exit(f"{path}:{n}: 不是 KEY=VALUE")
        values[key.strip()] = value.strip()
    return values


def main():
    env = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "values.env"
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "build"
    if not env.exists():
        sys.exit(f"没有 {env}，先 cp values.example.env values.env 再改")
    values = load(env)
    todo = sorted(k for k, v in values.items() if "CHANGE_ME" in v)
    if todo:
        sys.exit("这些值还没改：" + ", ".join(todo))

    rendered, missing = {}, set()
    for d in DIRS:
        for src in sorted((ROOT / d).rglob("*")):
            if not src.is_file() or src.name == ".DS_Store":
                continue
            text = src.read_text()
            missing |= set(re.findall(r"@@([A-Z0-9_]+)@@", text)) - values.keys()
            rendered[src] = re.sub(r"@@([A-Z0-9_]+)@@", lambda m: values.get(m[1], m[0]), text)
    if missing:
        sys.exit("缺变量：" + ", ".join(sorted(missing)))

    for src, text in rendered.items():
        dst = out / src.relative_to(ROOT)
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(text)
        shutil.copymode(src, dst)
        # 渲染结果带凭据，只给自己读
        dst.chmod(dst.stat().st_mode & 0o700)
    print(f"已写入 {out}（{len(rendered)} 个文件）")


if __name__ == "__main__":
    main()
