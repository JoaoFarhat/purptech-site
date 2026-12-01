# Site da PurpTech

Site institucional de **purptech.com.br**: quem é a empresa, os produtos (SoftSpend e Safeel), contato, Política de Privacidade e razão social, CNPJ e endereço no rodapé. É o site público que a Apple pede para inscrever a empresa no Apple Developer Program como organização.

O site é estático: `gerar.py` lê `config.json` e `conteudo/privacidade.md` e escreve as páginas em `public/`. Mesmo padrão do site do Safeel.

## Como gerar

```bash
pip install -r requirements.txt
python gerar.py              # rascunho: lacunas em amarelo, aviso no topo, noindex
python gerar.py --producao   # recusa qualquer [PREENCHER] pendente e lista todos
python -m pytest tests
```

Para ver no navegador: `python -m http.server 8000 --directory public` e abrir http://localhost:8000.

## O que editar

| O quê | Onde |
| --- | --- |
| Razão social, CNPJ, cidade da sede, e-mails, encarregado de dados, descrição | `config.json` |
| Produtos (nome, descrição, situação, link, ícone) | `config.json`, lista `produtos`; os ícones (PNG 240 × 240) ficam em `modelos/apps/` |
| Política de Privacidade | `conteudo/privacidade.md` (`{{RAZAO_SOCIAL}}`, `{{CNPJ}}`, `{{ENDERECO}}`, `{{EMAIL}}`, `{{EMAIL_PRIVACIDADE}}`, `{{ENCARREGADO}}`, `{{DOMINIO}}` vêm do `config.json`) |
| Cores e layout | `modelos/estilo.css`, `modelos/pagina.html` |
| Fonte (Bricolage Grotesque, licença OFL) | `modelos/fontes/` |
| Seção "Quem faz" | `config.json`, campo `quemFaz` (texto e pessoas) |
| Versão em inglês (`/en`) | `config.json`, bloco `en`: o que estiver lá substitui o texto em português; o que faltar fica em português. Os rótulos fixos (menu, títulos) ficam em `ROTULOS`, no `gerar.py` |
| Seção "O que vale nos nossos apps" | `config.json`, lista `compromissos` (só o que vale para todos os apps) |
| Imagem de compartilhamento e ícones | `modelos/imagens/`, gerados por `python ferramentas/gerar_imagens.py` (precisa do Microsoft Edge) a partir de `ferramentas/imagens/*.html` |

O gerador também escreve `sitemap.xml`, `robots.txt`, `site.webmanifest` e a ficha da empresa em JSON-LD (schema.org) na página inicial, tudo a partir do `config.json`.

Tudo que ainda falta decidir está escrito como `[PREENCHER: ...]`. O gerador confere os dígitos do CNPJ e recusa link de produto sem `https://`.

## Publicação (GitHub Pages)

A cada push na `main`, `.github/workflows/site.yml` roda os testes, gera com `--producao` e publica a pasta `public/` no GitHub Pages (Settings > Pages, origem **GitHub Actions**). Se ainda houver lacuna, o fluxo falha e nada é publicado. Em PR, só testa e gera o rascunho.

Domínio: `purptech.com.br`, configurado em Settings > Pages > Custom domain, com HTTPS obrigatório. DNS no Registro.br:

| Tipo | Nome | Valor |
| --- | --- | --- |
| A | (vazio) | 185.199.108.153, 185.199.109.153, 185.199.110.153, 185.199.111.153 |
| CNAME | www | joaofarhat.github.io |

O Pages não lê `staticwebapp.config.json` (cabeçalhos de segurança e CSP do Azure); o arquivo fica para o caso de voltar ao Azure Static Web Apps.
