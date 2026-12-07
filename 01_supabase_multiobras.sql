-- =====================================================================
--  RDO DIGITAL / GESTÃO DE CAMPO  ->  SaaS MULTIOBRAS  (v2)
--  Supabase > SQL Editor > New query > colar tudo > Run
--
--  • Idempotente: pode rodar mais de uma vez.
--  • Não apaga nem renomeia nenhuma coluna existente.
--  • Todos os registros que já existem são vinculados à obra
--    "Jardins de Nazaré".
--  • Compatível com o script anterior (v1), caso ele já tenha sido rodado.
--
--  FAÇA UM BACKUP ANTES (Database > Backups, ou exporte as tabelas em CSV).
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
    add column if not exists foto_capa_url           text,      -- URL http(s) ou caminho no Storage
    add column if not exists ativa                   boolean not null default true,
    add column if not exists created_at              timestamptz not null default now();

-- compatibilidade com a v1 (colunas codigo/nome eram obrigatórias)
do $$
begin
    if exists (select 1 from information_schema.columns
               where table_schema = 'public' and table_name = 'obras' and column_name = 'codigo') then
        alter table public.obras alter column codigo drop not null;
    end if;
    if exists (select 1 from information_schema.columns
               where table_schema = 'public' and table_name = 'obras' and column_name = 'nome') then
        alter table public.obras alter column nome drop not null;
        update public.obras set nome_obra = coalesce(nome_obra, nome);
    end if;
end $$;

-- a obra que já usa o sistema hoje
do $$
begin
    -- se a v1 criou a "Obra Piloto", ela vira Jardins de Nazaré
    if exists (select 1 from information_schema.columns
               where table_schema = 'public' and table_name = 'obras' and column_name = 'codigo') then
        update public.obras
           set nome_obra = 'Jardins de Nazaré'
         where codigo = 'OBR-001'
           and coalesce(nome_obra, '') in ('', 'Obra Piloto');
    end if;

    if not exists (select 1 from public.obras where nome_obra = 'Jardins de Nazaré') then
        insert into public.obras (nome_obra, construtora, engenheiro_responsavel)
        values ('Jardins de Nazaré', 'Sua Construtora', 'Eng. Responsável');
    end if;
end $$;

alter table public.obras alter column nome_obra set not null;
create unique index if not exists obras_nome_obra_unico on public.obras (lower(nome_obra));


-- =====================================================================
-- 2. USUÁRIOS (senha em hash bcrypt)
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

-- compatibilidade com a v1 (login era obrigatório)
do $$
begin
    if exists (select 1 from information_schema.columns
               where table_schema = 'public' and table_name = 'usuarios' and column_name = 'login') then
        alter table public.usuarios alter column login drop not null;
    end if;
end $$;

alter table public.usuarios alter column nome       set not null;
alter table public.usuarios alter column senha_hash set not null;
alter table public.usuarios alter column perfil     set not null;

do $$
begin
    if not exists (select 1 from pg_constraint where conname = 'usuarios_perfil_valido') then
        alter table public.usuarios
            add constraint usuarios_perfil_valido
            check (perfil in ('estagiario', 'coordenador'));
    end if;
    if not exists (select 1 from pg_constraint where conname = 'usuarios_estagiario_com_obra') then
        alter table public.usuarios
            add constraint usuarios_estagiario_com_obra
            check (perfil = 'coordenador' or obra_id is not null);
    end if;
end $$;

-- e-mail é o login (único, sem diferenciar maiúsculas)
create unique index if not exists usuarios_email_unico on public.usuarios (lower(email));
create index if not exists usuarios_obra_idx on public.usuarios (obra_id);


-- =====================================================================
-- 3. TABELAS OPERACIONAIS  (mantém as suas; só adiciona o que falta)
-- =====================================================================

-- 3.1 RDO DIÁRIO ------------------------------------------------------
create table if not exists public.rdo_diario (
    id          bigint generated always as identity primary key,
    created_at  timestamptz not null default now()
);

