from flask import Flask, render_template, request, redirect, url_for, flash, jsonify, send_file, abort
from flask_login import LoginManager, login_user, logout_user, login_required, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from datetime import datetime, date, timedelta
from models import (
    db, Usuario, ConfiguracaoLoja, Cliente, OrdemServico, OSPecaServico,
    Adiantamento, OSHistorico, Orcamento, OrcamentoItem, Produto,
    Venda, VendaItem, MovimentacaoCaixa, FechamentoCaixa, CaixaStatus,
    AgendaEvento
)
from utils.pdf_generator import gerar_pdf_os, gerar_link_whatsapp, gerar_mensagem_os, STATUS_LABELS
from config import Config
import os

LOGO_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'webp'}

app = Flask(__name__)
app.config.from_object(Config)

db.init_app(app)

login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login'
login_manager.login_message = 'Faca login para acessar o sistema.'


@login_manager.user_loader
def load_user(user_id):
    return Usuario.query.get(int(user_id))


def _sincronizar_logo_config(config):
    if config.logo_path and os.path.isfile(config.logo_path):
        return config
    for ext in LOGO_EXTENSIONS:
        candidate = os.path.join(Config.UPLOAD_FOLDER, f'logo.{ext}')
        if os.path.isfile(candidate):
            config.logo_path = candidate
            db.session.commit()
            return config
    if config.logo_path:
        config.logo_path = ''
        db.session.commit()
    return config


def get_config():
    config = ConfiguracaoLoja.query.first()
    if not config:
        config = ConfiguracaoLoja(nome_empresa='Minha Assistencia')
        db.session.add(config)
        db.session.commit()
    return _sincronizar_logo_config(config)


def get_caixa_status():
    status = CaixaStatus.query.first()
    if not status:
        status = CaixaStatus(aberto=True, data_abertura=datetime.utcnow())
        db.session.add(status)
        db.session.commit()
    return status


def logo_url(config):
    if config.logo_path and os.path.isfile(config.logo_path):
        return url_for('static', filename=f'uploads/{os.path.basename(config.logo_path)}')
    return None


@app.context_processor
def inject_globals():
    config = get_config()
    ctx = {'config': config, 'logo_url': logo_url(config)}
    try:
        if current_user.is_authenticated:
            ctx['caixa_status'] = get_caixa_status()
    except Exception:
        pass
    return ctx


def gerar_numero_os():
    config = get_config()
    ultima = OrdemServico.query.order_by(OrdemServico.id.desc()).first()
    if ultima:
        try:
            num = int(ultima.numero.split('-')[0].replace('OS', '')) + 1
        except (ValueError, IndexError):
            num = config.numero_inicial_os
    else:
        num = config.numero_inicial_os
    ano = datetime.now().year
    return f"{ano}{num:04d}"


def gerar_numero_orcamento():
    ultimo = Orcamento.query.order_by(Orcamento.id.desc()).first()
    num = (ultimo.id + 1) if ultimo else 1
    ano = datetime.now().year
    return f"ORC-{ano}{num:04d}"


def gerar_numero_venda():
    ultima = Venda.query.order_by(Venda.id.desc()).first()
    num = (ultima.id + 1) if ultima else 1
    ano = datetime.now().year
    return f"VND-{ano}{num:04d}"


def saudacao():
    hora = datetime.now().hour
    if hora < 12:
        return 'Bom dia'
    elif hora < 18:
        return 'Boa tarde'
    return 'Boa noite'


# ==================== AUTH ====================

@app.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('ordens_servico'))
    if request.method == 'POST':
        email = request.form.get('email', '').strip()
        senha = request.form.get('senha', '')
        user = Usuario.query.filter_by(email=email).first()
        if user and check_password_hash(user.senha_hash, senha):
            login_user(user)
            return redirect(url_for('ordens_servico'))
        flash('Email ou senha incorretos.', 'error')
    return render_template('login.html')


@app.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('login'))


# ==================== DASHBOARD / OS ====================

@app.route('/')
@login_required
def index():
    return redirect(url_for('ordens_servico'))


@app.route('/ordens')
@login_required
def ordens_servico():
    config = get_config()
    filtro = request.args.get('filtro', 'todas')
    busca = request.args.get('busca', '')

    query = OrdemServico.query

    if busca:
        query = query.join(Cliente).filter(
            db.or_(
                OrdemServico.numero.ilike(f'%{busca}%'),
                Cliente.nome.ilike(f'%{busca}%'),
                Cliente.telefone.ilike(f'%{busca}%'),
                OrdemServico.modelo.ilike(f'%{busca}%'),
            )
        )

    if filtro == 'hoje':
        hoje = date.today()
        query = query.filter(db.func.date(OrdemServico.data_entrada) == hoje)
    elif filtro == 'andamento':
        query = query.filter(OrdemServico.status.in_(['recebido', 'aprovacao', 'aguardando_peca', 'em_reparo']))
    elif filtro == 'prontas':
        query = query.filter(OrdemServico.status == 'pronto')
    elif filtro == 'entregues':
        query = query.filter(OrdemServico.status == 'entregue')

    ordens = query.order_by(OrdemServico.data_entrada.desc()).all()

    # Contagens
    hoje_count = OrdemServico.query.filter(db.func.date(OrdemServico.data_entrada) == date.today()).count()
    andamento_count = OrdemServico.query.filter(
        OrdemServico.status.in_(['recebido', 'aprovacao', 'aguardando_peca', 'em_reparo'])).count()
    prontas_count = OrdemServico.query.filter(OrdemServico.status == 'pronto').count()
    entregues_count = OrdemServico.query.filter(OrdemServico.status == 'entregue').count()
    todas_count = OrdemServico.query.count()

    return render_template('os_list.html',
                           config=config,
                           ordens=ordens,
                           filtro=filtro,
                           busca=busca,
                           saudacao=saudacao(),
                           hoje_count=hoje_count,
                           andamento_count=andamento_count,
                           prontas_count=prontas_count,
                           entregues_count=entregues_count,
                           todas_count=todas_count,
                           STATUS_LABELS=STATUS_LABELS)


