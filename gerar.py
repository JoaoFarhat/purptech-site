"""Gera o site estático purptech.com.br a partir de config.json e conteudo/.

Uso:
    python gerar.py              # rascunho local: lacunas marcadas, aviso e noindex
    python gerar.py --producao   # publicação: recusa qualquer [PREENCHER] pendente

A saída vai para public/ (apagada e refeita a cada execução).
"""

import argparse
import html
import json
import re
import shutil
import sys
from datetime import date
from pathlib import Path

import markdown

RAIZ = Path(__file__).resolve().parent
LACUNA = re.compile(r"\[PREENCHER[^\]]*\]")
CAMPOS_TEXTO = (
    "marca", "razaoSocial", "cnpj", "endereco", "dominio", "email", "emailPrivacidade",
    "encarregado", "descricao",
)
AVISO_RASCUNHO = (
    '<p class="aviso-rascunho">Rascunho para revisão: os trechos marcados '
    "em amarelo ainda precisam ser preenchidos.</p>\n"
)
META_NOINDEX = '<meta name="robots" content="noindex">\n'


class ErroGeracao(Exception):
    """Erro de geração com mensagem 'arquivo:linha: motivo'."""


def cnpj_valido(cnpj: str) -> bool:
    digitos = [int(c) for c in cnpj if c.isdigit()]
    if len(digitos) != 14 or len(set(digitos)) == 1:
        return False

    def dv(numeros: list[int]) -> int:
        pesos = [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2][-len(numeros):]
        resto = sum(n * p for n, p in zip(numeros, pesos)) % 11
        return 0 if resto < 2 else 11 - resto

    primeiro = dv(digitos[:12])
    return digitos[12] == primeiro and digitos[13] == dv(digitos[:12] + [primeiro])


def linha_de(texto: str, trecho: str) -> int:
    for i, linha in enumerate(texto.splitlines(), 1):
        if trecho in linha:
            return i
    return 1


def carregar_config(raiz: Path) -> tuple[dict, str]:
    caminho = raiz / "config.json"
    try:
        bruto = caminho.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise ErroGeracao(f"{caminho}:1: arquivo não encontrado")
    try:
        config = json.loads(bruto)
    except json.JSONDecodeError as e:
        raise ErroGeracao(f"{caminho}:{e.lineno}: JSON inválido ({e.msg})")

    for chave in CAMPOS_TEXTO:
        valor = config.get(chave)
        if not isinstance(valor, str) or not valor.strip():
            raise ErroGeracao(f"{caminho}:{linha_de(bruto, chave)}: '{chave}' ausente ou vazio")
    if not LACUNA.search(config["cnpj"]) and not cnpj_valido(config["cnpj"]):
        raise ErroGeracao(f"{caminho}:{linha_de(bruto, 'cnpj')}: CNPJ '{config['cnpj']}' inválido")
    for chave in ("email", "emailPrivacidade"):
        email = config[chave]
        if not LACUNA.search(email) and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            raise ErroGeracao(f"{caminho}:{linha_de(bruto, chave)}: e-mail '{email}' inválido")

    produtos = config.get("produtos")
    if not isinstance(produtos, list) or not produtos:
        raise ErroGeracao(f"{caminho}:{linha_de(bruto, 'produtos')}: 'produtos' precisa ter ao menos um item")
    for p in produtos:
        for chave in ("nome", "descricao"):
            if not isinstance(p.get(chave), str) or not p[chave].strip():
                raise ErroGeracao(f"{caminho}:{linha_de(bruto, 'produtos')}: produto sem '{chave}'")
        url = p.get("url", "")
        if url and not url.startswith("https://"):
            raise ErroGeracao(f"{caminho}:{linha_de(bruto, url)}: url do produto precisa começar com https://")
        icone = p.get("icone", "")
        if icone and (not re.fullmatch(r"[a-z0-9-]+\.png", icone) or not (raiz / "modelos" / "apps" / icone).is_file()):
            raise ErroGeracao(f"{caminho}:{linha_de(bruto, icone)}: ícone '{icone}' não está em modelos/apps/")
        ilustracao = p.get("ilustracao", "")
        if ilustracao and (
            not re.fullmatch(r"[a-z0-9-]+\.html", ilustracao)
            or not (raiz / "modelos" / "ilustracoes" / ilustracao).is_file()
        ):
            raise ErroGeracao(
                f"{caminho}:{linha_de(bruto, ilustracao)}: ilustração '{ilustracao}' não está em modelos/ilustracoes/"
            )
        if p.get("tema") and not re.fullmatch(r"[a-z0-9-]+", p["tema"]):
            raise ErroGeracao(f"{caminho}:{linha_de(bruto, p['tema'])}: 'tema' só aceita letras minúsculas, números e hífen")
        destaques = p.get("destaques", [])
        if not isinstance(destaques, list) or not all(isinstance(d, str) and d.strip() for d in destaques):
            raise ErroGeracao(f"{caminho}:{linha_de(bruto, 'destaques')}: 'destaques' precisa ser uma lista de textos")
    for c in config.get("compromissos", []):
        if not all(isinstance(c.get(k), str) and c[k].strip() for k in ("titulo", "texto")):
            raise ErroGeracao(f"{caminho}:{linha_de(bruto, 'compromissos')}: compromisso precisa de 'titulo' e 'texto'")
    return config, bruto


