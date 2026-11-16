import json
import shutil
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

import gerar  # noqa: E402


@pytest.fixture
def copia(tmp_path):
    """Cópia do site numa pasta temporária, para os testes poderem mexer nos arquivos."""
    for nome in ("config.json", "conteudo", "modelos"):
        origem = RAIZ / nome
        if origem.is_dir():
            shutil.copytree(origem, tmp_path / nome)
        else:
            shutil.copy(origem, tmp_path / nome)
    return tmp_path


def editar_config(raiz, **mudancas):
    caminho = raiz / "config.json"
    config = json.loads(caminho.read_text(encoding="utf-8"))
    config.update(mudancas)
    caminho.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")


def sem_lacunas(raiz):
    md = raiz / "conteudo" / "privacidade.md"
    md.write_text(gerar.LACUNA.sub("texto final", md.read_text(encoding="utf-8")), encoding="utf-8")


def test_cnpj_valido():
    assert gerar.cnpj_valido("69.904.033/0001-62")
    assert not gerar.cnpj_valido("69.904.033/0001-63")
    assert not gerar.cnpj_valido("11.111.111/1111-11")
    assert not gerar.cnpj_valido("123")


def com_lacunas(raiz):
    """Põe uma lacuna no config e outra na política, como num texto ainda em revisão."""
    editar_config(raiz, endereco="[PREENCHER: sede]")
    md = raiz / "conteudo" / "privacidade.md"
    md.write_text(md.read_text(encoding="utf-8").replace("2 anos", "[PREENCHER: prazo]"), encoding="utf-8")


def test_rascunho_gera_todas_as_paginas_com_aviso_e_noindex(copia):
    com_lacunas(copia)
    assert gerar.main([], raiz=copia) == 0
    saida = copia / "public"
    for nome in ("index.html", "privacidade/index.html", "404.html", "assets/estilo.css",
                 "assets/logo.svg", "assets/bricolage-grotesque.woff2", "assets/apps/safeel.png",
                 "assets/apps/softspend.png", "staticwebapp.config.json"):
        assert (saida / nome).is_file(), nome
    inicio = (saida / "index.html").read_text(encoding="utf-8")
    assert 'name="robots" content="noindex"' in inicio
    assert "aviso-rascunho" in inicio
    privacidade = (saida / "privacidade" / "index.html").read_text(encoding="utf-8")
    assert '<span class="lacuna">[PREENCHER' in privacidade


def test_inicio_mostra_empresa_produtos_e_contato(copia):
    gerar.main([], raiz=copia)
    inicio = (copia / "public" / "index.html").read_text(encoding="utf-8")
    for trecho in ("PURPTECH INOVA SIMPLES (I.S.)", "69.904.033/0001-62", "SoftSpend", "Safeel",
                   'href="mailto:contato@purptech.com.br"', 'href="/privacidade"'):
        assert trecho in inicio, trecho


def test_privacidade_troca_os_campos_do_config(copia):
    gerar.main([], raiz=copia)
    texto = (copia / "public" / "privacidade" / "index.html").read_text(encoding="utf-8")
    assert "{{" not in texto
    assert "PURPTECH INOVA SIMPLES (I.S.), CNPJ 69.904.033/0001-62" in texto


def test_producao_recusa_lacunas_e_lista_todas(copia, capsys):
    com_lacunas(copia)
    assert gerar.main(["--producao"], raiz=copia) == 1
    erro = capsys.readouterr().err
    assert "privacidade.md" in erro and "config.json" in erro
    assert erro.count("lacuna pendente") >= 2
    assert not (copia / "public").exists()


def test_producao_sem_lacunas_publica_sem_aviso(copia):
    sem_lacunas(copia)
    assert gerar.main(["--producao"], raiz=copia) == 0
    inicio = (copia / "public" / "index.html").read_text(encoding="utf-8")
    assert "noindex" not in inicio
    assert "aviso-rascunho" not in inicio
    assert "PREENCHER" not in inicio


def test_cnpj_invalido_para_a_geracao(copia, capsys):
    editar_config(copia, cnpj="69.904.033/0001-00")
    assert gerar.main([], raiz=copia) == 1
    assert "CNPJ" in capsys.readouterr().err


