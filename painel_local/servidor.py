"""
Painel local de estudo — Síndrome de Pandora
============================================

Abre no navegador (http://localhost:8765) e roda os agentes no seu PC:

  • Próxima leitura — a fila inteligente (painel_local/fila.py): o que ler a seguir,
                com os motivos (fase, citações cruzadas, menções no cofre, texto da tese,
                núcleo menos coberto). As 10 primeiras vão para Notas\\Fila de leitura.
  • Minha tese → "Conferir fontes": rastreabilidade parágrafo a parágrafo
                (painel_local/rastreio.py), que também mantém Notas\\Matriz de síntese
                e Notas\\Rastreabilidade da escrita no cofre.
  • Rotinas    — enquanto o painel está ligado: backup do cofre no GitHub privado
                a cada 15 dias (backup_cofre.py) e resumo da semana toda segunda, por e-mail
                e em Notas\\Resumos semanais (resumo_semanal.py).
  • Para ler  — clique num PDF: o agente lê, traz só o relevante, mostra as citações e baixa os artigos citados de acesso
                aberto para "1_Para_ler\\<artigo> - citados" (a cópia só é feita quando você pede ao agente).
  • Lidos     — o que você marcou: "li inteiro" ou "li uma parte" (com as páginas). O PDF não muda
                de pasta; a marcação vai para a nota da fonte no cofre. Quem decide é você.
  • Acervo    — os PDFs do cofre (PDF\\...). Não são movidos nem copiados.
  • Minha tese — editor das seções (arquivos .md em Notas\\Tese, visíveis no Obsidian)
                + orientador que questiona, revisa e debate.

Iniciar: dois cliques em "Iniciar painel.bat" (ou: python painel_local/servidor.py)
Só aceita conexões do próprio computador (127.0.0.1); no celular, pelo Tailscale (acesso_remoto.py).
"""
from __future__ import annotations

import hashlib
import os
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import uuid
import webbrowser
from pathlib import Path
from types import SimpleNamespace

from flask import Flask, abort, jsonify, request, send_file

RAIZ = Path(__file__).resolve().parent.parent
AGENTES = RAIZ / "agentes_crewai"
sys.path.insert(0, str(AGENTES))
import orientador  # noqa: E402  (lê o mesmo .env de agentes_crewai)
sys.path.insert(0, str(Path(__file__).resolve().parent))
from cofre import Cofre, estado_leitura  # noqa: E402
from registro import COFRE_ST, SITE, Registro  # noqa: E402
from revisao import Revisao  # noqa: E402
from progresso import Progresso  # noqa: E402
from fila import Fila  # noqa: E402
from rastreio import Rastreio  # noqa: E402
from backup_cofre import Backup  # noqa: E402
from resumo_semanal import Resumo  # noqa: E402
from estadoarte import EstadoArte  # noqa: E402
from fichamentos import Fichamentos  # noqa: E402
from leitura_comentada import LeituraComentada  # noqa: E402
from leitura_guiada import ErroLeituraGuiada, ler_trechos_paragrafos  # noqa: E402
from adicionar_pdf import AdicionadorPDF, ErroAdicao  # noqa: E402
from caixa_entrada_pdf import caminho_seguro, listar_entrada  # noqa: E402
from acervo_ativo import codigos_ativos  # noqa: E402
from retirar_fonte import ErroRetirada, RetiradorFonte  # noqa: E402
from acervo import auditar  # noqa: E402
from publicar_acervo import ErroPublicacao, PublicadorAcervo  # noqa: E402
import ia  # noqa: E402
import traducoes  # noqa: E402
import contexto_cofre  # noqa: E402
from acesso_remoto import endereco_remoto, origens_remotas  # noqa: E402

CFG = orientador.CFG
COFRE = Path(r"C:\Users\rcmin\OneDrive - IFCE\Síndrome de Pandora")
BASE = COFRE if COFRE.exists() else RAIZ / "estudo_local"      # fora do Windows dele, usa uma pasta local

BIBLIOTECA = Path(CFG.get("BIBLIOTECA") or BASE / "Leitura")
PARA_LER = BIBLIOTECA / "1_Para_ler"
LIDO = BIBLIOTECA / "2_Lido"
ACERVO = Path(CFG.get("ACERVO") or BASE / "PDF")
TESE = Path(CFG.get("TESE_DIR") or BASE / "Notas" / "Tese")
import os  # noqa: E402
os.environ["COFRE_DIR"] = str(BASE)            # agentes (orientador e leitor) leem o mesmo cofre do painel
for p in (PARA_LER, LIDO, TESE):
    p.mkdir(parents=True, exist_ok=True)
orientador.CFG["BIBLIOTECA"] = str(BIBLIOTECA)
COFRE_OBJ = Cofre(BASE, BIBLIOTECA)          # notas de Fontes\\: o registro de verdade
REG = Registro(BIBLIOTECA, RAIZ, publicar=(CFG.get("PUBLICAR_NO_SITE", "sim").lower() != "nao"), cofre=COFRE_OBJ)
REV = Revisao(BIBLIOTECA, COFRE_OBJ, RAIZ)
REG.extras.append(("dados_revisao.js", REV.escrever_site))
PROG = Progresso(BIBLIOTECA, TESE, COFRE_OBJ if COFRE_OBJ.ativo else None, REG, REV, RAIZ, CFG)
REG.extras.append(("dados_progresso.js", PROG.escrever_site))
EA = EstadoArte(RAIZ, COFRE_OBJ)                # Estado da arte por critérios (site + cofre)
REG.extras.append(("dados_estadoarte.js", EA.escrever_site))
FICH = Fichamentos(RAIZ, BASE if COFRE.exists() else None)   # fichamentos do cofre → site
REG.extras.append(("dados_fichamentos.js", FICH.escrever_site))
LCOM = LeituraComentada(RAIZ, BASE if COFRE.exists() else None)   # leitura comentada pela IA → site
REG.extras.append(("dados_leitura_comentada.js", LCOM.escrever_site))
FILA = Fila(COFRE_OBJ, REG, TESE, {"ler": PARA_LER, "lido": LIDO, "acervo": ACERVO}, casador=contexto_cofre.casador)


RAST = Rastreio(COFRE_OBJ, TESE, BIBLIOTECA)
FILA.uso_no_texto = lambda: RAST._uso_no_texto(RAST._fontes())[0]     # citação ABNT no texto também conta


def atualizar_fila() -> None:
    """Recalcula (em segundo plano) o que é derivado do cofre: a Fila de leitura, a Matriz de
    síntese e a Rastreabilidade da escrita. Não copia PDFs: o guia de leitura aponta para o acervo."""
    def rodar():
        for tarefa in (FILA.escrever_obsidian, RAST.escrever_obsidian):
            try:
                tarefa()
            except Exception:
                pass
    threading.Thread(target=rodar, daemon=True).start()