def ler_privacidade(raiz: Path) -> str:
    caminho = raiz / "conteudo" / "privacidade.md"
    try:
        texto = caminho.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise ErroGeracao(f"{caminho}:1: documento não encontrado")
    for i, linha in enumerate(texto.splitlines(), 1):
        if re.search(r"<\s*(script|style|iframe)", linha, re.I):
            raise ErroGeracao(f"{caminho}:{i}: HTML embutido não é permitido")
    return texto


def lacunas_pendentes(raiz: Path, bruto_config: str, privacidade: str) -> list[str]:
    erros = []
    for nome, texto in (("config.json", bruto_config), ("conteudo/privacidade.md", privacidade)):
        for i, linha in enumerate(texto.splitlines(), 1):
            for m in LACUNA.finditer(linha):
                erros.append(f"{raiz / nome}:{i}: lacuna pendente {m.group(0)}")
    return erros


def texto_html(valor: str) -> str:
    """Escapa o texto e destaca as lacunas [PREENCHER ...]."""
    return LACUNA.sub(lambda m: f'<span class="lacuna">{m.group(0)}</span>', html.escape(valor))


ROTULOS = {
    "pt": {
        "lang": "pt-BR",
        "og_locale": "pt_BR",
        "e": "e",
        "por_tras": "A {marca} é a empresa por trás {nomes}.",
        "do": "do {nome}",
        "nossos_apps": "Nossos aplicativos",
        "conhecer": "Conhecer o {nome}",
        "ilustracao": "Ilustração da ideia do {nome}, não é uma captura do app.",
        "compromissos": "O que vale nos nossos apps",
        "quem_faz": "Quem faz",
        "fale": "Fale com a gente",
        "fale_texto": "Para falar com a {marca}, escreva para {email}.",
        "enviar": "Enviar e-mail",
        "empresa": "A empresa",
        "menu_empresa": "Empresa",
        "razao": "Razão social",
        "cnpj": "CNPJ",
        "sede": "Sede",
        "contato": "Contato",
        "aplicativos": "Aplicativos",
        "politica": "Política de Privacidade",
        "politica_url": "/privacidade",
        "site": "Site",
        "inicio": "/",
        "outro_idioma": '<a href="/en" hreflang="en" lang="en">English</a>',
        "pular": "Pular para o conteúdo",
        "secoes": "Seções",
        "rodape": "Rodapé",
        "aviso": AVISO_RASCUNHO,
    },
    "en": {
        "lang": "en",
        "og_locale": "en_US",
        "e": "and",
        "por_tras": "{marca} is the company behind {nomes}.",
        "do": "{nome}",
        "nossos_apps": "Our apps",
        "conhecer": "Learn about {nome}",
        "ilustracao": "Illustration of the idea behind {nome}, not a screenshot of the app.",
        "compromissos": "What holds for all our apps",
        "quem_faz": "Who we are",
        "fale": "Get in touch",
        "fale_texto": "To reach {marca}, write to {email}.",
        "enviar": "Send an email",
        "empresa": "The company",
        "menu_empresa": "Company",
        "razao": "Legal name",
        "cnpj": "CNPJ (Brazilian company registration number)",
        "sede": "Headquarters",
        "contato": "Contact",
        "aplicativos": "Apps",
        "politica": "Privacy Policy (in Portuguese)",
        "politica_url": "/privacidade",
        "site": "Site",
        "inicio": "/en",
        "outro_idioma": '<a href="/" hreflang="pt-BR" lang="pt-BR">Português</a>',
        "pular": "Skip to content",
        "secoes": "Sections",
        "rodape": "Footer",
        "aviso": (
            '<p class="aviso-rascunho">Draft for review: the parts highlighted '
            "in yellow still need to be filled in.</p>\n"
        ),
    },
}


