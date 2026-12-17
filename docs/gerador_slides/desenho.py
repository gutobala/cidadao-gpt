"""Funções de desenho sobre o python-pptx para a apresentação de 19/12.

Cores com significado (as mesmas do documento de estudo):
laranja = roda no GPT; verde = roda no nosso computador; vermelho = gargalo; cinza = desligado.
Cores dos gráficos: validadas com o validate_palette.js da skill dataviz.
"""
from __future__ import annotations

import io
import re

from lxml import etree
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_LABEL_POSITION, XL_LEGEND_POSITION, XL_TICK_MARK
from pptx.enum.dml import MSO_LINE_DASH_STYLE
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE, PP_PLACEHOLDER
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Emu, Inches, Pt


def rgb(h: str) -> RGBColor:
    return RGBColor.from_string(h)


# ------------------------------------------------------------------ cores
TIT = rgb("2587AC")       # cor dos títulos do modelo (accent2 a 75%)
DK2 = rgb("2E5369")       # azul-petróleo do modelo
TXT = rgb("404040")       # texto do corpo (tx1 a 75%)
SUAVE = rgb("5F6B73")     # texto secundário
BRANCO = rgb("FFFFFF")
LINHA = rgb("C5D5DE")     # borda dos cartões
FUNDO_Q = rgb("F2F6F8")   # fundo de citação/pergunta
AZUL_T = rgb("E4EEF8")    # fundo de destaque
LARANJA, LARANJA_T, LARANJA_D = rgb("F47230"), rgb("FEEDE4"), rgb("A8470F")
VERDE, VERDE_T, VERDE_D = rgb("008A17"), rgb("E2F3E5"), rgb("006312")
VERM, VERM_T, VERM_D = rgb("EC4647"), rgb("FDE8E8"), rgb("B42324")
CINZA, CINZA_T, CINZA_D = rgb("9AA5AD"), rgb("EEF1F3"), rgb("6B767E")
AMBAR_T, AMBAR_D = rgb("FFF4DC"), rgb("8A5A00")
# gráficos
AZUL, AMAR, VIOL = rgb("257DE0"), rgb("F2A600"), rgb("6A4CE2")
EST1, EST2, EST3 = rgb("0F4A96"), rgb("338CED"), rgb("84B9F3")
AZUL_CL, AQUA = rgb("A9CBF5"), rgb("00B894")
EIXO = rgb("BFC8CE")

X0, W = 2.83, 9.75          # área útil (à direita da faixa do modelo)
X1 = X0 + W


# ------------------------------------------------------------------ texto
def _trechos(texto: str):
    """'a **b** c' -> [('a ', False), ('b', True), (' c', False)]"""
    for parte in re.split(r"(\*\*.+?\*\*)", texto):
        if not parte:
            continue
        if parte.startswith("**") and parte.endswith("**"):
            yield parte[2:-2], True
        else:
            yield parte, False


def _marcador(p, tipo: str, recuo: float, cor: RGBColor | None):
    pPr = p._p.get_or_add_pPr()
    pPr.set("marL", str(int(Inches(recuo))))
    pPr.set("indent", str(-int(Inches(recuo))))
    for tag in ("a:buClr", "a:buSzPct", "a:buFont", "a:buNone", "a:buChar", "a:buAutoNum"):
        for el in pPr.findall(qn(tag)):
            pPr.remove(el)
    if cor is not None:
        bc = etree.SubElement(pPr, qn("a:buClr"))
        etree.SubElement(bc, qn("a:srgbClr")).set("val", str(cor))
    if tipo == "num":
        etree.SubElement(pPr, qn("a:buFont")).set("typeface", "+mj-lt")
        an = etree.SubElement(pPr, qn("a:buAutoNum"))
        an.set("type", "arabicPeriod")
    else:
        etree.SubElement(pPr, qn("a:buFont")).set("typeface", "Arial")
        etree.SubElement(pPr, qn("a:buChar")).set("char", "•")