atualizar_fila()
BACKUP = Backup(BASE, BIBLIOTECA)
RESUMO = Resumo(CFG, COFRE_OBJ, PROG, REV, FILA, RAST, BACKUP, BIBLIOTECA)


def rotinas() -> None:
    """Enquanto o painel está ligado: backup do cofre a cada 15 dias e resumo semanal 1×/semana."""
    import time
    time.sleep(90)                                  # deixa o painel e o OneDrive assentarem
    while True:
        if COFRE_OBJ.ativo:
            try:
                if BACKUP.precisa(24 * 15):
                    BACKUP.fazer("quinzenal")
            except Exception:
                pass
            try:
                if RESUMO.precisa():
                    RESUMO.rodar()
            except Exception:
                pass
        time.sleep(3600)


if __name__ == "__main__":
    threading.Thread(target=rotinas, daemon=True).start()
try:
    PROG.fotografar()                       # conta também o que foi escrito direto no Obsidian
except Exception:
    pass

app = Flask(__name__, static_folder=None)
app.config["MAX_CONTENT_LENGTH"] = 100 * 1024 * 1024
app.config["BIBLIOTECA_DIR"] = str(BIBLIOTECA)
app.config["NOTEBOOKLM_HISTORICO"] = str(BIBLIOTECA / "NotebookLM" / "Historico")
from notebook_bridge import bp as notebooklm_bp
app.register_blueprint(notebooklm_bp)
from base_local import bp as base_local_bp
app.register_blueprint(base_local_bp)
JOBS: dict[str, dict] = {}
ANALISES_ATIVAS: dict[Path, dict] = {}
TRAVA_ANALISES = threading.Lock()
PORTA = 8765
ADICIONADOR_PDF = AdicionadorPDF(BASE, RAIZ)
RETIRADOR_FONTE = RetiradorFonte(BASE, RAIZ)
PUBLICADOR_ACERVO = PublicadorAcervo(BASE, RAIZ)
REMOTO = endereco_remoto()      # este PC na rede do Tailscale, para o celular; "" = só no próprio PC
# O site publicado pode conversar com este painel (só ele, o próprio PC e o endereço do Tailscale).
ORIGENS = {"https://rcminitor.github.io", f"http://localhost:{PORTA}", f"http://127.0.0.1:{PORTA}", *origens_remotas(REMOTO)}


@app.before_request
def recusar_estranhos():
    """Outro site aberto no navegador não lê nem comanda este painel. Sem Origin (os .bat, curl) continua valendo:
    o navegador sempre informa a origem quando um site manda gravar alguma coisa."""
    if request.host.split(":")[0].lower() not in {"127.0.0.1", "localhost", REMOTO} - {""}:      # domínio alheio apontado para este PC
        return jsonify({"erro": "Acesso permitido só pelo endereço local."}), 403
    origem = request.headers.get("Origin")
    if (request.method not in ("GET", "HEAD", "OPTIONS") and origem
            and origem not in ORIGENS and origem != f"http://{request.host}"):
        return jsonify({"erro": "Pedido recusado: veio de outro site."}), 403


@app.after_request
def permitir_site(resp):
    origem = request.headers.get("Origin", "")
    if origem in ORIGENS:
        resp.headers["Access-Control-Allow-Origin"] = origem
        resp.headers["Access-Control-Allow-Headers"] = "Content-Type"
        resp.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
        resp.headers["Access-Control-Allow-Private-Network"] = "true"   # Chrome: site público → localhost
        resp.headers["Vary"] = "Origin"
    # deixa o site mostrar o painel dentro dele (iframe) e nenhum outro
    resp.headers["Content-Security-Policy"] = "frame-ancestors 'self' " + " ".join(sorted(ORIGENS))
    return resp


@app.get("/api/ping")
def ping():
    return jsonify({"ok": True, "painel": "Pandora"})


@app.get("/api/leitura/trechos")
def leitura_trechos():
    """Devolve os começos de parágrafos da nota de guia direto do cofre local.

    Esses trechos nunca entram no site público (dados_leitura.js) por direitos
    autorais; são servidos apenas localmente enquanto o Painel de Estudo está ligado.
    """
    try:
        trechos = ler_trechos_paragrafos(BASE)
    except ErroLeituraGuiada as exc:
        return jsonify({"ok": False, "erro": str(exc)}), 404
    chave = (request.args.get("chave") or request.args.get("codigo") or "").strip()
    if chave:
        return jsonify({"ok": True, "chave": chave, "paragrafos": trechos.get(chave, [])})
    return jsonify({"ok": True, "trechos": trechos})


_IA_LOCAL_PROC = None


def _porta_ativa(porta: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", porta), timeout=0.4):
            return True
    except OSError:
        return False


def _pids_na_porta(porta: int) -> set[int]:
    """Processos que escutam na porta. O netstat responde em menos de 1 s; o Get-NetTCPConnection passava de 5 s."""
    try:
        saida = subprocess.run(
            ["netstat", "-ano", "-p", "TCP"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            timeout=15,
        ).stdout.decode("ascii", "ignore")
    except (OSError, subprocess.TimeoutExpired):
        return set()
    pids = set()
    for linha in saida.splitlines():
        campos = linha.split()
        # Quem escuta tem endereço externo 0.0.0.0:0; o nome do estado muda com o idioma do Windows.
        if len(campos) >= 5 and campos[1].endswith(f":{porta}") and campos[2] == "0.0.0.0:0" and campos[-1].isdigit():
            pids.add(int(campos[-1]))
    return pids


def _esperar_porta_fechar(porta: int, segundos: float = 5) -> bool:
    limite = time.monotonic() + segundos
    while _porta_ativa(porta):
        if time.monotonic() >= limite:
            return False
        time.sleep(0.2)
    return True


def _encerrar_porta(porta: int) -> bool:
    """Encerra quem escuta na porta e devolve True só se ela ficou livre."""
    global _IA_LOCAL_PROC
    if _IA_LOCAL_PROC is not None and _IA_LOCAL_PROC.poll() is None:
        try:
            _IA_LOCAL_PROC.terminate()
            _IA_LOCAL_PROC.wait(timeout=5)
        except (OSError, subprocess.TimeoutExpired):
            pass
    _IA_LOCAL_PROC = None
    if not _porta_ativa(porta):
        return True
    for pid in _pids_na_porta(porta):
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            pass
    return _esperar_porta_fechar(porta)


def pelo_celular() -> bool:
    """O tailscale serve repassa o pedido a partir de 127.0.0.1; o que distingue é o endereço pedido.
    Desligar fica só no PC: pelo celular não haveria como ligar de novo."""
    return bool(REMOTO) and request.host.split(":")[0].lower() == REMOTO


@app.post("/api/desligar")
def desligar():
    if request.remote_addr not in ("127.0.0.1", "::1") or pelo_celular():
        abort(403)
    _encerrar_porta(8000)
    threading.Timer(0.5, lambda: __import__("os")._exit(0)).start()
    return jsonify({"ok": True})


@app.post("/api/desligar-ia-local")
def desligar_ia_local():
    if request.remote_addr not in ("127.0.0.1", "::1") or pelo_celular():
        abort(403)
    if not _encerrar_porta(8000):
        return jsonify({"ok": False, "erro": "O Painel IA continua ligado: não foi possível encerrar o processo da porta 8000."}), 500
    return jsonify({"ok": True})


@app.post("/api/iniciar-ia-local")
def iniciar_ia_local():
    global _IA_LOCAL_PROC
    if request.remote_addr not in ("127.0.0.1", "::1"):
        abort(403)
    if _porta_ativa(8000):
        return jsonify({"ok": True, "ja_ativo": True})

    ia_dir = RAIZ / "painel_ia"
    if not (ia_dir / "api.py").exists():
        return jsonify({"ok": False, "erro": "Pasta painel_ia não encontrada."}), 404

    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)

    if not _porta_ativa(11434) and shutil.which("ollama"):
        subprocess.Popen(
            ["ollama", "serve"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=flags,
        )

    log_path = ia_dir / "uvicorn.log"
    with open(log_path, "a", encoding="utf-8") as log_f:
        _IA_LOCAL_PROC = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "api:app", "--host", "127.0.0.1", "--port", "8000"],
            cwd=str(ia_dir),
            stdout=log_f,
            stderr=subprocess.STDOUT,
            creationflags=flags,
        )
    return jsonify({"ok": True, "iniciando": True})