def no_idioma(config: dict, idioma: str) -> dict:
    """Devolve o config com os textos do idioma pedido por cima dos em português."""
    if idioma == "pt":
        return config
    traducao = config.get(idioma, {})
    local = {**config, **{k: v for k, v in traducao.items() if k not in ("produtos", "quemFaz")}}
    traducoes_produtos = {p["nome"]: p for p in traducao.get("produtos", [])}
    local["produtos"] = [{**p, **traducoes_produtos.get(p["nome"], {})} for p in config["produtos"]]
    if "quemFaz" in config:
        local["quemFaz"] = {**config["quemFaz"], **traducao.get("quemFaz", {})}
    return local


def juntar_nomes(nomes: list[str], e: str = "e") -> str:
    return nomes[0] if len(nomes) == 1 else ", ".join(nomes[:-1]) + f" {e} " + nomes[-1]


def ancora(produto: dict) -> str:
    return produto.get("tema") or re.sub(r"[^a-z0-9]+", "-", produto["nome"].lower()).strip("-")


def icone_img(produto: dict, lado: int, alt: str = "") -> str:
    if not produto.get("icone"):
        return ""
    return (
        f'<img src="/assets/apps/{produto["icone"]}" alt="{html.escape(alt, quote=True)}" '
        f'width="{lado}" height="{lado}">'
    )


def abertura_inicio(config: dict, r: dict) -> str:
    nomes = juntar_nomes([r["do"].format(nome=texto_html(p["nome"])) for p in config["produtos"]], r["e"])
    atalhos = "".join(
        f'<a class="atalho" href="#{ancora(p)}">{icone_img(p, 36)}<span>{texto_html(p["nome"])}</span></a>'
        for p in config["produtos"]
    )
    return (
        '<section class="abertura">\n'
        f"<h1>{texto_html(config['descricao'])}</h1>\n"
        f"<p>{r['por_tras'].format(marca=texto_html(config['marca']), nomes=nomes)}</p>\n"
        f'<nav class="atalhos" aria-label="{r["nossos_apps"]}">{atalhos}</nav>\n'
        "</section>\n"
        '<img class="logo-gigante" src="/assets/logo.svg" alt="" width="640" height="640">\n'
    )


def abertura_interna(titulo: str) -> str:
    return f'<section class="abertura interna">\n<h1>{html.escape(titulo)}</h1>\n</section>\n'


