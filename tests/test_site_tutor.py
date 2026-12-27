"""A ponte do site com o Tutor, executada no Node com o código de verdade do painel.js."""
import subprocess
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
JS = (RAIZ / "painel.js").read_text(encoding="utf-8")


def trecho(inicio: str, fim: str) -> str:
    i = JS.index(inicio)
    return JS[i:JS.index(fim, i)]


PAGINA = """
const assert = require('node:assert/strict');
const guardado = {};
const localStorage = { getItem: (k) => guardado[k] ?? null, setItem: (k, v) => { guardado[k] = String(v); },
  removeItem: (k) => { delete guardado[k]; } };
const naoGravou = () => {}, renderCronograma = () => {}, renderGantt = () => {}, avisos = [], toast = (m) => avisos.push(m);
let desenhos = 0; const renderHoje = () => { desenhos += 1; };
const encerrados = [], encerrarFoco = (a) => { encerrados.push(a); localStorage.removeItem('pandora.foco.ativo'); };
const parseData = (s) => { const [y, m, d] = s.split('-').map(Number); return new Date(y, m - 1, d); };
const CRONOGRAMA_KEY = 'crono', FOCO_KEY = 'pandora.foco.v1', FOCO_ATIVO_KEY = 'pandora.foco.ativo';
const NOME_FOCO = { escrita: 'Escrita', leitura: 'Leitura' };
const diaLocal = () => '2027-01-05';
const CRONOGRAMA_PADRAO = [
  { id: 'crono-q1', nome: 'Capítulos', inicio: '2027-01-04', prazo: '2027-01-22', obs: '', concluido: false },
  { id: 'crono-q2', nome: 'Método', inicio: '2027-01-25', prazo: '2027-02-05', obs: '', concluido: false },
];
const CRONOGRAMA_AJUSTES = [['pandora.cronograma.ajuste-20261226', ['crono-q2']]];
const PLANO = new Date(2026, 11, 26).getTime() + 1;
const fixarQualificacao = (x) => x;
const copia = (x) => JSON.parse(JSON.stringify(x));
let cronograma = copia(CRONOGRAMA_PADRAO);
let resposta = null; const pedidos = [];
const fetch = async (url, op) => { pedidos.push({ url, corpo: JSON.parse(op.body) });
  if (!resposta) throw new Error('desligado'); return { ok: true, json: async () => copia(resposta) }; };
"""


