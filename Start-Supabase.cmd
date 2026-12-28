@echo off
setlocal
cd /d "%~dp0"
set "PGDATABASE=postgres"
set "PGHOST=aws-1-ap-south-1.pooler.supabase.com"
set "PGPORT=5432"
set "PGUSER=postgres.nsandcupxhmuayanzfba"
set "PGSSLMODE=require"
set "SHASTHRA_DEMO=0"
set "GOOGLE_CLIENT_ID=601262072012-fo5attsm9re39utqcavo00tbs8fkm5jl.apps.googleusercontent.com"

.venv-demo\Scripts\python.exe -c "import os,getpass,subprocess,sys; os.environ['PGPASSWORD']=getpass.getpass('Database password: '); sys.exit(subprocess.call([sys.executable,'manage.py','runserver']))"

pause
endlocal