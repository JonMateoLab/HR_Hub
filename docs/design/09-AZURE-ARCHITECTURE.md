# 09 · Arquitectura Azure (migración de SPP Monitor)

> **Estado: diseño v0 (hito T5). No se ha desplegado nada y este documento no autoriza a hacerlo.**
> El Bicep está en `infra/azure/` (compila con `az bicep build`; ver `infra/azure/README.md` para la secuencia manual).
> Origen: TDS §1, §7, §10, §11; ADR-0001 (stack alineado con BigDealHunter), ADR-0004 (Consulta solo agregados), ADR-0009 (historial por usuario, identidad en un punto). Referencia de arquitectura: BigDealHunter (BDH), `~/Desktop/Song/Solutions/BigDealHunter/platform/infra/azure` y `docs/azure/`.
> Las cifras de coste son **estimaciones** con supuestos explícitos (§11.1), no ofertas.

## 1 · Resumen y decisiones

| # | Decisión | Elegida | Alternativa descartada | Motivo corto |
|---|---|---|---|---|
| D1 | Región | **West Europe** (`westeurope`), sin réplicas ni backups geo-redundantes | North Europe / GRS | Datos Accenture Confidential: una sola región, sin segunda copia (§3.3). BDH usa la misma. |
| D2 | Base de datos | **PostgreSQL Flexible Server 16** | Azure SQL, Cosmos, solo Parquet en Blob | Ya decidido (ADR-0001, K-043); conversaciones y tracking son relacionales con FK y borrado en cascada; módulo de BDH reutilizable (§5, opción B en §5.4). |
| D3 | Identidad | **GitHub SSO** (Easy Auth, Accenture GitHub Enterprise EMU, denegar por defecto; ADR-0030, sustituye a Entra ID) | Entra ID (ADR-0019, sustituida) | Los usuarios son empleados Accenture con identidad corporativa; autorización por grupo en la plataforma; MFA y acceso condicional heredados (§6). |
| D4 | Red | **VNet + private endpoints** para Postgres, Blob, OpenAI y Key Vault; sin acceso público a datos | Firewall por IP (BDH fase 1) | BDH terminó aquí tras reconstruir su entorno ACA; SPP nace así (§2, §3). |
| D5 | Subida de Book1 | **A través de la API** (multipart, 5 MB), nunca navegador → Blob | SAS directo desde el navegador (BDH) | El SAS directo obliga a dejar el Blob con acceso público de red (BDH lo documentó como conflicto abierto). Sin ese camino, el Blob se cierra del todo (§3.2). |
| D6 | Consulta | `ConsultaBackend` con implementación **AzureOpenAI** (tool-calling con las herramientas en proceso), autenticación Entra (sin claves) | `claude -p` en el contenedor | No hay CLI ni sesión interactiva en un contenedor; el contrato "solo agregados" (ADR-0004) se mantiene (§7). |
| D7 | Estructura IaC | **Una plantilla** (`main.bicep`) + módulos espejo de BDH; interruptor `deployCompute` | Cuatro stacks como BDH | BDH pagó el coste de recrear el entorno ACA para entrar en la VNet y de allowlists que se desincronizaban. Solo se conserva la división inevitable (imágenes antes que apps). |
| D8 | Ingesta mensual | **Container Apps Job** (manual por defecto; cron opcional e idempotente) | Worker/Celery/Redis | No hay cola: Consulta es síncrona y la ingesta es un lote mensual. Sin Redis ni Celery respecto a BDH. |
| D9 | Correo de alertas | **Azure Communication Services Email**, solo alertas, "solo enlace" por defecto; solo diseño (ADR-0029, §14) | Microsoft Graph `sendMail`, SMTP relay | El usuario eligió ACS; el contenido del correo, no el transporte, es la decisión de confidencialidad. |

Principio que no cambia: **el LLM nunca calcula cifras y solo recibe agregados** (no negociables 2 y 5). Azure cambia dónde corre cada pieza, no esos contratos.

## 2 · Topología objetivo

```mermaid
flowchart LR
  user["Usuario Accenture<br/>(navegador)"]
  subgraph tenant["Tenant Entra ID (identidades de servicio)"]
    entra["Entra ID<br/>app registration + grupo de acceso"]
  end

  subgraph rg["Resource group rg-spp-env · West Europe"]
    subgraph vnet["VNet 10.52.0.0/16"]
      subgraph acasn["aca-subnet (delegada a Microsoft.App/environments)"]
        fe["Container App frontend<br/>Next.js · ingress externo<br/>Easy Auth (GitHub SSO)"]
        api["Container App API<br/>FastAPI · ingress interno<br/>motor + Diagnóstico + Consulta"]
        ingest["Job ingesta<br/>(Book1 → fact)"]
        migrate["Job migrate<br/>(alembic upgrade head)"]
      end
      subgraph pesn["pe-subnet (private endpoints)"]
        pepg["PE Postgres"]
        peblob["PE Blob"]
        peoai["PE Azure OpenAI"]
        pekv["PE Key Vault"]
      end
    end
    pg[("PostgreSQL Flexible 16<br/>acceso público: Disabled")]
    blob[["Storage (Blob)<br/>book1-raw · loads · reference · exports<br/>público: Disabled · sin claves"]]
    aoai["Azure OpenAI dedicado<br/>DataZoneStandard · sin API key"]
    kv["Key Vault (RBAC)<br/>database-url · entra-client-secret"]
    acr["ACR<br/>(solo código)"]
    mon["Log Analytics + App Insights"]
  end

  user -->|HTTPS| fe
  fe -.->|login OIDC| entra
  fe -->|"/api/* (proxy servidor)<br/>cabecera X-MS-CLIENT-PRINCIPAL-NAME"| api
  api --> pepg --> pg
  api --> peblob --> blob
  api -->|"tool-calling<br/>solo agregados"| peoai --> aoai
  ingest --> pepg
  ingest --> peblob
  migrate --> pepg
  api -. "referencias a secretos" .-> pekv --> kv
  fe -. "referencia a secreto" .-> pekv
  acr -. "AcrPull (identidad gestionada)" .-> api
  api & fe & ingest & migrate -.-> mon
```

Una sola identidad gestionada de usuario (`spp-app-id-<env>`) agrupa los roles: `AcrPull`, `Key Vault Secrets User`, `Storage Blob Data Contributor` y `Cognitive Services OpenAI User`. No hay claves de OpenAI ni de Storage. Los únicos secretos son la URL de Postgres y el secreto de cliente de la app de Entra, ambos en Key Vault y escritos por la propia plantilla vía ARM (el vault no tiene plano de datos público, así que nadie los toca desde un portátil).

**Exposición:** solo el frontend tiene ingreso externo (decisión abierta §10.1). La API es interna: el navegador nunca la alcanza; el frontend la llama desde su servidor y reenvía la cabecera de identidad de Easy Auth (ADR-0009: el navegador nunca decide quién es el usuario). Que la cabecera sea de fiar depende de que la API no sea alcanzable desde fuera; `preflight.sh` lo comprueba.

