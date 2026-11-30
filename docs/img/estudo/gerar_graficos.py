"""Gera os gráficos de docs/estudo-do-problema.md (SVG estático, fundo claro próprio)."""
import sys
from pathlib import Path

OUT = Path(sys.argv[1])
OUT.mkdir(parents=True, exist_ok=True)
INK, INK2, GRID, BASE, BLUE, BLUE_L, GRAY = "#191919", "#666666", "#e7e7e7", "#c2c2c2", "#257de0", "#9dc8f7", "#c2c2c2"
FONT = "font-family=\"-apple-system,'Segoe UI',Helvetica,Arial,sans-serif\""
W = 720


def frame(h, title, subtitle, body, source):
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {h}" width="{W}" height="{h}" role="img" aria-label="{title}. {subtitle}">
  <rect width="{W}" height="{h}" rx="10" fill="#ffffff" stroke="{GRID}"/>
  <text x="28" y="38" {FONT} font-size="17" font-weight="600" fill="{INK}">{title}</text>
  <text x="28" y="60" {FONT} font-size="13" fill="{INK2}">{subtitle}</text>
{body}
  <text x="28" y="{h - 18}" {FONT} font-size="11" fill="{INK2}">{source}</text>
</svg>
'''


def bar(x, y, w, h, fill):
    """Barra horizontal: base reta à esquerda, ponta arredondada (4px) à direita."""
    r = min(4, w / 2)
    return f'<path d="M{x},{y} h{w - r:.1f} a{r},{r} 0 0 1 {r},{r} v{h - 2 * r} a{r},{r} 0 0 1 -{r},{r} h-{w - r:.1f} z" fill="{fill}"/>'


def hbars(rows, vmax, fmt, top=88, x0=250, x1=620, gap=44, thick=22):
    """rows: (rótulo, valor, cor). Valor na ponta da barra, em tinta de texto."""
    out = []
    for i, (label, value, fill) in enumerate(rows):
        y = top + i * gap
        w = max(2, (x1 - x0) * value / vmax)
        out.append(f'  <text x="{x0 - 12}" y="{y + thick / 2 + 5}" {FONT} font-size="13" fill="{INK}" text-anchor="end">{label}</text>')
        out.append("  " + bar(x0, y, w, thick, fill))
        out.append(f'  <text x="{x0 + w + 8:.1f}" y="{y + thick / 2 + 5}" {FONT} font-size="13" font-weight="600" fill="{INK}">{fmt(value)}</text>')
    yb = top + len(rows) * gap - (gap - thick) + 6
    out.append(f'  <line x1="{x0}" y1="{top - 8}" x2="{x0}" y2="{yb}" stroke="{BASE}"/>')
    return "\n".join(out), yb


pct = lambda v: f"{v:g}%".replace(".", ",")

# 1. capacidade instalada: um todo em duas partes
x0, x1, y, h = 28, 692, 92, 44
used = (x1 - x0 - 2) * 0.70
body = f'''  <rect x="{x0}" y="{y}" width="{used:.1f}" height="{h}" rx="4" fill="{GRAY}"/>
  <rect x="{x0 + used + 2:.1f}" y="{y}" width="{x1 - x0 - used - 2:.1f}" height="{h}" rx="4" fill="{BLUE}"/>
  <text x="{x0 + 14}" y="{y + 28}" {FONT} font-size="15" font-weight="600" fill="{INK}">70% em uso</text>
  <text x="{x0 + used + 16:.1f}" y="{y + 28}" {FONT} font-size="15" font-weight="600" fill="#ffffff">30% parada</text>'''
(OUT / "capacidade-instalada.svg").write_text(frame(190, "Quase um terço da capacidade industrial está parada", "Utilização da capacidade instalada da indústria brasileira, outubro de 2026", body, "Fonte: Sondagem Industrial, CNI (divulgada em 24/11/2026)."), encoding="utf-8")

# 2. importações: período anterior (calculado) x últimos 12 meses
body, yb = hbars([("12 meses até ago/2025", 26.4, BLUE_L), ("12 meses até ago/2026", 98, BLUE)], 110, lambda v: f"US$ {v:g} mi".replace(".", ","))
(OUT / "importacao-impressoras-3d.svg").write_text(frame(yb + 52, "A importação de impressoras 3D mais que triplicou em um ano", "Máquinas de fabricação aditiva por depósito de plástico ou borracha (NCM 8485.20.00)", body, "Fonte: MDIC/Comex Stat, análise da WM Trading. O valor do período anterior foi calculado a partir da alta de 271,3%."), encoding="utf-8")

# 3. adoção por porte
body, yb = hbars([("Todas (10 ou mais pessoas)", 4, BLUE), ("50 a 249 pessoas", 8, BLUE), ("250 ou mais pessoas", 10, BLUE)], 14, pct)
(OUT / "adocao-por-porte.svg").write_text(frame(yb + 52, "Poucas empresas têm acesso à impressão 3D", "Empresas brasileiras que realizaram impressão 3D, por porte", body, "Fonte: TIC Empresas 2025, Cetic.br. A pesquisa não cobre empresas com menos de dez pessoas."), encoding="utf-8")

# 4. para que usam
body, yb = hbars([("Itens para uso interno", 81, BLUE), ("Protótipos ou modelos", 70, BLUE), ("Peças para venda", 21, BLUE)], 100, pct)
(OUT / "finalidade-de-uso.svg").write_text(frame(yb + 52, "Quem tem a máquina imprime sobretudo para si", "Finalidade entre as empresas que usam impressão 3D (respostas múltiplas)", body, "Fonte: TIC Empresas 2025, Cetic.br."), encoding="utf-8")

# 5. mercado: estimativa x projeção
body, yb = hbars([("2025 (estimativa)", 730, BLUE), ("2034 (projeção)", 3030, BLUE_L)], 3600, lambda v: f"US$ {v / 1000:.2f} bi".replace(".", ",") if v >= 1000 else f"US$ {v:g} mi")
(OUT / "mercado-brasil.svg").write_text(frame(yb + 52, "O mercado brasileiro de impressão 3D deve quadruplicar", "Tamanho do mercado no Brasil, em dólares", body, "Fonte: IMARC Group. Estimativa de consultoria; ler como ordem de grandeza."), encoding="utf-8")
print(sorted(p.name for p in OUT.glob("*.svg")))