@app.route('/ordens/nova', methods=['GET', 'POST'])
@login_required
def nova_os():
    config = get_config()
    clientes = Cliente.query.order_by(Cliente.nome).all()
    tecnicos = Usuario.query.filter_by(ativo=True).all()

    if request.method == 'POST':
        # Cliente
        cliente_id = request.form.get('cliente_id')
        if not cliente_id or cliente_id == 'novo':
            nome = request.form.get('nome_cliente', '').strip()
            telefone = request.form.get('telefone_cliente', '').strip()
            cpf = request.form.get('cpf_cliente', '').strip()
            email_cli = request.form.get('email_cliente', '').strip()
            if not nome:
                flash('Nome do cliente e obrigatorio.', 'error')
                return render_template('os_form.html', config=config, clientes=clientes, tecnicos=tecnicos)
            cliente = Cliente(nome=nome, telefone=telefone, cpf=cpf, email=email_cli)
            db.session.add(cliente)
            db.session.flush()
            cliente_id = cliente.id
        else:
            cliente_id = int(cliente_id)

        numero = gerar_numero_os()
        ordem = OrdemServico(
            numero=numero,
            cliente_id=cliente_id,
            tecnico_id=request.form.get('tecnico_id') or None,
            marca=request.form.get('marca', '').strip(),
            modelo=request.form.get('modelo', '').strip(),
            senha_aparelho=request.form.get('senha_aparelho', '').strip(),
            defeito_relatado=request.form.get('defeito_relatado', '').strip(),
            status='recebido',
            valor_orcamento=float(request.form.get('valor_orcamento', 0) or 0),
            observacoes=request.form.get('observacoes', '').strip(),
            garantia_dias=int(request.form.get('garantia_dias', 90) or 90),
        )

        prev = request.form.get('data_previsao')
        if prev:
            try:
                ordem.data_previsao = datetime.strptime(prev, '%Y-%m-%dT%H:%M')
            except ValueError:
                try:
                    ordem.data_previsao = datetime.strptime(prev, '%Y-%m-%d')
                except ValueError:
                    pass

        db.session.add(ordem)
        db.session.flush()

        # Historico
        hist = OSHistorico(ordem_id=ordem.id, status_novo='recebido',
                           descricao='Ordem de servico criada', usuario_id=current_user.id)
        db.session.add(hist)
        db.session.commit()

        flash(f'OS #{numero} criada com sucesso!', 'success')
        return redirect(url_for('detalhe_os', os_id=ordem.id))

    return render_template('os_form.html', config=config, clientes=clientes, tecnicos=tecnicos)


@app.route('/ordens/<int:os_id>')
@login_required
def detalhe_os(os_id):
    config = get_config()
    ordem = OrdemServico.query.get_or_404(os_id)
    clientes = Cliente.query.order_by(Cliente.nome).all()
    tecnicos = Usuario.query.filter_by(ativo=True).all()
    total_adiantamento = sum(a.valor for a in ordem.adiantamentos)
    restante = ordem.valor_final - total_adiantamento

    base_url = request.host_url.rstrip('/')
    tracking_url = f"{base_url}/acompanhar/{ordem.codigo_acompanhamento}"

    return render_template('os_detail.html',
                           config=config,
                           ordem=ordem,
                           clientes=clientes,
                           tecnicos=tecnicos,
                           total_adiantamento=total_adiantamento,
                           restante=restante,
                           tracking_url=tracking_url,
                           STATUS_LABELS=STATUS_LABELS)


@app.route('/ordens/<int:os_id>/salvar', methods=['POST'])
@login_required
def salvar_os(os_id):
    ordem = OrdemServico.query.get_or_404(os_id)

    old_status = ordem.status
    new_status = request.form.get('status', ordem.status)

    num_os = request.form.get('numero', ordem.numero)
    if num_os and num_os != ordem.numero:
        existente = OrdemServico.query.filter(
            OrdemServico.numero == num_os, OrdemServico.id != os_id
        ).first()
        if not existente:
            ordem.numero = num_os
        else:
            flash('Esse numero de OS ja existe.', 'error')

    novo_cliente_id = request.form.get('cliente_id')
    if novo_cliente_id:
        try:
            novo_cliente_id = int(novo_cliente_id)
            if novo_cliente_id != ordem.cliente_id:
                ordem.cliente_id = novo_cliente_id
        except ValueError:
            pass

    ordem.tecnico_id = request.form.get('tecnico_id') or ordem.tecnico_id

    ordem.marca = request.form.get('marca', ordem.marca)
    ordem.modelo = request.form.get('modelo', ordem.modelo)
    ordem.senha_aparelho = request.form.get('senha_aparelho', ordem.senha_aparelho)
    ordem.defeito_relatado = request.form.get('defeito_relatado', ordem.defeito_relatado)
    ordem.laudo_tecnico = request.form.get('laudo_tecnico', ordem.laudo_tecnico)
    ordem.observacoes = request.form.get('observacoes', ordem.observacoes)

    data_entrada = request.form.get('data_entrada')
    if data_entrada:
        try:
            ordem.data_entrada = datetime.strptime(data_entrada, '%Y-%m-%dT%H:%M')
        except ValueError:
            try:
                ordem.data_entrada = datetime.strptime(data_entrada, '%Y-%m-%d')
            except ValueError:
                pass

    prev = request.form.get('data_previsao')
    if prev:
        try:
            ordem.data_previsao = datetime.strptime(prev, '%Y-%m-%dT%H:%M')
        except ValueError:
            try:
                ordem.data_previsao = datetime.strptime(prev, '%Y-%m-%d')
            except ValueError:
                pass

    saida = request.form.get('data_saida')
    if saida:
        try:
            ordem.data_saida = datetime.strptime(saida, '%Y-%m-%dT%H:%M')
        except ValueError:
            try:
                ordem.data_saida = datetime.strptime(saida, '%Y-%m-%d')
            except ValueError:
                pass
    elif request.form.get('limpar_data_saida') == '1':
        ordem.data_saida = None

    ordem.valor_orcamento = float(request.form.get('valor_orcamento', ordem.valor_orcamento) or 0)
    ordem.valor_final = float(request.form.get('valor_final', ordem.valor_final) or 0)
    ordem.forma_pagamento = request.form.get('forma_pagamento', ordem.forma_pagamento)
    ordem.garantia_dias = int(request.form.get('garantia_dias', ordem.garantia_dias) or 90)

    if new_status != old_status:
        ordem.status = new_status
        if new_status == 'entregue' and not ordem.data_saida:
            ordem.data_saida = datetime.utcnow()
        hist = OSHistorico(
            ordem_id=ordem.id,
            status_anterior=old_status,
            status_novo=new_status,
            descricao=f'Status alterado de {STATUS_LABELS.get(old_status, old_status)} para {STATUS_LABELS.get(new_status, new_status)}',
            usuario_id=current_user.id
        )
        db.session.add(hist)

    db.session.commit()
    flash('Alteracoes salvas!', 'success')
    return redirect(url_for('detalhe_os', os_id=os_id))


