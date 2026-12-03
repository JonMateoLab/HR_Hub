# Git
- Repo local en `platform/` (sin remoto todavía). Trunk-based: un commit por unidad verificada.
- Stage por nombre de fichero; nunca `git add -A`.
- Nunca commitear datos: `../sources/` está fuera del repo; `data/`, `exports/`, `reports/*.json`, `*.xlsx`, `*.parquet` y `*.sqlite` están en `.gitignore`, con un test que lo verifica.
- Nunca saltar hooks.