def test_texto_do_config_e_escapado(copia):
    editar_config(copia, descricao='<script>alert(1)</script> & "aspas"')
    assert gerar.main([], raiz=copia) == 0
    inicio = (copia / "public" / "index.html").read_text(encoding="utf-8")
    assert "<script>" not in inicio
    assert "&lt;script&gt;" in inicio


def test_url_de_produto_precisa_ser_https(copia, capsys):
    config = json.loads((copia / "config.json").read_text(encoding="utf-8"))
    config["produtos"][0]["url"] = "javascript:alert(1)"
    (copia / "config.json").write_text(json.dumps(config), encoding="utf-8")
    assert gerar.main([], raiz=copia) == 1
    assert "https://" in capsys.readouterr().err


def test_saida_nao_tem_script_nem_estilo_embutido(copia):
    gerar.main([], raiz=copia)
    for pagina in (copia / "public").rglob("*.html"):
        gerar.validar_html(pagina.name, pagina.read_text(encoding="utf-8"))


def test_icone_de_produto_precisa_existir(copia, capsys):
    config = json.loads((copia / "config.json").read_text(encoding="utf-8"))
    config["produtos"][0]["icone"] = "../config.json"
    (copia / "config.json").write_text(json.dumps(config), encoding="utf-8")
    assert gerar.main([], raiz=copia) == 1
    assert "modelos/apps/" in capsys.readouterr().err


def test_csp_libera_a_fonte_do_proprio_site():
    csp = json.loads((RAIZ / "modelos" / "staticwebapp.config.json").read_text(encoding="utf-8"))
    assert "font-src 'self'" in csp["globalHeaders"]["Content-Security-Policy"]


def test_paginas_tem_endereco_canonico_e_previa_de_link(copia):
    gerar.main([], raiz=copia)
    inicio = (copia / "public" / "index.html").read_text(encoding="utf-8")
    privacidade = (copia / "public" / "privacidade" / "index.html").read_text(encoding="utf-8")
    assert '<link rel="canonical" href="https://purptech.com.br/">' in inicio
    assert 'property="og:title"' in inicio
    assert '<link rel="canonical" href="https://purptech.com.br/privacidade">' in privacidade
    assert 'name="description" content="Como a PurpTech trata dados pessoais' in privacidade
    assert "canonical" not in (copia / "public" / "404.html").read_text(encoding="utf-8")


def test_link_para_pular_o_menu(copia):
    gerar.main([], raiz=copia)
    inicio = (copia / "public" / "index.html").read_text(encoding="utf-8")
    assert '<a class="pular" href="#conteudo">' in inicio
    assert 'id="conteudo"' in inicio


def test_politica_mostra_encarregado_e_email_de_privacidade(copia):
    gerar.main([], raiz=copia)
    texto = (copia / "public" / "privacidade" / "index.html").read_text(encoding="utf-8")
    assert "O encarregado pelo tratamento de dados pessoais é João Victor Farhat Calejon" in texto
    assert "privacidade@purptech.com.br" in texto
    assert "com sede em São Paulo/SP" in texto


def test_cada_app_tem_capitulo_com_destaques_e_ilustracao(copia):
    gerar.main([], raiz=copia)
    inicio = (copia / "public" / "index.html").read_text(encoding="utf-8")
    for tema in ("softspend", "safeel"):
        assert f'<section class="app app-{tema}" id="{tema}"' in inicio
        assert f'<a class="atalho" href="#{tema}">' in inicio
    assert inicio.count('<ul class="app-destaques">') == 2
    assert inicio.count('<div class="celular" aria-hidden="true">') == 2
    assert "não é uma captura do app" in inicio


def test_ilustracao_de_produto_precisa_existir(copia, capsys):
    config = json.loads((copia / "config.json").read_text(encoding="utf-8"))
    config["produtos"][1]["ilustracao"] = "../pagina.html"
    (copia / "config.json").write_text(json.dumps(config), encoding="utf-8")
    assert gerar.main([], raiz=copia) == 1
    assert "modelos/ilustracoes/" in capsys.readouterr().err