@app.route('/ordens/<int:os_id>/peca_servico', methods=['POST'])
@login_required
def add_peca_servico(os_id):
    ordem = OrdemServico.query.get_or_404(os_id)
    tipo = request.form.get('tipo', 'servico')
    descricao = request.form.get('descricao', '').strip()
    quantidade = int(request.form.get('quantidade', 1) or 1)
    valor_unit = float(request.form.get('valor_unitario', 0) or 0)

    item = OSPecaServico(
        ordem_id=os_id,
        tipo=tipo,
        descricao=descricao,
        quantidade=quantidade,
        valor_unitario=valor_unit,
        valor_total=quantidade * valor_unit,
    )
    db.session.add(item)

    # Recalcular total
    db.session.flush()
    total = sum(p.valor_total for p in ordem.pecas_servicos)
    ordem.valor_orcamento = total
    ordem.valor_final = total
    db.session.commit()

    flash('Item adicionado!', 'success')
    return redirect(url_for('detalhe_os', os_id=os_id))


@app.route('/ordens/<int:os_id>/peca_servico/<int:item_id>/excluir', methods=['POST'])
@login_required
def excluir_peca_servico(os_id, item_id):
    item = OSPecaServico.query.get_or_404(item_id)
    db.session.delete(item)
    db.session.flush()

    ordem = OrdemServico.query.get(os_id)
    total = sum(p.valor_total for p in ordem.pecas_servicos)
    ordem.valor_orcamento = total
    ordem.valor_final = total
    db.session.commit()

    flash('Item removido!', 'success')
    return redirect(url_for('detalhe_os', os_id=os_id))


@app.route('/ordens/<int:os_id>/adiantamento', methods=['POST'])
@login_required
def add_adiantamento(os_id):
    ordem = OrdemServico.query.get_or_404(os_id)
    valor = float(request.form.get('valor', 0) or 0)
    forma = request.form.get('forma_pagamento', 'Dinheiro')

    if valor > 0:
        ad = Adiantamento(ordem_id=os_id, valor=valor, forma_pagamento=forma)
        db.session.add(ad)

        # Registrar no caixa
        mov = MovimentacaoCaixa(
            tipo='entrada',
            descricao=f'Adiantamento OS #{ordem.numero}',
            valor=valor,
            forma_pagamento=forma,
            referencia_tipo='os',
            referencia_id=os_id,
        )
        db.session.add(mov)
        db.session.commit()

        ordem.adiantamento = sum(a.valor for a in ordem.adiantamentos)
        db.session.commit()
        flash(f'Adiantamento de R$ {valor:.2f} registrado!', 'success')

    return redirect(url_for('detalhe_os', os_id=os_id))


@app.route('/ordens/<int:os_id>/pdf')
@login_required
def pdf_os(os_id):
    ordem = OrdemServico.query.get_or_404(os_id)
    config = get_config()
    base_url = request.host_url.rstrip('/')
    tipo = request.args.get('tipo', 'entrada')
    if tipo not in ('entrada', 'saida'):
        tipo = 'entrada'
    buffer = gerar_pdf_os(ordem, config, base_url, tipo=tipo)
    suffix = 'Entrada' if tipo == 'entrada' else 'Saida'
    return send_file(buffer, mimetype='application/pdf',
                     download_name=f'OS-{ordem.numero}-{suffix}.pdf', as_attachment=False)


@app.route('/ordens/<int:os_id>/whatsapp')
@login_required
def whatsapp_os(os_id):
    ordem = OrdemServico.query.get_or_404(os_id)
    config = get_config()
    base_url = request.host_url.rstrip('/')
    tipo = request.args.get('tipo', 'entrada')
    if tipo not in ('entrada', 'saida'):
        tipo = 'saida' if ordem.status == 'entregue' else 'entrada'
    if not ordem.cliente.telefone:
        flash('Cliente nao possui telefone cadastrado para envio via WhatsApp.', 'error')
        return redirect(url_for('detalhe_os', os_id=os_id))
    msg = gerar_mensagem_os(ordem, config, base_url, tipo=tipo)
    link = gerar_link_whatsapp(ordem.cliente.telefone, msg)
    return redirect(link)


@app.route('/ordens/<int:os_id>/excluir', methods=['POST'])
@login_required
def excluir_os(os_id):
    ordem = OrdemServico.query.get_or_404(os_id)
    db.session.delete(ordem)
    db.session.commit()
    flash('OS excluida com sucesso.', 'success')
    return redirect(url_for('ordens_servico'))


# ==================== ACOMPANHAMENTO PUBLICO ====================

@app.route('/acompanhar/<codigo>')
def acompanhar_os(codigo):
    ordem = OrdemServico.query.filter_by(codigo_acompanhamento=codigo).first_or_404()
    config = get_config()
    historico = OSHistorico.query.filter_by(ordem_id=ordem.id).order_by(OSHistorico.data.desc()).all()
    total_adiantamento = sum(a.valor for a in ordem.adiantamentos)
    restante = ordem.valor_final - total_adiantamento
    return render_template('acompanhamento.html',
                           ordem=ordem,
                           config=config,
                           historico=historico,
                           total_adiantamento=total_adiantamento,
                           restante=restante,
                           STATUS_LABELS=STATUS_LABELS)


# ==================== ORCAMENTOS ====================