## 3 · Datos: clasificación, confidencialidad y residencia

### 3.1 Clasificación

Los datos financieros de Book1 y todo lo derivado son **Accenture Confidential**. Dentro de eso se distinguen dos clases para poder aplicar retención y borrado distintos:

| Clase | Qué contiene | Dónde vive en Azure |
|---|---|---|
| **C3 · nivel contrato** | Filas de Book1, `fact`, snapshots Parquet, manifest/dq (con nombres de cliente y contrato), PRD de referencia, comentarios de tracking | Postgres (`fact`, `loads`, `missing_rev_tracking`); Blob `book1-raw`, `loads`, `reference` |
| **C2 · agregado** | Vistas y KPIs calculados, exportaciones xlsx, resultados de herramientas de Consulta (≤200 filas), respuestas del historial | Postgres (`turn`); Blob `exports`; en tránsito hacia Azure OpenAI |
| **C1 · sin datos** | Código, imágenes, YAML de configuración, telemetría **sin cifras ni nombres** | ACR, Log Analytics, App Insights |

Las preguntas de los usuarios pueden contener nombres de cliente: el historial se trata con control de acceso C3 aunque guarde agregados (política de retención en §10.4).

### 3.2 Controles (todos verificados por `preflight.sh` contra el estado vivo)

| Control | Implementación | Módulo |
|---|---|---|
| Sin acceso público de red a datos | Postgres, Storage, Key Vault y OpenAI con `publicNetworkAccess: Disabled`; un private endpoint por servicio y 4 zonas DNS privadas | `postgres`, `storage`, `keyvault`, `openai`, `private-endpoint`, `network` |
| Sin Blob anónimo ni claves | `allowBlobPublicAccess: false`, `allowSharedKeyAccess: false`, `defaultToOAuthAuthentication`; **sin regla CORS** | `storage` |
| Sin API key de OpenAI | `disableLocalAuth: true`; rol `Cognitive Services OpenAI User` a la identidad | `openai`, `container-apps` |
| Contenedores por sensibilidad | `book1-raw`, `loads`, `reference` (C3); `exports` (C2). Metadato `classification`; el ciclo de vida de cada uno (retención, borrado) es independiente | `storage` |
| No pérdida por sobrescritura | Versionado + soft delete 30 días (razón de BDH: un Book1 sobrescrito destruye los bytes sobre los que se calculó el `sha256` de la carga) | `storage` |
| Cifrado | En reposo con claves gestionadas por Microsoft; TLS 1.2 mínimo. Claves del cliente (CMK): ver §12 | todos |
| Trazabilidad de acceso | `AuditEvent` de Key Vault y `PostgreSQLLogs` a Log Analytics | `keyvault`, `postgres` |
| Acceso operativo | Sin acceso desde portátiles por diseño (Postgres y Blob son solo privados). Diagnóstico y SQL ad-hoc, vía jobs o `az containerapp exec`; mismo modelo que BDH | n/a |
| Telemetría sin datos | La aplicación registra hashes (`logs/consulta.jsonl` hoy ya guarda hash del resultado), nunca valores ni el texto de pregunta/respuesta | código (§8) |

### 3.3 Residencia

* Todos los recursos en `westeurope`; `preflight.sh` falla si hay un recurso fuera (salvo DNS global).
* Backups de Postgres sin geo-redundancia; Storage `Standard_LRS` (dev) o `Standard_ZRS` (prod, tres zonas de la misma región). No se usa GRS/GZRS: la región emparejada sería una segunda copia de datos Confidential.
* Azure OpenAI con SKU `DataZoneStandard`: la inferencia se queda en la zona de datos de la UE. Es defensa en profundidad; el control de confidencialidad real es que **solo se envían agregados** (ADR-0004) por el private endpoint.
* Log Analytics y App Insights en la misma región.

## 4 · Mapeo local → Azure

| Local (hoy) | Azure | Estado de la interfaz en el código | Notas |
|---|---|---|---|
| `ParquetRepository` (`data/loads/<id>/…`) | **Postgres** (`loads`, `fact`, `current_load`) + snapshot Parquet en Blob `loads/` | `FinancialsRepository` **existe** (`app/repo/base.py`) | §5 |
| Book1 en `../sources/data/…` y subida `POST /api/loads` | Blob `book1-raw/<sha256>.xlsx`; la API lo escribe, el job lo lee | Parcial: el router usa un directorio temporal | La API sube; el job de ingesta procesa |
| `reference` (PRD desbloqueado) en `../sources/reference/…` | Blob `reference` (solo para reconciliación) | No hay interfaz; `PRD_REF_PATH` en `paths.py` | |
| `uvicorn` en 127.0.0.1:8000 | **Container App API** (ingreso interno, 0,5–1 vCPU) | n/a | CORS deja de hacer falta tras el proxy |
| `next dev/start` | **Container App frontend** (ingreso externo, Easy Auth) | n/a | Requiere proxy de servidor `/api/*` (§8) |
| `ClaudeCodeCli` (`agents/consulta/agent.py: answer()`) | **AzureOpenAI** `ConsultaBackend` | La interfaz `ConsultaBackend` **no existe aún en código** (TDS §7 la nombra; hoy hay solo `answer()` por subproceso) | §7 |
| Servidor MCP `spp` (stdio) | Mismas herramientas (`ConsultaTools`) **en proceso**, sin MCP | `ConsultaTools` ya se llama en proceso; `server.py` solo las expone | |
| `SqliteConversationStore` | **`PostgresConversationStore`** (tablas `conversation`, `turn`) | `ConversationStore` **existe** (Protocol en `consulta/store.py`) | §5 |
| `missing_rev_tracking.sqlite` (funciones en `api/missing_rev.py` con `db: Path`) | Tabla `missing_rev_tracking` en Postgres | **No hay interfaz**: se llama a sqlite directamente | Hay que introducir `TrackingStore` (§8) |
| Identidad local (`SPP_USER`/login SO) | Easy Auth: `X-MS-CLIENT-PRINCIPAL-NAME` | `api/identity.py` **existe** y ya implementa el modo `easy-auth` | Sin cambios de forma (§6) |
| `ingest` por CLI (`make ingest`) | **Container Apps Job** `spp-ingest-<env>` | CLI existe (`app.ingest.pipeline`); falta `--from-blob` | Manual o cron idempotente |
| `alembic` (no existe) | Job `spp-migrate-<env>` (`alembic upgrade head`) | **No existe** | §8 |
| `data/logs/consulta.jsonl` y fichero de sesión | stdout JSON → Log Analytics (solo hashes); registro de sesión en memoria | Ficheros hoy (`session.py`) | |
| Secretos en variables de entorno locales | **Key Vault** (referencias de Container Apps vía identidad) | n/a | |
| Nada | **App Insights + Log Analytics** | | |
| `export.py` → `reports/`/`exports/` | Blob `exports/` (se borra a los 30 días) | Fichero local hoy | |

