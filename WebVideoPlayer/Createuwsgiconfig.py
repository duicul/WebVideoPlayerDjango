'''
Created on Oct 27, 2020

@author: duicul
'''
import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
INTERNAL_HTTP_PORT = os.environ.get("INTERNAL_HTTP_PORT", "8001")
if not INTERNAL_HTTP_PORT.isdigit() or not 1 <= int(INTERNAL_HTTP_PORT) <= 65535:
    raise ValueError("INTERNAL_HTTP_PORT must be a port number")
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
str_out+="processes = 1\n"
str_out+="enable-threads = true\n"
str_out+="vacuum = true\n"
str_out+="die-on-term = true\n"
str_out+="need-app = true\n"
str_out+="module=WebVideoPlayer.wsgi:application\n"
str_out+="env = 'DJANGO_SETTINGS_MODULE=WebVideoPlayer.settings' # customize with your settings module \n"
str_out+="env = 'INTERNAL_HTTP_PORT="+INTERNAL_HTTP_PORT+"' \n"
str_out+="wsgi-file = "+os.path.join(BASE_DIR,'WebVideoPlayer','wsgi.py')+" # customize with the relative path to your wsgi.py file \n"

os.makedirs("/run/uwsgi/app/django", exist_ok=True)
os.chmod("/run/uwsgi/app/django", 0o755)
f = open("/etc/uwsgi/apps-enabled/django.ini", "w")
f.write(str_out)
f.close()
myCmd = 'service uwsgi restart'
os.system(myCmd)