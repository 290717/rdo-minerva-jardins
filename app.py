import io
import os
import tempfile
from datetime import datetime
from fpdf import FPDF
import pandas as pd
from PIL import Image
import streamlit as st
from supabase import create_client

# Configuração visual da página
st.set_page_config(page_title="RDO Digital - Minerva", layout="wide", page_icon="🏗️")

# Estilo do menu lateral claro com botões arredondados
st.markdown("""
<style>
    [data-testid="stSidebar"] div[role="radiogroup"] > label {
        padding: 10px 14px;
        border-radius: 12px;
        margin-bottom: 6px;
        transition: background 0.2s;
    }
    [data-testid="stSidebar"] div[role="radiogroup"] > label:hover {
        background-color: rgba(0, 0, 0, 0.05);
    }
    [data-testid="stSidebar"] div[role="radiogroup"] > label:has(input:checked) {
        background-color: #E6DDD3;
    }
    [data-testid="stSidebar"] div[role="radiogroup"] > label:has(input:checked) * {
        color: #1E1916 !important;
        font-weight: 600;
    }
</style>
""", unsafe_allow_html=True)


# Conexão com o Supabase
@st.cache_resource
def init_connection():
    url = st.secrets["SUPABASE_URL"]
    key = st.secrets["SUPABASE_KEY"]
    return create_client(url, key)


supabase = init_connection()


def carregar_dados(nome_tabela):
    try:
        res = supabase.table(nome_tabela).select("*").order("id").execute()
        df = pd.DataFrame(res.data)
        if not df.empty:
            colunas_dados = list(c for c in df.columns if c != "id")
            df = df.dropna(how="all", subset=colunas_dados)
            df = df[~(df[colunas_dados].astype(str).apply(lambda x: x.str.strip() == "").all(axis=1))]
        return df
    except Exception as e:
        st.error(f"Erro ao ler {nome_tabela}: {e}")
        return pd.DataFrame()


def salvar_dados(dados_dict, nome_tabela):
    try:
        supabase.table(nome_tabela).insert(dados_dict).execute()
        return True
    except Exception as e:
        st.error(f"Erro ao salvar no banco ({nome_tabela}): {e}")
        return False


def atualizar_dados(dados_dict, nome_tabela, registro_id):
    try:
        supabase.table(nome_tabela).update(dados_dict).eq("id", registro_id).execute()
        return True
    except Exception as e:
        st.error(f"Erro ao atualizar no banco ({nome_tabela}): {e}")
        return False


def criar_pdf_rdo(df_dados, lista_fotos):
    pdf = FPDF()
    pdf.add_page()

    pdf.set_font("Arial", "B", 16)
    pdf.cell(0, 10, "RELATORIO DIARIO DE OBRA (RDO) - MINERVA", ln=True, align="C")
    pdf.set_font("Arial", "I", 11)
    pdf.cell(0, 6, "Obra: Jardins de Nazare", ln=True, align="C")
    pdf.ln(6)

    nomes_bonitos = {
        "data": "Data do Relatorio",
        "clima_manha": "Clima (Manha)",
        "clima_tarde": "Clima (Tarde)",
        "condicao": "Condicao de Trabalho",
        "horas_paradas": "Horas Paradas (Chuva)",
        "terceiros": "Empresas / Visitas Presentes",
        "obs_visitas": "Detalhes das Visitas",
        "atividades": "Resumo das Atividades Executadas"
    }

    if not df_dados.empty:
        ultimo_rdo = df_dados.drop(columns="id", errors="ignore").iloc[-1]

        for coluna, valor in ultimo_rdo.items():
            rotulo = nomes_bonitos.get(coluna, coluna.replace("_", " ").title())
            valor_str = str(valor) if pd.notna(valor) and str(valor).strip() != "" else "Nao informado"

            if coluna == "horas_paradas":
                valor_str = f"{valor_str}h"

            pdf.set_font("Arial", "B", 11)
            rotulo_limpo = f"{rotulo}: ".encode("latin-1", "replace").decode("latin-1")
            pdf.write(7, rotulo_limpo)

            pdf.set_font("Arial", "", 11)
            valor_limpo = f"{valor_str}\n".encode("latin-1", "replace").decode("latin-1")
            pdf.write(7, valor_limpo)
            pdf.ln(2)
    else:
        pdf.set_font("Arial", size=11)
        pdf.cell(0, 10, "Nenhum dado de RDO registrado na planilha ainda.", ln=True)

    if lista_fotos:
        pdf.ln(5)
        pdf.set_font("Arial", "B", 13)
        pdf.cell(0, 10, "REGISTRO FOTOGRAFICO DE CAMPO:", ln=True)
        pdf.ln(3)

        for foto in lista_fotos:
            img = Image.open(foto)
            if img.mode in ("RGBA", "P"):
                img = img.convert("RGB")

            with tempfile.NamedTemporaryFile(delete=False, suffix=".jpg") as tmp:
                img.save(tmp.name, format="JPEG")
                if pdf.get_y() > 190:
                    pdf.add_page()
                pdf.image(tmp.name, x=15, w=120)
                pdf.ln(5)
            os.unlink(tmp.name)

    return bytes(pdf.output())