@app.route('/orcamentos')
@login_required
def orcamentos():
    config = get_config()
    busca = request.args.get('busca', '')
    query = Orcamento.query
    if busca:
        query = query.join(Cliente).filter(
            db.or_(
                Orcamento.numero.ilike(f'%{busca}%'),
                Cliente.nome.ilike(f'%{busca}%'),
            )
        )
    lista = query.order_by(Orcamento.criado_em.desc()).all()
    return render_template('orcamentos.html', config=config, orcamentos=lista, busca=busca)


@app.route('/orcamentos/novo', methods=['GET', 'POST'])
@login_required
def novo_orcamento():
    config = get_config()
    clientes = Cliente.query.order_by(Cliente.nome).all()

    if request.method == 'POST':
        cliente_id = request.form.get('cliente_id')
        if not cliente_id or cliente_id == 'novo':
            nome = request.form.get('nome_cliente', '').strip()
            telefone = request.form.get('telefone_cliente', '').strip()
            if not nome:
                flash('Nome do cliente e obrigatorio.', 'error')
                return render_template('orcamento_form.html', config=config, clientes=clientes)
            cliente = Cliente(nome=nome, telefone=telefone)
            db.session.add(cliente)
            db.session.flush()
            cliente_id = cliente.id
        else:
            cliente_id = int(cliente_id)

        orc = Orcamento(
            numero=gerar_numero_orcamento(),
            cliente_id=cliente_id,
            descricao=request.form.get('descricao', '').strip(),
        )
        val = request.form.get('validade')
        if val:
            try:
                orc.validade = datetime.strptime(val, '%Y-%m-%d')
            except ValueError:
                pass

        db.session.add(orc)
        db.session.commit()
        flash(f'Orcamento #{orc.numero} criado!', 'success')
        return redirect(url_for('detalhe_orcamento', orc_id=orc.id))

    return render_template('orcamento_form.html', config=config, clientes=clientes)


@app.route('/orcamentos/<int:orc_id>')
@login_required
def detalhe_orcamento(orc_id):
    config = get_config()
    orc = Orcamento.query.get_or_404(orc_id)
    return render_template('orcamento_detail.html', config=config, orcamento=orc)


@app.route('/orcamentos/<int:orc_id>/item', methods=['POST'])
@login_required
def add_item_orcamento(orc_id):
    orc = Orcamento.query.get_or_404(orc_id)
    desc = request.form.get('descricao', '').strip()
    qtd = int(request.form.get('quantidade', 1) or 1)
    valor = float(request.form.get('valor_unitario', 0) or 0)

    item = OrcamentoItem(
        orcamento_id=orc_id,
        descricao=desc,
        quantidade=qtd,
        valor_unitario=valor,
        valor_total=qtd * valor,
    )
    db.session.add(item)
    db.session.flush()
    orc.valor_total = sum(i.valor_total for i in orc.itens)
    db.session.commit()
    flash('Item adicionado!', 'success')
    return redirect(url_for('detalhe_orcamento', orc_id=orc_id))


@app.route('/orcamentos/<int:orc_id>/status', methods=['POST'])
@login_required
def status_orcamento(orc_id):
    orc = Orcamento.query.get_or_404(orc_id)
    orc.status = request.form.get('status', orc.status)
    db.session.commit()
    flash('Status atualizado!', 'success')
    return redirect(url_for('detalhe_orcamento', orc_id=orc_id))


@app.route('/orcamentos/<int:orc_id>/converter', methods=['POST'])
@login_required
def converter_orcamento_os(orc_id):
    orc = Orcamento.query.get_or_404(orc_id)
    numero = gerar_numero_os()
    ordem = OrdemServico(
        numero=numero,
        cliente_id=orc.cliente_id,
        valor_orcamento=orc.valor_total,
        valor_final=orc.valor_total,
        defeito_relatado=orc.descricao,
        status='recebido',
    )
    db.session.add(ordem)
    db.session.flush()

    for item in orc.itens:
        ps = OSPecaServico(
            ordem_id=ordem.id,
            tipo='servico',
            descricao=item.descricao,
            quantidade=item.quantidade,
            valor_unitario=item.valor_unitario,
            valor_total=item.valor_total,
        )
        db.session.add(ps)

    orc.status = 'aprovado'
    hist = OSHistorico(ordem_id=ordem.id, status_novo='recebido',
                       descricao=f'Criada a partir do orcamento #{orc.numero}', usuario_id=current_user.id)
    db.session.add(hist)
    db.session.commit()

    flash(f'OS #{numero} criada a partir do orcamento!', 'success')
    return redirect(url_for('detalhe_os', os_id=ordem.id))


# ==================== VENDAS ====================

@app.route('/vendas')
@login_required
def vendas():
    config = get_config()
    busca = request.args.get('busca', '')
    query = Venda.query
    if busca:
        query = query.filter(
            db.or_(
                Venda.numero.ilike(f'%{busca}%'),
                Venda.observacao.ilike(f'%{busca}%'),
            )
        )
    lista = query.order_by(Venda.criado_em.desc()).all()
    return render_template('vendas.html', config=config, vendas=lista, busca=busca)


@app.route('/vendas/nova', methods=['GET', 'POST'])
@login_required
def nova_venda():
    config = get_config()
    clientes = Cliente.query.order_by(Cliente.nome).all()
    produtos = Produto.query.order_by(Produto.nome).all()

    if request.method == 'POST':
        cliente_id = request.form.get('cliente_id') or None
        if cliente_id:
            cliente_id = int(cliente_id)

        venda = Venda(
            numero=gerar_numero_venda(),
            cliente_id=cliente_id,
            forma_pagamento=request.form.get('forma_pagamento', 'Dinheiro'),
            desconto=float(request.form.get('desconto', 0) or 0),
            observacao=request.form.get('observacao', '').strip(),
        )
        db.session.add(venda)
        db.session.flush()

        # Parse itens
        idx = 0
        total = 0
        while True:
            desc = request.form.get(f'item_descricao_{idx}')
            if desc is None:
                break
            qtd = int(request.form.get(f'item_quantidade_{idx}', 1) or 1)
            val = float(request.form.get(f'item_valor_{idx}', 0) or 0)
            prod_id = request.form.get(f'item_produto_id_{idx}') or None
            if prod_id:
                prod_id = int(prod_id)

            item = VendaItem(
                venda_id=venda.id,
                produto_id=prod_id,
                descricao=desc,
                quantidade=qtd,
                valor_unitario=val,
                valor_total=qtd * val,
            )
            db.session.add(item)
            total += qtd * val

            # Baixar estoque
            if prod_id:
                prod = Produto.query.get(prod_id)
                if prod:
                    prod.quantidade_estoque = max(0, prod.quantidade_estoque - qtd)

            idx += 1

        venda.valor_total = total - venda.desconto

        # Registrar no caixa
        mov = MovimentacaoCaixa(
            tipo='entrada',
            descricao=f'Venda #{venda.numero}',
            valor=venda.valor_total,
            forma_pagamento=venda.forma_pagamento,
            referencia_tipo='venda',
            referencia_id=venda.id,
        )
        db.session.add(mov)
        db.session.commit()

        flash(f'Venda #{venda.numero} registrada!', 'success')
        return redirect(url_for('vendas'))

    return render_template('venda_form.html', config=config, clientes=clientes, produtos=produtos)


