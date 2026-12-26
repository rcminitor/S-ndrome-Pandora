"""
Leitura da escrita dele: Overleaf (oficial), Word e Obsidian (rascunho)
================================================================

O texto oficial é o do Overleaf. Cada projeto entra em Notas\\Tese\\Overleaf como o ZIP
baixado de lá (Menu → Source) ou como pasta com os .tex, por exemplo um clone do Git.
Só ele vira página escrita: o mesmo parágrafo no Word ou no Obsidian não conta duas vezes.

Rascunho: .docx e .md soltos em Notas\\Tese. Aparece à parte, só como total.

O que conta no LaTeX: texto entre \\begin{document} e \\end{document}, com os arquivos
chamados por \\input, \\include e \\subfile, inclusive títulos, legendas e notas de rodapé.
Não conta: comentários, preâmbulo, equações, tabelas, código, referências, citações e rótulos.
A contagem devolve só números. O texto (capitulos_overleaf) é só para leitura neste computador: Tutor e
conferência de citações. Nunca vai para o site.
"""
from __future__ import annotations

import html
import posixpath
import re
import unicodedata
import zipfile
from datetime import datetime
from functools import lru_cache
from pathlib import Path

PASTA = "Overleaf"
TETO_TEX = 5_000_000          # um .tex maior que isso não é texto dele
AMBIENTES_FORA = ("equation", "align", "alignat", "gather", "multline", "eqnarray", "math", "displaymath",
                  "tabular", "tabularx", "tabulary", "longtable", "array", "tikzpicture", "verbatim",
                  "lstlisting", "minted", "algorithm", "algorithmic", "thebibliography", "comment", "filecontents")
# Comandos cujo argumento é endereço, chave ou medida, não texto.
COMANDOS_FORA = (r"(?:[a-zA-Z]*cite[a-zA-Z]*|(?:auto|eq|page|name|c|C)?ref|label|includegraphics|bibliography|"
                 r"bibliographystyle|addbibresource|printbibliography|usepackage|documentclass|url|input|include|"
                 r"subfile|graphicspath|vspace|hspace|setlength|addtolength|setcounter|addtocounter|pagestyle|"
                 r"thispagestyle|pagenumbering|newcommand|renewcommand|providecommand|hypersetup|color|"
                 r"definecolor|rule|pdfbookmark|selectlanguage|fontsize|gls[a-zA-Z]*|ac[slf]?p?|bibitem)")
RE_INCLUSAO = re.compile(r"\\(?:input|include|subfile)\s*\{([^{}]+)\}")
ACENTOS = {"`": "\u0300", "'": "\u0301", "^": "\u0302", "~": "\u0303", '"': "\u0308", "=": "\u0304", ".": "\u0307"}
SIMBOLOS = {"leq": "≤", "le": "≤", "geq": "≥", "ge": "≥", "neq": "≠", "pm": "±", "times": "×", "approx": "≈", "sim": "~",
            "cdot": "·", "alpha": "α", "beta": "β", "chi": "χ", "mu": "µ", "sigma": "σ", "rho": "ρ", "kappa": "κ",
            "Delta": "Δ", "delta": "δ", "epsilon": "ε", "varepsilon": "ε", "eta": "η", "gamma": "γ", "lambda": "λ",
            "theta": "θ", "pi": "π", "phi": "φ", "omega": "ω", "tau": "τ", "circ": "°", "to": "→", "rightarrow": "→"}
RE_PALAVRA = re.compile(r"[^\W_]+(?:[-'’][^\W_]+)*")


class CopiaIlegivel(Exception):
    """ZIP incompleto (ainda baixando ou sincronizando) ou sem nenhum .tex."""


# ---------------------------------------------------------------- LaTeX

def _sem_comentarios(tex: str) -> str:
    tex = re.sub(r"\\begin\{(verbatim|lstlisting|minted|comment)\*?\}.*?\\end\{\1\*?\}", " ", tex, flags=re.S)
    return re.sub(r"(?<!\\)((?:\\\\)*)%.*", r"\1", tex)