# ------------------------------------------------------------------ util
def seguro(rel: str, *raizes: Path) -> Path:
    """Resolve um caminho recebido da página e garante que fica dentro das pastas permitidas."""
    for raiz in raizes or (BIBLIOTECA, ACERVO, TESE):
        alvo = (raiz / rel).resolve()
        if alvo.is_relative_to(raiz.resolve()) and alvo.exists():
            return alvo
    abort(404)


# Pedido do Romulo (19/12/2026): tradução não é acervo e duplicata não aparece. O "Acervo do cofre" lista só
# os originais, os mesmos do site; a tradução aparece como selo e link no próprio artigo.
from sincronizar_acervo import IGNORAR_PDF  # noqa: E402
FORA_DO_ACERVO = IGNORAR_PDF | {"_Lixeira_Duplicatas", "_Recuperados_do_site"}


def listar_pdfs(raiz: Path, rotulo: str) -> list[dict]:
    if not raiz.exists():
        return []
    itens = []
    from collections import Counter
    cont = Counter(c["artigo"] for c in REV.carregar())
    trads = traducoes.carregar(RAIZ)   # relido a cada listagem: traduções novas aparecem sem reiniciar
    g = _carregar_guia()
    guia = g["grupos"]
    fichas = g["fichas"]
    temas_map = g["temas"]
    destinos_map = g["destinos"]
    for pdf in sorted(raiz.rglob("*.pdf"), key=lambda p: str(p).lower()):
        rel = pdf.relative_to(raiz)
        if rotulo == "acervo" and rel.parts[0] in FORA_DO_ACERVO:
            continue
        fonte = fonte_publica(pdf.name)
        ficha = fichas.get(pdf.name.lower()) or (fichas.get(f"#{fonte['codigo']}") if fonte else None)
        guia_meta = {
            "autor": ficha.get("autor", ""),
            "ano": ficha.get("ano", ""),
            "motivo": ficha.get("motivo", ""),
            "temas": [f"{pt['tema']} {temas_map.get(pt['tema'], '')}".strip()
                      for pt in ficha.get("paginas_por_tema", []) if pt.get("tema")],
            "destinos": [f"{d} {destinos_map.get(d, '')}".strip() for d in ficha.get("destinos", [])],
        } if ficha else None
        itens.append({
            "id": f"{rotulo}:{rel.as_posix()}",
            "nome": pdf.stem,
            "pasta": rel.parent.as_posix() if str(rel.parent) != "." else "",
            "kb": round(pdf.stat().st_size / 1024),
            "leitura": pdf.with_name(pdf.stem + ".leitura.md").exists() or bool(REG.versoes(pdf.stem)),
            "traducao": pdf.with_name(pdf.stem + ".traducao.md").exists(),
            "traducao_pdf": trads.get(pdf.stem),
            "citado": " - citados" in str(rel.parent),
            "reg": REG.resumo(pdf.stem),
            "cartoes": cont.get(pdf.stem, 0),
            "fonte": fonte,
            "guia": guia.get(pdf.name.lower()) or (guia.get(f"#{fonte['codigo']}") if fonte else None),
            "guia_meta": guia_meta,
        })
    return itens


_GUIA = {"mtime": None, "grupos": {}, "fichas": {}, "temas": {}, "destinos": {}}


def _carregar_guia() -> dict:
    """Lê dados_leitura.js (público, sem trechos) e guarda por nome do PDF (minúsculo) e por "#código".
    Relido quando o arquivo muda."""
    arq = RAIZ / "dados_leitura.js"
    try:
        mtime = arq.stat().st_mtime
        if mtime != _GUIA["mtime"]:
            import json
            bruto = arq.read_text(encoding="utf-8-sig")
            dados = json.loads(bruto[bruto.index("{"): bruto.rindex("}") + 1])
            fichas = {}
            for p in dados.get("pdfs", []):
                if p.get("arquivo"):
                    fichas[Path(p["arquivo"]).name.lower()] = p
                if p.get("codigo"):
                    fichas[f"#{p['codigo']}"] = p
            _GUIA.update(mtime=mtime, fichas=fichas,
                         grupos={k: v.get("grupo", "") for k, v in fichas.items()},
                         temas={t["id"]: t["nome"] for t in dados.get("temas", [])},
                         destinos={d["id"]: d["nome"] for d in dados.get("destinos", [])})
    except (OSError, ValueError, KeyError):
        _GUIA.update(mtime=None, grupos={}, fichas={}, temas={}, destinos={})
    return _GUIA


def grupos_do_guia() -> dict[str, str]:
    """nome do PDF (minúsculo) ou "#código" → grupo do guia de leitura (A ler inteiro, B trechos, C consulta,
    D fora do foco). É só orientação."""
    return _carregar_guia()["grupos"]


_TRECHOS = {"mtime": None, "trechos": {}}


def _trechos_do_guia() -> dict[str, list[dict]]:
    """Começos de parágrafos da nota do guia no cofre (nunca vão para o site); relidos quando a nota muda."""
    from leitura_guiada import NOTA_RELATIVA
    try:
        mtime = (BASE / NOTA_RELATIVA).stat().st_mtime
    except OSError:
        return {}
    if mtime != _TRECHOS["mtime"]:
        _TRECHOS.update(mtime=mtime, trechos=ler_trechos_paragrafos(BASE))
    return _TRECHOS["trechos"]