def test_movimento_respeita_quem_pede_menos_movimento():
    css = (RAIZ / "modelos" / "estilo.css").read_text(encoding="utf-8")
    assert "@media (prefers-reduced-motion: reduce)" in css
    # Tudo que desloca, gira ou repete fica dentro de "no-preference".
    fora = css.split("@media (prefers-reduced-motion: reduce)")
    for trecho in fora[1:]:
        bloco = trecho.split("\n}\n", 1)[0]
        for proibido in ("revela", "flutua", "pulsa", "brilho", "celular-sobe", "translate:", "rotate:"):
            assert proibido not in bloco, proibido


def test_arquivos_para_buscadores_e_icones(copia):
    shutil.copytree(RAIZ / "modelos" / "imagens", copia / "modelos" / "imagens", dirs_exist_ok=True)
    gerar.main([], raiz=copia)
    saida = copia / "public"
    for nome in ("favicon.ico", "assets/apple-touch-icon.png", "assets/icone-192.png", "assets/icone-512.png",
                 "assets/compartilhar.png", "site.webmanifest", "sitemap.xml", "robots.txt"):
        assert (saida / nome).is_file(), nome
    mapa = (saida / "sitemap.xml").read_text(encoding="utf-8")
    assert "<loc>https://purptech.com.br/</loc>" in mapa and "<loc>https://purptech.com.br/privacidade</loc>" in mapa
    assert "Sitemap: https://purptech.com.br/sitemap.xml" in (saida / "robots.txt").read_text(encoding="utf-8")
    assert json.loads((saida / "site.webmanifest").read_text(encoding="utf-8"))["icons"][1]["sizes"] == "512x512"


def test_dados_estruturados_da_empresa_so_na_inicial(copia):
    gerar.main([], raiz=copia)
    inicio = (copia / "public" / "index.html").read_text(encoding="utf-8")
    bloco = inicio.split('<script type="application/ld+json">')[1].split("</script>")[0]
    org = json.loads(bloco)
    assert org["legalName"] == "PURPTECH INOVA SIMPLES (I.S.)"
    assert org["taxID"] == "69.904.033/0001-62"
    assert org["address"]["addressLocality"] == "São Paulo" and org["address"]["addressRegion"] == "SP"
    assert 'property="og:image" content="https://purptech.com.br/assets/compartilhar.png"' in inicio
    privacidade = (copia / "public" / "privacidade" / "index.html").read_text(encoding="utf-8")
    assert "ld+json" not in privacidade


def test_script_executavel_continua_proibido():
    with pytest.raises(gerar.ErroGeracao):
        gerar.validar_html("x.html", '<script type="application/ld+json">{}</script><script>alert(1)</script>')


def test_compromissos_e_rodape(copia):
    gerar.main([], raiz=copia)
    inicio = (copia / "public" / "index.html").read_text(encoding="utf-8")
    assert '<h2 id="titulo-compromissos">O que vale nos nossos apps</h2>' in inicio
    assert inicio.count("<li><h3>") == 4
    assert "© 20" in inicio and 'href="mailto:privacidade@purptech.com.br"' in inicio


def test_o_site_atual_ja_pode_ser_publicado(copia):
    assert gerar.main(["--producao"], raiz=copia) == 0


def test_versao_em_ingles(copia):
    gerar.main([], raiz=copia)
    en = (copia / "public" / "en" / "index.html").read_text(encoding="utf-8")
    assert '<html lang="en">' in en
    assert "<h1>We build apps for iPhone and iPad.</h1>" in en
    assert "Coming soon to the App Store" in en and "Em breve" not in en
    assert "PURPTECH INOVA SIMPLES (I.S.)" in en and "Legal name" in en
    assert '<link rel="canonical" href="https://purptech.com.br/en">' in en
    assert 'hreflang="pt-BR" href="https://purptech.com.br/"' in en
    inicio = (copia / "public" / "index.html").read_text(encoding="utf-8")
    assert '<a href="/en" hreflang="en" lang="en">English</a>' in inicio
    assert "<loc>https://purptech.com.br/en</loc>" in (copia / "public" / "sitemap.xml").read_text(encoding="utf-8")


def test_quem_faz(copia):
    gerar.main([], raiz=copia)
    inicio = (copia / "public" / "index.html").read_text(encoding="utf-8")
    assert '<h2 id="titulo-quem-faz">Quem faz</h2>' in inicio
    assert "<strong>João Victor Farhat Calejon</strong>Fundador" in inicio
    assert '<span class="monograma" aria-hidden="true">JC</span>' in inicio
