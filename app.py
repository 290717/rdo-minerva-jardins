# =====================================================================
#  RDO DIGITAL / GESTÃO DE CAMPO — SaaS MULTIOBRAS
#  Streamlit + Supabase (Postgres + Storage) + FPDF2
#
#  Perfis
#    • estagiario  -> acessa SOMENTE a obra vinculada no cadastro;
#                     não vê o Coordenador Geral nem exclui registros.
#    • coordenador -> seletor "Obra" (Todas as Obras ou uma), painel
#                     com semáforo em tempo real, edição, exclusão e
#                     cadastro de obras e usuários.
#
#  Secrets (.streamlit/secrets.toml ou Streamlit Cloud > Settings > Secrets):
#    SUPABASE_URL = "https://xxxx.supabase.co"
#    SUPABASE_KEY = "<chave service_role>"
# =====================================================================

from __future__ import annotations

import html
import io
import os
import re
import time
import uuid
from datetime import date, datetime
from zoneinfo import ZoneInfo

import bcrypt
import numpy as np
import pandas as pd
import streamlit as st
from fpdf import FPDF
from fpdf.enums import MethodReturnValue, XPos, YPos
from PIL import Image, ImageOps
from supabase import create_client

# ---------------------------------------------------------------------
# CONFIGURAÇÕES
# ---------------------------------------------------------------------
MARCA_PADRAO = "MESTRA ZERO"                 # nome do produto (troque em Secrets: MARCA = "...")
SLOGAN_PADRAO = "Do marco zero à entrega"     # troque em Secrets: SLOGAN = "..."
TZ = ZoneInfo("America/Sao_Paulo")          # o servidor do Streamlit roda em UTC
BUCKET = "fotos-rdo"
FOTO_LARGURA_MAX = 1024
FOTO_QUALIDADE = 75
SEMAFORO_SEG = 60
MAX_TENTATIVAS_LOGIN = 5
BLOQUEIO_LOGIN_SEG = 300
TODAS = "__TODAS__"

CLIMAS = ("Sol", "Nublado", "Chuva Fraca", "Chuva Forte")
CONDICOES = ("Praticável", "Parcialmente Impraticável", "Totalmente Impraticável")
VINCULOS = ["ADM", "Empreiteira", "Diária", "Outros"]
VISITAS_PADRAO = ["Fiscalização / Prefeitura", "Cliente / Proprietário", "Projetista",
                  "Concessionária (energia / água)", "Outros Fornecedores"]
FUNCOES = (["Engenheiro Civil", "Estagiário(a)", "Administrativo", "Mestre de obras", "Encarregado"]
           + sorted(["Pedreiro", "Servente", "Carpinteiro", "Armador", "Eletricista", "Encanador",
                     "Pintor", "Gesseiro", "Drywall", "Azulejista", "Operador de máquina",
                     "Operador de cremalheira", "Instalador de ar-condicionado", "Impermeabilizador",
                     "Técnico de segurança", "Almoxarife", "Bloqueiro", "Ajudante"]))
PAVIMENTOS = ("Subsolo", "Térreo", "1º Pavimento", "2º Pavimento", "3º Pavimento",
              "4º Pavimento", "5º Pavimento", "6º Pavimento", "7º Pavimento",
              "8º Pavimento", "9º Pavimento", "Cobertura", "Fachada", "Área Comum",
              "Canteiro (geral)", "Escritório da Obra")
FCKS = ("25 MPa", "30 MPa", "35 MPa", "40 MPa", "45 MPa")
DISCIPLINAS = ("Alvenaria / Estrutura", "Poços Banheiros", "Hidráulica", "Elétrica",
               "Fachada / Monocapa", "Acabamento / Revestimento", "Outros")
STATUS_RNC = ("Aberta", "Em Correção", "Concluída")
STATUS_SERVICO = ("Iniciado", "Em Andamento", "Concluído", "Paralisado")
DIAS_SEMANA = ["Segunda-feira", "Terça-feira", "Quarta-feira", "Quinta-feira",
               "Sexta-feira", "Sábado", "Domingo"]

# coluna de data de cada tabela (as datas são texto dd/mm/aaaa)
COL_DATA = {"rdo_diario": "data", "alocacao_equipes": "data",
            "concretagem": "data", "issues": "data_abertura"}
COLUNAS_OCULTAS = ["obra_id", "usuario_id", "created_at", "atividades_frentes",
                   "enviado_em", "origem_equipes_id"]

# cores do PDF — relatório técnico corporativo (azul-marinho + cinza claro)
MARINHO = (27, 54, 93)              # #1B365D
TEXTO = (33, 37, 41)
CINZA_TEXTO = (96, 104, 112)
CINZA_FUNDO = (245, 247, 250)       # caixas de metadados / observação
CINZA_BORDA = (200, 210, 222)
AZUL_CLARO = (226, 233, 242)        # cabeçalho das colunas da tabela
ZEBRA = (244, 247, 250)
TOTAL_FUNDO = (232, 238, 245)
OBS_AMARELO = (255, 248, 225)       # modelo 1
OBS_AMARELO_BORDA = (232, 190, 100)
OBS_AMARELO_TEXTO = (110, 70, 0)

# ---------------------------------------------------------------------
# PÁGINA E ESTILO (o mesmo menu lateral claro com botões arredondados)
# ---------------------------------------------------------------------
st.set_page_config(page_title="RDO Digital · Gestão de Campo", layout="wide", page_icon="📋")

st.markdown("""
<style>
    [data-testid="stSidebar"] div[role="radiogroup"] > label {
        padding: 10px 14px;
        border-radius: 12px;
        margin-bottom: 6px;
        transition: background 0.2s;
    }
    [data-testid="stSidebar"] div[role="radiogroup"] > label:hover {
        background-color: rgba(27, 54, 93, 0.06);
    }
    [data-testid="stSidebar"] div[role="radiogroup"] > label:has(input:checked) {
        background-color: #E2E9F2;
        box-shadow: inset 3px 0 0 #1B365D;
    }
    [data-testid="stSidebar"] div[role="radiogroup"] > label:has(input:checked) * {
        color: #1B365D !important;
        font-weight: 600;
    }
    [data-testid="stSidebar"] {
        background-color: #F4F6F9;
        border-right: 1px solid #DDE4EC;
    }
    /* identidade corporativa: azul-marinho #1B365D */
    .app-top{display:flex;justify-content:space-between;align-items:center;gap:16px;
        background:#1B365D;color:#fff;border-radius:6px;padding:16px 22px;margin:0 0 18px}
    .app-top .marca{font-size:1.25rem;font-weight:700;letter-spacing:.14em}
    .app-top .sub{font-size:.82rem;color:#C9D6E6;margin-top:2px}
    .app-top .obra{text-align:right;line-height:1.25}
    .app-top .obra span{display:block;font-size:.72rem;color:#C9D6E6;text-transform:uppercase;letter-spacing:.08em}
    .app-top .obra b{font-size:1rem;font-weight:600}
    .login-top{background:#1B365D;color:#fff;border-radius:6px 6px 0 0;padding:22px 24px;margin-top:8vh}
    .login-top .marca{font-size:1.35rem;font-weight:700;letter-spacing:.16em}
    .login-top .sub{font-size:.82rem;color:#C9D6E6;margin-top:3px}
    .login-txt{margin-bottom:6px}
    .login-cliente{font-size:.72rem;color:#606870;text-transform:uppercase;letter-spacing:.08em;margin-bottom:2px}
    .login-txt h3{margin:0 0 4px;padding:0;font-size:1.05rem;color:#1B365D;font-weight:700}
    .login-txt p{font-size:.85rem;color:#606870;margin:0 0 10px}
    .login-rodape{text-align:center;font-size:.75rem;color:#8A949C;margin-top:8px;line-height:1.6}
    .assinatura{font-size:.7rem;color:#A0A8B0;letter-spacing:.04em}
    .assinatura.sb{display:block;text-align:center;margin-top:10px}
    .sb-obra{border-left:3px solid #1B365D;padding:2px 0 2px 10px;margin:6px 0 4px;line-height:1.3}
    .sb-obra span{display:block;font-size:.72rem;color:#606870;text-transform:uppercase;letter-spacing:.06em}
    .sb-obra b{font-size:1rem;color:#1B365D}
    .sb-user{line-height:1.3;margin-bottom:8px}
    .sb-user b{display:block;font-size:.9rem}
    .sb-user span{font-size:.75rem;color:#606870}
    @media (max-width:700px){.app-top{flex-direction:column;align-items:flex-start}.app-top .obra{text-align:left}}
    /* botões principais no azul-marinho da identidade */
    button[data-testid="stBaseButton-primary"], button[data-testid="stBaseButton-primaryFormSubmit"],
    button[kind="primary"], button[kind="primaryFormSubmit"]{
        background-color:#1B365D !important; border-color:#1B365D !important; color:#fff !important}
    button[data-testid="stBaseButton-primary"]:hover, button[data-testid="stBaseButton-primaryFormSubmit"]:hover,
    button[kind="primary"]:hover, button[kind="primaryFormSubmit"]:hover{
        background-color:#24477A !important; border-color:#24477A !important}
</style>
""", unsafe_allow_html=True)


# =====================================================================
# CONEXÃO E UTILIDADES
# =====================================================================
@st.cache_resource
def init_connection():
    url = st.secrets["SUPABASE_URL"]
    key = st.secrets.get("SUPABASE_SERVICE_KEY") or st.secrets["SUPABASE_KEY"]
    return create_client(url, key)


supabase = init_connection()
MARCA = str(st.secrets.get("MARCA", MARCA_PADRAO)).upper()
CLIENTE = str(st.secrets.get("CLIENTE", ""))         # ex.: CLIENTE = "Construtora Minerva"
SLOGAN = str(st.secrets.get("SLOGAN", SLOGAN_PADRAO))


def storage():
    return supabase.storage.from_(BUCKET)


def agora() -> datetime:
    return datetime.now(TZ)


def hoje() -> date:
    return agora().date()


def fmt(d: date) -> str:
    return d.strftime("%d/%m/%Y")


def hoje_str() -> str:
    return fmt(hoje())


def para_data(texto) -> date | None:
    ts = pd.to_datetime(str(texto).strip(), dayfirst=True, errors="coerce")
    return None if pd.isna(ts) else ts.date()


def ordenar_datas(datas, reverso=True) -> list[str]:
    validas = [d for d in set(datas) if str(d).strip() and para_data(d)]
    return sorted(validas, key=para_data, reverse=reverso)


def hora_local(ts) -> str:
    if not ts:
        return ""
    try:
        return pd.to_datetime(ts, utc=True).tz_convert(TZ).strftime("%H:%M")
    except (ValueError, TypeError):
        return ""


def limpo(v):
    """Converte valores do pandas/numpy em JSON aceito pelo Supabase."""
    if isinstance(v, (list, dict)) or v is None:
        return v
    try:
        if pd.isna(v):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(v, np.generic):
        v = v.item()
    if isinstance(v, (datetime, pd.Timestamp)):
        return v.isoformat()
    if isinstance(v, date):
        return fmt(v)
    if isinstance(v, str):
        return v.strip()
    return v


def inteiro(v) -> int:
    n = pd.to_numeric(v, errors="coerce")
    return 0 if pd.isna(n) else int(n)


def registros(df: pd.DataFrame) -> list[dict]:
    """Linhas do DataFrame como dicts, com célula vazia (NaN) virando None."""
    return df.astype(object).where(df.notna(), None).to_dict("records")


def linha_valida(e: dict) -> bool:
    """Lançamento de equipe com algum conteúdo (linhas apagadas/vazias não contam)."""
    def tem(v):
        return v is not None and not (isinstance(v, float) and v != v) and str(v).strip() not in ("", "-")
    return any(tem(e.get(c)) for c in ("empresa", "funcao", "servico", "colaborador"))


def pessoas(v) -> int:
    """Quantidade de uma alocação. Registros antigos sem quantidade contam como 1 pessoa."""
    n = pd.to_numeric(v, errors="coerce")
    return 1 if pd.isna(n) else int(n)


def comprimir_foto(conteudo: bytes, largura_max=FOTO_LARGURA_MAX, qualidade=FOTO_QUALIDADE):
    """Corrige a rotação do celular, converte para JPEG e limita a 1024 px (~150 KB)."""
    img = Image.open(io.BytesIO(conteudo))
    img = ImageOps.exif_transpose(img)
    if img.mode != "RGB":
        img = img.convert("RGB")
    img.thumbnail((largura_max, largura_max), Image.Resampling.LANCZOS)
    buffer = io.BytesIO()
    img.save(buffer, format="JPEG", optimize=True, quality=qualidade)
    return buffer.getvalue(), img.width, img.height


# =====================================================================
# OBRAS
# =====================================================================
@st.cache_data(ttl=60, show_spinner=False)
def carregar_obras(somente_ativas: bool = True) -> list[dict]:
    q = supabase.table("obras").select("*").order("nome_obra")
    if somente_ativas:
        q = q.eq("ativa", True)
    return q.execute().data or []


def obra_por_id(obra_id) -> dict:
    return next((o for o in carregar_obras(False) if o["id"] == obra_id), {})


def texto_para_lista(texto) -> list[str]:
    """'Cerqueira\nDWG, FG' -> ['Cerqueira', 'DWG', 'FG'] (uma por linha ou separadas por vírgula)."""
    itens = re.split(r"[\n,;]+", str(texto or ""))
    return [i.strip() for i in itens if i.strip()]


def unicos(valores) -> list[str]:
    """Remove vazios e repetidos (sem diferenciar maiúsculas), mantendo a ordem."""
    vistos, saida = set(), []
    for v in valores:
        v = str(v or "").strip()
        if v and v.lower() not in vistos and v.lower() not in ("none", "nan", "-"):
            vistos.add(v.lower())
            saida.append(v)
    return saida


