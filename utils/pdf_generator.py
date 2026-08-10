import io
import os
import textwrap
import urllib.parse

import qrcode
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib.colors import HexColor, black, white
from reportlab.platypus import Image as RLImage
from reportlab.pdfgen import canvas
from datetime import datetime


STATUS_LABELS = {
    'recebido': 'Recebido',
    'aprovacao': 'Aguardando Aprovação',
    'aguardando_peca': 'Aguardando Peça',
    'em_reparo': 'Em Reparo',
    'pronto': 'Pronto',
    'entregue': 'Entregue c/ Reparo',
}

DEFAULT_TERMOS_ENTRADA = (
    '1. Declaro que entreguei o aparelho descrito nesta ordem de servico para reparo/manutencao.\n'
    '2. O prazo de entrega previsto e de ate 90 (noventa) dias apos a data de entrada, podendo variar '
    'conforme a complexidade do servico ou disponibilidade de pecas.\n'
    '3. O orcamento sera informado antes da execucao do servico. Caso nao aprovado, o aparelho devera '
    'ser retirado em ate 30 (trinta) dias.\n'
    '4. A loja nao se responsabiliza por dados armazenados no aparelho. Recomenda-se backup previo.\n'
    '5. Aparelhos nao retirados no prazo de 90 dias serao considerados abandonados.\n'
    '6. Declaro estar ciente dos termos acima.'
)

DEFAULT_TERMOS_SAIDA = (
    '1. A garantia de {garantia_dias} dias inicia-se na data de retirada/entrega do aparelho.\n'
    '2. A garantia cobre exclusivamente o servico/peca descrito nesta ordem de servico.\n'
    '3. A garantia nao cobre: danos por queda, contato com liquidos, mau uso, oxidacao ou intervencao de terceiros.\n'
    '4. Apresente esta via (2a Via - Cliente) para acionar a garantia.\n'
    '5. Declaro que recebi o aparelho em perfeitas condicoes de funcionamento e estou ciente dos termos acima.'
)

# Cores do layout de referencia
BLUE = HexColor('#1d4ed8')
GREEN = HexColor('#16a34a')
GRAY = HexColor('#6b7280')
LIGHT_GRAY = HexColor('#f3f4f6')
BORDER_GRAY = HexColor('#d1d5db')
WARRANTY_BG = HexColor('#dbeafe')
WARRANTY_TEXT = HexColor('#1e40af')


def gerar_qrcode_bytes(url):
    qr = qrcode.QRCode(version=1, box_size=6, border=1)
    qr.add_data(url)
    qr.make(fit=True)
    img = qr.make_image(fill_color='black', back_color='white')
    buf = io.BytesIO()
    img.save(buf, format='PNG')
    buf.seek(0)
    return buf


def build_tracking_url(ordem, base_url):
    return f'{base_url.rstrip("/")}/acompanhar/{ordem.codigo_acompanhamento}'


def format_os_numero(numero):
    return f'OS-{numero}' if not str(numero).upper().startswith('OS-') else str(numero)


def format_currency(value):
    return f'R$ {value:,.2f}'.replace(',', 'X').replace('.', ',').replace('X', '.')


def format_date(dt):
    return dt.strftime('%d/%m/%Y') if dt else '-'


def _draw_wrapped_text(c, text, x, y, max_width, font='Helvetica', size=6, color=black, leading=7):
    c.setFont(font, size)
    c.setFillColor(color)
    for line in text.split('\n'):
        if not line.strip():
            y -= leading
            continue
        wrapped = textwrap.wrap(line, width=int(max_width / (size * 0.45)))
        if not wrapped:
            wrapped = [line]
        for part in wrapped:
            c.drawString(x, y, part)
            y -= leading
    return y


def _draw_section_label(c, x, y, label):
    c.setFillColor(GRAY)
    c.setFont('Helvetica-Bold', 7)
    c.drawString(x, y, label.upper())


