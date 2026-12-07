#!/bin/bash
# HGS FDE Day 5 environment bootstrap - native PostgreSQL, NO Docker.
# Idempotent. Run in an ELEVATED Git Bash:
#   nohup bash day5_setup.sh > ~/day5.log 2>&1 &
# Every step prints  STEP <name> OK|SKIP|FAIL  so the ticker can parse progress.
set -u

BIN="$HOME/bin"
PYDIR="/c/Program Files/Python312"
PY="$PYDIR/python.exe"
PGROOT="/c/pgsql"
PGBIN="$PGROOT/pgsql/bin"
PGDATA="$PGROOT/data"
PGSVC="meridian-pg"
REPO="$HOME/Desktop/HGS-FDE-Curriculum"
REPO_URL="https://github.com/new-programs-ik/HGS-FDE-Curriculum.git"
UVVER="0.13.10"
TAR="/c/Windows/System32/tar.exe"

mkdir -p "$BIN"
export PATH="$BIN:$PYDIR:$PYDIR/Scripts:$PATH"
export UV_PYTHON="C:\\Program Files\\Python312\\python.exe"
export PROMPTFOO_PYTHON="C:\\Program Files\\Python312\\python.exe"
# Force Python UTF-8 mode: Git Bash's interactive locale is cp1252, so without this the seed
# generator writes CSVs in cp1252 (e.g. an accented merchant name -> 0xe9) and the Postgres
# UTF-8 COPY fails at the merchants table. Needed for learners' own `make up`/`make seed` too.
export PYTHONUTF8=1
export PYTHONIOENCODING=utf-8

step(){ echo "STEP $1 $2"; }
w(){ cygpath -w "$1"; }   # unix -> windows path for native exes

echo "=== day5 bootstrap start $(date) ==="

# 0. must be elevated (pg_ctl register / net start / icacls need admin)
if ! net session >/dev/null 2>&1; then step admin FAIL; echo "This Git Bash is NOT elevated. Close it and run Git Bash as Administrator."; exit 1; fi
step admin OK

# 1. Python 3.12.7 (system-wide, on PATH)
if [ -x "$PY" ]; then step python SKIP; else
  echo "downloading Python 3.12.7..."
  curl -fL -o "$HOME/py312.exe" https://www.python.org/ftp/python/3.12.7/python-3.12.7-amd64.exe || { step python FAIL; exit 1; }
  echo "installing Python (quiet)..."
  MSYS2_ARG_CONV_EXCL="*" "$HOME/py312.exe" /quiet InstallAllUsers=1 PrependPath=1 Include_launcher=1 Include_pip=1
  for i in $(seq 1 80); do [ -x "$PY" ] && break; sleep 3; done
  if [ -x "$PY" ]; then step python OK; else step python FAIL; exit 1; fi
fi

# 2. uv (pinned to 0.13.10) into ~/bin
if [ -x "$BIN/uv.exe" ]; then step uv SKIP; else
  URL="https://github.com/astral-sh/uv/releases/download/$UVVER/uv-x86_64-pc-windows-msvc.zip"
  echo "downloading uv $UVVER..."
  curl -fL -o "$HOME/uv.zip" "$URL" || { step uv FAIL; exit 1; }
  "$TAR" -xf "$(w "$HOME/uv.zip")" -C "$(w "$BIN")"
  if [ -x "$BIN/uv.exe" ]; then step uv OK; else step uv FAIL; exit 1; fi
fi

# 3. GNU Make (static) into ~/bin as make.exe
if [ -x "$BIN/make.exe" ]; then step make SKIP; else
  echo "downloading GNU Make 4.4.1..."
  curl -fL -o "$BIN/make.exe" https://raw.githubusercontent.com/mbuilov/gnumake-windows/master/gnumake-4.4.1-x64.exe || { step make FAIL; exit 1; }
  if [ -x "$BIN/make.exe" ]; then step make OK; else step make FAIL; exit 1; fi
fi

# 4. python / python3 shims (exec the ABSOLUTE interpreter; a copy breaks DLL loading)
printf '#!/bin/sh\nexec "/c/Program Files/Python312/python.exe" "$@"\n' > "$BIN/python"
cp "$BIN/python" "$BIN/python3"
chmod +x "$BIN/python" "$BIN/python3"
step shims_python OK

# 5. docker shim (bridges the repo's compose calls to native PostgreSQL)
cat > "$BIN/docker" <<'DOCKER_SHIM'
#!/bin/bash
# docker(compose) shim -> native Windows PostgreSQL.
# Bridges the exact `docker compose ...` calls used by codebase/Makefile and
# platform/db/load.sh so the repo runs unmodified on a host without Docker.
# Only the meridian-db service is emulated.

PGBIN="/c/pgsql/pgsql/bin"
export PATH="$PGBIN:$PATH"
export PGPASSWORD="meridian"
PGHOST="127.0.0.1"
PGPORT="5432"
DATA="/c/pgsql/data"
PGSVC="meridian-pg"