def empresas_da_obra(obra: dict, lancadas=()) -> list[str]:
    """Construtora da obra + empresas cadastradas pelo coordenador + as já lançadas na obra."""
    return unicos([obra.get("construtora")] + texto_para_lista(obra.get("empresas_parceiras"))
                  + sorted(lancadas, key=lambda x: str(x).lower()))


def nome_obra(obra_id) -> str:
    return obra_por_id(obra_id).get("nome_obra", "—")


@st.cache_data(ttl=3000, show_spinner=False)
def url_assinada(caminho: str) -> str | None:
    try:
        res = storage().create_signed_url(caminho, 3600)
        return res.get("signedURL") or res.get("signedUrl")
    except Exception:
        return None


def imagem_capa(obra: dict):
    """Aceita URL http, arquivo do repositório (ex.: 'predio Nazaré.jpg') ou caminho no Storage."""
    ref = (obra or {}).get("foto_capa_url")
    if not ref:
        return None
    if ref.startswith("http"):
        return ref
    if os.path.exists(ref):
        return ref
    return url_assinada(ref)


# =====================================================================
# LOGIN E PERMISSÕES
# =====================================================================
def usuario() -> dict | None:
    return st.session_state.get("user")


def eh_coordenador() -> bool:
    u = usuario()
    return bool(u) and u.get("perfil") == "coordenador"


def hash_senha(senha: str) -> str:
    return bcrypt.hashpw(senha.encode("utf-8"), bcrypt.gensalt(rounds=12)).decode("utf-8")


def confere_senha(senha: str, senha_hash) -> bool:
    try:
        return bcrypt.checkpw(senha.encode("utf-8"), (senha_hash or "").encode("utf-8"))
    except (ValueError, TypeError):
        return False


def erro_senha(senha: str) -> str | None:
    if len(senha) < 8:
        return "A senha precisa ter pelo menos 8 caracteres."
    if senha.isalpha() or senha.isdigit():
        return "Misture letras e números na senha."
    return None


def tela_login():
    _, meio, _ = st.columns([1, 1.15, 1])
    with meio:
        cliente = ""
        st.markdown(
            f'<div class="login-top"><div class="marca">{html.escape((CLIENTE or MARCA).upper())}</div>'
            f'<div class="sub">Relatório Diário de Obra · Gestão de Campo</div></div>'
            # só na tela de login: o formulário vira o corpo do mesmo cartão
            '<style>[data-testid="stForm"]{border:1px solid #D5DDE7;border-top:0;'
            'border-radius:0 0 6px 6px;margin-top:-1rem;padding:20px 24px 22px;background:#FFFFFF}</style>',
            unsafe_allow_html=True)
        bloqueio = st.session_state.get("bloqueio_ate", 0)
        if time.time() < bloqueio:
            st.error(f"Muitas tentativas incorretas. Aguarde {int(bloqueio - time.time())} segundos.")
            st.stop()
        with st.form("login"):
            st.markdown(f'{cliente}<div class="login-txt"><h3>Acesso ao sistema</h3>'
                        '<p>Entre com o e-mail e a senha fornecidos pelo coordenador da obra.</p></div>',
                        unsafe_allow_html=True)
            email = st.text_input("E-mail").strip().lower()
            senha = st.text_input("Senha", type="password")
            entrar = st.form_submit_button("Entrar", type="primary", width="stretch")
        st.markdown('<p class="login-rodape">Acesso restrito a colaboradores autorizados.<br>'
                    f'<span class="assinatura">Plataforma {html.escape(MARCA.title())} · '
                    f'{html.escape(SLOGAN)}</span></p>',
                    unsafe_allow_html=True)

    if not entrar:
        st.stop()

    res = (supabase.table("usuarios").select("*").eq("email", email)
           .eq("ativo", True).limit(1).execute().data)
    u = res[0] if res else None

    if not u or not confere_senha(senha, u.get("senha_hash")):
        n = st.session_state.get("erros_login", 0) + 1
        st.session_state["erros_login"] = n
        if n >= MAX_TENTATIVAS_LOGIN:
            st.session_state["bloqueio_ate"] = time.time() + BLOQUEIO_LOGIN_SEG
            st.session_state["erros_login"] = 0
        with meio:
            st.error("E-mail ou senha inválidos.")
        st.stop()

    if u["perfil"] == "estagiario":
        obra = obra_por_id(u.get("obra_id"))
        if not obra or not obra.get("ativa"):
            with meio:
                st.error("Sua obra está inativa ou não foi encontrada. Fale com o coordenador.")
            st.stop()

    supabase.table("usuarios").update({"ultimo_login": agora().isoformat()}).eq("id", u["id"]).execute()
    u.pop("senha_hash", None)                  # o hash nunca fica na sessão
    st.session_state.clear()
    st.session_state["user"] = u
    st.rerun()


def obra_escopo() -> str | None:
    """Estagiário: SEMPRE a obra do cadastro. Coordenador: seletor (None = Todas as Obras)."""
    u = usuario()
    if u["perfil"] == "estagiario":
        return u["obra_id"]
    sel = st.session_state.get("obra_sel", TODAS)
    return None if sel == TODAS else sel


def garantir_obra(obra_id) -> str:
    """Barreira antes de qualquer gravação."""
    if not obra_id:
        st.error("Selecione uma obra em 'Obra' (menu lateral) para lançar dados.")
        st.stop()
    if not eh_coordenador() and obra_id != usuario()["obra_id"]:
        st.error("Acesso negado a esta obra.")
        st.stop()
    return obra_id


def somente_coordenador():
    if not eh_coordenador():
        st.error("Ação permitida apenas ao Coordenador Geral.")
        st.stop()


def aviso_escolher_obra():
    st.info("Você está em **Todas as Obras**. Escolha uma obra em 'Obra' (menu lateral) "
            "para lançar dados. O acompanhamento geral fica em Coordenador Geral.")


# =====================================================================
# ACESSO AOS DADOS (sempre filtrado pela obra do usuário)
# =====================================================================
def consulta(nome_tabela: str, colunas: str = "*", obra_id="__ESCOPO__"):
    escopo = obra_escopo() if obra_id == "__ESCOPO__" else obra_id
    q = supabase.table(nome_tabela).select(colunas)
    if escopo:
        return q.eq("obra_id", escopo)
    if not eh_coordenador():
        raise PermissionError("Usuário sem obra vinculada.")
    return q


def carregar_dados(nome_tabela: str, **filtros) -> pd.DataFrame:
    try:
        q = consulta(nome_tabela)
        for coluna, valor in filtros.items():
            q = q.eq(coluna, valor)
        df = pd.DataFrame(q.order("id").execute().data)
        if not df.empty:
            colunas_dados = [c for c in df.columns if c not in ["id"] + COLUNAS_OCULTAS]
            if colunas_dados:
                df = df.dropna(how="all", subset=colunas_dados)
                df = df[~(df[colunas_dados].astype(str)
                          .apply(lambda x: x.str.strip().isin(["", "None", "nan"])).all(axis=1))]
        return df
    except PermissionError:
        raise
    except Exception:
        return pd.DataFrame()


def salvar_dados(dados_dict: dict, nome_tabela: str, obra_id: str) -> bool:
    garantir_obra(obra_id)
    try:
        supabase.table(nome_tabela).insert(
            {**dados_dict, "obra_id": obra_id, "usuario_id": usuario()["id"]}).execute()
        return True
    except Exception as e:
        st.error(f"Erro ao salvar no banco ({nome_tabela}): {e}")
        return False


def atualizar_dados(dados_dict: dict, nome_tabela: str, registro_id) -> bool:
    try:
        q = supabase.table(nome_tabela).update(dados_dict).eq("id", registro_id)
        if not eh_coordenador():                       # estagiário só altera a própria obra
            q = q.eq("obra_id", usuario()["obra_id"])
        q.execute()
        return True
    except Exception as e:
        st.error(f"Erro ao atualizar no banco ({nome_tabela}): {e}")
        return False


def excluir_registro(nome_tabela: str, registro_id) -> bool:
    somente_coordenador()
    try:
        supabase.table(nome_tabela).delete().eq("id", registro_id).execute()
        return True
    except Exception as e:
        st.error(f"Erro ao excluir ({nome_tabela}): {e}")
        return False


def com_coluna_obra(df: pd.DataFrame) -> pd.DataFrame:
    if not df.empty and "obra_id" in df.columns and obra_escopo() is None:
        df = df.copy()
        df.insert(0, "Obra", df["obra_id"].map(nome_obra))
    return df


def para_exibir(df: pd.DataFrame) -> pd.DataFrame:
    df = com_coluna_obra(df)
    return df.drop(columns=["id"] + COLUNAS_OCULTAS, errors="ignore")


# =====================================================================
# FOTOS NO SUPABASE STORAGE
# =====================================================================
def salvar_foto(obra_id: str, data_txt: str, conteudo_bruto: bytes, legenda: str):
    garantir_obra(obra_id)
    conteudo, w, h = comprimir_foto(conteudo_bruto)
    caminho = f"{obra_id}/{para_data(data_txt).isoformat()}/{uuid.uuid4().hex}.jpg"
    storage().upload(caminho, conteudo, {"content-type": "image/jpeg", "upsert": "false"})
    supabase.table("rdo_fotos").insert({
        "obra_id": obra_id, "data": data_txt, "storage_path": caminho,
        "legenda": (legenda or "").strip() or None, "largura_px": w, "altura_px": h,
        "tamanho_bytes": len(conteudo), "usuario_id": usuario()["id"],
    }).execute()


def listar_fotos(obra_id: str, data_txt: str) -> list[dict]:
    return (supabase.table("rdo_fotos").select("*").eq("obra_id", obra_id)
            .eq("data", data_txt).order("created_at").execute().data or [])


def excluir_fotos(fotos: list[dict]):
    somente_coordenador()
    if fotos:
        storage().remove([f["storage_path"] for f in fotos])
        supabase.table("rdo_fotos").delete().in_("id", [f["id"] for f in fotos]).execute()


def baixar_foto(caminho: str) -> bytes | None:
    try:
        return storage().download(caminho)
    except Exception:
        return None


# =====================================================================
# PDF — RELATÓRIO TÉCNICO CORPORATIVO (azul-marinho #1B365D + cinza claro)
#   modelo="cards" -> Modelo 2: cabeçalho institucional, grade de
#                     metadados, atividades em cards de 2 colunas
#   modelo="lista" -> Modelo 1: lista sequencial em 1 coluna, caixa de
#                     observação amarela/bege
# =====================================================================
FONTES_DEJAVU = [os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts"),
                 "/usr/share/fonts/truetype/dejavu"]


def _pasta_dejavu() -> str | None:
    for pasta in FONTES_DEJAVU:
        if all(os.path.exists(os.path.join(pasta, f)) for f in
               ("DejaVuSans.ttf", "DejaVuSans-Bold.ttf", "DejaVuSans-Oblique.ttf")):
            return pasta
    return None


PASTA_DEJAVU = _pasta_dejavu()
UNICODE = PASTA_DEJAVU is not None


def _t(v) -> str:
    """Texto do PDF. Com DejaVu aceita qualquer acento/símbolo; sem ela, cai para latin-1."""
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return ""
    s = str(v).replace(" ", " ")
    if UNICODE:
        return s
    for a, b in {"–": "-", "—": "-", "“": '"', "”": '"', "‘": "'", "’": "'",
                 "•": "-", "…": "...", "±": "+/-"}.items():
        s = s.replace(a, b)
    return s.encode("latin-1", "replace").decode("latin-1")


def _md(v) -> str:
    """Texto do usuário dentro de multi_cell(markdown=True): neutraliza os marcadores."""
    return _t(v).replace("**", "*").replace("__", "_").replace("--", "-")


TEXTO_CLIMA = {"Sol": "ensolarada", "Nublado": "nublada",
               "Chuva Fraca": "com chuva fraca", "Chuva Forte": "com chuva forte"}


def texto_clima(rdo: dict) -> str:
    """'Manhã ensolarada; tarde com chuva forte. 2h de paralisação por chuva.'"""
    m, t = rdo.get("clima_manha"), rdo.get("clima_tarde")
    if not (m or t):
        return "-"
    partes = []
    if m:
        partes.append(f"Manhã {TEXTO_CLIMA[m]}" if m in TEXTO_CLIMA else f"Manhã: {m}")
    if t:
        partes.append(f"tarde {TEXTO_CLIMA[t]}" if t in TEXTO_CLIMA else f"tarde: {t}")
    s = "; ".join(partes) + "."
    horas = pd.to_numeric(rdo.get("horas_paradas"), errors="coerce")
    if not pd.isna(horas) and horas > 0:
        s += f" {horas:g}h de paralisação por chuva."
    if rdo.get("condicao") and rdo.get("condicao") != "Praticável":
        s += f" Canteiro: {rdo['condicao']}."
    return s