def _acentos(t: str) -> str:
    r"""Acento no estilo antigo: \'{a}, \~ao, \c{c}."""
    t = re.sub(r"\\c\s*\{([cC])\}", lambda m: "ç" if m[1] == "c" else "Ç", t)
    return re.sub(r"(?<!\\)\\([`'^\"~=.])\s*(?:\{\s*\\?([a-zA-Z])\s*\}|\\?([a-zA-Z]))",
                  lambda m: unicodedata.normalize("NFC", (m[2] or m[3]) + ACENTOS[m[1]]), t)


def _formula(m: re.Match) -> str:
    """Fórmula curta em texto simples ($p<0{,}05$ → p<0,05); a que não dá para ler assim vira [fórmula]."""
    f = m[0].strip("$").replace("\\(", "").replace("\\)", "").replace("{,}", ",")
    for cmd, simbolo in SIMBOLOS.items():
        f = re.sub(rf"\\{cmd}(?![a-zA-Z])", simbolo, f)
    f = re.sub(r"\\(?:mathrm|text|mathit|mathbf|operatorname)\s*(?=\{)", "", f).replace("\\%", "%").replace("\\,", " ")
    f = re.sub(r"\s+", " ", f.replace("{", "").replace("}", "").replace("^°", "°")).strip()
    legivel = f and len(f) <= 60 and "\\" not in f and not m[0].startswith(("$$", "\\["))
    return f.replace("%", r"\%").replace("_", r"\_") if legivel else " [fórmula] "


def _numerar(tex: str) -> str:
    """Troca \\ref de capítulo, seção, figura, tabela e equação pelo número, na ordem do documento.

    O que não dá para numerar com segurança (apêndice, anexo, rótulo que não existe) fica [nº].
    """
    numeros: dict[str, str] = {}
    niveis = ("chapter", "section", "subsection", "subsubsection")
    if not re.search(r"\\chapter\b", tex):
        niveis = niveis[1:]
    conta, atual = [0] * len(niveis), ""
    for m in re.finditer(r"\\(chapter|section|subsection|subsubsection)(\*?)\s*[\[{]|\\label\{([^{}]*)\}|"
                         r"\\appendix\b|\\begin\{(?:apendicesenv|anexosenv|appendices)\}", tex):
        if m[3] is not None:
            if atual:
                numeros[m[3].strip()] = atual
        elif not m[1]:
            break
        elif not m[2] and m[1] in niveis:
            i = niveis.index(m[1])
            conta[i:] = [conta[i] + 1] + [0] * (len(niveis) - i - 1)
            atual = f"{'Capítulo' if m[1] == 'chapter' else 'Seção'} {'.'.join(map(str, conta[:i + 1]))}"
    for ambientes, nome in (("figure", "Figura"), ("table|longtable", "Tabela"), ("quadro", "Quadro"),
                            ("equation|align|gather|multline", "Equação")):
        for n, m in enumerate(re.finditer(rf"\\begin\{{({ambientes})\*?\}}.*?\\end\{{\1\*?\}}", tex, re.S), start=1):
            for rotulo in re.findall(r"\\label\{([^{}]*)\}", m[0]):
                numeros[rotulo.strip()] = f"{nome} {n}"
            partes = re.findall(r"\\subfloat\s*\[(.*?)\]\s*\{|\\begin\{subfigure\}(.*?)\\end\{subfigure\}", m[0], re.S)
            for letra, parte in zip("abcdefghijklmnopqrstuvwxyz", partes):
                for rotulo in re.findall(r"\\label\{([^{}]*)\}", "".join(parte)):
                    numeros[rotulo.strip()] = f"{nome} {n}{letra}"

    def trocar(m: re.Match) -> str:
        alvo = numeros.get(m[2].strip(), "")
        if m[1] in ("auto", "c", "C"):
            return alvo or "[nº]"
        numero = alvo.rpartition(" ")[2] or "[nº]"
        return f"({numero})" if m[1] == "eq" else numero
    return re.sub(r"\\(auto|eq|page|name|c|C|)ref\*?\s*\{([^{}]*)\}", trocar, tex)


