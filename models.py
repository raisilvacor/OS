from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin
from datetime import datetime, date
import uuid

db = SQLAlchemy()


class Usuario(UserMixin, db.Model):
    __tablename__ = 'usuarios'
    id = db.Column(db.Integer, primary_key=True)
    nome = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    senha_hash = db.Column(db.String(256), nullable=False)
    perfil = db.Column(db.String(20), default='admin')  # admin, tecnico
    ativo = db.Column(db.Boolean, default=True)
    criado_em = db.Column(db.DateTime, default=datetime.utcnow)


class ConfiguracaoLoja(db.Model):
    __tablename__ = 'configuracao_loja'
    id = db.Column(db.Integer, primary_key=True)
    nome_empresa = db.Column(db.String(200), default='Minha Assistencia')
    cnpj_cpf = db.Column(db.String(20), default='')
    telefone = db.Column(db.String(20), default='')
    email = db.Column(db.String(120), default='')
    endereco = db.Column(db.String(300), default='')
    logo_path = db.Column(db.String(300), default='')
    link_publico_id = db.Column(db.String(50), default='')
    numero_inicial_os = db.Column(db.Integer, default=1)
    controle_estoque_rigido = db.Column(db.Boolean, default=False)
    taxa_pix = db.Column(db.Float, default=0.0)
    taxa_debito = db.Column(db.Float, default=0.0)
    taxa_credito_vista = db.Column(db.Float, default=0.0)
    termos_entrada = db.Column(db.Text, default='')
    termos_saida = db.Column(db.Text, default='')


class Cliente(db.Model):
    __tablename__ = 'clientes'
    id = db.Column(db.Integer, primary_key=True)
    nome = db.Column(db.String(200), nullable=False)
    telefone = db.Column(db.String(20), default='')
    email = db.Column(db.String(120), default='')
    cpf = db.Column(db.String(14), default='')
    endereco = db.Column(db.String(300), default='')
    classificacao = db.Column(db.String(50), default='')
    observacoes = db.Column(db.Text, default='')
    criado_em = db.Column(db.DateTime, default=datetime.utcnow)

    ordens = db.relationship('OrdemServico', backref='cliente', lazy=True)
    orcamentos = db.relationship('Orcamento', backref='cliente', lazy=True)
    vendas = db.relationship('Venda', backref='cliente', lazy=True)


class OrdemServico(db.Model):
    __tablename__ = 'ordens_servico'
    id = db.Column(db.Integer, primary_key=True)
    numero = db.Column(db.String(20), unique=True, nullable=False)
    codigo_acompanhamento = db.Column(db.String(36), unique=True, default=lambda: str(uuid.uuid4())[:8].upper())
    cliente_id = db.Column(db.Integer, db.ForeignKey('clientes.id'), nullable=False)
    tecnico_id = db.Column(db.Integer, db.ForeignKey('usuarios.id'), nullable=True)

    # Aparelho
    marca = db.Column(db.String(100), default='')
    modelo = db.Column(db.String(100), default='')
    senha_aparelho = db.Column(db.String(100), default='')
    defeito_relatado = db.Column(db.Text, default='')

    # Status: recebido, aprovacao, aguardando_peca, em_reparo, pronto, entregue
    status = db.Column(db.String(30), default='recebido')

    # Datas
    data_entrada = db.Column(db.DateTime, default=datetime.utcnow)
    data_previsao = db.Column(db.DateTime, nullable=True)
    data_saida = db.Column(db.DateTime, nullable=True)

    # Valores
    valor_orcamento = db.Column(db.Float, default=0.0)
    valor_final = db.Column(db.Float, default=0.0)
    forma_pagamento = db.Column(db.String(50), default='')
    adiantamento = db.Column(db.Float, default=0.0)

    # Laudo / Observacoes
    laudo_tecnico = db.Column(db.Text, default='')
    observacoes = db.Column(db.Text, default='')
    garantia_dias = db.Column(db.Integer, default=90)

    criado_em = db.Column(db.DateTime, default=datetime.utcnow)
    atualizado_em = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    tecnico = db.relationship('Usuario', backref='ordens', lazy=True)
    pecas_servicos = db.relationship('OSPecaServico', backref='ordem', lazy=True, cascade='all, delete-orphan')
    adiantamentos = db.relationship('Adiantamento', backref='ordem', lazy=True, cascade='all, delete-orphan')
    historico = db.relationship('OSHistorico', backref='ordem', lazy=True, cascade='all, delete-orphan')