@app.get("/api/leitura/guia")
def leitura_guia():
    """A ficha do guia de leitura de um artigo do painel: destinos, grupo, temas e páginas, e os parágrafos
    para marcar com o começo do texto (só aqui no PC). Tudo sai da nota do guia; o que não estiver lá não aparece."""
    pdf = resolver_id(request.args.get("id", ""))
    g = _carregar_guia()
    f = fonte_publica(pdf.name)
    ficha = g["fichas"].get(pdf.name.lower()) or (g["fichas"].get(f"#{f['codigo']}") if f else None)
    if not ficha:
        return jsonify({"ok": True, "ficha": None})
    try:
        trechos = {t["indice"]: t["trecho"] for t in _trechos_do_guia().get(ficha["chave"], [])}
    except ErroLeituraGuiada:
        trechos = {}
    ficha = dict(ficha, paragrafos=[dict(p, trecho=trechos.get(p["indice"], "")) for p in ficha.get("paragrafos", [])])
    return jsonify({"ok": True, "ficha": ficha, "temas": g["temas"], "destinos": g["destinos"]})


def fonte_publica(nome_pdf: str) -> dict | None:
    f = COFRE_OBJ.fonte_do_pdf(nome_pdf) if COFRE_OBJ.ativo else None
    campos = ("codigo", "status", "nucleo", "fase", "stem", "titulo", "ano",
              "tema", "tipo_de_estudo", "referencia", "por_que_ler")
    return {k: f.get(k, "") for k in campos} if f else None


def resolver_id(ident: str) -> Path:
    rotulo, _, rel = ident.partition(":")
    raiz = {"ler": PARA_LER, "lido": LIDO, "acervo": ACERVO}.get(rotulo)
    if not raiz:
        abort(400)
    return seguro(rel, raiz)


def identidade_artigo(ident: str) -> dict:
    import hashlib
    pdf = resolver_id(ident)
    resumo = hashlib.sha256()
    with pdf.open("rb") as arquivo:
        for bloco in iter(lambda: arquivo.read(1024 * 1024), b""):
            resumo.update(bloco)
    return {"chave": resumo.hexdigest(), "nome": pdf.stem}


app.config["NOTEBOOKLM_ARTIGO"] = identidade_artigo


def pdf_do_acervo(nome: str) -> str | None:
    """ID do PDF do acervo com exatamente este nome de arquivo; nada se não houver um só."""
    if not nome or not ACERVO.exists():
        return None
    achados = [p for p in ACERVO.rglob("*.pdf") if p.name.lower() == nome.lower()
               and not any(parte.startswith("_") for parte in p.relative_to(ACERVO).parts[:-1])]
    return f"acervo:{achados[0].relative_to(ACERVO).as_posix()}" if len(achados) == 1 else None


app.config["NOTEBOOKLM_PDF"] = pdf_do_acervo
def fonte_para_notebooklm(nome: str) -> dict | None:
    """Código, situação e, se existir, o arquivo do fichamento da fonte deste PDF."""
    f = {k: v for k, v in (fonte_publica(nome) or {}).items() if k in ("codigo", "status")}
    if not f.get("codigo"):
        return None
    achado = fichamento_do_codigo(str(f["codigo"]))
    if achado:
        f["fichamento"] = "Fichamentos/" + achado.stem
    return f


def fichamento_do_codigo(codigo: str) -> Path | None:
    """Fichamento do cofre deste código (com ou sem título no nome); nada se não houver um só."""
    pasta = BASE / "Fichamentos"
    if not codigo.isdigit() or not pasta.exists():
        return None
    achados = [p for p in pasta.glob(f"{codigo} — Fichamento*.md")
               if p.stem == f"{codigo} — Fichamento" or p.stem.startswith(f"{codigo} — Fichamento — ")]
    return achados[0] if len(achados) == 1 else None


app.config["NOTEBOOKLM_FONTE"] = fonte_para_notebooklm
app.config["NOTEBOOKLM_FICHAMENTO"] = fichamento_do_codigo


@app.get("/api/artigo/materiais")
def materiais_artigo():
    ident = request.args["id"]
    pdf = resolver_id(ident)
    audios = [ext for ext in (".mp3", ".m4a", ".wav", ".ogg") if pdf.with_suffix(ext).is_file()]
    return jsonify({**identidade_artigo(ident), "audios": audios})


@app.get("/api/artigo/audio")
def audio_artigo():
    pdf = resolver_id(request.args["id"])
    ext = request.args.get("ext")
    if ext not in (".mp3", ".m4a", ".wav", ".ogg"):
        abort(400)
    audio = seguro(str(pdf.with_suffix(ext)), pdf.parent)
    return send_file(audio, conditional=True)


# ------------------------------------------------------------------ páginas
@app.get("/")
def pagina():
    return send_file(Path(__file__).with_name("index.html"))


def listas_de_leitura() -> dict:
    """Para ler / Lidos / Acervo. "Lidos" mostra apenas o que você marcou como lido (inteiro ou parte).
    PDFs em 2_Lido (inclusive subpastas '- citados') sem marcação sua vão para "Para ler"."""
    ler, lido_pasta, acervo = listar_pdfs(PARA_LER, "ler"), listar_pdfs(LIDO, "lido"), listar_pdfs(ACERVO, "acervo")
    marca = lambda i: estado_leitura((i.get("reg") or {}).get("humano"))
    lido = [i for i in lido_pasta if marca(i) != "nao_lido"]
    para_ler = [i for i in ler if marca(i) != "inteiro"]
    vistos_lido = {i["nome"].lower() for i in lido}
    vistos_ler = {i["nome"].lower() for i in para_ler}
    for i in lido_pasta:
        if marca(i) == "nao_lido" and i["nome"].lower() not in vistos_ler:
            vistos_ler.add(i["nome"].lower())
            para_ler.append(i)
    for i in acervo + ler:
        if marca(i) != "nao_lido" and i["nome"].lower() not in vistos_lido:
            vistos_lido.add(i["nome"].lower())
            lido.append(i)
    return {"para_ler": para_ler, "lido": lido, "acervo": acervo}


@app.get("/api/estado")
def estado():
    return jsonify({
        **listas_de_leitura(),
        "secoes": [p.stem for p in sorted(TESE.glob("*.md"))],
        "pastas": {"para_ler": str(PARA_LER), "lido": str(LIDO), "acervo": str(ACERVO), "tese": str(TESE)},
        "ia": bool(CFG.get("LLM_API_KEY")),
        "site": SITE,
        "cofre": {**COFRE_ST, "ativo": COFRE_OBJ.ativo},
        "backup": BACKUP.status(),
        "resumo": {"email": RESUMO.email_configurado, **{k: v for k, v in RESUMO._status().items() if k != "nota"}},
    })


@app.get("/pdf")
def abrir_pdf():
    return send_file(resolver_id(request.args["id"]), mimetype="application/pdf")


