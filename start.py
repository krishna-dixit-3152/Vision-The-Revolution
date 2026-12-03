import os
import re
import base64
import mimetypes
import webbrowser
import requests
import pyttsx3
import speech_recognition as sr
import tkinter as tk
from tkinter import filedialog
import pymupdf  # PyMuPDF for PDF reading
from groq import Groq

import musiclibrary
import groqinfo
import urlconstruction
import commandparser

apiKey = "0b55c1ffc4c54fbda1f22da5225766cb"


def speak(text):
    spoken_text = clean_text_for_speech(text)
    if not spoken_text:
        return
    engine = pyttsx3.init()
    engine.say(spoken_text)
    engine.runAndWait()


def _get_groq_client():
    """Reuses client/key from groqinfo.py if available, else uses GROQ_API_KEY env var."""
    if hasattr(groqinfo, "client"):
        return groqinfo.client
    key = (
        getattr(groqinfo, "api_key", None)
        or getattr(groqinfo, "apiKey", None)
        or os.getenv("GROQ_API_KEY")
    )
    if not key:
        raise ValueError("GROQ_API_KEY not found. Set it in environment variables or inside groqinfo.py.")
    return Groq(api_key=key)


def _pick_files(multiple=False, filetypes=None, title="Select File"):
    """Opens a clean topmost file dialog without freezing the console."""
    root = tk.Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    try:
        if multiple:
            paths = filedialog.askopenfilenames(title=title, filetypes=filetypes)
            return list(paths)
        else:
            path = filedialog.askopenfilename(title=title, filetypes=filetypes)
            return path
    finally:
        root.destroy()


# ==========================================
# NEW FEATURE 1: IMAGE ADDING & ANALYSIS
# ==========================================
def imageacces(user_question=""):
    speak("Sir, please select an image to analyze.")
    image_path = _pick_files(
        multiple=False,
        title="Select an Image",
        filetypes=[("Image Files", "*.png *.jpg *.jpeg *.webp")],
    )
    if not image_path:
        print("No image selected.")
        speak("No image was selected Sir.")
        return

    print(f"Selected Image: {image_path}")
    if not user_question:
        speak("What would you like me to analyze in this image Sir?")
        user_question = input("Enter your question about the image (or press Enter for full description): ").strip()
        if not user_question:
            user_question = "Analyze this image in detail and explain any text, code, or diagrams visible."

    try:
        mime_type, _ = mimetypes.guess_type(image_path)
        if not mime_type:
            mime_type = "image/jpeg"

        with open(image_path, "rb") as img_file:
            base64_image = base64.b64encode(img_file.read()).decode("utf-8")

        client = _get_groq_client()
        completion = client.chat.completions.create(
            model="qwen/qwen3.8-27b",
            messages=[
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": user_question},
                        {
                            "type": "image_url",
                            "image_url": {
                                "url": f"data:{mime_type};base64,{base64_image}"
                            },
                        },
                    ],
                }
            ],
        )
        result = completion.choices[0].message.content
        print("\n--- Image Analysis ---")
        print(result)
        speak(result)
    except Exception as e:
        print("Image analysis error:", e)
        speak("Sorry Sir, I faced an error while analyzing the image.")


# ==========================================
# NEW FEATURE 2: PDF ANALYSIS (MAX 2 PDFs)
# ==========================================
def pdf_analysis(user_question=""):
    speak("Sir, please select up to 2 PDF files.")
    pdf_paths = _pick_files(
        multiple=True,
        title="Select PDF Files (Maximum 2)",
        filetypes=[("PDF Files", "*.pdf")],
    )
    if not pdf_paths:
        print("No PDF selected.")
        speak("No PDF file was selected Sir.")
        return

    if len(pdf_paths) > 2:
        print("Warning: Maximum 2 PDFs allowed. Only the first 2 PDFs will be analyzed.")
        speak("Sir, you can select a maximum of 2 PDFs. Analyzing the first two.")
        pdf_paths = pdf_paths[:2]

    combined_text = ""
    for idx, path in enumerate(pdf_paths, start=1):
        filename = os.path.basename(path)
        print(f"Reading PDF {idx}: {filename}...")
        doc = pymupdf.open(path)
        extracted = []
        for page in doc:
            extracted.append(page.get_text())
        doc.close()

        full_pdf_text = "\n".join(extracted).strip()
        # Cap per-PDF text to ~15,000 chars so Groq context stays fast and within limits
        if len(full_pdf_text) > 15000:
            full_pdf_text = full_pdf_text[:15000] + "\n...[Content truncated due to length]..."

        combined_text += f"\n=== PDF {idx}: {filename} ===\n{full_pdf_text}\n"

    if not combined_text.strip():
        print("No readable text found in the selected PDF(s).")
        speak("Sorry Sir, the selected PDF appears to be empty or scanned without selectable text.")
        return

    if not user_question:
        speak("What would you like me to do with the PDF Sir?")
        user_question = input("Enter your question/instruction for the PDF(s) (or press Enter to summarize): ").strip()
        if not user_question:
            user_question = (
                "Compare these two PDFs and highlight key points and differences."
                if len(pdf_paths) == 2
                else "Summarize this PDF clearly with key bullet points."
            )

    prompt = (
        f"Here is the content extracted from {len(pdf_paths)} PDF document(s):\n"
        f"{combined_text}\n\n"
        f"User Instruction: {user_question}"
    )
    summary = aigroq(prompt)
    print("\n--- PDF Analysis ---")
    print(summary)
    speak(summary)


