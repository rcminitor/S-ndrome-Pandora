"""
Contagem de palavras da escrita: Overleaf (oficial), Word e Obsidian (rascunho)
===============================================================================

O texto oficial é o do Overleaf. Cada projeto entra em Notas\\Tese\\Overleaf como o ZIP
baixado de lá (Menu → Source) ou como pasta com os .tex, por exemplo um clone do Git.
Só ele vira página escrita: o mesmo parágrafo no Word ou no Obsidian não conta duas vezes.

Rascunho: .docx e .md soltos em Notas\\Tese. Aparece à parte, só como total.

O que conta no LaTeX: texto entre \\begin{document} e \\end{document}, com os arquivos
chamados por \\input, \\include e \\subfile, inclusive títulos, legendas e notas de rodapé.
Não conta: comentários, preâmbulo, equações, tabelas, código, referências, citações e rótulos.
O texto nunca sai daqui: quem chama recebe só números.
"""
from __future__ import annotations

import html
import posixpath
import re
import zipfile
from datetime import datetime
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
                 r"definecolor|rule|selectlanguage|fontsize|gls[a-zA-Z]*|ac[slf]?p?|bibitem)")
RE_INCLUSAO = re.compile(r"\\(?:input|include|subfile)\s*\{([^{}]+)\}")
RE_PALAVRA = re.compile(r"[^\W_]+(?:[-'’][^\W_]+)*")


class CopiaIlegivel(Exception):
    """ZIP incompleto (ainda baixando ou sincronizando) ou sem nenhum .tex."""


# ---------------------------------------------------------------- LaTeX

def _sem_comentarios(tex: str) -> str:
    tex = re.sub(r"\\begin\{(verbatim|lstlisting|minted|comment)\*?\}.*?\\end\{\1\*?\}", " ", tex, flags=re.S)
    return re.sub(r"(?<!\\)((?:\\\\)*)%.*", r"\1", tex)


def palavras_latex(tex: str) -> int:
    """Palavras do texto corrido de um trecho LaTeX, já sem preâmbulo."""
    t = _sem_comentarios(tex)
    for amb in AMBIENTES_FORA:
        t = re.sub(rf"\\begin\{{{amb}\*?\}}.*?\\end\{{{amb}\*?\}}", " ", t, flags=re.S)
    t = re.sub(r"(?<!\\)\$\$.*?(?<!\\)\$\$|\\\[.*?\\\]|\\\(.*?\\\)", " ", t, flags=re.S)
    t = re.sub(r"(?<!\\)\$[^$]*(?<!\\)\$", " ", t)
    t = re.sub(r"\\(?:begin|end)\s*\{[^{}]*\}(?:\s*\[[^\]]*\])?", " ", t)
    t = re.sub(r"\\href\s*\{[^{}]*\}", " ", t)                                   # fica só o texto do link
    t = re.sub(rf"\\{COMANDOS_FORA}\*?(?![a-zA-Z])\s*(?:\[[^\]]*\])*(?:\{{(?:[^{{}}]|\{{[^{{}}]*\}})*\}})*", " ", t)
    t = re.sub(r"\\[`'^\"~=.]\s*\{?\\?([a-zA-Z])\}?", r"\1", t)                   # acento antigo: \'{a}, \~ao
    t = re.sub(r"\\c\s*\{([cC])\}", r"\1", t)
    t = re.sub(r"\\[a-zA-Z]+\*?(?:\s*\[[^\]]*\])?", " ", t)                       # comando sai, argumento fica
    t = re.sub(r"\\.", " ", t)
    return len(RE_PALAVRA.findall(re.sub(r"[{}~]", " ", t)))


def _corpo(tex: str) -> str:
    m = re.search(r"\\begin\{document\}(.*?)(?:\\end\{document\}|\Z)", tex, re.S)
    return m.group(1) if m else tex


def palavras_projeto(arquivos: dict[str, str]) -> tuple[int, list[str]]:
    """(palavras, arquivos chamados e não encontrados) de um projeto {caminho: conteúdo}.

    Parte do arquivo principal e segue as inclusões: capítulo desligado do projeto não conta.
    """
    limpos = {posixpath.normpath(k.replace("\\", "/")): _sem_comentarios(v) for k, v in arquivos.items()}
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
                    return " " + montar(cand, base, pilha + (cand,)) + " "
            faltam.append(alvo)
            return " "
        return RE_INCLUSAO.sub(trocar, _corpo(limpos[nome]))

    principais = [n for n, t in limpos.items()
                  if re.search(r"\\documentclass(?!\s*\[[^\]]*\]\s*\{subfiles\})", t) and "\\begin{document}" in t]
    if not principais:
        return sum(palavras_latex(_corpo(t)) for t in limpos.values()), []
    # Projeto com mais de um documento (carta, material de apoio): vale main.tex ou, sem ele, o maior.
    main = sorted((n for n in principais if posixpath.basename(n).lower() == "main.tex"), key=lambda n: n.count("/"))
    total, perdidos = -1, []
    for nome in main[:1] or principais:
        faltam.clear()
        n = palavras_latex(montar(nome, posixpath.dirname(nome), (nome,)))
        if n > total:
            total, perdidos = n, sorted(set(faltam))
    return total, perdidos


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
                        if i.filename.lower().endswith(".tex") and i.file_size <= TETO_TEX}
        else:
            arqs = {a.relative_to(p).as_posix(): _decodificar(a.read_bytes()) for a in p.rglob("*.tex")
                    if ".git" not in a.parts and a.stat().st_size <= TETO_TEX}
    except (OSError, zipfile.BadZipFile, RuntimeError, NotImplementedError) as e:
        raise CopiaIlegivel(str(e)) from e
    if not arqs:
        raise CopiaIlegivel("nenhum arquivo .tex")
    return arqs


def _data(p: Path) -> float:
    if p.is_file():
        return p.stat().st_mtime
    return max((a.stat().st_mtime for a in p.rglob("*.tex")), default=p.stat().st_mtime)


def ler_overleaf(tese: Path) -> list[dict]:
    """Um registro por projeto, da cópia mais nova: nome, palavras (None se ilegível), data e aviso."""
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
    saida = []
    for data, p in sorted(novas.values(), key=lambda x: x[1].name.casefold()):
        reg = {"nome": _nome_projeto(p), "palavras": None, "copia": datetime.fromtimestamp(data).date().isoformat(), "aviso": ""}
        try:
            reg["palavras"], faltam = palavras_projeto(_ler(p))
            if faltam:
                reg["aviso"] = f"{len(faltam)} arquivo(s) chamado(s) no projeto não estão na cópia: {', '.join(faltam[:3])}"
        except CopiaIlegivel as e:
            reg["aviso"] = f"cópia ilegível ({e}); baixe o ZIP de novo"
        saida.append(reg)
    return saida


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