@app.get("/api/leitura")
def ver_leitura():
    import markdown
    pdf = resolver_id(request.args["id"])
    versao = request.args.get("versao")
    md = REG.arquivo_versao(pdf.stem, versao) if versao else pdf.with_name(pdf.stem + ".leitura.md")
    if (not md or not md.exists()) and not versao:
        versoes = REG.versoes(pdf.stem)
        if versoes:
            md = REG.arquivo_versao(pdf.stem, versoes[0])
    if not md or not md.exists():
        abort(404)
    return markdown.markdown(md.read_text(encoding="utf-8"), extensions=["extra", "sane_lists"])


import re  # noqa: E402

_BLOCO_TRAD = re.compile(r"^<!-- bloco (\d+) · (\w+)(?: · alerta: (.*?))? -->$", re.M)


def ler_traducao(md: str) -> list[dict]:
    """Pares do <nome>.traducao.md (escrito por painel_ia/traduzir_artigo.py): o original vem no
    callout "> [!quote]- Original" até a primeira linha vazia; o resto do bloco é a tradução."""
    marcas = list(_BLOCO_TRAD.finditer(md))
    pares = []
    for m, prox in zip(marcas, marcas[1:] + [None]):
        corpo = md[m.end():prox.start() if prox else len(md)].strip("\n")
        if m.group(2) == "original":
            pares.append({"o": corpo.strip(), "t": "", "origem": "original", "alerta": ""})
            continue
        linhas = corpo.splitlines()
        fim = next((i for i, l in enumerate(linhas) if not l.startswith(">")), len(linhas))
        original = "\n".join(l[2:] if l.startswith("> ") else l[1:] for l in linhas[1:fim])
        pares.append({"o": original, "t": "\n".join(linhas[fim:]).strip(), "origem": m.group(2),
                      "alerta": m.group(3) or ""})
    return pares


@app.get("/api/traducao/existe")
def traducao_existe():
    pdf = resolver_id(request.args["id"])
    return jsonify({"existe": pdf.with_name(pdf.stem + ".traducao.md").is_file()})


@app.get("/traducao")
def ver_traducao():
    """Original e tradução lado a lado, bloco a bloco (só no computador do Romulo, 127.0.0.1)."""
    import html
    import markdown
    ident = request.args["id"]
    pdf = resolver_id(ident)
    arq = pdf.with_name(pdf.stem + ".traducao.md")
    if not arq.is_file():
        return (f"<p style='font-family:sans-serif'>Ainda não há tradução de <b>{html.escape(pdf.stem)}</b>. "
                "Ela é feita na GPU por <code>painel_ia\\traduzir_artigo.py</code>.</p>"), 404
    def md(t: str) -> str:
        # texto vindo de PDF: só tags inofensivas do Marker passam; figuras ficam no PDF original
        t = re.sub(r"!\[[^\]]*\]\([^)]*\)", "*[figura: ver o PDF]*", t)
        t = re.sub(r"<(?!/?(?:sup|sub|br|b|i|em|strong)\b)[^>]*>", "", t, flags=re.I)
        t = re.sub(r"<((?:sup|sub|br|b|i|em|strong))\b[^>]*>", r"<\1>", t, flags=re.I)
        t = re.sub(r"(?i)(java|vb)script\s*:|data\s*:", "", t)
        return markdown.markdown(t, extensions=["extra", "sane_lists"])
    linhas = []
    for p in ler_traducao(arq.read_text(encoding="utf-8")):
        cls = {"original": "orig", "revisado": "rev"}.get(p["origem"], "gpu")
        aviso = f'<div class="al">⚠ {html.escape(p["alerta"])}</div>' if p["alerta"] else ""
        direita = (md(p["t"]) if p["t"] else '<p class="mut">(mantido no original)</p>') + aviso
        linhas.append(f'<tr class="{cls}"><td>{md(p["o"])}</td><td>{direita}</td></tr>')
    pdf_url = "/pdf?id=" + html.escape(ident, quote=True)
    return f"""<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">
<title>{html.escape(pdf.stem)} · original × tradução</title>
<style>
body{{font:15px/1.55 Georgia,serif;margin:0;color:#222;background:#fafafa}}
header{{position:sticky;top:0;background:#fff;border-bottom:1px solid #ddd;padding:8px 16px;font-family:sans-serif;z-index:1}}
header h1{{font-size:16px;margin:0 0 4px}} header small{{color:#666}}
table{{border-collapse:collapse;width:100%;table-layout:fixed}}
th{{position:sticky;top:58px;background:#eee;font-family:sans-serif;font-size:13px;padding:6px}}
td{{vertical-align:top;padding:6px 14px;border-bottom:1px solid #e6e6e6}} td p{{margin:.3em 0}}
td:first-child{{color:#555;border-right:1px solid #ddd}}
tr.orig td{{background:#f3f3f3;font-size:13px}} tr.rev td:last-child{{border-left:3px solid #2e7d32}}
.al{{font:12px sans-serif;color:#a15c00;margin-top:4px}} .mut{{color:#999;font-style:italic}}
img{{max-width:100%}} table table{{font-size:13px}} table table td{{border:1px solid #ccc}}
</style></head><body>
<header><h1>{html.escape(pdf.stem)}</h1><small>Tradução automática (GPU local) com revisão pontual do Claude
(barra verde = bloco revisado). Para leitura: confira no PDF antes de citar. ·
<a href="{pdf_url}" target="_blank" rel="noopener">Abrir o PDF original ↗</a></small></header>
<table><tr><th>Original (inglês)</th><th>Tradução (português)</th></tr>{''.join(linhas)}</table>
</body></html>"""


# ------------------------------------------------------------------ leitor
@app.post("/api/analisar")
def analisar():
    d = request.get_json()
    pdf = resolver_id(d["id"])
    original = pdf
    if d["id"].startswith("acervo:"):                  # usa a mesma chave da cópia em Para ler
        pdf = PARA_LER / pdf.name
    cmd = [sys.executable, "-u", str(AGENTES / "leitor_artigos.py"), str(pdf),
           "--destino", str(pdf.parent / f"{pdf.stem} - citados"),
           "--relatorio-dir", str(pdf.parent),
           "--profundidade", str(int(d.get("profundidade", 1))),
           "--baixar", d.get("baixar", "relevantes")]
    if d.get("sem_triagem_ia"):
        cmd.append("--sem-triagem-ia")
    chave = pdf.resolve()
    with TRAVA_ANALISES:
        if chave in ANALISES_ATIVAS:
            # Outro clique/aba acompanha a execução existente, com as opções originais.
            return jsonify({**ANALISES_ATIVAS[chave], "reutilizado": True})
        if original != pdf and not pdf.exists():
            shutil.copy2(original, pdf)
        job = {"id": uuid.uuid4().hex[:8], "arquivo": pdf.name, "status": "rodando", "log": []}
        JOBS[job["id"]] = job
        ANALISES_ATIVAS[chave] = job

    def rodar():
        ok = False
        iniciado = False
        try:
            REG.ia_inicio(pdf, {"profundidade": int(d.get("profundidade", 1)), "sem_triagem_ia": bool(d.get("sem_triagem_ia"))})
            iniciado = True
            with subprocess.Popen(cmd, cwd=AGENTES, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                  text=True, encoding="utf-8", errors="replace",
                                  env={**__import__("os").environ, "PYTHONIOENCODING": "utf-8"}) as proc:
                for linha in proc.stdout:
                    job["log"].append(linha.rstrip())
                ok = proc.wait() == 0
        except Exception as e:
            job["log"].append(f"Falha na análise: {type(e).__name__}: {e}")
        finally:
            try:
                if iniciado:
                    job["versao"] = REG.ia_fim(pdf, ok, job["log"])
                atualizar_fila()
            except Exception as e:
                ok = False
                job["log"].append(f"Falha ao registrar análise: {type(e).__name__}: {e}")
            finally:
                with TRAVA_ANALISES:
                    job["status"] = "ok" if ok else "erro"
                    ANALISES_ATIVAS.pop(chave, None)

    try:
        threading.Thread(target=rodar, daemon=True).start()
    except Exception as e:
        with TRAVA_ANALISES:
            job["status"] = "erro"
            job["log"].append(f"Não foi possível iniciar a análise: {e}")
            ANALISES_ATIVAS.pop(chave, None)
    return jsonify(job)


