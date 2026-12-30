from builtins import isinstance
import hashlib
from multiprocessing import Process
import os
import sys

from django.conf import settings
from django.core.exceptions import PermissionDenied,RequestAborted
from django.db.models import Q
from django.http import HttpResponse
from django.http import HttpResponseRedirect
from django.shortcuts import render
import psutil
import zipfile
import json
import logging
import secrets
import re
from difflib import SequenceMatcher
from html import unescape
import threading
import traceback 
from unicodedata import category
from utils.FileUploadForm import FileUploadForm
from utils.ChunckFileUpload import ChunckFileUploadForm
from utils.FileUploadHandling import handle_uploaded_file
from utils.LoginForm import LoginForm
from utils.models import User_db, Movie_db, Category_db, Show_db, Season_db, \
    Episode_db
from utils.semantic_search import SemanticSearchError, search_media_index
from utils.path_walker import parse_media_dir, clean_db_tables,generateJsonTree_media_dir,parse_sub_dir
import video_player
from video_player.views import index
from pathlib import Path
import traceback
logger = logging.getLogger("django")
started_scanning = False
process = None
# Create your views here.


def _is_internal_service_request(request):
    internal_token = request.headers.get("X-Internal-Service-Token")
    expected_token = settings.INTERNAL_SERVICE_TOKEN
    return (
        expected_token
        and internal_token
        and secrets.compare_digest(internal_token, expected_token)
    )


def _description_plain_text(value):
    text = re.sub(r"<[^>]+>", " ", value or "")
    return re.sub(r"\s+", " ", unescape(text)).strip()


def _description_match_percentage(query, description):
    query_normalized = " ".join(
        re.findall(r"\w+", query.lower(), flags=re.UNICODE)
    )
    description_normalized = " ".join(
        re.findall(r"\w+", description.lower(), flags=re.UNICODE)
    )
    query_terms = query_normalized.split()
    if not query_terms:
        return 0.0

    matched_terms = sum(
        1 for term in query_terms if term in description_normalized
    )
    coverage = matched_terms / len(query_terms)
    similarity = SequenceMatcher(
        None,
        query_normalized,
        description_normalized,
    ).ratio()
    if query_normalized in description_normalized:
        return 100.0
    return round((coverage * 80.0) + (similarity * 20.0), 2)


def file_upload_form(request):
    logger.info("utils.file_upload_form "+str(request))
    username=None
    login=None
    try:
        username=request.session['username']
    except KeyError:
        raise PermissionDenied()
    try:
        uploaded=request.GET.get("uploaded")
    except KeyError:
        uploaded=None
    form=FileUploadForm()
    return render(request,"file_upload.html",{"uploaded":uploaded,"form":form})

def file_upload_split(request):
    try:
        logger.info("utils.file_upload_split "+str(request))
        username=None
        login=None
        try:
            username=request.session['username']
        except KeyError:
            raise PermissionDenied()
        
        file_name = request.POST['filename'] # or some 'file_name_with_path.bin'
        path = request.POST['path'] # or some 'file_name_with_path.bin'
        uploaded_file = request.FILES['file']
        fileData = uploaded_file.read()
        logger.info(fileData)
        logger.info({"name":file_name,"path":path})
        writeMode = 'ab+'
        if "first" in request.POST.keys():
            writeMode = "wb+"
        with open(os.path.join(path,file_name), writeMode) as f:
                f.write(fileData)
        if "last" in request.POST.keys():  
            if(file_name.endswith(".zip")):       
                with zipfile.ZipFile(os.path.join(path,file_name), 'r') as zip_ref:
                    zip_ref.extractall(path)
        return HttpResponse(json.dumps({"name":file_name,"path":path}), content_type="application/json")
        ## Finally, you know this is multipart and headers are okay, let save it. 
        """uploaded_file = request.FILES['file'] # data from request
        
        chunckUploadFile=None
        if request.method == 'POST':
            chunckUploadFile = ChunckFileUploadForm(request.POST)
        logger.info(chunckUploadFile)    
        if chunckUploadFile.is_valid() and not chunckUploadFile == None:
            name = chunckUploadFile.cleaned_data["filename"]
            path = chunckUploadFile.cleaned_data["path"]
            file = chunckUploadFile.cleaned_data["file"]
            return HttpResponse(json.dumps({"name":name,"path":path}), content_type="application/json")"""
    except Exception as e:
        logger.error(str(traceback.format_exc()))
        raise RequestAborted(e)