## 5 · Esquema Postgres (derivado de los modelos actuales)

Fuentes: `config/columns.yaml` (95 columnas: 42 dimensiones + 53 métricas), `IngestedLoad`/`manifest.json`, `ingest/dq.py`, `missing_rev.py` (`SCHEMA`), `consulta/store.py` (`_SCHEMA`). Una sola base de datos `spp`.

### 5.1 Cargas y tabla de hechos

```sql
CREATE TABLE loads (
  load_id          text PRIMARY KEY CHECK (load_id ~ '^[0-9a-f]{12}$'),     -- sha256[:12], como hoy
  sha256           text NOT NULL UNIQUE CHECK (sha256 ~ '^[0-9a-f]{64}$'),  -- idempotencia: mismo Book1, misma carga
  source_file      text NOT NULL,
  period_month     text,            -- manifest.period.month  (p. ej. 'Sep')
  period_quarter   text,            -- manifest.period.quarter
  row_count        integer NOT NULL,
  column_count     integer NOT NULL,
  rows_by_source   jsonb   NOT NULL,   -- {"EAC":…,"MMB":…,"Missing Revenues":…}
  engine_version   text    NOT NULL,
  manifest         jsonb   NOT NULL,   -- manifest.json tal cual
  dq               jsonb   NOT NULL,   -- reports/dq.json tal cual (los 5 chequeos de TDS §4)
  api_meta         jsonb   NOT NULL DEFAULT '{}',  -- sustituye a api_meta.json por carga
  raw_blob_uri     text,               -- book1-raw/<sha256>.xlsx
  snapshot_blob_uri text,              -- loads/<load_id>/fact.parquet
  created_at       timestamptz NOT NULL DEFAULT now(),
  created_by       text NOT NULL       -- usuario de Easy Auth, o 'job:ingest'
);

CREATE TABLE current_load (            -- sustituye al fichero data/loads/CURRENT
  singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
  load_id   text NOT NULL REFERENCES loads(load_id),
  set_at    timestamptz NOT NULL DEFAULT now(),
  set_by    text NOT NULL
);

CREATE TABLE fact (
  load_id text    NOT NULL REFERENCES loads(load_id) ON DELETE CASCADE,
  row_no  integer NOT NULL,            -- orden de fila de la hoja: determinismo (NFR-04)
  -- 42 dimensiones: text.  Ejemplos: industry, growth_strategy, …, sub_cg, b, quarter, month,
  -- master_client_level_1_num, master_client_level_2_num, customer_num, master_contract_num, parent_wbs_num, …
  -- 12 columnas *_raw (text) de las dimensiones normalizadas: industry_raw, segment_raw, status_raw, …
  -- 53 métricas: double precision (float64 como Parquet; NUMERIC cambiaría el redondeo y NFR-04/NFR-01)
  --   sales, sales_restated, …, total_cci_pct_backlog, …, bd_actual_restated
  PRIMARY KEY (load_id, row_no)
);
CREATE INDEX ix_fact_load_b ON fact (load_id, b);   -- b = EAC | MMB | Missing Revenues
```

* **Total: 109 columnas** (2 claves + 42 dimensiones + 12 `_raw` + 53 métricas). El Parquet actual tiene 107 columnas de datos; coincide (95 + 12).
* **Nombres de columna:** el slug es determinista y sin colisiones sobre las 95 columnas (comprobado): minúsculas; `#`→`num`, `%`→`pct`, `$`→`usd`, `B/(W)`→`bw`; cualquier otro carácter no alfanumérico → `_`; sin guiones bajos en los extremos. Los casos delicados del esquema actual: `'Master Client Level 2 #'` (con apóstrofos en el nombre real) → `master_client_level_2_num`; `Revenue. Sharing` → `revenue_sharing`; `Total CCI % Backlog` → `total_cci_pct_backlog`. Longitud máxima 48 (límite de Postgres: 63).
* **Mapa fiel:** la migración Alembic de `fact` se **genera desde `columns.yaml`** (no se escribe a mano) y guarda además `fact_column_map(ordinal, source_name, pg_name, dtype, role)` para que `PostgresRepository.get_fact()` devuelva el DataFrame con los **nombres canónicos originales** (el motor no debe enterarse).
* **Cambio de esquema de Book1:** la validación de ingesta ya rechaza un Book1 con otras columnas (TDS §12). Un cambio *intencionado* = nueva migración Alembic generada + nueva entrada en `columns.yaml`; nunca `ALTER` improvisado.
* **Volumen:** 13.026 filas × 109 columnas por carga (~1,4 M de celdas), una carga al mes. Despreciable; la tabla crece del orden de decenas de MB al año.

### 5.2 Tracking de Missing Rev

```sql
CREATE TABLE missing_rev_tracking (          -- igual que el SQLite actual
  period      text NOT NULL,
  contract    text NOT NULL,                 -- '<SG> · <Master Client #>' (missing_rev.contract_key)
  recoverable boolean,
  date        text,
  comment     text,
  author      text NOT NULL DEFAULT 'local', -- en Azure: usuario de Easy Auth
  updated_at  timestamptz NOT NULL,
  PRIMARY KEY (period, contract)
);
```

### 5.3 Conversaciones (FR-14, ADR-0009)

```sql
CREATE TABLE conversation (
  id         text PRIMARY KEY,               -- uuid4().hex, como hoy
  user_id    text NOT NULL,                  -- "user" es palabra reservada; el store sigue exponiendo `user`
  title      text NOT NULL,
  created_at timestamptz NOT NULL,
  updated_at timestamptz NOT NULL,
  load_id    text REFERENCES loads(load_id) ON DELETE SET NULL,
  context    jsonb NOT NULL DEFAULT '{}'
);
CREATE INDEX ix_conversation_user_updated ON conversation (user_id, updated_at DESC);

CREATE TABLE turn (
  id              text PRIMARY KEY,
  conversation_id text NOT NULL REFERENCES conversation(id) ON DELETE CASCADE,
  seq             integer NOT NULL,
  question        text NOT NULL,
  answer_md       text,
  charts          jsonb NOT NULL DEFAULT '[]',   -- charts_json
  tool_calls      jsonb NOT NULL DEFAULT '[]',   -- tool_calls_json
  verified        boolean NOT NULL DEFAULT false,
  error           text,                          -- existe en el código; el TDS §7 no lo lista (corregir el TDS)
  created_at      timestamptz NOT NULL,
  UNIQUE (conversation_id, seq)
);
```