if [ "$1" = "--version" ] || [ "$1" = "version" ]; then
  echo "Docker version 0.0-nativepg-shim (compose bridge to native PostgreSQL)"
  exit 0
fi

if [ "$1" != "compose" ]; then
  # any other docker subcommand: succeed quietly
  exit 0
fi
shift

# skip compose-level flags (-f file, -p project, --project-directory dir)
while [ "$1" = "-f" ] || [ "$1" = "-p" ] || [ "$1" = "--project-directory" ]; do
  shift 2
done

sub="$1"; shift 2>/dev/null

case "$sub" in
  up)
    if ! "$PGBIN/pg_isready" -h "$PGHOST" -p "$PGPORT" -U meridian >/dev/null 2>&1; then
      net start "$PGSVC" >/dev/null 2>&1
      for i in $(seq 1 30); do
        "$PGBIN/pg_isready" -h "$PGHOST" -p "$PGPORT" -U meridian >/dev/null 2>&1 && break
        sleep 1
      done
    fi
    exit 0
    ;;
  down)
    wipe=0
    for a in "$@"; do [ "$a" = "-v" ] && wipe=1; done
    if [ "$wipe" = "1" ]; then
      "$PGBIN/psql" -h "$PGHOST" -p "$PGPORT" -U meridian -d meridian -q \
        -c "DROP SCHEMA IF EXISTS meridian CASCADE;" >/dev/null 2>&1
    fi
    net stop "$PGSVC" >/dev/null 2>&1
    exit 0
    ;;
  exec)
    # strip exec flags (-T, -i, -e KEY=VAL) then the service name
    while [ "${1#-}" != "$1" ] && [ -n "$1" ]; do
      case "$1" in
        -e) shift 2;;
        *)  shift;;
      esac
    done
    shift          # drop the service name (meridian-db)
    cmd="$1"; shift
    exec "$PGBIN/$cmd" -h "$PGHOST" -p "$PGPORT" "$@"
    ;;
  *)
    exit 0
    ;;
esac
DOCKER_SHIM
chmod +x "$BIN/docker"
step shims_docker OK

# 6. PostgreSQL 16.6 binaries into C:\pgsql  (zip contains a pgsql/ folder -> C:\pgsql\pgsql\bin)
if [ -x "$PGBIN/postgres.exe" ]; then step pg_binaries SKIP; else
  echo "downloading PostgreSQL 16.6 binaries (large)..."
  curl -fL -o "$HOME/pg16.zip" https://get.enterprisedb.com/postgresql/postgresql-16.6-1-windows-x64-binaries.zip || { step pg_binaries FAIL; exit 1; }
  mkdir -p "$PGROOT"
  echo "extracting with tar..."
  "$TAR" -xf "$(w "$HOME/pg16.zip")" -C "$(w "$PGROOT")"
  if [ -x "$PGBIN/postgres.exe" ]; then step pg_binaries OK; else step pg_binaries FAIL; exit 1; fi
fi

# 7. initdb cluster (superuser postgres, scram, UTF8)
if [ -f "$PGDATA/PG_VERSION" ]; then step pg_initdb SKIP; else
  printf 'postgres' > "$HOME/pgpw.txt"
  "$PGBIN/initdb.exe" -D "$(w "$PGDATA")" -U postgres -A scram-sha-256 -E UTF8 --pwfile="$(w "$HOME/pgpw.txt")" || { step pg_initdb FAIL; exit 1; }
  rm -f "$HOME/pgpw.txt"
  step pg_initdb OK
fi

# 8. register + start the service as NetworkService
# MSYS2_ARG_CONV_EXCL stops MSYS mangling icacls's /grant, /T and the NT AUTHORITY\NetworkService arg
# (without it the ACL silently fails and the service cannot read the data dir -> "could not be started").
MSYS2_ARG_CONV_EXCL="*" icacls "$(w "$PGDATA")" /grant "NT AUTHORITY\\NetworkService:(OI)(CI)F" /T >/dev/null 2>&1
if sc query "$PGSVC" >/dev/null 2>&1; then step pg_service SKIP; else
  MSYS2_ARG_CONV_EXCL="*" "$PGBIN/pg_ctl.exe" register -N "$PGSVC" -U "NT AUTHORITY\\NetworkService" -D "$(w "$PGDATA")" -w -o "-p 5432" || { step pg_service FAIL; exit 1; }
  sc config "$PGSVC" start= auto >/dev/null 2>&1
  step pg_service OK
fi
net start "$PGSVC" >/dev/null 2>&1
for i in $(seq 1 30); do "$PGBIN/pg_isready.exe" -h 127.0.0.1 -p 5432 >/dev/null 2>&1 && break; sleep 1; done
if "$PGBIN/pg_isready.exe" -h 127.0.0.1 -p 5432 >/dev/null 2>&1; then step pg_running OK; else step pg_running FAIL; exit 1; fi