def list_dir(request):
    logger.info("utils.list_dir "+str(request))
    try:
       path=request.GET.get("path")
    except:
        path=""
    #print("list_dir "+str(path))
    t={}
    if path==None or len(path)==0:
        if sys.platform=="win32":
            import win32api
            drives = win32api.GetLogicalDriveStrings()
            drives = drives.split('\000')[:-1]
            t=list(map(lambda x:x.replace("\n",""),drives))
        elif sys.platform=="linux1" or sys.platform=="linux2":
            t=list(map(lambda x:x.replace("\n",""),os.listdir("/")))
    else:
        t=list(map(lambda x:x.replace("\n",""),os.listdir(path)))
    return HttpResponse(json.dumps(t), content_type="application/json")


def description(request):
    logger.info("utils.description "+str(request))
    if not _is_internal_service_request(request):
        try:
            request.session['username']
        except KeyError:
            raise PermissionDenied()
    if request.method == 'GET':
        try:
            uuid=request.GET.get("uuid")
            type=request.GET.get("type")
            #print(uuid)
            if uuid != None:    
                try:
                    if type=="movie":
                        mv=Movie_db.objects.get(unique_id=uuid)
                        return HttpResponse(json.dumps([{"name":mv.movie_title,"descript_html":mv.getDescHTML()}]), content_type="application/json")
                    elif type=="episode":
                        ep_db=Episode_db.objects.get(unique_id=uuid)
                        ep_name = str(ep_db.name) + ' ' + str(re.sub(r'<br/?>', '' , ep_db.movie_title))
                        return HttpResponse(json.dumps([{"name":ep_name,"descript_html":ep_db.getDescHTML()}]), content_type="application/json")
                    else:
                        return HttpResponse(json.dumps([{"name":"","descript_html":""}]), content_type="application/json")
                
                except Exception as e:
                    logger.error(e)
                    return HttpResponse(json.dumps([]), content_type="application/json")
        except:
            return HttpResponse(json.dumps([]), content_type="application/json")