* `load_id ... ON DELETE SET NULL`: borrar una carga antigua no debe borrar el historial del usuario; las respuestas reabiertas ya muestran "respuesta sobre la carga <id>" (FR-14).
* Semántica heredada del `SqliteConversationStore`: toda consulta filtra por `user_id`; una conversación ajena es indistinguible de una inexistente (`NotFound` → 404). `append_turn` calcula `seq = MAX+1` dentro de una transacción; con Postgres y varias réplicas hace falta `SELECT … FOR UPDATE` sobre la conversación o reintento ante la violación de `UNIQUE (conversation_id, seq)`.
* Endurecimiento posterior: *row-level security* por `user_id` como segunda barrera (§12).

### 5.4 Opción B (a decidir en M2 con el test de paridad)

La API hoy carga **toda** la tabla `fact` en un DataFrame (`get_fact`); Postgres no aporta consultas parciales. Si el coste del esquema ancho (migración por cambio de Book1, mapa de columnas) pesa más que su valor, la alternativa es: `fact.parquet` en Blob `loads/` como fuente de la tabla de hechos y Postgres solo para metadatos (`loads`, `current_load`), tracking y conversaciones. Conserva la paridad byte a byte con el Parquet local (NFR-04) y simplifica Alembic. **Recomendación del diseño:** tabla `fact` en Postgres (fuente consultable y auditable con SQL, una sola historia de backup) **más** el snapshot Parquet en Blob como copia de auditoría y base del test de paridad. La decisión final se toma con el resultado del test (§9, M2).

## 6 · Identidad y acceso: GitHub SSO (ADR-0030)

**Decisión (2026-10-27, [[adr-0030-github-sso-authentication]]): GitHub como proveedor de identidad de Easy Auth, restringido a la empresa/organización de Accenture en GitHub Enterprise con Enterprise Managed Users (EMU).** Sustituye a la propuesta de Entra ID de la versión anterior (ADR-0019, ADR-0022). Como el resto de Azure, no se ejecuta hasta la migración; en local no hay login (identidad `SPP_USER`, sin "Cerrar sesión").

* **Flujo:** Easy Auth con el proveedor `github` (token store activado). Login `/.auth/login/github?post_login_redirect_uri=/`, logout `/.auth/logout?post_logout_redirect_uri=/logout`. `/logout` y `/no-access` van en `excludedPaths`.
* **Identidad (`api/identity.py`):** `user` = login de GitHub en minúsculas; clave estable = id numérico (`X-MS-CLIENT-PRINCIPAL-ID`); nombre = claim `urn:github:name`. El login puede renombrarse o reutilizarse; el id no.
* **Autorización: denegar por defecto.** Rol desde `config/users.yaml` (login → `admin`|`viewer`), o por pertenencia a organización/equipo (`SPP_GITHUB_ORG`, `SPP_GITHUB_ADMIN_TEAM`, `SPP_GITHUB_MEMBER_TEAM`) con el token de GitHub de Easy Auth. Quien no figure recibe 403 y la página `/no-access`.
* **Riesgo y condición (no negociable 5):** los datos confidenciales de SPP solo pueden estar dentro del tenant de Accenture. Con cuentas personales de GitHub el control de identidad saldría de Accenture; por eso la decisión exige EMU (identidades provisionadas desde el directorio de Accenture) y restricción a la organización. Sigue pendiente la aprobación general del data owner de SPP antes de M0.
* **Entra** se mantiene solo como identidad gestionada de servicio (Azure OpenAI, Key Vault, Postgres), no para usuarios. El claim parsing de Entra (`aad`) sigue en `identity.py` como camino heredado.
* El historial local (usuario = login del SO) **no se migra**. Si el producto sirviera a usuarios sin cuenta EMU, se reabre.

## 7 · Consulta en Azure

* **Interfaz:** `ConsultaBackend.answer(question, context, history) -> AskResult` (misma forma que el `AskResult` actual: `answer_md, charts, components, tool_calls, verified, error`). `ClaudeCodeCli` envuelve el `answer()` existente; `AzureOpenAI` es nuevo. Selector `SPP_CONSULTA_BACKEND` (`claude-cli` | `azure-openai`).
* **AzureOpenAI:** bucle de *function calling* contra el despliegue `consulta`, con las **mismas herramientas** (`ConsultaTools`: `list_dimensions`, `list_values`, `get_kpis`, `get_view`, `top_contributors`, `get_alerts`, `explain_kpi`, `make_chart`) invocadas **en proceso**. Sin proceso MCP ni `claude`. El mismo prompt de sistema versionado (`prompts/v1`).
* **Autenticación:** token de Entra de la identidad gestionada (`azure-identity` + `get_bearer_token_provider`); la cuenta tiene la autenticación local desactivada. BDH mantuvo claves y anotó que pasar a identidad gestionada era "algo a hacer con calma"; en SPP el cliente se escribe desde cero, así que se hace desde el principio.
* **Invariantes que no se tocan:** (a) herramientas devuelven agregados ≤200 filas y nunca filas de Book1; (b) `verify.py` comprueba cada número de la respuesta contra los resultados de herramientas **de la misma sesión** (el registro de sesión pasa de fichero a memoria por petición); (c) las etiquetas de datos son contenido no confiable (`fence_label`); (d) respuesta no verificada = se oculta, sin *fallback* silencioso; (e) timeout 60 s (NFR-06), el ingreso de ACA permite hasta 240 s.
* **Registro de auditoría:** el equivalente de `logs/consulta.jsonl` (pregunta-hash, herramientas, argumentos, hash del resultado) sale por stdout en JSON hacia Log Analytics. Nunca el texto de la pregunta ni de la respuesta.
* **Cambia el modelo, cambia B4:** el golden set (S3 ≥8/10) se mide **otra vez** sobre el modelo de Azure antes de abrir a usuarios; el resultado local con Claude no se hereda (`10-VIABILITY.md` B4 sigue `weak` hasta medirlo).
* **Coste y cuota:** NFR-06 (≤0,10 €/pregunta) se mide con el modelo real; capacidad inicial 20 K TPM (dev) / 30 K (prod), solo para unos pocos usuarios.
* **Disponibilidad del modelo:** el nombre del modelo es un **parámetro** (`chatModelName`, por defecto el nivel alto que BDH usa para generar planes). No se asume disponible: `preflight.sh` comprueba oferta por región y SKU antes de cualquier despliegue.
* **ADR-0004 ya prevé esta sustitución** ("en Azure se sustituye por AzureOpenAI tras `ConsultaBackend`"), pero se aprobó para el CLI local. Enviar agregados a un servicio de nube de Azure requiere nueva aprobación del propietario del dato (§10.3).

## 8 · Qué cambia en el código

### 8.1 Interfaces ya presentes (el cambio es una implementación nueva)

| Interfaz | Hoy | En Azure |
|---|---|---|
| `FinancialsRepository` (`repo/base.py`) | `ParquetRepository` | `PostgresRepository`: `save_load` en una transacción (`loads` + `COPY` a `fact` + upsert `current_load`; idempotente por `sha256`); `get_fact` reconstruye el DataFrame con los nombres canónicos; snapshot Parquet a Blob. Selector `SPP_REPOSITORY`. |
| `ConversationStore` (`consulta/store.py`) | `SqliteConversationStore` | `PostgresConversationStore` con la misma semántica `NotFound`/filtro por usuario (§5.3). |
| Módulo de identidad (`api/identity.py`) | local + `easy-auth` | Sin cambio de forma; normalizar a minúsculas (§6). |

