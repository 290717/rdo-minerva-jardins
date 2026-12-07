-- =====================================================================
--  RDO DIGITAL / GESTÃO DE CAMPO  ->  SaaS MULTIOBRAS
--  Script feito sobre o banco ATUAL da obra Jardins de Nazaré
--  (datas em texto dd/mm/aaaa, RNC com data_abertura etc.)
--
--  Supabase > SQL Editor > New query > colar tudo > Run
--
--  • Idempotente: pode rodar mais de uma vez.
--  • Não apaga nem renomeia nenhuma coluna ou tabela.
--  • Vincula TODOS os registros existentes à obra "Jardins de Nazaré".
--  • Copia os registros da tabela "equipes" para "alocacao_equipes"
--    (o app antigo gravava numa e o painel lia da outra).
--
--  ANTES: faça backup (Database > Backups, ou exporte cada tabela em CSV).
--  DEPOIS: troque a chave nos Secrets do Streamlit pela service_role
--          e publique o app.py novo (ver final deste arquivo).
-- =====================================================================

create extension if not exists pgcrypto with schema extensions;


-- =====================================================================
-- 1. OBRAS
-- =====================================================================
create table if not exists public.obras (
    id          uuid primary key default gen_random_uuid(),
    created_at  timestamptz not null default now()
);

alter table public.obras
    add column if not exists nome_obra               text,
    add column if not exists construtora             text,
    add column if not exists engenheiro_responsavel  text,
    add column if not exists foto_capa_url           text,   -- URL http, arquivo do repositório ou caminho no Storage
    add column if not exists ativa                   boolean not null default true,
    add column if not exists created_at              timestamptz not null default now();

-- compatibilidade com scripts anteriores (se tiverem sido rodados)
do $$
begin
    if exists (select 1 from information_schema.columns
               where table_schema='public' and table_name='obras' and column_name='codigo') then
        alter table public.obras alter column codigo drop not null;
    end if;
    if exists (select 1 from information_schema.columns
               where table_schema='public' and table_name='obras' and column_name='nome') then
        alter table public.obras alter column nome drop not null;
        update public.obras set nome_obra = coalesce(nome_obra, nome) where nome_obra is null;
        update public.obras set nome_obra = 'Jardins de Nazaré' where nome_obra = 'Obra Piloto';
    end if;
end $$;

insert into public.obras (nome_obra, construtora, engenheiro_responsavel, foto_capa_url, ativa)
select 'Jardins de Nazaré', 'Construtora Minerva', 'A definir', 'predio Nazaré.jpg', true
where not exists (select 1 from public.obras where nome_obra = 'Jardins de Nazaré');

alter table public.obras alter column nome_obra set not null;
create unique index if not exists obras_nome_obra_unico on public.obras (lower(nome_obra));


-- =====================================================================
-- 2. USUÁRIOS  (senha em hash bcrypt; login pelo e-mail)
-- =====================================================================
create table if not exists public.usuarios (
    id          uuid primary key default gen_random_uuid(),
    created_at  timestamptz not null default now()
);

alter table public.usuarios
    add column if not exists nome          text,
    add column if not exists email         text,
    add column if not exists senha_hash    text,
    add column if not exists perfil        text,
    add column if not exists obra_id       uuid references public.obras(id) on delete restrict,
    add column if not exists ativo         boolean not null default true,
    add column if not exists ultimo_login  timestamptz;

do $$
begin
    if exists (select 1 from information_schema.columns
               where table_schema='public' and table_name='usuarios' and column_name='login') then
        alter table public.usuarios alter column login drop not null;
    end if;
    if not exists (select 1 from pg_constraint where conname = 'usuarios_perfil_valido') then
        alter table public.usuarios add constraint usuarios_perfil_valido
            check (perfil in ('estagiario', 'coordenador'));
    end if;
    if not exists (select 1 from pg_constraint where conname = 'usuarios_estagiario_com_obra') then
        alter table public.usuarios add constraint usuarios_estagiario_com_obra
            check (perfil = 'coordenador' or obra_id is not null);
    end if;
end $$;

alter table public.usuarios alter column nome       set not null;
alter table public.usuarios alter column senha_hash set not null;
alter table public.usuarios alter column perfil     set not null;

create unique index if not exists usuarios_email_unico on public.usuarios (lower(email));
create index if not exists usuarios_obra_idx on public.usuarios (obra_id);


-- =====================================================================
-- 3. SUAS TABELAS — só ADICIONA o que falta (datas continuam texto dd/mm/aaaa)
-- =====================================================================

-- 3.1 RDO DIÁRIO  (já tem: data, clima_manha, clima_tarde, condicao,
--                  horas_paradas, terceiros, obs_visitas, atividades)
create table if not exists public.rdo_diario (
    id bigint generated by default as identity primary key
);