def search_descriptions(request):
    logger.info("utils.search_descriptions "+str(request))
    if not _is_internal_service_request(request):
        try:
            request.session['username']
        except KeyError:
            raise PermissionDenied()

    if request.method != "GET":
        return HttpResponse(
            json.dumps({"error": "GET request required"}),
            content_type="application/json",
            status=405,
        )

    query = (
        request.GET.get("contains")
        or request.GET.get("query")
        or request.GET.get("q")
        or ""
    ).strip()
    if not query:
        return HttpResponse(
            json.dumps({"error": "A search string is required"}),
            content_type="application/json",
            status=400,
        )

    query_terms = [
        term.lower()
        for term in re.findall(r"\w+", query, flags=re.UNICODE)
    ]
    movie_candidate_filter = Q()
    episode_candidate_filter = Q()
    for term in query_terms:
        movie_candidate_filter |= (
            Q(descr__icontains=term)
            | Q(name__icontains=term)
            | Q(movie_title__icontains=term)
        )
        episode_candidate_filter |= (
            Q(descr__icontains=term)
            | Q(name__icontains=term)
            | Q(movie_title__icontains=term)
        )
    if not query_terms:
        movie_candidate_filter = (
            Q(descr__icontains=query)
            | Q(name__icontains=query)
            | Q(movie_title__icontains=query)
        )
        episode_candidate_filter = movie_candidate_filter

    results = []
    movies = Movie_db.objects.select_related("category").filter(
        movie_candidate_filter
    )
    episodes = Episode_db.objects.select_related(
        "season__show__category"
    ).filter(episode_candidate_filter)

    for movie in movies:
        description_text = _description_plain_text(movie.descr)
        title_text = _description_plain_text(
            movie.movie_title or movie.name
        )
        match_percentage = _description_match_percentage(
            query,
            title_text + " " + description_text,
        )
        if match_percentage <= 0:
            continue
        player_url = "/video_player/?play=%s&type=movie" % movie.unique_id
        results.append({
            "title": title_text,
            "category": movie.category.category_name,
            "media_type": "movie",
            "media_type_label": "Movie",
            "poster_url": movie.img_url,
            "description": description_text,
            "url": movie.movie_url or player_url,
            "player_url": player_url,
            "type": "movie",
            "match_percentage": match_percentage,
        })

    for episode in episodes:
        description_text = _description_plain_text(episode.descr)
        title_text = _description_plain_text(
            episode.movie_title or episode.name
        )
        match_percentage = _description_match_percentage(
            query,
            title_text + " " + description_text,
        )
        if match_percentage <= 0:
            continue
        player_url = "/video_player/?play=%s&type=episode" % episode.unique_id
        results.append({
            "title": title_text,
            "category": (
                episode.season.show.category.category_name
            ),
            "media_type": "tv",
            "media_type_label": "TV show",
            "poster_url": (
                episode.season.img_url or episode.season.show.img_url
            ),
            "show_name": episode.season.show.name,
            "season_name": episode.season.name,
            "episode_name": episode.name,
            "description": description_text,
            "url": episode.movie_url or player_url,
            "player_url": player_url,
            "type": "episode",
            "match_percentage": match_percentage,
        })

    results.sort(
        key=lambda item: (
            -item["match_percentage"],
            item["title"].lower(),
            item["url"],
        )
    )
    return HttpResponse(
        json.dumps(results[:50]),
        content_type="application/json",
    )


def semantic_search(request):
    logger.info("utils.semantic_search")
    if not _is_internal_service_request(request):
        try:
            request.session["username"]
        except KeyError:
            raise PermissionDenied()

    if request.method != "GET":
        return HttpResponse(
            json.dumps({"error": "GET request required"}),
            content_type="application/json",
            status=405,
        )

    query = (request.GET.get("query") or request.GET.get("q") or "").strip()
    if not query:
        return HttpResponse(
            json.dumps({"error": "A search query is required"}),
            content_type="application/json",
            status=400,
        )

    try:
        limit = int(request.GET.get("limit", "5"))
    except ValueError:
        return HttpResponse(
            json.dumps({"error": "limit must be an integer"}),
            content_type="application/json",
            status=400,
        )
    if not 1 <= limit <= 10:
        return HttpResponse(
            json.dumps({"error": "limit must be between 1 and 10"}),
            content_type="application/json",
            status=400,
        )

    try:
        matches = search_media_index(query, limit)
    except SemanticSearchError as error:
        logger.error("Semantic search unavailable: %s", error)
        return HttpResponse(
            json.dumps({"error": str(error)}),
            content_type="application/json",
            status=503,
        )

    results = []
    for match in matches:
        uuid = match["uuid"]
        distance = match["distance"]
        if match["media_type"] == "movie":
            try:
                movie = Movie_db.objects.select_related("category").get(
                    unique_id=uuid
                )
            except Movie_db.DoesNotExist:
                continue
            title = _description_plain_text(
                movie.movie_title or movie.name
            )
            description_text = _description_plain_text(movie.descr)
            player_url = "/video_player/?play=%s&type=movie" % movie.unique_id
            results.append({
                "title": title,
                "category": movie.category.category_name,
                "media_type": "movie",
                "media_type_label": "Movie",
                "poster_url": movie.img_url,
                "description": description_text,
                "url": movie.movie_url or player_url,
                "player_url": player_url,
                "type": "movie",
                "similarity": round(1.0 - distance, 4),
            })
        else:
            try:
                episode = Episode_db.objects.select_related(
                    "season__show__category"
                ).get(unique_id=uuid)
            except Episode_db.DoesNotExist:
                continue
            show = episode.season.show
            title = _description_plain_text(
                episode.movie_title or episode.name
            )
            description_text = _description_plain_text(episode.descr)
            player_url = (
                "/video_player/?play=%s&type=episode" % episode.unique_id
            )
            results.append({
                "title": title,
                "category": show.category.category_name,
                "media_type": "tv",
                "media_type_label": "TV show",
                "poster_url": episode.season.img_url or show.img_url,
                "show_name": show.name,
                "season_name": episode.season.name,
                "episode_name": episode.name,
                "description": description_text,
                "url": episode.movie_url or player_url,
                "player_url": player_url,
                "type": "episode",
                "similarity": round(1.0 - distance, 4),
            })

    return HttpResponse(json.dumps(results), content_type="application/json")


