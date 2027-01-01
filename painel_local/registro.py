"""
Registro de leituras — o que a IA leu, o que você leu, e o que vai para o site
=============================================================================

• registro_leituras.json (na pasta Leitura do cofre, PRIVADO): tudo, inclusive
  as suas notas e cada execução da IA.
• Historico_IA\\<artigo>\\<data_hora>\\ : cópia de TODA leitura feita pela IA
  (relatório .md, dados .json e o registro da execução). Nada é sobrescrito.
• dados_leituras.js (no repositório do site, PÚBLICO): só título, datas e
  contagens — sem tradução, sem PDF, sem as suas notas. É enviado ao GitHub
  sozinho (git commit + push) a cada início/fim de leitura e a cada marcação sua
  (não li / li uma parte / li inteiro).
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import threading
from datetime import datetime
from pathlib import Path

from atualizar_repo import LIMITE_COMMIT, puxar
from cofre import estado_leitura
from falhas import anotar, vigiar

TRAVA = threading.Lock()
TRAVA_SITE = threading.Lock()
# faltam: mudanças do GitHub que este PC não tem; a_enviar: commits daqui que não subiram;
# religar: chegou código novo do painel, que só vale quando ele for aberto de novo.
SITE = {"ok": None, "quando": "", "erro": "", "enviando": False, "faltam": 0, "a_enviar": 0, "religar": False}
COFRE_ST = {"ok": None, "quando": "", "erro": ""}
ESTADOS_LEITURA = ("nao_lido", "parte", "inteiro")


def faixa_paginas(texto: str, total: int = 0) -> tuple[str, int]:
    """"1-5, 9" → ("1–5, 9", 6). Páginas do PDF; vazio vale (parte sem páginas informadas)."""
    pags: set[int] = set()
    for pedaco in re.split(r"[,;]", texto or ""):
        pedaco = pedaco.strip()
        if not pedaco:
            continue
        m = re.fullmatch(r"(\d+)\s*(?:[-–—]|a|até)\s*(\d+)|(\d+)", pedaco)
        if not m:
            raise ValueError(f"Não entendi as páginas “{pedaco}”. Use, por exemplo: 1-5, 9")
        ini, fim = (int(m.group(1)), int(m.group(2))) if m.group(1) else (int(m.group(3)),) * 2
        if ini < 1 or fim < ini or fim - ini > 5000:
            raise ValueError(f"Intervalo de páginas inválido: “{pedaco}”.")
        if total and fim > total:
            raise ValueError(f"O PDF tem {total} páginas; “{pedaco}” passa disso.")
        pags.update(range(ini, fim + 1))
    faixas, ordem = [], sorted(pags)
    for p in ordem:
        if faixas and p == faixas[-1][1] + 1:
            faixas[-1][1] = p
        else:
            faixas.append([p, p])
    return ", ".join(f"{a}–{b}" if a != b else str(a) for a, b in faixas), len(pags)


class Registro:
    def __init__(self, biblioteca: Path, raiz_site: Path, publicar: bool = True, cofre=None):
        self.cofre = cofre if cofre is not None and cofre.ativo else None
        self.extras: list[tuple[str, callable]] = []     # outros arquivos do site (ex.: dados_revisao.js)
        self._timer: threading.Timer | None = None
        self.biblioteca = biblioteca
        self.arq = biblioteca / "registro_leituras.json"
        self.hist = biblioteca / "Historico_IA"
        self.site_js = raiz_site / "dados_leituras.js"
        self.raiz_site = raiz_site
        self.publicar_ativo = publicar

    # ------------------------------------------------------------ base
    def carregar(self) -> dict:
        if self.arq.exists():
            try:
                return json.loads(self.arq.read_text(encoding="utf-8"))
            except Exception:
                copia = self.arq.with_suffix(".json.bak")
                shutil.copy2(self.arq, copia)                               # nunca perde o antigo
                anotar("Registro de leituras", "o arquivo com as suas marcações estava ilegível e o painel recomeçou vazio; "
                                               f"guardei a cópia {copia.name} na pasta Leitura")
        return {}

    def _salvar(self, reg: dict) -> None:
        self.arq.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.arq.with_suffix(".tmp")
        tmp.write_text(json.dumps(reg, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.arq)

    @staticmethod
    def agora() -> str:
        return datetime.now().isoformat(timespec="minutes")

    def _entrada(self, reg: dict, pdf: Path) -> dict:
        return reg.setdefault(pdf.stem, {"titulo": pdf.stem, "ia": [], "humano": None})

    def resumo(self, stem: str, reg: dict | None = None) -> dict | None:
        e = (self.carregar() if reg is None else reg).get(stem)
        if not e:
            return None
        ult = e["ia"][-1] if e["ia"] else None
        return {"ia_vezes": len(e["ia"]), "ia_ultima": ult, "humano": e["humano"]}

    # ------------------------------------------------------------ eventos
    def ia_inicio(self, pdf: Path, opcoes: dict) -> None:
        with TRAVA:
            reg = self.carregar()
            e = self._entrada(reg, pdf)
            e["ia"].append({"inicio": self.agora(), "fim": "", "status": "lendo", "opcoes": opcoes})
            self._salvar(reg)
        self.publicar(f"IA começou a ler {pdf.stem}")

    def ia_fim(self, pdf: Path, ok: bool, log: list[str]) -> str:
        """Guarda a versão no histórico e as contagens. Devolve a pasta da versão."""
        md = pdf.with_name(pdf.stem + ".leitura.md")
        js = pdf.with_name(pdf.stem + ".leitura.json")
        texto_log = "\n".join(log)
        with TRAVA:
            reg = self.carregar()
            e = self._entrada(reg, pdf)
            if not e["ia"] or e["ia"][-1]["status"] != "lendo":
                e["ia"].append({"inicio": self.agora(), "opcoes": {}})
            ex = e["ia"][-1]
            versao = datetime.now().strftime("%Y-%m-%d_%H%M%S")
            pasta = self.hist / pdf.stem[:80] / versao
            pasta.mkdir(parents=True, exist_ok=True)
            for arq in (md, js):
                if arq.exists():
                    shutil.copy2(arq, pasta / arq.name)
            (pasta / "registro_da_execucao.txt").write_text(texto_log, encoding="utf-8")
            ex.update({"fim": self.agora(), "status": "ok" if ok else "erro", "versao": versao,
                       "reserva_paga": "RESERVA PAGA" in texto_log})
            m = re.search(r"tokens usados: (\d+)", texto_log)
            ex["tokens"] = int(m.group(1)) if m else None
            if ok and js.exists():
                ex.update(self._contagens(js))
            self._salvar(reg)
        self._no_cofre(pdf)
        self.publicar(f"IA terminou de ler {pdf.stem}")
        return str(pasta)

    @staticmethod
    def _contagens(js: Path) -> dict:
        try:
            d = json.loads(js.read_text(encoding="utf-8"))
        except Exception:
            return {}
        refs = d.get("referencias", [])
        return {
            "paragrafos": len(d.get("trechos", [])),
            "relevantes": len(d.get("relevantes", [])),
            "traduzidos": sum(1 for t in d.get("trechos", []) if t.get("traducao")),
            "referencias": len(refs),
            "citadas": sum(1 for r in refs if r.get("citada_em")),
            "baixadas": sum(1 for r in refs if r.get("arquivo")),
        }

    def marcar_leitura(self, pdf: Path, estado: str, paginas: str = "", nota: str = "") -> dict | None:
        """A marcação é do Romulo: "inteiro", "parte" (com as páginas que ele leu) ou "nao_lido"
        (apaga a marcação). O painel não deduz nada: grava o que ele escolheu."""
        if estado not in ESTADOS_LEITURA:
            raise ValueError("Escolha: não li, li uma parte ou li inteiro.")
        total = self._paginas(pdf)
        if estado == "inteiro":
            h = {"data": self.agora(), "nota": nota.strip(), "estado": "inteiro", "paginas": total}
        elif estado == "parte":
            faixa, n = faixa_paginas(paginas, total)
            h = {"data": self.agora(), "nota": nota.strip(), "estado": "parte", "paginas_lidas": faixa, "paginas": n}
        else:
            h = None
        with TRAVA:
            reg = self.carregar()
            self._entrada(reg, pdf)["humano"] = h
            self._salvar(reg)
        self._no_cofre(pdf)
        rotulo = {"inteiro": "leu inteiro", "parte": "leu uma parte de", "nao_lido": "desmarcou a leitura de"}[estado]
        self.publicar(f"Romulo {rotulo} {pdf.stem}")
        return h

    def marcas(self) -> dict[str, dict]:
        """nome do PDF (sem .pdf, minúsculo) → marcação do Romulo, sem a nota."""
        return {stem.lower(): {"estado": estado_leitura(e["humano"]), "paginas_lidas": e["humano"].get("paginas_lidas", ""),
                               "paginas": e["humano"].get("paginas", 0), "data": e["humano"].get("data", "")}
                for stem, e in self.carregar().items() if e.get("humano")}

    @staticmethod
    def _paginas(pdf: Path) -> int:
        """Tamanho do PDF (para o 'páginas lidas' do acompanhamento)."""
        try:
            import pymupdf
            with pymupdf.open(pdf) as d:
                return d.page_count
        except Exception:
            js = pdf.with_name(pdf.stem + ".leitura.json")
            try:
                return max(t["pagina"] for t in json.loads(js.read_text(encoding="utf-8"))["trechos"])
            except Exception:
                return 0

    def _no_cofre(self, pdf: Path) -> None:
        """Leva o evento para as notas do cofre (fonte, MOC, Fila, Índice). Falha aqui não
        derruba o painel: fica registrada e aparece na tela."""
        if not self.cofre:
            return
        try:
            reg = self.carregar()
            fonte = self.cofre.fonte_do_pdf(pdf.name)
            if fonte:
                rel_hist = self.hist.relative_to(self.cofre.raiz).as_posix() if self.hist.is_relative_to(self.cofre.raiz) else "Historico_IA"
                self.cofre.atualizar_fonte(fonte, reg[pdf.stem], rel_hist)
            self.cofre.atualizar_indice(reg)
            COFRE_ST.update(ok=True, quando=self.agora(), erro="")
        except Exception as e:
            COFRE_ST.update(ok=False, quando=self.agora(), erro=f"{type(e).__name__}: {e}")

    def versoes(self, stem: str) -> list[str]:
        p = self.hist / stem[:80]
        return sorted((v.name for v in p.iterdir() if v.is_dir()), reverse=True) if p.exists() else []

    def arquivo_versao(self, stem: str, versao: str) -> Path | None:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}_\d{6}", versao):
            return None
        md = self.hist / stem[:80] / versao / f"{stem}.leitura.md"
        return md if md.exists() else None

    # ------------------------------------------------------------ site
    def dados_publicos(self) -> list[dict]:
        saida = []
        por_stem = {k.rsplit(".", 1)[0]: v for k, v in self.cofre.fontes_por_pdf().items()} if self.cofre else {}
        for e in self.carregar().values():
            ult = e["ia"][-1] if e["ia"] else {}
            f = (self.cofre.fonte_do_pdf(e["titulo"] + ".pdf") if self.cofre else None) or por_stem.get(e["titulo"].lower()) or {}
            saida.append({
                "titulo": f.get("titulo") or e["titulo"],
                "codigo": f.get("codigo", ""),
                "status_cofre": f.get("status", ""),
                "ia_vezes": len(e["ia"]),
                "ia_inicio": ult.get("inicio", ""),
                "ia_fim": ult.get("fim", ""),
                "ia_status": ult.get("status", ""),
                **{k: ult.get(k) for k in ("relevantes", "traduzidos", "referencias", "citadas", "baixadas")},
                "eu_li": (e["humano"] or {}).get("data", ""),          # a nota NÃO vai para o site
                "eu_li_estado": estado_leitura(e["humano"]),
                "eu_li_paginas": (e["humano"] or {}).get("paginas_lidas", ""),
                "pdf": e["titulo"],
            })
        # Fichamento existente não comprova uma nova execução nem leitura humana.
        # Só integra fontes ativas com status concluído e arquivo correspondente.
        if self.cofre:
            from fichamentos import ler_fichamentos
            from acervo_ativo import codigos_ativos
            from cofre import _norm
            ativos = codigos_ativos(self.raiz_site, self.cofre.raiz)
            fichas = {str(f["codigo"]): f for f in ler_fichamentos(self.cofre.raiz)}
            for fonte in self.cofre.todas():
                codigo = str(fonte["codigo"])
                if codigo not in ativos or codigo not in fichas:
                    continue
                if not any(_norm(fonte["status"]) == s or _norm(fonte["status"]).startswith(s + " (")
                           for s in ("fichamento concluido", "utilizado no texto")):
                    continue
                ficha = fichas[codigo]
                linha = next((x for x in saida if x["codigo"] == codigo), None)
                if linha is None:
                    linha = dict(titulo=fonte["titulo"], codigo=codigo,
                                 status_cofre=fonte["status"], pdf=Path(fonte["pdf"]).stem,
                                 ia_vezes=None, ia_inicio="", ia_fim="", ia_status="",
                                 relevantes=None, traduzidos=None, referencias=None,
                                 citadas=None, baixadas=None, eu_li="",
                                 eu_li_estado="nao_lido", eu_li_paginas="")
                    saida.append(linha)
                linha.update(fichamento_confirmado=True,
                             fichamento_arquivo=ficha["arquivo"],
                             fichamento_data=ficha["data"],
                             fichamento_data_origem=ficha["data_origem"])
            from registro_agentes import integrar, integrar_fichamentos
            self.avisos_agentes = integrar(saida, self.cofre, self.raiz_site)
            self.avisos_agentes.extend(integrar_fichamentos(saida, self.cofre, self.raiz_site))
            from contar_leituras import integrar_contagens
            self.avisos_agentes.extend(integrar_contagens(saida, self.cofre.raiz))
        return sorted(saida, key=lambda x: x["eu_li"] or x["ia_inicio"], reverse=True)

    def sincronizar_inventario_site(self) -> bool:
        """dados_inventario.js do site passa a mostrar o status das notas do cofre."""
        inv = self.raiz_site / "dados_inventario.js"
        if not self.cofre or not inv.exists():
            return False
        bruto = inv.read_text(encoding="utf-8-sig")
        itens = json.loads(bruto[bruto.index("["): bruto.rindex("]") + 1])
        status = self.cofre.status_por_codigo()
        mudou = False
        for it in itens:
            novo = status.get(str(it.get("codigo")))
            if novo and it.get("status") != novo:
                it["status"] = novo
                mudou = True
        if mudou:
            inv.write_text("window.DADOS_INVENTARIO = " + json.dumps(itens, ensure_ascii=False, indent=4) + ";\n",
                           encoding="utf-8")
        return mudou

    def escrever_site(self) -> None:
        for nome, escrever in self.extras:
            with vigiar(f"Arquivo do site {nome}"):
                escrever()
        self.sincronizar_inventario_site()
        self.site_js.write_text(
            "// Gerado pelo Painel de Estudo (painel_local/registro.py). Só títulos, datas e contagens.\n"
            "window.DADOS_LEITURAS = " + json.dumps(self.dados_publicos(), ensure_ascii=False, indent=1) + ";\n",
            encoding="utf-8")

    def publicar_depois(self, motivo: str, segundos: int = 120) -> None:
        """Junta vários eventos seguidos (ex.: uma sessão de revisão) num envio só."""
        if self._timer and self._timer.is_alive():
            return
        self._timer = threading.Timer(segundos, self.publicar, args=(motivo,))
        self._timer.daemon = True
        self._timer.start()

    def publicar(self, motivo: str) -> None:
        if self.publicar_ativo:
            threading.Thread(target=self._publicar, args=(motivo,), daemon=True).start()
        else:
            self.escrever_site()

    def _git(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(["git", "-C", str(self.raiz_site), *args], capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=LIMITE_COMMIT if args[0] == "commit" else 180,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),   # sem piscar janelas pretas
                              env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})

    def conferir_github(self) -> None:
        """Conta o que falta neste PC e o que ainda não subiu. Só consulta: não muda nenhum arquivo daqui."""
        if not self.publicar_ativo:
            return
        with TRAVA_SITE:
            if self._git("fetch", "-q").returncode != 0:
                return                                  # sem internet: vale a última contagem
            r = self._git("rev-list", "--left-right", "--count", "HEAD...@{upstream}")
            if r.returncode == 0:
                a_enviar, faltam = map(int, r.stdout.split())
                SITE.update(faltam=faltam, a_enviar=a_enviar)

    def _publicar(self, motivo: str) -> None:
        with TRAVA_SITE:
            SITE["enviando"] = True
            try:
                antes = self._git("rev-parse", "HEAD").stdout.strip()
                puxar(self._git)
                if antes and self._git("diff", "--quiet", antes, "HEAD", "--",
                                       "painel_local/*.py", "painel_ia/*.py").returncode == 1:
                    SITE["religar"] = True
                self.escrever_site()
                arqs = ["dados_leituras.js", "dados_inventario.js"] + [n for n, _ in self.extras
                                                                      if (self.raiz_site / n).exists()]
                a = self._git("add", *arqs)
                if a.returncode != 0:
                    raise RuntimeError("git add: " + (a.stderr or a.stdout).strip()[:200])
                diff = self._git("diff", "--cached", "--quiet", "--", *arqs)
                if diff.returncode not in (0, 1):
                    raise RuntimeError("git diff: " + (diff.stderr or diff.stdout).strip()[:200])
                if diff.returncode == 1:
                    c = self._git("commit", "-q", "-m", f"Registro de leituras: {motivo}", "--", *arqs)
                    if c.returncode != 0:
                        raise RuntimeError("git commit: " + (c.stderr or c.stdout).strip()[:200])
                # Um envio anterior pode ter falhado depois do commit.
                s = self._git("push", "-q")
                if s.returncode != 0:
                    raise RuntimeError("git push: " + (s.stderr or s.stdout).strip()[:200])
                SITE.update(ok=True, quando=self.agora(), erro="", faltam=0, a_enviar=0)
            except Exception as e:
                SITE.update(ok=False, quando=self.agora(), erro=str(e))
            finally:
                SITE["enviando"] = False
