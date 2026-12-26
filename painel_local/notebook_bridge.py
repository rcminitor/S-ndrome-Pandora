"""NotebookLM opcional; perfis privados e comandos sem shell."""
import json
import time
import os
from pathlib import Path
import shutil
import subprocess
import threading
from datetime import datetime
from urllib.parse import urlparse
from uuid import UUID, uuid4

from flask import Blueprint, current_app, jsonify, request, send_file

from falhas import vigiar

bp = Blueprint("notebooklm", __name__)
PERFIS = {"pro": "pandora-pro", "plus": "pandora-plus"}
TRAVAS = {conta: threading.Lock() for conta in PERFIS}
CONFIG = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "Pandora" / "notebooklm.json"
TRAVA_CONFIG = threading.Lock()
FORMATOS = {"audio": ".m4a", "report": ".md", "infographic": ".png",
            "slide-deck": ".pdf", "video": ".mp4"}


def pasta_importados():
    return pasta_historico().parent / "Materiais"


def chave_material(conta, caderno, remoto):
    import hashlib
    return hashlib.sha256(f"{conta}/{caderno}/{remoto}".encode()).hexdigest()


def ja_importado(conta, caderno, remoto):
    try:
        return (pasta_importados() / chave_material(conta, caderno, str(UUID(remoto))) / "registro.json").exists()
    except (ValueError, TypeError):
        return False