alter table public.rdo_diario
    add column if not exists obra_id             uuid references public.obras(id) on delete restrict,
    add column if not exists data                date,
    add column if not exists clima_manha         text,
    add column if not exists clima_tarde         text,
    add column if not exists condicao_trabalho   text,
    add column if not exists atividades          text,       -- texto corrido (compatibilidade)
    add column if not exists atividades_frentes  jsonb,      -- [{"frente": "...", "descricao": "..."}]
    add column if not exists observacoes         text,
    add column if not exists obs_efetivo         text,       -- NOVO
    add column if not exists elaborado_por       text,       -- NOVO
    add column if not exists usuario_id          uuid references public.usuarios(id) on delete set null,
    add column if not exists enviado_em          timestamptz default now(),
    add column if not exists created_at          timestamptz default now();

-- 3.2 ALOCAÇÃO DE EQUIPES ---------------------------------------------
create table if not exists public.alocacao_equipes (
    id          bigint generated always as identity primary key,
    created_at  timestamptz not null default now()
);

alter table public.alocacao_equipes
    add column if not exists obra_id     uuid references public.obras(id) on delete restrict,
    add column if not exists data        date,
    add column if not exists empresa     text,
    add column if not exists vinculo     text,               -- NOVO: ADM | Empreiteira | Diária
    add column if not exists funcao      text,
    add column if not exists frente      text,
    add column if not exists quantidade  integer,
    add column if not exists usuario_id  uuid references public.usuarios(id) on delete set null,
    add column if not exists created_at  timestamptz default now();

do $$
begin
    if not exists (select 1 from pg_constraint where conname = 'alocacao_vinculo_valido') then
        -- NOT VALID: vale para os novos lançamentos, não trava os antigos
        alter table public.alocacao_equipes
            add constraint alocacao_vinculo_valido
            check (vinculo is null or vinculo in ('ADM', 'Empreiteira', 'Diária')) not valid;
    end if;
end $$;

-- 3.3 CONCRETAGEM -----------------------------------------------------
create table if not exists public.concretagem (
    id          bigint generated always as identity primary key,
    created_at  timestamptz not null default now()
);

alter table public.concretagem
    add column if not exists obra_id       uuid references public.obras(id) on delete restrict,
    add column if not exists data          date,
    add column if not exists elemento      text,
    add column if not exists fck_mpa       numeric(5,1),
    add column if not exists volume_m3     numeric(10,2),
    add column if not exists fornecedor    text,
    add column if not exists nota_fiscal   text,
    add column if not exists slump_cm      numeric(5,1),
    add column if not exists cps_moldados  integer,
    add column if not exists observacoes   text,
    add column if not exists usuario_id    uuid references public.usuarios(id) on delete set null,
    add column if not exists created_at    timestamptz default now();

-- 3.4 ISSUES / RNCs ---------------------------------------------------
create table if not exists public.issues (
    id          bigint generated always as identity primary key,
    created_at  timestamptz not null default now()
);

alter table public.issues
    add column if not exists obra_id       uuid references public.obras(id) on delete restrict,
    add column if not exists data          date,
    add column if not exists titulo        text,
    add column if not exists descricao     text,
    add column if not exists categoria     text,
    add column if not exists prioridade    text default 'Média',
    add column if not exists status        text default 'Aberta',
    add column if not exists responsavel   text,
    add column if not exists prazo         date,
    add column if not exists resolvido_em  timestamptz,
    add column if not exists usuario_id    uuid references public.usuarios(id) on delete set null,
    add column if not exists created_at    timestamptz default now();


-- =====================================================================
-- 4. VINCULA OS DADOS EXISTENTES À JARDINS DE NAZARÉ + obra_id OBRIGATÓRIO
-- =====================================================================
do $$
declare
    v_obra uuid;
    t      text;
begin
    select id into v_obra from public.obras where nome_obra = 'Jardins de Nazaré' limit 1;

    foreach t in array array['rdo_diario', 'alocacao_equipes', 'concretagem', 'issues'] loop
        execute format('update public.%I set obra_id = $1 where obra_id is null', t) using v_obra;
        execute format('alter table public.%I alter column obra_id set not null', t);
        execute format('create index if not exists %I on public.%I (obra_id, data)',
                       t || '_obra_data_idx', t);
    end loop;