def capitulo_produto(raiz: Path, p: dict, r: dict) -> str:
    """Um app = um capítulo de largura total, com a cor do próprio app."""
    nome = texto_html(p["nome"])
    subtitulo = f'<p class="app-subtitulo">{texto_html(p["subtitulo"])}</p>' if p.get("subtitulo") else ""
    destaques = ""
    if p.get("destaques"):
        destaques = '<ul class="app-destaques">' + "".join(f"<li>{texto_html(d)}</li>" for d in p["destaques"]) + "</ul>"
    situacao = f'<p class="app-situacao">{texto_html(p["situacao"])}</p>' if p.get("situacao") else ""
    link = ""
    if p.get("url"):
        link = f'<a class="botao" href="{html.escape(p["url"], quote=True)}">{r["conhecer"].format(nome=nome)}</a>'
    ilustracao = ""
    if p.get("ilustracao"):
        tela = (raiz / "modelos" / "ilustracoes" / p["ilustracao"]).read_text(encoding="utf-8")
        ilustracao = (
            f'<figure class="app-ilustracao">{tela}'
            f"<figcaption>{r['ilustracao'].format(nome=nome)}</figcaption></figure>"
        )
    tema = html.escape(ancora(p), quote=True)
    return (
        f'<section class="app app-{tema}" id="{tema}" aria-labelledby="titulo-{tema}">\n'
        '<div class="envoltorio app-grade">\n'
        '<div class="app-texto">\n'
        f'<div class="app-marca">{icone_img(p, 72)}<div><h3 id="titulo-{tema}">{nome}</h3>{subtitulo}</div></div>\n'
        f'<p class="app-chamada">{texto_html(p["descricao"])}</p>\n'
        f"{destaques}\n"
        f'<div class="app-rodape">{situacao}{link}</div>\n'
        "</div>\n"
        f"{ilustracao}\n"
        "</div>\n"
        "</section>\n"
    )


def secao_compromissos(config: dict, r: dict) -> str:
    itens = config.get("compromissos", [])
    if not itens:
        return ""
    lista = "".join(
        f'<li><h3>{texto_html(c["titulo"])}</h3><p>{texto_html(c["texto"])}</p></li>' for c in itens
    )
    return (
        '<section class="envoltorio compromissos" id="compromissos" aria-labelledby="titulo-compromissos">\n'
        f'<h2 id="titulo-compromissos">{r["compromissos"]}</h2>\n'
        f'<ul class="lista-compromissos">{lista}</ul>\n'
        "</section>\n"
    )


def iniciais(nome: str) -> str:
    partes = [p for p in nome.split() if p[:1].isupper()]
    return (partes[0][0] + partes[-1][0]) if len(partes) > 1 else nome[:2].upper()


def secao_quem_faz(config: dict, r: dict) -> str:
    quem = config.get("quemFaz")
    if not quem:
        return ""
    pessoas = "".join(
        f'<li><span class="monograma" aria-hidden="true">{html.escape(iniciais(p["nome"]))}</span>'
        f'<span class="pessoa"><strong>{texto_html(p["nome"])}</strong>{texto_html(p["papel"])}</span></li>'
        for p in quem.get("pessoas", [])
    )
    return (
        '<section class="envoltorio quem-faz" id="quem-faz" aria-labelledby="titulo-quem-faz">\n'
        f'<h2 id="titulo-quem-faz">{r["quem_faz"]}</h2>\n'
        '<div class="quem-faz-grade">\n'
        f'<p class="quem-faz-texto">{texto_html(quem["texto"])}</p>\n'
        f'<ul class="pessoas">{pessoas}</ul>\n'
        "</div>\n"
        "</section>\n"
    )


