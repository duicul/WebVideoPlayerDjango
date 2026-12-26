'''
Created on Oct 27, 2020

@author: duicul
'''
import os
import grp
import pwd
import shutil

from runtime_secrets import (
    SECRET_FILE,
    ensure_csrf_origins_file,
    load_or_create_runtime_secrets,
)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
INTERNAL_HTTP_PORT = os.environ.get("INTERNAL_HTTP_PORT", "8001")
INTERNAL_SERVICE_TOKEN = load_or_create_runtime_secrets()[
    "internal_service_token"
]
www_data = pwd.getpwnam("www-data")
os.chown(SECRET_FILE, www_data.pw_uid, grp.getgrnam("www-data").gr_gid)
os.chmod(SECRET_FILE, 0o600)
CSRF_ORIGINS_FILE = ensure_csrf_origins_file()
os.chown(CSRF_ORIGINS_FILE, www_data.pw_uid, grp.getgrnam("www-data").gr_gid)
os.chmod(CSRF_ORIGINS_FILE, 0o600)
CSRF_TRUSTED_ORIGINS = os.environ.get("CSRF_TRUSTED_ORIGINS", "")
if CSRF_ORIGINS_FILE.is_file():
    try:
        with CSRF_ORIGINS_FILE.open("r", encoding="utf-8") as origins_file:
            file_origins = [
                line.strip()
                for line in origins_file
                if line.strip() and not line.lstrip().startswith("#")
            ]
    except OSError as error:
        raise RuntimeError(
            "Unable to read trusted origins file %s" % CSRF_ORIGINS_FILE
        ) from error
    if file_origins:
        CSRF_TRUSTED_ORIGINS = ",".join(
            list(dict.fromkeys(file_origins + (
                CSRF_TRUSTED_ORIGINS.split(",")
                if CSRF_TRUSTED_ORIGINS
                else []
            )))
        )
MCP_TOOL_CALL_LIMIT = os.environ.get("MCP_TOOL_CALL_LIMIT", "3")
OLLAMA_MODEL_ROUNDS = os.environ.get("OLLAMA_MODEL_ROUNDS", "10")
MCP_PYTHON_EXECUTABLE = os.environ.get(
    "MCP_PYTHON_EXECUTABLE",
    shutil.which("python3") or "",
)
if not INTERNAL_HTTP_PORT.isdigit() or not 1 <= int(INTERNAL_HTTP_PORT) <= 65535:
    raise ValueError("INTERNAL_HTTP_PORT must be a port number")
if "'" in INTERNAL_SERVICE_TOKEN or "\n" in INTERNAL_SERVICE_TOKEN:
    raise ValueError("INTERNAL_SERVICE_TOKEN contains unsupported characters")
if not MCP_TOOL_CALL_LIMIT.isdigit() or int(MCP_TOOL_CALL_LIMIT) < 1:
    raise ValueError("MCP_TOOL_CALL_LIMIT must be at least 1")
if not OLLAMA_MODEL_ROUNDS.isdigit() or int(OLLAMA_MODEL_ROUNDS) < 1:
    raise ValueError("OLLAMA_MODEL_ROUNDS must be at least 1")
if not MCP_PYTHON_EXECUTABLE or not os.path.isfile(MCP_PYTHON_EXECUTABLE):
    raise ValueError("MCP_PYTHON_EXECUTABLE must point to a Python executable")
print(BASE_DIR)
str_out="[uwsgi] \nchdir = "
str_out+=BASE_DIR
str_out+="\n"
str_out+="logto = "+BASE_DIR+"/logs/django-uwsgi.log\n"
str_out+="plugins = python3\n"
str_out+="http-socket = 127.0.0.1:"+INTERNAL_HTTP_PORT+"\n"
str_out+="socket = /run/uwsgi/app/django/socket\n"
str_out+="chmod-socket = 660\n"
str_out+="chown-socket = www-data:www-data\n"
str_out+="master = true\n"
str_out+="processes = 2\n"
str_out+="enable-threads = true\n"
str_out+="vacuum = true\n"
str_out+="die-on-term = true\n"
str_out+="need-app = true\n"
str_out+="module=WebVideoPlayer.wsgi:application\n"
str_out+="env = 'DJANGO_SETTINGS_MODULE=WebVideoPlayer.settings' # customize with your settings module \n"
str_out+="env = 'INTERNAL_HTTP_PORT="+INTERNAL_HTTP_PORT+"' \n"
str_out+="env = 'INTERNAL_SERVICE_TOKEN="+INTERNAL_SERVICE_TOKEN+"' \n"
str_out+="env = 'INTERNAL_SEARCH_DESCRIPTIONS_URL=http://127.0.0.1:"+INTERNAL_HTTP_PORT+"/utils/search_descriptions' \n"
if CSRF_TRUSTED_ORIGINS:
    str_out+="env = 'CSRF_TRUSTED_ORIGINS="+CSRF_TRUSTED_ORIGINS+"' \n"
str_out+="env = 'MCP_TOOL_CALL_LIMIT="+MCP_TOOL_CALL_LIMIT+"' \n"
str_out+="env = 'OLLAMA_MODEL_ROUNDS="+OLLAMA_MODEL_ROUNDS+"' \n"
str_out+="env = 'MCP_PYTHON_EXECUTABLE="+MCP_PYTHON_EXECUTABLE+"' \n"
str_out+="wsgi-file = "+os.path.join(BASE_DIR,'WebVideoPlayer','wsgi.py')+" # customize with the relative path to your wsgi.py file \n"

os.makedirs("/run/uwsgi/app/django", exist_ok=True)
os.chmod("/run/uwsgi/app/django", 0o755)
f = open("/etc/uwsgi/apps-enabled/django.ini", "w")
f.write(str_out)
f.close()
myCmd = 'service uwsgi restart'
os.system(myCmd)