# ==================== CAIXA ====================

@app.route('/caixa')
@login_required
def caixa():
    config = get_config()
    caixa_st = get_caixa_status()
    modo = request.args.get('modo', 'dia')
    data_str = request.args.get('data', date.today().strftime('%Y-%m-%d'))

    try:
        data_sel = datetime.strptime(data_str, '%Y-%m-%d').date()
    except ValueError:
        data_sel = date.today()

    if modo == 'dia':
        movs = MovimentacaoCaixa.query.filter(
            db.func.date(MovimentacaoCaixa.data) == data_sel
        ).order_by(MovimentacaoCaixa.data.desc()).all()
    else:
        inicio_str = request.args.get('inicio', (date.today() - timedelta(days=30)).strftime('%Y-%m-%d'))
        fim_str = request.args.get('fim', date.today().strftime('%Y-%m-%d'))
        try:
            inicio = datetime.strptime(inicio_str, '%Y-%m-%d').date()
            fim = datetime.strptime(fim_str, '%Y-%m-%d').date()
        except ValueError:
            inicio = date.today() - timedelta(days=30)
            fim = date.today()
        movs = MovimentacaoCaixa.query.filter(
            db.func.date(MovimentacaoCaixa.data) >= inicio,
            db.func.date(MovimentacaoCaixa.data) <= fim,
        ).order_by(MovimentacaoCaixa.data.desc()).all()

    entradas = sum(m.valor for m in movs if m.tipo == 'entrada')
    saidas = sum(m.valor for m in movs if m.tipo == 'saida')
    saldo = entradas - saidas

    # Taxas
    taxas = 0
    cfg = get_config()
    for m in movs:
        if m.tipo == 'entrada':
            if 'pix' in m.forma_pagamento.lower():
                taxas += m.valor * (cfg.taxa_pix / 100)
            elif 'debito' in m.forma_pagamento.lower():
                taxas += m.valor * (cfg.taxa_debito / 100)
            elif 'credito' in m.forma_pagamento.lower():
                taxas += m.valor * (cfg.taxa_credito_vista / 100)

    fechamentos = FechamentoCaixa.query.order_by(FechamentoCaixa.data_fechamento.desc()).limit(10).all()

    return render_template('caixa.html',
                           config=config,
                           caixa_status=caixa_st,
                           movimentacoes=movs,
                           entradas=entradas,
                           saidas=saidas,
                           saldo=saldo,
                           taxas=taxas,
                           modo=modo,
                           data_sel=data_sel,
                           fechamentos=fechamentos)


@app.route('/caixa/entrada', methods=['POST'])
@login_required
def caixa_entrada():
    desc = request.form.get('descricao', '').strip()
    valor = float(request.form.get('valor', 0) or 0)
    forma = request.form.get('forma_pagamento', 'Dinheiro')

    if valor > 0 and desc:
        mov = MovimentacaoCaixa(tipo='entrada', descricao=desc, valor=valor,
                                forma_pagamento=forma, referencia_tipo='manual')
        db.session.add(mov)
        db.session.commit()
        flash(f'Entrada de R$ {valor:.2f} registrada!', 'success')

    return redirect(url_for('caixa'))


@app.route('/caixa/saida', methods=['POST'])
@login_required
def caixa_saida():
    desc = request.form.get('descricao', '').strip()
    valor = float(request.form.get('valor', 0) or 0)
    forma = request.form.get('forma_pagamento', 'Dinheiro')

    if valor > 0 and desc:
        mov = MovimentacaoCaixa(tipo='saida', descricao=desc, valor=valor,
                                forma_pagamento=forma, referencia_tipo='manual')
        db.session.add(mov)
        db.session.commit()
        flash(f'Saida de R$ {valor:.2f} registrada!', 'success')

    return redirect(url_for('caixa'))


@app.route('/caixa/encerrar', methods=['POST'])
@login_required
def encerrar_caixa():
    caixa_st = get_caixa_status()
    hoje = date.today()

    movs = MovimentacaoCaixa.query.filter(
        db.func.date(MovimentacaoCaixa.data) == hoje
    ).all()

    entradas = sum(m.valor for m in movs if m.tipo == 'entrada')
    saidas = sum(m.valor for m in movs if m.tipo == 'saida')

    fech = FechamentoCaixa(
        data_abertura=caixa_st.data_abertura,
        total_entradas=entradas,
        total_saidas=saidas,
        saldo=entradas - saidas,
        observacao=request.form.get('observacao', ''),
    )
    db.session.add(fech)

    caixa_st.aberto = False
    db.session.commit()
    flash('Caixa encerrado com sucesso!', 'success')
    return redirect(url_for('caixa'))


@app.route('/caixa/abrir', methods=['POST'])
@login_required
def abrir_caixa():
    caixa_st = get_caixa_status()
    caixa_st.aberto = True
    caixa_st.data_abertura = datetime.utcnow()
    db.session.commit()
    flash('Caixa aberto!', 'success')
    return redirect(url_for('caixa'))


# ==================== CLIENTES ====================