### 8.2 Lo que **no** está tras una interfaz todavía (hay que introducirlo; es trabajo, no configuración)

1. **Tracking de Missing Rev:** `missing_rev.py` abre SQLite con `db: Path` desde `AppState.tracking_db`. Introducir `TrackingStore` (Protocol) + `SqliteTrackingStore` + `PostgresTrackingStore`.
2. **`ConsultaBackend`:** hoy solo existe `agent.answer()` por subproceso (T4 en curso). Extraer la interfaz y añadir `AzureOpenAI` (§7).
3. **Estado en disco de `AppState`:** `_meta_path()` usa `repo.root` (`api_meta.json` por carga), `auto_book1` carga un Book1 local al arrancar y `reports_dir` escribe ficheros. En Azure: `api_meta` va a `loads.api_meta`, `auto_book1=None`, informes a Blob `loads/<id>/reports/`. `AppState.current()` ya consulta `current_load_id()` en cada petición, así que una carga nueva del job se ve sin reiniciar réplicas.
4. **Subida de Book1:** `POST /api/loads` escribe a un directorio temporal; en Azure guarda el original en `book1-raw/<sha256>.xlsx` (Blob, por la identidad) y registra la carga; el job de ingesta procesa el último Book1 sin cargar (`python -m app.ingest.pipeline --from-blob`, idempotente).
5. **Alembic** (`backend/alembic/`) con migración inicial generada desde `columns.yaml`, y `backend/scripts/check_schema_drift.py` (imprime `SCHEMA_DRIFT_CHECK: OK|DRIFT|CANNOT_DETERMINE`, compara `alembic_version` con la cabeza que lleva la imagen). Es lo que usa `preflight.sh`.
6. **Endpoints de salud** `/health/liveness` y `/health/readiness` (readiness = ping a Postgres + esquema migrado; devuelve 503 con motivo, no cae).
7. **Frontend:** manejador de ruta `/api/[...path]` que reenvía al API interno (`INTERNAL_API_URL`) conservando la cabecera `X-MS-CLIENT-PRINCIPAL-NAME`; imagen construida con `NEXT_PUBLIC_API_BASE_URL=""`. `lib/api.ts` sigue siendo la única puerta (`apiFetch`).
8. **Ajustes:** módulo único `app/settings.py` que lea el contrato de variables (abajo) en lugar de `os.environ` repartido; `SPP_DATA_DIR=/tmp/spp` solo como zona temporal; sin CORS de `localhost` en Azure; Dockerfiles (backend multi-stage no root; frontend `standalone`); dependencias nuevas `psycopg[binary,pool]`, `alembic`, `sqlalchemy`, `azure-identity`, `azure-storage-blob`, `openai`.
9. **Exportador (`engine/export.py`)**: salida a Blob `exports/` en vez de disco.

### 8.3 Contrato de variables de entorno (propuesto; lo fija `container-apps.bicep`)

| Variable | Valor en Azure | Origen |
|---|---|---|
| `DATABASE_URL` | `postgresql+psycopg://…?sslmode=require` | Key Vault `database-url` |
| `SPP_REPOSITORY`, `SPP_CONVERSATION_STORE` | `postgres` | plantilla |
| `SPP_CONSULTA_BACKEND` | `azure-openai` | plantilla |
| `SPP_AUTH_MODE` | `easy-auth` | plantilla |
| `AZURE_CLIENT_ID` | client id de la identidad gestionada | plantilla |
| `AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_DEPLOYMENT` | endpoint de la cuenta; `consulta` | plantilla |
| `AZURE_STORAGE_BLOB_ENDPOINT`, `SPP_BLOB_CONTAINER_{RAW,LOADS,REFERENCE,EXPORTS}` | endpoint; nombres de contenedor | plantilla |
| `APPLICATIONINSIGHTS_CONNECTION_STRING` | cadena de conexión | plantilla |
| `INTERNAL_API_URL` (frontend) | `http://spp-api-<env>` | plantilla |

## 9 · Pasos de migración, en orden

Cada paso tiene una puerta; no se avanza sin ella. Los pasos M1–M2 son locales (sin Azure).

| Paso | Qué | Puerta |
|---|---|---|
| **M0** · Gobierno | Suscripción, grupo de recursos, tags, excepciones de Azure Policy y acceso a Azure OpenAI/cuota en West Europe con cloud governance. Decidir ingreso (§10.1). Solicitar *app registration* y grupo de Entra. Aprobación del propietario del dato para Consulta en Azure (§10.3). | Respuestas por escrito; ADRs nuevos (§13) |
| **M1** · Interfaces | `TrackingStore`, `ConsultaBackend`, `settings.py`, endpoints de salud, `AppState` sin disco (§8.2). Todo con la implementación local; ningún cambio de comportamiento. | `make verify-all` verde |
| **M2** · Postgres local | Alembic + migración inicial generada de `columns.yaml`; `PostgresRepository`, `PostgresConversationStore`, `PostgresTrackingStore` contra un Postgres 16 local (marcador de test `db`). **Test de paridad:** el mismo Book1 por `ParquetRepository` y `PostgresRepository` produce el mismo hash de salida del motor (NFR-04) y la reconciliación de las 12 hojas sigue ≥98 % (NFR-01, hoy Sub CG 215/215). Decidir opción A/B de §5.4. | Paridad + `make verify` verde |
| **M3** · Contenedores | Dockerfiles; proxy `/api/*` del frontend; ingesta `--from-blob`; `check_schema_drift.py`. Probar con `docker compose` local (Postgres + Azurite). | Imágenes arrancan; humo local |
| **M4** · Datos dev | Según `infra/azure/README.md`: `preflight` offline y online; grupo de recursos; despliegue de plano de datos (`deployCompute=false`); registrar la URI de redirección en Entra. | `preflight.sh dev` sin FAIL (salvo "API no desplegada") |
| **M5** · Cómputo dev | `az acr build` con etiqueta única (`sha-<git>`); `deployCompute=true`; job `migrate` (dos veces: la segunda sin "Running upgrade"); `preflight` de nuevo. | Esquema = imagen; API `readiness` OK |
| **M6** · Datos reales dev | Subir Book1 (5 MB) por el portal; job `ingest`; reconciliación en nube contra el PRD de referencia (Blob `reference`). | Paridad con local: mismas cifras y hash |
| **M7** · Consulta | Backend AzureOpenAI; golden set sobre el modelo de Azure; medir coste por pregunta. | S3 ≥8/10, NFR-06 |
| **M8** · Endurecimiento | Revisión de seguridad (STRIDE, §11.2), prueba de acceso (usuario fuera del grupo = rechazado; conversación ajena = 404), política de retención del historial, prueba de restauración PITR. | Checklist firmado |
| **M9** · Prod | Misma plantilla con `prod.bicepparam`; suscripción/grupo de recursos separados si gobierno lo exige. | `preflight.sh prod` limpio |

Reglas operativas heredadas de BDH: nunca `:latest` (ACA no crea revisión si la etiqueta no cambia); migrar **antes** de mover las apps; `preflight` compara imagen desplegada con `main` midiendo contra el contexto de build (un commit de documentación no pone el semáforo en rojo).

## 10 · Decisiones abiertas

1. **Ingreso del frontend.** (a) Público con Entra + lista de IP de salida de Accenture (parámetro `allowedIps`; los valores del repositorio son marcadores 192.0.2.0/24) o (b) solo interno (`internalLoadBalancer=true`), que exige VPN/ExpressRoute o un punto de acceso corporativo. Para datos Confidential, (b) es más estricto; (a) es lo que BDH hace. Decide cloud governance. La plantilla soporta ambos.
2. **Postgres con HA.** No se activa en v0: los datos se reconstruyen desde `book1-raw` (la carga es idempotente por `sha256`) y el uso es de pocos usuarios. Reevaluar si se acuerda un SLA.
3. **Azure OpenAI y abuso/monitorización.** Por defecto Microsoft puede retener prompts para detección de abuso. Con datos Confidential conviene solicitar la exención ("modified abuse monitoring"), que requiere aprobación de Microsoft; no se puede dar por supuesta.
4. **Retención del historial (ADR-0009, abierto en `known-issues`).** Propuesta: 180 días configurable y borrado real a petición (FR-14). El borrado es real en las tablas; las copias de PITR lo conservan hasta 7/14 días: documentarlo.
5. **Cuenta para las migraciones.** `sppadmin` con contraseña en Key Vault (v0). Hardening: autenticación solo Entra en Postgres.

## 11 · Costes y riesgos

### 11.1 Estimación de coste mensual (EUR, orientativa)

**Supuestos:** West Europe; precios de lista públicos de pago por uso, sin descuentos de Accenture ni reservas; 5–15 usuarios; 1 carga al mes (13 k filas, ~5 MB); 20–40 preguntas de Consulta por día laborable (≈440–880 al mes) a ≤0,10 € cada una (NFR-06); ingesta de unos minutos al mes; ~1–3 GB/mes de logs. Cálculo con la calculadora de precios de Azure pendiente; **las cifras son rangos para dimensionar la decisión, no un presupuesto**.

| Concepto | dev | prod | Comentario |
|---|---|---|---|
| Postgres Flexible | 15–20 (B1ms + 32 GB) | 120–150 (D2ds_v5 + 32 GB + backup) | Se puede detener en dev fuera de horario. Sin HA. |
| Container Apps (api, frontend, jobs) | 15–35 | 40–80 | Réplica mínima 1 (en reposo cuesta una fracción); API 0,5 vCPU dev, 1 vCPU prod. |
| Private endpoints (×4) + DNS privada | ~30 | ~30 | ~7,3 €/PE-mes; es la partida "oculta" que más pesa en dev. |
| Azure OpenAI (tokens) | 5–25 | 25–90 | Dominado por el nº de preguntas y el modelo; sin coste fijo. |
| Log Analytics + App Insights | 3–10 | 10–30 | Depende de los logs; retención 30/90 días. |
| ACR | ~4 (Basic) | ~17 (Standard) | |
| Key Vault, Storage | 2–4 | 3–8 | Storage ZRS en prod. |
| **Total estimado** | **~75–150** | **~250–420** | Sin Front Door/WAF, sin HA, sin reservas. |

Palancas: parar Postgres en dev; compartir plano de red/DNS con otras apps de la suscripción; reserva de 1 año en Postgres de prod (≈ −30 %); Front Door Standard + WAF añadiría ~35–330 €/mes según plan (descartado en v0).

### 11.2 Riesgos

| # | Riesgo | Prob. | Impacto | Mitigación |
|---|---|---|---|---|
| R1 | Azure Policy / CSPM del tenant de Accenture bloquea algo (zonas DNS privadas, región, IP pública del entorno ACA, Key Vault privado) | Alta | Retraso | M0 con governance; `what-if` antes de aplicar; BDH ya pasó por CSPM 433/802/838/917 con estos mismos controles |
| R2 | Permisos para *app registration* y grupo de Entra tardan | Media | Camino crítico de M4 | Pedirlo en M0; mientras tanto, M1–M3 no dependen de ello |
| R3 | **Referencias de Key Vault de Container Apps con vault solo privado**: sin verificar en este diseño | Media | Apps no arrancan | Primer día de M5; plan B documentado: `publicNetworkAccess: Enabled` con `networkAcls.defaultAction: Deny` + `bypass: AzureServices`, o ponerlo como valor directo desde la plantilla |
| R4 | Modelo no ofertado o sin cuota en `DataZoneStandard` West Europe | Media | Consulta bloqueada | `preflight.sh` lo comprueba; el modelo es parámetro |
| R5 | Paridad Postgres ↔ Parquet (flotantes, orden, nulos) rompe NFR-04/NFR-01 | Media | Bloquea M2 | `double precision`, `row_no`, test de paridad como puerta; opción B (§5.4) como salida |
| R6 | Un Book1 nuevo cambia columnas | Media | Ingesta rechazada | Validación ya lo rechaza con diff (TDS §12); migración generada desde `columns.yaml` |
| R7 | **Esquema sin migrar frente a la imagen** (incidente BDH BLOCKER-10: 500 con todo en verde) | Media | Caída | `preflight.sh` ejecuta `check_schema_drift.py` en la VNet; migrar antes de mover apps |
| R8 | **Imagen desplegada rezagada respecto a `main`** (BDH: 15 commits sin desplegar) | Alta | Funcionalidad "mergeada pero no viva" | `preflight.sh` compara la etiqueta con el historial git del contexto de build |
| R9 | Modelo de Azure peor que Claude local en el golden set (B4) | Media | Consulta degradada | M7 mide antes de abrir; sin fallback silencioso: se oculta lo no verificado |
| R10 | Cabecera de identidad suplantable si la API es alcanzable | Baja | Fuga entre usuarios | Ingreso interno de la API; `preflight` lo comprueba; el API rechaza peticiones sin cabecera (401) |
| R11 | Preguntas con nombres de cliente acaban en logs/telemetría | Media | Fuga C3 | Solo hashes; revisión de logs en M8 |
| R12 | Historial sin política de retención | Alta | Cumplimiento | §10.4 antes de M9 |
| R13 | Un Book1 con etiqueta de sensibilidad cifrada deja de ser legible (ya pasó con el PRD original) | Baja | Ingesta falla | Error explícito en DQ; el flujo exige la copia desbloqueada |
| R14 | Dos réplicas de API con estado en memoria (carga actual, vistas en caché) | Media | Respuestas inconsistentes tras una carga | `AppState.current()` ya compara `current_load_id()` por petición; máx. 2 réplicas en prod |
| R15 | Coste de private endpoints inesperado en dev | Baja | Sorpresa de factura | Visible en §11.1; se puede compartir red con otra suscripción |

Análisis STRIDE completo: pendiente en M8; los controles de §3.2 y §6 son su punto de partida (suplantación → Entra + API interna; manipulación → versionado y `sha256` de cargas; repudio → `created_by` y registros de auditoría; divulgación → PE/sin claves/clases C3; denegación → réplica mínima 1, límites de cuota; elevación → grupos, roles de identidad con mínimo privilegio).

## 12 · "No ahora" (fuera del v0, con motivo)

| Fuera | Motivo |
|---|---|
| Front Door / WAF y dominio propio | Coste y alcance; el ingreso es una decisión abierta (§10.1) |
| Alertas y grupos de acción (fallo del job de ingesta, errores 5xx, deriva de esquema) | Útiles, pero no definen la arquitectura; añadir tras M6 |
| HA / réplicas de lectura de Postgres, DR entre regiones | Los datos se reconstruyen desde Blob; la residencia prohíbe la copia geo |
| Autenticación solo Entra en Postgres; credencial federada para Easy Auth (sin secreto de cliente) | Endurecimiento posterior; v0 usa contraseña y secreto en Key Vault |
| Claves del cliente (CMK) y Defender for Cloud / Key Vault / Storage | Depende de la política de clasificación de Accenture; reevaluar en M0 |
| Row-level security en Postgres por `user_id` | Segunda barrera; el filtro por usuario ya vive en el store |
| Redis, Celery, worker y beat de BDH | SPP no tiene cola; la ingesta es un job |
| Embeddings y búsqueda semántica | No hay requisito; Consulta usa herramientas deterministas |
| Pipelines CI/CD (GitHub Actions + OIDC) | El bucle manual de `README` basta hasta M6; BDH tiene `deploy.yml` y `bicep-validate.yml` como plantilla |
| ACR Premium / private link del registro | Solo contiene código |
| Multi-tenant, usuarios externos | Fuera del alcance de Fase 1 |
| Streaming de respuestas de Consulta | La UI actual espera la respuesta completa y verificada |
| Segunda suscripción/entorno prod aislado | Lo decide governance (M9) |

## 13 · Trazabilidad y siguientes pasos de documentación

* **ADRs a crear** (los escribe quien posea `knowledge/`, no este documento): Entra ID frente a GitHub OAuth; Postgres con tabla `fact` ancha frente a Parquet en Blob; Consulta en Azure con AzureOpenAI y autenticación Entra (amplía ADR-0004); clave de usuario UPN frente a `oid`; política de retención del historial (cierra el abierto de ADR-0009).
* **Correcciones a otros documentos:** ver el informe de entrega (TDS §7 y §11 y `known-issues`).
* **Referencias de BDH usadas:** `infra/azure/modules/{network,postgres,storage,openai,container-apps,keyvault,acr,log-analytics,container-apps-env,private-endpoints}.bicep`, `preflight.sh` (comparación imagen/`main` y deriva de esquema), `docs/azure/manual-deploy.md` (etiquetas únicas, migrar antes de desplegar, autorización además de autenticación), `RESUME-2026-10-01.md` (BLOCKER-10).

## 14 · Notificaciones por correo

> **Solo diseño (ADR-0029).** Ni endpoints, ni UI, ni ganchos, ni planificador: nada de esto se ejecuta hasta la migración. En el repositorio solo existen el contrato y sus pruebas (`backend/app/notify/`), el Bicep v0 (`infra/azure/modules/acs-email.bicep`, `deployNotifications=false`) y la muestra de plantilla. Eventos futuros (no construidos): cierre cargado, recordatorio de Missing Rev, auditoría de configuración.

> **Enmienda (ADR-0033).** El canal principal de avisos es el **buzón del portal** (campana + `/avisos`, una vez por usuario y carga, sin recordatorios; los usuarios pidieron "cero emails"). El correo de este apartado pasa a ser **opt-in por usuario y desactivado por defecto**, y solo enviará un resumen "solo enlace" de los avisos del buzón a quien lo active; el resto del diseño (ACS, lista de permitidos, aprobación del data owner) no cambia. En Azure el estado del buzón (`data/inbox.sqlite` hoy) pasa a Postgres junto a `notification_subscription` (§14.3).

### 14.1 Qué se envía
Un único evento: **nueva alerta `ALERTA` en el perímetro del destinatario** (bloque de Responsable, cluster o cliente). Frecuencia por usuario: inmediata, resumen diario opcional o ninguna (por defecto **ninguna**). "Nueva" = no enviada ya a ese usuario.

### 14.2 Flujo

```mermaid
flowchart LR
  load["Carga de Book1<br/>(job de ingesta)"] --> eval["Job de alertas<br/>Diagnóstico por lente y perímetro"]
  eval --> res["Resolver destinatarios<br/>users.yaml: login GitHub -> correo @accenture.com + perímetro"]
  res --> guard{"Lista de permitidos<br/>+ modo efectivo"}
  guard -- "no @accenture.com" --> sup["outbox: suppressed"]
  guard -- ok --> tpl["Plantilla Jinja2<br/>HTML + texto"]
  tpl --> out[("outbox (Postgres)<br/>dedupe_key único")]
  out --> send["Notifier: AcsEmailProvider<br/>identidad administrada"]
  send --> acs["ACS Email<br/>dataLocation Europe"]
  acs --> mbx["Buzón @accenture.com"]
  send -. "fallo" .-> retry["Reintento con espera<br/>exponencial (5 intentos)"] -.-> out
```

### 14.3 Destinatarios
* Clave = **login de GitHub** (ADR-0030). `config/users.yaml` aporta `users.<login>.email` (debe ser `@accenture.com`), `.role`, `.lens`, `.block` (perímetro por defecto) y, para el correo, una preferencia (`frequency`, `contains`). **Nunca** se usa el correo del perfil de GitHub.
* Sin entrada en el fichero, sin correo o con un dominio distinto de `accenture.com` (exacto: sin subdominios, listas ni saltos de línea): el mensaje no se construye (`RecipientNotAllowed`) y la fila queda `suppressed` con el motivo.
* Cuando haya preferencias editables por el usuario, vivirán en Postgres (tabla `notification_subscription`: `user`, `event`, `frequency`, `perimeter`), no en el YAML; hoy no existe.

### 14.4 Entrega (lo implementa el job de Azure)
Esquema previsto (Postgres, junto al de §5):

