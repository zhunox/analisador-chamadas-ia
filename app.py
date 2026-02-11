import streamlit as st
import pandas as pd
import json
import plotly.express as px
import io

# Configuração da Página
st.set_page_config(page_title="Analisador de Chamadas IA", layout="wide")

st.title("🤖 Analisador de Motivos de Recusa - IA Voice")
st.markdown("""
Arraste o seu CSV do Supabase aqui. O sistema vai extrair o JSON, categorizar os motivos 
(incluindo a limpeza de erros de transcrição como 'Bacon/Psicólogo') e gerar gráficos.
""")

# --- FUNÇÕES DE LÓGICA (O CÉREBRO DO SISTEMA) ---

def extrair_json(val):
    """Tenta extrair o denied_reason do JSON ou retorna o próprio texto se não for JSON"""
    try:
        if pd.isna(val): return None
        # Se já for dicionário (alguns csvs carregam assim)
        if isinstance(val, dict): return val.get('denied_reason')
        # Se for string json
        data = json.loads(val)
        return data.get('denied_reason')
    except:
        return None

def categorizar_motivo(reason):
    """Aplica as regras de negócio e limpeza de ruído"""
    if not reason or pd.isna(reason):
        return "Sem Motivo (Vazio)"
    
    r = str(reason).lower()
    
    # --- GRUPO 1: RUÍDO / FALHA TÉCNICA ---
    if any(x in r for x in ['bacon', 'psicólogo', 'psicologo', 'please call back', 'silêncio', 'silencio', 'não houve resposta', 'timed-out', 'mudo']):
        return 'Ruído: Silêncio/Timeout (IA)'
    if any(x in r for x in ['caixa postal', 'voicemail', 'fora de área', 'indisponível', 'não atendeu', 'grave seu recado']):
        return 'Ruído: Caixa Postal/Indisponível'
    if any(x in r for x in ['encerrou', 'desligou', 'abruptamente', 'imediatamente', 'sem dar justificativa', 'na cara', 'sem resposta', 'sem explicação']):
        return 'Ruído: Encerramento Imediato'
    if any(x in r for x in ['confusão', 'não entendeu', 'ininteligível', 'unrelated']):
        return 'Ruído: Confusão/Ininteligível'

    # --- GRUPO 2: ERRO DE PESSOA ---
    if any(x in r for x in ['ninguém com esse nome', 'não conhece', 'número errado', 'engano', 'desconhece', 'não mora aqui', 'não é o', 'quem é esse']):
        return 'Erro: Nome Errado / Não Conhece'

    # --- GRUPO 3: INDISPONIBILIDADE (Mas atendeu) ---
    if any(x in r for x in ['terceiro', 'recado', 'não é o titular', 'esposa', 'marido', 'mãe', 'pai', 'filho', 'não se encontra', 'repassar', 'entregar']):
        return 'Contato: Terceiros / Titular Ausente'
    if any(x in r for x in ['trabalhando', 'ocupado', 'dirigindo', 'reunião', 'agora não', 'ligar depois', 'sem tempo']):
        return 'Contato: Ocupado / Ligar Depois'

    # --- GRUPO 4: OBJEÇÕES REAIS (NEGÓCIO) ---
    if 'carro' in r:
        return 'Já Comprou: Optou por Carro'
    if 'honda' in r and ('já comprou' in r or 'já adquiriu' in r or 'já pegou' in r or 'já tirei' in r):
        return 'Já Comprou: Moto Honda'
    if ('outra marca' in r or 'yamada' in r or 'particular' in r or 'concorrente' in r) and ('já comprou' in r):
        return 'Já Comprou: Concorrente/Outra'
    if any(x in r for x in ['já comprou', 'já adquiriu', 'já possui', 'já tem', 'comprou a moto', 'já tirei', 'já fiz']):
        return 'Já Comprou: Genérico'
        
    if any(x in r for x in ['dinheiro', 'financeir', 'quebrado', 'sem condições', 'desempregado', 'crise', 'grana', 'pagar']):
        return 'Financeiro: Sem Dinheiro/Momento'
    if any(x in r for x in ['caro', 'juros', 'valor', 'preço', 'alta']):
        return 'Financeiro: Preço/Custo'
        
    if any(x in r for x in ['consórcio', 'demora', 'burocracia', 'contemplação', 'lance', 'sorteio', 'financiamento']):
        return 'Produto: Não gosta de Consórcio/Demora'
    if any(x in r for x in ['modelo', 'cilindrada', 'cor', '160']):
        return 'Produto: Modelo Indesejado'
        
    if 'curiosidade' in r or 'só queria saber' in r: return 'Desinteresse: Apenas Curiosidade'
    if 'desistiu' in r or 'mudou de ideia' in r: return 'Desinteresse: Desistiu da Compra'
    if any(x in r for x in ['experiência', 'atendimento anterior', 'mal atendido', 'perdeu tempo']):
        return 'Insatisfação: Experiência Anterior Ruim'
    
    # Recusa Genérica
    if any(x in r for x in ['não tem interesse', 'não quer', 'agradeceu', 'recusou', 'não tenho interesse', 'obrigado', 'não, obrigado']):
        return 'Desinteresse: Genérico (Disse "Não")'

    # Residual
    if len(r) < 30: return 'Ruído: Resposta Curta/Vaga'
    
    return 'Analisar Manualmente (Residual)'

