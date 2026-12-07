# =====================================================================
#  RDO DIGITAL / GESTÃO DE CAMPO — SaaS MULTIOBRAS
#  Streamlit + Supabase (Postgres + Storage) + FPDF2
#
#  Perfis
#    • estagiario  -> acessa SOMENTE a obra vinculada no cadastro.
#                     Não vê a aba Coordenador Geral nem exclui registros.
#    • coordenador -> seletor "🏢 Obra" (todas ou uma), painel em tempo
#                     real, editores, exclusão e administração.
#
#  Rodar:     streamlit run app.py
#  Segredos:  .streamlit/secrets.toml  (SUPABASE_URL, SUPABASE_SERVICE_KEY)
# =====================================================================

from __future__ import annotations

import io
import time
import uuid
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import bcrypt
import numpy as np
import pandas as pd
import streamlit as st
from fpdf import FPDF
from fpdf.enums import MethodReturnValue, XPos, YPos
from PIL import Image, ImageOps
from supabase import Client, create_client

# ---------------------------------------------------------------------
# CONFIGURAÇÕES
# ---------------------------------------------------------------------
APP_NOME = "RDO Digital"
TZ = ZoneInfo("America/Sao_Paulo")
BUCKET = "fotos-rdo"

FOTO_MAX_PX = 1024          # compressão das fotos (Storage e PDF)
FOTO_QUALIDADE = 75
SEMAFORO_SEG = 60           # atualização automática do painel
MAX_TENTATIVAS_LOGIN = 5
BLOQUEIO_LOGIN_SEG = 300
TODAS = "__TODAS__"

VINCULOS = ["ADM", "Empreiteira", "Diária"]
CLIMAS = ["Ensolarado", "Parcialmente nublado", "Nublado", "Chuva fraca", "Chuva forte"]
CONDICOES = ["Praticável", "Parcialmente praticável", "Impraticável"]
FUNCOES = ["Engenheiro", "Mestre de obras", "Encarregado", "Pedreiro", "Servente",
           "Carpinteiro", "Armador", "Eletricista", "Encanador", "Pintor", "Gesseiro",
           "Operador de máquina", "Técnico de segurança", "Almoxarife", "Vigia"]
PRIORIDADES = ["Baixa", "Média", "Alta", "Crítica"]
STATUS_RNC = ["Aberta", "Em andamento", "Resolvida"]
CATEGORIAS_RNC = ["Qualidade", "Segurança", "Projeto", "Suprimentos", "Prazo", "Outro"]
DIAS_SEMANA = ["Segunda-feira", "Terça-feira", "Quarta-feira", "Quinta-feira",
               "Sexta-feira", "Sábado", "Domingo"]

# cores do PDF (azul-petróleo)
PETROLEO = (11, 79, 92)
PETROLEO_ESCURO = (7, 55, 65)
PETROLEO_CLARO = (222, 238, 241)
PETROLEO_MEDIO = (196, 224, 229)
CINZA_LINHA = (210, 216, 218)
CINZA_TEXTO = (95, 105, 110)
TEXTO = (30, 36, 40)
ZEBRA = (246, 249, 250)

st.set_page_config(page_title=APP_NOME, page_icon="🏗️", layout="wide")


# =====================================================================
# INFRAESTRUTURA
# =====================================================================
@st.cache_resource
def sb() -> Client:
    """Cliente Supabase com a chave SERVICE_ROLE (fica só no servidor)."""
    return create_client(st.secrets["SUPABASE_URL"], st.secrets["SUPABASE_SERVICE_KEY"])


def storage():
    return sb().storage.from_(BUCKET)


def agora() -> datetime:
    return datetime.now(TZ)


def hoje() -> date:
    return agora().date()


def br(d) -> str:
    if d is None or d == "" or (isinstance(d, float) and np.isnan(d)):
        return ""
    if isinstance(d, str):
        try:
            d = date.fromisoformat(d[:10])
        except ValueError:
            return d
    return d.strftime("%d/%m/%Y")


def hora_local(ts) -> str:
    """'2026-12-06T21:42:48.21+00:00' -> '18:42' (Brasília)."""
    if not ts:
        return ""
    try:
        return pd.to_datetime(ts, utc=True).tz_convert(TZ).strftime("%H:%M")
    except (ValueError, TypeError):
        return ""


def hash_senha(senha: str) -> str:
    return bcrypt.hashpw(senha.encode("utf-8"), bcrypt.gensalt(rounds=12)).decode("utf-8")


def confere_senha(senha: str, senha_hash: str | None) -> bool:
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


def limpo(v):
    """Converte valores do pandas/numpy em algo que o Supabase aceita (JSON)."""
    if v is None:
        return None
    if isinstance(v, (list, dict)):
        return v
    try:
        if pd.isna(v):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(v, np.generic):
        v = v.item()
    if isinstance(v, (pd.Timestamp, datetime)):
        return v.date().isoformat() if isinstance(v, pd.Timestamp) else v.isoformat()
    if isinstance(v, date):
        return v.isoformat()
    if isinstance(v, str):
        return v.strip()
    return v


def comprimir_imagem(conteudo: bytes, lado_max: int = FOTO_MAX_PX,
                     qualidade: int = FOTO_QUALIDADE) -> tuple[bytes, int, int]:
    """Corrige a rotação do celular, converte para JPEG e limita o lado maior."""
    img = Image.open(io.BytesIO(conteudo))
    img = ImageOps.exif_transpose(img).convert("RGB")
    img.thumbnail((lado_max, lado_max), Image.LANCZOS)
    out = io.BytesIO()
    img.save(out, format="JPEG", quality=qualidade, optimize=True)
    return out.getvalue(), img.width, img.height


# =====================================================================
# OBRAS (cache)
# =====================================================================
@st.cache_data(ttl=60, show_spinner=False)
def carregar_obras(somente_ativas: bool = True) -> list[dict]:
    q = sb().table("obras").select("*").order("nome_obra")
    if somente_ativas:
        q = q.eq("ativa", True)
    return q.execute().data or []


def obra_por_id(obra_id) -> dict:
    return next((o for o in carregar_obras(False) if o["id"] == obra_id), {})


def nome_obra(obra_id) -> str:
    return obra_por_id(obra_id).get("nome_obra", "—")


@st.cache_data(ttl=3000, show_spinner=False)
def url_assinada(caminho: str) -> str | None:
    try:
        res = storage().create_signed_url(caminho, 3600)
        return res.get("signedURL") or res.get("signedUrl")
    except Exception:
        return None


def url_capa(obra: dict) -> str | None:
    ref = (obra or {}).get("foto_capa_url")
    if not ref:
        return None
    return ref if ref.startswith("http") else url_assinada(ref)


# =====================================================================
# LOGIN E PERMISSÕES
# =====================================================================
def usuario() -> dict | None:
    return st.session_state.get("user")


def eh_coordenador() -> bool:
    u = usuario()
    return bool(u) and u.get("perfil") == "coordenador"