def list_items(request):
    logger.info("utils.list_items "+str(request))
    if not _is_internal_service_request(request):
        try:
            request.session['username']
        except KeyError:
            raise PermissionDenied()
    if request.method == 'GET':  
        try:
            uuid=request.GET.get("uuid")
        except:
            uuid=None
            
        try:
            type=request.GET.get("type")
        except:
            type=None
        category = ''
        try:
            category = request.GET.get("category")
        except:
            category = ''    
        contains = request.GET.get("contains", "").strip()
        def title_contains(item):
            title = item.get("name") or item.get("movie_title") or ""
            return contains.lower() in title.lower()
        if type == None:
            all_movies = []
            all_shows = []
            for categ in Category_db.objects.all().order_by("category_name"):
                movies = [
                    mv.getDict()
                    for mv in Movie_db.objects.filter(category=categ.pk)
                    .order_by("name")
                ]
                movies = list(filter(title_contains, movies))
                if movies:
                    all_movies.append({
                        "parent_folder_path": categ.category_path,
                        "parent_folder_name": categ.category_name,
                        "movies": movies,
                    })

                shows = []
                for show in Show_db.objects.filter(category=categ.pk).order_by("name"):
                    seasons = [
                        season.getDict()
                        for season in Season_db.objects.filter(show=show.pk)
                        .order_by("name")
                    ]
                    show_data = show.getDict()
                    show_data["seasons"] = seasons
                    shows.append(show_data)
                shows = list(filter(title_contains, shows))
                if shows:
                    category_data = categ.getDict()
                    category_data["shows"] = shows
                    all_shows.append(category_data)
            return HttpResponse(
                json.dumps({"movies": all_movies, "shows": all_shows}),
                content_type="application/json",
            )
        if type=="movie":
            if category == None or category == "None" or category == "undefined" or len(category) == 0:
                return HttpResponse(json.dumps([]), content_type="application/json")
            else:
                try:
                    categories=[Category_db.objects.get(category_name=category)]
                except Exception as e:
                    logger.error(str(traceback.format_exc()))
                    logger.info("Category error :"+str(e)+" categoryname: "+str(category))
                    return HttpResponse(json.dumps([]), content_type="application/json")
            #print(categories[0].category_path)
            ret_movie = []
            for categ in categories:
                movies = [mv.getDict() for mv in Movie_db.objects.filter(category=categ.pk).order_by("name")]
                movies = list(filter(title_contains, movies))
                #movies.sort(key=lambda x : x["name"])
                ret_movie.append({'parent_folder_path':categ.category_path,'parent_folder_name':categ.category_name,'movies':movies})
            #ret_movie=[{'parent_folder_path':categ.category_path,'parent_folder_name':categ.category_name,'movies':movies}  for categ in categories]
            ret_movie=list(filter(lambda cat:len(cat["movies"])>0,ret_movie))
            return HttpResponse(json.dumps(ret_movie), content_type="application/json")
        elif type == "show":
            if category == None or category == "None" or category == "undefined" or len(category) == 0:
                return HttpResponse(json.dumps([]), content_type="application/json")
            else:
                try:
                    categories=[Category_db.objects.get(category_name=category)]
                except Exception as e:
                    logger.error(str(traceback.format_exc()))
                    logger.info("Category error :"+str(e)+" categoryname: "+str(category))
                    return HttpResponse(json.dumps([]), content_type="application/json")
            categs=[]
            for categ in categories:
                shows=[]
                for show in Show_db.objects.filter(category=categ.pk).order_by('name'):
                    seasons=[]
                    for season in Season_db.objects.filter(show=show.pk).order_by('name'):
                        #episodes=[episode.getDict() for episode in Episode_db.objects.filter(season=season.pk)]
                        season=season.getDict()
                        #season["episodes"]=episodes
                        seasons.append(season)
                    show=show.getDict()
                    show["seasons"]=seasons
                    shows.append(show)
                shows = list(filter(title_contains, shows))
                categ=categ.getDict()
                categ["shows"]=shows
                if(len(categ["shows"])>0):
                    categs.append(categ)
            return HttpResponse(json.dumps(categs), content_type="application/json")
        elif type == "season":
            if uuid == None:
                return HttpResponse(json.dumps({}), content_type="application/json")
            seasons=[]
            for season in Season_db.objects.filter(unique_id=uuid).order_by('name'):
                episodes=[
                    dict(episode.getDict(), description=episode.descr)
                    for episode in Episode_db.objects.filter(season=season.pk).order_by('name')
                ]
                season=season.getDict()
                season["episodes"]=episodes
                seasons.append(season)

            return HttpResponse(json.dumps(seasons), content_type="application/json")
        
    return HttpResponse(json.dumps({}), content_type="application/json")
    
