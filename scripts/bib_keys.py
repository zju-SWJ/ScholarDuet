"""Read literal BibTeX fields and edit key spans without reserializing entries."""
from dataclasses import dataclass
import re
import unicodedata
from urllib.parse import unquote


@dataclass
class Entry:
    key: str
    start: int
    fields: dict
    source: str = ""


def rewrite_bib(text, records, changes):
    parts, pos = [], 0
    for entry in records:
        if entry.key in changes:
            parts.extend((text[pos:entry.start], changes[entry.key]))
            pos = entry.start + len(entry.key)
    return "".join(parts) + text[pos:]


DELIMITER = re.compile(r'\\.|[{}")]')


def group_end(text, start):
    """End of a braced or quoted value, including nested braces."""
    close = {"{": "}", '"': '"', "(": ")"}[text[start]]
    depth = 0
    for m in DELIMITER.finditer(text, start + 1):
        c = m[0]
        if not depth and c == close:
            return m.end()
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
    raise ValueError(f"Unclosed BibTeX group at offset {start}")


HEADER = re.compile(r"(?m)%[^\n]*|@([a-zA-Z]+)\s*([{(])")
SPACE = re.compile(r"(?:\s+|%[^\n]*)*")
FIELD = re.compile(r"([\w:-]+)\s*=\s*")
TOKEN = re.compile(r'[^,\s#})]+')


def entries(text, mark):
    pos, source = 0, ""
    while m := HEADER.search(text, pos):
        pos = m.end()
        if m[0].startswith("%"):
            if m[0].startswith(mark):
                source = m[0][len(mark):].strip()
            continue
        if m[1].lower() in ("preamble", "comment", "string"):
            pos = group_end(text, pos - 1)
            continue
        key = re.compile(r"\s*([^,\s{}]+)\s*,").match(text, pos)
        if not key:
            raise ValueError(f"Missing BibTeX key near offset {pos}")
        pos, fields = key.end(), {}
        close = "}" if m[2] == "{" else ")"
        while True:
            pos = SPACE.match(text, pos).end()
            if text.startswith(close, pos):
                pos += 1
                break
            field = FIELD.match(text, pos)
            if not field:
                raise ValueError(f"Invalid BibTeX field in {key[1]}")
            name, pos = field[1].lower(), field.end()
            parts = []
            while True:
                if text.startswith(("{", '"'), pos):
                    end = group_end(text, pos)
                    parts.append(text[pos + 1:end - 1])
                    pos = end
                elif value := TOKEN.match(text, pos):
                    parts.append(value[0] if value[0].isdigit() else None)
                    pos = value.end()
                else:
                    raise ValueError(f"Missing {name} in {key[1]}")
                pos = SPACE.match(text, pos).end()
                if not text.startswith("#", pos):
                    break
                pos = SPACE.match(text, pos + 1).end()
            # Do not guess the expansion of @string macros.
            fields[name] = "" if None in parts else "".join(parts).strip()
            if text.startswith(",", pos):
                pos += 1
            elif not text.startswith(close, pos):
                raise ValueError(f"Missing separator after {name} in {key[1]}")
        yield Entry(key[1], key.start(1), fields, source)
        source = ""


def words(value):
    value = re.sub(r"""\\(?:["'^\x60~=. ]|[uvHckbdtr](?=\s|\{))\s*""", "", value)
    value = re.sub(r"\\[a-zA-Z]+(?=\{)", "", value)
    value = unicodedata.normalize("NFKD", value.casefold()).encode("ascii", "ignore").decode()
    return re.findall("[a-z0-9]+", re.sub(r"[{}\\]", "", value))


def signature(entry):
    author = re.split(r"\s+and\s+", entry.fields.get("author", ""), 1, flags=re.I)[0].strip()
    if "," in author:
        surname = author.split(",", 1)[0]
    elif author.startswith("{") and author.endswith("}"):
        surname = author
    else:
        surname = author.split()[-1] if author else ""
    return "".join(words(surname)), tuple(words(entry.fields.get("title", "")))