def texto_latex(tex: str, bib: dict[str, dict] | None = None, citadas: list[str] | None = None) -> str:
    """Texto corrido de um trecho LaTeX já sem preâmbulo: parágrafos separados por linha em branco, títulos com #.

    Com `bib`, é o modo de leitura: cada \\cite vira (AUTOR, ano), fórmula curta vira texto e as chaves
    citadas entram em `citadas`. Sem `bib`, tudo isso sai, porque não conta como palavra dele.
    """
    ler = bib is not None
    t = _sem_comentarios(tex)
    for amb in AMBIENTES_FORA:
        t = re.sub(rf"\\begin\{{{amb}\*?\}}.*?\\end\{{{amb}\*?\}}", " ", t, flags=re.S)
    t = re.sub(r"\\\\\*?(?:\[[^\]]*\])?", " ", t)                                 # quebra de linha, antes de \[ ... \]
    t = re.sub(r"(?<!\\)\$\$.*?(?<!\\)\$\$|\\\[.*?\\\]|\\\(.*?\\\)|(?<!\\)\$[^$]*(?<!\\)\$",
               _formula if ler else " ", t, flags=re.S)
    t = _acentos(t)

    def citar(m: re.Match) -> str:
        chaves = [k.strip() for g in re.findall(r"\{([^{}]*)\}", m[3]) for k in g.split(",") if k.strip()]
        if not ler or m[1].lower() == "nocite":
            return " "
        if citadas is not None:
            citadas.extend(chaves)
        return _citacao(m[1], re.findall(r"\[([^\]]*)\]", m[2]), chaves, bib)
    t = re.sub(r"\\([a-zA-Z]*cite[a-zA-Z]*|apud(?:online)?)\*?\s*((?:\[[^\]]*\])*)((?:\{[^{}]*\})+)", citar, t)
    arg = r"\{((?:[^{}]|\{(?:[^{}]|\{[^{}]*\})*\})*)\}"
    t = re.sub(rf"\\texorpdfstring\s*{arg}\s*{arg}", r"\1", t)                      # a 2ª versão é só do sumário do PDF
    for nivel, nome in enumerate(("chapter", "section", "subsection", "subsubsection"), start=1):
        t = re.sub(rf"\\{nome}\*?\s*(?:\[[^\]]*\])?\s*{arg}", lambda m: f"\n\n{'#' * nivel} {m[1]}\n\n", t)
    t = re.sub(rf"\\caption\*?\s*(?:\[[^\]]*\])?\s*{arg}", r"\n\n\1\n\n", t)
    t = re.sub(rf"\\footnote\s*{arg}", r" (\1)", t)
    t = re.sub(r"\\item\b\s*(?:\[((?:[^\[\]]|\[[^\]]*\])*)\])?", r"\n- \1 ", t)
    # Largura da caixa e nome do idioma são ajustes do ambiente, não texto.
    t = re.sub(r"\\begin\s*\{(?:(?:minipage|subfigure|subtable|adjustbox|multicols|otherlanguage)\*?\}|wrap(?:figure|table)\}"
               r"(?:\s*\[[^\]]*\])*\s*\{[^{}]*\})(?:\s*\[[^\]]*\])*\s*\{[^{}]*\}", "\n\n", t)
    t = re.sub(r"\\(?:begin|end)\s*\{[^{}]*\}(?:\s*\[[^\]]*\])?", "\n\n", t)
    t = re.sub(r"\\(?:href|textcolor|colorbox)\s*\{[^{}]*\}", "", t)               # fica só o texto
    t = re.sub(rf"\\{COMANDOS_FORA}\*?(?![a-zA-Z])\s*(?:\[[^\]]*\])*(?:\{{(?:[^{{}}]|\{{[^{{}}]*\}})*\}})*", " ", t)
    t = re.sub(r"\\l?dots\b", "…", t)
    t = re.sub(r"\\par\b", "\n\n", t)
    t = re.sub(r"\\[a-zA-Z]+\*?(?:\s*\[[^\]]*\])?(?=\{)", "", t)                    # comando sai, argumento fica
    t = re.sub(r"\\[a-zA-Z]+\*?(?:\s*\[[^\]]*\])?", " ", t)
    t = re.sub(r"\\([%&$#_])", r"\1", t)
    t = re.sub(r"\\.", " ", t)
    t = t.replace("}{", " ").replace("{", "").replace("}", "").replace("~", " ")
    t = t.replace("---", "—").replace("--", "–").replace("``", "“").replace("''", "”")
    blocos = []
    for b in re.split(r"\n\s*\n", t):
        b = re.sub(r"\s*\n(?!\s*- )\s*", " ", b.strip())
        b = re.sub(r"[ \t]+(?=\n|$)", "", re.sub(r"[ \t]+", " ", re.sub(r"[ \t]+([,.;:!?)])|(?<=\()[ \t]+", r"\1", b))).strip()
        if RE_PALAVRA.search(b):
            blocos.append(b)
    return "\n\n".join(blocos)


