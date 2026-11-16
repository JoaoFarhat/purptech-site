"""Gera as imagens fixas do site a partir de ferramentas/imagens/*.html.

Uso (Windows, com o Microsoft Edge instalado):
    python ferramentas/gerar_imagens.py

Escreve em modelos/imagens/:
    compartilhar.png      1200 x 630, prévia do link (WhatsApp, LinkedIn)
    apple-touch-icon.png  180 x 180, ícone da tela inicial do iPhone
    icone-192.png         192 x 192, manifesto
    icone-512.png         512 x 512, manifesto
    favicon.ico           16, 32 e 48 px, para navegadores sem favicon SVG

Só precisa rodar de novo quando a logo, os ícones dos apps ou o título mudarem.
"""

import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from PIL import Image

RAIZ = Path(__file__).resolve().parent.parent
FONTES = RAIZ / "ferramentas" / "imagens"
SAIDA = RAIZ / "modelos" / "imagens"
EDGE = [
    Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
    Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
]


def edge() -> Path:
    for caminho in EDGE:
        if caminho.is_file():
            return caminho
    sys.exit("Microsoft Edge não encontrado.")


def capturar(html: Path, largura: int, altura: int, destino: Path) -> None:
    destino.unlink(missing_ok=True)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as perfil:
        subprocess.run(
            [
                str(edge()),
                "--headless=new",
                "--disable-gpu",
                "--hide-scrollbars",
                "--force-device-scale-factor=1",
                f"--user-data-dir={perfil}",
                f"--window-size={largura},{altura}",
                "--virtual-time-budget=2000",
                f"--screenshot={destino}",
                html.as_uri(),
            ],
            check=True,
            capture_output=True,
        )
        # No Windows o msedge.exe devolve o controle antes de gravar a captura.
        for _ in range(60):
            if destino.is_file() and destino.stat().st_size > 0:
                break
            time.sleep(0.25)
        else:
            sys.exit(f"{destino.name}: o Edge não gravou a captura")
        time.sleep(0.5)
    with Image.open(destino) as imagem:
        if imagem.size != (largura, altura):
            sys.exit(f"{destino.name}: saiu {imagem.size}, esperado {(largura, altura)}")


def main() -> None:
    SAIDA.mkdir(parents=True, exist_ok=True)
    capturar(FONTES / "compartilhar.html", 1200, 630, SAIDA / "compartilhar.png")

    with tempfile.TemporaryDirectory() as tmp:
        grande = Path(tmp) / "icone.png"
        capturar(FONTES / "icone.html", 512, 512, grande)
        with Image.open(grande) as base:
            base = base.convert("RGB")
            shutil.copy(grande, SAIDA / "icone-512.png")
            base.resize((192, 192), Image.LANCZOS).save(SAIDA / "icone-192.png", optimize=True)
            base.resize((180, 180), Image.LANCZOS).save(SAIDA / "apple-touch-icon.png", optimize=True)
            base.save(SAIDA / "favicon.ico", sizes=[(16, 16), (32, 32), (48, 48)])

    for arquivo in sorted(SAIDA.iterdir()):
        print(f"{arquivo.relative_to(RAIZ)}  {arquivo.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