end $$;

-- um RDO por obra por dia (só cria se não houver duplicados antigos)
do $$
begin
    if not exists (select 1 from pg_constraint where conname = 'rdo_diario_obra_data_unico') then
        if exists (select 1 from public.rdo_diario
                   group by obra_id, data having count(*) > 1) then
            raise notice 'ATENÇÃO: existem RDOs duplicados na mesma data. '
                         'A trava "1 RDO por dia" não foi criada; o app continua funcionando.';
        else
            alter table public.rdo_diario
                add constraint rdo_diario_obra_data_unico unique (obra_id, data);
        end if;
    end if;
end $$;


-- =====================================================================
-- 5. FOTOS — tabela de metadados + bucket privado "fotos-rdo"
--    Caminho no Storage:  <obra_id>/<AAAA-MM-DD>/<uuid>.jpg
--    Capas das obras:     capas/<obra_id>.jpg
-- =====================================================================
create table if not exists public.rdo_fotos (
    id            uuid primary key default gen_random_uuid(),
    obra_id       uuid not null references public.obras(id) on delete restrict,
    data          date not null,
    storage_path  text not null unique,
    legenda       text,
    largura_px    integer,
    altura_px     integer,
    tamanho_bytes integer,
    usuario_id    uuid references public.usuarios(id) on delete set null,
    created_at    timestamptz not null default now()
);

create index if not exists rdo_fotos_obra_data_idx on public.rdo_fotos (obra_id, data);

insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values ('fotos-rdo', 'fotos-rdo', false, 10485760, array['image/jpeg', 'image/png', 'image/webp'])
on conflict (id) do update
    set public = excluded.public,
        file_size_limit = excluded.file_size_limit,
        allowed_mime_types = excluded.allowed_mime_types;


-- =====================================================================
-- 6. SEGURANÇA
--    O Streamlit roda no servidor com a chave SERVICE_ROLE (ignora RLS).
--    RLS ligado e sem políticas = a chave pública (anon) não lê nada.
--    O filtro "estagiário só vê a obra dele" é aplicado pelo app.
-- =====================================================================
alter table public.obras             enable row level security;
alter table public.usuarios          enable row level security;
alter table public.rdo_diario        enable row level security;
alter table public.alocacao_equipes  enable row level security;
alter table public.concretagem       enable row level security;
alter table public.issues            enable row level security;
alter table public.rdo_fotos         enable row level security;

revoke all on public.usuarios from anon, authenticated;


-- =====================================================================
-- 7. FUNÇÃO PARA CRIAR USUÁRIO PELO SQL (bcrypt via pgcrypto)
--    O dia a dia é pela aba Administração do app; isto é para o
--    primeiro acesso ou emergências.
-- =====================================================================
drop function if exists public.criar_usuario(text, text, text, text, text);

create function public.criar_usuario(
    p_nome       text,
    p_email      text,
    p_senha      text,
    p_perfil     text,
    p_nome_obra  text default null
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
            extensions.crypt(p_senha, extensions.gen_salt('bf', 12)),
            p_perfil, v_obra)
    returning id into v_id;

    return v_id;
end $$;

revoke all on function public.criar_usuario(text, text, text, text, text)
    from public, anon, authenticated;


-- =====================================================================
-- 8. COORDENADOR INICIAL  (primeiro acesso)
--    E-mail: coordenador@rdo.app   Senha: Trocar@123
--    >>> troque a senha no primeiro login (menu lateral) <<<
-- =====================================================================
do $$
begin
    if not exists (select 1 from public.usuarios where lower(email) = 'coordenador@rdo.app') then
        perform public.criar_usuario('Coordenador Geral', 'coordenador@rdo.app',
                                     'Trocar@123', 'coordenador', null);
    end if;
end $$;

-- Exemplo: estagiário da Jardins de Nazaré (descomente e ajuste)
-- select public.criar_usuario('Nome do Estagiário', 'estagiario@construtora.com.br',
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
