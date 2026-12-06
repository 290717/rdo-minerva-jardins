import io
import os
import tempfile
from datetime import datetime
from fpdf import FPDF
import pandas as pd
from PIL import Image
import streamlit as st
from supabase import create_client

def comprimir_foto(arquivo_foto, largura_max=1024, qualidade=75):
    """Redimensiona e comprime a imagem para ~150 KB mantendo nitidez para RDO."""
    img = Image.open(arquivo_foto)

    if img.mode in ("RGBA", "P", "LA"):
        img = img.convert("RGB")

    if img.width > largura_max:
        proporcao = largura_max / float(img.width)
        nova_altura = int(float(img.height) * proporcao)
        img = img.resize((largura_max, nova_altura), Image.Resampling.LANCZOS)

    buffer_comprimido = io.BytesIO()
    img.save(buffer_comprimido, format="JPEG", optimize=True, quality=qualidade)
    buffer_comprimido.seek(0)
    return buffer_comprimido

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
    except Exception:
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
            if img.mode in ("RGBA", "P", "LA"):
                img = img.convert("RGB")
            if img.width > 1024:
                img = img.resize((1024, int(img.height * (1024 / img.width))))

            with tempfile.NamedTemporaryFile(delete=False, suffix=".jpg") as tmp:
                img.save(tmp.name, format="JPEG", optimize=True, quality=75)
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

    hoje_str = datetime.today().strftime("%d/%m/%Y")
    df_rnc_total = carregar_dados("issues")

    # Filtra apenas as RNCs registradas na data de hoje
    if not df_rnc_total.empty and "data_abertura" in df_rnc_total.columns:
        df_rnc_hoje = df_rnc_total[df_rnc_total["data_abertura"] == hoje_str]
    else:
        df_rnc_hoje = pd.DataFrame()

    # Destaque com a quantidade de RNCs apenas do dia atual
    st.metric(label=f"📌 RNCs Registradas Hoje ({hoje_str})", value=len(df_rnc_hoje))
    st.divider()

    c1, c2 = st.columns(2)
    with c1:
        data_rnc = st.date_input("Data da Ocorrência", datetime.today())
        local_rnc = st.text_input("Local / Pavimento / Apartamento")
        disciplina_rnc = st.selectbox("Disciplina / Empresa Responsável", (
            "Alvenaria / Estrutura", "Poços Banheiros", "Hidráulica", "Elétrica",
            "Fachada / Monocapa", "Acabamento / Revestimento", "Outros"
        ))
    with c2:
        status_rnc = st.selectbox("Status", ("Aberta", "Em Correção", "Concluída"))

    descricao_rnc = st.text_area("Descrição da Não Conformidade e Ação Corretiva")

    if st.button("Salvar RNC", type="primary"):
        if not descricao_rnc.strip():
            st.error("❌ Descreva a não conformidade antes de salvar.")
        else:
            ok = salvar_dados({
                "data_abertura": data_rnc.strftime("%d/%m/%Y"),
                "local": local_rnc,
                "disciplina": disciplina_rnc,
                "status": status_rnc,
                "descricao": descricao_rnc
            }, "issues")
            if ok:
                st.success("✅ RNC registrada com sucesso!")
                st.rerun()

    st.divider()
    st.markdown(f"### 📋 RNCs Lançadas Hoje ({hoje_str})")
    if not df_rnc_hoje.empty:
        st.dataframe(df_rnc_hoje.drop(columns=["id"], errors="ignore"), use_container_width=True)
    else:
        st.info("Nenhuma RNC registrada hoje. O histórico de dias anteriores está disponível na aba do Coordenador Geral.")

