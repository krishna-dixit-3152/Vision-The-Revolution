from urllib.parse import *
import webbrowser
browser_path = "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe"
webbrowser.register('custom_edge', None, webbrowser.BackgroundBrowser(browser_path))
import commandparser
import traceback
def check_validity(command):
    if "open youtube"==command or "open the youtube"==command or "jarvis open youtube"==command:
        return True,"youtube"
    elif "open facebook"==command or "open the facebook"==command or "jarvis open facebook"==command:
        return True,"facebook"
    elif "open instagram"==command or "open the instagram"==command or "jarvis open instagram"==command:
        return True,"instagram"
    elif "open google"==command or "open the google"==command or "jarvis open google"==command:
        return True,"google"
    elif "open leetcode"==command or "open the leetcode"==command or "jarvis open leetcode"==command:
        return True,"leetcode"
    elif "open jio hotstar"==command or "open the jio hotstar"==command or "jarvis open jio hotstar"==command:
        return True,"jio hotstar"
    elif "open codeforces"==command or "open the codeforces"==command or "jarvis open codeforces"==command:
        return True,"codeforces"
    else:
        return False,None
def openwebsite(command):
    websites={
        "google":{
            "web":"https://www.google.com/search",
            "param":"q"
            },
        "youtube":{
            "web":"https://www.youtube.com/results",
            "param":"search_query"
        },
        "linkedin":{
            "web":"https://www.linkedin.com/search/results/index/",
            "param":"keywords"
        },
        "leetcode":{
            "web":"https://leetcode.com/search/",
            "param":""
        },
        "instagram":{
            "web":"https://www.instagram.com",
            "param":"q"
        },
        "facebook":{
            "web":"https://facebook.com",
            "param":"q"
        },
        "jio hotstar":{
            "web":"https://www.hotstar.com/in/home",
            "param":""
        },
        "codeforces":{
            "web":"https://codeforces.com/",
            "param":""
        },
        "spotify":{
            "web":"https://open.spotify.com/search",
            "param":""
        }
    }
    try:
        ans=check_validity(command)
        if(ans[0]):
            url=websites[ans[1]]["web"]
            return url
        results=commandparser.parse_command_with_llm(command)
        action =results.action
        destination=results.destination
        query=results.query
        print(action)
        print(destination)
        print(query)
        url=results.website
        print(url)
        # webbrowser.get('custom_edge').open(url)
        return url
    except Exception as e:
        traceback.print_exc()
        print("Sorry Sir unable to open the same actaually the error is",e)