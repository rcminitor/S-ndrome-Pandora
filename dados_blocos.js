// Blocos de leitura da aba Estudo: cada artigo em um só bloco, separado pela IA pelo título e pela leitura comentada.
// origem "mapa": bloco do Mapa de Pesquisa (Imagens/Mapas-Mentais/Mapa_de_Pesquisa_Tese.jpeg); "ia": criado pela IA.
// Arquivo próprio do painel: a sincronização do cofre não o regrava. Artigo novo: pôr o código em um bloco, uma vez só.
window.DADOS_BLOCOS = {
 "atualizado": "2027-01-01",
 "blocos": [
  {"id": "origem", "nome": "Origem e conceito: de FUS a Pandora", "origem": "ia", "codigos": ["51", "43", "19", "N259", "N187", "N188", "N258", "N13", "N25", "N94", "S8"]},
  {"id": "visao", "nome": "Visão geral e diretrizes da cistite idiopática", "origem": "ia", "codigos": ["40", "17", "15", "N45", "N15", "N184", "N186", "N195", "N235"]},
  {"id": "estresse", "nome": "Neurobiologia e estresse", "origem": "mapa", "codigos": ["50", "54", "S3", "S4", "30", "N31", "N71", "N72", "N101", "N180", "N183", "N229", "N231", "N239", "N244", "N257"]},
  {"id": "bexiga", "nome": "Fisiopatologia: bexiga e inflamação", "origem": "mapa", "codigos": ["21", "N33", "N34", "N59", "N73", "N75", "N228"]},
  {"id": "biomarcadores", "nome": "Biomarcadores", "origem": "mapa", "codigos": ["27", "37", "52", "N23", "N81", "N82", "N189", "N207", "N225", "N226", "S7"]},
  {"id": "diagnostico", "nome": "Diagnóstico", "origem": "mapa", "codigos": ["70", "76", "N42", "N64", "N208"]},
  {"id": "risco", "nome": "Epidemiologia: fatores de risco", "origem": "mapa", "codigos": ["34", "N36", "N60", "N92", "N196", "N219", "N222", "N224", "N62"]},
  {"id": "causas", "nome": "Epidemiologia: causas, frequência e evolução", "origem": "mapa", "codigos": ["N58", "N61", "N63", "N65", "N67", "N69", "N76", "N194", "N211", "N214", "N215", "N218", "N232", "N237", "73"]},
  {"id": "obstrucao", "nome": "Obstrução uretral", "origem": "ia", "codigos": ["N40", "N66", "N78", "N191", "N193", "N209", "N230", "S11"]},
  {"id": "infeccao", "nome": "Infecção urinária e microbioma", "origem": "ia", "codigos": ["24", "26", "28", "29", "71", "N53", "N70", "N190", "N238"]},
  {"id": "outras", "nome": "Outras doenças urinárias e renais", "origem": "ia", "codigos": ["47", "69", "74", "78", "80", "N54", "N57", "N197"]},
  {"id": "humana", "nome": "Cistite intersticial em humanos", "origem": "ia", "codigos": ["N12", "N21", "N22", "N236"]},
  {"id": "comportamento", "nome": "Comportamento felino", "origem": "mapa", "codigos": ["53", "49", "S5", "N17", "N48", "N95", "N96", "N97", "N98", "N241", "N242", "N243", "N246", "N249", "N260"]},
  {"id": "ambiente", "nome": "Ambiente e enriquecimento", "origem": "mapa", "codigos": ["S1", "S2", "N02", "N20", "N49", "N77", "N100", "N181", "N182", "N245"]},
  {"id": "agua", "nome": "Água e alimentação", "origem": "ia", "codigos": ["N51", "N80", "N234", "N248", "N251"]},
  {"id": "tratamento", "nome": "Tratamento", "origem": "mapa", "codigos": ["16", "41", "75", "77", "S9", "N93", "N185", "N192", "N205", "N212", "N216", "N217", "N220", "N223", "N250", "N253"]},
  {"id": "dor", "nome": "Dor, expressão facial e postura", "origem": "ia", "codigos": ["S6", "N83", "N84", "N85", "N86", "N89", "N203", "N213", "N227", "N240", "N247", "N252"]},
  {"id": "iot", "nome": "IoT, sensores e monitoramento", "origem": "mapa", "codigos": ["5", "25", "38", "55", "57", "N79", "N87", "N88", "N198", "N199", "N204", "N206", "N210", "N233"]},
  {"id": "iavet", "nome": "IA na veterinária: panorama e ética", "origem": "ia", "codigos": ["1", "2", "3", "6", "7", "8", "9", "11", "13", "14", "20", "N04", "N28", "N29", "N131", "N200", "N202", "N221"]},
  {"id": "ml", "nome": "Machine learning no diagnóstico", "origem": "mapa", "codigos": ["4", "64", "N90", "N91", "N124", "N130", "N144", "N256"]},
  {"id": "xai", "nome": "IA explicável", "origem": "mapa", "codigos": ["N261", "N262", "N263", "N264", "N265", "N266", "N282"]},
  {"id": "agentes", "nome": "Sistemas multiagentes", "origem": "mapa", "codigos": ["N267", "N268", "N269", "N270", "N271", "N272", "N273"]},
  {"id": "gemeo", "nome": "Digital Twin animal", "origem": "mapa", "codigos": ["N274", "N275", "N276", "N277", "N278", "N279", "N280", "N281"]},
  {"id": "ultrassom", "nome": "Ultrassom e adrenais em gatos", "origem": "ia", "codigos": ["58", "59", "60", "61", "79", "N106", "N149", "N254", "N255"]},
  {"id": "iabexiga", "nome": "IA para medir bexiga e adrenais", "origem": "ia", "codigos": ["63", "N125", "N139", "N142", "N175"]},
  {"id": "segus", "nome": "IA em ultrassom de outros órgãos", "origem": "ia", "codigos": ["N102", "N103", "N107", "N120", "N122", "N126", "N128", "N132"]},
  {"id": "redes", "nome": "Redes de segmentação: as bases", "origem": "ia", "codigos": ["N146", "N147", "N150", "N151", "N152", "N153", "N154", "N155", "N156", "N157", "N158", "N159", "N160", "N177", "N178", "N179"]},
  {"id": "sam", "nome": "Modelos de fundação (SAM e parecidos)", "origem": "ia", "codigos": ["N104", "N105", "N108", "N110", "N112", "N113", "N115", "N116", "N117", "N119", "N129", "N141", "N143", "N145", "N148", "N162", "N163", "N164", "N201"]},
  {"id": "leves", "nome": "Redes leves e em tempo real", "origem": "ia", "codigos": ["N109", "N114", "N118", "N121", "N127", "N134", "N136", "N137", "N138", "N161"]},
  {"id": "ruido", "nome": "Física do ultrassom e ruído", "origem": "ia", "codigos": ["N111", "N133", "N135", "N140", "N176"]},
  {"id": "pecas", "nome": "Peças da rede do Artigo 3", "origem": "ia", "codigos": ["N165", "N166", "N167", "N168", "N169", "N170", "N171", "N172", "N173", "N174"]},
  {"id": "metodos", "nome": "Métodos estatísticos e de relato", "origem": "ia", "codigos": ["M1", "M2", "M3", "M4", "M5", "M6", "M7", "M8", "M10", "N68"]}
 ]
};