# --- INTERFACE DO USUÁRIO ---

uploaded_file = st.file_uploader("Escolha o arquivo CSV", type=['csv'])

if uploaded_file is not None:
    try:
        df = pd.read_csv(uploaded_file)
        st.success("Arquivo carregado com sucesso!")
        
        # Identificar coluna JSON
        colunas = df.columns.tolist()
        coluna_alvo = st.selectbox("Qual coluna tem o JSON da análise?", colunas, index=colunas.index('output') if 'output' in colunas else 0)
        
        if st.button("Processar Análise"):
            with st.spinner('A inteligência está processando os dados...'):
                # 1. Extração
                df['denied_reason_extract'] = df[coluna_alvo].apply(extrair_json)
                
                # 2. Categorização
                df['Categoria_Final'] = df['denied_reason_extract'].apply(categorizar_motivo)
                
                # 3. Criar grupos macro para gráficos
                df['Tipo_Interacao'] = df['Categoria_Final'].apply(lambda x: 'Ruído / Sem Contato' if 'Ruído' in x else 'Interação Válida')

                # --- DASHBOARD ---
                st.divider()
                
                # Métricas
                total = len(df)
                ruidos = len(df[df['Tipo_Interacao'] == 'Ruído / Sem Contato'])
                uteis = total - ruidos
                
                c1, c2, c3 = st.columns(3)
                c1.metric("Total de Chamadas", total)
                c2.metric("Interações Reais", uteis, delta=f"{round(uteis/total*100, 1)}%")
                c3.metric("Ruído / Sem Contato", ruidos, delta=f"-{round(ruidos/total*100, 1)}%", delta_color="inverse")
                
                st.divider()
                
                # Gráficos
                col_g1, col_g2 = st.columns(2)
                
                # Gráfico 1: Visão Geral (Pareto)
                contagem_geral = df['Categoria_Final'].value_counts().reset_index()
                contagem_geral.columns = ['Motivo', 'Quantidade']
                
                fig1 = px.bar(contagem_geral, x='Quantidade', y='Motivo', orientation='h', 
                              title="Visão Geral de Todos os Resultados", text='Quantidade', height=600)
                fig1.update_layout(yaxis={'categoryorder':'total ascending'})
                col_g1.plotly_chart(fig1, use_container_width=True)
                
                # Gráfico 2: Apenas Objeções Reais (Excluindo Ruído)
                df_real = df[~df['Categoria_Final'].str.contains('Ruído')]
                contagem_real = df_real['Categoria_Final'].value_counts().reset_index()
                contagem_real.columns = ['Motivo', 'Quantidade']
                
                fig2 = px.pie(contagem_real, names='Motivo', values='Quantidade', 
                              title="Distribuição Apenas das Objeções Reais (Sem Ruído)", hole=0.4)
                col_g2.plotly_chart(fig2, use_container_width=True)
                
                # Tabela de Dados
                st.subheader("Dados Detalhados")
                st.dataframe(df[['phone', 'campaign', 'Categoria_Final', 'denied_reason_extract']])
                
                # Botão de Download
                csv_buffer = df.to_csv(index=False).encode('utf-8')
                st.download_button(
                    label="📥 Baixar CSV Processado",
                    data=csv_buffer,
                    file_name="analise_chamadas_ia_processada.csv",
                    mime="text/csv",
                )
                
    except Exception as e:
        st.error(f"Erro ao processar o arquivo: {e}")