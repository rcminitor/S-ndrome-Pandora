"""Defeitos do site corrigidos em 26/12/2026: cada teste executa a função real no Node, com o mínimo de página simulada."""
import re
import subprocess
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]


def trecho(arquivo: str, inicio: str, fim: str) -> str:
    texto = (RAIZ / arquivo).read_text(encoding="utf-8")
    i = texto.index(inicio)
    return texto[i:texto.index(fim, i)]


def node(codigo: str, fuso: str = "America/Fortaleza") -> None:
    r = subprocess.run(["node", "-e", f"process.env.TZ = '{fuso}';\nconst assert = require('node:assert/strict');\n" + codigo],
                       capture_output=True, text=True, encoding="utf-8")
    if r.returncode:
        raise AssertionError(r.stderr)


class Navegacao(unittest.TestCase):
    def test_ancora_que_nao_e_aba_nao_deixa_a_pagina_em_branco(self):
        node("""
        const classes = (...n) => { const s = new Set(n); return {contains: (c) => s.has(c), toggle: (c, on) => on ? s.add(c) : s.delete(c)}; };
        const metas = {id: 'tab-metas', classList: classes('tab-pane', 'active')}, estudo = {id: 'tab-agentes', classList: classes('tab-pane')};
        let rolou = 0;
        const cartao = {id: 'leitura-card-51', classList: classes('content-card'), closest: () => estudo, scrollIntoView: () => { rolou += 1; }};
        const solto = {id: 'pnToast', classList: classes('pn-toast'), closest: () => null, scrollIntoView: () => { rolou += 1; }};
        const porId = Object.fromEntries([metas, estudo, cartao, solto].map((e) => [e.id, e]));
        const document = {getElementById: (id) => porId[id] || null}, window = {}, location = {hash: ''}, history = {replaceState() {}};
        const ALIAS_PAINEL = {}, modoPainel = () => {}, modoAcervo = () => {};
        const $ = () => null, $$ = (s) => s === '.tab-pane' ? [metas, estudo] : [];
        const ativas = () => [metas, estudo].filter((p) => p.classList.contains('active')).map((p) => p.id);
        """ + trecho("painel.js", "  function irPara(id, inicial) {", "  function initRotas()") + """
        irPara('pnToast'); irPara('nao-existe'); assert.deepEqual(ativas(), ['tab-metas']);
        irPara('leitura-card-51'); assert.deepEqual(ativas(), ['tab-agentes']); assert.equal(rolou, 1);
        """)

    def test_guia_trata_o_link_do_cartao_sem_mudar_o_endereco(self):
        guia = (RAIZ / "leitura.js").read_text(encoding="utf-8")
        self.assertIn("""closest('a[href^="#leitura-card-"]')""", guia)
        self.assertIn("function irParaCartao(id)", guia)


class Cronograma(unittest.TestCase):
    BASE = """
    const diaLocal = (d = new Date()) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
    const gMs = (iso) => new Date(iso + 'T12:00:00').getTime(), gIni = (e) => e.inicio;
    const gCS = new Date('2026-07-01T12:00:00'), gTotalMs = 100 * 864e5;
    let cronograma = [{id: 'a', nome: 'Etapa', inicio: '2026-07-11', prazo: '2026-07-20'}], salvou = 0, redesenhou = 0;
    const salvarCronograma = () => { salvou += 1; }, renderGantt = () => { redesenhou += 1; }, toast = (m) => avisos.push(m), navigator = {};
    const ouvir = (h) => ({addEventListener: (t, f) => { h[t] = f; }}), noEl = {}, naPagina = {};
    const el = ouvir(noEl), document = ouvir(naPagina);
    const barra = {dataset: {gedit: 'a'}, style: {}, classList: {add() {}, remove() {}}, closest: () => ({getBoundingClientRect: () => ({width: 1000})})};
    const avisos = []; const QUALIFICACAO = '2027-05-31', ATE_A_QUALIFICACAO = /^crono-(q[0-7]a?|2|3)$/;
    let agenda = null; const setTimeout = (f) => { agenda = f; return 1; }, clearTimeout = () => { agenda = null; };
    const ev = (x, y = 0) => ({target: {closest: () => barra}, touches: [{clientX: x, clientY: y}], clientX: x, button: 0, parou: 0, preventDefault() { this.parou += 1; }});
    """ + trecho("painel.js", "  function recusaData(", "  function fixarQualificacao(") + trecho("painel.js", "    // Arrastar barra para mover datas", "  }\n\n  // -------------------------------------------------------- cronograma")

    def test_rolar_a_tela_sobre_a_barra_nao_muda_datas(self):
        node(self.BASE + """
        noEl.touchstart(ev(100)); const m = ev(95, 60); noEl.touchmove(m);
        assert.equal(m.parou, 0); assert.equal(agenda, null);       // a tela rola e a espera acaba
        noEl.touchmove(ev(40, 90)); noEl.touchend(ev(40, 90));
        assert.equal(salvou, 0); assert.equal(cronograma[0].inicio, '2026-07-11');
        """)

    def test_segurar_e_arrastar_muda_e_gesto_interrompido_nao(self):
        node(self.BASE + """
        noEl.touchstart(ev(100)); agenda(); const m = ev(150); noEl.touchmove(m); assert.equal(m.parou, 1);
        noEl.touchcancel(); assert.equal(salvou, 0); assert.equal(redesenhou, 1);
        noEl.touchstart(ev(100)); agenda(); noEl.touchmove(ev(150)); noEl.touchend(ev(150));
        assert.equal(salvou, 1); assert.deepEqual([cronograma[0].inicio, cronograma[0].prazo], ['2026-07-16', '2026-07-25']);
        """)

    def test_toque_curto_segue_para_o_clique(self):
        node(self.BASE + """
        noEl.touchstart(ev(100)); const fim = ev(100); noEl.touchend(fim); assert.equal(fim.parou, 0); assert.equal(salvou, 0);
        """)

    def test_etapa_de_um_dia_pode_ser_editada(self):
        painel = (RAIZ / "painel.js").read_text(encoding="utf-8")
        self.assertRegex(painel, r"etapa\('crono-6',.*'2027-05-31', '2027-05-31'")
        self.assertIn("newIni > newPrazo", painel)
        self.assertNotIn("newIni >= newPrazo", painel)

    def test_conclusao_grava_o_dia_daqui_e_nao_o_de_greenwich(self):
        painel = (RAIZ / "painel.js").read_text(encoding="utf-8")
        self.assertIn("item.dataConclusao = item.concluido ? diaLocal() : null;", painel)
        node(trecho("painel.js", "  const diaLocal = ", "\n") + """
        assert.equal(diaLocal(new Date('2027-01-02T00:30:00Z')), '2027-01-01');      // 21h30 em Fortaleza
        """)

    def test_linha_de_hoje_desconta_a_coluna_de_nomes(self):
        painel = (RAIZ / "painel.js").read_text(encoding="utf-8")
        css = (RAIZ / "painel.css").read_text(encoding="utf-8")
        self.assertIn("left:calc(var(--gantt-nomes) + (100% - var(--gantt-nomes)) * ${todayPos})", painel)
        self.assertEqual(css.count("grid-template-columns: var(--gantt-nomes) 1fr"), 2)

    def test_copia_com_registro_ruim_nao_altera_nada(self):
        node("""
        let manuais = ['antes'], metas = 'antes', cronograma = 'antes', gravou = 0;
        const METAS_PADRAO = {}, METAS_KEY = 'm', FOCO_KEY = 'f', confirm = () => true, lerObjeto = () => ({});
        const gravar = () => { gravou += 1; }, renderMetasForm = () => {}, salvarCronograma = () => {}, salvarRegistros = () => { gravou += 1; };
        """ + trecho("painel.js", "  const DATA_ISO = ", "  // ----------------------------------------------------------- registro") + """
        for (const ruim of [null, {}, {registros: [{semana: '2026-12-21'}, {horas: 2}]}, {registros: [null]}, {registros: [{semana: '"><img src=x>'}]},
                            {registros: [], metas: {}, cronograma: [{id: 'x'}]}]) assert.throws(() => aplicarCopia(ruim));
        assert.deepEqual([manuais, metas, cronograma, gravou], [['antes'], 'antes', 'antes', 0]);
        assert.match(aplicarCopia({registros: [{semana: '2026-12-21'}]}), /1 semana/);
        assert.equal(manuais.length, 1);
        """)


class Acervo(unittest.TestCase):
    NORMALIZAR = trecho("app.js", "function normalizeForMatch", "function compareArticleCodes")

    def test_busca_ignora_acento_e_aceita_o_codigo(self):
        node(self.NORMALIZAR + trecho("app.js", "function matchesSearch", "function renderArticles") + """
        const a = {codigo: '51', titulo: 'Síndrome de Pandora', grupo: 'Estresse', ano: '2014', referencia: 'BUFFINGTON, C. A. T.'};
        for (const q of ['', '  ', 'sindrome', 'SÍNDROME', '#51', '51', 'buffington 2014', 'pandora estresse']) assert.ok(matchesSearch(a, q), q);
        for (const q of ['#5', '#151', 'cortisol', 'pandora cortisol']) assert.ok(!matchesSearch(a, q), q);
        """)

    def test_edicao_guarda_so_o_que_mudou(self):
        node(trecho("app.js", "function editOptions", "function originalDoAcervo") + """
        const original = {titulo: 'Título', fase: 'Artigo 3 — Qualificação', nucleo: 'Núcleo 2', cautelas: 'linha 1\\nlinha 2', ano: ''};
        const igual = {...original, cautelas: 'linha 1 linha 2'};
        assert.deepEqual(editPatch(original, igual), {});
        assert.deepEqual(editPatch(original, {...igual, titulo: 'Novo'}), {titulo: 'Novo'});
        assert.deepEqual(editPatch(original, {...igual, titulo: '  '}), {titulo: 'NÃO CONFIRMADO'});
        assert.deepEqual(editOptions(['A', 'B'], 'A'), ['A', 'B']);
        assert.deepEqual(editOptions(['A', 'B'], 'Outra fase'), ['Outra fase', 'A', 'B']);
        """)

    def test_status_reais_do_cofre_sao_reconhecidos(self):
        inventario = (RAIZ / "dados_inventario.js").read_text(encoding="utf-8-sig")
        status = sorted(set(re.findall(r'"status": "([^"]+)"', inventario)))
        self.assertTrue(status)
        node(self.NORMALIZAR + trecho("app.js", "function isKnownStatus", "function getMergedData") + f"""
        for (const s of {status!r}) assert.ok(isKnownStatus(s), s);
        for (const s of ['Amostra pequena, usar com cautela', 'fichamento']) assert.ok(!isKnownStatus(s), s);
        """)

    def test_cancelar_redesenha_a_ficha(self):
        app = (RAIZ / "app.js").read_text(encoding="utf-8")
        self.assertIn("cancelBtn.addEventListener('click', cancelEdit)", app)
        self.assertIn("el.replaceWith(el.campoOriginal)", app)
        self.assertIn(".filter-pill[data-filter]", app)
        self.assertIn('id="drawerUndoEditBtn"', (RAIZ / "index.html").read_text(encoding="utf-8"))