@app.get("/api/job/<jid>")
def ver_job(jid):
    j = JOBS.get(jid) or abort(404)
    return jsonify({**j, "log": j["log"][-200:]})


@app.get("/api/leitura/marcas")
def leitura_marcas():
    """Marcações do Romulo (sem as notas), para o guia de leitura do site mostrar o mesmo que o painel.
    Também por código da fonte ("#51"): uma cópia com outro nome de arquivo continua sendo o mesmo artigo."""
    marcas = REG.marcas()
    for stem, m in list(marcas.items()):
        f = fonte_publica(stem + ".pdf")
        if f and f.get("codigo"):
            atual = marcas.get(f"#{f['codigo']}")
            if not atual or m.get("data", "") > atual.get("data", ""):    # vale a marcação mais recente
                marcas[f"#{f['codigo']}"] = m
    return jsonify({"ok": True, "marcas": marcas})


@app.post("/api/leitura/marcar")
def leitura_marcar():
    """Não li / li uma parte (páginas) / li inteiro — escolha dele, gravada no registro e na nota do cofre.
    Aceita o id do painel ("acervo:...", "ler:...", "lido:...") ou o caminho do guia ("PDF/...")."""
    d = request.get_json()
    ident = str(d.get("id") or "")
    if not ident:
        arquivo = str(d.get("arquivo") or "").replace("\\", "/")
        if not arquivo.startswith("PDF/"):
            abort(400)
        ident = "acervo:" + arquivo[len("PDF/"):]
    pdf = resolver_id(ident)
    try:
        marca = REG.marcar_leitura(pdf, str(d.get("estado") or ""), str(d.get("paginas") or ""), str(d.get("nota") or ""))
    except ValueError as e:
        return jsonify({"erro": str(e)}), 400
    atualizar_fila()
    analise_auto = None
    if str(d.get("estado") or "") == "inteiro" and not d.get("sem_analise_auto"):
        resumo = REG.resumo(pdf.stem) if hasattr(REG, "resumo") else None
        ja_lido_ia = isinstance(resumo, dict) and (resumo.get("ia_ultima") or {}).get("status") == "ok"
        if not ja_lido_ia and "ANALISES_ATIVAS" in globals() and "AGENTES" in globals():
            pdf_alvo = PARA_LER / pdf.name if ident.startswith("acervo:") else pdf
            chave = pdf_alvo.resolve()
            with TRAVA_ANALISES:
                if chave not in ANALISES_ATIVAS:
                    if pdf != pdf_alvo and not pdf_alvo.exists():
                        shutil.copy2(pdf, pdf_alvo)
                    job = {"id": uuid.uuid4().hex[:8], "arquivo": pdf_alvo.name, "status": "rodando", "log": []}
                    JOBS[job["id"]] = job
                    ANALISES_ATIVAS[chave] = job
                    cmd = [sys.executable, "-u", str(AGENTES / "leitor_artigos.py"), str(pdf_alvo),
                           "--destino", str(pdf_alvo.parent / f"{pdf_alvo.stem} - citados"),
                           "--relatorio-dir", str(pdf_alvo.parent),
                           "--profundidade", "1", "--baixar", "relevantes"]

                    def _rodar_auto(pdf_alvo=pdf_alvo, chave=chave, job=job, cmd=cmd):
                        ok = False
                        iniciado = False
                        try:
                            REG.ia_inicio(pdf_alvo, {"profundidade": 1, "sem_triagem_ia": False, "automatico": True})
                            iniciado = True
                            with subprocess.Popen(cmd, cwd=AGENTES, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                                  text=True, encoding="utf-8", errors="replace",
                                                  env={**__import__("os").environ, "PYTHONIOENCODING": "utf-8"}) as proc:
                                for linha in proc.stdout:
                                    job["log"].append(linha.rstrip())
                                ok = proc.wait() == 0
                        except Exception as e:
                            job["log"].append(f"Falha na análise automática: {type(e).__name__}: {e}")
                        finally:
                            try:
                                if iniciado:
                                    job["versao"] = REG.ia_fim(pdf_alvo, ok, job["log"])
                                atualizar_fila()
                            except Exception as e:
                                ok = False
                                job["log"].append(f"Falha ao registrar análise: {type(e).__name__}: {e}")
                            finally:
                                with TRAVA_ANALISES:
                                    job["status"] = "ok" if ok else "erro"
                                    ANALISES_ATIVAS.pop(chave, None)

                    threading.Thread(target=_rodar_auto, daemon=True).start()
                    analise_auto = {"id": job["id"], "arquivo": job["arquivo"], "status": job["status"]}
                else:
                    existente = ANALISES_ATIVAS[chave]
                    analise_auto = {"id": existente["id"], "arquivo": existente["arquivo"], "status": existente["status"], "reutilizado": True}
    return jsonify({"ok": True, "marca": REG.marcas().get(pdf.stem.lower()), "registro": marca is not None, "analise_auto": analise_auto})


@app.get("/api/historico")
def historico():
    pdf = resolver_id(request.args["id"])
    return jsonify({"versoes": REG.versoes(pdf.stem), "resumo": REG.resumo(pdf.stem)})


@app.post("/api/publicar")
def publicar_agora():
    REG.publicar("envio manual")
    return jsonify({"ok": True})