def _draw_logo(c, config, x, y, max_w=22 * mm, max_h=14 * mm):
    logo_path = getattr(config, 'logo_path', '') or ''
    if logo_path and os.path.isfile(logo_path):
        try:
            from PIL import Image as PILImage
            with PILImage.open(logo_path) as pil_img:
                iw, ih = pil_img.size
            if iw > 0 and ih > 0:
                ratio = min(max_w / iw, max_h / ih)
                draw_w = iw * ratio
                draw_h = ih * ratio
                img = RLImage(logo_path, width=draw_w, height=draw_h)
                img.drawOn(c, x, y - draw_h + 2 * mm)
                return True
        except Exception:
            pass

    c.setFillColor(HexColor('#f59e0b'))
    c.setFont('Helvetica-Bold', 8)
    c.drawString(x, y, config.nome_empresa[:18].upper())
    return False


def _draw_os_via(c, width, y_bottom, y_top, ordem, config, via_label, tipo, tracking_url):
    margin_x = 12 * mm
    content_w = width - 2 * margin_x
    y = y_top - 6 * mm

    os_label = format_os_numero(ordem.numero)
    is_saida = tipo == 'saida'

    # Via label (top right)
    c.setFillColor(GRAY)
    c.setFont('Helvetica', 7)
    c.drawRightString(width - margin_x, y, via_label)

    # Header: logo + company info
    header_y = y - 2 * mm
    _draw_logo(c, config, margin_x, header_y, max_w=24 * mm, max_h=16 * mm)

    info_x = margin_x + 28 * mm
    c.setFillColor(black)
    c.setFont('Helvetica-Bold', 11)
    c.drawString(info_x, header_y - 1 * mm, config.nome_empresa)

    c.setFont('Helvetica', 7.5)
    detail_y = header_y - 5 * mm
    if config.telefone:
        c.drawString(info_x, detail_y, f'Tel. {config.telefone}')
        detail_y -= 3.5 * mm
    if config.cnpj_cpf:
        c.drawString(info_x, detail_y, f'CNPJ: {config.cnpj_cpf}')
        detail_y -= 3.5 * mm
    if config.endereco:
        endereco = config.endereco
        if len(endereco) > 55:
            c.drawString(info_x, detail_y, endereco[:55])
            detail_y -= 3.5 * mm
            c.drawString(info_x, detail_y, endereco[55:110])
        else:
            c.drawString(info_x, detail_y, endereco)

    # OS number + status (right)
    os_x = width - margin_x
    c.setFillColor(BLUE)
    c.setFont('Helvetica-Bold', 14)
    c.drawRightString(os_x, header_y - 1 * mm, os_label)

    status_y = header_y - 7 * mm
    if is_saida:
        c.setFillColor(GREEN)
        c.setFont('Helvetica-Bold', 9)
        c.drawRightString(os_x, status_y, '↑ SAIDA')
    else:
        c.setFillColor(BLUE)
        c.setFont('Helvetica-Bold', 9)
        c.drawRightString(os_x, status_y, '↓ ENTRADA')

    y = header_y - 22 * mm
    c.setStrokeColor(BORDER_GRAY)
    c.setLineWidth(0.5)
    c.line(margin_x, y, width - margin_x, y)
    y -= 6 * mm

    # Cliente | Aparelho
    col_mid = margin_x + content_w * 0.52
    _draw_section_label(c, margin_x, y, 'Cliente')
    _draw_section_label(c, col_mid, y, 'Aparelho')
    y -= 5 * mm

    cliente = ordem.cliente
    c.setFillColor(black)
    c.setFont('Helvetica-Bold', 9)
    c.drawString(margin_x, y, cliente.nome[:40])
    aparelho = f'{ordem.marca} {ordem.modelo}'.strip() or '-'
    c.drawString(col_mid, y, aparelho[:35])
    y -= 4.5 * mm

    c.setFont('Helvetica', 8)
    c.drawString(margin_x, y, cliente.telefone or '-')
    if cliente.cpf:
        c.drawString(margin_x + 45 * mm, y, cliente.cpf)
    y -= 8 * mm

    c.line(margin_x, y, width - margin_x, y)
    y -= 6 * mm

    # Defeito relatado
    _draw_section_label(c, margin_x, y, 'Defeito Relatado')
    y -= 5 * mm

    defeito = (ordem.defeito_relatado or '-').strip()
    box_h = 10 * mm
    c.setFillColor(LIGHT_GRAY)
    c.roundRect(margin_x, y - box_h + 2 * mm, content_w, box_h, 2, fill=1, stroke=0)
    c.setFillColor(black)
    c.setFont('Helvetica', 8)
    if len(defeito) > 90:
        c.drawString(margin_x + 2 * mm, y - 1 * mm, defeito[:90])
        c.drawString(margin_x + 2 * mm, y - 4.5 * mm, defeito[90:180])
    else:
        c.drawString(margin_x + 2 * mm, y - 2 * mm, defeito)
    y -= box_h + 4 * mm

    c.line(margin_x, y, width - margin_x, y)
    y -= 5 * mm

    # Datas e valores
    c.setFont('Helvetica', 8)
    c.setFillColor(black)
    entrada = format_date(ordem.data_entrada)
    if is_saida:
        saida = format_date(ordem.data_saida)
        c.drawString(margin_x, y, f'Entrada: {entrada}  |  Saida: {saida}')
        valor = ordem.valor_final if ordem.valor_final > 0 else ordem.valor_orcamento
        c.setFont('Helvetica-Bold', 9)
        c.drawRightString(width - margin_x, y, f'Total: {format_currency(valor)}')
    else:
        previsao = format_date(ordem.data_previsao)
        c.drawString(margin_x, y, f'Entrada: {entrada}  |  Previsao: {previsao}')
        c.setFont('Helvetica-Bold', 9)
        c.drawRightString(width - margin_x, y, f'Orcamento: {format_currency(ordem.valor_orcamento)}')
    y -= 7 * mm

    if is_saida:
        badge_w = 38 * mm
        badge_h = 6 * mm
        badge_x = width - margin_x - badge_w
        c.setFillColor(WARRANTY_BG)
        c.roundRect(badge_x, y - 1 * mm, badge_w, badge_h, 2, fill=1, stroke=0)
        c.setFillColor(WARRANTY_TEXT)
        c.setFont('Helvetica-Bold', 7.5)
        c.drawCentredString(badge_x + badge_w / 2, y + 0.5 * mm, f'Garantia: {ordem.garantia_dias} dias')
        y -= 7 * mm

    c.line(margin_x, y, width - margin_x, y)
    y -= 5 * mm

    # Termos
    c.setFillColor(black)
    c.setFont('Helvetica-Bold', 7)
    c.drawString(margin_x, y, 'TERMOS E CONDICOES / GARANTIA')
    y -= 4 * mm

    if is_saida:
        termos = (config.termos_saida or '').strip() or DEFAULT_TERMOS_SAIDA
        termos = termos.replace('{garantia_dias}', str(ordem.garantia_dias))
    else:
        termos = (config.termos_entrada or '').strip() or DEFAULT_TERMOS_ENTRADA
        c.setFillColor(GRAY)
        c.setFont('Helvetica-Bold', 6)
        c.drawString(margin_x, y, 'TERMOS E CONDICOES DE RECEBIMENTO')
        y -= 4 * mm

    y = _draw_wrapped_text(c, termos, margin_x, y, content_w, size=6, color=GRAY, leading=6.5)
    y -= 2 * mm

    # QR Code section
    qr_box_h = 22 * mm
    qr_y = max(y_bottom + 4 * mm, y - qr_box_h)
    c.setStrokeColor(BORDER_GRAY)
    c.setLineWidth(0.5)
    c.setDash(2, 2)
    c.roundRect(margin_x, qr_y, content_w, qr_box_h, 3, fill=0, stroke=1)
    c.setDash()

    qr_size = 18 * mm
    qr_buf = gerar_qrcode_bytes(tracking_url)
    qr_img = RLImage(qr_buf, width=qr_size, height=qr_size)
    qr_img.drawOn(c, margin_x + 2 * mm, qr_y + 2 * mm)

    text_x = margin_x + qr_size + 6 * mm
    text_y = qr_y + qr_box_h - 6 * mm
    c.setFillColor(black)
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(text_x, text_y, 'Acompanhe sua OS')
    c.setFont('Helvetica', 7)
    c.setFillColor(GRAY)
    c.drawString(text_x, text_y - 4.5 * mm, 'Aponte a camera do celular para o QR Code')
    c.drawString(text_x, text_y - 8 * mm, 'e veja o status em tempo real.')
    c.setFillColor(BLUE)
    c.setFont('Helvetica', 6)
    url_display = tracking_url if len(tracking_url) <= 62 else tracking_url[:59] + '...'
    c.drawString(text_x, qr_y + 2.5 * mm, url_display)


