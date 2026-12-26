"""
Progresso automático — números da semana sem digitar nada
=========================================================

Junta, por semana (segunda a domingo), o que já acontece no painel e no cofre:

  artigosLidos / paginasLidas  ← seus "Eu li" (páginas = tamanho do PDF)
  fichamentos                  ← Fichamentos\\ do cofre (campo data_do_fichamento)
  pagTese / pagArtigo          ← palavras dos projetos do Overleaf, em Notas\\Tese\\Overleaf
                                  (projeto cujo nome começa com "Artigo" ou "Qualificação"
                                  conta para a qualificação; os demais, para a tese).
                                  Word e Obsidian são rascunho: ver contar_escrita.py.
                                  1 página = PALAVRAS_POR_PAGINA (padrão 300).
  leiturasIA, revisoes, acerto, conversas ← leituras da IA, cartões respondidos,
                                  debates com o orientador

As palavras são fotografadas a cada salvamento e ao ligar o painel
(Leitura\\progresso_escrita.json). O texto do Overleaf só muda aqui quando chega uma
cópia nova do projeto. O site recebe só números (dados_progresso.js). Horas de estudo e
tarefas do IoT continuam manuais no Registro Semanal do site.
"""
from __future__ import annotations

import json
import re
from datetime import date, datetime, timedelta
from pathlib import Path

from contar_escrita import ler_overleaf, rascunho
from falhas import anotar


def segunda(d: date) -> date:
    return d - timedelta(days=d.weekday())


def contar_palavras(texto: str) -> int:
    texto = re.sub(r"^---\n.*?\n---\n", "", texto, count=1, flags=re.S)       # frontmatter
    texto = re.sub(r"<!--.*?-->", " ", texto, flags=re.S)                     # comentários
    texto = re.sub(r"\[\[([^\]|]*\|)?([^\]]*)\]\]", r"\2", texto)             # wikilinks
    texto = re.sub(r"[#*_>`|\[\]()-]", " ", texto)
    return len(re.findall(r"\w+", texto))