@app.post("/api/acervo/adicionar")
def adicionar_pdf_acervo():
    """Inclui PDF + nota, valida, cria commits restritos e envia os dois repositórios."""
    try:
        envio = request.files.get("pdf")
        entrada_nome = str(request.form.get("entrada", "") or "").strip()
        if envio and getattr(envio, "filename", "") and entrada_nome:
            raise ErroAdicao("Escolha o upload ou a Caixa de entrada, não os dois.")
        origem = caminho_seguro(BASE, entrada_nome) if entrada_nome else None
        arquivo = SimpleNamespace(filename=origem.name) if origem else envio
        resultado = ADICIONADOR_PDF.adicionar(arquivo, request.form, origem_movel=origem)
    except ErroAdicao as e:
        return jsonify({"ok": False, "erro": str(e)}), e.status
    except ValueError as e:
        return jsonify({"ok": False, "erro": str(e)}), 400
    except Exception as e:
        return jsonify({"ok": False, "erro": f"Falha ao adicionar PDF: {type(e).__name__}: {e}"}), 500
    COFRE_OBJ._cache = None
    atualizar_fila()
    try:
        publicacao = PUBLICADOR_ACERVO.publicar(
            str(resultado["item"]["codigo"]), BASE / "Fontes" / resultado["nota"], resultado["arquivo"],
        )
    except ErroPublicacao as e:
        return jsonify({
            "ok": True, "publicado": False, **resultado,
            "aviso": "Fonte salva e validada localmente, mas o envio ao GitHub falhou.",
            "erro_publicacao": str(e),
        }), 202
    return jsonify({"ok": True, "publicado": True, "publicacao": publicacao, **resultado})


@app.get("/api/acervo/entrada")
def caixa_entrada_acervo():
    """Lista PDFs ainda não publicados e metadados apresentados apenas como sugestões."""
    try:
        return jsonify({"ok": True, **listar_entrada(BASE)})
    except Exception as e:
        return jsonify({"ok": False, "erro": f"Falha ao ler a Caixa de entrada: {e}"}), 500


@app.get("/api/acervo/saude")
def saude_acervo():
    """Diagnóstico somente leitura usado pela janela administrativa do site."""
    try:
        return jsonify({"ok": True, "relatorio": auditar(BASE, RAIZ)})
    except Exception as e:
        return jsonify({"ok": False, "erro": f"Falha na auditoria: {type(e).__name__}: {e}"}), 500


@app.post("/api/acervo/retirar")
def retirar_fonte_acervo():
    """Retira uma fonte de modo recuperável e publica a nova visão do Acervo."""
    dados = request.get_json(force=True) or {}
    try:
        resultado = RETIRADOR_FONTE.retirar(dados.get("codigo", ""), dados.get("confirmacao", ""))
    except ErroRetirada as e:
        return jsonify({"ok": False, "erro": str(e)}), e.status
    except Exception as e:
        return jsonify({"ok": False, "erro": f"Falha ao retirar fonte: {type(e).__name__}: {e}"}), 500
    COFRE_OBJ._cache = None
    atualizar_fila()
    try:
        publicacao = PUBLICADOR_ACERVO.publicar_retirada(
            resultado["codigo"], resultado["nota"], resultado["pdf_anterior"],
            BASE / resultado["pdf_arquivado"],
        )
    except ErroPublicacao as e:
        return jsonify({
            "ok": True, "publicado": False,
            "codigo": resultado["codigo"], "pdf_arquivado": resultado["pdf_arquivado"],
            "aviso": "Fonte retirada localmente, mas o envio ao GitHub falhou.",
            "erro_publicacao": str(e),
        }), 202
    return jsonify({
        "ok": True, "publicado": True, "codigo": resultado["codigo"],
        "pdf_arquivado": resultado["pdf_arquivado"], "publicacao": publicacao,
    })


# ------------------------------------------------------------------ estado da arte
@app.get("/api/estadoarte")
def estadoarte_ler():
    dados = EA.ler()
    ativos = codigos_ativos(RAIZ, BASE)
    dados["fontes"] = [f for f in dados.get("fontes", []) if str(f.get("codigo")) in ativos]
    return jsonify(dados)


@app.post("/api/estadoarte")
def estadoarte_salvar():
    """Inclui ou atualiza uma fonte na Tabela 3 (site e cofre) e publica no GitHub."""
    d = request.get_json(force=True) or {}
    if d.get("remover"):
        ok = EA.remover(str(d["remover"]))
        if ok:
            REG.publicar("estado da arte: fonte removida")
        return jsonify({"ok": ok})
    codigo = str(d.get("codigo", "")).strip().removeprefix("#")
    if codigo not in codigos_ativos(RAIZ, BASE):
        return jsonify({
            "ok": False,
            "erros": ["Código fora do acervo publicado. Sem PDF válido, a fonte não entra no Estado da Arte."],
        }), 400
    erros = EA.salvar(d)
    if erros:
        return jsonify({"ok": False, "erros": erros}), 400
    REG.publicar(f"estado da arte: fonte {d.get('codigo')}")
    dados = EA.ler()
    ativos = codigos_ativos(RAIZ, BASE)
    dados["fontes"] = [f for f in dados.get("fontes", []) if str(f.get("codigo")) in ativos]
    return jsonify({"ok": True, "dados": dados})


# ------------------------------------------------------------------ revisão espaçada
@app.post("/api/cartoes/gerar")
def gerar_cartoes():
    """Cria cartões de revisão a partir da leitura da IA ou do seu fichamento no cofre."""
    d = request.get_json()
    pdf = resolver_id(d["id"])
    fonte = COFRE_OBJ.fonte_do_pdf(pdf.name) if COFRE_OBJ.ativo else None
    codigo = fonte["codigo"] if fonte else ""
    if d.get("origem") == "fichamento":
        texto = contexto_cofre.fichamentos("", codigos=[codigo]) if codigo else ""
        origem = f"fichamento #{codigo} do cofre (conferido no PDF)"
    else:
        js = pdf.with_name(pdf.stem + ".leitura.json")
        if not js.exists():
            return jsonify({"erro": "Leia o artigo com o agente primeiro."}), 400
        texto = REV.texto_da_leitura(js)
        origem = "leitura da IA (tradução automática — conferir no PDF)"
    if not texto:
        return jsonify({"erro": "Não encontrei texto para gerar cartões."}), 400
    try:
        novos, tokens = REV.gerar(CFG, ia, pdf.stem, codigo, texto, origem)
    except Exception as e:
        return jsonify({"erro": f"{type(e).__name__}: {str(e)[:300]}"}), 502
    REV.escrever_obsidian()
    REG.publicar_depois("novos cartões de revisão")
    return jsonify({"novos": novos, "tokens": tokens})


@app.get("/api/fila")
def fila():
    d = FILA.calcular()
    return jsonify({**d, "sugeridas": d["sugeridas"][:25], "sem_pdf": d["sem_pdf"][:15],
                    "total_pendentes": len(d["sugeridas"]) + len(d["sem_pdf"])})


@app.get("/api/rastreio")
def rastreio():
    """Confere as fontes de uma seção da tese, parágrafo a parágrafo (sem IA)."""
    return jsonify(RAST.conferir_secao(secao_path(request.args["secao"]).stem))


@app.post("/api/backup")
def backup_agora():
    return jsonify(BACKUP.fazer("pelo painel"))