# ==========================================
# ABA 5: PAINEL DO COORDENADOR GERAL
# ==========================================
elif pagina == "📊 Coordenador Geral":
    st.subheader("Painel Executivo - Coordenador Geral")

    df_rdo_geral = carregar_dados("rdo_diario")
    df_eq_geral = carregar_dados("alocacao_equipes")
    df_conc_geral = carregar_dados("concretagem")
    df_rnc_geral = carregar_dados("issues")

    # 1. DESTAQUE DO DIA (DATA + TOTAL DE FUNCIONÁRIOS NO DIA)
    hoje_str = datetime.today().strftime("%d/%m/%Y")
    datas_eq = []
    if not df_eq_geral.empty and "data" in df_eq_geral.columns:
        datas_eq = [d for d in df_eq_geral["data"].dropna().unique() if str(d).strip() != ""]

    if datas_eq:
        datas_eq_ord = sorted(
            datas_eq,
            key=lambda d: pd.to_datetime(str(d).strip(), dayfirst=True, errors="coerce"),
            reverse=True
        )
        data_painel = st.selectbox("📅 Selecione a Data para consultar o Efetivo:", datas_eq_ord)
    else:
        data_painel = hoje_str

    # Calcula o total de funcionários na data selecionada
    total_func_dia = 0
    if not df_eq_geral.empty and "data" in df_eq_geral.columns:
        df_eq_dia = df_eq_geral[df_eq_geral["data"] == data_painel]
        if not df_eq_dia.empty:
            if "quantidade" in df_eq_dia.columns:
                total_func_dia = int(pd.to_numeric(df_eq_dia["quantidade"], errors="coerce").fillna(1).sum())
            else:
                total_func_dia = len(df_eq_dia)

    c_top1, c_top2 = st.columns(2)
    c_top1.metric("📅 Data de Referência", data_painel)
    c_top2.metric("👷 Total de Funcionários no Dia", f"{total_func_dia} colaboradores")

    st.divider()

    # 2. INDICADORES ACUMULADOS MENORES LOGO ABAIXO
    st.markdown("""
    <style>
        div[data-testid="stMetricValue"] {
            font-size: 1.45rem !important;
        }
        div[data-testid="stMetricLabel"] {
            font-size: 0.85rem !important;
        }
    </style>
    """, unsafe_allow_html=True)

    st.caption("Resumo Acumulado da Obra")
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Total de RDOs", len(df_rdo_geral))

    total_chuva = pd.to_numeric(df_rdo_geral["horas_paradas"], errors="coerce").sum() if (not df_rdo_geral.empty and "horas_paradas" in df_rdo_geral.columns) else 0.0
    m2.metric("Horas Paradas (Chuva)", f"{total_chuva:.1f}h")

    total_conc = pd.to_numeric(df_conc_geral["volume"], errors="coerce").sum() if (not df_conc_geral.empty and "volume" in df_conc_geral.columns) else 0.0
    m3.metric("Concreto Lançado", f"{total_conc:.1f} m³")

    if not df_rnc_geral.empty and "status" in df_rnc_geral.columns:
        rncs_pendentes = len(df_rnc_geral[df_rnc_geral["status"] != "Concluída"])
    else:
        rncs_pendentes = len(df_rnc_geral)
    m4.metric("RNCs Pendentes (Geral)", rncs_pendentes)

    st.divider()
    st.info("Dados sincronizados na nuvem. Dê dois cliques em qualquer célula para editar e clique em Salvar.")

    aba_rdo, aba_eq, aba_conc, aba_rnc = st.tabs([
        "Histórico RDO", "Mapa de Equipes", "Concretagem", "Histórico de RNCs"
    ])

    tabelas_abas = [
        (aba_rdo, "rdo_diario"),
        (aba_eq, "alocacao_equipes"),
        (aba_conc, "concretagem"),
        (aba_rnc, "issues")
    ]

    for aba_atual, nome_tab in tabelas_abas:
        with aba_atual:
            df_tab = carregar_dados(nome_tab)
            if not df_tab.empty:
                df_exibir = df_tab.copy()
                df_exibir.insert(0, "Nº", range(1, len(df_exibir) + 1))
                df_editado = st.data_editor(
                    df_exibir,
                    column_config={"id": None},
                    disabled=["Nº"],
                    use_container_width=True,
                    key=f"editor_{nome_tab}"
                )
                if st.button(f"💾 Salvar alterações em {nome_tab}", key=f"btn_save_{nome_tab}"):
                    for _, linha in df_editado.iterrows():
                        reg_id = int(linha["id"])
                        dados_atualizados = linha.drop(labels=["Nº", "id"]).to_dict()
                        atualizar_dados(dados_atualizados, nome_tab, reg_id)
                    st.success(f"✅ Alterações salvas em {nome_tab}!")
                    st.rerun()
            else:
                st.info(f"Nenhum registro encontrado em {nome_tab}.")

    st.divider()
    st.subheader("Excluir Registro")
    cat_excluir = st.selectbox(
        "Escolha a categoria:",
        ("rdo_diario", "alocacao_equipes", "concretagem", "issues")
    )
    df_del = carregar_dados(cat_excluir)
    if not df_del.empty:
        opcoes_del = {}
        for idx, row in df_del.reset_index(drop=True).iterrows():
            col_data = row.get("data", row.get("data_abertura", ""))
            col_info = row.get("clima_manha", row.get("colaborador", row.get("elemento", row.get("local", ""))))
            rotulo = f"Nº {idx + 1} | {col_data} - {col_info}"
            opcoes_del[rotulo] = int(row["id"])

        escolha_del = st.selectbox("Selecione o registro para apagar:", list(opcoes_del.keys()))
        if st.button("🗑️ Excluir Registro Selecionado", type="primary"):
            if excluir_registro(cat_excluir, opcoes_del[escolha_del]):
                st.success("✅ Registro excluído com sucesso!")
                st.rerun()
    else:
        st.info("Nenhum registro disponível para exclusão nesta categoria.")