def rodar(teste: str) -> None:
    codigo = (PAGINA
              + trecho("  function ler(key, padrao)", "  // Semanas:")
              + trecho("  // ------------------------------------------------------------- Tutor",
                       "  // ------------------------------------------------------------- Hoje")
              + trecho("  // O tempo deste navegador mais o que veio do Tutor", "  function decorrido(a)")
              + "(async () => {" + teste + "})().catch((e) => { console.error(e); process.exit(1); });")
    r = subprocess.run(["node", "-e", codigo], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr


def test_mudanca_no_site_ganha_hora_e_apagar_tambem():
    rodar("""
    gravar(CRONOGRAMA_KEY, cronograma);
    cronograma[0].concluido = true;
    carimbarMudancas();
    assert.ok(cronograma[0].em > PLANO && cronograma[1].em === undefined);
    gravar(CRONOGRAMA_KEY, cronograma);
    cronograma = cronograma.slice(0, 1);
    carimbarMudancas();
    assert.deepEqual(Object.keys(lerObjeto(EXCLUIDAS_KEY)), ['crono-q2']);
    gravar(CRONOGRAMA_KEY, cronograma);
    cronograma = copia(CRONOGRAMA_PADRAO);          // "restaurar padrão": a apagada volta, com hora nova
    carimbarMudancas();
    assert.deepEqual(lerObjeto(EXCLUIDAS_KEY), {});
    assert.ok(cronograma[1].em > 0);
    """)


def test_o_que_ja_estava_mudado_antes_vai_como_o_mais_antigo():
    rodar("""
    cronograma[0].concluido = true;
    cronograma.pop();
    cronograma.push({ id: 'crono-1798', nome: 'Reunião', prazo: '2027-01-08', obs: '', concluido: false });
    carimbarAntigas();
    assert.deepEqual(cronograma.map((e) => e.em), [PLANO, PLANO]);
    assert.deepEqual(lerObjeto(EXCLUIDAS_KEY), { 'crono-q2': PLANO });
    """)


def test_vale_a_mudanca_mais_nova():
    rodar("""
    cronograma[0].em = 100;
    juntarDoTutor([{ id: 'crono-q1', nome: 'velha', em: 50, do_plano: true }]);
    assert.equal(cronograma[0].nome, 'Capítulos');
    juntarDoTutor([{ id: 'crono-q1', nome: 'nova', em: 200, do_plano: true },
                   { id: 'crono-q2', excluida: true, em: 200 },
                   { id: 'crono-9999', nome: 'do celular', prazo: '2027-01-10', em: 200, do_plano: false }]);
    assert.deepEqual(cronograma.map((e) => e.nome), ['nova', 'do celular']);
    assert.ok(!('do_plano' in cronograma[0]));
    juntarDoTutor([{ id: 'crono-q2', nome: 'volta velha', em: 150 }]);
    assert.equal(cronograma.length, 2);
    assert.deepEqual(lerArray(CRONOGRAMA_KEY, []).map((e) => e.nome), ['nova', 'do celular']);
    """)


def test_o_bloco_daqui_passa_para_o_tutor_e_o_tempo_de_fora_aparece():
    rodar("""
    gravar(FOCO_KEY, { '2027-01-05': { escrita: 600 } });
    gravar(FOCO_ATIVO_KEY, { tipo: 'escrita', dia: '2027-01-05', inicio: Date.now() - 60000, duracao: 5400 });
    resposta = { assumiu: true, ativo: { tipo: 'escrita', dia: '2027-01-05', duracao: 5400, feitos: 60 },
                 foco: { '2027-01-05': { escrita: 300, leitura: 3600 } }, edicoes: [] };
    await sincronizarTutor();
    assert.equal(pedidos[0].url, 'http://127.0.0.1:8000/tutor/sincronizar');
    assert.equal(pedidos[0].corpo.ativo.tipo, 'escrita');
    assert.match(pedidos[0].corpo.aparelho, /^site-[a-z0-9]{4,}$/);
    assert.ok(doTutor.ligado && focoAtivo().noTutor && !localStorage.getItem(FOCO_ATIVO_KEY) && !encerrados.length);
    assert.deepEqual(focoDoDia('2027-01-05'), { escrita: 900, leitura: 3600 });
    assert.equal(desenhos, 1);
    """)


def test_dois_cronometros_o_daqui_conta_ate_o_outro_comecar():
    rodar("""
    gravar(FOCO_ATIVO_KEY, { tipo: 'leitura', dia: '2027-01-05', inicio: Date.now() - 600000, duracao: 3600 });
    resposta = { assumiu: false, ativo: { tipo: 'escrita', dia: '2027-01-05', duracao: 5400, feitos: 120 }, foco: {}, edicoes: [] };
    await sincronizarTutor();
    assert.equal(encerrados.length, 1);
    assert.ok(Math.abs(encerrados[0].duracao - 480) <= 2, String(encerrados[0].duracao));
    assert.equal(focoAtivo().tipo, 'escrita');
    """)


def test_com_o_tutor_desligado_o_site_segue_sozinho():
    rodar("""
    gravar(FOCO_ATIVO_KEY, { tipo: 'leitura', dia: '2027-01-05', inicio: Date.now(), duracao: 3600 });
    await sincronizarTutor();
    assert.ok(!doTutor.ligado && desenhos === 0 && cronograma.length === 2);
    assert.equal(focoAtivo().tipo, 'leitura');
    assert.ok(!focoAtivo().noTutor);
    """)