def palavras_latex(tex: str) -> int:
    """Palavras do texto corrido de um trecho LaTeX, já sem preâmbulo."""
    return len(RE_PALAVRA.findall(texto_latex(tex)))


# ---------------------------------------------------------------- referências (.bib)

def _valor_bib(corpo: str, campo: str) -> str:
    m = re.search(rf"(?:^|[,\s]){campo}\s*=\s*", corpo, re.I)
    if not m:
        return ""
    resto = corpo[m.end():]
    if resto[:1] not in ('{', '"'):
        return re.match(r"[^,}\s]*", resto)[0]
    nivel, inicio = 0, 1
    for i, c in enumerate(resto):
        if c == "{":
            nivel += 1
        elif c == "}":
            nivel -= 1
        if i and nivel == 0 and c == ("}" if resto[0] == "{" else '"'):
            return resto[inicio:i]
    return resto[inicio:]


def _sobrenome(autor: str) -> str:
    autor = _acentos(autor).strip()
    if autor.startswith("{") and autor.endswith("}"):       # entidade: {World Health Organization}
        return autor.strip("{}")
    nome = autor.split(",")[0] if "," in autor else (autor.split() or [""])[-1]
    return re.sub(r"[{}\\]", "", nome).strip()


def ler_bib(texto: str) -> dict[str, dict]:
    """{chave: autores (sobrenomes), ano e título} de um arquivo .bib."""
    saida = {}
    entradas = list(re.finditer(r"@(\w+)\s*\{\s*([^,\s{}]+)\s*,", texto))
    for m, prox in zip(entradas, entradas[1:] + [None]):
        corpo = texto[m.end():prox.start() if prox else len(texto)]
        autores = [_sobrenome(a) for a in re.split(r"\s+and\s+", _valor_bib(corpo, "author") or _valor_bib(corpo, "editor"))]
        ano = re.search(r"\d{4}", _valor_bib(corpo, "year") or _valor_bib(corpo, "date"))
        titulo = re.sub(r"\s+", " ", re.sub(r"\\[a-zA-Z]+\s*|[{}\\]", "", _acentos(_valor_bib(corpo, "title")))).strip()
        saida[m[2]] = {"autores": [a for a in autores if a], "ano": ano[0] if ano else "s.d.", "titulo": titulo}
    return saida


def _citacao(comando: str, opcoes: list[str], chaves: list[str], bib: dict[str, dict]) -> str:
    """Chamada autor-data para leitura. Chave que não está no .bib aparece como tal, nunca adivinhada."""
    cmd = comando.lower()
    pagina = re.sub(r"[~\s]+", " ", opcoes[-1].replace("\\", "")).replace("--", "-").strip() if opcoes else ""
    pagina = f", p. {pagina}" if re.fullmatch(r"[\d\s,–-]+", pagina) else f", {pagina}" if pagina else ""
    no_texto = "online" in cmd or cmd in ("textcite", "citet", "citeauthor")
    partes = []
    for k in chaves:
        r = bib.get(k)
        if not r or not r["autores"]:
            partes.append((f"[{k}: sem referência na lista]", ""))
            continue
        nomes = [a for a in r["autores"] if a != "others"]
        if len(nomes) > 3 or len(nomes) < len(r["autores"]):
            autor = f"{nomes[0]} et al."
        elif no_texto:
            autor = ", ".join(nomes[:-1]) + " e " + nomes[-1] if len(nomes) > 1 else nomes[0]
        else:
            autor = "; ".join(nomes)
        partes.append((autor, r["ano"]))
    if "citeyear" in cmd:
        return ", ".join(ano or nome for nome, ano in partes)
    if "citeauthor" in cmd:
        return "; ".join(nome for nome, _ in partes)
    if no_texto:
        return " e ".join(f"{nome} ({ano}{pagina})" if ano else nome for nome, ano in partes)
    ligacao = " apud " if cmd == "apud" else "; "
    return "(" + ligacao.join(f"{nome}, {ano}" if ano else nome for nome, ano in partes) + pagina + ")"