alter table public.rdo_diario
    add column if not exists data                text,
    add column if not exists clima_manha         text,
    add column if not exists clima_tarde         text,
    add column if not exists condicao            text,
    add column if not exists horas_paradas       numeric,
    add column if not exists terceiros           text,
    add column if not exists obs_visitas         text,
    add column if not exists atividades          text,
    add column if not exists obra_id             uuid references public.obras(id) on delete restrict,
    add column if not exists obs_efetivo         text,      -- NOVO
    add column if not exists elaborado_por       text,      -- NOVO
    add column if not exists atividades_frentes  jsonb,     -- NOVO: [{"frente": "...", "descricao": "..."}]
    add column if not exists enviado_em          timestamptz,
    add column if not exists usuario_id          uuid references public.usuarios(id) on delete set null;

-- 3.2 ALOCAÇÃO DE EQUIPES
create table if not exists public.alocacao_equipes (
    id bigint generated by default as identity primary key
);

alter table public.alocacao_equipes
    add column if not exists data         text,
    add column if not exists colaborador  text,
    add column if not exists empresa      text,
    add column if not exists pavimento    text,
    add column if not exists unidade      text,
    add column if not exists servico      text,
    add column if not exists quantidade   integer,
    add column if not exists obra_id      uuid references public.obras(id) on delete restrict,
    add column if not exists vinculo      text,              -- NOVO: ADM | Empreiteira | Diária
    add column if not exists funcao       text,              -- NOVO: Pedreiro, Carpinteiro...
    add column if not exists usuario_id   uuid references public.usuarios(id) on delete set null,
    add column if not exists origem_equipes_id bigint;       -- controle da cópia abaixo

do $$
begin
    if not exists (select 1 from pg_constraint where conname = 'alocacao_vinculo_valido') then
        alter table public.alocacao_equipes add constraint alocacao_vinculo_valido
            check (vinculo is null or vinculo in ('ADM', 'Empreiteira', 'Diária')) not valid;
    end if;
end $$;

-- 3.2.1 copia o que o app antigo gravou na tabela "equipes" (sem duplicar)
do $$
begin
    if exists (select 1 from information_schema.tables
               where table_schema='public' and table_name='equipes') then
        execute $q$
            insert into public.alocacao_equipes
                   (data, colaborador, empresa, pavimento, unidade, servico, quantidade,
                    origem_equipes_id)
            select e.data, e.colaborador, e.empresa, e.pavimento, e.unidade, e.servico,
                   e.quantidade, e.id
              from public.equipes e
             where not exists (select 1 from public.alocacao_equipes a
                                where a.origem_equipes_id = e.id)
        $q$;
        raise notice 'Registros da tabela "equipes" copiados para "alocacao_equipes". '
                     'A tabela "equipes" foi mantida intacta.';
    end if;
exception when others then
    raise notice 'Não foi possível copiar a tabela "equipes" (%). O restante do script segue normalmente.',
                 sqlerrm;
end $$;

-- 3.3 CONCRETAGEM (já tem: data, elemento, concreteira, fck, volume, slump, observacoes)
create table if not exists public.concretagem (
    id bigint generated by default as identity primary key
);

alter table public.concretagem
    add column if not exists data         text,
    add column if not exists elemento     text,
    add column if not exists concreteira  text,
    add column if not exists fck          text,
    add column if not exists volume       numeric,
    add column if not exists slump        text,
    add column if not exists observacoes  text,
    add column if not exists obra_id      uuid references public.obras(id) on delete restrict,
    add column if not exists usuario_id   uuid references public.usuarios(id) on delete set null;

-- 3.4 ISSUES / RNC (já tem: data_abertura, local, disciplina, status, descricao)
create table if not exists public.issues (
    id bigint generated by default as identity primary key
);

alter table public.issues
    add column if not exists data_abertura  text,
    add column if not exists local          text,
    add column if not exists disciplina     text,
    add column if not exists status         text,
    add column if not exists descricao      text,
    add column if not exists obra_id        uuid references public.obras(id) on delete restrict,
    add column if not exists usuario_id     uuid references public.usuarios(id) on delete set null;


-- =====================================================================
-- 4. TUDO QUE JÁ EXISTE -> JARDINS DE NAZARÉ, e obra_id passa a ser obrigatório
-- =====================================================================
do $$
declare
    v_obra uuid;
    t      text;
    col    text;
begin
    select id into v_obra from public.obras where nome_obra = 'Jardins de Nazaré' limit 1;

    foreach t in array array['rdo_diario', 'alocacao_equipes', 'concretagem', 'issues'] loop
        execute format('update public.%I set obra_id = $1 where obra_id is null', t) using v_obra;
        execute format('alter table public.%I alter column obra_id set not null', t);
        col := case when t = 'issues' then 'data_abertura' else 'data' end;
        execute format('create index if not exists %I on public.%I (obra_id, %I)',
                       t || '_obra_data_idx', t, col);
    end loop;
end $$;