class DataDaQualificacao(unittest.TestCase):
    PLANO = (trecho("painel.js", "  const etapa = (id, nome,", "  let cronograma = lerArray(")
             + "const p = () => JSON.parse(JSON.stringify(CRONOGRAMA_PADRAO)), acha = (l, id) => l.find((e) => e.id === id), datas = (e) => [e.inicio, e.prazo];\n")

    def test_data_salva_diferente_volta_para_31_de_maio(self):
        node(self.PLANO + """
        const l = p(); Object.assign(acha(l, 'crono-6'), {inicio: '2027-06-10', prazo: '2027-06-10', concluido: true});
        Object.assign(acha(l, 'crono-q7'), {inicio: '2027-05-20', prazo: '2027-06-05'});           // passaria da qualificação
        Object.assign(acha(l, 'crono-q4'), {inicio: '2027-04-20', prazo: '2027-04-24'});           // ajuste dele, dentro do prazo
        Object.assign(acha(l, 'crono-3'), {prazo: '2027-07-01', obs: 'Meu texto. Fase da tese, depois da qualificação.'});
        fixarQualificacao(l);
        assert.deepEqual(datas(acha(l, 'crono-6')), ['2027-05-31', '2027-05-31']); assert.equal(acha(l, 'crono-6').concluido, true);
        assert.deepEqual(datas(acha(l, 'crono-q7')), ['2027-05-11', '2027-05-28']);
        assert.deepEqual(datas(acha(l, 'crono-q4')), ['2027-04-20', '2027-04-24']);
        assert.equal(acha(l, 'crono-3').prazo, '2027-05-31'); assert.equal(acha(l, 'crono-3').obs, 'Meu texto. Fase da tese, com prazo final em 31/05/2027.');
        assert.deepEqual(datas(acha(fixarQualificacao([]), 'crono-6')), ['2027-05-31', '2027-05-31']);   // cópia sem a etapa
        """)

    def test_plano_padrao_respeita_a_data_final(self):
        node(self.PLANO + """
        assert.deepEqual(fixarQualificacao(p()).map((e) => [e.id, ...datas(e)]).sort(), p().map((e) => [e.id, ...datas(e)]).sort());
        assert.ok(!p().some((e) => /depois da qualificação/.test(e.obs)));
        """)

    def test_barra_da_qualificacao_nao_arrasta_e_as_outras_nao_passam_dela(self):
        node(Cronograma.BASE + """
        const arrasta = (id, inicio, prazo) => {
          cronograma[0] = {id, nome: id, inicio, prazo}; barra.dataset.gedit = id;
          noEl.mousedown(ev(100)); naPagina.mousemove(ev(200)); naPagina.mouseup(); return cronograma[0].prazo;   // 10 dias
        };
        assert.equal(arrasta('crono-6', '2027-05-31', '2027-05-31'), '2027-05-31');
        assert.equal(arrasta('crono-q7', '2027-05-11', '2027-05-28'), '2027-05-28'); assert.match(avisos[0], /31\\/05\\/2027/);
        assert.equal(salvou, 0); assert.equal(redesenhou, 1);
        assert.equal(arrasta('crono-q4', '2027-04-19', '2027-04-23'), '2027-05-03'); assert.equal(salvou, 1);
        """)

    def test_metas_de_31_de_maio_tem_prazo_fixo(self):
        node(trecho("painel.js", "  const METAS_PADRAO = {", "  // ----")
             + trecho("painel.js", "  const montarMetas = ", "  let metas = ") + """
        const m = montarMetas({artigo: {prazo: '2027-03-31', total: 30}, iot: {prazo: '2027-08-01'}, tese: {prazo: '2027-10-15'}});
        assert.deepEqual([m.artigo.prazo, m.artigo.total, m.iot.prazo, m.tese.prazo], ['2027-05-31', 30, '2027-05-31', '2027-10-15']);
        """)


class DataLocal(unittest.TestCase):
    RELOGIO = "const RealDate = Date; globalThis.Date = class extends RealDate { constructor(...a) { a.length ? super(...a) : super('2027-01-05T01:30:00Z'); } };\n"

    def test_modelo_de_fichamento_a_noite_usa_o_dia_daqui(self):
        node(self.RELOGIO + trecho("fichamentos.js", "  function diaLocal(", "  // Gera template padrão")
             + trecho("fichamentos.js", "  function gerarTemplateFichamento", "\n  }\n") + """\n  }
        const md = (nucleo) => gerarTemplateFichamento({codigo: '200', titulo: 'T', nucleo});      // 22h30 de 04/01
        assert.match(md('Núcleo 1'), /data_do_fichamento: 2027-01-04\\n/);
        assert.match(md('Núcleo 1'), /  - fichamento\\n  - nucleo\\/1\\n---/);
        assert.match(md('Núcleo 2'), /nucleo\\/2/);
        for (const n of ['A classificar', 'Qualificação (metodologia)', '']) assert.doesNotMatch(md(n), /- nucleo\\//);
        """)

    def test_painel_local_a_noite_acha_a_semana_atual(self):
        node(self.RELOGIO + """
        const alvo = {}, $ = () => alvo, api = async () => ({semana: {semana: '2027-01-04', pagTese: 2, pagArtigo: 1, conversas: 0}});
        """ + trecho("painel_local/index.html", "async function semanaTese() {", "\n}\n") + """\n}
        semanaTese().then(() => assert.match(alvo.innerHTML, /Esta semana: <b>2<\\/b>/)).catch((e) => { console.error(e); process.exit(1); });
        """)