class OSPecaServico(db.Model):
    __tablename__ = 'os_pecas_servicos'
    id = db.Column(db.Integer, primary_key=True)
    ordem_id = db.Column(db.Integer, db.ForeignKey('ordens_servico.id'), nullable=False)
    tipo = db.Column(db.String(10), default='servico')  # peca, servico
    descricao = db.Column(db.String(200), nullable=False)
    quantidade = db.Column(db.Integer, default=1)
    valor_unitario = db.Column(db.Float, default=0.0)
    valor_total = db.Column(db.Float, default=0.0)
    produto_id = db.Column(db.Integer, db.ForeignKey('produtos.id'), nullable=True)


class Adiantamento(db.Model):
    __tablename__ = 'adiantamentos'
    id = db.Column(db.Integer, primary_key=True)
    ordem_id = db.Column(db.Integer, db.ForeignKey('ordens_servico.id'), nullable=False)
    valor = db.Column(db.Float, nullable=False)
    forma_pagamento = db.Column(db.String(50), default='Dinheiro')
    data = db.Column(db.DateTime, default=datetime.utcnow)
    observacao = db.Column(db.String(200), default='')


class OSHistorico(db.Model):
    __tablename__ = 'os_historico'
    id = db.Column(db.Integer, primary_key=True)
    ordem_id = db.Column(db.Integer, db.ForeignKey('ordens_servico.id'), nullable=False)
    status_anterior = db.Column(db.String(30))
    status_novo = db.Column(db.String(30))
    descricao = db.Column(db.String(300))
    data = db.Column(db.DateTime, default=datetime.utcnow)
    usuario_id = db.Column(db.Integer, db.ForeignKey('usuarios.id'), nullable=True)


class Orcamento(db.Model):
    __tablename__ = 'orcamentos'
    id = db.Column(db.Integer, primary_key=True)
    numero = db.Column(db.String(20), unique=True, nullable=False)
    cliente_id = db.Column(db.Integer, db.ForeignKey('clientes.id'), nullable=False)
    status = db.Column(db.String(20), default='pendente')  # pendente, aprovado, recusado
    descricao = db.Column(db.Text, default='')
    valor_total = db.Column(db.Float, default=0.0)
    validade = db.Column(db.DateTime, nullable=True)
    criado_em = db.Column(db.DateTime, default=datetime.utcnow)

    itens = db.relationship('OrcamentoItem', backref='orcamento', lazy=True, cascade='all, delete-orphan')


class OrcamentoItem(db.Model):
    __tablename__ = 'orcamento_itens'
    id = db.Column(db.Integer, primary_key=True)
    orcamento_id = db.Column(db.Integer, db.ForeignKey('orcamentos.id'), nullable=False)
    descricao = db.Column(db.String(200), nullable=False)
    quantidade = db.Column(db.Integer, default=1)
    valor_unitario = db.Column(db.Float, default=0.0)
    valor_total = db.Column(db.Float, default=0.0)


class Produto(db.Model):
    __tablename__ = 'produtos'
    id = db.Column(db.Integer, primary_key=True)
    nome = db.Column(db.String(200), nullable=False)
    codigo = db.Column(db.String(50), default='')
    codigo_barras = db.Column(db.String(50), default='')
    categoria = db.Column(db.String(20), default='peca')  # peca, acessorio
    preco_custo = db.Column(db.Float, default=0.0)
    preco_venda = db.Column(db.Float, default=0.0)
    quantidade_estoque = db.Column(db.Integer, default=0)
    estoque_minimo = db.Column(db.Integer, default=0)
    descricao = db.Column(db.Text, default='')
    criado_em = db.Column(db.DateTime, default=datetime.utcnow)