recognizer = sr.Recognizer()


def extract_filename(text):
    """
    Extracts a filename with its extension from a given text string.
    Supports extensions like .java, .py, .c, .cpp (c++), .txt, .css, etc.
    """
    pattern = r'[\w\-\.]+\.(?:java|py|c\+\+|cpp|c|txt|css)\b'
    match = re.search(pattern, text, re.IGNORECASE)

    if match:
        return match.group(0)
    return None


def aigroq(command):
    return groqinfo.ans(command)

def clean_text_for_speech(text):
    """Strips Markdown symbols, dividers, URLs, code blocks, and emojis before TTS reads."""
    if not text:
        return ""

    # 1. Replace multi-line code blocks (``` ... ```) so pyttsx3 doesn't read raw syntax
    text = re.sub(r"```[\s\S]*?```", " Code snippet is displayed on your screen. ", text)

    # 2. Convert Markdown links [Title](https://...) into just "Title"
    text = re.sub(r"\[([^\]]+)\]\([^\)]+\)", r"\1", text)

    # 3. Remove raw URLs so it doesn't spell out "h t t p s colon slash slash..."
    text = re.sub(r"https?://\S+|www\.\S+", "", text)

    # 4. Remove dividers and repeated Markdown symbols (***, ---, ===, ###, ___)
    text = re.sub(r"[-*=_~#`>|]{2,}", " ", text)

    # 5. Remove single Markdown symbols (*, #, `, ~, >, |, _)
    text = re.sub(r"[*#`~>|_]", "", text)

    # 6. Turn bullet points at the start of a line (- or +) into a natural pause
    text = re.sub(r"(?m)^\s*[-+•]\s+", ", ", text)

    # 7. Strip emojis and special icons (rockets 🚀, sparkles ✨, etc.)
    text = re.sub(r"[^\w\s.,?!'\":;()/%&+-]", "", text)

    # 8. Clean up newlines and duplicate punctuation into smooth pauses
    text = re.sub(r"\n+", ". ", text)
    text = re.sub(r"([.?!,])\s*[.?!,]+", r"\1", text)
    text = re.sub(r"\s{2,}", " ", text)

    return text.strip()