@app.route('/clientes')
@login_required
def clientes():
    config = get_config()
    busca = request.args.get('busca', '')
    classificacao = request.args.get('classificacao', '')

    query = Cliente.query
    if busca:
        query = query.filter(
            db.or_(
                Cliente.nome.ilike(f'%{busca}%'),
                Cliente.telefone.ilike(f'%{busca}%'),
            )
        )
    if classificacao:
        query = query.filter(Cliente.classificacao == classificacao)

    lista = query.order_by(Cliente.criado_em.desc()).all()
    return render_template('clientes.html', config=config, clientes=lista, busca=busca, classificacao=classificacao)


@app.route('/clientes/novo', methods=['GET', 'POST'])
@login_required
def novo_cliente():
    config = get_config()
    if request.method == 'POST':
        cliente = Cliente(
            nome=request.form.get('nome', '').strip(),
            telefone=request.form.get('telefone', '').strip(),
            email=request.form.get('email', '').strip(),
            cpf=request.form.get('cpf', '').strip(),
            endereco=request.form.get('endereco', '').strip(),
            classificacao=request.form.get('classificacao', ''),
            observacoes=request.form.get('observacoes', '').strip(),
        )
        db.session.add(cliente)
        db.session.commit()
        flash('Cliente cadastrado!', 'success')
        return redirect(url_for('clientes'))
    return render_template('cliente_form.html', config=config, cliente=None)


@app.route('/clientes/<int:cli_id>/editar', methods=['GET', 'POST'])
@login_required
def editar_cliente(cli_id):
    config = get_config()
    cliente = Cliente.query.get_or_404(cli_id)

    if request.method == 'POST':
        cliente.nome = request.form.get('nome', cliente.nome).strip()
        cliente.telefone = request.form.get('telefone', cliente.telefone).strip()
        cliente.email = request.form.get('email', cliente.email).strip()
        cliente.cpf = request.form.get('cpf', cliente.cpf).strip()
        cliente.endereco = request.form.get('endereco', cliente.endereco).strip()
        cliente.classificacao = request.form.get('classificacao', cliente.classificacao)
        cliente.observacoes = request.form.get('observacoes', cliente.observacoes).strip()
        db.session.commit()
        flash('Cliente atualizado!', 'success')
        return redirect(url_for('clientes'))

    return render_template('cliente_form.html', config=config, cliente=cliente)


@app.route('/clientes/<int:cli_id>/excluir', methods=['POST'])
@login_required
def excluir_cliente(cli_id):
    cliente = Cliente.query.get_or_404(cli_id)
    if cliente.ordens:
        flash('Nao e possivel excluir cliente com ordens de servico.', 'error')
        return redirect(url_for('clientes'))
    db.session.delete(cliente)
    db.session.commit()
    flash('Cliente excluido!', 'success')
    return redirect(url_for('clientes'))


# ==================== ESTOQUE ====================

@app.route('/estoque')
@login_required
def estoque():
    config = get_config()
    busca = request.args.get('busca', '')
    categoria = request.args.get('categoria', '')

    query = Produto.query
    if busca:
        query = query.filter(
            db.or_(
                Produto.nome.ilike(f'%{busca}%'),
                Produto.codigo.ilike(f'%{busca}%'),
                Produto.codigo_barras.ilike(f'%{busca}%'),
            )
        )
    if categoria:
        query = query.filter(Produto.categoria == categoria)

    lista = query.order_by(Produto.nome).all()
    total = Produto.query.count()
    pecas = Produto.query.filter_by(categoria='peca').count()
    acessorios = Produto.query.filter_by(categoria='acessorio').count()

    return render_template('estoque.html', config=config, produtos=lista, busca=busca,
                           categoria=categoria, total=total, pecas=pecas, acessorios=acessorios)


@app.route('/estoque/novo', methods=['GET', 'POST'])
@login_required
def novo_produto():
    config = get_config()
    if request.method == 'POST':
        prod = Produto(
            nome=request.form.get('nome', '').strip(),
            codigo=request.form.get('codigo', '').strip(),
            codigo_barras=request.form.get('codigo_barras', '').strip(),
            categoria=request.form.get('categoria', 'peca'),
            preco_custo=float(request.form.get('preco_custo', 0) or 0),
            preco_venda=float(request.form.get('preco_venda', 0) or 0),
            quantidade_estoque=int(request.form.get('quantidade_estoque', 0) or 0),
            estoque_minimo=int(request.form.get('estoque_minimo', 0) or 0),
            descricao=request.form.get('descricao', '').strip(),
        )
        db.session.add(prod)
        db.session.commit()
        flash('Produto cadastrado!', 'success')
        return redirect(url_for('estoque'))
    return render_template('produto_form.html', config=config, produto=None)


@app.route('/estoque/<int:prod_id>/editar', methods=['GET', 'POST'])
@login_required
def editar_produto(prod_id):
    config = get_config()
    prod = Produto.query.get_or_404(prod_id)

    if request.method == 'POST':
        prod.nome = request.form.get('nome', prod.nome).strip()
        prod.codigo = request.form.get('codigo', prod.codigo).strip()
        prod.codigo_barras = request.form.get('codigo_barras', prod.codigo_barras).strip()
        prod.categoria = request.form.get('categoria', prod.categoria)
        prod.preco_custo = float(request.form.get('preco_custo', prod.preco_custo) or 0)
        prod.preco_venda = float(request.form.get('preco_venda', prod.preco_venda) or 0)
        prod.quantidade_estoque = int(request.form.get('quantidade_estoque', prod.quantidade_estoque) or 0)
        prod.estoque_minimo = int(request.form.get('estoque_minimo', prod.estoque_minimo) or 0)
        prod.descricao = request.form.get('descricao', prod.descricao).strip()
        db.session.commit()
        flash('Produto atualizado!', 'success')
        return redirect(url_for('estoque'))

    return render_template('produto_form.html', config=config, produto=prod)


@app.route('/estoque/<int:prod_id>/excluir', methods=['POST'])
@login_required
def excluir_produto(prod_id):
    prod = Produto.query.get_or_404(prod_id)
    db.session.delete(prod)
    db.session.commit()
    flash('Produto excluido!', 'success')
    return redirect(url_for('estoque'))


# ==================== AGENDA ====================