def escrever(tf, paras, size=14, color=TXT, bold=False, italic=False, align=None,
             space_after=4, space_before=0, line=None, bcolor=None):
    """Escreve parágrafos num text_frame. Cada item é texto ('**negrito**' vira negrito) ou dict com
    t, size, color, bold, italic, align, bullet ('•' ou 'num'), recuo, space_after, space_before, bcolor."""
    if isinstance(paras, (str, dict)):
        paras = [paras]
    tf.clear()
    for i, spec in enumerate(paras):
        if isinstance(spec, str):
            spec = {"t": spec}
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.space_after = Pt(spec.get("space_after", space_after))
        p.space_before = Pt(spec.get("space_before", space_before))
        if spec.get("line", line):
            p.line_spacing = spec.get("line", line)
        # sem alinhamento explícito, à esquerda: as formas do python-pptx nascem com o 1º parágrafo centralizado
        p.alignment = spec.get("align", align) or PP_ALIGN.LEFT
        for txt, neg in _trechos(spec["t"]):
            r = p.add_run()
            r.text = txt
            f = r.font
            f.size = Pt(spec.get("size", size))
            f.bold = True if neg else spec.get("bold", bold)
            f.italic = spec.get("italic", italic)
            cor = spec.get("color", color)
            if neg and spec.get("bcolor", bcolor) is not None:
                cor = spec.get("bcolor", bcolor)
            if cor is not None:
                f.color.rgb = cor
        if spec.get("bullet"):
            _marcador(p, spec["bullet"], spec.get("recuo", 0.2), spec.get("bucor"))
    return tf


def _quadro(tf, margem, anchor, wrap=True):
    l, t, r, b = margem
    tf.margin_left, tf.margin_top, tf.margin_right, tf.margin_bottom = Inches(l), Inches(t), Inches(r), Inches(b)
    tf.word_wrap = wrap
    tf.auto_size = MSO_AUTO_SIZE.NONE
    tf.vertical_anchor = anchor


def texto(slide, x, y, w, h, paras, margem=(0.02, 0.02, 0.02, 0.02), anchor=MSO_ANCHOR.TOP, nome=None, **kw):
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    _quadro(tb.text_frame, margem, anchor)
    escrever(tb.text_frame, paras, **kw)
    if nome:
        tb.name = nome
    return tb


# ------------------------------------------------------------------ formas
def _sem_sombra(sh):
    sh.shadow.inherit = False


def cartao(slide, x, y, w, h, paras=None, fill=BRANCO, line=LINHA, lw=1.0, raio=0.10, pad=0.14,
           anchor=MSO_ANCHOR.TOP, tracejado=False, forma=MSO_SHAPE.ROUNDED_RECTANGLE, nome=None, **kw):
    sh = slide.shapes.add_shape(forma, Inches(x), Inches(y), Inches(w), Inches(h))
    if forma == MSO_SHAPE.ROUNDED_RECTANGLE:
        sh.adjustments[0] = min(0.5, raio / min(w, h))
    if fill is None:
        sh.fill.background()
    else:
        sh.fill.solid()
        sh.fill.fore_color.rgb = fill
    if line is None:
        sh.line.fill.background()
    else:
        sh.line.color.rgb = line
        sh.line.width = Pt(lw)
        if tracejado:
            sh.line.dash_style = MSO_LINE_DASH_STYLE.DASH
    _sem_sombra(sh)
    p = pad if isinstance(pad, tuple) else (pad, pad * 0.8, pad, pad * 0.8)
    _quadro(sh.text_frame, p, anchor)
    if paras is not None:
        escrever(sh.text_frame, paras, **kw)
    else:
        escrever(sh.text_frame, [{"t": "", "size": 8}])
    if nome:
        sh.name = nome
    return sh


def pilula(slide, x, y, w, h, t, fill=DK2, color=BRANCO, size=11, bold=True, line=None, align=PP_ALIGN.CENTER):
    return cartao(slide, x, y, w, h, [{"t": t, "bold": bold, "align": align}], fill=fill, line=line, raio=h / 2,
                  pad=(0.06, 0.0, 0.06, 0.0), anchor=MSO_ANCHOR.MIDDLE, size=size, color=color, space_after=0)


def circulo(slide, x, y, d, t, fill=DK2, color=BRANCO, size=12):
    sh = slide.shapes.add_shape(MSO_SHAPE.OVAL, Inches(x), Inches(y), Inches(d), Inches(d))
    sh.fill.solid()
    sh.fill.fore_color.rgb = fill
    sh.line.fill.background()
    _sem_sombra(sh)
    _quadro(sh.text_frame, (0, 0, 0, 0), MSO_ANCHOR.MIDDLE)
    escrever(sh.text_frame, [{"t": t, "bold": True, "align": PP_ALIGN.CENTER}], size=size, color=color, space_after=0)
    return sh


