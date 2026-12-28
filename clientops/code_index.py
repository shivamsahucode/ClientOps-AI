"""Static code maps from committed blobs. Never import or run the indexed project."""

import ast
import base64
import os
import re
import subprocess
import tempfile
from contextlib import contextmanager
from pathlib import PurePosixPath

LANGUAGES = {
    ".py": "Python",
    ".js": "JavaScript",
    ".mjs": "JavaScript",
    ".cjs": "JavaScript",
    ".jsx": "JavaScript",
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
    ".java": "Java",
}
IGNORE = {"node_modules", "vendor", "dist", "build", "target", "coverage", "__pycache__"}
VERBS = {"get", "post", "put", "delete", "patch", "options", "head"}


def analyze_file(language, source):
    symbols, routes, imports, identifiers = [], [], set(), {}

    def symbol(kind, name, line):
        symbols.append(dict(kind=kind, name=name, line=line))

    def route(verb, path, line):
        if re.fullmatch(r"/[\w./:{}*<>-]{0,180}", path):
            routes.append(dict(method=verb.upper(), path=path, line=line))

    def token(name, line):
        if len(name) <= 64 and not re.search("secret|password|token|api_key", name, re.I):
            identifiers.setdefault(name, line)

    if language == "Python":
        tree = ast.parse(source)
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                symbol(
                    "class" if isinstance(node, ast.ClassDef) else "function",
                    node.name,
                    node.lineno,
                )
                for dec in node.decorator_list:
                    if (
                        isinstance(dec, ast.Call)
                        and isinstance(dec.func, ast.Attribute)
                        and dec.args
                    ):
                        first = dec.args[0]
                        if not isinstance(first, ast.Constant) or not isinstance(first.value, str):
                            continue
                        verb = dec.func.attr
                        if verb in VERBS:
                            route(verb, first.value, dec.lineno)
                        elif verb == "route":
                            methods = next(
                                (k.value for k in dec.keywords if k.arg == "methods"), None
                            )
                            if isinstance(methods, (ast.List, ast.Tuple)):
                                for method in methods.elts:
                                    if (
                                        isinstance(method, ast.Constant)
                                        and str(method.value).lower() in VERBS
                                    ):
                                        route(str(method.value), first.value, dec.lineno)
                            else:
                                route("get", first.value, dec.lineno)
            elif isinstance(node, ast.Import):
                imports.update(a.name for a in node.names)
            elif isinstance(node, ast.ImportFrom):
                imports.update(
                    ["." * node.level + node.module]
                    if node.module
                    else ["." * node.level + a.name for a in node.names]
                )
            elif isinstance(node, ast.Name):
                token(node.id, node.lineno)
            elif isinstance(node, ast.Attribute):
                token(node.attr, node.lineno)
    else:
        for line, raw in enumerate(source.splitlines(), 1):
            s = raw.strip()[:2048]
            if s.startswith(("//", "/*", "*")):
                continue
            for word in re.findall(r"[A-Za-z_$][\w$]*", re.sub(r"""(["'`]).*?\1""", "", s)):
                token(word, line)
            match = re.search(r"\b(class|interface|function|enum|record)\s+([\w$]+)", s)
            if match:
                symbol(match[1], match[2], line)
            if language == "Java":
                match = re.match(r"import\s+(?:static\s+)?([\w.*]+)", s)
                if match:
                    imports.add(match[1])
                match = re.search(
                    r"@(Get|Post|Put|Delete|Patch)Mapping\(\s*(?:(?:value|path)\s*=\s*)?\"([^\"]+)",
                    s,
                )
                if match:
                    route(match[1], match[2], line)
                match = re.search(r"\b(?:public|private|protected)\s+[^;{}()=]+?\s+(\w+)\s*\(", s)
                if match:
                    symbol("method", match[1], line)
            else:
                imports.update(
                    re.findall(
                        r"""(?:\bfrom\s*|\bimport\s*|\brequire\(\s*)["']([@\w./-]+)["']""", s
                    )
                )
                match = re.search(
                    r"\b(?:const|let|var)\s+([\w$]+)\s*=\s*(?:async\s*)?(?:function\b|[^;]*?=>)", s
                )
                if match:
                    symbol("function", match[1], line)
                for m in re.finditer(
                    r"""\.(get|post|put|delete|patch|head|options)\(\s*['"]([^'"]+)""", s
                ):
                    route(m[1], m[2], line)
    return dict(
        language=language,
        symbols=symbols,
        routes=routes,
        imports=sorted(imports),
        identifiers=identifiers,
    )