def _draw_cut_line(c, width, y):
    margin_x = 12 * mm
    c.setStrokeColor(BORDER_GRAY)
    c.setLineWidth(0.5)
    c.setDash(4, 3)
    c.line(margin_x, y, width - margin_x, y)
    c.setDash()
    c.setFillColor(GRAY)
    c.setFont('Helvetica', 7)
    c.drawCentredString(width / 2, y - 2.5 * mm, 'Corte aqui')


def gerar_pdf_os(ordem, config, base_url='http://localhost:5000', tipo='entrada'):
    """Gera PDF da OS no formato duas vias (Loja + Cliente). tipo: entrada ou saida."""
    if tipo not in ('entrada', 'saida'):
        tipo = 'entrada'

    buffer = io.BytesIO()
    width, height = A4
    c = canvas.Canvas(buffer, pagesize=A4)

    tracking_url = build_tracking_url(ordem, base_url)
    half = height / 2

    # Via superior - Loja
    _draw_os_via(
        c, width,
        y_bottom=half + 2 * mm,
        y_top=height - 8 * mm,
        ordem=ordem,
        config=config,
        via_label='1a Via - Loja',
        tipo=tipo,
        tracking_url=tracking_url,
    )

    _draw_cut_line(c, width, half)

    # Via inferior - Cliente
    _draw_os_via(
        c, width,
        y_bottom=8 * mm,
        y_top=half - 8 * mm,
        ordem=ordem,
        config=config,
        via_label='2a Via - Cliente',
        tipo=tipo,
        tracking_url=tracking_url,
    )

    c.save()
    buffer.seek(0)
    return buffer


