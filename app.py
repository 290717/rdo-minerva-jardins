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

    # Dicionário para traduzir os nomes técnicos do banco para nomes formais no PDF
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

            # Rótulo em negrito
            pdf.set_font("Arial", "B", 11)
            rotulo_limpo = f"{rotulo}: ".encode("latin-1", "replace").decode("latin-1")
            pdf.write(7, rotulo_limpo)

            # Conteúdo em fonte normal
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
        clima_m = st.selectbox("Clima Manhã (Real)", ("Bom / Sol", "Nublado", "Chuva Fraca", "Chuva Forte"))
    with col3:
        clima_t = st.selectbox("Clima Tarde (Real)", ("Bom / Sol", "Nublado", "Chuva Fraca", "Chuva Forte"))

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
        "Outros Fornecedores"
    ))
    obs_visitas = st.text_input("Detalhes das visitas (Ex: Técnico da Saint-Gobain validou fachada norte)")
    atividades = st.text_area("Resumo das Atividades Executadas Hoje")

    # Carrega dados existentes para validar duplicidade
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

    # Verifica se já existe um RDO salvo para a data selecionada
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
        datas_unicas = df_rdo_completo["data"].dropna().unique().tolist()
        datas_ordenadas = sorted(
            datas_unicas,
            key=lambda d: datetime.strptime(d, "%d/%m/%Y"),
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
        data_arquivo = datetime.strptime(data_escolhida, "%d/%m/%Y").strftime("%Y%m%d")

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
        colab = st.text_input("Nome do Colaborador ou Líder de Equipe")
        emp_colab = st.selectbox("Empresa", ("Construtora Minerva", "Cerqueira", "Saint-Gobain-Monocapa", "DWG Hidraulica", "FG Elétrica", "Outra"))
    with c2:
        pav = st.selectbox("Pavimento", (
            "Subsolo", "Térreo", "1º Pavimento", "2º Pavimento", "3º Pavimento",
            "4º Pavimento", "5º Pavimento", "6º Pavimento", "7º Pavimento",
            "8º Pavimento", "9º Pavimento", "Cobertura", "Fachada", "Muro"
        ))
        apto = st.text_input("Apartamento ou Local (Ex: Apto 102, Hall)")
    with c3:
        serv = st.selectbox("Serviço Executado", (
            "Alvenaria", "Monocapa", "Contrapiso", "Hidráulica", "Elétrica",
            "Impermeabilização", "Gesso", "Drywall", "Carpintaria","Cremalheira", "Pintura", "Armador"
        ))
        status_serv = st.selectbox("Status", ("Iniciado", "Em Andamento", "Concluído"))

    if st.button("Registrar Alocação de Equipe"):
        ok = salvar_dados({
            "data": datetime.today().strftime("%d/%m/%Y"),
            "colaborador": colab,
            "empresa": emp_colab,
            "pavimento": pav,
            "unidade": apto,
            "servico": serv,
            "status": status_serv
        }, "alocacao_equipes")
        if ok:
            st.success(f"✅ {colab} registrado no {pav} ({apto})!")

# ==========================================
# ABA 3: CONTROLE DE CONCRETAGEM
# ==========================================
elif pagina == "🚛 Concretagem":
    st.subheader("Recebimento de Concreto Usinado")
    cc1, cc2, cc3 = st.columns(3)
    with cc1:
        concreteira = st.text_input("Concreteira (Ex: Polimix, Votorantim)")
        nf = st.text_input("Número da Nota Fiscal / Ticket")
    with cc2:
        peca = st.text_input("Peça Concretada (Ex: Pilares 2º Pav)")
        fck = st.selectbox("FCK de Projeto (MPa)", (20, 25, 30, 35, 40))
    with cc3:
        vol_m3 = st.number_input("Volume (m³)", min_value=0.5, step=0.5)
        slump = st.number_input("Slump Obtido na Obra (cm)", min_value=1, max_value=30, value=12)

    status_conc = st.radio("Status do Recebimento", ("Aprovado", "Aprovado com Aditivo", "Recusado"), horizontal=True)

    if st.button("Salvar Caminhão de Concreto"):
        ok = salvar_dados({
            "data": datetime.today().strftime("%d/%m/%Y"),
            "concreteira": concreteira,
            "nf": nf,
            "peca": peca,
            "fck": int(fck),
            "volume_m3": float(vol_m3),
            "slump_cm": int(slump),
            "status": status_conc
        }, "concretagem")
        if ok:
            st.success(f"✅ Caminhão NF {nf} ({vol_m3} m³) registrado!")

# ==========================================
# ABA 4: RNC (CONTROLE DE QUALIDADE)
# ==========================================
elif pagina == "📌 RNC (Qualidade)":
    st.subheader("Registro de Não Conformidade (RNC)")
    ci1, ci2 = st.columns(2)
    with ci1:
        local_issue = st.text_input("Local da Não Conformidade (Ex: Pilar P14 - Térreo)")
        disc_issue = st.selectbox("Disciplina", (
            "Estrutura", "Alvenaria", "Monocapa / Fachada", "Instalações",
            "Drywall", "Carpintaria", "Contrapiso", "Hidraulica", "Elétrica", "Segurança do Trabalho"
        ))
    with ci2:
        resp_issue = st.selectbox("Responsável pela Correção", ("Mestre de Obras", "Cerqueira", "Saint-Gobain", "Equipe Minerva"))
        prazo_issue = st.date_input("Prazo Limite para Correção")

    desc_issue = st.text_area("Descrição detalhada do problema")

    if st.button("Abrir RNC de Qualidade"):
        ok = salvar_dados({
            "data_abertura": datetime.today().strftime("%d/%m/%Y"),
            "local": local_issue,
            "disciplina": disc_issue,
            "descricao": desc_issue,
            "responsavel": resp_issue,
            "prazo": prazo_issue.strftime("%d/%m/%Y"),
            "status": "Aberto"
        }, "issues")
        if ok:
            st.warning(f"📌 RNC aberta e atribuída para: {resp_issue}")

# ==========================================
# ABA 5:COORDENADOR GERAL(VISUALIZAÇÃO)
# ==========================================
elif pagina == "📊 Coordenador Geral":
    st.subheader("📊 Visão Gerencial em Tempo Real")
    st.info("Dados sincronizados na nuvem. Dê dois cliques em qualquer célula para editar e clique em Salvar.")

    tab_v1, tab_v2, tab_v3, tab_v4 = st.tabs(("Histórico RDO", "Mapa de Equipes", "Concretagem", "RNCs Abertas"))

    def exibir_tabela_editavel(nome_tabela, chave_unica):
        df_atual = carregar_dados(nome_tabela)
        if not df_atual.empty:
            col_data = "data" if "data" in df_atual.columns else ("data_abertura" if "data_abertura" in df_atual.columns else None)

            if col_data:
                df_atual["_dt_sort"] = pd.to_datetime(df_atual[col_data], format="%d/%m/%Y", errors="coerce")
                df_atual = df_atual.sort_values(by=["_dt_sort", "id"], ascending=[False, False]).drop(columns=["_dt_sort"])
                datas_unicas = df_atual[col_data].dropna().unique()

                for data_dia in datas_unicas:
                    df_dia = df_atual[df_atual[col_data] == data_dia].reset_index(drop=True)
                    df_dia.insert(0, "Nº", range(1, len(df_dia) + 1))

                    with st.expander(f"📅 {data_dia} ({len(df_dia)} registro(s))", expanded=False):
                        chave_dia = f"{chave_unica}{str(data_dia).replace('/', '')}"
                        df_editado = st.data_editor(
                            df_dia,
                            use_container_width=True,
                            disabled=("Nº", "id"),
                            hide_index=True,
                            column_config={"id": None},
                            key=chave_dia
                        )
                        if st.button(f"💾 Salvar alterações ({data_dia})", key=f"btn_{chave_dia}"):
                            df_limpo = df_editado.fillna("")
                            for _, row in df_limpo.iterrows():
                                dados_linha = {k: v for k, v in row.items() if k not in ("Nº", "id")}
                                supabase.table(nome_tabela).update(dados_linha).eq("id", int(row["id"])).execute()
                            st.success(f"Alterações do dia {data_dia} salvas na nuvem!")
                            st.rerun()
            else:
                df_atual = df_atual.reset_index(drop=True)
                df_atual.insert(0, "Nº", range(1, len(df_atual) + 1))
                df_editado = st.data_editor(
                    df_atual,
                    use_container_width=True,
                    disabled=("Nº", "id"),
                    hide_index=True,
                    column_config={"id": None},
                    key=chave_unica
                )
                if st.button(f"💾 Salvar alterações em {nome_tabela}", key=f"btn_{chave_unica}"):
                    df_limpo = df_editado.fillna("")
                    for _, row in df_limpo.iterrows():
                        dados_linha = {k: v for k, v in row.items() if k not in ("Nº", "id")}
                        supabase.table(nome_tabela).update(dados_linha).eq("id", int(row["id"])).execute()
                    st.success("Alterações salvas na nuvem!")
                    st.rerun()
        else:
            st.info("Nenhum registro cadastrado nesta aba ainda.")
    with tab_v1:
        exibir_tabela_editavel("rdo_diario", "edit_rdo")
    with tab_v2:
        exibir_tabela_editavel("alocacao_equipes", "edit_equipes")
    with tab_v3:
        df_c = carregar_dados("concretagem")
        if not df_c.empty and "volume_m3" in df_c.columns:
            st.metric("Volume Total Concretado (m³)", f"{pd.to_numeric(df_c['volume_m3'], errors='coerce').sum():.2f} m³")
        exibir_tabela_editavel("concretagem", "edit_concreto")
    with tab_v4:
        exibir_tabela_editavel("issues", "edit_issues")

    # --- BLOCO DE EXCLUSÃO ---
    st.divider()
    st.subheader("Excluir Registro")
    aba_escolhida = st.selectbox(
        "Escolha a categoria:",
        ("rdo_diario", "alocacao_equipes", "concretagem", "issues")
    )
    df_exclusao = carregar_dados(aba_escolhida)
    if not df_exclusao.empty:
        df_exclusao = df_exclusao.reset_index(drop=True)
        mapa_ids = {}
        opcoes = list()
        for idx, row in df_exclusao.iterrows():
            num_visual = idx + 1
            valores = list(row.drop("id", errors="ignore").values)
            it = iter(valores)
            col1_txt = next(it, "")
            col2_txt = next(it, "")
            rotulo = f"Nº {num_visual} | {col1_txt} - {col2_txt}"
            opcoes.append(rotulo)
            mapa_ids[rotulo] = int(row["id"])

        selecionado = st.selectbox("Selecione o registro para apagar:", opcoes)
        if st.button("Excluir Registro Selecionado", type="primary"):
            id_real = mapa_ids[selecionado]
            supabase.table(aba_escolhida).delete().eq("id", id_real).execute()
            st.success("Registro excluído da nuvem!")
            st.rerun()
    else:
        st.info("Nenhum registro cadastrado nesta categoria.")

    # --- BOTÃO PARA BAIXAR PLANILHA EXCEL COMPLETA ---
    st.divider()
    output_excel = io.BytesIO()
    with pd.ExcelWriter(output_excel, engine="openpyxl") as writer:
        tem_dados = False
        tabelas = {
            "RDO_Diario": "rdo_diario",
            "Equipes": "alocacao_equipes",
            "Concretagem": "concretagem",
            "RNC_Qualidade": "issues"
        }
        for aba_excel, nome_tab in tabelas.items():
            df_exp = carregar_dados(nome_tab)
            if not df_exp.empty:
                df_exp = df_exp.drop(columns="id", errors="ignore").reset_index(drop=True)
                df_exp.insert(0, "Nº", range(1, len(df_exp) + 1))
                df_exp.to_excel(writer, sheet_name=aba_excel, index=False)
                tem_dados = True

        if not tem_dados:
            pd.DataFrame({"Aviso": ("Nenhum dado cadastrado ainda.",)}).to_excel(
                writer, sheet_name="Sem_Dados", index=False
            )

    st.download_button(
        label="📥 Baixar Planilha Excel Completa (.xlsx)",
        data=output_excel.getvalue(),
        file_name=f"RDO_Minerva_{datetime.today().strftime('%Y%m%d')}.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )