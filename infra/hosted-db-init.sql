-- Local proof only: a non-superuser owner, and another app's table in `public` that must survive every load.
CREATE ROLE app_owner LOGIN PASSWORD 'local-only' NOSUPERUSER NOCREATEDB NOCREATEROLE;
GRANT CONNECT, CREATE ON DATABASE demo TO app_owner;
CREATE TABLE public.people (id int PRIMARY KEY, note text);
INSERT INTO public.people VALUES (1, 'another app');
GRANT SELECT ON public.people TO app_owner;