def gerar_link_whatsapp(telefone, mensagem):
    tel = ''.join(ch for ch in telefone if ch.isdigit())
    if tel.startswith('0'):
        tel = tel[1:]
    if len(tel) in (10, 11):
        tel = '55' + tel
    msg_encoded = urllib.parse.quote(mensagem)
    return f'https://wa.me/{tel}?text={msg_encoded}'


def gerar_mensagem_os(ordem, config, base_url='http://localhost:5000', tipo='entrada'):
    tracking_url = build_tracking_url(ordem, base_url)
    os_label = format_os_numero(ordem.numero)
    aparelho = f'{ordem.marca} {ordem.modelo}'.strip() or 'Nao informado'
    status_text = STATUS_LABELS.get(ordem.status, ordem.status)

    if tipo == 'saida':
        valor = ordem.valor_final if ordem.valor_final > 0 else ordem.valor_orcamento
        msg = (
            f'Ola {ordem.cliente.nome}!\n\n'
            f'Seu aparelho esta pronto! Segue os dados da *{os_label}* na *{config.nome_empresa}*.\n\n'
            f'Aparelho: {aparelho}\n'
            f'Valor total: {format_currency(valor)}\n'
            f'Garantia: {ordem.garantia_dias} dias\n\n'
            f'Acompanhe o status e detalhes da sua OS em tempo real:\n{tracking_url}\n\n'
            f'Obrigado pela preferencia!'
        )
    else:
        msg = (
            f'Ola {ordem.cliente.nome}!\n\n'
            f'Sua Ordem de Servico *{os_label}* foi registrada na *{config.nome_empresa}*.\n\n'
            f'Aparelho: {aparelho}\n'
            f'Defeito: {ordem.defeito_relatado or "Nao informado"}\n'
            f'Status: {status_text}\n'
        )
        if ordem.data_previsao:
            msg += f'Previsao: {format_date(ordem.data_previsao)}\n'
        if ordem.valor_orcamento > 0:
            msg += f'Orcamento: {format_currency(ordem.valor_orcamento)}\n'
        msg += (
            f'\nAcompanhe o status do seu reparo em tempo real:\n{tracking_url}\n\n'
            f'Obrigado pela preferencia!'
        )

    return msg