def _simples(t: str) -> str:
    sem = "".join(c for c in unicodedata.normalize("NFD", t or "") if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", sem.lower()).strip()


def titulo_combina(titulo: str, fonte: dict) -> bool:
    """O título do .bib pode ser o desta fonte do acervo? Compara com o título e com a referência ABNT da nota,
    porque há nota com título traduzido. Sem nada para comparar, não descarta."""
    def palavras(t: str) -> set[str]:
        return {p for p in _simples(t).split() if len(p) > 3}
    a, b, ref = palavras(titulo), palavras(fonte.get("titulo", "")), palavras(fonte.get("abnt", ""))
    if not a or not (b or ref):
        return True
    return bool(b) and len(a & b) * 2 >= min(len(a), len(b)) or len(a & ref) * 5 >= len(a) * 3


def outra_obra(autor: str, ano: str, fonte: dict, obras: list[dict] | None) -> bool:
    """Autor e ano batem com a fonte, mas o .bib mostra que a obra citada é outra (Kim, 2018: gato ou usinagem?).

    `obras` são as citações do capítulo (capitulos_projeto). Sem elas, não há como saber: devolve False.
    """
    alvo, titulos = _simples(autor), []
    for o in obras or []:
        primeiro = _simples((o["autores"] or [""])[0])
        if alvo and o["titulo"] and o["ano"] == str(ano)[:4] and alvo in {primeiro, *primeiro.split()[:1], *primeiro.split()[-1:]}:
            titulos.append(o["titulo"])
    return bool(titulos) and not any(titulo_combina(t, fonte) for t in titulos)


# ---------------------------------------------------------------- montagem do projeto

def _corpo(tex: str) -> str:
    m = re.search(r"\\begin\{document\}(.*?)(?:\\end\{document\}|\Z)", tex, re.S)
    return m.group(1) if m else tex


def corpo_projeto(arquivos: dict[str, str]) -> tuple[str, list[str]]:
    """(LaTeX do documento inteiro, arquivos chamados e não encontrados) de um projeto {caminho: conteúdo}.

    Parte do arquivo principal e segue as inclusões: capítulo desligado do projeto não entra.
    """
    limpos = {posixpath.normpath(k.replace("\\", "/")): _sem_comentarios(v) for k, v in arquivos.items()
              if k.lower().endswith(".tex")}
    faltam: list[str] = []

    def montar(nome: str, base: str, pilha: tuple[str, ...]) -> str:
        def trocar(m: re.Match) -> str:
            alvo = m.group(1).strip()
            alvo = alvo if alvo.lower().endswith(".tex") else alvo + ".tex"
            for cand in (posixpath.normpath(posixpath.join(base, alvo)),
                         posixpath.normpath(posixpath.join(posixpath.dirname(nome), alvo))):
                if cand in pilha:
                    return " "
                if cand in limpos:
                    return "\n" + montar(cand, base, pilha + (cand,)) + "\n"
            faltam.append(alvo)
            return " "
        return RE_INCLUSAO.sub(trocar, _corpo(limpos[nome]))

    principais = [n for n, t in limpos.items()
                  if re.search(r"\\documentclass(?!\s*\[[^\]]*\]\s*\{subfiles\})", t) and "\\begin{document}" in t]
    if not principais:
        return "\n\n".join(_corpo(t) for t in limpos.values()), []
    # Projeto com mais de um documento (carta, material de apoio): vale main.tex ou, sem ele, o maior.
    main = sorted((n for n in principais if posixpath.basename(n).lower() == "main.tex"), key=lambda n: n.count("/"))
    melhor = (-1, "", [])
    for nome in main[:1] or principais:
        faltam.clear()
        tex = montar(nome, posixpath.dirname(nome), (nome,))
        melhor = max(melhor, (palavras_latex(tex), tex, sorted(set(faltam))), key=lambda x: x[0])
    return melhor[1], melhor[2]


def palavras_projeto(arquivos: dict[str, str]) -> tuple[int, list[str]]:
    """(palavras, arquivos chamados e não encontrados)."""
    tex, faltam = corpo_projeto(arquivos)
    return palavras_latex(tex), faltam


def capitulos_projeto(arquivos: dict[str, str]) -> list[dict]:
    """Capítulos (ou seções, num artigo): titulo, texto, citacoes [{chave, autores, ano, titulo}] e sem_referencia."""
    tex = _numerar(corpo_projeto(arquivos)[0])
    bib: dict[str, dict] = {}
    for k, v in arquivos.items():
        if k.lower().endswith(".bib"):
            bib.update(ler_bib(v))
    # O BibTeX acha a referência mesmo com maiúscula trocada na chave; o biblatex, não.
    biblatex = any("\\addbibresource" in v for k, v in arquivos.items() if k.lower().endswith((".tex", ".cls", ".sty")))
    if not biblatex:
        sem_caixa = {k.lower(): k for k in reversed(bib)}
        for k in {k.strip() for m in re.finditer(r"\\[a-zA-Z]*(?:cite|apud)[a-zA-Z]*\*?\s*(?:\[[^\]]*\])*((?:\{[^{}]*\})+)", tex)
                  for g in re.findall(r"\{([^{}]*)\}", m[1]) for k in g.split(",")}:
            if k not in bib and k.lower() in sem_caixa:
                bib[k] = bib[sem_caixa[k.lower()]]
    nivel = "chapter" if re.search(r"\\chapter\b", tex) else "section"
    partes = re.split(rf"(?=\\{nivel}\*?\s*[\[{{])", tex)
    saida, usados = [], {}
    for parte in partes:
        chaves: list[str] = []
        texto = texto_latex(parte, bib, chaves)
        if not texto:
            continue
        titulo, _, resto = texto.partition("\n\n")
        if titulo.startswith("#"):
            titulo = titulo.lstrip("# ")
        else:
            titulo, resto = "Início e resumo", texto
        usados[titulo] = usados.get(titulo, 0) + 1
        chaves = list(dict.fromkeys(chaves))
        saida.append({"titulo": titulo + (f" ({usados[titulo]})" if usados[titulo] > 1 else ""), "texto": resto,
                      "palavras": palavras_latex(parte),
                      "citacoes": [{"chave": k, **bib[k]} for k in chaves if k in bib],
                      "sem_referencia": [k for k in chaves if k not in bib]})
    return saida


# ---------------------------------------------------------------- projetos do Overleaf

def _decodificar(b: bytes) -> str:
    try:
        return b.decode("utf-8-sig")
    except UnicodeDecodeError:
        return b.decode("cp1252", errors="replace")


def _nome_projeto(p: Path) -> str:
    """'Artigo_3 (2).zip' → 'Artigo 3': baixar de novo atualiza o mesmo projeto."""
    nome = p.stem if p.is_file() else p.name
    return re.sub(r"\s*\(\d+\)$", "", nome).replace("_", " ").strip()


def _ler(p: Path) -> dict[str, str]:
    try:
        if p.is_file():
            with zipfile.ZipFile(p) as z:
                arqs = {i.filename: _decodificar(z.read(i)) for i in z.infolist()
                        if i.filename.lower().endswith((".tex", ".bib")) and i.file_size <= TETO_TEX}
        else:
            arqs = {a.relative_to(p).as_posix(): _decodificar(a.read_bytes()) for a in p.rglob("*")
                    if a.suffix.lower() in (".tex", ".bib") and ".git" not in a.parts and a.stat().st_size <= TETO_TEX}
    except (OSError, zipfile.BadZipFile, RuntimeError, NotImplementedError) as e:
        raise CopiaIlegivel(str(e)) from e
    if not any(k.lower().endswith(".tex") for k in arqs):
        raise CopiaIlegivel("nenhum arquivo .tex")
    return arqs


def _data(p: Path) -> float:
    if p.is_file():
        return p.stat().st_mtime
    return max((a.stat().st_mtime for a in p.rglob("*.tex")), default=p.stat().st_mtime)


def _copias(tese: Path) -> list[tuple[float, Path]]:
    """(data, ZIP ou pasta) da cópia mais nova de cada projeto."""
    pasta = Path(tese) / PASTA
    if not pasta.is_dir():
        return []
    novas: dict[str, tuple[float, Path]] = {}
    for p in pasta.iterdir():
        if p.name.startswith(".") or not (p.is_dir() or p.suffix.lower() == ".zip"):
            continue
        chave, data = _nome_projeto(p).casefold(), _data(p)
        if chave not in novas or data > novas[chave][0]:
            novas[chave] = (data, p)
    return sorted(novas.values(), key=lambda x: x[1].name.casefold())


def ler_overleaf(tese: Path) -> list[dict]:
    """Um registro por projeto, da cópia mais nova: nome, palavras (None se ilegível), data e aviso."""
    saida = []
    for data, p in _copias(tese):
        reg = {"nome": _nome_projeto(p), "palavras": None, "copia": datetime.fromtimestamp(data).date().isoformat(), "aviso": ""}
        try:
            reg["palavras"], faltam = palavras_projeto(_ler(p))
            if faltam:
                reg["aviso"] = f"{len(faltam)} arquivo(s) chamado(s) no projeto não estão na cópia: {', '.join(faltam[:3])}"
        except CopiaIlegivel as e:
            reg["aviso"] = f"cópia ilegível ({e}); baixe o ZIP de novo"
        saida.append(reg)
    return saida


@lru_cache(maxsize=8)
def _capitulos_zip(caminho: str, _mtime_ns: int, _tamanho: int) -> list[dict]:
    """O mesmo ZIP é lido várias vezes por pergunta ao Tutor; só muda quando ele baixa outro."""
    return capitulos_projeto(_ler(Path(caminho)))


def capitulos_overleaf(tese: Path) -> list[dict]:
    """Capítulos de todos os projetos legíveis, com nome 'Projeto › Capítulo' e a data da cópia."""
    saida = []
    for data, p in _copias(tese):
        try:
            caps = _capitulos_zip(str(p), p.stat().st_mtime_ns, p.stat().st_size) if p.is_file() else capitulos_projeto(_ler(p))
        except CopiaIlegivel:
            continue                        # o aviso aparece na tela Hoje, por ler_overleaf
        copia = datetime.fromtimestamp(data).date().isoformat()
        saida += [{**c, "nome": f"{_nome_projeto(p)} › {c['titulo']}", "copia": copia} for c in caps]
    return saida


def secoes_e_obras(tese: Path) -> dict[str, tuple[str, list[dict]]]:
    """{nome: (texto, obras citadas com título)}. Seção .md não tem .bib, então vai sem obras."""
    secoes = {p.stem: (p.read_text(encoding="utf-8", errors="replace"), []) for p in sorted(Path(tese).glob("*.md"))}
    return secoes | {c["nome"]: (c["texto"], c["citacoes"]) for c in capitulos_overleaf(tese)}


def secoes_da_tese(tese: Path) -> dict[str, str]:
    """{nome: texto} de tudo o que ele escreveu: seções .md de Notas\\Tese e capítulos do Overleaf."""
    return {nome: texto for nome, (texto, _) in secoes_e_obras(tese).items()}


# ---------------------------------------------------------------- rascunho

def palavras_docx(p: Path) -> int:
    """Texto do corpo de um .docx, sem depender do Word."""
    with zipfile.ZipFile(p) as z:
        xml = z.read("word/document.xml").decode("utf-8")
    n = 0
    for par in re.split(r"</w:p>", xml):
        par = re.sub(r"<w:(?:tab|br|cr)\b[^>]*/>", "<w:t> </w:t>", par)
        n += len(RE_PALAVRA.findall(html.unescape("".join(re.findall(r"<w:t(?:\s[^>]*)?>([^<]*)</w:t>", par)))))
    return n


def rascunho(tese: Path, contar_md) -> dict[str, int]:
    """{'obsidian': palavras, 'word': palavras} dos arquivos soltos em Notas\\Tese."""
    tese = Path(tese)
    word = 0
    for p in tese.glob("*.docx"):
        if p.name.startswith("~$"):
            continue
        try:
            word += palavras_docx(p)
        except (OSError, KeyError, UnicodeDecodeError, zipfile.BadZipFile):
            continue                        # aberto no Word ou ainda sincronizando: entra na próxima
    return {"obsidian": sum(contar_md(p.read_text(encoding="utf-8", errors="replace")) for p in tese.glob("*.md")),
            "word": word}