class AjudanteDoTutor(unittest.TestCase):
    def test_catalogo_acha_a_traducao_no_registro(self):
        node("""
        const window = {DADOS_INVENTARIO: [{codigo: '1', arquivo: 'PDF/x/a.pdf'}, {codigo: '2', arquivo: 'PDF/x/b.pdf'}],
          DADOS_TRADUCOES: {itens: [{pasta: 'PDF/x', nome: 'a', traducao: 'A'.repeat(20)}]}};
        """ + trecho("painel.js", "  const ID_DRIVE", "  window.traducaoDoPdf = traducaoDrive;")
             + "\nwindow.traducaoDoPdf = traducaoDrive;\n"
             + trecho("ajudante_tutor.js", "  function nomeBasePdf", "  let catalogo = [];") + """
        const [a, b] = montarCatalogo().lista;
        assert.equal(a.traducao_url, 'https://drive.google.com/file/d/' + 'A'.repeat(20) + '/view');
        assert.equal(b.traducao_url, '');
        """)

    def test_codigo_vence_numero_igual_no_nome_do_arquivo(self):
        node("""
        const catalogo = [{codigo: '19', arquivo: 'PDF/x/09_Idiopathic.pdf'}, {codigo: '9', arquivo: 'PDF/x/outro.pdf'}];
        const ouvintes = {}, document = {addEventListener: (t, f) => { ouvintes[t] = f; }}, iniciar = () => {}, checarServidores = () => {};
        let aberto = null; const selecionarArtigo = (a) => { aberto = a.codigo; };
        """ + trecho("ajudante_tutor.js", "  document.addEventListener('pandora:ajudante-selecionar'", "  iniciar();\n})();") + """
        const abrir = (id) => { ouvintes['pandora:ajudante-selecionar']({detail: id}); return aberto; };
        assert.equal(abrir('9'), '9'); assert.equal(abrir('idiopathic.pdf'), '19');
        """)


class ComputadorDesatualizado(unittest.TestCase):
    def test_aviso_com_botao_so_quando_ha_o_que_atualizar(self):
        node(trecho("painel_local/index.html", "function avisoAtualizacao(st) {", "async function sincronizarSite") + """
        assert.equal(avisoAtualizacao({}), ''); assert.equal(avisoAtualizacao({faltam: 0, a_enviar: 0, religar: false}), '');
        assert.match(avisoAtualizacao({faltam: 7, a_enviar: 2}), /7 mudanças do GitHub ainda não chegaram aqui e 2 mudanças daqui ainda não subiram\\. <button/);
        assert.match(avisoAtualizacao({faltam: 1, a_enviar: 0}), /desatualizado: 1 mudança do GitHub ainda não chegou aqui\\. <button/);
        assert.equal(avisoAtualizacao({faltam: 7, enviando: true}), '');                  // já está atualizando
        assert.doesNotMatch(avisoAtualizacao({faltam: 7, ok: false}), /button/);          // o "Tentar de novo" já aparece
        assert.match(avisoAtualizacao({religar: true}), /próxima vez que você o abrir/);
        """)


class CargaDaPagina(unittest.TestCase):
    def test_estudo_so_desenha_quando_e_aberto(self):
        for arquivo in ("leitura.js", "leitura_comentada.js"):
            texto = (RAIZ / arquivo).read_text(encoding="utf-8")
            self.assertIn("if (!desenhado) { desenhado = true;", texto, arquivo)
            self.assertIn("pandora:estudo-ver", texto, arquivo)

    def test_todo_script_e_estilo_da_pagina_existe_e_tem_versao(self):
        html = (RAIZ / "index.html").read_text(encoding="utf-8")
        locais = re.findall(r'(?:<script src|<link rel="stylesheet" href)="(?!https?:)([^"]+)"', html)
        self.assertGreater(len(locais), 15)
        for ref in locais:
            nome, _, versao = ref.partition("?v=")
            self.assertTrue((RAIZ / nome).is_file(), nome)
            self.assertTrue(versao, f"{nome} sem ?v=: o navegador pode misturar arquivo antigo com novo")


class Publicacao(unittest.TestCase):
    def test_os_dois_fluxos_instalam_a_mesma_lista(self):
        for nome in ("validar.yml", "publicar.yml"):
            fluxo = (RAIZ / ".github" / "workflows" / nome).read_text(encoding="utf-8")
            self.assertIn("pip install -r requirements-testes.txt", fluxo, nome)

    def test_pacote_do_site_tem_um_nome_por_tentativa(self):
        fluxo = (RAIZ / ".github/workflows/publicar.yml").read_text(encoding="utf-8")
        nome = "github-pages-${{ github.run_attempt }}"
        for uso in (f"          name: {nome}", f"PACOTE: {nome}", f"artifact_name: {nome}", "artifacts?name=$PACOTE"):
            self.assertIn(uso, fluxo)


if __name__ == "__main__":
    unittest.main()