class PDFRDO(FPDF):
    def __init__(self, modelo: str = "cards"):
        super().__init__(orientation="P", unit="mm", format="A4")
        self.modelo = modelo
        self.set_margins(14, 12, 14)
        self.set_auto_page_break(auto=True, margin=15)
        self.c_margin = 1.8                       # respiro interno das células
        self.rodape = ""
        if UNICODE:
            self.add_font("DejaVu", "", os.path.join(PASTA_DEJAVU, "DejaVuSans.ttf"))
            self.add_font("DejaVu", "B", os.path.join(PASTA_DEJAVU, "DejaVuSans-Bold.ttf"))
            self.add_font("DejaVu", "I", os.path.join(PASTA_DEJAVU, "DejaVuSans-Oblique.ttf"))
            self.fonte = "DejaVu"
        else:
            self.fonte = "Helvetica"

    # ------------------------------------------------------------ base
    def normalize_text(self, text):
        """Sem a fonte DejaVu, troca qualquer caractere fora do latin-1 em vez de dar erro."""
        if not UNICODE and isinstance(text, str):
            text = _t(text)
        return super().normalize_text(text)

    def f(self, estilo: str = "", tamanho: float = 8.5, cor=TEXTO):
        self.set_font(self.fonte, estilo, tamanho)
        self.set_text_color(*cor)

    def fundo(self, rgb):
        self.set_fill_color(*rgb)

    def traco(self, rgb, espessura: float = 0.2):
        self.set_draw_color(*rgb)
        self.set_line_width(espessura)

    def footer(self):
        self.set_y(-10)
        self.f("", 6.5, CINZA_TEXTO)
        self.cell(0, 4, _t(self.rodape))
        self.set_x(self.l_margin)
        self.cell(0, 4, _t(f"Página {self.page_no()} de {{nb}}"), align="R")

    def caber(self, altura: float) -> bool:
        if self.get_y() + altura > self.page_break_trigger:
            self.add_page()
            return True
        return False

    def n_linhas(self, largura: float, texto: str, alt_linha: float, markdown=False) -> int:
        try:
            return max(1, len(self.multi_cell(largura, alt_linha, texto, dry_run=True, align="L",
                                              markdown=markdown, output=MethodReturnValue.LINES)))
        except TypeError:
            return max(1, int(self.get_string_width(texto.replace("**", "")) / max(largura - 2, 1)) + 1)

    def cortar(self, texto, largura: float) -> str:
        s = _t(texto)
        if self.get_string_width(s) <= largura - 2:
            return s
        while s and self.get_string_width(s + "...") > largura - 2:
            s = s[:-1]
        return s + "..."

    def rotulo_valor(self, x, y, w, rotulo, valor, tam=8, quebra=False):
        """Metadado: 'Rótulo:' em negrito + valor (na mesma linha ou abaixo)."""
        self.set_xy(x + 2, y)
        self.f("", tam, TEXTO)
        sep = "\n" if quebra else " "
        self.multi_cell(w - 4, 4.2, f"**{_md(rotulo)}:**{sep}{_md(valor or '-')}", markdown=True, align="L",
                        new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    def caixa(self, x, y, w, h, preenchimento=CINZA_FUNDO, borda=CINZA_BORDA):
        self.fundo(preenchimento)
        self.traco(borda)
        self.rect(x, y, w, h, style="DF")

    def barra_secao(self, texto: str):
        self.caber(20)
        self.ln(2)
        y = self.get_y()
        self.fundo(MARINHO)
        self.rect(self.l_margin, y, self.epw, 6.4, style="F")
        self.set_xy(self.l_margin + 0.7, y)
        self.f("B", 8.6, (255, 255, 255))
        self.cell(self.epw - 2, 6.4, _t(texto.upper()))
        self.set_xy(self.l_margin, y + 6.4)

    # ----------------------------------------------- cabeçalho modelo 2
    def cabecalho_cards(self, obra: dict, rdo: dict, d: date):
        x0, w = self.l_margin, self.epw
        self.set_xy(x0, 13)
        self.f("B", 15.5, MARINHO)
        self.cell(w - 45, 8, _t("RELATÓRIO DIÁRIO DE OBRA (RDO)"))
        self.set_xy(x0 + w - 45, 15)
        self.f("", 8, CINZA_TEXTO)
        self.multi_cell(45, 4, f"**Data:** {_md(fmt(d))}", markdown=True, align="R")
        self.set_xy(x0, 21.5)
        self.f("", 8.6, CINZA_TEXTO)
        self.cell(w, 5, _t(f'{obra.get("construtora") or ""} — Obra: {obra.get("nome_obra") or ""}'))
        self.traco(MARINHO, 0.6)
        self.line(x0, 28.5, x0 + w, 28.5)

        # grade de metadados (caixas cinza-claro)
        y = 31.5
        c1, c2 = w * 0.515, w * 0.345
        c3 = w - c1 - c2
        h1 = 10.5
        self.caixa(x0, y, c1, h1)
        self.caixa(x0 + c1, y, c2, h1)
        self.caixa(x0 + c1 + c2, y, c3, h1)
        self.rotulo_valor(x0, y + 3.2, c1, "Obra", obra.get("nome_obra"))
        self.rotulo_valor(x0 + c1, y + 3.2, c2, "Construtora", obra.get("construtora"))
        self.rotulo_valor(x0 + c1 + c2, y + 1.2, c3, "Data", fmt(d), quebra=True)
        y += h1
        self.f("", 8)
        clima = texto_clima(rdo)
        h2 = self.n_linhas(w - 4, f"**Condições Climáticas:** {_md(clima)}", 4.2, True) * 4.2 + 2.8
        self.caixa(x0, y, w, h2)
        self.rotulo_valor(x0, y + 1.4, w, "Condições Climáticas", clima)
        y += h2
        h3 = 7
        self.caixa(x0, y, c1, h3)
        self.caixa(x0 + c1, y, w - c1, h3)
        self.rotulo_valor(x0, y + 1.4, c1, "Elaboração", rdo.get("elaborado_por"))
        self.rotulo_valor(x0 + c1, y + 1.4, w - c1, "Engenheiro Responsável",
                          obra.get("engenheiro_responsavel"))
        self.set_xy(x0, y + h3 + 2)

    # ----------------------------------------------- cabeçalho modelo 1
    def cabecalho_lista(self, obra: dict, rdo: dict, d: date):
        x0, w = self.l_margin, self.epw
        self.set_xy(x0, 13)
        self.f("B", 9, MARINHO)
        self.cell(w, 5, _t(f'{obra.get("construtora") or ""} — OBRA: {obra.get("nome_obra") or ""}'.upper()))
        self.set_xy(x0, 19)
        self.f("B", 13.5, (25, 25, 25))
        self.cell(w, 7, _t("RELATÓRIO DIÁRIO DE OBRA (RDO)"))
        self.traco(MARINHO, 0.5)
        self.line(x0, 28, x0 + w, 28)

        y = 31
        c1 = w * 0.32
        linhas = [(("Data", fmt(d)), ("Condições Climáticas", texto_clima(rdo))),
                  (("Elaborado por", rdo.get("elaborado_por")),
                   ("Engenheiro Responsável", obra.get("engenheiro_responsavel")))]
        for esq, dir_ in linhas:
            self.f("", 8)
            h = max(self.n_linhas(c1 - 4, f"**{_md(esq[0])}:** {_md(esq[1] or '-')}", 4.2, True),
                    self.n_linhas(w - c1 - 4, f"**{_md(dir_[0])}:** {_md(dir_[1] or '-')}", 4.2, True)) * 4.2 + 3.5
            self.caixa(x0, y, c1, h)
            self.caixa(x0 + c1, y, w - c1, h)
            self.rotulo_valor(x0, y + 1.7, c1, *esq)
            self.rotulo_valor(x0 + c1, y + 1.7, w - c1, *dir_)
            y += h
        self.set_xy(x0, y + 2)

    # ----------------------------------------- 1. quadro de efetivo
    def quadro_efetivo(self, linhas: list[dict]) -> int:
        w = self.epw
        larg = [w * 0.20, w * 0.20, w * 0.455, w * 0.145]
        cab = ["Empresa", "Vínculo / Regime", "Função / Frente de Serviço", "Quantidade"]
        alt = 5.5

        def cabecalho():
            self.fundo(AZUL_CLARO)
            self.traco(CINZA_BORDA)
            self.f("B", 7.8, MARINHO)
            for c, lw in zip(cab, larg):
                self.cell(lw, 6.0, _t(c), border=1, fill=True, align="C" if c == "Quantidade" else "L")
            self.ln()

        self.set_x(self.l_margin)
        cabecalho()
        total = 0
        if not linhas:
            self.f("I", 7.8, CINZA_TEXTO)
            self.cell(w, alt, _t("Nenhuma equipe lançada nesta data."), border=1,
                      new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        for i, r in enumerate(linhas):
            if self.caber(alt):
                cabecalho()
            total += r["quantidade"]
            self.fundo(ZEBRA if i % 2 else (255, 255, 255))
            self.traco(CINZA_BORDA)
            self.f("B", 7.8, TEXTO)
            self.cell(larg[0], alt, self.cortar(r["empresa"], larg[0] - 2), border=1, fill=True)
            self.f("", 7.8, TEXTO)
            self.cell(larg[1], alt, self.cortar(r["vinculo"], larg[1] - 2), border=1, fill=True)
            self.cell(larg[2], alt, self.cortar(r["funcao_frente"], larg[2] - 2), border=1, fill=True)
            self.cell(larg[3], alt, str(r["quantidade"]), border=1, fill=True, align="C")
            self.ln()

        self.caber(alt + 1)
        self.fundo(TOTAL_FUNDO)
        self.traco(CINZA_BORDA)
        self.f("B", 7.9, MARINHO)
        self.cell(sum(larg[:3]), alt + 0.4, _t("TOTAL GERAL DE COLABORADORES EM OBRA"), border=1, fill=True)
        self.cell(larg[3], alt + 0.4, str(total), border=1, fill=True, align="C",
                  new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        return total

    # -------------------------------------- observação do efetivo
    def observacao(self, texto: str, rotulo: str = "Observação de Efetivo"):
        if not (texto or "").strip():
            return
        w = self.epw
        md = f"**{_md(rotulo)}:** {_md(texto.strip())}"
        self.f("", 7.8)
        h = self.n_linhas(w - 7, md, 4, True) * 4 + 3.2
        self.ln(1.6)
        self.caber(h)
        y, x = self.get_y(), self.l_margin
        if self.modelo == "lista":                       # caixa amarela/bege (modelo 1)
            self.caixa(x, y, w, h, OBS_AMARELO, OBS_AMARELO_BORDA)
            self.fundo(OBS_AMARELO_BORDA)
            self.rect(x, y, 1.1, h, style="F")
            cor_txt = OBS_AMARELO_TEXTO
        else:                                            # caixa cinza + borda escura (modelo 2)
            self.fundo(CINZA_FUNDO)
            self.rect(x, y, w, h, style="F")
            self.fundo(MARINHO)
            self.rect(x, y, 1.1, h, style="F")
            cor_txt = TEXTO
        self.set_xy(x + 3.5, y + 1.6)
        self.f("", 7.8, cor_txt)
        self.multi_cell(w - 6, 4, md, markdown=True, align="L", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        self.set_xy(x, y + h + 1)

    # ---------------------------------------- 2. atividades
    @staticmethod
    def itens_de(descricao) -> list[str]:
        saida = []
        for i in str(descricao or "").replace(";", "\n").splitlines():
            i = re.sub(r"\s*/\s*-+\s*(?=:|$)", "", i.strip(" •;\t"))   # 'Térreo / -:' -> 'Térreo:'
            i = i.strip(" •-;\t").rstrip(":").strip()                     # sem ':' solto no fim
            if i and i != "-":
                saida.append(i)
        return saida

    @staticmethod
    def item_md(item: str) -> str:
        """'5º Pavimento: Conclusão…' -> '**5º Pavimento:** Conclusão…'"""
        if ":" in item:
            local, resto = item.split(":", 1)
            if 0 < len(local.strip()) <= 60:
                return f"**{_md(local.strip())}:** {_md(resto.strip())}"
        return _md(item)

    def bullet(self, x, y, cor=TEXTO):
        self.fundo(cor)
        self.ellipse(x, y, 1.05, 1.05, style="F")

    # modelo 2 — cards em duas colunas
    def altura_card(self, largura: float, itens: list[str], titulo: str = "") -> float:
        self.f("", 7.6)
        corpo = sum(self.n_linhas(largura - 7, self.item_md(i), 3.55, True) * 3.55 + 0.5 for i in itens)
        return self.altura_titulo(largura, titulo) + 8.8 + corpo + 1.8

    def altura_titulo(self, largura: float, titulo: str) -> float:
        """Espaço extra quando o título do card ocupa mais de uma linha."""
        self.f("B", 8.2)
        n = self.n_linhas(largura - 1.4, _t(titulo), 4.0)
        self.f("", 7.6)
        return (n - 1) * 4.0

    def desenhar_card(self, x, y, largura, altura, titulo, itens):
        self.traco(CINZA_BORDA, 0.25)
        self.rect(x, y, largura, altura, style="D")
        extra = self.altura_titulo(largura, titulo)
        self.set_xy(x + 0.7, y + 2.1)
        self.f("B", 8.2, MARINHO)
        self.multi_cell(largura - 1.4, 4.0, _t(titulo), align="L",
                        new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        self.traco(CINZA_BORDA, 0.2)
        self.line(x + 2.5, y + 7.0 + extra, x + largura - 2.5, y + 7.0 + extra)
        yy = y + 8.3 + extra
        for item in itens:
            self.bullet(x + 3.2, yy + 1.35)
            self.set_xy(x + 4.6, yy)
            self.f("", 7.6, TEXTO)
            self.multi_cell(largura - 7, 3.55, self.item_md(item), markdown=True, align="L",
                            new_x=XPos.LMARGIN, new_y=YPos.NEXT)
            yy = self.get_y() + 0.5

    def atividades_cards(self, frentes: list[dict]):
        gap, espaco = 4, 2.2
        larg = (self.epw - gap) / 2
        cards = []
        for fr in frentes:
            itens = self.itens_de(fr.get("descricao"))
            if itens:
                titulo = f'{len(cards) + 1}. {fr.get("frente") or "Geral"}'
                cards.append((titulo, itens, self.altura_card(larg, itens, titulo)))
        if not cards:
            return

        def soma(lista):
            return sum(c[2] + espaco for c in lista)

        self.set_auto_page_break(False)
        y_inicio = self.get_y() + 2.5
        restantes = cards
        while restantes:
            disponivel = self.page_break_trigger - y_inicio
            metade = (len(restantes) + 1) // 2          # 7 cards -> 4 à esquerda, 3 à direita
            esq, dir_ = restantes[:metade], restantes[metade:]
            if soma(esq) > disponivel or soma(dir_) > disponivel:
                esq, dir_ = [], []
                for c in restantes:                     # enche a coluna esquerda...
                    if soma(esq + [c]) <= disponivel or not esq:
                        esq.append(c)
                    else:
                        break
                for c in restantes[len(esq):]:          # ...depois a direita
                    if soma(dir_ + [c]) <= disponivel or not dir_:
                        dir_.append(c)
                    else:
                        break
            y_fim = y_inicio
            for coluna, lista in ((0, esq), (1, dir_)):
                y = y_inicio
                x = self.l_margin + coluna * (larg + gap)
                for titulo, itens, h in lista:
                    self.desenhar_card(x, y, larg, h, titulo, itens)
                    y += h + espaco
                y_fim = max(y_fim, y)
            restantes = restantes[len(esq) + len(dir_):]
            if restantes:
                self.add_page()
                y_inicio = 14
            else:
                self.set_xy(self.l_margin, y_fim)
        self.set_auto_page_break(True, margin=15)

    # modelo 1 — lista sequencial
    def atividades_lista(self, frentes: list[dict]):
        n = 0
        for fr in frentes:
            itens = self.itens_de(fr.get("descricao"))
            if not itens:
                continue
            n += 1
            self.caber(12)
            self.ln(1.2)
            self.set_x(self.l_margin - 1.8)
            self.f("B", 8.4, MARINHO)
            self.multi_cell(self.epw, 5, _t(f'2.{n}. {fr.get("frente") or "Geral"}'), align="L",
                            new_x=XPos.LMARGIN, new_y=YPos.NEXT)
            for item in itens:
                self.f("", 7.8, TEXTO)
                self.caber(5)
                y = self.get_y()
                self.bullet(self.l_margin + 1.2, y + 1.5)
                self.set_xy(self.l_margin + 2.4, y)
                self.multi_cell(self.epw - 2.4, 4, self.item_md(item), markdown=True, align="L",
                                new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    # ----------------------------------------------- assinaturas
    def assinaturas(self, estagiario: str, engenheiro: str):
        alt = 13.5
        self.ln(5)
        self.caber(alt + 1)
        y = self.get_y()
        margem = 3
        larg = (self.epw - 2 * margem - 4) / 2
        for i, (nome, cargo) in enumerate([(estagiario, "Estagiário(a) — Elaboração do Relatório"),
                                           (engenheiro, "Engenheiro Responsável")]):
            x = self.l_margin + margem + i * (larg + 4)
            self.traco(CINZA_BORDA, 0.3)
            self.rect(x, y, larg, alt, style="D")
            self.traco((60, 60, 60), 0.25)
            self.line(x + larg * 0.12, y + 4.2, x + larg * 0.88, y + 4.2)
            self.set_xy(x, y + 4.8)
            self.f("B", 8.2, TEXTO)
            self.cell(larg, 4, self.cortar(nome or " ", larg), align="C")
            self.set_xy(x, y + 8.7)
            self.f("", 7, CINZA_TEXTO)
            self.cell(larg, 3.6, _t(cargo), align="C")
        self.set_xy(self.l_margin, y + alt + 2)

    # ------------------------------------------ registro fotográfico
    def pagina_fotos(self, fotos: list[dict], obra: dict, d: date):
        if not fotos:
            return
        self.add_page()

        def topo(sufixo=""):
            self.set_xy(self.l_margin, 13)
            self.f("B", 12.5, MARINHO)
            self.cell(self.epw - 45, 7, _t("RELATÓRIO DIÁRIO DE OBRA (RDO)"))
            self.f("", 8, CINZA_TEXTO)
            self.cell(45, 7, _t(f"Data: {fmt(d)}"), align="R")
            self.set_xy(self.l_margin, 20)
            self.cell(self.epw, 4.5, _t(f'{obra.get("construtora") or ""} — Obra: {obra.get("nome_obra") or ""}'))
            self.traco(MARINHO, 0.6)
            self.line(self.l_margin, 26, self.l_margin + self.epw, 26)
            self.set_xy(self.l_margin, 26.5)
            self.barra_secao("3. Registro fotográfico de campo" + sufixo)
            self.ln(3)

        topo()
        gap = 4
        larg_col = (self.epw - gap) / 2
        alt_caixa = 68
        numero = 0
        for i in range(0, len(fotos), 2):
            par = []
            for foto in fotos[i:i + 2]:
                bruto = baixar_foto(foto["storage_path"])
                if not bruto:
                    continue
                conteudo, w_px, h_px = comprimir_foto(bruto)      # máx. 1024 px / qualidade 75
                numero += 1
                par.append((conteudo, w_px, h_px, numero, foto.get("legenda")))
            if not par:
                continue
            if self.get_y() + alt_caixa + 9 > self.page_break_trigger:
                self.add_page()
                topo(" (continuação)")
            y0 = self.get_y()
            for j, (conteudo, w_px, h_px, num, legenda) in enumerate(par):
                x0 = self.l_margin + j * (larg_col + gap)
                self.caixa(x0, y0, larg_col, alt_caixa + 7, (255, 255, 255), CINZA_BORDA)
                w_img = larg_col - 4
                h_img = w_img * h_px / w_px
                if h_img > alt_caixa - 4:
                    h_img = alt_caixa - 4
                    w_img = h_img * w_px / h_px
                self.image(io.BytesIO(conteudo), x=x0 + (larg_col - w_img) / 2,
                           y=y0 + 2 + (alt_caixa - 4 - h_img) / 2, w=w_img, h=h_img)
                self.set_xy(x0 + 1, y0 + alt_caixa + 0.8)
                self.f("", 7.4, TEXTO)
                texto = _t(f"**Foto {num:02d}**" + (f" — {_md(legenda)}" if legenda else ""))
                self.multi_cell(larg_col - 2, 3.6, texto, markdown=True, align="L")
            self.set_xy(self.l_margin, y0 + alt_caixa + 11)


def quadro_efetivo_do_dia(equipes: list[dict]) -> list[dict]:
    """
    Agrupa as alocações do dia em Empresa | Vínculo | Função | Quantidade.
    • Empresas com equipe ADM aparecem primeiro; as demais na ordem de lançamento.
    • Uma pessoa só (ex.: engenheiro)  -> 'Engenheiro Civil (William Martins)'
    • Mesma função em vários locais    -> 'Ajudante (2 Cobertura + 2 Térreo)'
    """
    def txt(v) -> str:                     # None, NaN (célula vazia) e números viram texto seguro
        if v is None or (isinstance(v, float) and v != v):
            return ""
        return str(v).strip()

    grupos: dict[tuple, dict] = {}
    for ordem, e in enumerate(equipes):
        e = {k: txt(v) if k != "quantidade" else v for k, v in e.items()}
        if not any(e.get(c) for c in ("empresa", "funcao", "servico", "colaborador")):
            continue                       # linha apagada/vazia: não conta no efetivo
        empresa = e.get("empresa") or "-"
        vinculo = e.get("vinculo") or "-"
        funcao = e.get("funcao") or e.get("servico") or "-"
        g = grupos.setdefault((empresa, vinculo, funcao),
                              {"ordem": ordem, "qtd": 0, "locais": {}, "nomes": []})
        q = pessoas(e.get("quantidade"))
        g["qtd"] += q
        local = (e.get("pavimento") or "").replace("Pavimento", "Pav.").strip()
        if local:
            g["locais"][local] = g["locais"].get(local, 0) + q
        if e.get("colaborador"):
            g["nomes"].append(str(e["colaborador"]).strip())

    empresas_adm = {k[0] for k in grupos if k[1] == "ADM"}
    primeira: dict[str, int] = {}
    for k, g in grupos.items():
        primeira[k[0]] = min(primeira.get(k[0], g["ordem"]), g["ordem"])

    linhas = []
    for (empresa, vinculo, funcao), g in grupos.items():
        detalhe = ""
        if g["qtd"] == 1 and len(g["nomes"]) == 1:
            detalhe = g["nomes"][0]
        elif len(g["locais"]) > 1:
            detalhe = " + ".join(f"{q} {local}" for local, q in g["locais"].items())
        linhas.append({"empresa": empresa, "vinculo": vinculo,
                       "funcao_frente": f"{funcao} ({detalhe})" if detalhe else funcao,
                       "quantidade": g["qtd"],
                       "_k": (empresa not in empresas_adm, primeira[empresa], g["ordem"])})
    linhas.sort(key=lambda r: r["_k"])
    for r in linhas:
        r.pop("_k")
    return linhas


def frentes_do_rdo(rdo: dict) -> list[dict]:
    frentes = rdo.get("atividades_frentes")
    if isinstance(frentes, list):
        frentes = [f for f in frentes if isinstance(f, dict) and str(f.get("descricao") or "").strip()]
        if frentes:
            return frentes
    texto = rdo.get("atividades")
    if isinstance(texto, str) and texto.strip():          # RDOs antigos (texto corrido)
        return blocos_do_texto(texto)
    return []


def blocos_do_texto(texto: str) -> list[dict]:
    """
    Converte o texto corrido dos RDOs antigos em blocos:
      '1. Instalações Hidráulicas (DWG)'      -> título de bloco
      '*** 5º Pavimento: **Conclusão…**'      -> item '5º Pavimento: Conclusão…'
    Remove marcas de formatação (*, #, -, •) e linhas de clima (já vão no cabeçalho).
    """
    blocos: list[dict] = []
    atual = {"frente": "Atividades do dia", "itens": []}
    for bruta in str(texto).replace("\r", "").splitlines():
        linha = re.sub(r"[*#_`]+", "", bruta).strip(" \t-•–—")
        if not linha or linha.lower().startswith(("condições climáticas", "condicoes climaticas", "clima")):
            continue
        titulo = re.match(r"^\d+(?:\.\d+)*[.)]\s+(.{3,80})$", linha)
        if titulo and ":" not in titulo.group(1):
            if atual["itens"]:
                blocos.append(atual)
            atual = {"frente": titulo.group(1).strip(), "itens": []}
        else:
            atual["itens"].extend(p.strip() for p in linha.split(";") if p.strip())
    if atual["itens"]:
        blocos.append(atual)
    return [{"frente": b["frente"], "descricao": "; ".join(b["itens"])} for b in blocos]


MODELOS_PDF = {"cards": "Cards em 2 colunas (recomendado)", "lista": "Lista sequencial (1 coluna)"}


def criar_pdf_rdo(obra_id: str, data_txt: str, pdf: PDFRDO | None = None, modelo: str = "cards",
                  com_fotos: bool = True):
    """
    Gera o RDO de UMA obra na data escolhida (texto dd/mm/aaaa): busca o
    rdo_diario, TODAS as equipes de alocacao_equipes do mesmo dia e as fotos
    do Storage. Se receber `pdf`, acrescenta as páginas nele (várias obras).
    """
    garantir_obra(obra_id)
    d = para_data(data_txt)
    obra = obra_por_id(obra_id)
    rdos = (supabase.table("rdo_diario").select("*").eq("obra_id", obra_id)
            .eq("data", data_txt).order("id").execute().data or [])
    rdo = rdos[-1] if rdos else {}
    equipes = (supabase.table("alocacao_equipes").select("*").eq("obra_id", obra_id)
               .eq("data", data_txt).order("id").execute().data or [])
    fotos = listar_fotos(obra_id, data_txt) if com_fotos else []

    externo = pdf is not None
    pdf = pdf or PDFRDO(modelo)
    pdf.rodape = (f'{obra.get("nome_obra", "")} · RDO {data_txt} · emitido em '
                  f'{agora():%d/%m/%Y %H:%M} por {usuario()["nome"]} · gerado com {MARCA.title()}')
    pdf.add_page()
    if pdf.modelo == "lista":
        pdf.cabecalho_lista(obra, rdo, d)
    else:
        pdf.cabecalho_cards(obra, rdo, d)

    if not rdo:
        pdf.f("B", 8.5, (180, 30, 30))
        pdf.cell(0, 6, _t("ATENÇÃO: RDO NÃO ENVIADO NESTA DATA."), new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    pdf.barra_secao("1. Quadro de efetivo por empresa")
    pdf.quadro_efetivo(quadro_efetivo_do_dia(equipes))
    pdf.observacao(rdo.get("obs_efetivo") or "")

    pdf.barra_secao("2. Atividades executadas")
    frentes = frentes_do_rdo(rdo)
    if not frentes:
        pdf.ln(2)
        pdf.f("I", 8, CINZA_TEXTO)
        pdf.cell(0, 5, _t("Nenhuma atividade registrada."), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    elif pdf.modelo == "lista":
        pdf.atividades_lista(frentes)
    else:
        pdf.atividades_cards(frentes)

    visitas = " | ".join(x for x in [rdo.get("terceiros"), rdo.get("obs_visitas")] if x)
    if visitas:
        pdf.observacao(visitas, "Empresas / visitas técnicas presentes")

    pdf.assinaturas(rdo.get("elaborado_por") or "", obra.get("engenheiro_responsavel") or "")
    pdf.pagina_fotos(fotos, obra, d)

    return pdf if externo else bytes(pdf.output())


def criar_pdf_varias_obras(obras_ids: list[str], data_txt: str, modelo: str = "cards") -> bytes:
    pdf = PDFRDO(modelo)
    for oid in obras_ids:
        criar_pdf_rdo(oid, data_txt, pdf)
    return bytes(pdf.output())


def criar_pdf_periodo(pares: list[tuple[str, str]], modelo: str = "cards",
                      com_fotos: bool = True, progresso=None) -> bytes:
    """Um PDF só com vários RDOs: lista de (obra_id, data dd/mm/aaaa), na ordem recebida."""
    pdf = PDFRDO(modelo)
    for n, (obra_id, data_txt) in enumerate(pares, 1):
        criar_pdf_rdo(obra_id, data_txt, pdf, com_fotos=com_fotos)
        if progresso:
            progresso(n / len(pares), f"{nome_obra(obra_id)} · {data_txt} ({n}/{len(pares)})…")
    return bytes(pdf.output())


# =====================================================================
# PAINEL DO COORDENADOR — status do RDO do dia (HTML corporativo)
# =====================================================================
CSS_PAINEL = """
<style>
.rdo-wrap{font-family:inherit;color:#212529;margin:4px 0 8px}
.rdo-head{display:flex;justify-content:space-between;align-items:baseline;
  border-bottom:2px solid #1B365D;padding-bottom:6px;margin-bottom:14px}
.rdo-head h4{margin:0;padding:0;color:#1B365D;font-size:1.05rem;font-weight:700;
  letter-spacing:.02em;text-transform:uppercase}
.rdo-head span{font-size:.8rem;color:#606870}
.rdo-kpis{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px;margin-bottom:16px}
.rdo-kpi{background:#fff;border:1px solid #D5DDE7;border-left:4px solid #1B365D;border-radius:4px;padding:10px 14px}
.rdo-kpi .r{font-size:.72rem;color:#606870;text-transform:uppercase;letter-spacing:.05em}
.rdo-kpi .v{font-size:1.6rem;font-weight:700;color:#1B365D;line-height:1.25}
.rdo-kpi .s{font-size:.75rem;color:#606870}
.rdo-kpi.alerta{border-left-color:#9B2C2C}.rdo-kpi.alerta .v{color:#9B2C2C}
.rdo-tab{width:100%;border-collapse:collapse;font-size:.88rem;background:#fff;border:1px solid #D5DDE7}
.rdo-tab th{background:#E2E9F2;color:#1B365D;text-align:left;font-weight:600;padding:8px 12px;
  border-bottom:1px solid #C8D2DE;font-size:.78rem;text-transform:uppercase;letter-spacing:.04em}
.rdo-tab td{padding:8px 12px;border-bottom:1px solid #E6EBF1}
.rdo-tab tr:nth-child(even) td{background:#F7F9FB}
.rdo-tab td.num{text-align:right;font-variant-numeric:tabular-nums}
.rdo-tag{display:inline-block;padding:2px 10px;border-radius:3px;font-size:.75rem;font-weight:600;
  letter-spacing:.03em;text-transform:uppercase}
.rdo-tag.ok{background:#E3F0E7;color:#1E6B3A;border:1px solid #B9DCC5}
.rdo-tag.pend{background:#F9E8E8;color:#9B2C2C;border:1px solid #EDC4C4}
.rdo-barra{height:6px;background:#E6EBF1;border-radius:3px;overflow:hidden;margin-top:6px}
.rdo-barra i{display:block;height:100%;background:#1B365D}
@media (max-width:800px){.rdo-kpis{grid-template-columns:repeat(2,minmax(0,1fr))}}
</style>
"""


def painel_status_html(obras: list[dict], enviado: dict, efetivo: dict, hoje_txt: str) -> str:
    esc = html.escape
    total = len(obras)
    ok = sum(1 for o in obras if o["id"] in enviado)
    pend = total - ok
    adesao = round(100 * ok / total) if total else 0
    pessoas_hoje = sum(efetivo.get(o["id"], 0) for o in obras)

    linhas = []
    for o in sorted(obras, key=lambda o: (o["id"] in enviado, o["nome_obra"].lower())):
        r = enviado.get(o["id"])
        tag = ('<span class="rdo-tag ok">Enviado</span>' if r
               else '<span class="rdo-tag pend">Pendente</span>')
        hora = (hora_local(r.get("enviado_em") or r.get("created_at")) or "—") if r else "—"
        linhas.append(
            f"<tr><td>{esc(o['nome_obra'])}</td><td>{tag}</td><td>{hora}</td>"
            f"<td>{esc(str((r or {}).get('elaborado_por') or '—'))}</td>"
            f"<td class='num'>{efetivo.get(o['id'], 0)}</td></tr>")
    corpo = "".join(linhas) or "<tr><td colspan='5'>Nenhuma obra ativa cadastrada.</td></tr>"

    bloco = f"""
<div class="rdo-wrap">
  <div class="rdo-head"><h4>Status do RDO — {hoje_txt}</h4>
    <span>Atualização automática a cada {SEMAFORO_SEG} s · última às {agora():%H:%M}</span></div>
  <div class="rdo-kpis">
    <div class="rdo-kpi"><div class="r">Obras ativas</div><div class="v">{total}</div>
      <div class="s">em acompanhamento</div></div>
    <div class="rdo-kpi"><div class="r">RDOs recebidos</div><div class="v">{ok} de {total}</div>
      <div class="s">{adesao}% de adesão no dia</div>
      <div class="rdo-barra"><i style="width:{adesao}%"></i></div></div>
    <div class="rdo-kpi{' alerta' if pend else ''}"><div class="r">Pendentes</div><div class="v">{pend}</div>
      <div class="s">obras sem RDO até agora</div></div>
    <div class="rdo-kpi"><div class="r">Efetivo em obra</div><div class="v">{pessoas_hoje}</div>
      <div class="s">colaboradores hoje</div></div>
  </div>
  <table class="rdo-tab">
    <thead><tr><th>Obra</th><th>Status</th><th>Envio</th><th>Elaborado por</th>
      <th style="text-align:right">Efetivo</th></tr></thead>
    <tbody>{corpo}</tbody>
  </table>
</div>"""
    return CSS_PAINEL + "".join(linha.strip() for linha in bloco.splitlines())


# =====================================================================
# LOGIN OBRIGATÓRIO
# =====================================================================
if not usuario():
    tela_login()

USUARIO = usuario()
COORD = eh_coordenador()

# =====================================================================
# BARRA LATERAL (MENU DE NAVEGAÇÃO)
# =====================================================================
with st.sidebar:
    if COORD:
        obras_ativas = carregar_obras()
        opcoes_obra = [TODAS] + [o["id"] for o in obras_ativas]
        if st.session_state.get("obra_sel") not in opcoes_obra:
            st.session_state["obra_sel"] = TODAS
        st.selectbox("Obra", opcoes_obra, key="obra_sel",
                     format_func=lambda v: "Todas as Obras" if v == TODAS else nome_obra(v))

    OBRA_ID = obra_escopo()
    OBRA = obra_por_id(OBRA_ID) if OBRA_ID else {}

    if OBRA:
        capa = imagem_capa(OBRA)
        if capa:
            st.image(capa, width="stretch")
        st.markdown(
            f'<div class="sb-obra"><span>{html.escape(OBRA.get("construtora") or "")}</span>'
            f'<b>{html.escape(OBRA.get("nome_obra") or "")}</b></div>', unsafe_allow_html=True)
    else:
        st.markdown(f'<div class="sb-obra"><span>Visão consolidada</span>'
                    f'<b>{len(carregar_obras())} obras ativas</b></div>', unsafe_allow_html=True)
    st.divider()

    paginas = ["RDO / Clima", "Equipes / Apartamentos", "Concretagem", "RNC (Qualidade)"]
    if COORD:
        paginas += ["Coordenador Geral", "Administração"]
    pagina = st.radio("Navegação", paginas, label_visibility="collapsed")

    st.divider()
    st.markdown(f'<div class="sb-user"><b>{html.escape(USUARIO["nome"])}</b>'
                f'<span>{"Coordenador Geral" if COORD else "Estagiário(a)"}</span></div>',
                unsafe_allow_html=True)
    with st.expander("Alterar minha senha"):
        with st.form("troca_senha", clear_on_submit=True):
            atual = st.text_input("Senha atual", type="password")
            nova = st.text_input("Nova senha", type="password")
            conf = st.text_input("Confirmar nova senha", type="password")
            if st.form_submit_button("Salvar"):
                reg = supabase.table("usuarios").select("senha_hash").eq("id", USUARIO["id"]).execute().data
                problema = erro_senha(nova)
                if not reg or not confere_senha(atual, reg[0]["senha_hash"]):
                    st.error("Senha atual incorreta.")
                elif nova != conf:
                    st.error("As senhas não conferem.")
                elif problema:
                    st.error(problema)
                else:
                    supabase.table("usuarios").update({"senha_hash": hash_senha(nova)}) \
                        .eq("id", USUARIO["id"]).execute()
                    st.success("Senha alterada.")
    if st.button("Sair", width="stretch"):
        st.session_state.clear()
        st.rerun()
    st.markdown(f'<p class="assinatura sb">Plataforma {html.escape(MARCA.title())}</p>',
                unsafe_allow_html=True)

# --- CABEÇALHO PRINCIPAL ---
if OBRA:
    _dir = f'<span>Obra</span><b>{html.escape(OBRA.get("nome_obra") or "")}</b>'
else:
    _dir = f'<span>Visão consolidada</span><b>Todas as obras ativas</b>'
_marca_topo = (OBRA.get("construtora") if OBRA else "") or CLIENTE or MARCA
st.markdown(f'''<div class="app-top"><div><div class="marca">{html.escape(_marca_topo.upper())}</div>
<div class="sub">Relatório Diário de Obra · Gestão de Campo</div></div>
<div class="obra">{_dir}</div></div>'''.replace("\n", ""), unsafe_allow_html=True)


# ==========================================
# ABA 1: RDO DIÁRIO E CLIMA + FOTOS + PDF
# ==========================================
if pagina == "RDO / Clima":
    st.subheader("Registro Diário de Obra")
    if not OBRA_ID:
        aviso_escolher_obra()
        st.stop()

    col1, col2, col3 = st.columns(3)
    with col1:
        data_rdo = st.date_input("Data", hoje(), max_value=hoje(), format="DD/MM/YYYY")
    data_str = fmt(data_rdo)

    df_rdo_completo = carregar_dados("rdo_diario")
    rdo_existente = (df_rdo_completo[df_rdo_completo["data"] == data_str]
                     if not df_rdo_completo.empty and "data" in df_rdo_completo.columns
                     else pd.DataFrame())
    atual = ({c: limpo(v) for c, v in rdo_existente.iloc[-1].to_dict().items()}
             if not rdo_existente.empty else {})

    def valor(campo, padrao=None):
        v = atual.get(campo)
        return padrao if v in (None, "") else v

    def indice(opcoes, v):
        return list(opcoes).index(v) if v in opcoes else 0

    k = f"{OBRA_ID}_{data_str}"           # campos recarregam ao trocar de dia
    with col2:
        clima_m = st.selectbox("Clima Manhã (Real)", CLIMAS, indice(CLIMAS, valor("clima_manha")), key=f"cm{k}")
    with col3:
        clima_t = st.selectbox("Clima Tarde (Real)", CLIMAS, indice(CLIMAS, valor("clima_tarde")), key=f"ct{k}")

    condicao = st.radio("Condição de Trabalho no Canteiro", CONDICOES,
                        index=indice(CONDICOES, valor("condicao")), horizontal=True, key=f"cd{k}")

    horas_chuva = 0.0
    if "Chuva" in clima_m or "Chuva" in clima_t:
        horas_chuva = st.number_input("Quantas horas a obra ficou parada por chuva?", min_value=0.0,
                                      max_value=12.0, step=0.5,
                                      value=float(valor("horas_paradas", 0.0) or 0.0), key=f"hp{k}")

    ja_marcados = [x.strip() for x in str(valor("terceiros", "")).split(",") if x.strip()]
    empresas = st.multiselect("Empresas / Visitas Técnicas Presentes",
                              unicos(empresas_da_obra(OBRA) + VISITAS_PADRAO + ja_marcados),
                              default=ja_marcados, accept_new_options=True, key=f"tc{k}")
    obs_visitas = st.text_input("Detalhes das visitas (Ex: Técnico da Saint-Gobain validou fachada norte)",
                                valor("obs_visitas", ""), key=f"ov{k}")
    elaborado_por = st.text_input("Elaborado por", valor("elaborado_por", USUARIO["nome"]), key=f"el{k}")

    # ---- efetivo do dia (vem da aba Equipes)
    st.markdown("##### 👷 Efetivo do dia")
    df_eq_dia = carregar_dados("alocacao_equipes", data=data_str)
    linhas_quadro = quadro_efetivo_do_dia(registros(df_eq_dia)) if not df_eq_dia.empty else []
    if linhas_quadro:
        quadro = pd.DataFrame(linhas_quadro)
        quadro.columns = ["Empresa", "Vínculo / Regime", "Função / Frente de Serviço", "Quantidade"]
        ca, cb = st.columns([4, 1])
        ca.dataframe(quadro, hide_index=True, width="stretch")
        cb.metric("Total em obra", int(quadro["Quantidade"].sum()))
    else:
        st.caption("Nenhuma equipe lançada nesta data — registre em Equipes / Apartamentos.")
    obs_efetivo = st.text_area(
        "Observação do efetivo", valor("obs_efetivo", ""), height=70, key=f"oe{k}",
        placeholder="Ex.: Apenas 2 carpinteiros atuaram em regime de diária na presente data.")

    # ---- atividades por frente de serviço
    st.markdown("##### 🛠️ Atividades Executadas (blocos do PDF)")
    st.caption("Cada linha vira um bloco do PDF. **Bloco**: serviço e empresa, ex.: "
               "*Instalações Hidráulicas (DWG)*. **Atividades**: `Local: descrição`, separadas por "
               "ponto e vírgula, ex.: *5º Pavimento: Conclusão dos ajustes nos pontos de hidrantes; "
               "6º Pavimento em diante: Continuidade na instalação das sapatas*. O local sai em negrito. "
               "Os blocos já vêm sugeridos a partir das equipes do dia.")
    frentes_ini = frentes_do_rdo(atual)
    if not frentes_ini and not df_eq_dia.empty:
        sugestao: dict[str, list[str]] = {}
        for e in registros(df_eq_dia):
            servico = str(e.get("servico") or e.get("funcao") or "Serviços gerais").strip()
            bloco = f'{servico} ({e["empresa"]})' if e.get("empresa") else servico
            local = " / ".join(str(x).strip() for x in [e.get("pavimento"), e.get("unidade")]
                               if x and str(x).strip() not in ("-", "—"))
            item = f"{local}: " if local else ""
            if item and item not in sugestao.setdefault(bloco, []):
                sugestao[bloco].append(item)
            sugestao.setdefault(bloco, [])
        frentes_ini = [{"frente": f, "descricao": "; ".join(v)} for f, v in sugestao.items()]
    if not frentes_ini:
        frentes_ini = [{"frente": "", "descricao": ""}]
    df_ativ = st.data_editor(
        pd.DataFrame(frentes_ini, columns=["frente", "descricao"]),
        num_rows="dynamic", hide_index=True, width="stretch", key=f"af{k}",
        column_config={
            "frente": st.column_config.TextColumn("Bloco (serviço e empresa)", width="medium"),
            "descricao": st.column_config.TextColumn("Atividades — Local: descrição; Local: descrição",
                                                     width="large"),
        })

    # ---- fotos (galeria + câmera), salvas no Supabase Storage
    st.markdown("##### 📷 Registro fotográfico")
    versao = st.session_state.get("upload_ver", 0)
    fotos_galeria = st.file_uploader("Anexar fotos do serviço executado (JPG ou PNG):",
                                     type=["jpg", "jpeg", "png"], accept_multiple_files=True,
                                     key=f"gal{k}_{versao}")
    if "mostrar_camera" not in st.session_state:
        st.session_state.mostrar_camera = False
    if st.button("❌ Fechar Câmera" if st.session_state.mostrar_camera else "📷 Tirar Foto na Hora"):
        st.session_state.mostrar_camera = not st.session_state.mostrar_camera
        st.rerun()
    foto_camera = (st.camera_input("Aponte e tire a foto do serviço", key=f"cam{k}_{versao}")
                   if st.session_state.mostrar_camera else None)

    fotos_novas = list(fotos_galeria or [])
    if foto_camera is not None:
        fotos_novas.append(foto_camera)
    legendas = [st.text_input(f"Legenda da foto {i + 1} ({getattr(f, 'name', 'câmera')})",
                              key=f"lg{k}_{versao}_{i}") for i, f in enumerate(fotos_novas)]

    # ---- salvar / atualizar
    frentes = [{"frente": limpo(r["frente"]) or "Geral", "descricao": limpo(r["descricao"])}
               for _, r in df_ativ.iterrows() if limpo(r["descricao"])]
    dados_para_salvar = {
        "data": data_str, "clima_manha": clima_m, "clima_tarde": clima_t, "condicao": condicao,
        "horas_paradas": float(horas_chuva), "terceiros": ", ".join(empresas),
        "obs_visitas": obs_visitas, "elaborado_por": elaborado_por.strip(),
        "obs_efetivo": obs_efetivo.strip() or None, "atividades_frentes": frentes,
        "atividades": "\n".join(f'{f["frente"]}: {f["descricao"]}' for f in frentes),
    }

    def enviar_fotos():
        if fotos_novas:
            barra = st.progress(0.0, text="Enviando fotos para a nuvem…")
            for i, (f, leg) in enumerate(zip(fotos_novas, legendas)):
                salvar_foto(OBRA_ID, data_str, f.getvalue(), leg)
                barra.progress((i + 1) / len(fotos_novas), text=f"Foto {i + 1} de {len(fotos_novas)}")
        st.session_state["upload_ver"] = versao + 1
        st.session_state.mostrar_camera = False

    if atual:
        st.warning(f"⚠️ Já existe um RDO salvo para o dia *{data_str}* "
                   f"(enviado às {hora_local(atual.get('enviado_em') or atual.get('created_at')) or '—'}).")
        if st.button("🔄 Atualizar RDO Existente deste Dia", type="primary"):
            if not frentes:
                st.error("❌ Preencha as Atividades Executadas antes de salvar.")
            elif atualizar_dados({**dados_para_salvar, "usuario_id": USUARIO["id"]},
                                 "rdo_diario", int(atual["id"])):
                enviar_fotos()
                st.success(f"✅ RDO do dia {data_str} atualizado com sucesso!")
                st.rerun()
    else:
        if st.button("Salvar RDO do Dia", type="primary"):
            if not frentes:
                st.error("❌ Preencha as Atividades Executadas antes de salvar.")
            elif salvar_dados({**dados_para_salvar, "enviado_em": agora().isoformat()},
                              "rdo_diario", OBRA_ID):
                enviar_fotos()
                st.success("✅ RDO salvo na nuvem com sucesso!")
                st.rerun()

    fotos_salvas = listar_fotos(OBRA_ID, data_str)
    if fotos_salvas:
        st.markdown(f"**Fotos deste dia salvas na nuvem ({len(fotos_salvas)})**")
        cols = st.columns(4)
        for i, f in enumerate(fotos_salvas):
            with cols[i % 4]:
                url = url_assinada(f["storage_path"])
                if url:
                    st.image(url, caption=f.get("legenda") or "", width="stretch")
                if COORD and st.button("🗑️ Excluir foto", key=f"xf{f['id']}"):
                    excluir_fotos([f])
                    st.rerun()

    # --- GERADOR DE PDF (busca tudo na nuvem, inclusive as fotos) ---
    st.divider()
    st.subheader("📄 Gerar Relatório Diário em PDF (Com Fotos)")
    if not df_rdo_completo.empty and "data" in df_rdo_completo.columns:
        datas_ordenadas = ordenar_datas(df_rdo_completo["data"].dropna())
        data_escolhida = st.selectbox("Selecione o dia do RDO para gerar o PDF:", datas_ordenadas)
        modelo_pdf = st.radio("Layout do PDF", list(MODELOS_PDF), format_func=MODELOS_PDF.get,
                              horizontal=True, key="modelo_pdf_rdo")
    else:
        data_escolhida = None
        st.info("Nenhum RDO salvo encontrado no banco ainda.")

    if data_escolhida and st.button(f"Preparar PDF do RDO ({data_escolhida})"):
        with st.spinner("Montando o PDF com as fotos da nuvem…"):
            pdf_pronto = criar_pdf_rdo(OBRA_ID, data_escolhida, modelo=modelo_pdf)
        st.success(f"PDF do dia {data_escolhida} gerado com sucesso! Clique abaixo para baixar.")
        st.download_button(
            label="📥 Baixar Relatório RDO em PDF", data=pdf_pronto, mime="application/pdf",
            file_name=f'RDO_{OBRA.get("nome_obra", "obra").replace(" ", "_")}_'
                      f'{para_data(data_escolhida):%Y%m%d}.pdf')

# ==========================================
# ABA 2: ALOCAÇÃO DE EQUIPES POR APARTAMENTO
# ==========================================
elif pagina == "Equipes / Apartamentos":
    st.subheader("Rastreabilidade de Equipes por Pavimento/Unidade")

    if OBRA_ID:
        df_hist = carregar_dados("alocacao_equipes")
        usadas = list(df_hist["empresa"].dropna()) if "empresa" in df_hist.columns else []
        c1, c2, c3 = st.columns(3)
        with c1:
            data_eq = st.date_input("Data da Alocação", hoje(), max_value=hoje(), format="DD/MM/YYYY")
            colab = st.text_input("Nome do Colaborador ou Líder de Equipe")
            emp_colab = st.selectbox("Empresa", empresas_da_obra(OBRA, usadas), index=None,
                                     placeholder="Escolha ou digite o nome da empresa",
                                     accept_new_options=True)
            vinculo = st.selectbox("Vínculo / Regime", VINCULOS)
        with c2:
            pav = st.selectbox("Pavimento", PAVIMENTOS)
            unidade = st.text_input("Apartamento / Setor (Ex: Apto 101, Hall, Fachada Norte)")
            funcao = st.selectbox(
                "Função", unicos(FUNCOES + (list(df_hist["funcao"].dropna()) if "funcao" in df_hist.columns else [])),
                accept_new_options=True)
        with c3:
            servico_eq = st.text_input("Serviço Executado (Ex: Alvenaria, Reboco, Elétrica)")
            qtd_pessoas = st.number_input("Quantidade de Profissionais na Equipe",
                                          min_value=1, max_value=50, value=1)
            status_srv = st.selectbox("Status do Serviço", STATUS_SERVICO, index=1)

        if st.button("Salvar Alocação de Equipe", type="primary"):
            if not colab.strip():
                st.error("❌ Informe o nome do colaborador ou líder da equipe.")
            elif not (emp_colab or "").strip():
                st.error("❌ Escolha ou digite a empresa.")
            elif salvar_dados({
                "data": fmt(data_eq), "colaborador": colab, "empresa": emp_colab,
                "vinculo": vinculo, "funcao": funcao, "pavimento": pav, "unidade": unidade,
                "servico": servico_eq, "quantidade": int(qtd_pessoas), "status": status_srv,
            }, "alocacao_equipes", OBRA_ID):
                st.success("✅ Equipe registrada com sucesso!")
                st.rerun()
    else:
        aviso_escolher_obra()

    st.divider()
    st.markdown("### Equipes por data")
    df_equipes = carregar_dados("alocacao_equipes")
    if df_equipes.empty or "data" not in df_equipes.columns:
        st.info("Nenhum registro de equipe encontrado.")
    else:
        datas_eq = ordenar_datas(df_equipes["data"].dropna())
        hoje_txt = hoje_str()
        if hoje_txt not in datas_eq:
            datas_eq = [hoje_txt] + datas_eq
        data_ver = st.selectbox("Data", datas_eq, key="eq_data_ver")
        dia = df_equipes[df_equipes["data"] == data_ver].reset_index(drop=True)

        if dia.empty:
            st.info(f"Nenhuma equipe lançada em {data_ver}.")
        else:
            total_dia = sum(pessoas(e.get("quantidade")) for e in registros(dia) if linha_valida(e))
            st.caption(f"{len(dia)} lançamento(s) · {total_dia} colaborador(es) em {data_ver}. "
                       "Dê dois cliques numa célula para editar e clique em Salvar alterações."
                       + (" Marque **Excluir** para apagar uma linha." if COORD else ""))

            colunas = [c for c in ["id", "obra_id", "colaborador", "empresa", "vinculo", "funcao",
                                   "pavimento", "unidade", "servico", "quantidade", "status"]
                       if c in dia.columns]
            base = dia[colunas].copy()
            if "quantidade" in base.columns:
                base["quantidade"] = base["quantidade"].map(pessoas)
            if OBRA_ID is None:
                base.insert(1, "Obra", base["obra_id"].map(nome_obra))
            base = base.drop(columns=["obra_id"])
            if COORD:
                base["Excluir"] = False

            editado = st.data_editor(
                base, hide_index=True, width="stretch", num_rows="fixed", key=f"eq_tab_{data_ver}",
                disabled=[c for c in ("id", "Obra") if c in base.columns],
                column_config={
                    "id": None,
                    "colaborador": st.column_config.TextColumn("Colaborador / líder"),
                    "empresa": st.column_config.TextColumn("Empresa"),
                    "vinculo": st.column_config.SelectboxColumn("Vínculo", options=VINCULOS),
                    "funcao": st.column_config.TextColumn("Função"),
                    "pavimento": st.column_config.SelectboxColumn("Pavimento", options=list(PAVIMENTOS)),
                    "unidade": st.column_config.TextColumn("Apto / setor"),
                    "servico": st.column_config.TextColumn("Serviço"),
                    "quantidade": st.column_config.NumberColumn("Qtd.", min_value=1, max_value=50, step=1),
                    "status": st.column_config.SelectboxColumn("Status", options=list(STATUS_SERVICO)),
                    "Excluir": st.column_config.CheckboxColumn("Excluir", default=False),
                })

            apagar = list(editado.loc[editado["Excluir"], "id"]) if COORD else []
            confirma = True
            if apagar:
                confirma = st.checkbox(f"Confirmo a exclusão de {len(apagar)} lançamento(s).",
                                       key=f"eq_conf_{data_ver}")
            if st.button("Salvar alterações", type="primary", key=f"eq_salvar_{data_ver}"):
                if apagar and not confirma:
                    st.error("Marque a confirmação para excluir as linhas selecionadas.")
                    st.stop()
                editaveis = [c for c in base.columns if c not in ("id", "Obra", "Excluir")]
                alterados = 0
                for i in base.index:
                    reg_id = int(base.at[i, "id"])
                    if reg_id in apagar:
                        continue
                    mudou = {c: limpo(editado.at[i, c]) for c in editaveis
                             if limpo(editado.at[i, c]) != limpo(base.at[i, c])}
                    if mudou and atualizar_dados(mudou, "alocacao_equipes", reg_id):
                        alterados += 1
                excluidos = sum(1 for reg_id in apagar if excluir_registro("alocacao_equipes", int(reg_id)))
                if alterados or excluidos:
                    st.success(f"{alterados} alterado(s), {excluidos} excluído(s).")
                    time.sleep(0.6)
                    st.rerun()
                else:
                    st.info("Nenhuma alteração encontrada.")

# ==========================================
# ABA 3: CONTROLE DE CONCRETAGEM
# ==========================================
elif pagina == "Concretagem":
    st.subheader("Controle Tecnológico de Concretagem")

    if OBRA_ID:
        c1, c2, c3 = st.columns(3)
        with c1:
            data_conc = st.date_input("Data da Concretagem", hoje(), max_value=hoje(), format="DD/MM/YYYY")
            elemento = st.text_input("Elemento Estrutural (Ex: Laje 3º Pav, Pilares Térreo)")
        with c2:
            concreteira = st.text_input("Concreteira / Fornecedor")
            fck = st.selectbox("FCK Especificado (MPa)", FCKS)
        with c3:
            volume = st.number_input("Volume Lançado (m³)", min_value=0.5, max_value=500.0, step=0.5)
            slump = st.text_input("Slump Test Medido (Ex: 12 ± 2 cm)")
        obs_conc = st.text_area("Observações / Rastreabilidade de Caminhões e CPs")

        if st.button("Salvar Registro de Concretagem", type="primary"):
            if not elemento.strip():
                st.error("❌ Informe o elemento estrutural concretado.")
            elif salvar_dados({
                "data": fmt(data_conc), "elemento": elemento, "concreteira": concreteira,
                "fck": fck, "volume": float(volume), "slump": slump, "observacoes": obs_conc,
            }, "concretagem", OBRA_ID):
                st.success("✅ Concretagem registrada com sucesso!")
                st.rerun()
    else:
        aviso_escolher_obra()

    st.divider()
    st.markdown("### 📋 Histórico de Concretagens")
    df_conc = carregar_dados("concretagem")
    if not df_conc.empty:
        st.dataframe(para_exibir(df_conc), hide_index=True, width="stretch")
    else:
        st.info("Nenhum registro de concretagem encontrado.")

# ==========================================
# ABA 4: RNC (REGISTRO DE NÃO CONFORMIDADE)
# ==========================================
elif pagina == "RNC (Qualidade)":
    st.subheader("Gestão da Qualidade - Registro de Não Conformidade (RNC)")

    hoje_txt = hoje_str()
    df_rnc_total = carregar_dados("issues")
    if not df_rnc_total.empty and "data_abertura" in df_rnc_total.columns:
        df_rnc_hoje = df_rnc_total[df_rnc_total["data_abertura"] == hoje_txt]
    else:
        df_rnc_hoje = pd.DataFrame()

    st.metric(label=f"📌 RNCs Registradas Hoje ({hoje_txt})", value=len(df_rnc_hoje))
    st.divider()

    if OBRA_ID:
        c1, c2 = st.columns(2)
        with c1:
            data_rnc = st.date_input("Data da Ocorrência", hoje(), max_value=hoje(), format="DD/MM/YYYY")
            local_rnc = st.text_input("Local / Pavimento / Apartamento")
            disciplina_rnc = st.selectbox("Disciplina / Empresa Responsável", DISCIPLINAS)
        with c2:
            status_rnc = st.selectbox("Status", STATUS_RNC)
        descricao_rnc = st.text_area("Descrição da Não Conformidade e Ação Corretiva")

        if st.button("Salvar RNC", type="primary"):
            if not descricao_rnc.strip():
                st.error("❌ Descreva a não conformidade antes de salvar.")
            elif salvar_dados({
                "data_abertura": fmt(data_rnc), "local": local_rnc, "disciplina": disciplina_rnc,
                "status": status_rnc, "descricao": descricao_rnc,
            }, "issues", OBRA_ID):
                st.success("✅ RNC registrada com sucesso!")
                st.rerun()
    else:
        aviso_escolher_obra()

    st.divider()
    st.markdown(f"### 📋 RNCs Lançadas Hoje ({hoje_txt})")
    if not df_rnc_hoje.empty:
        st.dataframe(para_exibir(df_rnc_hoje), hide_index=True, width="stretch")
    else:
        st.info("Nenhuma RNC registrada hoje. O histórico de dias anteriores está "
                "disponível com o Coordenador Geral.")

# ==========================================
# ABA 5: PAINEL DO COORDENADOR GERAL
# ==========================================
elif pagina == "Coordenador Geral":
    somente_coordenador()
    st.subheader("Painel Executivo — Coordenador Geral")

    # ---------- 1. STATUS DO RDO DO DIA (atualiza sozinho) ----------
    @st.fragment(run_every=SEMAFORO_SEG)
    def semaforo_do_dia():
        obras = carregar_obras()
        hoje_txt = hoje_str()
        rdos = (supabase.table("rdo_diario").select("*")
                .eq("data", hoje_txt).execute().data or [])
        equipes = (supabase.table("alocacao_equipes")
                   .select("obra_id,quantidade,empresa,funcao,servico,colaborador")
                   .eq("data", hoje_txt).execute().data or [])
        enviado = {}
        for r in rdos:
            enviado.setdefault(r["obra_id"], r)
        efetivo: dict[str, int] = {}
        for e in equipes:
            if not linha_valida(e):
                continue
            efetivo[e["obra_id"]] = efetivo.get(e["obra_id"], 0) + pessoas(e.get("quantidade"))
        st.markdown(painel_status_html(obras, enviado, efetivo, hoje_txt), unsafe_allow_html=True)

    semaforo_do_dia()
    st.divider()

    # ---------- 2. EFETIVO DE UMA DATA (obra escolhida ou todas) ----------
    df_rdo_geral = carregar_dados("rdo_diario")
    df_eq_geral = carregar_dados("alocacao_equipes")
    df_conc_geral = carregar_dados("concretagem")
    df_rnc_geral = carregar_dados("issues")

    datas_eq = ordenar_datas(df_eq_geral["data"].dropna()) if "data" in df_eq_geral.columns else []
    data_painel = (st.selectbox("Data para consultar o efetivo", datas_eq)
                   if datas_eq else hoje_str())
    total_func_dia = 0
    if not df_eq_geral.empty and "data" in df_eq_geral.columns:
        df_eq_dia = df_eq_geral[df_eq_geral["data"] == data_painel]
        total_func_dia = int(pd.to_numeric(df_eq_dia.get("quantidade"), errors="coerce").fillna(1).sum()) \
            if not df_eq_dia.empty else 0
    c_top1, c_top2 = st.columns(2)
    c_top1.metric("Data de referência", data_painel)
    c_top2.metric("Total de colaboradores no dia", f"{total_func_dia} colaboradores")

    if OBRA_ID is None and not df_eq_geral.empty:
        por_obra = df_eq_geral[df_eq_geral["data"] == data_painel].copy()
        if not por_obra.empty:
            por_obra["Obra"] = por_obra["obra_id"].map(nome_obra)
            por_obra["vinculo"] = por_obra["vinculo"].fillna("Não informado") \
                if "vinculo" in por_obra.columns else "Não informado"
            st.dataframe(pd.pivot_table(por_obra, index="Obra", columns="vinculo", values="quantidade",
                                        aggfunc="sum", fill_value=0, margins=True, margins_name="TOTAL"),
                         width="stretch")
    st.divider()

    # ---------- 3. INDICADORES ACUMULADOS ----------
    st.markdown("""
    <style>
        div[data-testid="stMetricValue"] { font-size: 1.45rem !important; }
        div[data-testid="stMetricLabel"] { font-size: 0.85rem !important; }
    </style>
    """, unsafe_allow_html=True)
    st.caption("Resumo Acumulado " + ("de Todas as Obras" if OBRA_ID is None else "da Obra"))
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Total de RDOs", len(df_rdo_geral))
    total_chuva = (pd.to_numeric(df_rdo_geral["horas_paradas"], errors="coerce").sum()
                   if "horas_paradas" in df_rdo_geral.columns else 0.0)
    m2.metric("Horas Paradas (Chuva)", f"{total_chuva:.1f}h")
    total_conc = (pd.to_numeric(df_conc_geral["volume"], errors="coerce").sum()
                  if "volume" in df_conc_geral.columns else 0.0)
    m3.metric("Concreto Lançado", f"{total_conc:.1f} m³")
    rncs_pendentes = (len(df_rnc_geral[df_rnc_geral["status"] != "Concluída"])
                      if "status" in df_rnc_geral.columns else len(df_rnc_geral))
    m4.metric("RNCs Pendentes (Geral)", rncs_pendentes)

    st.divider()
    st.info("Dados sincronizados na nuvem. Dê dois cliques em qualquer célula para editar e clique em Salvar.")

    # ---------- 4. EDITORES INTERATIVOS ----------
    aba_rdo, aba_eq, aba_conc, aba_rnc = st.tabs(
        ["Histórico RDO", "Mapa de Equipes", "Concretagem", "Histórico de RNCs"])
    dados_abas = {"rdo_diario": df_rdo_geral, "alocacao_equipes": df_eq_geral,
                  "concretagem": df_conc_geral, "issues": df_rnc_geral}
    configs = {
        "rdo_diario": {"clima_manha": st.column_config.SelectboxColumn("clima_manha", options=CLIMAS),
                       "clima_tarde": st.column_config.SelectboxColumn("clima_tarde", options=CLIMAS),
                       "condicao": st.column_config.SelectboxColumn("condicao", options=CONDICOES)},
        "alocacao_equipes": {"vinculo": st.column_config.SelectboxColumn("vinculo", options=VINCULOS),
                             "status": st.column_config.SelectboxColumn("status", options=STATUS_SERVICO)},
        "concretagem": {"fck": st.column_config.SelectboxColumn("fck", options=FCKS)},
        "issues": {"status": st.column_config.SelectboxColumn("status", options=STATUS_RNC),
                   "disciplina": st.column_config.SelectboxColumn("disciplina", options=DISCIPLINAS)},
    }

    for aba_atual, nome_tab in [(aba_rdo, "rdo_diario"), (aba_eq, "alocacao_equipes"),
                                (aba_conc, "concretagem"), (aba_rnc, "issues")]:
        with aba_atual:
            df_tab = dados_abas[nome_tab]
            if df_tab.empty:
                st.info(f"Nenhum registro encontrado em {nome_tab}.")
                continue
            base = com_coluna_obra(df_tab).drop(columns=COLUNAS_OCULTAS, errors="ignore")
            col_data = next((c for c in ("data", "data_abertura") if c in base.columns), None)
            if col_data:                                   # mais recentes primeiro
                base = base.assign(_ord=pd.to_datetime(base[col_data], dayfirst=True, errors="coerce"))
                base = base.sort_values(["_ord", "id"], ascending=False, na_position="last") \
                           .drop(columns="_ord")
            base = base.reset_index(drop=True)
            base.insert(0, "Nº", range(1, len(base) + 1))
            travadas = ["Nº", "Obra"] + (["atividades"] if nome_tab == "rdo_diario" else [])
            if nome_tab == "rdo_diario":
                st.caption("As atividades por frente são editadas em RDO / Clima (selecione a obra e o dia).")
            df_editado = st.data_editor(
                base, column_config={"id": None, **configs[nome_tab]},
                disabled=[c for c in travadas if c in base.columns],
                width="stretch", hide_index=True, key=f"editor_{nome_tab}")
            if st.button(f"💾 Salvar alterações em {nome_tab}", key=f"btn_save_{nome_tab}"):
                editaveis = [c for c in base.columns if c not in travadas + ["id"]]
                alterados = 0
                for i in base.index:
                    mudou = {c: limpo(df_editado.at[i, c]) for c in editaveis
                             if limpo(df_editado.at[i, c]) != limpo(base.at[i, c])}
                    if mudou and atualizar_dados(mudou, nome_tab, int(base.at[i, "id"])):
                        alterados += 1
                if alterados:
                    st.success(f"✅ {alterados} registro(s) atualizado(s) em {nome_tab}!")
                    time.sleep(0.6)
                    st.rerun()
                else:
                    st.info("Nenhuma alteração encontrada.")

    # ---------- 5. PDF CONSOLIDADO DO DIA ----------
    st.divider()
    st.subheader("📄 PDF do RDO (qualquer obra, qualquer dia)")
    datas_rdo = ordenar_datas(df_rdo_geral["data"].dropna()) if "data" in df_rdo_geral.columns else []
    if datas_rdo:
        data_pdf = st.selectbox("Dia do RDO:", datas_rdo, key="co_pdf_data")
        obras_no_dia = sorted(set(df_rdo_geral.loc[df_rdo_geral["data"] == data_pdf, "obra_id"]),
                              key=nome_obra)
        escolhidas = st.multiselect("Obras (um PDF com todas as selecionadas):", obras_no_dia,
                                    default=obras_no_dia, format_func=nome_obra, key="co_pdf_obras")
        modelo_co = st.radio("Layout do PDF", list(MODELOS_PDF), format_func=MODELOS_PDF.get,
                             horizontal=True, key="modelo_pdf_co")
        if escolhidas and st.button("Preparar PDF", key="co_pdf_btn"):
            with st.spinner("Montando o PDF com as fotos da nuvem…"):
                pdf_pronto = (criar_pdf_rdo(escolhidas[0], data_pdf, modelo=modelo_co)
                              if len(escolhidas) == 1
                              else criar_pdf_varias_obras(escolhidas, data_pdf, modelo=modelo_co))
            nome = nome_obra(escolhidas[0]).replace(" ", "_") if len(escolhidas) == 1 else "Todas_as_Obras"
            st.download_button("📥 Baixar Relatório RDO em PDF", pdf_pronto, mime="application/pdf",
                               file_name=f"RDO_{nome}_{para_data(data_pdf):%Y%m%d}.pdf")
    else:
        st.info("Nenhum RDO salvo ainda.")

    # ---------- 5b. VÁRIOS DIAS E VÁRIAS OBRAS EM UM PDF SÓ ----------
    if datas_rdo:
        with st.expander("📚 Vários dias e obras em um PDF só (para imprimir tudo de uma vez)"):
            obras_com_rdo = sorted(set(df_rdo_geral["obra_id"].dropna()), key=nome_obra)
            obras_per = st.multiselect("Obras (já vêm todas marcadas)", obras_com_rdo, default=obras_com_rdo,
                                       format_func=nome_obra, key="per_obras")
            pares_todos = [(o, x) for o, x in zip(df_rdo_geral["obra_id"], df_rdo_geral["data"])
                           if o in obras_per and para_data(x)]
            dts = [para_data(x) for _, x in pares_todos]
            if dts:
                c1, c2 = st.columns(2)
                ini = c1.date_input("De", min(dts), format="DD/MM/YYYY", key="per_ini")
                fim = c2.date_input("Até", max(dts), format="DD/MM/YYYY", key="per_fim")
                pares = sorted({(o, x) for o, x in pares_todos if ini <= para_data(x) <= fim},
                               key=lambda p: (nome_obra(p[0]), para_data(p[1])))   # obra a obra, por data
                st.caption(f"{len(pares)} RDO(s) de {len({o for o, _ in pares})} obra(s) neste período. "
                           "Sai obra por obra, cada uma em ordem de data.")
                c3, c4 = st.columns(2)
                modelo_per = c3.radio("Layout", list(MODELOS_PDF), format_func=MODELOS_PDF.get,
                                      key="per_modelo")
                fotos_per = c4.checkbox("Incluir as páginas de fotos", value=False, key="per_fotos",
                                        help="Com fotos o PDF fica bem maior e demora mais para montar.")
                limite = 40 if fotos_per else 90
                if len(pares) > limite:
                    st.warning(f"São {len(pares)} RDOs. Escolha um período menor (até {limite} RDOs por vez), "
                               "para o app não ficar sem memória.")
                elif pares and st.button("Preparar PDF", key="per_btn"):
                    barra = st.progress(0.0, text="Montando o PDF…")
                    pdf_per = criar_pdf_periodo(pares, modelo_per, fotos_per,
                                                progresso=lambda p, t: barra.progress(p, text=t))
                    barra.empty()
                    nome = (nome_obra(pares[0][0]).replace(" ", "_")
                            if len({o for o, _ in pares}) == 1 else "Todas_as_Obras")
                    st.download_button("📥 Baixar PDF", pdf_per, mime="application/pdf",
                                       file_name=f"RDOs_{nome}_{ini:%Y%m%d}_a_{fim:%Y%m%d}.pdf",
                                       key="per_down")
            else:
                st.info("Nenhum RDO para as obras escolhidas.")

    # ---------- 6. EXCLUSÃO DE REGISTROS ----------
    st.divider()
    st.subheader("Excluir Registro")
    cat_excluir = st.selectbox("Escolha a categoria:",
                               ("rdo_diario", "alocacao_equipes", "concretagem", "issues"))
    df_del = dados_abas[cat_excluir]
    if not df_del.empty:
        opcoes_del = {}
        for idx, row in df_del.reset_index(drop=True).iterrows():
            col_data = row.get(COL_DATA[cat_excluir], "")
            col_info = row.get("clima_manha") or row.get("colaborador") or row.get("elemento") \
                or row.get("local") or ""
            obra_txt = f" [{nome_obra(row.get('obra_id'))}]" if OBRA_ID is None else ""
            opcoes_del[f"Nº {idx + 1} | {col_data} - {col_info}{obra_txt}"] = row.to_dict()

        escolha_del = st.selectbox("Selecione o registro para apagar:", list(opcoes_del.keys()))
        apagar_fotos = cat_excluir == "rdo_diario" and st.checkbox(
            "Apagar também as fotos desse dia no Storage")
        confirma = st.checkbox("Confirmo que quero excluir definitivamente.")
        if st.button("🗑️ Excluir Registro Selecionado", type="primary", disabled=not confirma):
            reg = opcoes_del[escolha_del]
            if apagar_fotos:
                excluir_fotos(listar_fotos(reg["obra_id"], reg["data"]))
            if excluir_registro(cat_excluir, int(reg["id"])):
                st.success("✅ Registro excluído com sucesso!")
                time.sleep(0.6)
                st.rerun()
    else:
        st.info("Nenhum registro disponível para exclusão nesta categoria.")

# ==========================================
# ABA 6: ADMINISTRAÇÃO (obras e usuários)
# ==========================================
elif pagina == "Administração":
    somente_coordenador()
    st.subheader("Administração")
    s_obras, s_users = st.tabs(["Obras", "Usuários / Estagiários"])

    def enviar_capa(obra_id: str, arquivo) -> str:
        conteudo, _, _ = comprimir_foto(arquivo.getvalue())
        caminho = f"capas/{obra_id}.jpg"
        storage().upload(caminho, conteudo, {"content-type": "image/jpeg", "upsert": "true"})
        url_assinada.clear()
        return caminho

    with s_obras:
        with st.form("nova_obra", clear_on_submit=True):
            st.markdown("**Cadastrar nova obra**")
            c1, c2, c3 = st.columns(3)
            nome = c1.text_input("Nome da obra*")
            construtora = c2.text_input("Construtora*", value="Construtora Minerva")
            eng = c3.text_input("Engenheiro responsável*")
            c4, c5 = st.columns(2)
            capa = c4.file_uploader("Foto de capa (opcional)", type=["jpg", "jpeg", "png"])
            capa_url = c5.text_input("…ou URL / arquivo da foto de capa")
            empresas_txt = st.text_area("Empresas que atuam nesta obra (uma por linha)", height=100,
                                        placeholder="Ex.:\nCerqueira\nDWG Hidráulica\nFG Elétrica")
            if st.form_submit_button("Cadastrar obra", type="primary"):
                if not (nome and construtora and eng):
                    st.error("Preencha nome, construtora e engenheiro responsável.")
                else:
                    try:
                        nova_obra = supabase.table("obras").insert({
                            "nome_obra": nome.strip(), "construtora": construtora.strip(),
                            "engenheiro_responsavel": eng.strip(),
                            "foto_capa_url": capa_url.strip() or None, "ativa": True,
                        }).execute().data[0]
                        if texto_para_lista(empresas_txt):
                            supabase.table("obras").update(
                                {"empresas_parceiras": "\n".join(unicos(texto_para_lista(empresas_txt)))}
                            ).eq("id", nova_obra["id"]).execute()
                        if capa:
                            supabase.table("obras").update(
                                {"foto_capa_url": enviar_capa(nova_obra["id"], capa)}
                            ).eq("id", nova_obra["id"]).execute()
                        carregar_obras.clear()
                        st.success(f"✅ Obra {nome} cadastrada.")
                        st.rerun()
                    except Exception as e:
                        st.error(f"Não foi possível cadastrar (nome repetido?). Detalhe: {e}")

        obras_todas = carregar_obras(False)
        if obras_todas:
            st.markdown("**Obras cadastradas** — edite na tabela e salve (desmarque *ativa* para arquivar)")
            base = pd.DataFrame(obras_todas)[["id", "nome_obra", "construtora",
                                              "engenheiro_responsavel", "foto_capa_url", "ativa"]]
            ed = st.data_editor(base, hide_index=True, width="stretch", key="ed_obras",
                                disabled=["id"], column_config={"id": None})
            if st.button("💾 Salvar obras"):
                nomes = [str(limpo(ed.at[i, "nome_obra"]) or "").strip() for i in base.index]
                if any(not n for n in nomes):
                    st.error("O nome da obra não pode ficar em branco. Para tirar uma obra da lista, "
                             "desmarque a coluna **ativa** em vez de apagar o nome.")
                elif len({n.lower() for n in nomes}) < len(nomes):
                    st.error("Há duas obras com o mesmo nome. Cada obra precisa de um nome diferente.")
                else:
                    falhas = []
                    for i in base.index:
                        mudou = {c: limpo(ed.at[i, c]) for c in base.columns
                                 if c != "id" and limpo(ed.at[i, c]) != limpo(base.at[i, c])}
                        if "nome_obra" in mudou:
                            mudou["nome_obra"] = str(mudou["nome_obra"]).strip()
                        if "ativa" in mudou:
                            mudou["ativa"] = bool(mudou["ativa"])
                        if mudou:
                            try:
                                supabase.table("obras").update(mudou).eq("id", base.at[i, "id"]).execute()
                            except Exception as e:
                                falhas.append(f"{base.at[i, 'nome_obra']}: {e}")
                    carregar_obras.clear()
                    if falhas:
                        st.error("Algumas obras não foram salvas:\n\n" + "\n\n".join(falhas))
                    else:
                        st.success("✅ Obras atualizadas.")
                        st.rerun()

            with st.expander("Empresas de cada obra", expanded=True):
                st.caption("Essas empresas aparecem para escolha em Equipes e em Empresas / Visitas do RDO. "
                           "Uma por linha. O estagiário ainda pode digitar uma empresa nova na hora.")
                o_emp = st.selectbox("Obra", [o["id"] for o in obras_todas], format_func=nome_obra,
                                     key="emp_obra")
                atual_emp = "\n".join(texto_para_lista(obra_por_id(o_emp).get("empresas_parceiras")))
                novo_emp = st.text_area("Empresas que atuam nesta obra", atual_emp, height=160,
                                        key=f"emp_txt_{o_emp}")
                if st.button("Salvar empresas", key="emp_salvar"):
                    try:
                        supabase.table("obras").update(
                            {"empresas_parceiras": "\n".join(unicos(texto_para_lista(novo_emp))) or None}
                        ).eq("id", o_emp).execute()
                        carregar_obras.clear()
                        st.success("Empresas atualizadas.")
                        st.rerun()
                    except Exception as e:
                        st.error("Não foi possível salvar. Rode no Supabase a linha de SQL "
                                 f"que cria a coluna empresas_parceiras. Detalhe: {e}")

            with st.expander("🖼️ Trocar foto de capa"):
                o_id = st.selectbox("Obra", [o["id"] for o in obras_todas], format_func=nome_obra,
                                    key="capa_obra")
                arq = st.file_uploader("Nova foto", type=["jpg", "jpeg", "png"], key="capa_arq")
                if arq and st.button("Enviar capa"):
                    supabase.table("obras").update({"foto_capa_url": enviar_capa(o_id, arq)}) \
                        .eq("id", o_id).execute()
                    carregar_obras.clear()
                    st.success("✅ Capa atualizada.")
                    st.rerun()

    with s_users:
        ativas = carregar_obras()
        with st.form("novo_usuario", clear_on_submit=True):
            st.markdown("**Cadastrar usuário / estagiário**")
            c1, c2 = st.columns(2)
            nome_u = c1.text_input("Nome completo*")
            email_u = c2.text_input("E-mail (login)*")
            c3, c4, c5 = st.columns(3)
            perfil_u = c3.selectbox("Perfil*", ["estagiario", "coordenador"],
                                    format_func={"estagiario": "Estagiário",
                                                 "coordenador": "Coordenador"}.get)
            obra_u = c4.selectbox("Obra (obrigatória p/ estagiário)", [None] + [o["id"] for o in ativas],
                                  format_func=lambda v: "—" if v is None else nome_obra(v))
            senha_u = c5.text_input("Senha inicial*", type="password")
            if st.form_submit_button("Cadastrar usuário", type="primary"):
                problema = erro_senha(senha_u)
                if not (nome_u and "@" in email_u):
                    st.error("Informe o nome e um e-mail válido.")
                elif perfil_u == "estagiario" and not obra_u:
                    st.error("Estagiário precisa estar vinculado a uma obra.")
                elif problema:
                    st.error(problema)
                else:
                    try:
                        supabase.table("usuarios").insert({
                            "nome": nome_u.strip(), "email": email_u.strip().lower(),
                            "senha_hash": hash_senha(senha_u), "perfil": perfil_u,
                            "obra_id": obra_u if perfil_u == "estagiario" else None,
                        }).execute()
                        st.success(f"✅ Usuário {email_u} criado. Passe a senha inicial pessoalmente.")
                        st.rerun()
                    except Exception as e:
                        st.error(f"Não foi possível criar (e-mail repetido?). Detalhe: {e}")

        users = (supabase.table("usuarios").select("id,nome,email,perfil,obra_id,ativo,ultimo_login")
                 .order("nome").execute().data or [])
        if users:
            t = pd.DataFrame(users)
            t["Obra"] = t["obra_id"].map(lambda v: nome_obra(v) if v else "Todas")
            t["Último acesso"] = t["ultimo_login"].map(
                lambda v: f"{pd.to_datetime(v, utc=True).tz_convert(TZ):%d/%m/%Y %H:%M}"
                if isinstance(v, str) and v else "—")
            st.dataframe(t[["nome", "email", "perfil", "Obra", "ativo", "Último acesso"]],
                         hide_index=True, width="stretch")

            st.markdown("**Gerenciar usuário**")
            por_id = {u["id"]: u for u in users}
            alvo = por_id[st.selectbox("Usuário", list(por_id), key="adm_user",
                                       format_func=lambda i: f'{por_id[i]["nome"]} ({por_id[i]["email"]})')]
            e1, e2 = st.columns([3, 1])
            novo_email = e1.text_input("E-mail (login)", alvo["email"], key=f"adm_email_{alvo['id']}")
            e2.write(""); e2.write("")
            if e2.button("✉️ Salvar e-mail", key="adm_email_btn"):
                novo_email = (novo_email or "").strip().lower()
                if "@" not in novo_email or "." not in novo_email.split("@")[-1]:
                    st.error("Informe um e-mail válido.")
                elif novo_email == (alvo["email"] or "").lower():
                    st.info("O e-mail não mudou.")
                elif any((u["email"] or "").lower() == novo_email for u in users):
                    st.error("Esse e-mail já está em uso por outro usuário.")
                else:
                    try:
                        supabase.table("usuarios").update({"email": novo_email}).eq("id", alvo["id"]).execute()
                        st.success(f"✅ E-mail alterado para {novo_email}. A senha continua a mesma.")
                        st.rerun()
                    except Exception as e:
                        st.error(f"Não foi possível alterar o e-mail. Detalhe: {e}")

            c1, c2, c3 = st.columns(3)
            with c1:
                nova_senha = st.text_input("Nova senha", type="password", key="adm_senha")
                if st.button("🔑 Redefinir senha"):
                    problema = erro_senha(nova_senha)
                    if problema:
                        st.error(problema)
                    else:
                        supabase.table("usuarios").update({"senha_hash": hash_senha(nova_senha)}) \
                            .eq("id", alvo["id"]).execute()
                        st.success("✅ Senha redefinida.")
            with c2:
                if alvo["perfil"] == "estagiario" and ativas:
                    destino = st.selectbox("Transferir para a obra", [o["id"] for o in ativas],
                                           format_func=nome_obra, key="adm_obra")
                    if st.button("🔁 Transferir"):
                        supabase.table("usuarios").update({"obra_id": destino}).eq("id", alvo["id"]).execute()
                        st.success("✅ Estagiário transferido.")
                        st.rerun()
            with c3:
                if alvo["id"] == USUARIO["id"]:
                    st.caption("Você não pode desativar o próprio usuário.")
                elif st.button("⛔ Desativar acesso" if alvo["ativo"] else "✅ Reativar acesso"):
                    supabase.table("usuarios").update({"ativo": not alvo["ativo"]}).eq("id", alvo["id"]).execute()
                    st.rerun()