def tela_login():
    _, meio, _ = st.columns([1, 1.2, 1])
    with meio:
        st.markdown(f"<h2 style='text-align:center'>🏗️ {APP_NOME}</h2>", unsafe_allow_html=True)
        st.markdown("<p style='text-align:center;color:gray'>Gestão de Campo · Acesso restrito</p>",
                    unsafe_allow_html=True)

        bloqueio = st.session_state.get("bloqueio_ate", 0)
        if time.time() < bloqueio:
            st.error(f"Muitas tentativas incorretas. Aguarde {int(bloqueio - time.time())} segundos.")
            st.stop()

        with st.form("login"):
            email = st.text_input("E-mail").strip().lower()
            senha = st.text_input("Senha", type="password")
            entrar = st.form_submit_button("Entrar", type="primary", width="stretch")

    if not entrar:
        st.stop()

    res = (sb().table("usuarios").select("*").eq("email", email)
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

    sb().table("usuarios").update({"ultimo_login": agora().isoformat()}).eq("id", u["id"]).execute()
    u.pop("senha_hash", None)                     # o hash nunca fica na sessão
    st.session_state.clear()
    st.session_state["user"] = u
    st.rerun()


def obra_escopo() -> str | None:
    """
    Obra em uso.
      • estagiário: SEMPRE a obra do cadastro (não vem de nenhum widget)
      • coordenador: a escolhida no seletor, ou None = Todas as Obras
    """
    u = usuario()
    if u["perfil"] == "estagiario":
        return u["obra_id"]
    sel = st.session_state.get("obra_sel", TODAS)
    return None if sel == TODAS else sel


def garantir_obra(obra_id) -> str:
    """Barreira antes de qualquer gravação."""
    u = usuario()
    if not obra_id:
        st.error("Selecione uma obra no menu lateral para lançar dados.")
        st.stop()
    if u["perfil"] != "coordenador" and obra_id != u["obra_id"]:
        st.error("Acesso negado a esta obra.")
        st.stop()
    return obra_id


def somente_coordenador():
    if not eh_coordenador():
        st.error("Ação permitida apenas ao Coordenador Geral.")
        st.stop()


def consulta(tabela: str, colunas: str = "*"):
    """SELECT já filtrado pelo escopo de obra do usuário."""
    escopo = obra_escopo()
    q = sb().table(tabela).select(colunas)
    if escopo:
        return q.eq("obra_id", escopo)
    if not eh_coordenador():
        raise PermissionError("Usuário sem obra vinculada.")
    return q


def com_coluna_obra(t: pd.DataFrame) -> pd.DataFrame:
    if not t.empty and "obra_id" in t.columns and obra_escopo() is None:
        t.insert(0, "Obra", t["obra_id"].map(nome_obra))
    return t


COLUNAS_TECNICAS = ["obra_id", "usuario_id", "created_at", "atividades_frentes"]


# =====================================================================
# FOTOS NO SUPABASE STORAGE
# =====================================================================
def salvar_foto(obra_id: str, d: date, arquivo, legenda: str):
    garantir_obra(obra_id)
    conteudo, w, h = comprimir_imagem(arquivo.getvalue())
    caminho = f"{obra_id}/{d.isoformat()}/{uuid.uuid4().hex}.jpg"
    storage().upload(caminho, conteudo, {"content-type": "image/jpeg", "upsert": "false"})
    sb().table("rdo_fotos").insert({
        "obra_id": obra_id, "data": d.isoformat(), "storage_path": caminho,
        "legenda": (legenda or "").strip() or None, "largura_px": w, "altura_px": h,
        "tamanho_bytes": len(conteudo), "usuario_id": usuario()["id"],
    }).execute()


def listar_fotos(obra_id: str, d: date) -> list[dict]:
    return (sb().table("rdo_fotos").select("*").eq("obra_id", obra_id)
            .eq("data", d.isoformat()).order("created_at").execute().data or [])


def excluir_fotos(fotos: list[dict]):
    somente_coordenador()
    if not fotos:
        return
    storage().remove([f["storage_path"] for f in fotos])
    sb().table("rdo_fotos").delete().in_("id", [f["id"] for f in fotos]).execute()


def baixar_foto(caminho: str) -> bytes | None:
    try:
        return storage().download(caminho)
    except Exception:
        return None


# =====================================================================
# PDF — LAYOUT CORPORATIVO AZUL-PETRÓLEO
# =====================================================================
def _t(v) -> str:
    """Texto seguro para as fontes padrão do PDF (latin-1)."""
    if v is None:
        return ""
    if isinstance(v, float) and np.isnan(v):
        return ""
    s = str(v)
    for a, b in {"–": "-", "—": "-", "“": '"', "”": '"', "‘": "'", "’": "'",
                 "•": "-", "…": "...", " ": " "}.items():
        s = s.replace(a, b)
    return s.encode("latin-1", "replace").decode("latin-1")


class PDFRDO(FPDF):
    def __init__(self):
        super().__init__(orientation="P", unit="mm", format="A4")
        self.set_margins(12, 12, 12)
        self.set_auto_page_break(auto=True, margin=16)
        self.rodape = ""

    # ------------------------------------------------------------ base
    def footer(self):
        self.set_y(-11)
        self.set_draw_color(*CINZA_LINHA)
        self.set_line_width(0.2)
        self.line(self.l_margin, self.get_y(), self.w - self.r_margin, self.get_y())
        self.ln(1.5)
        self.set_font("Helvetica", "", 7)
        self.set_text_color(*CINZA_TEXTO)
        self.cell(0, 4, _t(self.rodape))
        self.set_x(self.l_margin)
        self.cell(0, 4, _t(f"Página {self.page_no()} de {{nb}}"), align="R")

    def cor(self, rgb, alvo="texto"):
        {"texto": self.set_text_color, "fundo": self.set_fill_color,
         "linha": self.set_draw_color}[alvo](*rgb)

    def caber(self, altura: float):
        if self.get_y() + altura > self.page_break_trigger:
            self.add_page()

    def linhas_texto(self, largura: float, texto: str, altura_linha: float) -> int:
        try:
            return max(1, len(self.multi_cell(largura, altura_linha, _t(texto),
                                              dry_run=True, output=MethodReturnValue.LINES)))
        except TypeError:   # fpdf2 antigo
            return max(1, int(self.get_string_width(_t(texto)) / max(largura - 2, 1)) + 1)

    def cortar(self, texto: str, largura: float) -> str:
        s = _t(texto)
        if self.get_string_width(s) <= largura - 2:
            return s
        while s and self.get_string_width(s + "...") > largura - 2:
            s = s[:-1]
        return s + "..."

    # -------------------------------------------------------- cabeçalho
    def cabecalho_rdo(self, obra: dict, rdo: dict, d: date):
        larg = self.w
        # faixa principal
        self.cor(PETROLEO, "fundo")
        self.rect(0, 0, larg, 30, style="F")
        self.cor(PETROLEO_ESCURO, "fundo")
        self.rect(0, 30, larg, 1.2, style="F")

        self.set_xy(self.l_margin, 7)
        self.set_text_color(255, 255, 255)
        self.set_font("Helvetica", "B", 16)
        self.cell(130, 8, self.cortar((obra.get("construtora") or "CONSTRUTORA").upper(), 130))
        self.set_xy(self.l_margin, 16)
        self.set_font("Helvetica", "", 9.5)
        self.set_text_color(205, 230, 235)
        self.cell(130, 5, "RELATÓRIO DIÁRIO DE OBRA - RDO")

        # data em destaque à direita
        self.set_xy(self.w - self.r_margin - 50, 7)
        self.set_font("Helvetica", "B", 15)
        self.set_text_color(255, 255, 255)
        self.cell(50, 8, br(d), align="R")
        self.set_xy(self.w - self.r_margin - 50, 16)
        self.set_font("Helvetica", "", 9)
        self.set_text_color(205, 230, 235)
        self.cell(50, 5, _t(DIAS_SEMANA[d.weekday()]), align="R")

        # quadro de identificação
        y0 = 35
        alt = 25
        self.cor(PETROLEO_CLARO, "fundo")
        self.rect(self.l_margin, y0, self.epw, alt, style="F")
        self.cor(PETROLEO, "fundo")
        self.rect(self.l_margin, y0, 1.4, alt, style="F")

        clima = " / ".join(x for x in [
            f'Manhã: {rdo.get("clima_manha")}' if rdo.get("clima_manha") else "",
            f'Tarde: {rdo.get("clima_tarde")}' if rdo.get("clima_tarde") else ""] if x) or "-"
        campos = [
            [("OBRA", obra.get("nome_obra")), ("DATA", f"{br(d)} ({DIAS_SEMANA[d.weekday()]})"),
             ("CONDIÇÕES CLIMÁTICAS", clima)],
            [("ELABORADO POR", rdo.get("elaborado_por")),
             ("ENGENHEIRO RESPONSÁVEL", obra.get("engenheiro_responsavel")),
             ("CONDIÇÃO DE TRABALHO", rdo.get("condicao_trabalho"))],
        ]
        larg_col = [64, 56, self.epw - 4 - 120]
        for i, linha in enumerate(campos):
            x = self.l_margin + 4
            y = y0 + 3 + i * 11
            for (rot, val), w in zip(linha, larg_col):
                self.set_xy(x, y)
                self.set_font("Helvetica", "B", 6.8)
                self.cor(PETROLEO)
                self.cell(w, 3.5, _t(rot))
                self.set_xy(x, y + 3.8)
                self.set_font("Helvetica", "", 9)
                self.cor(TEXTO)
                self.cell(w, 5, self.cortar(val or "-", w))
                x += w
        self.set_xy(self.l_margin, y0 + alt + 6)

    def cabecalho_compacto(self, titulo: str, obra: dict, d: date):
        self.cor(PETROLEO, "fundo")
        self.rect(0, 0, self.w, 18, style="F")
        self.set_xy(self.l_margin, 5)
        self.set_text_color(255, 255, 255)
        self.set_font("Helvetica", "B", 12)
        self.cell(120, 8, _t(titulo))
        self.set_xy(self.w - self.r_margin - 80, 5)
        self.set_font("Helvetica", "", 9)
        self.set_text_color(205, 230, 235)
        self.cell(80, 8, self.cortar(f'{obra.get("nome_obra", "")}  |  {br(d)}', 80), align="R")
        self.set_xy(self.l_margin, 24)

    # ----------------------------------------------------------- seções
    def titulo_secao(self, numero: str, texto: str):
        self.caber(16)
        self.ln(2)
        y = self.get_y()
        self.cor(PETROLEO, "fundo")
        self.rect(self.l_margin, y, 7, 7, style="F")
        self.set_xy(self.l_margin, y)
        self.set_font("Helvetica", "B", 9.5)
        self.set_text_color(255, 255, 255)
        self.cell(7, 7, numero, align="C")
        self.set_xy(self.l_margin + 10, y)
        self.cor(PETROLEO)
        self.set_font("Helvetica", "B", 10.5)
        self.cell(0, 7, _t(texto.upper()))
        self.cor(PETROLEO, "linha")
        self.set_line_width(0.5)
        self.line(self.l_margin, y + 8.5, self.w - self.r_margin, y + 8.5)
        self.set_xy(self.l_margin, y + 11)

    def quadro_efetivo(self, equipes: list[dict]):
        larg = [50, 34, self.epw - 50 - 34 - 26, 26]
        cab = ["EMPRESA", "VÍNCULO / REGIME", "FUNÇÃO / FRENTE DE SERVIÇO", "QUANTIDADE"]
        alt = 6.6

        def cabecalho():
            self.cor(PETROLEO, "fundo")
            self.set_text_color(255, 255, 255)
            self.set_font("Helvetica", "B", 7.8)
            for c, w in zip(cab, larg):
                self.cell(w, 7.5, _t(c), fill=True, align="C" if c == "QUANTIDADE" else "L")
            self.ln()

        cabecalho()
        if not equipes:
            self.set_font("Helvetica", "I", 8.5)
            self.cor(CINZA_TEXTO)
            self.cell(self.epw, alt, "Nenhuma equipe lançada nesta data.", border="B",
                      new_x=XPos.LMARGIN, new_y=YPos.NEXT)

        ordem = {v: i for i, v in enumerate(VINCULOS)}
        equipes = sorted(equipes, key=lambda e: ((e.get("empresa") or "").upper(),
                                                 ordem.get(e.get("vinculo"), 9),
                                                 e.get("funcao") or ""))
        empresa_anterior = None
        total = 0
        self.cor(CINZA_LINHA, "linha")
        self.set_line_width(0.2)
        for i, e in enumerate(equipes):
            if self.get_y() + alt > self.page_break_trigger:
                self.add_page()
                cabecalho()
                empresa_anterior = None
            qtd = int(e.get("quantidade") or 0)
            total += qtd
            empresa = (e.get("empresa") or "-").upper()
            nova = empresa != empresa_anterior
            empresa_anterior = empresa

            self.cor(ZEBRA if i % 2 else (255, 255, 255), "fundo")
            funcao = e.get("funcao") or "-"
            if e.get("frente"):
                funcao = f'{funcao} - {e["frente"]}'
            self.set_font("Helvetica", "B" if nova else "", 8.5)
            self.cor(TEXTO if nova else CINZA_TEXTO)
            self.cell(larg[0], alt, self.cortar(empresa if nova else "", larg[0]), border="B", fill=True)
            self.set_font("Helvetica", "", 8.5)
            self.cor(TEXTO)
            self.cell(larg[1], alt, self.cortar(e.get("vinculo") or "-", larg[1]), border="B", fill=True)
            self.cell(larg[2], alt, self.cortar(funcao, larg[2]), border="B", fill=True)
            self.set_font("Helvetica", "B", 8.5)
            self.cell(larg[3], alt, str(qtd), border="B", fill=True, align="C")
            self.ln()

        # linha de total
        self.caber(9)
        self.cor(PETROLEO_MEDIO, "fundo")
        self.cor(PETROLEO_ESCURO)
        self.set_font("Helvetica", "B", 9)
        self.cell(sum(larg[:3]), 8, "  TOTAL GERAL DE COLABORADORES EM OBRA", fill=True)
        self.cor(PETROLEO, "fundo")
        self.set_text_color(255, 255, 255)
        self.set_font("Helvetica", "B", 11)
        self.cell(larg[3], 8, str(total), fill=True, align="C", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        return total

    def box_destaque(self, rotulo: str, texto: str):
        if not (texto or "").strip():
            return
        larg_txt = self.epw - 10
        n = self.linhas_texto(larg_txt, texto, 4.6)
        alt = 8 + n * 4.6 + 3
        self.ln(3)
        self.caber(alt)
        y = self.get_y()
        self.cor((252, 248, 232), "fundo")              # areia suave = destaque
        self.rect(self.l_margin, y, self.epw, alt, style="F")
        self.cor((214, 158, 46), "fundo")
        self.rect(self.l_margin, y, 1.6, alt, style="F")
        self.set_xy(self.l_margin + 5, y + 2.5)
        self.set_font("Helvetica", "B", 7.5)
        self.set_text_color(150, 100, 20)
        self.cell(0, 4, _t(rotulo.upper()))
        self.set_xy(self.l_margin + 5, y + 7.5)
        self.set_font("Helvetica", "I", 9)
        self.cor(TEXTO)
        self.multi_cell(larg_txt, 4.6, _t(texto.strip()))
        self.set_xy(self.l_margin, y + alt + 2)

    def bloco_frente(self, frente: str, descricao: str):
        itens = [i.strip(" -;\t") for i in
                 (descricao or "").replace(";", "\n").splitlines() if i.strip(" -;\t")]
        if not itens:
            return
        larg_txt = self.epw - 12
        alturas = [self.linhas_texto(larg_txt, i, 4.6) * 4.6 + 1 for i in itens]
        alt_total = 9 + sum(alturas) + 2
        if alt_total < (self.page_break_trigger - 30):
            self.caber(alt_total)
        y0, pagina0 = self.get_y(), self.page

        self.set_x(self.l_margin + 5)
        self.set_font("Helvetica", "B", 9.5)
        self.cor(PETROLEO)
        self.cell(0, 6, self.cortar(frente.upper(), self.epw - 5), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        self.ln(1)
        self.set_font("Helvetica", "", 9)
        self.cor(TEXTO)
        for item in itens:
            self.caber(5)
            y = self.get_y()
            self.cor(PETROLEO, "fundo")
            self.rect(self.l_margin + 6.5, y + 1.6, 1.4, 1.4, style="F")
            self.set_xy(self.l_margin + 10, y)
            self.multi_cell(larg_txt, 4.6, _t(item), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
            self.ln(1)
        y1 = self.get_y()
        if self.page == pagina0 and y1 > y0:      # filete lateral do bloco
            self.cor(PETROLEO, "fundo")
            self.rect(self.l_margin, y0, 1.2, y1 - y0, style="F")
        self.cor(CINZA_LINHA, "linha")
        self.set_line_width(0.2)
        self.line(self.l_margin, y1 + 1.5, self.w - self.r_margin, y1 + 1.5)
        self.ln(4)

    def assinaturas(self, estagiario: str, engenheiro: str):
        alt = 30
        if self.get_y() + alt > self.page_break_trigger:
            self.add_page()
        # encosta no pé da página quando sobra espaço
        y = max(self.get_y() + 14, self.page_break_trigger - alt + 8)
        meia = (self.epw - 24) / 2
        posicoes = [(self.l_margin, estagiario, "Estagiário de Engenharia"),
                    (self.l_margin + meia + 24, engenheiro, "Engenheiro Responsável")]
        self.cor(TEXTO, "linha")
        self.set_line_width(0.3)
        for x, nome, cargo in posicoes:
            self.line(x, y, x + meia, y)
            self.set_xy(x, y + 1.5)
            self.set_font("Helvetica", "B", 9)
            self.cor(TEXTO)
            self.cell(meia, 4.5, self.cortar(nome or "", meia), align="C")
            self.set_xy(x, y + 6)
            self.set_font("Helvetica", "", 7.8)
            self.cor(CINZA_TEXTO)
            self.cell(meia, 4, _t(cargo), align="C")
        self.set_xy(self.l_margin, y + 12)

    def pagina_fotos(self, fotos: list[dict], obra: dict, d: date):
        if not fotos:
            return
        self.add_page()
        self.cabecalho_compacto("REGISTRO FOTOGRÁFICO DE CAMPO", obra, d)
        espaco = 6
        larg_col = (self.epw - espaco) / 2
        alt_caixa = 66
        n = 0
        for i in range(0, len(fotos), 2):
            par = []
            for f in fotos[i:i + 2]:
                bruto = baixar_foto(f["storage_path"])
                if not bruto:
                    continue
                conteudo, w_px, h_px = comprimir_imagem(bruto, FOTO_MAX_PX, FOTO_QUALIDADE)
                n += 1
                par.append((conteudo, w_px, h_px, n, f.get("legenda")))
            if not par:
                continue
            if self.get_y() + alt_caixa + 10 > self.page_break_trigger:
                self.add_page()
                self.cabecalho_compacto("REGISTRO FOTOGRÁFICO DE CAMPO (cont.)", obra, d)
            y0 = self.get_y()
            for j, (conteudo, w_px, h_px, num, legenda) in enumerate(par):
                x0 = self.l_margin + j * (larg_col + espaco)
                # moldura
                self.cor(ZEBRA, "fundo")
                self.cor(CINZA_LINHA, "linha")
                self.set_line_width(0.2)
                self.rect(x0, y0, larg_col, alt_caixa, style="DF")
                # imagem centralizada dentro da moldura
                w = larg_col - 4
                h = w * h_px / w_px
                if h > alt_caixa - 4:
                    h = alt_caixa - 4
                    w = h * w_px / h_px
                self.image(io.BytesIO(conteudo), x=x0 + (larg_col - w) / 2,
                           y=y0 + (alt_caixa - h) / 2, w=w, h=h)
                # legenda
                self.set_xy(x0, y0 + alt_caixa + 1)
                self.set_font("Helvetica", "B", 7.8)
                self.cor(PETROLEO)
                rot = f"Foto {num:02d}"
                self.cell(self.get_string_width(rot) + 2, 4.5, rot)
                self.set_font("Helvetica", "", 7.8)
                self.cor(TEXTO)
                self.cell(larg_col - self.get_string_width(rot) - 2, 4.5,
                          self.cortar(f"- {legenda}" if legenda else "", larg_col - 14))
            self.set_xy(self.l_margin, y0 + alt_caixa + 9)


def dados_rdo(obra_id: str, d: date) -> dict:
    ds = d.isoformat()
    rdo = (sb().table("rdo_diario").select("*").eq("obra_id", obra_id)
           .eq("data", ds).order("id").limit(1).execute().data)
    return {
        "obra": obra_por_id(obra_id),
        "rdo": rdo[0] if rdo else {},
        "equipes": sb().table("alocacao_equipes").select("*").eq("obra_id", obra_id)
                       .eq("data", ds).execute().data or [],
        "fotos": listar_fotos(obra_id, d),
    }


def frentes_do_rdo(rdo: dict) -> list[dict]:
    frentes = rdo.get("atividades_frentes") or []
    if frentes:
        return [f for f in frentes if (f.get("descricao") or "").strip()]
    if (rdo.get("atividades") or "").strip():          # RDOs antigos (texto corrido)
        return [{"frente": "Atividades do dia", "descricao": rdo["atividades"]}]
    return []


def criar_pdf_rdo(obra_id: str, d: date, pdf: PDFRDO | None = None) -> bytes | PDFRDO:
    """
    Monta o RDO de UMA obra/data. Se receber um `pdf`, adiciona as páginas
    nele (para juntar várias obras em um arquivo) e devolve o próprio objeto.
    """
    garantir_obra(obra_id)
    x = dados_rdo(obra_id, d)
    obra, rdo = x["obra"], x["rdo"]
    externo = pdf is not None
    pdf = pdf or PDFRDO()
    pdf.rodape = (f'{obra.get("construtora") or ""} - {obra.get("nome_obra", "")} - RDO {br(d)}'
                  f'  |  Emitido em {agora():%d/%m/%Y %H:%M} por {usuario()["nome"]}')

    pdf.add_page()
    pdf.cabecalho_rdo(obra, rdo, d)

    if not rdo:
        pdf.set_font("Helvetica", "B", 10)
        pdf.set_text_color(180, 30, 30)
        pdf.cell(0, 6, "ATENÇÃO: RDO NÃO ENVIADO NESTA DATA.", new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    # Seção 1 — efetivo
    pdf.titulo_secao("1", "Quadro de efetivo por empresa")
    pdf.quadro_efetivo(x["equipes"])
    pdf.box_destaque("Observação do efetivo", rdo.get("obs_efetivo") or "")

    # Seção 2 — atividades por frente
    pdf.titulo_secao("2", "Atividades executadas")
    frentes = frentes_do_rdo(rdo)
    if not frentes:
        pdf.set_font("Helvetica", "I", 9)
        pdf.cor(CINZA_TEXTO)
        pdf.cell(0, 6, "Nenhuma atividade registrada.", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    for f in frentes:
        pdf.bloco_frente(f.get("frente") or "Geral", f.get("descricao") or "")

    if (rdo.get("observacoes") or "").strip():
        pdf.box_destaque("Observações gerais / ocorrências", rdo["observacoes"])

    if not x["fotos"]:
        pdf.ln(2)
        pdf.set_font("Helvetica", "I", 8)
        pdf.cor(CINZA_TEXTO)
        pdf.cell(0, 5, "Sem registro fotográfico nesta data.", new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    # Assinaturas
    pdf.assinaturas(rdo.get("elaborado_por") or "", obra.get("engenheiro_responsavel") or "")

    # Página seguinte — fotos
    pdf.pagina_fotos(x["fotos"], obra, d)

    return pdf if externo else bytes(pdf.output())


def criar_pdf_varias_obras(obras_ids: list[str], d: date) -> bytes:
    pdf = PDFRDO()
    for oid in obras_ids:
        criar_pdf_rdo(oid, d, pdf)
    return bytes(pdf.output())


# =====================================================================
# MENU LATERAL
# =====================================================================
def menu_lateral() -> date:
    u = usuario()
    with st.sidebar:
        if eh_coordenador():
            obras = carregar_obras()
            opcoes = [TODAS] + [o["id"] for o in obras]
            if st.session_state.get("obra_sel") not in opcoes:
                st.session_state["obra_sel"] = TODAS
            st.selectbox("🏢 Obra:", opcoes, key="obra_sel",
                         format_func=lambda v: "Todas as Obras" if v == TODAS else nome_obra(v))
            escolhida = obra_por_id(obra_escopo()) if obra_escopo() else None
        else:
            escolhida = obra_por_id(u["obra_id"])

        if escolhida:
            capa = url_capa(escolhida)
            if capa:
                st.image(capa, width="stretch")
            st.markdown(f'### {escolhida.get("nome_obra")}')
            st.caption(f'{escolhida.get("construtora") or ""}  \n'
                       f'Eng. resp.: {escolhida.get("engenheiro_responsavel") or "—"}')
        else:
            st.markdown("### 📊 Visão consolidada")

        st.divider()
        d = st.date_input("📅 Data", value=hoje(), max_value=hoje(), format="DD/MM/YYYY",
                          key="data_sel")
        st.divider()
        st.caption(f'👤 {u["nome"]}  \n{"Coordenador Geral" if eh_coordenador() else "Estagiário"}')

        with st.expander("🔑 Alterar minha senha"):
            with st.form("troca_senha", clear_on_submit=True):
                atual = st.text_input("Senha atual", type="password")
                nova = st.text_input("Nova senha", type="password")
                conf = st.text_input("Confirmar", type="password")
                if st.form_submit_button("Salvar"):
                    reg = sb().table("usuarios").select("senha_hash").eq("id", u["id"]).execute().data
                    problema = erro_senha(nova)
                    if not reg or not confere_senha(atual, reg[0]["senha_hash"]):
                        st.error("Senha atual incorreta.")
                    elif nova != conf:
                        st.error("As senhas não conferem.")
                    elif problema:
                        st.error(problema)
                    else:
                        sb().table("usuarios").update({"senha_hash": hash_senha(nova)}) \
                            .eq("id", u["id"]).execute()
                        st.success("Senha alterada.")

        if st.button("Sair", width="stretch"):
            st.session_state.clear()
            st.rerun()
    return d


def aviso_escolher_obra():
    st.info("Você está em **Todas as Obras**. Escolha uma obra em 🏢 Obra (menu lateral) "
            "para lançar dados. O acompanhamento geral está na aba 👔 Coordenador Geral.")


# =====================================================================
# ABA: RDO DO DIA
# =====================================================================
def aba_rdo(d: date):
    obra_id = obra_escopo()
    if not obra_id:
        aviso_escolher_obra()
        return

    reg = (sb().table("rdo_diario").select("*").eq("obra_id", obra_id)
           .eq("data", d.isoformat()).order("id").limit(1).execute().data)
    atual = reg[0] if reg else {}
    equipes = (sb().table("alocacao_equipes").select("*").eq("obra_id", obra_id)
               .eq("data", d.isoformat()).execute().data or [])
    efetivo = sum(int(e.get("quantidade") or 0) for e in equipes)

    st.subheader(f"📝 RDO de {br(d)} — {nome_obra(obra_id)}")
    if atual:
        st.success(f'✅ RDO enviado às {hora_local(atual.get("enviado_em") or atual.get("created_at"))} '
                   f'por {atual.get("elaborado_por") or "—"}. Salvar novamente atualiza o registro.')
    else:
        st.warning("🔴 RDO deste dia ainda não foi enviado.")

    k = f"{obra_id}_{d.isoformat()}"
    idx = lambda lista, v: lista.index(v) if v in lista else 0  # noqa: E731

    c1, c2, c3, c4 = st.columns(4)
    clima_m = c1.selectbox("Clima — manhã", CLIMAS, idx(CLIMAS, atual.get("clima_manha")), key=f"cm{k}")
    clima_t = c2.selectbox("Clima — tarde", CLIMAS, idx(CLIMAS, atual.get("clima_tarde")), key=f"ct{k}")
    cond = c3.selectbox("Condição de trabalho", CONDICOES,
                        idx(CONDICOES, atual.get("condicao_trabalho")), key=f"cd{k}")
    elaborado = c4.text_input("Elaborado por", atual.get("elaborado_por") or usuario()["nome"],
                              key=f"el{k}")

    # ---- efetivo do dia (vem da aba Equipes)
    st.markdown("##### 👷 Efetivo do dia")
    if equipes:
        resumo = (pd.DataFrame(equipes).fillna({"empresa": "-", "vinculo": "-"})
                  .groupby(["empresa", "vinculo"], as_index=False)["quantidade"].sum()
                  .rename(columns={"empresa": "Empresa", "vinculo": "Vínculo",
                                   "quantidade": "Quantidade"}))
        cA, cB = st.columns([3, 1])
        cA.dataframe(resumo, hide_index=True, width="stretch")
        cB.metric("Total em obra", efetivo)
    else:
        st.caption("Nenhuma equipe lançada nesta data — use a aba 👷 Equipes.")
    obs_efetivo = st.text_area(
        "Observação do efetivo", atual.get("obs_efetivo") or "", key=f"oe{k}", height=70,
        placeholder="Ex.: Apenas 2 carpinteiros atuaram em regime de diária na presente data.")

    # ---- atividades por frente de serviço
    st.markdown("##### 🛠️ Atividades executadas por frente de serviço")
    st.caption("Uma linha por frente. Separe os itens com ponto e vírgula ( ; ) — "
               "cada item vira um tópico no PDF.")
    iniciais = frentes_do_rdo(atual)
    if not iniciais:
        frentes_dia = sorted({e["frente"] for e in equipes if e.get("frente")})
        iniciais = [{"frente": f, "descricao": ""} for f in frentes_dia] or [{"frente": "", "descricao": ""}]
    ativ = st.data_editor(
        pd.DataFrame(iniciais, columns=["frente", "descricao"]),
        num_rows="dynamic", hide_index=True, width="stretch", key=f"af{k}",
        column_config={
            "frente": st.column_config.TextColumn("Frente de serviço", width="medium"),
            "descricao": st.column_config.TextColumn("Atividades executadas", width="large"),
        })
    observacoes = st.text_area("Observações gerais / ocorrências", atual.get("observacoes") or "",
                               key=f"ob{k}", height=80)

    # ---- fotos
    st.markdown("##### 📷 Fotos do dia")
    ver = st.session_state.get("upload_ver", 0)
    novas = st.file_uploader("Adicionar fotos", type=["jpg", "jpeg", "png", "webp"],
                             accept_multiple_files=True, key=f"up{k}_{ver}") or []
    legendas = [st.text_input(f"Legenda — {f.name}", key=f"lg{k}_{ver}_{i}") for i, f in enumerate(novas)]

    if st.button("💾 Enviar RDO", type="primary"):
        frentes = [{"frente": limpo(r["frente"]) or "Geral", "descricao": limpo(r["descricao"])}
                   for _, r in ativ.iterrows() if limpo(r["descricao"])]
        if not frentes:
            st.error("Descreva pelo menos uma atividade executada.")
            st.stop()
        garantir_obra(obra_id)
        dados = {
            "obra_id": obra_id, "data": d.isoformat(),
            "clima_manha": clima_m, "clima_tarde": clima_t, "condicao_trabalho": cond,
            "elaborado_por": elaborado.strip(), "obs_efetivo": obs_efetivo.strip() or None,
            "atividades_frentes": frentes,
            "atividades": "\n".join(f'{f["frente"]}: {f["descricao"]}' for f in frentes),
            "observacoes": observacoes.strip() or None, "usuario_id": usuario()["id"],
        }
        if atual:
            sb().table("rdo_diario").update(dados).eq("id", atual["id"]).execute()
        else:
            dados["enviado_em"] = agora().isoformat()
            sb().table("rdo_diario").insert(dados).execute()

        if novas:
            barra = st.progress(0.0, text="Enviando fotos…")
            for i, (f, leg) in enumerate(zip(novas, legendas)):
                salvar_foto(obra_id, d, f, leg)
                barra.progress((i + 1) / len(novas), text=f"Foto {i + 1} de {len(novas)}")
        st.session_state["upload_ver"] = ver + 1
        st.toast("RDO enviado!", icon="✅")
        time.sleep(0.5)
        st.rerun()

    fotos = listar_fotos(obra_id, d)
    if fotos:
        st.markdown(f"**Fotos salvas na nuvem ({len(fotos)})**")
        cols = st.columns(4)
        for i, f in enumerate(fotos):
            with cols[i % 4]:
                url = url_assinada(f["storage_path"])
                if url:
                    st.image(url, caption=f.get("legenda") or "", width="stretch")
                if eh_coordenador() and st.button("🗑️ Excluir foto", key=f"xf{f['id']}"):
                    excluir_fotos([f])
                    st.rerun()


# =====================================================================
# EDITOR GENÉRICO (data_editor + salvar alterações)
# =====================================================================
def editor_registros(tabela: str, linhas: list[dict], chave: str, travar: tuple = (),
                     config: dict | None = None, permitir_salvar: bool = True):
    if not linhas:
        st.info("Nenhum registro.")
        return
    base = pd.DataFrame(linhas)
    base = com_coluna_obra(base)
    base = base.drop(columns=[c for c in COLUNAS_TECNICAS if c in base.columns])
    for c in ("data", "prazo"):
        if c in base.columns:
            base[c] = pd.to_datetime(base[c], errors="coerce").dt.date
    travadas = [c for c in base.columns if c in ("id", "Obra", "enviado_em", "resolvido_em") + tuple(travar)]
    cfg = {"id": st.column_config.NumberColumn("ID", width="small")} if "id" in base.columns else {}
    cfg.update(config or {})

    editado = st.data_editor(base, key=f"ed_{chave}", hide_index=True, width="stretch",
                             disabled=travadas if permitir_salvar else True, column_config=cfg,
                             num_rows="fixed")
    if not permitir_salvar:
        return
    if st.button("💾 Salvar alterações", key=f"sv_{chave}"):
        editaveis = [c for c in base.columns if c not in travadas]
        alterados = 0
        for i in base.index:
            mudou = {c: limpo(editado.at[i, c]) for c in editaveis
                     if limpo(editado.at[i, c]) != limpo(base.at[i, c])}
            if mudou:
                q = sb().table(tabela).update(mudou).eq("id", limpo(base.at[i, "id"]))
                escopo = obra_escopo()
                if escopo:
                    q = q.eq("obra_id", escopo)
                q.execute()
                alterados += 1
        st.success(f"{alterados} registro(s) atualizado(s).") if alterados else st.info("Nada mudou.")
        if alterados:
            time.sleep(0.6)
            st.rerun()


# =====================================================================
# ABA: EQUIPES
# =====================================================================
def aba_equipes(d: date):
    obra_id = obra_escopo()
    st.subheader(f"👷 Alocação de equipes — {br(d)}")

    if not obra_id:
        linhas = consulta("alocacao_equipes").eq("data", d.isoformat()).execute().data or []
        if not linhas:
            st.info("Nenhuma equipe lançada nesta data.")
            return
        t = pd.DataFrame(linhas)
        t["Obra"] = t["obra_id"].map(nome_obra)
        t["vinculo"] = t["vinculo"].fillna("Não informado")
        quadro = pd.pivot_table(t, index="Obra", columns="vinculo", values="quantidade",
                                aggfunc="sum", fill_value=0, margins=True, margins_name="TOTAL")
        st.dataframe(quadro, width="stretch")
        return

    empresas = sorted({e["empresa"] for e in (consulta("alocacao_equipes", "empresa")
                                              .limit(500).execute().data or []) if e.get("empresa")})
    with st.form("nova_equipe", clear_on_submit=True):
        c1, c2, c3, c4, c5 = st.columns([2, 1.2, 1.6, 1.6, 0.8])
        empresa = c1.selectbox("Empresa", empresas or ["Própria"], accept_new_options=True,
                               help="Digite para cadastrar uma empresa nova.")
        vinculo = c2.selectbox("Vínculo / regime", VINCULOS)
        funcao = c3.selectbox("Função", FUNCOES, accept_new_options=True)
        frente = c4.text_input("Frente de serviço", placeholder="Ex.: Torre A — 5º pav.")
        qtd = c5.number_input("Qtd.", min_value=1, step=1, value=1)
        if st.form_submit_button("➕ Adicionar ao efetivo"):
            garantir_obra(obra_id)
            sb().table("alocacao_equipes").insert({
                "obra_id": obra_id, "data": d.isoformat(), "empresa": (empresa or "").strip(),
                "vinculo": vinculo, "funcao": funcao, "frente": frente.strip() or None,
                "quantidade": int(qtd), "usuario_id": usuario()["id"],
            }).execute()
            st.rerun()

    linhas = (consulta("alocacao_equipes").eq("data", d.isoformat())
              .order("empresa").execute().data or [])

    if not linhas and st.button("📋 Copiar o efetivo do último dia lançado"):
        ult = (consulta("alocacao_equipes", "data").lt("data", d.isoformat())
               .order("data", desc=True).limit(1).execute().data)
        if not ult:
            st.warning("Não há dia anterior com efetivo lançado.")
        else:
            anteriores = consulta("alocacao_equipes").eq("data", ult[0]["data"]).execute().data
            garantir_obra(obra_id)
            sb().table("alocacao_equipes").insert([{
                "obra_id": obra_id, "data": d.isoformat(), "empresa": a.get("empresa"),
                "vinculo": a.get("vinculo"), "funcao": a.get("funcao"), "frente": a.get("frente"),
                "quantidade": a.get("quantidade"), "usuario_id": usuario()["id"],
            } for a in anteriores]).execute()
            st.rerun()

    if linhas:
        st.metric("Total de colaboradores em obra", sum(int(r.get("quantidade") or 0) for r in linhas))
        st.caption("Corrija direto na tabela e clique em Salvar. "
                   + ("Para excluir, use a aba Coordenador Geral." if eh_coordenador()
                      else "Exclusões são feitas pelo coordenador."))
        editor_registros("alocacao_equipes", linhas, f"eq_{obra_id}_{d}", travar=("data",),
                         config={"vinculo": st.column_config.SelectboxColumn("vinculo", options=VINCULOS),
                                 "quantidade": st.column_config.NumberColumn("quantidade", min_value=0)})
    else:
        st.info("Nenhuma equipe lançada nesta data.")


# =====================================================================
# ABA: CONCRETAGEM
# =====================================================================
def aba_concretagem(d: date):
    obra_id = obra_escopo()
    st.subheader("🏗️ Concretagem")

    if obra_id:
        with st.form("nova_concretagem", clear_on_submit=True):
            st.caption(f"Lançamento em {br(d)}")
            c1, c2, c3, c4 = st.columns(4)
            elemento = c1.text_input("Elemento", placeholder="Laje 3º pav. — Torre A")
            fck = c2.number_input("fck (MPa)", min_value=0.0, step=5.0, value=30.0)
            vol = c3.number_input("Volume (m³)", min_value=0.0, step=0.5)
            slump = c4.number_input("Slump (cm)", min_value=0.0, step=1.0, value=10.0)
            c5, c6, c7 = st.columns(3)
            forn = c5.text_input("Concreteira")
            nf = c6.text_input("Nota fiscal")
            cps = c7.number_input("CPs moldados", min_value=0, step=1)
            obs = st.text_input("Observações")
            if st.form_submit_button("➕ Registrar concretagem"):
                if not elemento or vol <= 0:
                    st.error("Informe o elemento e o volume.")
                else:
                    garantir_obra(obra_id)
                    sb().table("concretagem").insert({
                        "obra_id": obra_id, "data": d.isoformat(), "elemento": elemento,
                        "fck_mpa": fck, "volume_m3": vol, "slump_cm": slump, "fornecedor": forn,
                        "nota_fiscal": nf, "cps_moldados": int(cps), "observacoes": obs,
                        "usuario_id": usuario()["id"],
                    }).execute()
                    st.rerun()
    else:
        aviso_escolher_obra()

    inicio = d - timedelta(days=30)
    linhas = (consulta("concretagem").gte("data", inicio.isoformat()).lte("data", d.isoformat())
              .order("data", desc=True).execute().data or [])
    st.markdown(f"**Últimos 30 dias** · volume total: "
                f'{sum(float(r.get("volume_m3") or 0) for r in linhas):,.2f} m³')
    t = com_coluna_obra(pd.DataFrame(linhas)) if linhas else pd.DataFrame()
    if t.empty:
        st.info("Nenhuma concretagem no período.")
    else:
        st.dataframe(t.drop(columns=[c for c in COLUNAS_TECNICAS if c in t.columns]),
                     hide_index=True, width="stretch")


# =====================================================================
# ABA: RNCs / ISSUES
# =====================================================================
def aba_issues(d: date):
    obra_id = obra_escopo()
    st.subheader("⚠️ RNCs e pendências")

    if obra_id:
        with st.expander("➕ Registrar nova RNC / pendência"):
            with st.form("nova_rnc", clear_on_submit=True):
                titulo = st.text_input("Título")
                desc = st.text_area("Descrição")
                c1, c2, c3, c4 = st.columns(4)
                cat = c1.selectbox("Categoria", CATEGORIAS_RNC)
                prio = c2.selectbox("Prioridade", PRIORIDADES, index=1)
                resp = c3.text_input("Responsável")
                prazo = c4.date_input("Prazo", value=None, format="DD/MM/YYYY")
                if st.form_submit_button("Registrar"):
                    if not titulo:
                        st.error("Informe o título.")
                    else:
                        garantir_obra(obra_id)
                        sb().table("issues").insert({
                            "obra_id": obra_id, "data": d.isoformat(), "titulo": titulo,
                            "descricao": desc, "categoria": cat, "prioridade": prio,
                            "status": "Aberta", "responsavel": resp,
                            "prazo": prazo.isoformat() if prazo else None,
                            "usuario_id": usuario()["id"],
                        }).execute()
                        st.rerun()

    filtro = st.multiselect("Status", STATUS_RNC, default=["Aberta", "Em andamento"])
    q = consulta("issues").order("data", desc=True)
    if filtro:
        q = q.in_("status", filtro)
    itens = q.execute().data or []
    if not itens:
        st.info("Nenhuma RNC com esse filtro.")
        return

    icone = {"Crítica": "🔴", "Alta": "🟠", "Média": "🟡", "Baixa": "🟢"}
    for it in itens:
        rot = f'{icone.get(it.get("prioridade"), "⚪")} {it.get("titulo")} · {it.get("status")}'
        if not obra_id:
            rot = f'[{nome_obra(it["obra_id"])}] {rot}'
        with st.expander(rot):
            st.write(it.get("descricao") or "—")
            st.caption(f'Aberta em {br(it.get("data"))} · {it.get("categoria") or "—"} · '
                       f'Resp.: {it.get("responsavel") or "—"} · Prazo: {br(it.get("prazo")) or "—"}')
            atual = it.get("status") if it.get("status") in STATUS_RNC else "Aberta"
            novo = st.selectbox("Status", STATUS_RNC, STATUS_RNC.index(atual), key=f'st{it["id"]}')
            if novo != atual and st.button("Salvar status", key=f'ss{it["id"]}'):
                garantir_obra(it["obra_id"])
                sb().table("issues").update({
                    "status": novo,
                    "resolvido_em": agora().isoformat() if novo == "Resolvida" else None,
                }).eq("id", it["id"]).eq("obra_id", it["obra_id"]).execute()
                st.rerun()


# =====================================================================
# ABA: PDF DO RDO
# =====================================================================
def aba_pdf(d: date):
    st.subheader("📄 PDF do RDO")
    obra_id = obra_escopo()
    d_pdf = st.date_input("Data do RDO", value=d, max_value=hoje(), format="DD/MM/YYYY", key="d_pdf")

    if obra_id:
        alvo = [obra_id]
    else:
        enviados = (sb().table("rdo_diario").select("obra_id").eq("data", d_pdf.isoformat())
                    .execute().data or [])
        ids = sorted({r["obra_id"] for r in enviados}, key=nome_obra)
        if not ids:
            st.info("Nenhuma obra enviou RDO nessa data.")
            return
        alvo = st.multiselect("Obras (um PDF com todas as selecionadas)", ids, default=ids,
                              format_func=nome_obra)

    existe = bool(alvo) and (sb().table("rdo_diario").select("id").in_("obra_id", alvo)
                             .eq("data", d_pdf.isoformat()).limit(1).execute().data)
    if not existe:
        st.warning("Não há RDO enviado nessa data.")
        return

    if st.button("Gerar PDF", type="primary"):
        with st.spinner("Montando o PDF com as fotos da nuvem…"):
            if len(alvo) == 1:
                st.session_state["pdf_bytes"] = criar_pdf_rdo(alvo[0], d_pdf)
                nome = nome_obra(alvo[0]).replace(" ", "_")
            else:
                st.session_state["pdf_bytes"] = criar_pdf_varias_obras(alvo, d_pdf)
                nome = "Todas_as_Obras"
            st.session_state["pdf_nome"] = f"RDO_{nome}_{d_pdf.isoformat()}.pdf"
    if st.session_state.get("pdf_bytes"):
        st.download_button("⬇️ Baixar PDF", st.session_state["pdf_bytes"],
                           file_name=st.session_state["pdf_nome"], mime="application/pdf",
                           type="primary")


# =====================================================================
# ABA: COORDENADOR GERAL
# =====================================================================
@st.fragment(run_every=SEMAFORO_SEG)
def semaforo_do_dia():
    obras = carregar_obras()
    d = hoje()
    rdos = (sb().table("rdo_diario").select("obra_id,enviado_em,created_at,elaborado_por")
            .eq("data", d.isoformat()).execute().data or [])
    equipes = (sb().table("alocacao_equipes").select("obra_id,quantidade")
               .eq("data", d.isoformat()).execute().data or [])
    enviado = {r["obra_id"]: r for r in rdos}
    efetivo: dict[str, int] = {}
    for e in equipes:
        efetivo[e["obra_id"]] = efetivo.get(e["obra_id"], 0) + int(e.get("quantidade") or 0)

    ok = sum(1 for o in obras if o["id"] in enviado)
    st.markdown(f"#### 🚦 Semáforo do Dia — {br(d)}")
    st.caption(f"Atualizado às {agora():%H:%M:%S} · atualiza sozinho a cada {SEMAFORO_SEG} s")
    m1, m2, m3 = st.columns(3)
    m1.metric("RDOs enviados", f"{ok} / {len(obras)}")
    m2.metric("RDOs pendentes", len(obras) - ok)
    m3.metric("Funcionários presentes hoje", sum(efetivo.get(o["id"], 0) for o in obras))

    linhas = []
    for o in obras:
        r = enviado.get(o["id"])
        linhas.append({
            "Status": "🟢 RDO Enviado Hoje" if r else "🔴 RDO Pendente",
            "Obra": o["nome_obra"],
            "Horário de envio": hora_local(r.get("enviado_em") or r.get("created_at")) if r else "—",
            "Elaborado por": (r or {}).get("elaborado_por") or "—",
            "Funcionários presentes": efetivo.get(o["id"], 0),
        })
    if linhas:
        tab = pd.DataFrame(linhas).sort_values(["Status", "Obra"], ascending=[False, True])
        st.dataframe(tab, hide_index=True, width="stretch",
                     column_config={"Funcionários presentes":
                                    st.column_config.ProgressColumn(
                                        "Funcionários presentes", format="%d", min_value=0,
                                        max_value=max(max(efetivo.values(), default=1), 1))})
    else:
        st.info("Nenhuma obra ativa cadastrada.")


def rotulo_registro(tabela: str, r: dict) -> str:
    base = f'#{r["id"]} · {br(r.get("data"))}'
    if not obra_escopo():
        base += f' · {nome_obra(r.get("obra_id"))}'
    extra = {
        "rdo_diario": r.get("elaborado_por"),
        "alocacao_equipes": f'{r.get("empresa")} · {r.get("funcao")} · {r.get("quantidade")}',
        "concretagem": f'{r.get("elemento")} · {r.get("volume_m3")} m³',
        "issues": r.get("titulo"),
    }[tabela]
    return f"{base} · {extra or ''}"


def aba_coordenador():
    somente_coordenador()
    semaforo_do_dia()
    st.divider()

    c1, c2 = st.columns(2)
    de = c1.date_input("De", hoje() - timedelta(days=30), format="DD/MM/YYYY", key="co_de")
    ate = c2.date_input("Até", hoje(), format="DD/MM/YYYY", key="co_ate")
    periodo = lambda tab: (consulta(tab).gte("data", de.isoformat())  # noqa: E731
                           .lte("data", ate.isoformat()).order("data", desc=True)
                           .execute().data or [])

    t1, t2, t3, t4 = st.tabs(["📚 Histórico RDO", "👷 Mapa de Equipes",
                              "🏗️ Concretagem", "⚠️ Histórico de RNCs"])
    with t1:
        st.caption("As atividades por frente são editadas na aba 📝 RDO do Dia.")
        editor_registros("rdo_diario", periodo("rdo_diario"), "co_rdo", travar=("atividades",),
                         config={"clima_manha": st.column_config.SelectboxColumn("clima_manha", options=CLIMAS),
                                 "clima_tarde": st.column_config.SelectboxColumn("clima_tarde", options=CLIMAS),
                                 "condicao_trabalho": st.column_config.SelectboxColumn(
                                     "condicao_trabalho", options=CONDICOES)})
    with t2:
        editor_registros("alocacao_equipes", periodo("alocacao_equipes"), "co_eq",
                         config={"vinculo": st.column_config.SelectboxColumn("vinculo", options=VINCULOS)})
    with t3:
        editor_registros("concretagem", periodo("concretagem"), "co_cc")
    with t4:
        editor_registros("issues", periodo("issues"), "co_rnc",
                         config={"status": st.column_config.SelectboxColumn("status", options=STATUS_RNC),
                                 "prioridade": st.column_config.SelectboxColumn("prioridade",
                                                                                options=PRIORIDADES)})

    # ---------------- exclusão de registros ----------------
    st.divider()
    st.markdown("#### 🗑️ Exclusão de registros")
    nomes = {"rdo_diario": "RDO", "alocacao_equipes": "Equipes",
             "concretagem": "Concretagem", "issues": "RNCs"}
    tabela = st.selectbox("Tabela", list(nomes), format_func=nomes.get, key="ex_tab")
    registros = periodo(tabela)
    por_id = {r["id"]: r for r in registros}
    sel = st.multiselect("Registros (período acima)", list(por_id),
                         format_func=lambda i: rotulo_registro(tabela, por_id[i]), key="ex_sel")
    apagar_fotos = tabela == "rdo_diario" and st.checkbox(
        "Excluir também as fotos desses dias no Storage", key="ex_fotos")
    confirma = st.checkbox("Confirmo que quero excluir definitivamente (não dá para desfazer).",
                           key="ex_ok")
    if st.button("Excluir selecionados", type="primary", disabled=not (sel and confirma)):
        somente_coordenador()
        if apagar_fotos:
            for i in sel:
                r = por_id[i]
                excluir_fotos(listar_fotos(r["obra_id"], date.fromisoformat(r["data"])))
        sb().table(tabela).delete().in_("id", sel).execute()
        st.success(f"{len(sel)} registro(s) excluído(s).")
        time.sleep(0.6)
        st.rerun()


# =====================================================================
# ABA: ADMINISTRAÇÃO
# =====================================================================
def enviar_capa(obra_id: str, arquivo) -> str:
    conteudo, _, _ = comprimir_imagem(arquivo.getvalue())
    caminho = f"capas/{obra_id}.jpg"
    storage().upload(caminho, conteudo, {"content-type": "image/jpeg", "upsert": "true"})
    url_assinada.clear()
    return caminho


def aba_admin():
    somente_coordenador()
    s_obras, s_users = st.tabs(["🏢 Obras", "👥 Usuários"])

    # ------------------------------ OBRAS
    with s_obras:
        with st.form("nova_obra", clear_on_submit=True):
            st.markdown("**Cadastrar nova obra**")
            c1, c2, c3 = st.columns(3)
            nome = c1.text_input("Nome da obra*")
            construtora = c2.text_input("Construtora*")
            eng = c3.text_input("Engenheiro responsável*")
            c4, c5 = st.columns(2)
            capa = c4.file_uploader("Foto de capa (opcional)", type=["jpg", "jpeg", "png", "webp"])
            capa_url = c5.text_input("…ou URL da foto de capa")
            if st.form_submit_button("Cadastrar obra", type="primary"):
                if not (nome and construtora and eng):
                    st.error("Preencha nome, construtora e engenheiro responsável.")
                else:
                    try:
                        nova = sb().table("obras").insert({
                            "nome_obra": nome.strip(), "construtora": construtora.strip(),
                            "engenheiro_responsavel": eng.strip(),
                            "foto_capa_url": capa_url.strip() or None, "ativa": True,
                        }).execute().data[0]
                        if capa:
                            sb().table("obras").update({"foto_capa_url": enviar_capa(nova["id"], capa)}) \
                                .eq("id", nova["id"]).execute()
                        carregar_obras.clear()
                        st.success(f"Obra {nome} cadastrada.")
                        st.rerun()
                    except Exception as e:
                        st.error(f"Não foi possível cadastrar (nome repetido?). Detalhe: {e}")

        obras = carregar_obras(False)
        if obras:
            st.markdown("**Obras cadastradas** — edite na tabela e salve")
            base = pd.DataFrame(obras)[["id", "nome_obra", "construtora", "engenheiro_responsavel",
                                        "foto_capa_url", "ativa"]]
            ed = st.data_editor(base, hide_index=True, width="stretch", key="ed_obras",
                                disabled=["id"], column_config={"id": None})
            if st.button("💾 Salvar obras"):
                for i in base.index:
                    mudou = {c: limpo(ed.at[i, c]) for c in base.columns
                             if c != "id" and limpo(ed.at[i, c]) != limpo(base.at[i, c])}
                    if mudou:
                        sb().table("obras").update(mudou).eq("id", base.at[i, "id"]).execute()
                carregar_obras.clear()
                st.success("Obras atualizadas.")
                st.rerun()

            with st.expander("🖼️ Trocar foto de capa"):
                o_id = st.selectbox("Obra", [o["id"] for o in obras], format_func=nome_obra, key="capa_obra")
                arq = st.file_uploader("Nova foto", type=["jpg", "jpeg", "png", "webp"], key="capa_arq")
                if arq and st.button("Enviar capa"):
                    sb().table("obras").update({"foto_capa_url": enviar_capa(o_id, arq)}) \
                        .eq("id", o_id).execute()
                    carregar_obras.clear()
                    st.success("Capa atualizada.")
                    st.rerun()

    # ------------------------------ USUÁRIOS
    with s_users:
        ativas = carregar_obras()
        with st.form("novo_usuario", clear_on_submit=True):
            st.markdown("**Cadastrar usuário / estagiário**")
            c1, c2 = st.columns(2)
            nome = c1.text_input("Nome completo*")
            email = c2.text_input("E-mail (login)*")
            c3, c4, c5 = st.columns(3)
            perfil = c3.selectbox("Perfil*", ["estagiario", "coordenador"],
                                  format_func={"estagiario": "Estagiário",
                                               "coordenador": "Coordenador"}.get)
            obra = c4.selectbox("Obra (obrigatória p/ estagiário)", [None] + [o["id"] for o in ativas],
                                format_func=lambda v: "—" if v is None else nome_obra(v))
            senha = c5.text_input("Senha inicial*", type="password")
            if st.form_submit_button("Cadastrar usuário", type="primary"):
                problema = erro_senha(senha)
                if not (nome and email and "@" in email):
                    st.error("Informe nome e um e-mail válido.")
                elif perfil == "estagiario" and not obra:
                    st.error("Estagiário precisa estar vinculado a uma obra.")
                elif problema:
                    st.error(problema)
                else:
                    try:
                        sb().table("usuarios").insert({
                            "nome": nome.strip(), "email": email.strip().lower(),
                            "senha_hash": hash_senha(senha), "perfil": perfil,
                            "obra_id": obra if perfil == "estagiario" else None,
                        }).execute()
                        st.success(f"Usuário {email} criado. Passe a senha inicial pessoalmente.")
                        st.rerun()
                    except Exception as e:
                        st.error(f"Não foi possível criar (e-mail repetido?). Detalhe: {e}")

        users = (sb().table("usuarios").select("id,nome,email,perfil,obra_id,ativo,ultimo_login")
                 .order("nome").execute().data or [])
        if not users:
            return
        t = pd.DataFrame(users)
        t["Obra"] = t["obra_id"].map(lambda v: nome_obra(v) if v else "Todas")
        t["Último acesso"] = t["ultimo_login"].map(
            lambda v: f"{br(v)} {hora_local(v)}" if isinstance(v, str) and v else "—")
        st.dataframe(t[["nome", "email", "perfil", "Obra", "ativo", "Último acesso"]],
                     hide_index=True, width="stretch")

        st.markdown("**Gerenciar usuário**")
        por_id = {u["id"]: u for u in users}
        alvo = por_id[st.selectbox("Usuário", list(por_id), key="adm_user",
                                   format_func=lambda i: f'{por_id[i]["nome"]} ({por_id[i]["email"]})')]
        c1, c2, c3 = st.columns(3)
        with c1:
            nova = st.text_input("Nova senha", type="password", key="adm_senha")
            if st.button("🔑 Redefinir senha"):
                problema = erro_senha(nova)
                if problema:
                    st.error(problema)
                else:
                    sb().table("usuarios").update({"senha_hash": hash_senha(nova)}) \
                        .eq("id", alvo["id"]).execute()
                    st.success("Senha redefinida.")
        with c2:
            if alvo["perfil"] == "estagiario" and ativas:
                destino = st.selectbox("Transferir para a obra", [o["id"] for o in ativas],
                                       format_func=nome_obra, key="adm_obra")
                if st.button("🔁 Transferir"):
                    sb().table("usuarios").update({"obra_id": destino}).eq("id", alvo["id"]).execute()
                    st.success("Estagiário transferido.")
                    st.rerun()
        with c3:
            if alvo["id"] == usuario()["id"]:
                st.caption("Você não pode desativar o próprio usuário.")
            elif st.button("⛔ Desativar acesso" if alvo["ativo"] else "✅ Reativar acesso"):
                sb().table("usuarios").update({"ativo": not alvo["ativo"]}).eq("id", alvo["id"]).execute()
                st.rerun()


# =====================================================================
# APLICAÇÃO
# =====================================================================
def main():
    if not usuario():
        tela_login()
        return

    d = menu_lateral()

    if eh_coordenador():
        nomes = ["👔 Coordenador Geral", "📝 RDO do Dia", "👷 Equipes", "🏗️ Concretagem",
                 "⚠️ RNCs", "📄 PDF do RDO", "⚙️ Administração"]
    else:
        nomes = ["📝 RDO do Dia", "👷 Equipes", "🏗️ Concretagem", "⚠️ RNCs", "📄 PDF do RDO"]
    abas = dict(zip(nomes, st.tabs(nomes)))

    if "👔 Coordenador Geral" in abas:
        with abas["👔 Coordenador Geral"]:
            aba_coordenador()
    with abas["📝 RDO do Dia"]:
        aba_rdo(d)
    with abas["👷 Equipes"]:
        aba_equipes(d)
    with abas["🏗️ Concretagem"]:
        aba_concretagem(d)
    with abas["⚠️ RNCs"]:
        aba_issues(d)
    with abas["📄 PDF do RDO"]:
        aba_pdf(d)
    if "⚙️ Administração" in abas:
        with abas["⚙️ Administração"]:
            aba_admin()


main()