@app.route('/agenda')
@login_required
def agenda():
    config = get_config()
    eventos = AgendaEvento.query.order_by(AgendaEvento.data_inicio).all()
    return render_template('agenda.html', config=config, eventos=eventos)


@app.route('/agenda/novo', methods=['POST'])
@login_required
def novo_evento():
    titulo = request.form.get('titulo', '').strip()
    desc = request.form.get('descricao', '').strip()
    data_str = request.form.get('data_inicio', '')
    cor = request.form.get('cor', '#00bcd4')
    tipo = request.form.get('tipo', 'geral')

    if titulo and data_str:
        try:
            data_inicio = datetime.strptime(data_str, '%Y-%m-%dT%H:%M')
        except ValueError:
            data_inicio = datetime.strptime(data_str, '%Y-%m-%d')

        evento = AgendaEvento(
            titulo=titulo, descricao=desc,
            data_inicio=data_inicio, cor=cor, tipo=tipo,
        )
        db.session.add(evento)
        db.session.commit()
        flash('Evento adicionado!', 'success')

    return redirect(url_for('agenda'))


@app.route('/agenda/<int:ev_id>/concluir', methods=['POST'])
@login_required
def concluir_evento(ev_id):
    ev = AgendaEvento.query.get_or_404(ev_id)
    ev.concluido = not ev.concluido
    db.session.commit()
    return redirect(url_for('agenda'))


@app.route('/agenda/<int:ev_id>/excluir', methods=['POST'])
@login_required
def excluir_evento(ev_id):
    ev = AgendaEvento.query.get_or_404(ev_id)
    db.session.delete(ev)
    db.session.commit()
    flash('Evento excluido!', 'success')
    return redirect(url_for('agenda'))


@app.route('/api/agenda/eventos')
@login_required
def api_eventos():
    eventos = AgendaEvento.query.all()
    result = []
    for ev in eventos:
        result.append({
            'id': ev.id,
            'title': ev.titulo,
            'start': ev.data_inicio.isoformat(),
            'end': ev.data_fim.isoformat() if ev.data_fim else None,
            'color': ev.cor,
            'extendedProps': {'tipo': ev.tipo, 'concluido': ev.concluido},
        })
    return jsonify(result)


# ==================== CONFIGURACOES ====================


def _salvar_logo(config, file):
    if not file or not file.filename:
        return False
    ext = file.filename.rsplit('.', 1)[-1].lower() if '.' in file.filename else ''
    if ext not in LOGO_EXTENSIONS:
        flash('Formato de logo invalido. Use PNG, JPG, GIF ou WEBP.', 'error')
        return False
    os.makedirs(Config.UPLOAD_FOLDER, exist_ok=True)
    if config.logo_path and os.path.isfile(config.logo_path):
        try:
            os.remove(config.logo_path)
        except OSError:
            pass
    filename = secure_filename(f'logo.{ext}')
    filepath = os.path.join(Config.UPLOAD_FOLDER, filename)
    file.save(filepath)
    config.logo_path = filepath
    return True


@app.route('/configuracoes', methods=['GET'])
@login_required
def configuracoes():
    config = get_config()
    usuarios = Usuario.query.order_by(Usuario.nome).all()
    return render_template(
        'configuracoes.html',
        config=config,
        usuarios=usuarios,
    )


@app.route('/configuracoes/salvar/<secao>', methods=['POST'])
@login_required
def salvar_configuracao(secao):
    config = get_config()

    if secao == 'empresa':
        config.nome_empresa = request.form.get('nome_empresa', config.nome_empresa).strip()
        config.cnpj_cpf = request.form.get('cnpj_cpf', config.cnpj_cpf).strip()
        config.telefone = request.form.get('telefone', config.telefone).strip()
        config.email = request.form.get('email', config.email).strip()
        config.endereco = request.form.get('endereco', config.endereco).strip()
        logo = request.files.get('logo')
        if logo and logo.filename:
            _salvar_logo(config, logo)
        db.session.commit()
        flash('Dados da empresa salvos!', 'success')

    elif secao == 'link':
        config.link_publico_id = request.form.get('link_publico_id', config.link_publico_id).strip()
        db.session.commit()
        flash('Link publico de consulta salvo!', 'success')

    elif secao == 'estoque':
        config.controle_estoque_rigido = 'controle_estoque_rigido' in request.form
        db.session.commit()
        flash('Configuracao de estoque salva!', 'success')

    elif secao == 'numeracao':
        config.numero_inicial_os = int(request.form.get('numero_inicial_os', config.numero_inicial_os) or 1)
        db.session.commit()
        flash('Numeracao de OS salva!', 'success')

    elif secao == 'taxas':
        config.taxa_pix = float(request.form.get('taxa_pix', config.taxa_pix) or 0)
        config.taxa_debito = float(request.form.get('taxa_debito', config.taxa_debito) or 0)
        config.taxa_credito_vista = float(request.form.get('taxa_credito_vista', config.taxa_credito_vista) or 0)
        db.session.commit()
        flash('Taxas de recebimento salvas!', 'success')

    elif secao == 'termos':
        config.termos_entrada = request.form.get('termos_entrada', config.termos_entrada).strip()
        config.termos_saida = request.form.get('termos_saida', config.termos_saida).strip()
        db.session.commit()
        flash('Termos de impressao salvos!', 'success')

    else:
        flash('Secao de configuracao invalida.', 'error')

    return redirect(url_for('configuracoes'))


@app.route('/configuracoes/usuario', methods=['POST'])
@login_required
def add_usuario():
    nome = request.form.get('nome', '').strip()
    email = request.form.get('email', '').strip()
    senha = request.form.get('senha', '').strip()
    perfil = request.form.get('perfil', 'tecnico')

    if nome and email and senha:
        if Usuario.query.filter_by(email=email).first():
            flash('Email ja cadastrado.', 'error')
        else:
            user = Usuario(
                nome=nome, email=email,
                senha_hash=generate_password_hash(senha),
                perfil=perfil,
            )
            db.session.add(user)
            db.session.commit()
            flash('Usuario adicionado!', 'success')

    return redirect(url_for('configuracoes'))