# --- BARRA LATERAL (MENU DE NAVEGAÇÃO) ---
with st.sidebar:
    st.image("predio Nazaré.jpg", use_container_width=True)
    st.markdown("### Construtora Minerva")
    st.caption("Obra: Jardins de Nazaré")
    st.divider()

    pagina = st.radio(
        "Navegação",
        (
            "📋 RDO / Clima",
            "👷 Equipes / Apartamentos",
            "🚛 Concretagem",
            "📌 RNC (Qualidade)",
            "📊 Coordenador Geral"
        ),
        label_visibility="collapsed"
    )

    st.divider()
    st.caption("Engenharia 4.0 - 👷🏽‍♀️ Sara Elienai")

# --- CABEÇALHO PRINCIPAL ---
st.title("🏗️ RDO Digital / Gestão de Campo")
st.divider()

# ==========================================
# ABA 1: RDO DIÁRIO E CLIMA REAL + PDF/FOTOS
# ==========================================
if pagina == "📋 RDO / Clima":
    st.subheader("Registro Diário de Obra")
    col1, col2, col3 = st.columns(3)
    with col1:
        data_rdo = st.date_input("Data", datetime.today())
    with col2:
        clima_m = st.selectbox("Clima Manhã (Real)", ("Sol", "Nublado", "Chuva Fraca", "Chuva Forte"))
    with col3:
        clima_t = st.selectbox("Clima Tarde (Real)", ("Sol", "Nublado", "Chuva Fraca", "Chuva Forte"))

    condicao = st.radio(
        "Condição de Trabalho no Canteiro",
        ("Praticável", "Parcialmente Impraticável", "Totalmente Impraticável"),
        horizontal=True
    )

    horas_chuva = 0.0
    if "Chuva" in clima_m or "Chuva" in clima_t:
        horas_chuva = st.number_input("Quantas horas a obra ficou parada por chuva?", min_value=0.0, max_value=12.0, step=0.5)

    empresas = st.multiselect("Empresas / Visitas Técnicas Presentes", (
        "Equipe Própria Minerva",
        "Cerqueira (Empreiteira)",
        "Saint-Gobain (Monocapa)",
        "Fiscalização / Prefeitura",
        "Equipe GWF",
        "Equipe FG",
        "Infra de ar-condicionado",
        "Outros Fornecedores"
    ))
    obs_visitas = st.text_input("Detalhes das visitas (Ex: Técnico da Saint-Gobain validou fachada norte)")
    atividades = st.text_area("Resumo das Atividades Executadas Hoje")

    df_rdo_completo = carregar_dados("rdo_diario")
    data_str = data_rdo.strftime("%d/%m/%Y")

    dados_para_salvar = {
        "data": data_str,
        "clima_manha": clima_m,
        "clima_tarde": clima_t,
        "condicao": condicao,
        "horas_paradas": float(horas_chuva),
        "terceiros": ", ".join(empresas),
        "obs_visitas": obs_visitas,
        "atividades": atividades
    }

    rdo_existente = pd.DataFrame()
    if not df_rdo_completo.empty and "data" in df_rdo_completo.columns:
        rdo_existente = df_rdo_completo[df_rdo_completo["data"] == data_str]

    if not rdo_existente.empty:
        st.warning(f"⚠️ Já existe um RDO salvo para o dia *{data_str}*.")
        if st.button("🔄 Atualizar RDO Existente deste Dia", type="primary"):
            id_existente = int(rdo_existente.iloc[-1]["id"])
            if atualizar_dados(dados_para_salvar, "rdo_diario", id_existente):
                st.success(f"✅ RDO do dia {data_str} atualizado com sucesso!")
                st.rerun()
    else:
        if st.button("Salvar RDO do Dia", type="primary"):
            if not atividades.strip():
                st.error("❌ Preencha o 'Resumo das Atividades Executadas Hoje' antes de salvar.")
            elif salvar_dados(dados_para_salvar, "rdo_diario"):
                st.success("✅ RDO salvo na nuvem com sucesso!")
                st.rerun()

    # --- GERADOR DE PDF COM FOTOS NA ABA 1 ---
    st.divider()
    st.subheader("📄 Gerar Relatório Diário em PDF (Com Fotos)")

    if not df_rdo_completo.empty and "data" in df_rdo_completo.columns:
        datas_unicas = [d for d in df_rdo_completo["data"].dropna().unique() if str(d).strip() != ""]
        datas_ordenadas = sorted(
            datas_unicas,
            key=lambda d: pd.to_datetime(str(d).strip(), dayfirst=True, errors="coerce"),
            reverse=True
        )
        data_escolhida = st.selectbox("Selecione o dia do RDO para gerar o PDF:", datas_ordenadas)
    else:
        data_escolhida = None
        st.info("Nenhum RDO salvo encontrado no banco ainda.")

    fotos_galeria = st.file_uploader(
        "Anexar fotos do serviço executado (JPG ou PNG):",
        type=["jpg", "jpeg", "png"],
        accept_multiple_files=True
    )

    if "mostrar_camera" not in st.session_state:
        st.session_state.mostrar_camera = False

    texto_botao = "❌ Fechar Câmera" if st.session_state.mostrar_camera else "📷 Tirar Foto na Hora"
    if st.button(texto_botao):
        st.session_state.mostrar_camera = not st.session_state.mostrar_camera
        st.rerun()

    foto_camera = None
    if st.session_state.mostrar_camera:
        foto_camera = st.camera_input("Aponte e tire a foto do serviço")

    fotos_enviadas = list(fotos_galeria) if fotos_galeria else []
    if foto_camera is not None:
        fotos_enviadas.append(foto_camera)

    if data_escolhida and st.button(f"Preparar PDF do RDO ({data_escolhida})"):
        df_rdo_filtrado = df_rdo_completo[df_rdo_completo["data"] == data_escolhida]
        pdf_pronto = criar_pdf_rdo(df_rdo_filtrado, fotos_enviadas)

        st.success(f"PDF do dia {data_escolhida} gerado com sucesso! Clique abaixo para baixar.")
        data_limpa = pd.to_datetime(str(data_escolhida).strip(), dayfirst=True, errors="coerce")
        data_arquivo = data_limpa.strftime("%Y%m%d") if pd.notna(data_limpa) else str(data_escolhida).replace("/", "-")

        st.download_button(
            label="📥 Baixar Relatório RDO em PDF",
            data=pdf_pronto,
            file_name=f"RDO_Minerva_Jardins_{data_arquivo}.pdf",
            mime="application/pdf"
        )