def login(request):
    logger.info("utils.login "+str(request))
    username=None
    password=None
    MyLoginForm=None
    if request.method == 'POST':
        MyLoginForm = LoginForm(request.POST)
    elif request.method == 'GET':
        MyLoginForm = LoginForm(request.GET)
    if MyLoginForm.is_valid() and not MyLoginForm == None:
        username = MyLoginForm.cleaned_data["username"]
        password = MyLoginForm.cleaned_data["password"]
    if not ( username == None or password == None):
        text_pass = hashlib.sha512(password.encode())
        encrypt_pass = text_pass.hexdigest()
        user_db=User_db.objects.filter(username = username)
        #print("user_db "+str(user_db))
        if len(user_db)>0 and encrypt_pass == user_db[0].password:
            request.session['username']=username
            return  HttpResponseRedirect("/entry_point")
    return HttpResponseRedirect("/entry_point?login=wrong")
            
def register(request):
    logger.info("utils.register "+str(request))
    logged_user=None
    try:
        logged_user=request.session['username']
    except KeyError:
        raise PermissionDenied() 
    username=None
    password=None
    MyLoginForm=None
    if request.method == 'POST':
        MyLoginForm = LoginForm(request.POST)
        if MyLoginForm.is_valid() and not MyLoginForm == None:
            username = MyLoginForm.cleaned_data["username"]
            password = MyLoginForm.cleaned_data["password"]
    elif request.method == 'GET':
        username=request.GET.get("username")
        password=request.GET.get("password")
    if not ( username == None or password == None):
        text_pass = hashlib.sha512(password.encode())
        encrypt_pass = text_pass.hexdigest()
        user_db=User_db(username=username,password=encrypt_pass)
        user_db.save()
        #print("register "+str(username)+" "+str(password)+" "+encrypt_pass)
    return HttpResponseRedirect("/entry_point")

def epubReader(request):
    logger.info("utils.register "+str(request))
    logged_user=None
    try:
        logged_user=request.session['username']
    except KeyError:
        raise PermissionDenied() 
    username=None
    password=None
    return render(request,"epubReader.html")

def rescan_db(request):
    logger.info("utils.rescan_db "+str(request))
    logged_user=None
    try:
        logged_user=request.session['username']
    except KeyError:
        raise PermissionDenied()
    
    try:
        clean_db_tables()
        global started_scanning
        if started_scanning == False:
            logger.info("rescan_db started scanning "+str(started_scanning))
            started_scanning = True
            global process
            process = Process(target=parse_media_dir)
            process.start()
            request.session['processID'] = process.pid
            processThread = threading.Thread(target=joinprocess, args=(process,))  # <- note extra ','
            processThread.start()
            
            logger.info("rescan_db started scanning "+str(started_scanning))
            started_scanning = False
        else:
            return HttpResponse(status=501)
    except Exception as e:
        logger.error(str(traceback.format_exc()))
        return HttpResponse(status=500)
    logger.info("scan_db")
    return HttpResponse()