def importar_material(conta, caderno, material, artigo=None):
    remoto = str(UUID(material["id"]))
    tipo = material.get("type_id")
    if material.get("status") != "completed" or tipo not in FORMATOS:
        raise ValueError("Este material ainda não está pronto ou seu formato não é suportado.")
    chave = chave_material(conta, caderno, remoto)
    destino = pasta_importados() / chave
    if (destino / "registro.json").exists():
        registro = json.loads((destino / "registro.json").read_text(encoding="utf-8"))
        if artigo and artigo not in registro.get("artigos", []):
            registro.setdefault("artigos", []).append(artigo)
            temp = destino / "registro.tmp"
            temp.write_text(json.dumps(registro, ensure_ascii=False, indent=2), encoding="utf-8")
            temp.replace(destino / "registro.json")
        return registro
    pasta_importados().mkdir(parents=True, exist_ok=True)
    tmp = pasta_importados() / ("." + uuid4().hex + ".tmp")
    tmp.mkdir()
    arquivo = "material" + FORMATOS[tipo]
    try:
        executar(conta, ["download", tipo, str(tmp / arquivo), "-n", caderno,
                        "-a", remoto, "--json", "--no-clobber"])
        if not (tmp / arquivo).is_file() or (tmp / arquivo).stat().st_size == 0:
            raise RuntimeError("O download não produziu um arquivo válido.")
        registro = {"id": chave, "conta": conta, "caderno": caderno, "artifact_id": remoto,
                    "titulo": material.get("title", tipo), "tipo": tipo, "arquivo": arquivo,
                    "data": datetime.now().astimezone().isoformat(timespec="seconds"),
                    "artigos": [artigo] if artigo else []}
        (tmp / "registro.json").write_text(json.dumps(registro, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.rename(destino)
        if tipo in ("report", "audio"):
            with vigiar("Material do NotebookLM na base local"):
                from base_local import disparar_sync_background
                disparar_sync_background(pasta_historico().parent.parent)
        return registro
    finally:
        if tmp.exists():
            if not tmp.resolve().is_relative_to(pasta_importados().resolve()):
                raise RuntimeError("Pasta temporária fora do destino permitido.")
            shutil.rmtree(tmp)  # pasta temporária exclusiva, criada acima dentro de Materiais


@bp.get("/api/notebooklm/importados")
def listar_importados():
    itens = []
    for arq in pasta_importados().glob("*/registro.json"):
        if arq.parent.name.startswith("."):
            continue
        try:
            d = json.loads(arq.read_text(encoding="utf-8"))
            if request.args.get("conta") and d["conta"] != request.args["conta"]:
                continue
            if request.args.get("artigo") and not any(a["chave"] == request.args["artigo"] for a in d.get("artigos", [])):
                continue
            itens.append(d)
        except (OSError, ValueError, KeyError):
            continue
    return jsonify(itens=sorted(itens, key=lambda d: d["data"], reverse=True))


@bp.get("/api/notebooklm/importados/<ident>")
def abrir_importado(ident):
    import re
    if not re.fullmatch(r"[a-f0-9]{64}", ident):
        return jsonify(erro="Material inválido."), 400
    pasta = pasta_importados() / ident
    if not (pasta / "registro.json").is_file():
        return jsonify(erro="Material não encontrado."), 404
    d = json.loads((pasta / "registro.json").read_text(encoding="utf-8"))
    arquivo = pasta / ("material" + FORMATOS[d["tipo"]])
    return send_file(arquivo, as_attachment=d["tipo"] not in ("audio", "video", "infographic"), conditional=True)


def pasta_historico():
    return Path(current_app.config["NOTEBOOKLM_HISTORICO"])


def nomear_fontes(conta, caderno, referencias):
    """Acrescenta o nome do documento a cada referência. Se a lista falhar, mantém só o código."""
    if not referencias:
        return referencias
    try:
        fontes = executar(conta, ["source", "list", "-n", caderno, "--json"]).get("sources", [])
    except (OSError, RuntimeError, ValueError):
        return referencias
    nomes = {f.get("id"): f.get("title") for f in fontes if f.get("id")}
    achar = current_app.config.get("NOTEBOOKLM_PDF")
    pdfs = {}
    for titulo in set(nomes.values()):
        try:
            pdfs[titulo] = achar(titulo) if achar and titulo else None
        except OSError:
            pdfs[titulo] = None
    buscar_fonte, fichas = current_app.config.get("NOTEBOOKLM_FONTE"), {}
    saida = []
    for r in referencias:
        titulo = nomes.get(r.get("source_id"))
        if titulo:
            r = {**r, "titulo": titulo}
            if pdfs.get(titulo):
                r["pdf"] = pdfs[titulo]
                if titulo not in fichas:
                    try:
                        fichas[titulo] = buscar_fonte(titulo) if buscar_fonte else None
                    except (OSError, ValueError, KeyError):
                        fichas[titulo] = None
                if fichas[titulo]:
                    r["fonte"] = fichas[titulo]
        saida.append(r)
    return saida


def linhas_fontes(referencias):
    grupos = {}
    for r in referencias:
        nome = r.get("titulo") or r.get("source_id", "")
        f = r.get("fonte") or {}
        if f.get("codigo"):
            nome += f" (nº {f['codigo']}" + (f" · {f['status']}" if f.get("status") else "") + ")"
            if f.get("fichamento"):
                nome += f" — [[{f['fichamento']}|fichamento]]"
        grupos.setdefault(nome, []).append(str(r.get("citation_number", "")))
    return "\n".join(f"- {'Fontes' if len(c) > 1 else 'Fonte'} {', '.join(c)}: {nome}"
                     for nome, c in grupos.items()) or "Nenhuma."


def salvar_consulta(conta, caderno, prompt, resultado, artigo=None):
    ident = uuid4().hex
    agora = datetime.now().astimezone().isoformat(timespec="seconds")
    registro = {"id": ident, "data": agora, "conta": conta, "caderno": caderno,
                "prompt": prompt, "answer": resultado.get("answer", ""),
                "references": resultado.get("references", []),
                "conversation_id": resultado.get("conversation_id"), "artigo": artigo}
    raiz = pasta_historico()
    raiz.mkdir(parents=True, exist_ok=True)
    tmp = raiz / ("." + ident + ".tmp")
    tmp.mkdir()
    try:
        (tmp / "consulta.json").write_text(json.dumps(registro, ensure_ascii=False, indent=2), encoding="utf-8")
        texto = (f"# Consulta ao NotebookLM\n\nData: {agora}\n\nConta: {conta}\n\n"
                 f"Caderno: {caderno}\n\nConversa: {registro['conversation_id'] or 'não informada'}\n\n"
                 f"Artigo: {(artigo or {}).get('nome', 'não vinculado')}\n\n"
                 f"## Pergunta\n\n{prompt}\n\n## Resposta\n\n{registro['answer']}\n\n"
                 "## Fontes citadas\n\n" + linhas_fontes(registro["references"]) + "\n\n"
                 "## Referências retornadas\n\n" + json.dumps(registro["references"], ensure_ascii=False, indent=2) + "\n")
        (tmp / "Consulta.md").write_text(texto, encoding="utf-8")
        for tentativa in range(5):
            # No Windows o antivírus ou o OneDrive às vezes seguram a pasta recém-criada por um instante.
            try:
                tmp.rename(raiz / ident)
                break
            except PermissionError:
                if tentativa == 4:
                    raise
                time.sleep(0.2 * (tentativa + 1))
    except Exception:
        # Só remove os arquivos temporários desta tentativa.
        for nome in ("consulta.json", "Consulta.md"):
            (tmp / nome).unlink(missing_ok=True)
        tmp.rmdir()
        raise
    return ident


def sem_acento(texto):
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFD", str(texto).lower()) if unicodedata.category(c) != "Mn")


@bp.get("/api/notebooklm/historico")
def listar_historico():
    conta = request.args.get("conta", "pro")
    if conta not in PERFIS:
        return jsonify(erro="Conta inválida."), 400
    termos = sem_acento(request.args.get("busca", "")[:200]).split()
    caderno = request.args.get("caderno", "")
    itens = []
    for arq in pasta_historico().glob("*/consulta.json"):
        if arq.parent.name.startswith("."):
            continue
        try:
            d = json.loads(arq.read_text(encoding="utf-8"))
            filtro = request.args.get("artigo")
            texto = " ".join([d.get("prompt", ""), d.get("answer", "")] +
                             [str(r.get("titulo", "")) for r in d.get("references") or [] if isinstance(r, dict)])
            if d["conta"] == conta and (not filtro or (d.get("artigo") or {}).get("chave") == filtro) \
                    and (not caderno or d.get("caderno") == caderno) and all(t in sem_acento(texto) for t in termos):
                itens.append({k: d[k] for k in ("id", "data", "conta", "caderno", "prompt")})
        except (OSError, ValueError, KeyError):
            continue
    return jsonify(itens=sorted(itens, key=lambda d: d["data"], reverse=True))


@bp.get("/api/notebooklm/historico/<ident>")
def abrir_historico(ident):
    try:
        ident = UUID(ident).hex
    except ValueError:
        return jsonify(erro="Consulta inválida."), 400
    arq = pasta_historico() / ident / "consulta.json"
    if not arq.is_file():
        return jsonify(erro="Consulta não encontrada."), 404
    return jsonify(json.loads(arq.read_text(encoding="utf-8")))


def caderno_id(valor):
    valor = str(valor).strip()
    if "://" in valor:
        url = urlparse(valor)
        if url.scheme != "https" or url.hostname not in (
                "notebooklm.google.com", "notebooklm.google", "gemininotebook.google.com",
                "notebook.google.com"):
            raise ValueError("Use o link do caderno no NotebookLM.")
        partes = url.path.strip("/").split("/")
        if len(partes) != 2 or partes[0] != "notebook":
            raise ValueError("Abra o caderno e copie o link completo.")
        valor = partes[1]
    try:
        return str(UUID(valor))
    except ValueError:
        raise ValueError("Informe um link de caderno ou ID válido.") from None


def configuracao():
    if CONFIG.exists():
        return json.loads(CONFIG.read_text(encoding="utf-8"))
    return {"principal": "pro", "cadernos": {"pro": "", "plus": ""}}


NORTON_CA = Path(r"C:\ProgramData\Norton\Antivirus\wscert.pem")


class LoginExpirado(RuntimeError):
    pass


class CadernoSumiu(ValueError):
    pass


def ca_bundle():
    """Certificados padrão + o do antivírus que inspeciona HTTPS (Norton), se houver."""
    if not NORTON_CA.is_file():
        return None
    try:
        import certifi
    except ImportError:
        return None
    destino = CONFIG.parent / "ca-bundle.pem"
    conteudo = Path(certifi.where()).read_text(encoding="utf-8") + "\n" + NORTON_CA.read_text(encoding="utf-8")
    if not destino.is_file() or destino.read_text(encoding="utf-8") != conteudo:
        destino.parent.mkdir(parents=True, exist_ok=True)
        tmp = destino.with_suffix(".tmp")
        tmp.write_text(conteudo, encoding="utf-8")
        tmp.replace(destino)
    return str(destino)


def registrar_erro(conta, etapa, detalhe):
    """Anota o motivo real de uma falha num arquivo local, para diagnóstico.
    Fica só neste computador; não vai ao navegador."""
    try:
        linha = (f"{datetime.now().astimezone().isoformat(timespec='seconds')} | {conta} | {etapa} | "
                 + " ".join(str(detalhe).split())[:400] + "\n")
        CONFIG.parent.mkdir(parents=True, exist_ok=True)
        with open(CONFIG.parent / "notebooklm-erros.log", "a", encoding="utf-8") as f:
            f.write(linha)
    except OSError:
        pass


def executar(conta, args, prompt=None):
    cli = shutil.which("notebooklm")
    if not cli:
        candidato = Path.home() / ".local/bin/notebooklm.exe"
        if candidato.is_file():
            cli = str(candidato)
    if not cli:
        raise RuntimeError("NotebookLM não instalado neste computador.")
    ambiente = dict(os.environ)
    # Não herdar credenciais inline ou perfil/caderno de outra integração.
    for chave in ("NOTEBOOKLM_AUTH_JSON", "NOTEBOOKLM_STORAGE_PATH", "NOTEBOOKLM_PROFILE",
                  "NOTEBOOKLM_NOTEBOOK", "NOTEBOOKLM_HOME", "NOTEBOOKLM_REFRESH_CMD"):
        ambiente.pop(chave, None)
    ambiente["PYTHONIOENCODING"] = "utf-8"
    bundle = ca_bundle()
    if bundle:
        ambiente["SSL_CERT_FILE"] = bundle
    try:
        r = subprocess.run([cli, "-p", PERFIS[conta], *args], input=prompt,
                           capture_output=True, text=True, encoding="utf-8", env=ambiente,
                           timeout=180, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        registrar_erro(conta, args[0], "tempo esgotado (180 s)")
        raise RuntimeError("A consulta demorou demais. Confira o caderno antes de tentar novamente.") from None
    if r.returncode:
        try:
            saida = json.loads(r.stdout)
            codigo = saida.get("code")
        except ValueError:
            saida, codigo = {}, None
        registrar_erro(conta, args[0], f"código {r.returncode} {codigo}: {saida.get('message') or r.stderr[-300:]}")
        if codigo == "AUTH_ERROR":
            raise LoginExpirado(f"O login desta conta expirou. Rode no computador: notebooklm -p {PERFIS[conta]} login --browser chrome")
        if codigo == "NOT_FOUND" or "(not found)" in r.stdout:
            raise CadernoSumiu("Esse caderno não existe mais ou esta conta não tem acesso a ele. Escolha outro.")
        # Saídas brutas de autenticação não devem ir ao navegador ou aos logs.
        raise RuntimeError("Não foi possível concluir. Verifique o login desta conta e o acesso ao caderno.")
    try:
        saida = json.loads(r.stdout)
    except ValueError:
        registrar_erro(conta, args[0], "resposta não era JSON: " + r.stdout[:300])
        raise RuntimeError("Resposta inesperada do NotebookLM.") from None
    if isinstance(saida, dict) and saida.get("error"):
        registrar_erro(conta, args[0], f"{saida.get('code')}: {saida.get('message')}")
        if saida.get("code") == "AUTH_ERROR":
            raise LoginExpirado(f"O login desta conta expirou. Rode no computador: notebooklm -p {PERFIS[conta]} login --browser chrome")
        if saida.get("code") == "NOT_FOUND" or "(not found)" in str(saida.get("message")):
            raise CadernoSumiu("Esse caderno não existe mais ou esta conta não tem acesso a ele. Escolha outro.")
        raise RuntimeError("Não foi possível concluir.")
    return saida


def autenticar(conta):
    d = executar(conta, ["auth", "check", "--test", "--passive", "--json"])
    if d.get("status") != "ok" or d.get("checks", {}).get("token_fetch") is not True:
        raise LoginExpirado(f"Faça login nesta conta: notebooklm -p {PERFIS[conta]} login --browser chrome")


@bp.before_request
def proteger():
    if request.host not in ("127.0.0.1:8765", "localhost:8765"):
        return jsonify(erro="Acesso permitido somente pelo painel local."), 403
    if request.method == "POST":
        if request.headers.get("Origin") not in (None, "http://127.0.0.1:8765", "http://localhost:8765"):
            return jsonify(erro="Abra o NotebookLM pelo painel local."), 403
        if not request.is_json:
            return jsonify(erro="Envie dados JSON."), 415


def lembrar(conta, ident, titulo=None, remover=False):
    """Atualiza o histórico de cadernos usados na conta (o mais recente primeiro)."""
    with TRAVA_CONFIG:
        cfg = configuracao()
        lista = cfg.setdefault("usados", {}).get(conta, [])
        antigo = next((u for u in lista if u["id"] == ident), {})
        lista = [u for u in lista if u["id"] != ident]
        if not remover:
            titulo = str(titulo or antigo.get("titulo") or "").strip()[:200]
            lista = [{"id": ident, "titulo": titulo,
                      "data": datetime.now().astimezone().isoformat(timespec="seconds")}] + lista[:29]
            cfg["cadernos"][conta] = ident
        elif cfg["cadernos"].get(conta) == ident:
            cfg["cadernos"][conta] = ""
        cfg["usados"][conta] = lista
        CONFIG.parent.mkdir(parents=True, exist_ok=True)
        tmp = CONFIG.with_suffix(".tmp")
        tmp.write_text(json.dumps(cfg), encoding="utf-8")
        tmp.replace(CONFIG)


@bp.get("/notebooklm")
def pagina():
    return send_file(Path(__file__).with_name("notebooklm.html"))


@bp.get("/api/notebooklm/config")
def ler_config():
    return jsonify(configuracao())


@bp.get("/api/notebooklm/fichamento/<codigo>")
def abrir_fichamento(codigo):
    if not codigo.isdigit() or len(codigo) > 6:
        return jsonify(erro="Código inválido."), 400
    achar = current_app.config.get("NOTEBOOKLM_FICHAMENTO")
    arquivo = achar(codigo) if achar else None
    if not arquivo:
        return jsonify(erro="Fichamento não encontrado."), 404
    return send_file(arquivo, mimetype="text/plain", conditional=True)


@bp.post("/api/notebooklm/<acao>")
def operar(acao):
    d = request.get_json()
    conta = d.get("conta", "pro")
    if conta not in PERFIS or acao not in ("identidade", "recente", "salvar", "verificar", "listar", "perguntar", "materiais", "importar"):
        return jsonify(erro="Conta ou ação inválida."), 400
    if acao == "identidade":
        # Só lê o arquivo de login local; não consulta o Google.
        try:
            info = executar(conta, ["auth", "check", "--json"])
        except RuntimeError:
            return jsonify(email=None)
        return jsonify(email=(info.get("account") or {}).get("email") if info.get("status") == "ok" else None)
    if acao == "verificar":
        # Conferência rápida do login; não usa a trava, para não bloquear as outras ações.
        try:
            autenticar(conta)
        except LoginExpirado as e:
            return jsonify(erro=str(e), login=True), 401
        except (OSError, RuntimeError) as e:
            registrar_erro(conta, "verificar", str(e))
            return jsonify(erro="Não foi possível conferir o login agora."), 502
        return jsonify(ok=True)
    if not TRAVAS[conta].acquire(blocking=False):
        return jsonify(erro="Esta conta já tem uma consulta em andamento. Aguarde."), 409
    ident = None
    try:
        if acao == "salvar":
            ident = caderno_id(d.get("caderno", ""))
            with TRAVA_CONFIG:
                cfg = configuracao()
                cfg["cadernos"][conta] = ident
                titulo = str(d.get("titulo", "")).strip()[:200]
                if titulo:
                    cfg.setdefault("titulos", {})[ident] = titulo
                CONFIG.parent.mkdir(parents=True, exist_ok=True)
                tmp = CONFIG.with_suffix(".tmp")
                tmp.write_text(json.dumps(cfg), encoding="utf-8")
                tmp.replace(CONFIG)
            return jsonify(ok=True)
        autenticar(conta)
        if acao == "listar":
            return jsonify(executar(conta, ["list", "--json"]))
        if acao == "recente":
            # O caderno aberto por último no site do NotebookLM, nesta conta.
            lista = executar(conta, ["list", "--json"]).get("notebooks", [])
            if not lista:
                return jsonify(caderno=None)
            n = max(lista, key=lambda n: n.get("last_viewed_at") or "")
            return jsonify(caderno={"id": n["id"], "titulo": n.get("title") or "",
                                    "aberto_em": n.get("last_viewed_at")})
        ident = caderno_id(d.get("caderno") or "")
        if acao in ("materiais", "importar"):
            # Confere novamente a identidade, o tipo e a conclusão no caderno selecionado.
            if d.get("caderno_id") and d["caderno_id"] != ident:
                raise ValueError("O caderno mudou. Atualize a lista de materiais.")
            lista = executar(conta, ["artifact", "list", "-n", ident, "--json"])
            lembrar(conta, ident, d.get("titulo"))
            if acao == "materiais":
                return jsonify(caderno_id=ident, itens=[{**m, "suportado": m.get("type_id") in FORMATOS,
                                                                "salvo": ja_importado(conta, ident, m.get("id"))} for m in lista.get("artifacts", [])])
            material = next((m for m in lista.get("artifacts", []) if m["id"] == d.get("material")), None)
            if not material:
                raise ValueError("Material não encontrado neste caderno.")
            artigo = current_app.config["NOTEBOOKLM_ARTIGO"](d["artigo"]) if d.get("artigo") else None
            return jsonify(importar_material(conta, ident, material, artigo))
        prompt = str(d.get("prompt", "")).strip()
        if not prompt or len(prompt) > 20000:
            raise ValueError("Escreva uma pergunta com até 20.000 caracteres.")
        artigo = current_app.config["NOTEBOOKLM_ARTIGO"](d["artigo"]) if d.get("artigo") else None
        resultado = executar(conta, ["ask", "-n", ident, "--prompt-file", "-", "--json"], prompt)
        lembrar(conta, ident, d.get("titulo"))
        if isinstance(resultado.get("references"), list):
            resultado["references"] = nomear_fontes(conta, ident, resultado["references"])
        try:
            resultado["historico_id"] = salvar_consulta(conta, ident, prompt, resultado, artigo)
        except OSError:
            resultado["aviso"] = "Resposta recebida, mas não foi salva no cofre. Copie o texto antes de fechar a página."
        return jsonify(resultado)
    except CadernoSumiu as e:
        if ident:
            lembrar(conta, ident, remover=True)
        return jsonify(erro=str(e), sumiu=True), 404
    except ValueError as e:
        return jsonify(erro=str(e)), 400
    except LoginExpirado as e:
        return jsonify(erro=str(e), login=True), 401
    except (OSError, RuntimeError) as e:
        registrar_erro(conta, acao, f"{type(e).__name__}: {e}")
        return jsonify(erro="Não foi possível concluir. Confira o login, o caderno e a conexão. Não houve troca de conta."), 502
    finally:
        TRAVAS[conta].release()