def corpo_inicio(raiz: Path, config: dict, r: dict) -> str:
    email = html.escape(config["email"], quote=True)
    link_email = f'<a href="mailto:{email}">{texto_html(config["email"])}</a>'
    capitulos = "".join(capitulo_produto(raiz, p, r) for p in config["produtos"])
    return (
        '<section id="produtos" aria-labelledby="titulo-produtos">\n'
        f'<div class="envoltorio"><h2 id="titulo-produtos" class="titulo-secao">{r["nossos_apps"]}</h2></div>\n'
        f"{capitulos}"
        "</section>\n"
        f"{secao_compromissos(config, r)}"
        f"{secao_quem_faz(config, r)}"
        '<div class="envoltorio secao-empresa">\n'
        '<section class="contato" id="contato" aria-labelledby="titulo-contato">\n'
        f'<h2 id="titulo-contato">{r["fale"]}</h2>\n'
        f'<p>{r["fale_texto"].format(marca=texto_html(config["marca"]), email=link_email)}</p>\n'
        f'<a class="botao botao-roxo" href="mailto:{email}">{r["enviar"]}</a>\n'
        "</section>\n"
        '<section class="empresa" id="empresa" aria-labelledby="titulo-empresa">\n'
        f'<h2 id="titulo-empresa">{r["empresa"]}</h2>\n'
        '<dl class="ficha">\n'
        f"<dt>{r['razao']}</dt><dd>{texto_html(config['razaoSocial'])}</dd>\n"
        f"<dt>{r['cnpj']}</dt><dd>{texto_html(config['cnpj'])}</dd>\n"
        f"<dt>{r['sede']}</dt><dd>{texto_html(config['endereco'])}</dd>\n"
        f"<dt>{r['contato']}</dt><dd>{link_email}</dd>\n"
        "</dl>\n"
        "</section>\n"
        "</div>\n"
    )


def corpo_privacidade(config: dict, texto: str) -> str:
    trocas = {
        "RAZAO_SOCIAL": config["razaoSocial"],
        "CNPJ": config["cnpj"],
        "ENDERECO": config["endereco"],
        "EMAIL": config["email"],
        "EMAIL_PRIVACIDADE": config["emailPrivacidade"],
        "ENCARREGADO": config["encarregado"],
        "DOMINIO": config["dominio"],
    }
    # Escapa os valores do config para o Markdown não interpretá-los como HTML.
    texto = re.sub(r"\{\{(\w+)\}\}", lambda m: html.escape(trocas.get(m.group(1), m.group(0))), texto)
    # O título (# ...) vai para a faixa roxa; o corpo começa depois dele.
    texto = re.sub(r"\A\s*#\s+.+\n", "", texto)
    corpo = markdown.markdown(texto)
    corpo = LACUNA.sub(lambda m: f'<span class="lacuna">{m.group(0)}</span>', corpo)
    return f'<article class="texto-legal">\n{corpo}\n</article>\n'


def meta_social(config: dict, titulo: str, descricao: str, rota: str | None, r: dict) -> str:
    """Endereço canônico, versões em outro idioma e Open Graph, para a prévia ao compartilhar o link."""
    if rota is None:
        return ""
    base = f"https://{config['dominio']}"
    url = html.escape(base + rota, quote=True)
    idiomas = ""
    if rota in ("/", "/en"):
        idiomas = (
            f'<link rel="alternate" hreflang="pt-BR" href="{base}/">\n'
            f'<link rel="alternate" hreflang="en" href="{base}/en">\n'
            f'<link rel="alternate" hreflang="x-default" href="{base}/">\n'
        )
    return (
        f'<link rel="canonical" href="{url}">\n'
        f"{idiomas}"
        '<meta property="og:type" content="website">\n'
        f'<meta property="og:site_name" content="{html.escape(config["marca"], quote=True)}">\n'
        f'<meta property="og:title" content="{html.escape(titulo, quote=True)}">\n'
        f'<meta property="og:description" content="{descricao}">\n'
        f'<meta property="og:url" content="{url}">\n'
        f'<meta property="og:locale" content="{r["og_locale"]}">\n'
        f'<meta property="og:image" content="https://{html.escape(config["dominio"], quote=True)}/assets/compartilhar.png">\n'
        '<meta property="og:image:width" content="1200">\n'
        '<meta property="og:image:height" content="630">\n'
        f'<meta property="og:image:alt" content="{html.escape(config["marca"], quote=True)}: {descricao}">\n'
        '<meta name="twitter:card" content="summary_large_image">\n'
    )