```sql
CREATE TABLE notification_outbox (
  id BIGSERIAL PRIMARY KEY, created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  event TEXT NOT NULL, "user" TEXT NOT NULL, recipients JSONB NOT NULL,
  subject TEXT NOT NULL, html TEXT NOT NULL, text TEXT NOT NULL, mode TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('queued','sent','failed','suppressed')),
  attempts INT NOT NULL DEFAULT 0, next_attempt_at TIMESTAMPTZ, error TEXT,
  dedupe_key TEXT NOT NULL UNIQUE, sent_at TIMESTAMPTZ, provider TEXT
);
```
* **Idempotencia:** `dedupe_key = alert_new:<login>:<load_id>:<immediate | fecha del resumen>`; reejecutar el job no duplica correos.
* **Reintentos:** error del proveedor -> `attempts+1`, `next_attempt_at = now + 60 s · 2^(n-1)`; a los 5 intentos, `failed` (visible en Log Analytics; alerta de Azure Monitor si hay `failed`).
* **Límite:** `rate_limit_per_minute` (30 por defecto; ACS aplica además sus cuotas por suscripción y dominio, más bajas con el dominio gestionado: verificar las vigentes antes de dimensionar).
* **Jobs (Container Apps):** `spp-alerts-<env>` (tras cada ingesta, encadenado o por cron) y `spp-alerts-daily-<env>` (cron del resumen diario). Mismo contenedor y misma identidad que la API; ejecutan el módulo, no la API.

### 14.5 Protección de datos
* **Solo enlace por defecto.** Asunto y cuerpo no llevan cifras, nombres de cuenta ni filas de Book1: "hay alertas ALERTA nuevas en <lente/bloque>, cierre <periodo>" + botón al portal.
* **Resumen (apagado):** reglas, ubicación y la acción del motor con unidad (`1.234,50 k$`); solo con `data_owner_approval.figures_by_email: true` **y** `mode: resumen`. Nunca filas crudas; las cifras las calcula el motor y la plantilla solo las imprime (no negociables 2 y 6).
* **Excepción a la no negociable 5, a decidir por el data owner (ISSUE-026):** ACS Email **no ofrece private endpoint de envío**: asunto y cuerpo salen de la VNet hacia el servicio (datos en Europa) y de ahí, por Internet, al buzón. Con "solo enlace" no sale ningún dato confidencial; con "resumen" sí. El outbox guarda el cuerpo en Postgres (retención por definir).
* Sin seguimiento de aperturas ni clics (`userEngagementTracking: Disabled`). Pie de cada correo: por qué lo recibes, enlace a las preferencias y "Información confidencial de Accenture: no reenviar".

### 14.6 Azure Communication Services Email
Recursos (`modules/acs-email.bicep`, v0, nunca desplegado): Email Communication Service -> Email Domain -> sender username (`spp-monitor@…`); Communication Service con el dominio enlazado; asignación de rol a la identidad administrada de la app ("Communication and Email Service Owner" sobre el Communication Service; verificar el id en `preflight`). `dataLocation: Europe` (es una geografía, no una región: West Europe no es un valor válido). Sin claves: la app usa `DefaultAzureCredential` y nunca lee una cadena de conexión.

| Modo | Dominio | Uso |
|---|---|---|
| `azure-managed` | `<guid>.azurecomm.net`, remitente tipo `DoNotReply` | **Solo dev**: límites bajos, reputación compartida, nada de lo que enviar a usuarios reales |
| `custom-verified` | Dominio de Accenture (p. ej. `alertas.<dominio>`) | Prod. Requiere Accenture IT y su **aprobación para enviar desde un dominio de Accenture** |

### 14.7 Pasos que debe hacer una persona (en orden)
1. **Data owner de SPP:** responder a ISSUE-026 (cifras por correo sí/no, nombres de cliente, tramo ACS -> buzón, retención del outbox). Sin respuesta, el correo es "solo enlace".
2. **Accenture IT / cloud governance:** aprobar el uso de ACS Email en la suscripción y el envío desde un dominio de Accenture; nombrar el dominio de envío.
3. **Accenture IT (DNS), solo `custom-verified`:** tras `az deployment group create` con `deployNotifications=true` y `emailDomainMode=custom-verified`, tomar la salida `acsEmailDnsRecords` y publicar en la zona del dominio: (a) TXT de verificación de propiedad del dominio, (b) TXT de **SPF** (`v=spf1 include:spf.protection.outlook.com -all`, el valor exacto lo da ACS), (c) dos CNAME de **DKIM** (`selector1-azurecomm-prod-net`, `selector2-azurecomm-prod-net`), (d) recomendado: TXT de **DMARC** (`_dmarc`, política `p=quarantine` al menos). Esperar a que el portal marque dominio, SPF y DKIM como "Verified" y enlazar el dominio al Communication Service (ya lo hace la plantilla).
4. **Equipo de plataforma:** añadir a `backendEnv` de `container-apps.bicep` `SPP_RUNTIME=azure`, `SPP_ACS_ENDPOINT` (salida `acsEmailEndpoint`) y `SPP_ACS_SENDER` (salida `acsEmailSender`); crear los dos jobs de §14.4 y la tabla del outbox; implementar `AcsEmailProvider.send` con el SDK `azure-communication-email` (el cuerpo está comentado en el stub).
5. **Prueba en dev** con el dominio gestionado y destinatarios del propio equipo; después SPF/DKIM/DMARC en prod. Probar que un destinatario `@gmail.com` queda `suppressed`.
6. **Validación de negocio de los umbrales (ADR-0027)** antes de activar el correo a usuarios: con umbrales provisionales (D5) el correo sería ruidoso.

### 14.8 Alternativa documentada: Microsoft Graph
`POST /users/{buzón}/sendMail` desde un **buzón compartido** de Exchange (no es Bicep: lo crea el equipo de mensajería), con permiso de aplicación `Mail.Send` concedido a la identidad administrada y restringido a ese buzón con una `ApplicationAccessPolicy` (`New-ApplicationAccessPolicy`, Exchange Online). Ventaja: no necesita dominio propio. Inconvenientes: el consentimiento de administrador de un permiso `Mail.Send` suele ser difícil en el tenant de Accenture; token de aplicación en lugar de identidad de recurso. Se descartó por decisión del usuario; el contrato `Notifier` permite añadir un `GraphMailProvider` sin tocar la plantilla.

### 14.9 Plantilla
Un único correo (`backend/app/notify/templates/alert.{html,txt}.j2`): español, estilo de la casa (tokens de `tokens.css`, estilos en línea, 600 px), accesible (`lang="es"`, lista semántica, contraste ≥ 4,5:1, sin imágenes, URL visible junto al botón, versión de texto). Muestras con **datos sintéticos** (cuentas y cifras inventadas): [`assets/alert-email-sample.html`](assets/alert-email-sample.html) (modo resumen, solo ilustrativo mientras esté apagado) y [`assets/alert-email-sample-solo-enlace.html`](assets/alert-email-sample-solo-enlace.html) (el modo por defecto). Se regeneran con `PYTHONPATH=. uv run python scripts/render_alert_email_sample.py` desde `backend/`.