class Progresso:
    def __init__(self, biblioteca: Path, tese: Path, cofre, registro, revisao, raiz_site: Path, cfg: dict):
        self.arq = biblioteca / "progresso_escrita.json"
        self.tese, self.cofre, self.reg, self.rev = tese, cofre, registro, revisao
        self.site_js = raiz_site / "dados_progresso.js"
        self.ppp = int(cfg.get("PALAVRAS_POR_PAGINA") or 300)

    # ------------------------------------------------------------ escrita
    def _secoes(self, projetos: list[dict] | None = None) -> dict[str, int]:
        """{projeto: palavras}. Cópia ilegível mantém o último número, para não parecer texto apagado."""
        projetos = ler_overleaf(self.tese) if projetos is None else projetos
        hist = self._historico() if any(p["palavras"] is None for p in projetos) else {}
        ultimo = hist[max(hist)] if hist else {}
        return {p["nome"]: ultimo.get(p["nome"], 0) if p["palavras"] is None else p["palavras"] for p in projetos}

    def _historico(self) -> dict[str, dict[str, int]]:
        """{dia: {seção: palavras}}. Um arquivo ilegível (já apareceu um só com bytes
        zerados) é guardado à parte, com a data, e o histórico recomeça vazio."""
        if not self.arq.exists():
            return {}
        try:
            hist = json.loads(self.arq.read_text(encoding="utf-8"))
            if isinstance(hist, dict):
                return hist
        except (UnicodeDecodeError, json.JSONDecodeError):
            pass
        copia = self.arq.with_name(f"{self.arq.name}.ilegivel-{datetime.now():%Y%m%d-%H%M%S}")
        self.arq.replace(copia)
        anotar("Histórico de palavras", f"o arquivo estava ilegível e a contagem recomeçou do zero; guardei a cópia {copia.name}")
        return {}

    def escrita(self) -> dict:
        """Situação da escrita para a tela Hoje: oficial (Overleaf) e rascunho (Word e Obsidian)."""
        projetos = ler_overleaf(self.tese)
        atual = self.fotografar(projetos)
        return {"palavras": sum(atual.values()), "ppp": self.ppp,
                "projetos": [{**p, "palavras": atual[p["nome"]]} for p in projetos],
                "rascunho": rascunho(self.tese, contar_palavras)}

    def fotografar(self, projetos: list[dict] | None = None) -> dict[str, int]:
        """Guarda a contagem de palavras de hoje (a última do dia vale)."""
        atual = self._secoes(projetos)
        hist = self._historico()
        hoje = date.today().isoformat()
        if hist.get(hoje) != atual:
            hist[hoje] = atual
            self.arq.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.arq.with_suffix(".tmp")          # grava inteiro e só então troca
            tmp.write_text(json.dumps(hist, ensure_ascii=False, indent=1), encoding="utf-8")
            tmp.replace(self.arq)
        return atual

    @staticmethod
    def _tipo(secao: str) -> str:
        return "artigo" if secao.lower().startswith(("artigo", "qualifica")) else "tese"

    def _palavras_por_semana(self) -> dict[str, dict[str, int]]:
        """{segunda-feira: {'tese': palavras no fim da semana, 'artigo': ...}}"""
        hist = self._historico()
        fim_semana: dict[str, dict] = {}
        for dia in sorted(hist):
            fim_semana[segunda(date.fromisoformat(dia)).isoformat()] = hist[dia]   # o último dia da semana prevalece
        saida = {}
        for sem, secoes in fim_semana.items():
            t = {"tese": 0, "artigo": 0}
            for nome, n in secoes.items():
                t[self._tipo(nome)] += n
            saida[sem] = t
        return saida

    # ------------------------------------------------------------ semanas
    def semanas(self) -> list[dict]:
        S: dict[str, dict] = {}

        def sem(iso: str) -> dict:
            k = segunda(date.fromisoformat(iso[:10])).isoformat()
            return S.setdefault(k, {"semana": k, "artigosLidos": 0, "paginasLidas": 0, "fichamentos": 0,
                                    "pagTese": 0.0, "pagArtigo": 0.0, "leiturasIA": 0, "revisoes": 0,
                                    "acertos": 0, "conversas": 0})

        for e in self.reg.carregar().values():
            h = e.get("humano")
            if h:
                s = sem(h["data"])
                s["artigosLidos"] += h.get("estado") != "parte"     # artigo lido = marcado "inteiro" por ele
                s["paginasLidas"] += int(h.get("paginas") or 0)     # parte: só as páginas que ele informou
            for ex in e.get("ia", []):
                if ex.get("status") == "ok" and ex.get("fim"):
                    sem(ex["fim"])["leiturasIA"] += 1

        if self.cofre and (self.cofre.raiz / "Fichamentos").is_dir():
            for f in (self.cofre.raiz / "Fichamentos").glob("*— Fichamento —*.md"):
                m = re.search(r"^data_do_fichamento:\s*\"?(\d{4}-\d{2}-\d{2})", f.read_text(encoding="utf-8"), re.M)
                if m:
                    sem(m.group(1))["fichamentos"] += 1

        for c in self.rev.carregar():
            for h in c["historico"]:
                s = sem(h["data"])
                s["revisoes"] += 1
                s["acertos"] += bool(h["lembrou"])

        debates = self.tese / "Debates"
        if debates.is_dir():
            for f in debates.glob("*.md"):
                for d, m, a in re.findall(r"^## (\d{2})/(\d{2})/(\d{4})", f.read_text(encoding="utf-8"), re.M):
                    sem(f"{a}-{m}-{d}")["conversas"] += 1

        anterior = {"tese": 0, "artigo": 0}
        for k, t in sorted(self._palavras_por_semana().items()):
            s = sem(k)
            s["pagTese"] = round(max(0, t["tese"] - anterior["tese"]) / self.ppp, 1)
            s["pagArtigo"] = round(max(0, t["artigo"] - anterior["artigo"]) / self.ppp, 1)
            anterior = t

        saida = []
        for k in sorted(S):
            s = S[k]
            s["acerto"] = round(100 * s["acertos"] / s["revisoes"]) if s["revisoes"] else None
            del s["acertos"]
            if any(v for kk, v in s.items() if kk not in ("semana", "acerto")):
                saida.append(s)
        return saida

    # ------------------------------------------------------------ site
    def escrever_site(self) -> None:
        atual = self.fotografar()
        tot = {"tese": 0, "artigo": 0}
        for nome, n in atual.items():
            tot[self._tipo(nome)] += n
        dados = {
            "atualizado": datetime.now().isoformat(timespec="minutes"),
            "palavras_por_pagina": self.ppp,
            "escrita_atual": {"tese_palavras": tot["tese"], "artigo_palavras": tot["artigo"],
                              "tese_paginas": round(tot["tese"] / self.ppp, 1),
                              "artigo_paginas": round(tot["artigo"] / self.ppp, 1),
                              "secoes": len(atual)},
            "semanas": self.semanas(),
        }
        self.site_js.write_text("// Gerado pelo Painel de Estudo (painel_local/progresso.py). Só números.\n"
                                "window.DADOS_PROGRESSO = " + json.dumps(dados, ensure_ascii=False, indent=1) + ";\n",
                                encoding="utf-8")