def dados_estruturados(config: dict) -> str:
    """Ficha da empresa no formato schema.org, para o Google. É dado, não script: a CSP não o executa."""
    base = f"https://{config['dominio']}"
    org = {
        "@context": "https://schema.org",
        "@type": "Organization",
        "name": config["marca"],
        "legalName": config["razaoSocial"],
        "taxID": config["cnpj"],
        "url": base + "/",
        "logo": base + "/assets/icone-512.png",
        "email": config["email"],
        "brand": [{"@type": "Brand", "name": p["nome"]} for p in config["produtos"]],
    }
    m = re.fullmatch(r"\s*([^/\[\]]+?)\s*/\s*([A-Z]{2})\s*", config["endereco"])
    if m:
        org["address"] = {
            "@type": "PostalAddress",
            "addressLocality": m.group(1),
            "addressRegion": m.group(2),
            "addressCountry": "BR",
        }
    texto = json.dumps(org, ensure_ascii=False, indent=1).replace("<", "\\u003c")
    return f'<script type="application/ld+json">\n{texto}\n</script>\n'


def manifesto(config: dict) -> str:
    return json.dumps(
        {
            "name": config["marca"],
            "short_name": config["marca"],
            "start_url": "/",
            "display": "browser",
            "background_color": "#1b0b3b",
            "theme_color": "#1b0b3b",
            "icons": [
                {"src": "/assets/icone-192.png", "sizes": "192x192", "type": "image/png"},
                {"src": "/assets/icone-512.png", "sizes": "512x512", "type": "image/png"},
            ],
        },
        ensure_ascii=False,
        indent=2,
    )


def mapa_do_site(config: dict, rotas: list[str]) -> str:
    urls = "".join(f"  <url><loc>https://{config['dominio']}{rota}</loc></url>\n" for rota in rotas)
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f"{urls}</urlset>\n"
    )


def montar(modelo: str, config: dict, pagina: dict, rascunho: bool) -> str:
    r = ROTULOS[pagina.get("idioma", "pt")]
    descricao = html.escape(LACUNA.sub("", pagina["descricao"]).strip(), quote=True)
    valores = {
        "LANG": r["lang"],
        "INICIO": r["inicio"],
        "R_APLICATIVOS": r["aplicativos"],
        "R_CONTATO": r["contato"],
        "R_EMPRESA": r["menu_empresa"],
        "R_POLITICA": r["politica"],
        "R_POLITICA_URL": r["politica_url"],
        "R_SITE": r["site"],
        "R_OUTRO_IDIOMA": r["outro_idioma"],
        "R_PULAR": r["pular"],
        "R_SECOES": r["secoes"],
        "R_RODAPE": r["rodape"],
        "TITULO": html.escape(pagina["titulo"]),
        "ABERTURA": pagina["abertura"],
        "DESCRICAO": descricao,
        "META_SOCIAL": meta_social(config, pagina["titulo"], descricao, pagina["rota"], r),
        "DADOS_ESTRUTURADOS": dados_estruturados(config) if pagina["rota"] == "/" else "",
        "ANO": str(date.today().year),
        "EMAIL_PRIVACIDADE": html.escape(config["emailPrivacidade"], quote=True),
        "EXTRA_HEAD": META_NOINDEX if rascunho else "",
        "MARCA": texto_html(config["marca"]),
        "AVISO": r["aviso"] if rascunho else "",
        "CORPO": pagina["corpo"],
        "CLASSE": pagina.get("classe", "interna"),
        "RAZAO_SOCIAL": texto_html(config["razaoSocial"]),
        "CNPJ": texto_html(config["cnpj"]),
        "ENDERECO": texto_html(config["endereco"]),
        "EMAIL": html.escape(config["email"], quote=True),
    }
    # Uma passada só: o texto de um campo nunca é lido como outro {{CAMPO}}.
    return re.sub(r"\{\{(\w+)\}\}", lambda m: valores[m.group(1)], modelo)


def validar_html(nome: str, conteudo: str) -> None:
    """A CSP do site (modelos/staticwebapp.config.json) bloqueia script e estilo embutidos.

    A única exceção é o bloco de dados `application/ld+json`, que o navegador não executa."""
    sem_dados = re.sub(r'<script type="application/ld\+json">.*?</script>', "", conteudo, flags=re.S)
    if re.search(r"<script|<style|\sstyle=|\son\w+=", sem_dados, re.I):
        raise ErroGeracao(f"{nome}:1: script ou estilo embutido (a CSP bloqueia)")


