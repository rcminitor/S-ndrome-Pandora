# -*- coding: utf-8 -*-
"""Correção de português de fichamento ou trecho, sem mudar o sentido nem aumentar o texto.

Duas fontes de correção, sempre pontuais (trecho original -> forma correta -> regra):
1. Regras fixas, no código, só para erros sem ambiguidade (crase antes de verbo, "haja visto",
   palavra repetida, acento que falta em palavra que não existe sem ele).
2. O modelo local, opcional: a resposta dele passa por uma trava que recusa qualquer troca que
   mude número, negação, tamanho ou muitas letras. O que muda o sentido não passa.

Citações diretas, links, código e o cabeçalho YAML nunca são tocados.
Nada é gravado no cofre: a tela mostra antes e depois, e quem decide é o Romulo.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from difflib import SequenceMatcher

from idioma import tem_chines

NEGACOES = {"não", "nunca", "nem", "sem", "nenhum", "nenhuma", "jamais", "nada", "ninguém"}
MAX_CHARS_ORIGINAL = 80
SEMELHANCA_MIN = 0.6

# Palavra sem acento que não existe em português (não pegar "esta", "e", "analise", que existem).
SEM_ACENTO = {
    "nao": "não", "tambem": "também", "atraves": "através", "porem": "porém", "apos": "após",
    "tres": "três", "voce": "você", "estao": "estão", "entao": "então", "sao": "são",
    "alem": "além", "atras": "atrás", "fisiologico": "fisiológico", "patologico": "patológico",
    "clinico": "clínico", "clinica": "clínica", "diagnostico": "diagnóstico", "especie": "espécie",
    "especies": "espécies", "hipotese": "hipótese", "hipoteses": "hipóteses", "urinario": "urinário",
    "urinaria": "urinária", "cronico": "crônico", "cronica": "crônica",
}
EXCECOES_CRASE_VERBO = {"mulher", "colher", "lugar", "par", "mar", "bar", "ar", "lar", "talher"}

REGRAS_FIXAS: list[tuple[str, object, str]] = [
    (r"\bà partir\b", "a partir", "Crase: não há crase antes de verbo (\"a partir\")."),
    (r"\bà (?!partir\b)([a-zç]+(?:ar|er|ir))\b",
     lambda m: None if m.group(1).lower() in EXCECOES_CRASE_VERBO else f"a {m.group(1)}",
     "Crase: não há crase antes de verbo."),
    (r"\bhaja visto\b", "haja vista", "Expressão fixa: o certo é \"haja vista\"."),
    (r"\bafim de\b", "a fim de", "Grafia: \"a fim de\" (finalidade) é separado; \"afim\" quer dizer semelhante."),
    (r"\ba nível de\b", "em nível de", "Expressão: \"a nível de\" é modismo; use \"em nível de\" ou \"no âmbito de\"."),
    (r"\bhouveram\b", "houve", "Concordância: \"haver\" no sentido de existir não vai para o plural."),
    (r"\bfazem (\d+|dois|duas|três|quatro|cinco|seis|sete|oito|nove|dez|muitos|vários) anos\b",
     lambda m: f"faz {m.group(1)} anos", "Concordância: \"fazer\" indicando tempo não vai para o plural."),
    # Artigo plural + substantivo no plural + "tem"/"vem": o verbo leva circunflexo. "as vezes tem" fica de fora (crase).
    (r"\b((?:os|as)\s+(?!vezes\b)[a-zà-ÿ]+s)\s+(tem|vem)\b",
     lambda m: f"{m.group(1)} {'têm' if m.group(2).lower() == 'tem' else 'vêm'}",
     "Acentuação: o verbo no plural leva circunflexo (\"eles têm\", \"eles vêm\")."),
    (r"\bporisso\b", "por isso", "Grafia: \"por isso\" é separado."),
    (r"\bdevido o\b", "devido ao", "Regência: \"devido\" pede a preposição \"a\" (devido ao, devido à)."),
    (r"\bdevido os\b", "devido aos", "Regência: \"devido\" pede a preposição \"a\" (devido aos)."),
    (r"\b([A-Za-zÀ-ÿ]{2,})\s+\1\b", lambda m: m.group(1), "Palavra repetida."),
    (r"\s+([,;.])(?=\s|$)", lambda m: m.group(1), "Pontuação: sem espaço antes de vírgula, ponto e vírgula ou ponto."),
]
REGRA_SEM_ACENTO = "Acentuação: esta palavra leva acento."
# Só aviso, sem correção automática: depende do contexto.
AVISOS_FIXOS: list[tuple[str, str]] = [
    (r"\b(o|a|os|as) mesm[oa]s? (é|foi|são|foram|tem|têm|apresenta|apresentou|apresentam|possui|possuem)\b",
     "Vício de tese: \"o mesmo\" usado como pronome; troque por \"ele\", \"ela\" ou pelo nome."),
]
# "A doença e causada pelo estresse": a frase abre sem verbo nenhum antes do "e". Só aviso, porque "O gato doente
# e tratado por alguém melhorou" também existe.
RE_E_SEM_ACENTO = re.compile(r"(?:^|(?<=[.!?]\s))([A-ZÀ-Ý][^.,;:!?()\n]{2,70}?)\s(e\s+[a-zà-ÿ]+[ai]d[oa]s?\s+(?:por|pel[oa]s?))\b", re.M)
RE_VERBO_ANTES = re.compile(r"\b(é|são|foi|foram|era|eram|está|estão|tem|têm|ser|sendo|fica|ficam|parece|pode|podem)\b|[a-z](ou|aram|eram|iram)\b", re.I)
REGRA_E_SEM_ACENTO = "Acentuação: confira este \"e\". Se for o verbo ser, leva acento (\"é\"); sem acento, ele só junta palavras."


@dataclass
class Correcao:
    inicio: int
    fim: int
    original: str
    correcao: str | None   # None = só aviso
    regra: str
    origem: str = "regra fixa"

    def como_dict(self, texto: str) -> dict:
        return {"linha": texto.count("\n", 0, self.inicio) + 1, "original": self.original,
                "correcao": self.correcao, "regra": self.regra, "origem": self.origem}


# ---------------------------------------------------------------- partes protegidas

RE_PROTEGIDOS = re.compile(
    r"[\"“][^\"“”\n]*[\"”]"        # citação direta
    r"|`[^`\n]*`"                    # código
    r"|\[\[[^\]]*\]\]"               # wikilink
    r"|\]\([^)]*\)"                  # destino de link markdown
    r"|https?://\S+"                 # endereço
    r"|\bdoi:\s*\S+",
    re.IGNORECASE,
)


def trechos_protegidos(texto: str) -> list[tuple[int, int]]:
    """Intervalos que não podem ser corrigidos: YAML, citações, blocos > [!quote], links e código."""
    spans: list[tuple[int, int]] = []
    if texto.startswith("---"):
        fim = texto.find("\n---", 3)
        if fim != -1:
            spans.append((0, fim + 4))
    pos, em_quote = 0, False
    for linha in texto.splitlines(keepends=True):
        sem_quebra = linha.rstrip("\n")
        if re.match(r"^>\s*\[!(quote|cite)\]", sem_quebra, re.IGNORECASE):
            em_quote = True
        elif not sem_quebra.startswith(">"):
            em_quote = False
        if em_quote and not re.match(r"^>\s*\[!", sem_quebra):
            spans.append((pos, pos + len(linha)))
        pos += len(linha)
    spans += [(m.start(), m.end()) for m in RE_PROTEGIDOS.finditer(texto)]
    return spans


def _livre(inicio: int, fim: int, spans: list[tuple[int, int]]) -> bool:
    return all(fim <= a or inicio >= b for a, b in spans)


# ---------------------------------------------------------------- regras fixas

def _ajustar_caixa(original: str, correcao: str) -> str:
    if original[:1].isupper() and correcao[:1].islower():
        return correcao[:1].upper() + correcao[1:]
    return correcao


def correcoes_fixas(texto: str) -> list[Correcao]:
    spans = trechos_protegidos(texto)
    achadas: list[Correcao] = []
    for padrao, troca, regra in REGRAS_FIXAS:
        for m in re.finditer(padrao, texto, re.IGNORECASE):
            if not _livre(m.start(), m.end(), spans):
                continue
            nova = troca(m) if callable(troca) else troca
            if nova is None or nova == m.group(0):
                continue
            achadas.append(Correcao(m.start(), m.end(), m.group(0), _ajustar_caixa(m.group(0), nova), regra))
    for m in re.finditer(r"\b[a-zA-Z]+\b", texto):
        certo = SEM_ACENTO.get(m.group(0).lower())
        if certo and _livre(m.start(), m.end(), spans):
            achadas.append(Correcao(m.start(), m.end(), m.group(0), _ajustar_caixa(m.group(0), certo), REGRA_SEM_ACENTO))
    for padrao, regra in AVISOS_FIXOS:
        for m in re.finditer(padrao, texto, re.IGNORECASE):
            if _livre(m.start(), m.end(), spans):
                achadas.append(Correcao(m.start(), m.end(), m.group(0), None, regra))
    for m in RE_E_SEM_ACENTO.finditer(texto):
        if not RE_VERBO_ANTES.search(m.group(1)) and _livre(m.start(2), m.end(2), spans):
            achadas.append(Correcao(m.start(2), m.end(2), m.group(2), None, REGRA_E_SEM_ACENTO))
    return _sem_sobreposicao(achadas)


def _sem_sobreposicao(correcoes: list[Correcao]) -> list[Correcao]:
    saida: list[Correcao] = []
    for c in sorted(correcoes, key=lambda c: (c.inicio, -(c.fim - c.inicio))):
        if all(c.inicio >= o.fim or c.fim <= o.inicio for o in saida):
            saida.append(c)
    return saida


# ---------------------------------------------------------------- correções do modelo

PROMPT_SISTEMA_MODELO = """Você revisa o português de notas de estudo do Romulo, que é disléxico. Responda só com JSON.

Corrija apenas ortografia, acentuação, crase, concordância verbal e nominal, regência e pontuação.
Não mude o sentido, não troque palavra por sinônimo, não reescreva frase, não acrescente nem tire informação.
Não mexa em número, nome próprio, sigla, citação entre aspas, link nem termo em inglês.
Cada correção é pontual: o trecho original exato (no máximo 8 palavras, copiado letra por letra do texto) e a forma correta.

Formato: [{"original": "...", "correcao": "...", "regra": "nome da regra em uma frase"}]
Se não houver erro, responda []."""


def montar_prompt_modelo(texto: str) -> tuple[str, str]:
    return PROMPT_SISTEMA_MODELO, f"Texto:\n\"\"\"\n{texto.strip()}\n\"\"\""


def ler_resposta_modelo(resposta: str) -> list[dict] | None:
    """Extrai a lista JSON da resposta do modelo; None = veio fora do formato (não é o mesmo que nenhuma correção)."""
    m = re.search(r"\[.*\]", resposta or "", re.DOTALL)
    if not m:
        return None
    try:
        dados = json.loads(m.group(0))
    except json.JSONDecodeError:
        return None
    return [d for d in dados if isinstance(d, dict) and isinstance(d.get("original"), str)
            and isinstance(d.get("correcao"), str) and not tem_chines(d["original"], d["correcao"])]


def _palavras(t: str) -> list[str]:
    return re.findall(r"\w+", t.lower())


def motivo_recusa(original: str, correcao: str) -> str:
    """'' se a troca é pontual e segura; senão, o motivo da recusa."""
    original, correcao = original.strip(), correcao.strip()
    if not original or original == correcao:
        return "sem mudança"
    if len(original) > MAX_CHARS_ORIGINAL:
        return "trecho longo demais para correção pontual"
    if re.findall(r"\d+", original) != re.findall(r"\d+", correcao):
        return "mudaria um número"
    neg_o = [p for p in _palavras(original) if p in NEGACOES]
    neg_c = [p for p in _palavras(correcao) if p in NEGACOES]
    if neg_o != neg_c:
        return "mudaria uma negação (muda o sentido)"
    if len(correcao) > len(original) + max(4, int(len(original) * 0.25)):
        return "aumentaria o texto"
    if abs(len(correcao.split()) - len(original.split())) > 1:
        return "mudaria o número de palavras"
    if SequenceMatcher(None, original.lower(), correcao.lower()).ratio() < SEMELHANCA_MIN:
        return "troca grande demais (parece reescrita)"
    return ""


def correcoes_do_modelo(texto: str, propostas: list[dict], ja_tomadas: list[Correcao]) -> tuple[list[Correcao], list[dict]]:
    """Passa as propostas do modelo pela trava. Devolve (aceitas, recusadas com motivo)."""
    spans = trechos_protegidos(texto)
    aceitas: list[Correcao] = []
    recusadas: list[dict] = []
    ocupadas = [(c.inicio, c.fim) for c in ja_tomadas]
    for p in propostas:
        original, nova = p["original"].strip(), p["correcao"].strip()
        regra = str(p.get("regra") or "Correção de português").strip()[:160]
        motivo = motivo_recusa(original, nova)
        pos = -1
        if not motivo:
            inicio = 0
            while True:
                pos = texto.find(original, inicio)
                if pos == -1:
                    break
                fim = pos + len(original)
                if _livre(pos, fim, spans) and _livre(pos, fim, ocupadas):
                    break
                inicio = pos + 1
            if pos == -1:
                motivo = "o trecho não existe no texto fora de citação, link ou código"
        if motivo:
            recusadas.append({"original": original, "correcao": nova, "motivo": motivo})
            continue
        c = Correcao(pos, pos + len(original), original, nova, regra, "modelo")
        aceitas.append(c)
        ocupadas.append((c.inicio, c.fim))
    return aceitas, recusadas


# ---------------------------------------------------------------- resultado

def aplicar(texto: str, correcoes: list[Correcao]) -> str:
    partes, pos = [], 0
    for c in sorted(correcoes, key=lambda c: c.inicio):
        if c.correcao is None or c.inicio < pos:
            continue
        partes += [texto[pos:c.inicio], c.correcao]
        pos = c.fim
    partes.append(texto[pos:])
    return "".join(partes)


def revisar(texto: str, propostas_modelo: list[dict] | None = None) -> dict:
    """Junta regras fixas e modelo (opcional) e devolve antes e depois, sem gravar nada."""
    fixas = correcoes_fixas(texto)
    do_modelo, recusadas = correcoes_do_modelo(texto, propostas_modelo or [], fixas) if propostas_modelo else ([], [])
    todas = sorted(fixas + do_modelo, key=lambda c: c.inicio)
    corrigido = aplicar(texto, todas)
    aumento = len(corrigido) - len(texto)
    if aumento > max(20, len(texto) // 50) and do_modelo:
        # Trava final: o texto não pode crescer. Fica só o que vem das regras fixas.
        recusadas += [{"original": c.original, "correcao": c.correcao, "motivo": "o texto cresceria"} for c in do_modelo]
        todas = fixas
        corrigido = aplicar(texto, todas)
        aumento = len(corrigido) - len(texto)
    return {
        "correcoes": [c.como_dict(texto) for c in todas if c.correcao is not None],
        "avisos": [c.como_dict(texto) for c in todas if c.correcao is None],
        "recusadas": recusadas,
        "texto_corrigido": corrigido,
        "caracteres_antes": len(texto),
        "caracteres_depois": len(corrigido),
        "aumento": aumento,
    }


def relatorio(resultado: dict) -> str:
    linhas = [f"{len(resultado['correcoes'])} correções de português, "
              f"{len(resultado['avisos'])} avisos. Tamanho: {resultado['caracteres_antes']} → "
              f"{resultado['caracteres_depois']} caracteres. Nada foi gravado: você decide o que trocar."]
    if resultado["correcoes"]:
        linhas += ["", "Antes → depois:"]
        linhas += [f"- linha {c['linha']}: \"{c['original']}\" → \"{c['correcao']}\". {c['regra']}"
                   + (" (sugerido pelo modelo)" if c["origem"] == "modelo" else "")
                   for c in resultado["correcoes"]]
    if resultado["avisos"]:
        linhas += ["", "Para você olhar (sem troca automática):"]
        linhas += [f"- linha {c['linha']}: \"{c['original']}\". {c['regra']}" for c in resultado["avisos"]]
    if resultado["recusadas"]:
        linhas += ["", f"Recusei {len(resultado['recusadas'])} sugestões do modelo que podiam mudar o sentido:"]
        linhas += [f"- \"{r['original']}\" → \"{r['correcao']}\": {r['motivo']}" for r in resultado["recusadas"][:10]]
    return "\n".join(linhas)