def scan_db_dir(request):
    logger.info("utils.scan_db_dir "+str(request))
    logged_user=None
    try:
        logged_user=request.session['username']
    except KeyError:
        raise PermissionDenied()
    try:
        path=request.GET.get("path")
    except:
        path=None
    if path == None:
        return HttpResponse(status=501)
    try:
        global started_scanning
        if started_scanning == False:
            logger.info("scan_db_dir started scanning "+str(started_scanning))
            started_scanning = True
            global process
            process = Process(target=parse_sub_dir,args=(path,))
            process.start()
            request.session['processID'] = process.pid
            processThread = threading.Thread(target=joinprocess, args=(process,))  # <- note extra ','
            processThread.start()
            
            logger.info("scan_db_dir started scanning "+str(started_scanning))
            started_scanning = False
        else:
            return HttpResponse(status=501)
    except Exception as e:
        logger.error(str(traceback.format_exc()))
        return HttpResponse(status=500)
    logger.info("scan_db")
    return HttpResponse()

def list_media_dir(request):
    username=None
    try:
        username=request.session['username']
    except KeyError:
        raise PermissionDenied()
    try:
        level=int(request.GET.get("level"))
        if level >= 3:
            level = 3
    except:
        level=3
    try:
        path=request.GET.get("path")
    except:
        path=None
    return HttpResponse(json.dumps(generateJsonTree_media_dir(level,path)), content_type="application/json")

def logout(request):
    logger.info("utils.logout "+str(request))
    try:
        del request.session['username']
    except:
        pass
    return HttpResponseRedirect("/entry_point")

def list_users(request):
    logger.info("utils.list_users "+str(request))
    logged_user=None
    try:
        logged_user=request.session['username']
    except KeyError:
        raise PermissionDenied() 
    return HttpResponse(json.dumps([user.getDict() for user in User_db.objects.all()]), content_type="application/json")

def joinprocess(process):
    logger.info("utils.joinprocess "+str(process))
    if isinstance(process,Process):
        logger.info(" Joinning process: " + str(process.pid))
        process.join()

def editDescriptionText(request):
    logger.info("utils.editDescriptionText "+str(request))
    try:
        descr_html = request.POST['descr_html']
        descrptionTitle = request.POST['descrptionTitle']
        main_path = request.POST['abs_path']
        main_path = Path(main_path)
        main_path = main_path.parent.absolute()
        main_path = main_path.parent.absolute()
        
        desc_file = open(os.path.join(main_path,"descr.json"), "r")
        try:
            desc_data = json.load(desc_file)
        except:
            pass
        desc_file.close()
        
        desc_data["descr_html"]=descr_html
        desc_data["movie_title"]=descrptionTitle
        desc_file = open(os.path.join(main_path,"descr.json"), "w")
        json.dump(desc_data, desc_file)
        desc_file.close()
        parse_sub_dir(main_path)
        return HttpResponse(json.dumps(desc_data), content_type="application/json")
    except Exception as e:
        return HttpResponse(json.dumps({"error":str(traceback.format_exc())}), content_type="application/json",status=500)
    
def upload_file(request):
    logger.info("utils.upload_file "+str(request))
    if request.method == 'POST':
        form = FileUploadForm(request.POST, request.FILES)
        logger.info("file upload form valid : "+str(form.is_valid()))
        logger.info("file upload form erros : "+str(form.errors.as_data()))
        #logger.info(str(form))
        if form.is_valid():
            handle_uploaded_file(request.FILES['file'],form.cleaned_data["filePath"])
            return HttpResponseRedirect('/file_upload_form')
        return HttpResponseRedirect('/file_upload_form?uploaded=wrong')
    else:
        return HttpResponseRedirect('/file_upload_form?uploaded=wrong')
    #return render(request, 'upload.html', {'form': form})