-- =====================================================================
-- 5. FOTOS — metadados + bucket privado "fotos-rdo"
--    Arquivo no Storage:  <obra_id>/<aaaa-mm-dd>/<uuid>.jpg
--    Capas das obras:     capas/<obra_id>.jpg
-- =====================================================================
create table if not exists public.rdo_fotos (
    id            uuid primary key default gen_random_uuid(),
    obra_id       uuid not null references public.obras(id) on delete restrict,
    data          text not null,                  -- dd/mm/aaaa (mesmo padrão do RDO)
    storage_path  text not null unique,
    legenda       text,
    largura_px    integer,
    altura_px     integer,
    tamanho_bytes integer,
    usuario_id    uuid references public.usuarios(id) on delete set null,
    created_at    timestamptz not null default now()
);

-- se um script anterior criou rdo_fotos.data como DATE, converte para dd/mm/aaaa
do $$
begin
    if exists (select 1 from information_schema.columns
               where table_schema='public' and table_name='rdo_fotos'
                 and column_name='data' and data_type='date') then
        alter table public.rdo_fotos
            alter column data type text using to_char(data, 'DD/MM/YYYY');
    end if;
end $$;

create index if not exists rdo_fotos_obra_data_idx on public.rdo_fotos (obra_id, data);

insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values ('fotos-rdo', 'fotos-rdo', false, 10485760, array['image/jpeg', 'image/png', 'image/webp'])
on conflict (id) do update
    set public = excluded.public,
        file_size_limit = excluded.file_size_limit,
        allowed_mime_types = excluded.allowed_mime_types;


-- =====================================================================
-- 6. SEGURANÇA
--    O app roda no servidor do Streamlit com a chave SERVICE_ROLE,
--    que ignora o RLS. Com RLS ligado e sem políticas, a chave pública
--    (anon) deixa de ler qualquer coisa — inclusive os hashes de senha.
--    O filtro "estagiário só vê a obra dele" é aplicado pelo app.
-- =====================================================================
alter table public.obras             enable row level security;
alter table public.usuarios          enable row level security;
alter table public.rdo_diario        enable row level security;
alter table public.alocacao_equipes  enable row level security;
alter table public.concretagem       enable row level security;
alter table public.issues            enable row level security;
alter table public.rdo_fotos         enable row level security;

do $$
begin
    if exists (select 1 from information_schema.tables
               where table_schema='public' and table_name='equipes') then
        alter table public.equipes enable row level security;
    end if;
end $$;

revoke all on public.usuarios from anon, authenticated;


-- =====================================================================
-- 7. FUNÇÃO PARA CRIAR USUÁRIO PELO SQL (bcrypt via pgcrypto)
-- =====================================================================
drop function if exists public.criar_usuario(text, text, text, text, text);

create function public.criar_usuario(
    p_nome text, p_email text, p_senha text, p_perfil text, p_nome_obra text default null
) returns uuid
language plpgsql
security definer
set search_path = public, extensions
as $$
declare
    v_obra uuid;
    v_id   uuid;
begin
    if p_nome_obra is not null then
        select id into v_obra from public.obras where lower(nome_obra) = lower(p_nome_obra);
        if v_obra is null then
            raise exception 'Obra "%" não encontrada', p_nome_obra;
        end if;
    end if;

    insert into public.usuarios (nome, email, senha_hash, perfil, obra_id)
    values (p_nome, lower(trim(p_email)),
            extensions.crypt(p_senha, extensions.gen_salt('bf', 12)), p_perfil, v_obra)
    returning id into v_id;
    return v_id;
end $$;

revoke all on function public.criar_usuario(text, text, text, text, text)
    from public, anon, authenticated;


-- =====================================================================
-- 8. COORDENADOR INICIAL
--    E-mail: coordenador@rdo.app    Senha: Trocar@123
--    >>> troque a senha no primeiro acesso (menu lateral) <<<
-- =====================================================================
do $$
begin
    if not exists (select 1 from public.usuarios where lower(email) = 'coordenador@rdo.app') then
        perform public.criar_usuario('Coordenador Geral', 'coordenador@rdo.app',
                                     'Trocar@123', 'coordenador', null);
    end if;
end $$;

-- Exemplo de estagiário da Jardins de Nazaré (descomente e ajuste):
-- select public.criar_usuario('Nome do Estagiário', 'estagiario@minerva.com.br',
--                             'Trocar@123', 'estagiario', 'Jardins de Nazaré');


-- =====================================================================
-- CONFERÊNCIA
-- =====================================================================
select o.nome_obra,
       (select count(*) from public.rdo_diario       r where r.obra_id = o.id) as rdos,
       (select count(*) from public.alocacao_equipes a where a.obra_id = o.id) as equipes,
       (select count(*) from public.concretagem      c where c.obra_id = o.id) as concretagens,
       (select count(*) from public.issues           i where i.obra_id = o.id) as rncs
  from public.obras o
 order by o.nome_obra;

-- =====================================================================
-- PASSO SEGUINTE (fora do SQL):
--   Streamlit Cloud > seu app > Settings > Secrets:
--     SUPABASE_URL = "https://xxxx.supabase.co"
--     SUPABASE_KEY = "<chave service_role>"   (Project Settings > API)
--   Depois publique o app.py novo. Até lá o app antigo (chave anon)
--   deixa de acessar o banco, então faça os dois passos em sequência.
-- =====================================================================