def seta(slide, x1, y1, x2, y2, cor=CINZA_D, larg=1.5, tracejada=False, ponta=True, ponta_inicio=False):
    c = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x1), Inches(y1), Inches(x2), Inches(y2))
    c.line.color.rgb = cor
    c.line.width = Pt(larg)
    if tracejada:
        c.line.dash_style = MSO_LINE_DASH_STYLE.DASH
    ln = c.line._get_or_add_ln()
    if ponta_inicio:
        e = etree.SubElement(ln, qn("a:headEnd"))
        e.set("type", "triangle"), e.set("w", "med"), e.set("len", "med")
    if ponta:
        e = etree.SubElement(ln, qn("a:tailEnd"))
        e.set("type", "triangle"), e.set("w", "med"), e.set("len", "med")
    return c


def quadrado(slide, x, y, lado, cor):
    sh = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(y), Inches(lado), Inches(lado))
    sh.adjustments[0] = 0.2
    sh.fill.solid()
    sh.fill.fore_color.rgb = cor
    sh.line.fill.background()
    _sem_sombra(sh)
    return sh


def descrever(forma, descr: str):
    """Texto alternativo (leitores de tela)."""
    el = forma._element
    cnv = el.find(".//" + qn("p:cNvPr"))
    cnv.set("descr", descr)


# ------------------------------------------------------------------ tabela
def tabela(slide, x, y, w, larguras, linhas, cab=None, size=11, cab_size=11, alt=True, altura_linha=0.3,
           pad=0.05, cores_linha=None, negrito_col0=False):
    n_lin = len(linhas) + (1 if cab else 0)
    n_col = len(larguras)
    gf = slide.shapes.add_table(n_lin, n_col, Inches(x), Inches(y), Inches(w), Inches(altura_linha * n_lin))
    tb = gf.table
    tb.first_row = bool(cab)
    tb.horz_banding = False
    for j, lw in enumerate(larguras):
        tb.columns[j].width = Inches(lw)
    for i in range(n_lin):
        tb.rows[i].height = Inches(altura_linha)
    todas = ([cab] if cab else []) + linhas
    for i, lin in enumerate(todas):
        e_cab = bool(cab) and i == 0
        for j, val in enumerate(lin):
            c = tb.cell(i, j)
            c.margin_left = c.margin_right = Inches(pad)
            c.margin_top = c.margin_bottom = Inches(0.03)
            c.vertical_anchor = MSO_ANCHOR.MIDDLE
            c.fill.solid()
            if e_cab:
                c.fill.fore_color.rgb = DK2
            elif cores_linha and cores_linha.get(i - (1 if cab else 0)) is not None:
                c.fill.fore_color.rgb = cores_linha[i - (1 if cab else 0)]
            else:
                k = i - (1 if cab else 0)
                c.fill.fore_color.rgb = rgb("F3F7F9") if (alt and k % 2 == 1) else BRANCO
            spec = val if isinstance(val, dict) else {"t": str(val)}
            spec = dict(spec)
            if e_cab:
                spec.setdefault("color", BRANCO)
                spec.setdefault("bold", True)
                spec.setdefault("size", cab_size)
            elif negrito_col0 and j == 0:
                spec.setdefault("bold", True)
            escrever(c.text_frame, [spec], size=size, space_after=0)
            c.text_frame.word_wrap = True
    return gf


# ------------------------------------------------------------------ gráficos
def _eixos(ch, size, cat_visivel=True):
    ch.font.size = Pt(size)
    ch.font.color.rgb = TXT
    va = ch.value_axis
    va.visible = False
    va.has_major_gridlines = False
    va.has_minor_gridlines = False
    ca = ch.category_axis
    ca.has_major_gridlines = False
    ca.major_tick_mark = XL_TICK_MARK.NONE
    ca.minor_tick_mark = XL_TICK_MARK.NONE
    ca.format.line.color.rgb = EIXO
    ca.tick_labels.font.size = Pt(size)
    ca.tick_labels.font.color.rgb = TXT
    ca.visible = cat_visivel
    return va, ca