data_arquivo = data_limpa.strftime("%Y%m%d") if pd.notna(data_limpa) else str(data_escolhida).replace("/", "-")
st.download_button(
label="📥 Baixar Relatório RDO em PDF",
data=pdf_pronto,
file_name=f"RDO_Minerva_Jardins_{data_arquivo}.pdf",
mime="application/pdf"
)
```python 
# ==========================================
# ABA 2: ALOCAÇÃO DE EQUIPES POR APARTAMENTO
# ==========================================
elif pagina == "👷 Equipes / Apartamentos":
    st.subheader("Rastreabilidade de Equipes por Pavimento/Unidade")
    c1, c2, c3 = st.columns(3)
    with c1:
        data_eq = st.date_input("Data da Alocação", datetime.today())
        colab = st.text_input("Nome do Colaborador ou Líder de Equipe")
        emp_colab = st.selectbox("Empresa", ("Construtora Minerva", "Cerqueira", "Saint-Gobain-Monocapa", "DWG Hidraulica", "FG Elétrica", "Outra"))
    with c2:
        pav = st.selectbox("Pavimento", (
            "Subsolo", "Térreo", "1º Pavimento", "2º Pavimento", "3º Pavimento",
            "4º Pavimento", "5º Pavimento", "6º Pavimento", "7º Pavimento",
            "8º Pavimento", "9º Pavimento", "Cobertura", "Fachada", "Área Comum"
        ))
        unidade = st.text_input("Apartamento / Setor (Ex: Apto 101, Hall, Fachada Norte)")
    with c3:
        servico_eq = st.text_input("Serviço Executado (Ex: Alvenaria, Reboco, Elétrica)")
        qtd_pessoas = st.number_input("Quantidade de Profissionais na Equipe", min_value=1, max_value=50, value=1)

    if st.button("Salvar Alocação de Equipe", type="primary"):
        if not colab.strip():
            st.error("❌ Informe o nome do colaborador ou líder da equipe.")
        else:
            ok = salvar_dados({
                "data": data_eq.strftime("%d/%m/%Y"),
                "colaborador": colab,
                "empresa": emp_colab,
                "pavimento": pav,
                "unidade": unidade,
                "servico": servico_eq,
                "quantidade": int(qtd_pessoas)
            }, "equipes")
            if ok:
                st.success("✅ Equipe registrada com sucesso!")
                st.rerun()

    st.divider()
    st.markdown("### 📋 Histórico de Equipes Alocadas")
    df_equipes = carregar_dados("equipes")
    if not df_equipes.empty:
        st.dataframe(df_equipes.drop(columns=["id"], errors="ignore"), use_container_width=True)
    else:
        st.info("Nenhum registro de equipe encontrado.")

# ==========================================
# ABA 3: CONTROLE DE CONCRETAGEM
# ==========================================
elif pagina == "🚛 Concretagem":
    st.subheader("Controle Tecnológico de Concretagem")
    c1, c2, c3 = st.columns(3)
    with c1:
        data_conc = st.date_input("Data da Concretagem", datetime.today())
        elemento = st.text_input("Elemento Estrutural (Ex: Laje 3º Pav, Pilares Térreo)")
    with c2:
        concreteira = st.text_input("Concreteira / Fornecedor")
        fck = st.selectbox("FCK Especificado (MPa)", ("25 MPa", "30 MPa", "35 MPa", "40 MPa", "45 MPa"))
    with c3:
        volume = st.number_input("Volume Lançado (m³)", min_value=0.5, max_value=500.0, step=0.5)
        slump = st.text_input("Slump Test Medido (Ex: 12 ± 2 cm)")

    obs_conc = st.text_area("Observações / Rastreabilidade de Caminhões e CPs")

    if st.button("Salvar Registro de Concretagem", type="primary"):
        if not elemento.strip():
            st.error("❌ Informe o elemento estrutural concretado.")
        else:
            ok = salvar_dados({
                "data": data_conc.strftime("%d/%m/%Y"),
                "elemento": elemento,
                "concreteira": concreteira,
                "fck": fck,
                "volume": float(volume),
                "slump": slump,
                "observacoes": obs_conc
            }, "concretagem")
            if ok:
                st.success("✅ Concretagem registrada com sucesso!")
                st.rerun()

    st.divider()
    st.markdown("### 📋 Histórico de Concretagens")
    df_conc = carregar_dados("concretagem")
    if not df_conc.empty:
        st.dataframe(df_conc.drop(columns=["id"], errors="ignore"), use_container_width=True)
    else:
        st.info("Nenhum registro de concretagem encontrado.")

# ==========================================
# ABA 4: RNC (REGISTRO DE NÃO CONFORMIDADE)
# ==========================================
elif pagina == "📌 RNC (Qualidade)":
    st.subheader("Gestão da Qualidade - Registro de Não Conformidade (RNC)")
    c1, c2 = st.columns(2)
    with c1:
        data_rnc = st.date_input("Data da Ocorrência", datetime.today())
        local_rnc = st.text_input("Local / Pavimento / Apartamento")
        responsavel_rnc = st.selectbox("Empresa Responsável", (
            "Equipe Própria Minerva", "Cerqueira (Empreiteira)", "Saint-Gobain (Monocapa)",
            "DWG Hidráulica", "FG Elétrica", "Outros"
        ))
    with c2:
        gravidade = st.selectbox("Gravidade", ("Baixa", "Média", "Alta / Crítica"))
        status_rnc = st.selectbox("Status", ("Aberta", "Em Correção", "Concluída / Validada"))
        prazo_rnc = st.date_input("Prazo para Correção", datetime.today())

    descricao_rnc = st.text_area("Descrição da Não Conformidade e Ação Corretiva")

    if st.button("Salvar RNC", type="primary"):
        if not descricao_rnc.strip():
            st.error("❌ Descreva a não conformidade antes de salvar.")
        else:
            ok = salvar_dados({
                "data": data_rnc.strftime("%d/%m/%Y"),
                "local": local_rnc,
                "responsavel": responsavel_rnc,
                "gravidade": gravidade,
                "status": status_rnc,
                "prazo": prazo_rnc.strftime("%d/%m/%Y"),
                "descricao": descricao_rnc
            }, "rnc")
            if ok:
                st.success("✅ RNC registrada com sucesso!")
                st.rerun()

    st.divider()
    st.markdown("### 📋 Painel de RNCs")
    df_rnc = carregar_dados("rnc")
    if not df_rnc.empty:
        st.dataframe(df_rnc.drop(columns=["id"], errors="ignore"), use_container_width=True)
    else:
        st.info("Nenhuma RNC registrada até o momento.")

# ==========================================
# ABA 5: PAINEL DO COORDENADOR GERAL
# ==========================================
elif pagina == "📊 Coordenador Geral":
    st.subheader("Indicadores Executivos da Obra - Jardins de Nazaré")

    df_rdo = carregar_dados("rdo_diario")
    df_eq = carregar_dados("equipes")
    df_conc = carregar_dados("concretagem")
    df_rnc = carregar_dados("rnc")

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("RDOs Registrados", len(df_rdo))

    total_horas_chuva = pd.to_numeric(df_rdo["horas_paradas"], errors="coerce").sum() if (not df_rdo.empty and "horas_paradas" in df_rdo.columns) else 0.0
    m2.metric("Horas Paradas (Chuva)", f"{total_horas_chuva:.1f}h")

    total_concreto = pd.to_numeric(df_conc["volume"], errors="coerce").sum() if (not df_conc.empty and "volume" in df_conc.columns) else 0.0
    m3.metric("Concreto Lançado", f"{total_concreto:.1f} m³")

    rncs_abertas = len(df_rnc[df_rnc["status"] != "Concluída / Validada"]) if (not df_rnc.empty and "status" in df_rnc.columns) else len(df_rnc)
    m4.metric("RNCs Pendentes", rncs_abertas)

    st.divider()
    st.markdown("### 📅 Últimos RDOs Lançados")
    if not df_rdo.empty:
        st.dataframe(df_rdo.drop(columns=["id"], errors="ignore").tail(10), use_container_width=True)
    else:
        st.info("Nenhum RDO cadastrado ainda.")