def WorkMode(command):
    speak("checking for the commands: ")
    cmd_lower = command.lower().strip()

    # 1. Image Analysis Trigger
    if "image" in cmd_lower or "photo" in cmd_lower or "picture" in cmd_lower or "screenshot" in cmd_lower:
        imageacces()

    # 2. PDF Analysis Trigger (Max 2 PDFs)
    elif "pdf" in cmd_lower:
        pdf_analysis()

    elif (
        "open" in cmd_lower
        or "show" in cmd_lower
        or "find" in cmd_lower
        or "search" in cmd_lower
        or "check" in cmd_lower
        or "look" in cmd_lower
    ):
        speak("Checking the validity")
        webbrowser.get("custom_edge").open(urlconstruction.openwebsite(cmd_lower))
        speak("Results are at your screen sir")

    elif "news" in cmd_lower:
        url = "https://newsapi.org/v2/everything"
        query = aigroq(
            command
            + " listen just return me the exact topic about which one is talking else dont return an extra single word , it is very important dont return a single extra word, let me give some example and the purpose for this , if the command is tell me the news about the virat kohli then exatract the suspect like here Virat kohli, similarily if I say tell me the news about the ai then just return AI and now the purpose I need it to use as searching the news with the topic "
        )
        info = ""
        print(query)
        params = {
            "q": query,
            "sortBy": "publishedAt",
            "language": "en",
            "apikey": apiKey,
        }
        r = requests.get(url, params=params, timeout=15)
        r.raise_for_status()
        data = r.json()
        articles = data["articles"]
        n = int(input("Enter the no of news you wanna to listen sir: "))
        index = -1
        for index, article in enumerate(articles[:n]):
            title = article["title"]
            if title:
                info += title + "\n"
        if index != n - 1:
            print("Sorry Sir not enough information available related to the topic")
        if info:
            summary = aigroq(info + " take this information summarise all the points in short")
            print(summary)
            speak(summary)
        else:
            print("Sorry Sir no matching results found")
            speak("Sorry Sir no matching results found")

    elif "play" in cmd_lower:
        speak("These are the available songs Sir:")
        musics = musiclibrary.music.keys()
        for index, i in enumerate(musics):
            print(index, ":", i)
        speak("Sir In which mode do you wanna to tell")
        with sr.Microphone() as source:
            preinterest = recognizer.listen(source)
            choice = recognizer.recognize_google(preinterest)
        speak("Which song you want to play Sir")
        if "write" in choice:
            song = input("Enter the song name Sir")
        else:
            i = 1
            count = 0
            while i != 0:
                try:
                    song = input("Enter the song name sir:")
                except Exception as e:
                    print("Sorry sir unable to listen ")
                else:
                    if count > 0 and ("yes" in song) or "ya" in song:
                        speak("sir which one :")
                        song = input("Enter the response 1 sir: ")
                    elif count > 0 and "no" in song:
                        speak("Ok as you wish Sir")
                        break
                    if song.lower() in musiclibrary.music.keys():
                        webbrowser.get("custom_edge").open(musiclibrary.music[song.lower()])
                        print("Its done sir ")
                        speak("any other song sir: ")
                        count += 1
                    else:
                        speak("Sir song not found in the existing library you may update the library")
                        speak("providing the results related to the new song")
                        result = commandparser.parse_command_with_llm(song.lower().strip())
                        newsong = result.action
                        url = result.website
                        webbrowser.get("custom_edge").open(url)
                        speak("Sir Should I add this to your music library")
                        check = input("Enter your response sir: ")
                        speak("please tell sir wanna to play any other one")
                        print("Instructions --> answer in yes or no")

    elif "make a file" in command or "prepare a file" in command:
        filename = aigroq(
            command
            + "I am not commanding you for making the file remember just tell me the file name in the specified format like file.txt if I say you to write anything meanwhile if I say you to write a program of python then do it in format programname.py or if java then classname.java, if c then file.c moreover if c++ then file.cpp etc you understand  about the context which I am talking and no need to give any extra single word"
        )
        print("Sir the file name is :", filename)
        ans = aigroq(command + " just give me the ans related to it or say content dont give me a extra single word ")
        with open(filename, "w+", encoding="utf-8") as f:
            f.write(ans)
            f.seek(0)
            print(f.read() + " sir this is the content I think the most fit for the file ")
        print(f"Sir content is tranferred to the file with name {filename}")
        speak(f"Sir content is tranferred to the file with name {filename}")

    elif "take this file" in command or "change the file" in command or "update the file" in command:
        words = command.split()
        files = []
        for i in words:
            result = extract_filename(i)
            if result is not None:
                files.append(result)
        for i in files:
            filename = i
            speak("Sir please provide instructions for changing the file:")
            work = input("Sir Instructions:")
            if "clear the file" in work or "clear this file" in work or "clear the content" in work:
                print("clearing the original content")
                with open(filename, "w", encoding="utf-8") as f:
                    f.write("")
            print("Checking the file...")
            with open(filename, "r+", encoding="utf-8") as f:
                data = f.read()
                modification = aigroq(
                    data
                    + "jarvis this is the data in the file do the necessary modifications firstly in the existing content and if nothing is present then simply add the required content according to my instructions and then as per my command :"
                    + work
                    + " and lastly let me tell you dont say any exta word other than content"
                )
                f.write(modification)
        speak("Sir all the files had been updated now")
        print("Sir all the files had been updated now")

    else:
        text = aigroq(command)
        print(text)
        speak(text)
    speak("its done ")


if __name__ == "__main__":
    audio = ""
    speak("Initialisng the Jarvis... ")
    print("Initialising the Jarvis... ")
    try:
        speak("Welcome again sir")
        speak("Sir which one now write or speak mode ")
        mode = input("Enter the way you wanna to deal: ")
        while True:
            print("command over")
            if "speak" in mode:
                speak("Waiting for the command sir:")
                with sr.Microphone() as source:
                    print("Listening....")
                    order = recognizer.listen(source)
            else:
                speak("Enter the command sir")
                order = input("Enter the command Sir:")
            try:
                if mode == "speak":
                    audio = recognizer.recognize_google(order, language="en-IN")
                    print(audio + " this is what I listen")
                else:
                    audio = order
                print("You said:", audio)
                if audio.lower().strip() == "jarvis":
                    print("I heard you Sir")
                    speak("Ya")
                    continue
                if "ready" in audio.lower().strip():
                    print("Always at your service Sir")
                    speak("Always at your service Sir")
                    continue
                if "it's over" in audio:
                    speak("Okay Sir Deactivating the Jarvis")
                    break
                WorkMode(audio)
                speak("I heard something!")
            except sr.UnknownValueError:
                speak("Sorry, I couldn't understand you.")
            except sr.RequestError as e:
                speak(f"Could not connect to the speech recognition service: {e}")
    except sr.UnknownValueError:
        speak("Sorry Sir, I couldn't understand the code.")
    except sr.RequestError:
        speak("Could not connect to the speech recognition service.")
    except Exception as e:
        print(e)
        speak("Sorry please speak the code clearly ")