def base_key(entry):
    author, title = signature(entry)
    year = entry.fields.get("year", "").strip("{} ")
    word = next((w for w in title if w not in ("a", "an", "the")), "")
    if author and word and re.fullmatch("[0-9]{4}", year):
        return author + year + word
    return None


def available(base, taken):
    """Use the empty suffix, a..z, aa..az, ba.. in that order."""
    for n in range(len(taken) + 1):
        suffix = ""
        while n:
            n, letter = divmod(n - 1, 26)
            suffix = chr(97 + letter) + suffix
        if base + suffix not in taken:
            return base + suffix


def identifiers(entry, requested=""):
    ids = {entry.source} if entry.source else set()
    for value in (requested, entry.source, entry.fields.get("doi", ""), entry.fields.get("url", ""),
                  entry.fields.get("eprint", "")):
        value = unquote(value.strip("{} ")).casefold()
        value = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", value)
        if re.fullmatch(r"10\.\d{4,9}/\S+", value):
            ids.add(value)
        match = re.fullmatch(r"(?:10\.48550/arxiv\.|arxiv:|https?://arxiv\.org/(?:abs|pdf|bibtex)/)?"
                             r"(\d{4}\.\d{4,5})(?:v\d+)?(?:\.pdf)?", value)
        if match:
            ids.add("arxiv:" + match[1])
    return ids


def plan(records, reserved=()):
    """Reserve existing canonical spellings first, regardless of file order."""
    seen = set(reserved)
    ids, titles, bases = {}, {}, {}
    for item in records:
        folded = item.key.casefold()
        if folded in seen:
            raise ValueError(f"Ambiguous citation key: {item.key}")
        seen.add(folded)
        for identifier in identifiers(item):
            earlier = ids.setdefault(identifier, item.key)
            if earlier != item.key:
                print(f"[bib] duplicate ID: {earlier}, {item.key}")
        sig = signature(item)
        if all(sig) and sig in titles:
            print(f"[bib] possible duplicate: {titles[sig]}, {item.key}")
        titles[sig] = item.key
        bases[item.key] = base_key(item)
    taken = set(reserved)
    for key, base in bases.items():
        if not base:
            print(f"[bib] kept {key}: need literal author, year and title")
            taken.add(key.casefold())
        elif key == base:
            taken.add(key)
    pending = {key: base for key, base in bases.items() if base and key != base}
    for key, base in list(pending.items()):
        if base in taken and re.fullmatch(base + "[a-z]{1,2}", key):
            taken.add(key)
            del pending[key]
    changes = {}
    for key, base in pending.items():
        new = available(base, taken)
        if new != key:
            changes[key] = new
        taken.add(new)
    return changes


# Match comments and literal examples before looking for citation commands.
CITE = re.compile(
    r"\\(?:[%\\]|verb\*?(?P<delim>[^\w\s]).*?(?P=delim))|%[^\n]*"
    r"|\\begin\{(?P<env>verbatim\*?|Verbatim|lstlisting|minted|comment)\}[\s\S]*?\\end\{(?P=env)\}"
    r"|\\(?:[Cc]ite(?:alp|alt|author|yearpar|year|title|num|url|p|t)?"
    r"|(?:no|[Tt]ext|[Pp]aren|[Aa]uto|[Ff]oot|[Ss]mart|[Ss]uper|[Ff]ull)cite)"
    r"\*?(?:\s|%[^\n]*\n)*(?:\[[^\]]*\](?:\s|%[^\n]*\n)*)*\{(?P<keys>[^{}]*)\}")


def rewrite_tex(text, changes):
    def replace(match):
        keys = match["keys"]
        if keys is None:
            return match[0]
        updated = re.sub(r"%[^\n]*|[^,\s%]+", lambda m: changes.get(m[0], m[0]), keys)
        return match[0][:match.start("keys") - match.start()] + updated + "}"
    return CITE.sub(replace, text)