def gerar(raiz: Path, producao: bool) -> Path:
    config, bruto = carregar_config(raiz)
    privacidade = ler_privacidade(raiz)
    pendentes = lacunas_pendentes(raiz, bruto, privacidade)
    if producao and pendentes:
        raise ErroGeracao("\n".join(pendentes))
    rascunho = bool(pendentes)

    modelos = raiz / "modelos"
    modelo = (modelos / "pagina.html").read_text(encoding="utf-8")
    marca = config["marca"]
    en = no_idioma(config, "en")
    paginas = {
        "index.html": {
            "rota": "/",
            "titulo": f"{marca}: {LACUNA.sub('', config['descricao']).strip()}",
            "descricao": config["descricao"],
            "abertura": abertura_inicio(config, ROTULOS["pt"]),
            "classe": "inicio",
            "corpo": corpo_inicio(raiz, config, ROTULOS["pt"]),
        },
        "en/index.html": {
            "rota": "/en",
            "idioma": "en",
            "titulo": f"{marca}: {LACUNA.sub('', en['descricao']).strip()}",
            "descricao": en["descricao"],
            "abertura": abertura_inicio(en, ROTULOS["en"]),
            "classe": "inicio",
            "corpo": corpo_inicio(raiz, en, ROTULOS["en"]),
        },
        "privacidade/index.html": {
            "rota": "/privacidade",
            "titulo": f"Política de Privacidade | {marca}",
            "descricao": f"Como a {marca} trata dados pessoais no site {config['dominio']}.",
            "abertura": abertura_interna("Política de Privacidade"),
            "corpo": corpo_privacidade(config, privacidade),
        },
        "404.html": {
            "rota": None,
            "titulo": f"Página não encontrada | {marca}",
            "descricao": config["descricao"],
            "abertura": abertura_interna("Página não encontrada"),
            "corpo": '<p>Este endereço não existe no site. <a href="/">Ir para o início</a>.</p>\n',
        },
    }

    saida = raiz / "public"
    if saida.exists():
        shutil.rmtree(saida)
    (saida / "assets").mkdir(parents=True)
    for nome, pagina in paginas.items():
        conteudo = montar(modelo, config, pagina, rascunho)
        validar_html(nome, conteudo)
        destino = saida / nome
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(conteudo, encoding="utf-8")
    shutil.copy(modelos / "estilo.css", saida / "assets" / "estilo.css")
    shutil.copy(modelos / "logo.svg", saida / "assets" / "logo.svg")
    shutil.copy(modelos / "fontes" / "bricolage-grotesque.woff2", saida / "assets" / "bricolage-grotesque.woff2")
    shutil.copytree(modelos / "apps", saida / "assets" / "apps")
    for imagem in (modelos / "imagens").iterdir():
        destino = saida / ("favicon.ico" if imagem.name == "favicon.ico" else f"assets/{imagem.name}")
        shutil.copy(imagem, destino)
    shutil.copy(modelos / "staticwebapp.config.json", saida / "staticwebapp.config.json")
    (saida / "site.webmanifest").write_text(manifesto(config), encoding="utf-8")
    rotas = [p["rota"] for p in paginas.values() if p["rota"]]
    (saida / "sitemap.xml").write_text(mapa_do_site(config, rotas), encoding="utf-8")
    (saida / "robots.txt").write_text(
        f"User-agent: *\nAllow: /\n\nSitemap: https://{config['dominio']}/sitemap.xml\n", encoding="utf-8"
    )
    return saida


def main(argv: list[str] | None = None, raiz: Path = RAIZ) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--producao", action="store_true", help="recusa lacunas [PREENCHER] pendentes")
    args = parser.parse_args(argv)
    try:
        saida = gerar(raiz, args.producao)
    except ErroGeracao as e:
        print(e, file=sys.stderr)
        return 1
    print(f"Site gerado em {saida}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