def grafico(slide, tipo, x, y, w, h, categorias, series, cores, formato="0%", maximo=None, size=12,
            legenda=None, rotulos="fora", gap=60, overlap=None, inverter=False, cor_rotulo=None, descr=None,
            cores_pontos=None):
    """series: lista de (nome, valores). cores: uma por série. cores_pontos: {(serie, ponto): cor}."""
    dados = CategoryChartData(number_format=formato)
    dados.categories = categorias
    for nome, vals in series:
        dados.add_series(nome, vals)
    gf = slide.shapes.add_chart(tipo, Inches(x), Inches(y), Inches(w), Inches(h), dados)
    ch = gf.chart
    ch.has_title = False  # com uma série só, o PowerPoint põe o nome dela como título
    va, ca = _eixos(ch, size)
    va.minimum_scale = 0
    if maximo is not None:
        va.maximum_scale = maximo
    if inverter:
        ca.reverse_order = True
    plot = ch.plots[0]
    plot.gap_width = gap
    if overlap is not None:
        plot.overlap = overlap
    plot.vary_by_categories = False
    for k, s in enumerate(plot.series):
        s.format.fill.solid()
        s.format.fill.fore_color.rgb = cores[k]
        s.format.line.fill.background()
        s.invert_if_negative = False
    if cores_pontos:
        for (k, i), cor in cores_pontos.items():
            pt = plot.series[k].points[i]
            pt.format.fill.solid()
            pt.format.fill.fore_color.rgb = cor
            pt.format.line.fill.background()
    if rotulos:
        plot.has_data_labels = True
        dl = plot.data_labels
        dl.number_format = formato
        dl.number_format_is_linked = False
        dl.font.size = Pt(size)
        dl.font.color.rgb = TXT
        dl.position = {"fora": XL_LABEL_POSITION.OUTSIDE_END, "centro": XL_LABEL_POSITION.CENTER,
                       "dentro": XL_LABEL_POSITION.INSIDE_END}[rotulos]
        if cor_rotulo:
            for k, s in enumerate(plot.series):
                if cor_rotulo.get(k) is not None:
                    sdl = s.data_labels
                    sdl.number_format = formato
                    sdl.number_format_is_linked = False
                    sdl.position = dl.position
                    sdl.font.size = Pt(size)
                    sdl.font.bold = True
                    sdl.font.color.rgb = cor_rotulo[k]
                    sdl.show_value = True
    if legenda:
        ch.has_legend = True
        ch.legend.position = {"topo": XL_LEGEND_POSITION.TOP, "base": XL_LEGEND_POSITION.BOTTOM,
                              "direita": XL_LEGEND_POSITION.RIGHT}[legenda]
        ch.legend.include_in_layout = False
        ch.legend.font.size = Pt(size)
        ch.legend.font.color.rgb = TXT
    else:
        ch.has_legend = False
    if descr:
        descrever(gf, descr)
    return gf


# ------------------------------------------------------------------ slide
def numero_do_slide(slide, n: int):
    """Põe o número do slide na aba escura do modelo (placeholder do layout, campo automático)."""
    for ph in slide.slide_layout.placeholders:
        if ph.placeholder_format.type == PP_PLACEHOLDER.SLIDE_NUMBER:
            slide.shapes.clone_placeholder(ph)
            sp = [x for x in slide.shapes._spTree.iter(qn("p:sp"))
                  if x.find(".//" + qn("p:ph")) is not None and x.find(".//" + qn("p:ph")).get("type") == "sldNum"][-1]
            tx = etree.SubElement(sp, qn("p:txBody"))
            etree.SubElement(tx, qn("a:bodyPr"))
            etree.SubElement(tx, qn("a:lstStyle"))
            p = etree.SubElement(tx, qn("a:p"))
            fld = etree.SubElement(p, qn("a:fld"))
            fld.set("id", "{F0D385CE-EB92-459E-9DCC-756C1B3B8028}")
            fld.set("type", "slidenum")
            r = etree.SubElement(fld, qn("a:rPr"))
            r.set("lang", "pt-BR")
            etree.SubElement(fld, qn("a:t")).text = str(n)
            return


def logo(slide, blob: bytes):
    pic = slide.shapes.add_picture(io.BytesIO(blob), Inches(0.21), Inches(0.02), Inches(0.74), Inches(0.75))
    pic.name = "Logo IDP"
    descrever(pic, "Logotipo do IDP")
    return pic