@app.route('/configuracoes/usuario/<int:user_id>/editar', methods=['POST'])
@login_required
def editar_usuario(user_id):
    user = Usuario.query.get_or_404(user_id)
    nome = request.form.get('nome', '').strip()
    email = request.form.get('email', '').strip()
    perfil = request.form.get('perfil', user.perfil)
    ativo = 'ativo' in request.form
    nova_senha = request.form.get('nova_senha', '').strip()

    if not nome or not email:
        flash('Nome e email sao obrigatorios.', 'error')
        return redirect(url_for('configuracoes'))

    existente = Usuario.query.filter(Usuario.email == email, Usuario.id != user_id).first()
    if existente:
        flash('Este email ja esta em uso por outro usuario.', 'error')
        return redirect(url_for('configuracoes'))

    if user_id == current_user.id and not ativo:
        flash('Voce nao pode desativar sua propria conta.', 'error')
        return redirect(url_for('configuracoes'))

    user.nome = nome
    user.email = email
    user.perfil = perfil
    user.ativo = ativo
    if nova_senha:
        if len(nova_senha) < 4:
            flash('A nova senha deve ter pelo menos 4 caracteres.', 'error')
            return redirect(url_for('configuracoes'))
        user.senha_hash = generate_password_hash(nova_senha)

    db.session.commit()
    flash('Usuario atualizado!', 'success')
    return redirect(url_for('configuracoes'))


@app.route('/configuracoes/usuario/<int:user_id>/excluir', methods=['POST'])
@login_required
def excluir_usuario(user_id):
    user = Usuario.query.get_or_404(user_id)

    if user.id == current_user.id:
        flash('Voce nao pode excluir sua propria conta.', 'error')
        return redirect(url_for('configuracoes'))

    if Usuario.query.count() <= 1:
        flash('Nao e possivel excluir o unico usuario do sistema.', 'error')
        return redirect(url_for('configuracoes'))

    db.session.delete(user)
    db.session.commit()
    flash('Usuario excluido!', 'success')
    return redirect(url_for('configuracoes'))


@app.route('/configuracoes/senha', methods=['POST'])
@login_required
def alterar_senha():
    senha_atual = request.form.get('senha_atual', '')
    nova_senha = request.form.get('nova_senha', '')
    confirmar = request.form.get('confirmar_senha', '')

    if not check_password_hash(current_user.senha_hash, senha_atual):
        flash('Senha atual incorreta.', 'error')
    elif nova_senha != confirmar:
        flash('As senhas nao conferem.', 'error')
    elif len(nova_senha) < 4:
        flash('A nova senha deve ter pelo menos 4 caracteres.', 'error')
    else:
        current_user.senha_hash = generate_password_hash(nova_senha)
        db.session.commit()
        flash('Senha alterada com sucesso!', 'success')

    return redirect(url_for('configuracoes'))


# ==================== API BUSCA GLOBAL ====================

@app.route('/api/busca')
@login_required
def busca_global():
    q = request.args.get('q', '').strip()
    if len(q) < 2:
        return jsonify([])

    results = []

    # OS
    oss = OrdemServico.query.join(Cliente).filter(
        db.or_(
            OrdemServico.numero.ilike(f'%{q}%'),
            Cliente.nome.ilike(f'%{q}%'),
            OrdemServico.modelo.ilike(f'%{q}%'),
        )
    ).limit(5).all()
    for o in oss:
        results.append({
            'tipo': 'OS',
            'titulo': f'OS #{o.numero} - {o.cliente.nome}',
            'url': url_for('detalhe_os', os_id=o.id),
        })

    # Clientes
    clis = Cliente.query.filter(
        db.or_(
            Cliente.nome.ilike(f'%{q}%'),
            Cliente.telefone.ilike(f'%{q}%'),
        )
    ).limit(5).all()
    for c in clis:
        results.append({
            'tipo': 'Cliente',
            'titulo': f'{c.nome} - {c.telefone}',
            'url': url_for('editar_cliente', cli_id=c.id),
        })

    return jsonify(results)


# ==================== INIT ====================

def init_db():
    """Inicializa o banco de dados e cria usuario admin padrao."""
    db.create_all()
    os.makedirs(Config.UPLOAD_FOLDER, exist_ok=True)

    # Config padrao
    if not ConfiguracaoLoja.query.first():
        config = ConfiguracaoLoja(
            nome_empresa='Minha Assistencia Tecnica',
            termos_entrada=(
                '1. Declaro que entreguei o aparelho descrito nesta ordem de servico para reparo/manutencao.\n'
                '2. O prazo de entrega previsto e de ate 90 (noventa) dias apos a data de entrada, podendo variar '
                'conforme a complexidade do servico ou disponibilidade de pecas.\n'
                '3. O orcamento sera informado antes da execucao do servico. Caso nao aprovado, o aparelho devera '
                'ser retirado em ate 30 (trinta) dias.\n'
                '4. A loja nao se responsabiliza por dados armazenados no aparelho. Recomenda-se backup previo.\n'
                '5. Aparelhos nao retirados no prazo de 90 dias serao considerados abandonados.\n'
                '6. Declaro estar ciente dos termos acima.'
            ),
            termos_saida=(
                '1. A garantia de {garantia_dias} dias inicia-se na data de retirada/entrega do aparelho.\n'
                '2. A garantia cobre exclusivamente o servico/peca descrito nesta ordem de servico.\n'
                '3. A garantia nao cobre: danos por queda, contato com liquidos, mau uso, oxidacao ou intervencao de terceiros.\n'
                '4. Apresente esta via (2a Via - Cliente) para acionar a garantia.\n'
                '5. Declaro que recebi o aparelho em perfeitas condicoes de funcionamento e estou ciente dos termos acima.'
            ),
        )
        db.session.add(config)

    # Usuario admin
    if not Usuario.query.first():
        admin = Usuario(
            nome='Administrador',
            email='admin@admin.com',
            senha_hash=generate_password_hash('admin'),
            perfil='admin',
        )
        db.session.add(admin)

    # Caixa
    if not CaixaStatus.query.first():
        caixa = CaixaStatus(aberto=True, data_abertura=datetime.utcnow())
        db.session.add(caixa)

    db.session.commit()


if __name__ == '__main__':
    with app.app_context():
        init_db()
    app.run(debug=True, host='0.0.0.0', port=5000)
