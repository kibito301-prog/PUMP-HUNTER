"""Reconstruye la carpeta app/ a partir de archivos planos app__bots__x.py -> app/bots/x.py"""
import os
import sys

src, dst = sys.argv[1], sys.argv[2]
count = 0
for name in sorted(os.listdir(src)):
    if name.startswith("app__") and name.endswith(".py"):
        rel = name.replace("__", "/")
        target = os.path.join(dst, rel)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with open(os.path.join(src, name), "rb") as f_in, open(target, "wb") as f_out:
            f_out.write(f_in.read())
        count += 1
for pkg in ("app", os.path.join("app", "bots")):
    os.makedirs(os.path.join(dst, pkg), exist_ok=True)
    open(os.path.join(dst, pkg, "__init__.py"), "a").close()
if not os.path.exists(os.path.join(dst, "app", "main.py")):
    sys.exit("ERROR: falta app__main.py en el repo")
print(f"layout OK: {count} archivos")