# 9. role + database (matches the repo DEFAULT_DB_URL)
export PGPASSWORD="postgres"
HASROLE=$("$PGBIN/psql.exe" -h 127.0.0.1 -p 5432 -U postgres -d postgres -tAc "SELECT 1 FROM pg_roles WHERE rolname='meridian'" 2>/dev/null)
if [ "$HASROLE" = "1" ]; then step pg_role SKIP; else
  "$PGBIN/psql.exe" -h 127.0.0.1 -p 5432 -U postgres -d postgres -c "CREATE ROLE meridian LOGIN PASSWORD 'meridian' CREATEDB SUPERUSER;" || { step pg_role FAIL; exit 1; }
  step pg_role OK
fi
HASDB=$("$PGBIN/psql.exe" -h 127.0.0.1 -p 5432 -U postgres -d postgres -tAc "SELECT 1 FROM pg_database WHERE datname='meridian'" 2>/dev/null)
if [ "$HASDB" = "1" ]; then step pg_db SKIP; else
  "$PGBIN/psql.exe" -h 127.0.0.1 -p 5432 -U postgres -d postgres -c "CREATE DATABASE meridian OWNER meridian;" || { step pg_db FAIL; exit 1; }
  step pg_db OK
fi
unset PGPASSWORD

# 10. machine env vars so uv / promptfoo always find the real interpreter, and so every shell
#     (learner's included) runs Python in UTF-8 mode for the seed load.
MSYS2_ARG_CONV_EXCL="*" setx UV_PYTHON "C:\\Program Files\\Python312\\python.exe" /M >/dev/null 2>&1
MSYS2_ARG_CONV_EXCL="*" setx PROMPTFOO_PYTHON "C:\\Program Files\\Python312\\python.exe" /M >/dev/null 2>&1
MSYS2_ARG_CONV_EXCL="*" setx PYTHONUTF8 1 /M >/dev/null 2>&1
MSYS2_ARG_CONV_EXCL="*" setx PYTHONIOENCODING utf-8 /M >/dev/null 2>&1
step env_vars OK

# 11. clone the repo (public) to the Desktop
if [ -d "$REPO/.git" ]; then step clone SKIP; else
  git clone "$REPO_URL" "$REPO" || { step clone FAIL; exit 1; }
  if [ -d "$REPO/.git" ]; then step clone OK; else step clone FAIL; exit 1; fi
fi

# 12. make up (seed + api.sql + npm install + mint keys). Capture output, parse the
#     two scoped keys (mint-key.mjs prints scope=type_a/type_b blocks with "KEY : mrdn_...")
#     and write them into codebase/.env. All other .env defaults come from .env.example.
cd "$REPO/codebase" || { step make_up FAIL; exit 1; }
[ -f .env ] || cp .env.example .env
echo "running make up (seed + npm install + mint keys - can take several minutes)..."
if make up 2>&1 | tee "$HOME/make_up.out"; then step make_up OK; else step make_up FAIL; exit 1; fi

TYPE_A=$(awk '/scope=type_a/{s=1;t=0} /scope=type_b/{s=0;t=1} /mrdn_/{for(i=1;i<=NF;i++)if($i~/^mrdn_/){if(s&&!a){a=$i} else if(t&&!b){b=$i}}} END{print a}' "$HOME/make_up.out")
TYPE_B=$(awk '/scope=type_a/{s=1;t=0} /scope=type_b/{s=0;t=1} /mrdn_/{for(i=1;i<=NF;i++)if($i~/^mrdn_/){if(s&&!a){a=$i} else if(t&&!b){b=$i}}} END{print b}' "$HOME/make_up.out")
set_env(){ k="$1"; v="$2"; if grep -q "^$k=" .env; then sed -i "s|^$k=.*|$k=$v|" .env; else echo "$k=$v" >> .env; fi; }
if [ -n "$TYPE_A" ] && [ -n "$TYPE_B" ]; then
  set_env MERIDIAN_API_KEY "$TYPE_A"
  set_env MERIDIAN_KEY_A   "$TYPE_A"
  set_env MERIDIAN_KEY_B   "$TYPE_B"
fi
rm -f "$HOME/make_up.out"
KEYS=$(grep -c 'mrdn_' .env 2>/dev/null || echo 0)
if [ "$KEYS" -ge 3 ]; then step keys OK; else step keys FAIL; fi

# The seed COPY can fail mid-load (a cp1252 byte in a CSV) while `make up` still exits 0, leaving
# only the first couple of tables loaded. Verify the transaction count so that never passes silently.
export PGPASSWORD=meridian
TXN=$("$PGBIN/psql.exe" -h 127.0.0.1 -p 5432 -U meridian -d meridian -tAc "select count(*) from meridian.transactions" 2>/dev/null | tr -cd 0-9)
unset PGPASSWORD
if [ "${TXN:-0}" -ge 100000 ]; then step seed_rows OK
elif [ "${TXN:-0}" -gt 0 ]; then step seed_rows PARTIAL
else step seed_rows FAIL; fi

# 13. one-time dev pytest so `make test` / `make verify` pass later
cd "$REPO/codebase/agent" || true
uv run --extra dev pytest -q >/dev/null 2>&1 && step pytest_seed OK || step pytest_seed WARN

echo "STEP ALL DONE"
echo "=== day5 bootstrap end $(date) ==="