@app.post("/api/resumo")
def resumo_agora():
    """Gera (e envia, se configurado) o resumo da semana passada agora."""
    try:
        return jsonify(RESUMO.rodar(forcar=True))
    except Exception as e:
        return jsonify({"erro": f"{type(e).__name__}: {e}"}), 500


@app.get("/api/progresso")
def progresso():
    escrita = PROG.escrita()          # fotografa antes, para a semana já incluir a cópia nova
    sem = PROG.semanas()
    return jsonify({"semana": sem[-1] if sem else None, **escrita})


@app.get("/api/revisao")
def revisao():
    artigo = request.args.get("artigo")
    fila = REV.fila_hoje(artigo)
    return jsonify({"fila": fila[:50], "resumo": REV.resumo()})


@app.post("/api/revisao/responder")
def responder_cartao():
    d = request.get_json()
    c = REV.responder(d["id"], bool(d["lembrou"]))
    REV.escrever_obsidian()
    REG.publicar_depois("sessão de revisão")
    return jsonify({"cartao": c})


# ------------------------------------------------------------------ tese
def secao_path(nome: str) -> Path:
    limpo = "".join(c for c in nome if c not in '\\/:*?"<>|#^[]').strip()[:70]
    if not limpo:
        abort(400)
    return TESE / f"{limpo}.md"


TRAVA_SECAO = threading.Lock()


def versao_de(p: Path) -> str:
    """Impressão digital do arquivo como está no disco ("" se não existe): muda se o Obsidian mexer nele."""
    return hashlib.sha256(p.read_bytes()).hexdigest() if p.exists() else ""


@app.get("/api/secao")
def ler_secao():
    p = secao_path(request.args["nome"])
    with TRAVA_SECAO:
        return jsonify({"nome": p.stem, "texto": p.read_text(encoding="utf-8") if p.exists() else "",
                        "versao": versao_de(p)})


@app.post("/api/secao")
def salvar_secao():
    """Só grava por cima da versão que a página abriu; se o arquivo mudou depois, recusa e não perde nenhum dos dois."""
    d = request.get_json()
    p = secao_path(d["nome"])
    with TRAVA_SECAO:
        if p.exists():
            if d.get("criar"):
                return jsonify({"erro": "Já existe uma seção com esse nome. Abra a seção existente ou escolha outro nome."}), 409
            if d.get("versao") != versao_de(p):
                return jsonify({"conflito": True, "erro": "Esta seção mudou fora desta página depois que foi aberta."}), 409
        tmp = p.with_name(p.name + ".painel.tmp")          # troca de uma vez: queda no meio não deixa texto cortado
        tmp.write_text(d["texto"], encoding="utf-8")
        tmp.replace(p)
        versao = versao_de(p)
    try:
        PROG.fotografar()
        atualizar_fila()                         # fonte citada no texto e ainda não lida sobe na fila
        REG.publicar_depois("escrita da tese")
    except Exception:
        pass
    return jsonify({"ok": True, "nome": p.stem, "versao": versao})


@app.post("/api/fichamento")
def salvar_fichamento():
    """Só cria fichamento novo. O texto do site vem sem o cabeçalho da nota (código, fonte, data):
    gravar por cima de um fichamento existente apagaria esses dados. Os existentes se editam no Obsidian."""
    d = request.get_json() or {}
    codigo = str(d.get("codigo", "")).strip()
    nome_arq = d.get("arquivo", "")
    texto = d.get("texto", "")
    if not codigo or not texto:
        return jsonify({"erro": "Código e texto são obrigatórios."}), 400
    if codigo not in codigos_ativos(RAIZ, BASE):
        return jsonify({
            "erro": "Código fora do acervo publicado. Sem PDF válido, não é possível salvar fichamento."
        }), 400

    pasta_fich = COFRE / "Fichamentos"
    if not pasta_fich.exists():
        return jsonify({"erro": "Pasta Fichamentos não encontrada no cofre."}), 404

    if not nome_arq or not nome_arq.endswith(".md"):
        nome_arq = f"{codigo} — Fichamento.md"
    if not nome_arq.startswith(f"{codigo} ") or any(c in '\\/:*?"<>|' for c in nome_arq):
        return jsonify({"erro": "Nome de arquivo inválido para este fichamento."}), 400
    existente = next((f.name for f in pasta_fich.glob("*.md") if f.name.startswith(f"{codigo} ")), None)
    if existente:
        return jsonify({"erro": f"Já existe fichamento desta fonte no cofre ({existente}). Edite no Obsidian."}), 409
    arquivo_dest = pasta_fich / nome_arq
    with arquivo_dest.open("x", encoding="utf-8") as arquivo:
        arquivo.write(texto)
    try:
        FICH.escrever_site()
    except Exception:
        pass
    return jsonify({"ok": True, "arquivo": arquivo_dest.name})


@app.post("/api/orientador")
def conversar():
    d = request.get_json()
    if not CFG.get("LLM_API_KEY"):
        return jsonify({"erro": "Configure a IA primeiro: python agentes_crewai/configurar.py"}), 400
    texto = secao_path(d["secao"]).read_text(encoding="utf-8") if secao_path(d["secao"]).exists() else d.get("texto", "")
    try:
        alertas = ""
        if d.get("modo") in ("revisar", "questionar", "avaliar"):
            try:
                alertas = RAST.alertas_em_texto(RAST.conferir_secao(secao_path(d["secao"]).stem))
            except Exception:
                pass
        resp, tok = orientador.responder(d.get("texto") or texto, d.get("historico", []), d.get("modo", "debater"),
                                         alertas=alertas)
    except Exception as e:                                   # mostra o erro na página em vez de travar
        return jsonify({"erro": f"{type(e).__name__}: {e}"}), 502
    ultima = next((m["content"] for m in reversed(d.get("historico", [])) if m["role"] == "user"), f"({d.get('modo')})")
    orientador.registrar(TESE / "Debates", secao_path(d["secao"]).stem, ultima, resp)
    return jsonify({"resposta": resp, "tokens": tok})


def ja_rodando() -> bool:
    import socket
    with socket.socket() as sk:
        sk.settimeout(0.5)
        return sk.connect_ex(("127.0.0.1", PORTA)) == 0


if __name__ == "__main__":
    porta = PORTA
    if ja_rodando():                                   # nunca duas cópias
        print("O painel já está ligado.")
        if "--sem-navegador" not in sys.argv:
            webbrowser.open(f"http://127.0.0.1:{porta}")
        sys.exit(0)
    print(f"Painel em http://127.0.0.1:{porta}  (feche esta janela para desligar)")
    print(f"  Para ler: {PARA_LER}\n  Lidos:    {LIDO}\n  Acervo:   {ACERVO}\n  Tese:     {TESE}")
    if "--sem-navegador" not in sys.argv:
        threading.Timer(1.2, lambda: webbrowser.open(f"http://127.0.0.1:{porta}")).start()
    app.run(host="127.0.0.1", port=porta, debug=False)
