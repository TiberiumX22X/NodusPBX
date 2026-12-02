"""Rebuild static project navigation using only the Python standard library."""
from __future__ import annotations

import ast
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs/navigation"
SKIP = {".git", ".venv", "node_modules", "__pycache__", ".pytest_cache", ".ruff_cache", "dist", "wheels", "asterisk-src", ".agents", ".codex"}
GENERATED = {"INDEX.json", "CODE_INDEX.md", "STRUCTURE.md", "API_INDEX.md", "DATA_MODEL.md", "DOCUMENT_INDEX.md"}


def literal(node):
    try:
        return ast.literal_eval(node)
    except (ValueError, TypeError):
        return ast.unparse(node)


def collect():
    files = []
    for p in sorted(ROOT.rglob("*")):
        rel = p.relative_to(ROOT)
        if not p.is_file() or any(x in SKIP or x.endswith(".egg-info") for x in rel.parts):
            continue
        if p.name in GENERATED and p.parent == OUT:
            continue
        if p.name.startswith(".env") or p.suffix in {".log", ".pyc", ".tar", ".gz", ".zip"}:
            continue
        raw = p.read_bytes()
        item = {"path": rel.as_posix(), "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
        if p.suffix == ".py":
            tree = ast.parse(raw.decode("utf-8-sig"), filename=str(rel))
            item.update(description=(ast.get_docstring(tree) or "").split("\n")[0], symbols=[], imports=[], tables=[], routes=[], routers=[])
            prefixes = {}
            for n in ast.walk(tree):
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    item["symbols"].append({"name": n.name, "line": n.lineno, "kind": type(n).__name__})
                if isinstance(n, ast.Import):
                    item["imports"].extend(a.name for a in n.names)
                elif isinstance(n, ast.ImportFrom):
                    item["imports"].append("." * n.level + (n.module or ""))
                if isinstance(n, ast.Assign):
                    for t in n.targets:
                        if isinstance(t, ast.Name) and t.id == "__tablename__":
                            item["tables"].append({"name": literal(n.value), "line": n.lineno})
                        if isinstance(t, ast.Name) and isinstance(n.value, ast.Call) and ast.unparse(n.value.func).endswith("APIRouter"):
                            kw = {k.arg: literal(k.value) for k in n.value.keywords}
                            prefixes[t.id] = kw.get("prefix", "")
                            item["routers"].append({"name": t.id, "line": n.lineno, **kw})
            for n in ast.walk(tree):
                if not isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                for d in n.decorator_list:
                    if not isinstance(d, ast.Call) or not isinstance(d.func, ast.Attribute):
                        continue
                    method = d.func.attr
                    if method not in {"get", "post", "put", "patch", "delete", "options", "head", "websocket", "api_route"} or not d.args:
                        continue
                    router = ast.unparse(d.func.value)
                    path = literal(d.args[0])
                    if router not in prefixes and router != "app":
                        continue
                    item["routes"].append({"method": method.upper(), "path": path, "prefix": prefixes.get(router, ""), "handler": n.name, "line": n.lineno, "decorator_line": d.lineno, "router": router})
            item["symbols"].sort(key=lambda s: s["line"])
            item["imports"] = sorted(set(item["imports"]))
        files.append(item)
    return files


def write(name, lines):
    (OUT / name).write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    files = collect()
    py = [f for f in files if f["path"].endswith(".py")]
    routes = [(f, r) for f in py for r in f["routes"]]
    tables = [(f, t) for f in py for t in f["tables"]]
    summary = {"files": len(files), "python_files": len(py), "route_declarations": len(routes), "table_declarations": len(tables)}
    payload = {"schema_version": 2, "build": (ROOT / "BUILD").read_text().strip(), "summary": summary,
               "note": "Static AST index. Route paths use local APIRouter prefix; verify include_router and authorization in owning source. Generated navigation, dependencies, build outputs, caches, archives and .env excluded. No runtime claims.", "files": files}
    (OUT / "INDEX.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    code = ["# Индекс кода", "", "Сгенерирован scripts/build_navigation.py из текущих файлов. Python разобран AST; строки относятся к исходникам этого снимка.", ""]
    for f in py:
        code += [f"## `{f['path']}`", "", f["description"], "", ", ".join(f"`{s['name']}`:{s['line']}" for s in f["symbols"]), ""]
    write("CODE_INDEX.md", code)
    api = ["# Индекс API", "", "Статические декларации: локальный prefix + путь. Регистрация маршрутизаторов — server/nodus/main.py; права и зависимости проверять в исходнике. Это не результат запросов к серверу.", "", "| Метод | Путь | Обработчик | Файл:строка |", "|---|---|---|---|"]
    api += [f"| {r['method']} | `{r['prefix']}{r['path']}` | `{r['handler']}` | `{f['path']}:{r['line']}` |" for f, r in routes]
    write("API_INDEX.md", api)
    data = ["# Карта данных", "", "Декларации ORM __tablename__; ограничения, поля и связи смотреть в модели. PJSIP, views и объекты SQL могут создаваться отдельно миграциями.", "", "| Таблица | Модель:строка |", "|---|---|"]
    data += [f"| `{t['name']}` | `{f['path']}:{t['line']}` |" for f, t in tables]
    data += ["", "## Миграции", ""] + [f"- `{f['path']}`" for f in files if f["path"].startswith("migrations/versions/")]
    write("DATA_MODEL.md", data)
    write("STRUCTURE.md", ["# Структура проекта", "", "Индекс исходников и документов. Зависимости, сборки и генерируемые индексы исключены; см. scripts/build_navigation.py.", "", "```text"] + [f["path"] for f in files] + ["```"])
    docs = [f for f in files if f["path"].endswith(".md")]
    write("DOCUMENT_INDEX.md", ["# Указатель документов", "", "Первый вход: README.md в этой папке. Исторические протоколы описывают прежние проверки, а не текущую гарантию работоспособности.", ""] + [f"- [{f['path']}](../../{f['path']})" for f in docs])
    print(json.dumps(summary))


if __name__ == "__main__":
    main()