@contextmanager
def committed_tree(origin, token):
    env = {
        k: v
        for k, v in os.environ.items()
        if k.upper() in {"PATH", "SYSTEMROOT", "TEMP", "TMP", "WINDIR", "COMSPEC"}
    }
    env.update(
        GIT_CONFIG_NOSYSTEM="1",
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_TERMINAL_PROMPT="0",
        GIT_ALLOW_PROTOCOL="https" if token else "file",
    )
    if token:
        auth = base64.b64encode(("x-access-token:" + token).encode()).decode()
        env.update(
            GIT_CONFIG_COUNT="1",
            GIT_CONFIG_KEY_0="http.https://github.com/.extraheader",
            GIT_CONFIG_VALUE_0="Authorization: Basic " + auth,
        )
    with tempfile.TemporaryDirectory() as tmp:

        def git(*args, data=None):
            return subprocess.run(
                ["git", "-c", "credential.helper=", "-c", "http.followRedirects=false", *args],
                cwd=tmp,
                env=env,
                input=data,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                timeout=45,
                check=True,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            ).stdout

        git(
            "clone",
            "--bare",
            "--no-local",
            "--depth=1",
            "--no-tags",
            "--single-branch",
            "--",
            origin,
            "tree",
        )
        revision = git("--git-dir=tree", "rev-parse", "HEAD").decode().strip()
        entries = git("--git-dir=tree", "ls-tree", "-rlz", "HEAD").split(b"\0")
        yield revision, entries, git


def snapshot(origin, token, previous):
    with committed_tree(origin, token) as (revision, entries, git):
        files = {}
        changed = {}
        total = 0
        skipped = 0
        for entry in entries:
            if not entry:
                continue
            meta, path = entry.split(b"\t", 1)
            mode, kind, sha, size = meta.decode().split()
            name = path.decode("utf8", "replace")
            parts = PurePosixPath(name)
            language = LANGUAGES.get(parts.suffix.lower())
            if not language or any(p.startswith(".") or p in IGNORE for p in parts.parts):
                continue
            if mode not in ("100644", "100755") or int(size) > 256000 or len(name) > 400:
                skipped += 1
                continue
            total += int(size)
            if total > 12000000 or len(files) + len(changed) >= 2000:
                raise ValueError("Repository exceeds local index limits")
            if previous.get(name, {}).get("sha") == sha:
                files[name] = previous[name]
            else:
                changed[name] = (sha, language, int(size))
        if changed:
            raw = git(
                "--git-dir=tree",
                "cat-file",
                "--batch",
                data="".join(v[0] + "\n" for v in changed.values()).encode(),
            )
            offset = 0
            for name, (sha, language, size) in changed.items():
                start = raw.index(b"\n", offset) + 1
                end = start + size
                try:
                    source = raw[start:end].decode()
                    if "\x00" in source or (
                        language == "Python" and re.search(r"[()\[\]{}+*/-]{500}", source)
                    ):
                        raise ValueError
                    files[name] = dict(sha=sha, **analyze_file(language, source))
                except (SyntaxError, ValueError, RecursionError, UnicodeError):
                    skipped += 1
                offset = end + 1
        return (
            revision,
            files,
            dict(
                changed=len(changed),
                reused=len(files) - len(changed.keys() & files.keys()),
                removed=len(previous.keys() - files.keys()),
                skipped=skipped,
            ),
        )


def search(files, query, offset=0):
    """Return line references and resolve local import edges against this revision."""
    import posixpath
    from collections import Counter

    names = {}
    for path in files:
        key = posixpath.splitext(path)[0]
        names[key] = path
        if posixpath.basename(key) in ("index", "__init__"):
            names[posixpath.dirname(key)] = path

    def resolve(path, dep):
        parent = posixpath.dirname(path)
        if dep.startswith(("./", "../")):
            key = posixpath.normpath(posixpath.join(parent, dep))
            return key if key in files else names.get(key)
        count = len(dep) - len(dep.lstrip("."))
        key = dep[count:].replace(".", "/")
        if count:
            key = posixpath.normpath(posixpath.join(parent, "../" * (count - 1) + key))
        return (
            names.get(key)
            or names.get(posixpath.join(parent, key))
            or names.get("src/main/java/" + key)
        )

    matches = []
    term = query.strip().casefold()
    for path, f in sorted(files.items()):
        hits = []

        def add(kind, label, line=None):
            if term in label.casefold():
                hits.append(dict(kind=kind, label=label, line=line))

        for s in f["symbols"]:
            add(s["kind"], s["name"], s["line"])
        for r in f["routes"]:
            add("route", r["method"] + " " + r["path"], r["line"])
        for dep in f["imports"]:
            dest = resolve(path, dep)
            add("import", dep + (" → " + dest if dest else ""))
        if term:
            for word, line in f["identifiers"].items():
                add("reference", word, line)
        if hits or term in path.casefold() or term in f["language"].casefold():
            matches.append(
                dict(path=path, language=f["language"], hits=hits[:50], more=max(len(hits) - 50, 0))
            )
    return dict(
        languages=Counter(f["language"] for f in files.values()),
        files=len(files),
        directories=len({posixpath.dirname(p) for p in files}),
        total=len(matches),
        results=matches[offset : offset + 10],
    )