class Venda(db.Model):
    __tablename__ = 'vendas'
    id = db.Column(db.Integer, primary_key=True)
    numero = db.Column(db.String(20), unique=True, nullable=False)
    cliente_id = db.Column(db.Integer, db.ForeignKey('clientes.id'), nullable=True)
    valor_total = db.Column(db.Float, default=0.0)
    desconto = db.Column(db.Float, default=0.0)
    forma_pagamento = db.Column(db.String(50), default='Dinheiro')
    status = db.Column(db.String(20), default='finalizada')
    observacao = db.Column(db.Text, default='')
    criado_em = db.Column(db.DateTime, default=datetime.utcnow)

    itens = db.relationship('VendaItem', backref='venda', lazy=True, cascade='all, delete-orphan')


class VendaItem(db.Model):
    __tablename__ = 'venda_itens'
    id = db.Column(db.Integer, primary_key=True)
    venda_id = db.Column(db.Integer, db.ForeignKey('vendas.id'), nullable=False)
    produto_id = db.Column(db.Integer, db.ForeignKey('produtos.id'), nullable=True)
    descricao = db.Column(db.String(200), nullable=False)
    quantidade = db.Column(db.Integer, default=1)
    valor_unitario = db.Column(db.Float, default=0.0)
    valor_total = db.Column(db.Float, default=0.0)


class MovimentacaoCaixa(db.Model):
    __tablename__ = 'movimentacoes_caixa'
    id = db.Column(db.Integer, primary_key=True)
    tipo = db.Column(db.String(10), nullable=False)  # entrada, saida
    descricao = db.Column(db.String(200), nullable=False)
    valor = db.Column(db.Float, nullable=False)
    forma_pagamento = db.Column(db.String(50), default='Dinheiro')
    categoria = db.Column(db.String(50), default='')
    referencia_tipo = db.Column(db.String(20), default='')  # os, venda, manual
    referencia_id = db.Column(db.Integer, nullable=True)
    data = db.Column(db.DateTime, default=datetime.utcnow)


class FechamentoCaixa(db.Model):
    __tablename__ = 'fechamentos_caixa'
    id = db.Column(db.Integer, primary_key=True)
    data_abertura = db.Column(db.DateTime, nullable=False)
    data_fechamento = db.Column(db.DateTime, default=datetime.utcnow)
    total_entradas = db.Column(db.Float, default=0.0)
    total_saidas = db.Column(db.Float, default=0.0)
    saldo = db.Column(db.Float, default=0.0)
    observacao = db.Column(db.Text, default='')


class CaixaStatus(db.Model):
    __tablename__ = 'caixa_status'
    id = db.Column(db.Integer, primary_key=True)
    aberto = db.Column(db.Boolean, default=True)
    data_abertura = db.Column(db.DateTime, default=datetime.utcnow)


class AgendaEvento(db.Model):
    __tablename__ = 'agenda_eventos'
    id = db.Column(db.Integer, primary_key=True)
    titulo = db.Column(db.String(200), nullable=False)
    descricao = db.Column(db.Text, default='')
    data_inicio = db.Column(db.DateTime, nullable=False)
    data_fim = db.Column(db.DateTime, nullable=True)
    cor = db.Column(db.String(7), default='#00bcd4')
    tipo = db.Column(db.String(30), default='geral')  # geral, retirada, entrega
    cliente_id = db.Column(db.Integer, db.ForeignKey('clientes.id'), nullable=True)
    ordem_id = db.Column(db.Integer, db.ForeignKey('ordens_servico.id'), nullable=True)
    concluido = db.Column(db.Boolean, default=False)
    criado_em = db.Column(db.DateTime, default=datetime.utcnow)
